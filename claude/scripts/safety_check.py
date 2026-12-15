#!/usr/bin/env python3
"""
Claude Code PreToolUse 安全检查脚本：拦截危险的 Bash 命令，防止误操作。

按 shell 规则切词，只检查真正会执行的命令（命令名 + 参数）。引号里的文字、注释、
写文件用的 heredoc 正文都不算命令，所以 grep "rm -rf /"、git commit -m "...shutdown..."
不会被误拦。会被再执行一遍的内容照样检查：bash/sh -c 的参数、eval、$(...) 和反引号、
喂给 shell 的 heredoc 或管道、ssh 远端命令、kubectl/docker exec 后的命令、
python/node -c 代码里的 rm -r。
SQL（TRUNCATE、DROP TABLE ... CASCADE）和 fork bomb 仍按整段文字匹配。
切词失败（引号没配平等）或本脚本出错时退回旧版整段文字规则，宁可误拦不漏拦。

rm / chmod -R 777 只在目标是 /、/*、一级目录（/Users、/etc）、家目录（~、$HOME、~/*）
或当前目录的 * 时拦；删深层绝对路径（如 /private/tmp/x）放行。
旧版（2026-11-23 前，整段文字正则）在 safety_check.py.bak-20261123。
"""
from __future__ import annotations

import json
import os
import posixpath
import re
import sys

# 仍按整段文字匹配：SQL 本来就写在引号里，fork bomb 是语法不是命令名
RAW_PATTERNS = [
    (r':\(\)\{\s*:\|:&\s*\};:', "fork bomb"),
    (r'\bDROP\s+TABLE\b.*\bCASCADE\b', "DROP TABLE CASCADE"),
    # 2026-12-11 收窄：原来整段出现 truncate 就拦，误拦 wrap="truncate-end" 这类文字。
    # 现在只拦 TRUNCATE TABLE（不分大小写），或全大写 TRUNCATE 紧跟表名；小写 truncate 表名会漏
    (r'\bTRUNCATE\s+TABLE\b|(?-i:\bTRUNCATE\s+(?:ONLY\s+)?[A-Za-z_"`][\w."`]*)', "TRUNCATE 表数据"),
]

# 旧版整段文字规则，只在切词失败时兜底
LEGACY_PATTERNS = [
    (r'\brm\s+-rf\s+/', "rm -rf / 根目录删除"),
    (r'\brm\s+-rf\s+\*', "rm -rf * 通配符删除"),
    (r'\bmkfs\b', "mkfs 格式化磁盘"),
    (r'\bdd\s+if=', "dd 磁盘写入"),
    (r'\bchmod\s+-R\s+777\s+/', "chmod -R 777 / 全局权限"),
    (r'\bshutdown\b', "shutdown 关机"),
    (r'\breboot\b', "reboot 重启"),
    (r'\binit\s+0', "init 0 关机"),
]

# python -c 这类代码里调 shell 删根目录或家目录
RM_IN_CODE = re.compile(
    r'\brm\s+(?:-\w*[rR]\w*\s+)+["\']?(?:/|~|\$HOME|\$\{HOME\})/?\*?["\']?(?=[\s"\';)\]]|$)'
)

OPERATORS = ['&>>', '<<<', '<<-', '&&', '||', ';;', '|&', '&>', '>>', '>|', '<>',
             '>&', '<&', '<<', ';', '&', '|', '(', ')', '<', '>']
SEPARATORS = {'&&', '||', ';;', '|&', ';', '&', '|', '(', ')', '\n'}
HEREDOC_START = re.compile(r"<<(-?)\s*(['\"]?)([A-Za-z_][A-Za-z0-9_]*)\2")

KEYWORDS = {'!', '{', '}', 'if', 'then', 'else', 'elif', 'do', 'while', 'until'}
ASSIGN = re.compile(r'^[A-Za-z_][A-Za-z0-9_]*=')
# 包装命令 -> 它带参数的选项；去掉包装后看真正执行的命令
WRAPPERS: dict[str, set[str]] = {
    'sudo': {'-u', '-g', '-p', '-C', '-D', '-r', '-t', '-U', '-T'},
    'doas': {'-u', '-C'},
    'env': {'-u', '-C', '-S'},
    'command': set(),
    'builtin': set(),
    'exec': {'-a'},
    'nohup': set(),
    'nice': {'-n'},
    'time': set(),
    'timeout': {'-s', '-k', '--signal', '--kill-after'},
    'xargs': {'-I', '-J', '-L', '-n', '-P', '-s', '-d', '-E', '-R', '-S', '-a'},
    'caffeinate': {'-t', '-w'},
}
SHELLS = {'bash', 'sh', 'zsh', 'dash', 'ksh'}
INTERPRETERS = ('python', 'node', 'perl', 'ruby')
SSH_OPTS_WITH_ARG = set('BbcDEeFIiJLlmOoPpQRSWw')
HOME = os.path.expanduser('~')
MAX_DEPTH = 8


class ParseError(Exception):
    pass


def skip_dquoted(s: str, j: int) -> int:
    """j 在开头双引号之后，返回结尾双引号之后的位置。"""
    while j < len(s):
        if s[j] == '\\':
            j += 2
        elif s[j] == '"':
            return j + 1
        else:
            j += 1
    raise ParseError('双引号没配平')


def read_heredoc_body(s: str, j: int, delim: str, strip_tabs: bool) -> tuple[str, int]:
    """j 在正文第一行行首，返回 (正文, 结束行之后的位置)。"""
    lines: list[str] = []
    while j < len(s):
        k = s.find('\n', j)
        line = s[j:] if k < 0 else s[j:k]
        j = len(s) if k < 0 else k + 1
        if (line.lstrip('\t') if strip_tabs else line) == delim:
            break
        lines.append(line)
    return '\n'.join(lines), j


def read_paren(s: str, j: int) -> tuple[str, int]:
    """j 指向 '('，返回 (配对括号里的内容, ')' 之后的位置)；跳过引号和 heredoc 正文。"""
    start, depth = j, 0
    pending: list[tuple[str, bool]] = []
    while j < len(s):
        c = s[j]
        if c == '\\':
            j += 2
            continue
        if c == "'":
            k = s.find("'", j + 1)
            if k < 0:
                raise ParseError('单引号没配平')
            j = k + 1
            continue
        if c == '"':
            j = skip_dquoted(s, j + 1)
            continue
        if c == '<':
            m = HEREDOC_START.match(s, j)
            if m:
                pending.append((m.group(3), m.group(1) == '-'))
                j = m.end()
                continue
        if c == '\n' and pending:
            j += 1
            for delim, strip_tabs in pending:
                _, j = read_heredoc_body(s, j, delim, strip_tabs)
            pending = []
            continue
        if c == '(':
            depth += 1
        elif c == ')':
            depth -= 1
            if depth == 0:
                return s[start + 1:j], j + 1
        j += 1
    raise ParseError('括号没配平')


def read_backtick(s: str, j: int) -> tuple[str, int]:
    """j 指向开头反引号，返回 (里面的命令, 结尾反引号之后的位置)。"""
    k = j + 1
    while k < len(s) and s[k] != '`':
        k += 2 if s[k] == '\\' else 1
    if k >= len(s):
        raise ParseError('反引号没配平')
    return s[j + 1:k], k + 1


def substitutions_in(text: str) -> list[str]:
    """不带引号的 heredoc 正文里 $(...) 和反引号会执行，取出来检查。"""
    subs: list[str] = []
    j = 0
    while j < len(text):
        if text.startswith('$(', j):
            inner, j = read_paren(text, j + 1)
            subs.append(inner)
        elif text[j] == '`':
            inner, j = read_backtick(text, j)
            subs.append(inner)
        else:
            j += 2 if text[j] == '\\' else 1
    return subs


class Lexer:
    """把一段 shell 命令切成词和运算符，顺带收集 $(...)、反引号、<(...) 里的命令。"""

    def __init__(self, s: str) -> None:
        self.s = s
        self.i = 0
        # ('w', 词) / ('op', 运算符) / ('doc', heredoc 正文)
        self.tokens: list[tuple[str, str]] = []
        self.subs: list[str] = []
        self.word: list[str] = []
        self.in_word = False
        self.quoted = False
        self.want_delim: bool | None = None
        # (分隔词, 去行首 tab, 分隔词带引号, doc 占位下标)
        self.pending: list[tuple[str, bool, bool, int]] = []

    def add(self, text: str, quoted: bool = False) -> None:
        self.word.append(text)
        self.in_word = True
        self.quoted = self.quoted or quoted

    def end_word(self) -> None:
        if not self.in_word:
            return
        text = ''.join(self.word)
        self.tokens.append(('w', text))
        if self.want_delim is not None:
            self.tokens.append(('doc', ''))
            self.pending.append((text, self.want_delim, self.quoted, len(self.tokens) - 1))
            self.want_delim = None
        self.word, self.in_word, self.quoted = [], False, False

    def substitution(self, inner: str, raw: str) -> str:
        self.subs.append(inner)
        return raw

    def read_heredocs(self) -> None:
        for delim, strip_tabs, quoted, idx in self.pending:
            body, self.i = read_heredoc_body(self.s, self.i, delim, strip_tabs)
            self.tokens[idx] = ('doc', body)
            if not quoted:
                self.subs.extend(substitutions_in(body))
        self.pending = []

    def read_dquoted(self) -> str:
        s, out = self.s, []
        while self.i < len(s):
            c = s[self.i]
            if c == '"':
                self.i += 1
                return ''.join(out)
            if c == '\\' and self.i + 1 < len(s):
                nxt = s[self.i + 1]
                if nxt != '\n':
                    out.append(nxt if nxt in '$`"\\' else c + nxt)
                self.i += 2
            elif s.startswith('$(', self.i):
                inner, self.i = read_paren(s, self.i + 1)
                out.append(self.substitution(inner, '$(' + inner + ')'))
            elif c == '`':
                inner, self.i = read_backtick(s, self.i)
                out.append(self.substitution(inner, '`' + inner + '`'))
            else:
                out.append(c)
                self.i += 1
        raise ParseError('双引号没配平')

    def run(self) -> Lexer:
        s = self.s
        while self.i < len(s):
            c = s[self.i]
            if c in ' \t':
                self.end_word()
                self.i += 1
            elif c == '\n':
                self.end_word()
                self.i += 1
                self.read_heredocs()
                self.tokens.append(('op', '\n'))
            elif c == '#' and not self.in_word:
                k = s.find('\n', self.i)
                self.i = len(s) if k < 0 else k
            elif c == '\\':
                if not s.startswith('\n', self.i + 1):  # 反斜杠换行是续行
                    self.add(s[self.i + 1:self.i + 2], quoted=True)
                self.i += 2
            elif c == "'":
                k = s.find("'", self.i + 1)
                if k < 0:
                    raise ParseError('单引号没配平')
                self.add(s[self.i + 1:k], quoted=True)
                self.i = k + 1
            elif c == '"':
                self.i += 1
                self.add(self.read_dquoted(), quoted=True)
            elif c == '`':
                inner, self.i = read_backtick(s, self.i)
                self.add(self.substitution(inner, '`' + inner + '`'))
            elif s.startswith('$(', self.i) or (c in '<>' and s.startswith('(', self.i + 1)):
                inner, self.i = read_paren(s, self.i + 1)
                self.add(self.substitution(inner, c + '(' + inner + ')'))
            elif s.startswith('${', self.i):
                k = s.find('}', self.i)
                if k < 0:
                    raise ParseError('${ 没配平')
                self.add(s[self.i:k + 1])
                self.i = k + 1
            elif c in ';&|()<>':
                if c in '<>' and self.in_word and not self.quoted and ''.join(self.word).isdigit():
                    self.word, self.in_word = [], False  # 2> 这类文件描述符号
                self.end_word()
                op = next(o for o in OPERATORS if s.startswith(o, self.i))
                self.i += len(op)
                self.tokens.append(('op', op))
                if op in ('<<', '<<-'):
                    self.want_delim = op == '<<-'
            else:
                self.add(c)
                self.i += 1
        self.end_word()
        self.read_heredocs()
        return self


def split_commands(tokens: list[tuple[str, str]]) -> list[dict]:
    """按 ; && || | 换行 等切成简单命令：words 命令和参数，stdin 喂进去的 heredoc /
    here-string 正文，after 前面的分隔符。重定向的文件名不算参数。"""
    cmds: list[dict] = []
    words: list[str] = []
    stdin: list[str] = []
    skip: str | None = None
    after: str | None = None
    for kind, text in tokens:
        if kind == 'op' and text in SEPARATORS:
            if words or stdin:
                cmds.append({'words': words, 'stdin': stdin, 'after': after})
            words, stdin, skip, after = [], [], None, text
        elif kind == 'op':
            skip = text
        elif kind == 'doc':
            stdin.append(text)
        elif skip:
            if skip == '<<<':
                stdin.append(text)
            skip = None
        else:
            words.append(text)
    if words or stdin:
        cmds.append({'words': words, 'stdin': stdin, 'after': after})
    return cmds


def real_command(words: list[str]) -> list[str]:
    """去掉前置关键字、变量赋值和 sudo/env/xargs 这类包装，返回真正执行的命令和参数。"""
    w = list(words)
    while w:
        name = os.path.basename(w[0])
        if w[0] in KEYWORDS or ASSIGN.match(w[0]):
            w = w[1:]
            continue
        if name not in WRAPPERS:
            return w
        if name == 'command' and len(w) > 1 and w[1] in ('-v', '-V'):
            return []  # command -v 只是查找，不执行
        takes_arg, k = WRAPPERS[name], 1
        while k < len(w) and w[k].startswith('-') and w[k] != '-':
            if w[k] == '--':
                k += 1
                break
            k += 2 if w[k] in takes_arg else 1
        if name == 'env':
            while k < len(w) and ASSIGN.match(w[k]):
                k += 1
        if name == 'timeout':
            k += 1  # 时长参数
        w = w[k:]
    return w


def is_critical(path: str) -> bool:
    """/、/*、一级目录、家目录（含 ~/*）、当前目录的 *。"""
    if path in ('*', './*'):
        return True
    for home in ('~', '$HOME', '${HOME}'):
        if path == home or path.startswith(home + '/'):
            path = HOME + path[len(home):]
            break
    if not path.startswith('/'):
        return False
    parts = [p for p in posixpath.normpath(path).split('/') if p]
    if parts and parts[-1] == '*':
        parts.pop()
    return len(parts) <= 1 or '/' + '/'.join(parts) == HOME


def shell_script(args: list[str]) -> tuple[str, str]:
    """bash/sh 的参数：('c', 脚本) / ('file', 文件) / ('stdin', '')。"""
    has_c, k = False, 0
    while k < len(args):
        a = args[k]
        if a == '--':
            k += 1
            break
        if a in ('-o', '+o', '-O', '+O'):
            k += 2
            continue
        if len(a) > 1 and a[0] in '-+' and not a.startswith('--'):
            has_c = has_c or (a[0] == '-' and 'c' in a)
        elif not a.startswith('--'):
            break
        k += 1
    rest = args[k:]
    if has_c:
        return 'c', rest[0] if rest else ''
    return ('file', rest[0]) if rest else ('stdin', '')


def ssh_remote(args: list[str]) -> str:
    """ssh 的远端命令（远端 shell 会再解析一遍）；没有就返回空串。"""
    k = 0
    while k < len(args) and args[k].startswith('-'):
        a = args[k]
        k += 2 if len(a) == 2 and a[1] in SSH_OPTS_WITH_ARG else 1
    return ' '.join(args[k + 1:])


def check_words(words: list[str], stdin: list[str], piped: list[str], depth: int) -> str | None:
    """检查一条简单命令，返回拦截原因。"""
    w = real_command(words)
    if not w:
        return None
    name, args = os.path.basename(w[0]), w[1:]
    flags = [a for a in args if a.startswith('-')]
    short_flags = ''.join(f[1:] for f in flags if not f.startswith('--'))

    if name == 'rm':
        if '--recursive' in flags or 'r' in short_flags or 'R' in short_flags:
            bad = next((a for a in args if not a.startswith('-') and is_critical(a)), None)
            if bad:
                return f"rm -r 删除根目录、一级目录或家目录（{bad}）"
        return None
    if name == 'chmod':
        if 'R' in short_flags and '777' in args and any(is_critical(a) for a in args):
            return "chmod -R 777 / 全局权限"
        return None
    if name.startswith('mkfs'):
        return "mkfs 格式化磁盘"
    if name == 'dd' and any(a.startswith('if=') for a in args):
        return "dd 磁盘写入"
    if name in ('shutdown', 'reboot') or (name in ('launchctl', 'systemctl') and 'reboot' in args):
        return f"{name} 关机或重启"
    if name == 'init' and args[:1] == ['0']:
        return "init 0 关机"

    # 会把字符串再当命令执行的
    scripts: list[str] = []
    if name in SHELLS:
        mode, script = shell_script(args)
        if mode == 'c':
            scripts.append(script)
        elif mode == 'stdin':
            scripts += stdin + piped
    elif name == 'eval':
        scripts.append(' '.join(args))
    elif name == 'ssh':
        scripts.append(ssh_remote(args))
    elif name in ('kubectl', 'docker', 'podman') and 'exec' in args:
        rest = args[args.index('exec') + 1:]
        if '--' in rest:
            rest = rest[rest.index('--') + 1:]
            return check_words(rest, stdin, piped, depth + 1)
        for k in range(len(rest)):  # docker exec 没有 --，逐个位置试命令从哪开始
            reason = check_words(rest[k:], stdin, piped, depth + 1)
            if reason:
                return reason
        return None
    elif name.startswith(INTERPRETERS):
        codes = [args[k + 1] for k, a in enumerate(args[:-1])
                 if a in ('-c', '-e', '-E', '-p', '--eval', '--print')]
        if any(RM_IN_CODE.search(code) for code in codes + stdin + piped):
            return "脚本代码里调 rm -r 删根目录或家目录"
        return None
    for script in scripts:
        reason = check_command(script, depth + 1)
        if reason:
            return reason
    return None


def check_command(command: str, depth: int = 0) -> str | None:
    """按 shell 规则检查一段命令，返回拦截原因；切不开时抛 ParseError。"""
    if depth > MAX_DEPTH:
        return None
    lexer = Lexer(command).run()
    for sub in lexer.subs:
        reason = check_command(sub, depth + 1)
        if reason:
            return reason
    prev: dict | None = None
    for cmd in split_commands(lexer.tokens):
        piped: list[str] = []
        if prev and cmd['after'] == '|':
            piped = list(prev['stdin'])
            pw = real_command(prev['words'])
            if pw and os.path.basename(pw[0]) in ('echo', 'printf'):
                piped.append(' '.join(pw[1:]))
        reason = check_words(cmd['words'], cmd['stdin'], piped, depth)
        if reason:
            return reason
        prev = cmd
    return None


def find_danger(command: str) -> str | None:
    for pattern, message in RAW_PATTERNS:
        if re.search(pattern, command, re.IGNORECASE):
            return message
    try:
        return check_command(command)
    except Exception:
        # 切不开（引号没配平等）或本脚本出错：退回旧版整段文字规则
        for pattern, message in LEGACY_PATTERNS:
            if re.search(pattern, command, re.IGNORECASE):
                return message
        return None


def main() -> None:
    try:
        data = json.loads(sys.stdin.read())
        # Claude Code hook 输入的命令在 tool_input.command，保留旧字段做兜底
        tool_input = data.get("tool_input") or {}
        command = tool_input.get("command") or data.get("command", "")
        reason = find_danger(command)
        if reason:
            print(json.dumps({"decision": "block", "reason": f"[SAFETY] 拦截: {reason}: {command}"}))
            return
    except Exception:
        pass
    print(json.dumps({"decision": "approve"}))


if __name__ == "__main__":
    main()

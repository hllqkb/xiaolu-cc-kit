#!/usr/bin/env python3
"""PreToolUse hook (Bash): refuse osascript commands that build a date from a string, e.g. date "2026-12-24 10:30:00".

AppleScript parses date strings with the system locale; on this Mac that gives odd years (12192, 12193, 12195).
2026-11-26: a session created a Mac reminder this way, the due date became 12192-10-12, and the reminder watcher
fired it on the same day as "overdue". hands-ek add takes numbers and reads the due date back.
Exit 2 blocks the call and tells the model why; any error in this script lets the call through.
"""
import json
import re
import sys

HANDS_EK = "~/claude-autowork/tools/hands-ek/bin/hands-ek"  # 仓库 autowork/ 里带的小工具；没装就按下面的数字写法

REASON = (
    "已拦截：osascript 里用字符串造日期（{what}）。这台 Mac 上 AppleScript 按系统区域解析日期字符串，"
    "年份会变成 12192 这种。"
    f"建 Mac 提醒改用：`{HANDS_EK} add 提醒事项 '<标题>' 2026 12 24 10 30`（年 月 日 时 分，北京时间），"
    "它会打印 id 和回读的到期时间，核一遍年份。"
    "非提醒场景（日历等）在 AppleScript 里用数字拼：set d to current date / set day of d to 1 / "
    "set year of d to 2026 / set month of d to 12 / set day of d to 24 / set time of d to 10 * 3600 + 30 * 60。"
)

DATE_STR = re.compile(r"""\bdate\s*\\?["']\s*\d""")
HEREDOC = re.compile(r"""([^\n]*)<<-?\s*['"]?(\w+)['"]?[^\n]*\n(.*?)\n\s*\2\b""", re.S)
OSASCRIPT = re.compile(r"""(?:^|[\s;&|(`$])osascript\b""")


def drop_foreign_heredocs(cmd: str) -> str:
    """Heredoc bodies fed to python/cat etc. are text, not AppleScript; keep only bodies on an osascript line."""
    def repl(m: re.Match[str]) -> str:
        return m.group(0) if OSASCRIPT.search(m.group(1)) else m.group(1)
    return HEREDOC.sub(repl, cmd)


def find_string_date(cmd: str) -> str | None:
    cmd = drop_foreign_heredocs(cmd)
    if not OSASCRIPT.search(cmd):
        return None
    m = DATE_STR.search(cmd)
    if not m:
        return None
    return cmd[m.start():m.start() + 40].splitlines()[0]


def main() -> None:
    try:
        data = json.loads(sys.stdin.read() or "{}")
        tool_input = data.get("tool_input") or {}
        what = find_string_date(str(tool_input.get("command", "")))
    except Exception:
        return
    if what:
        print(REASON.format(what=what), file=sys.stderr)
        sys.exit(2)


if __name__ == "__main__":
    main()

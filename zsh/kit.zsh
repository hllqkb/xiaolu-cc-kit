# xiaolu-cc-kit：cc 启动器、终端增强、iTerm2 新标签自动进 Claude Code。
# 由 install.sh 放到 ~/.config/cc-kit/kit.zsh，并在 ~/.zshrc 末尾 source。不想要哪段直接删哪段。

# 极简提示符：目录名加绿色箭头
autoload -Uz colors
colors
PROMPT='%F{magenta}%1~%f %F{green}❯%f '
RPROMPT=''

# cc 启动 Claude Code：cc = 原版 claude；cc dp = DeepSeek；cc gm = Gemini；cc gp = GPT；cc <dp|gm|gp> setup = 改 base URL、模型、key
# 都走 Anthropic 兼容接口。dp 默认指向 DeepSeek 官方，gm、gp 没有默认地址，先跑 setup 填你自己的网关。配置在 ~/.config/cc-<dp|gm|gp>/config（base URL 和模型名），
# key 在钥匙串，项名由 CCDP_KEYITEM 定，默认 deepseek-api（dp、gm、gp 共用一把 key，要分开就在各自的 config 里改 CCDP_KEYITEM）。C 编译器用 command cc
_cc_load() {  # $1 = dp、gm 或 gp
  CCDP_BASE=""
  CCDP_KEYITEM="deepseek-api"
  case $1 in
    dp) CCDP_BASE="https://api.deepseek.com/anthropic"; CCDP_MAIN="deepseek-flash[1m]"; CCDP_OPUS="deepseek-flash"; CCDP_FAST="deepseek-flash" ;;
    gm) CCDP_MAIN="gemini-4-hydrogen[1m]"; CCDP_OPUS="gemini-4-argon[1m]"; CCDP_FAST="gemini-3.5-flash-lite" ;;
    gp) CCDP_MAIN="gpt-6.2-sol"; CCDP_OPUS="gpt-6.2-astra"; CCDP_FAST="gpt-6-luna" ;;
  esac
  [[ -f ~/.config/cc-$1/config ]] && source ~/.config/cc-$1/config
}

_cc_run() {
  local p=$1; shift
  local CCDP_BASE CCDP_MAIN CCDP_OPUS CCDP_FAST CCDP_KEYITEM key
  _cc_load $p
  [[ -n $CCDP_BASE ]] || { echo "cc $p 还没配 base URL，先跑 cc $p setup"; return 1; }
  key=$(security find-generic-password -s "$CCDP_KEYITEM" -w 2>/dev/null) || { echo "钥匙串里没有 $CCDP_KEYITEM，先跑 cc $p setup"; return 1; }
  ANTHROPIC_BASE_URL="$CCDP_BASE" \
  ANTHROPIC_AUTH_TOKEN="$key" \
  ANTHROPIC_MODEL="$CCDP_MAIN" \
  ANTHROPIC_DEFAULT_OPUS_MODEL="$CCDP_OPUS" \
  ANTHROPIC_DEFAULT_SONNET_MODEL="$CCDP_MAIN" \
  ANTHROPIC_DEFAULT_HAIKU_MODEL="$CCDP_FAST" \
  CLAUDE_CODE_SUBAGENT_MODEL="$CCDP_FAST" \
  API_TIMEOUT_MS=600000 \
  CLAUDE_CODE_ENABLE_PROMPT_SUGGESTION=1 \
  claude "$@"
}

_cc_setup() {
  local p=$1 CCDP_BASE CCDP_MAIN CCDP_OPUS CCDP_FAST CCDP_KEYITEM v key out code conf=~/.config/cc-$1/config
  _cc_load $p
  echo "设置 cc $p。直接回车 = 保留方括号里的当前值"
  read "v?Base URL（Anthropic 兼容地址）[$CCDP_BASE]: "; [[ -n $v ]] && CCDP_BASE=${v%/}
  read "v?主模型 [$CCDP_MAIN]: ";                         [[ -n $v ]] && CCDP_MAIN=$v
  read "v?/model opus 切到的模型 [$CCDP_OPUS]: ";         [[ -n $v ]] && CCDP_OPUS=$v
  read "v?子 agent / haiku 模型 [$CCDP_FAST]: ";          [[ -n $v ]] && CCDP_FAST=$v
  read -rs "key?API Key（存进钥匙串 $CCDP_KEYITEM，不回显；回车 = 保留旧 key）: "; echo
  if [[ -n $key ]]; then
    print -r -- "add-generic-password -U -s $CCDP_KEYITEM -a $USER -w $key" | security -i >/dev/null || { echo "存 key 失败"; return 1; }
    echo "key 已存进钥匙串（长度 ${#key}）"
  fi
  mkdir -p ${conf:h}
  {
    print -r -- "CCDP_BASE=${(q)CCDP_BASE}"
    print -r -- "CCDP_MAIN=${(q)CCDP_MAIN}"
    print -r -- "CCDP_OPUS=${(q)CCDP_OPUS}"
    print -r -- "CCDP_FAST=${(q)CCDP_FAST}"
    print -r -- "CCDP_KEYITEM=${(q)CCDP_KEYITEM}"
  } > $conf
  chmod 600 $conf
  echo "配置已写入 $conf"
  key=$(security find-generic-password -s "$CCDP_KEYITEM" -w 2>/dev/null) || { echo "钥匙串里没有 key，没法测试"; return 1; }
  out=$(mktemp)
  echo "测试连通：用 $CCDP_FAST 发一条极短请求..."
  code=$(curl -s -m 60 -o $out -w '%{http_code}' "$CCDP_BASE/v1/messages" \
    -H @<(print -r -- "x-api-key: $key"; print -r -- "Authorization: Bearer $key") \
    -H "anthropic-version: 2023-06-01" -H "content-type: application/json" \
    -d "{\"model\":\"$CCDP_FAST\",\"max_tokens\":16,\"messages\":[{\"role\":\"user\",\"content\":\"hi\"}]}")
  unset key
  if [[ $code == 200 ]]; then
    echo "通了（HTTP 200），用 cc $p 启动"
  else
    echo "没通（HTTP $code），返回："; head -c 400 $out; echo
    echo "常见原因：key 不对、地址不是 Anthropic 兼容的（不带 /v1）、模型名不对"
  fi
  rm -f $out
}

cds() { _cc_run dp "$@"; }

cc() {
  case "$1" in
    dp|gm|gp)
      local p=$1; shift
      if [[ "$1" == setup ]]; then _cc_setup $p; else _cc_run $p "$@"; fi ;;
    *) claude "$@" ;;
  esac
}

# 终端增强：fzf、zsh-autosuggestions、zsh-syntax-highlighting
# 顺序不能乱：syntax-highlighting 必须最后 source，否则包不住前面插进来的 widget
# 不装 oh-my-zsh，只补它两样：Tab 补全（含 brew 装的补全）、历史 5 万条且多标签页共享去重
FPATH="/opt/homebrew/share/zsh/site-functions:$FPATH"
autoload -Uz compinit && compinit
HISTSIZE=50000; SAVEHIST=50000
setopt SHARE_HISTORY HIST_IGNORE_ALL_DUPS HIST_IGNORE_SPACE HIST_REDUCE_BLANKS
command -v fzf >/dev/null && source <(fzf --zsh)
[[ -f ~/.zsh/plugins/zsh-autosuggestions/zsh-autosuggestions.zsh ]] && source ~/.zsh/plugins/zsh-autosuggestions/zsh-autosuggestions.zsh
# eza 换 ls、bat 换 cat。只在自己敲命令时生效，Claude Code 里（CLAUDECODE=1）不换，免得 ls -t 这类参数对不上
# 不开 --icons：文楷字体没有 Nerd Font 图标。bat 用 ansi 主题，跟着白鹭宣纸和夜墨配色走
export BAT_THEME=ansi
export BAT_STYLE=numbers,changes,header
if [[ -o interactive && -z $CLAUDECODE ]]; then
  command -v eza >/dev/null && {
    alias ls='eza --group-directories-first'
    alias ll='eza -l --git --group-directories-first --time-style=long-iso'
    alias la='eza -la --git --group-directories-first --time-style=long-iso'
    alias lt='eza --tree --level=2 --group-directories-first'
  }
  command -v bat >/dev/null && alias cat='bat -pp'
fi
[[ -f ~/.zsh/plugins/zsh-syntax-highlighting/zsh-syntax-highlighting.zsh ]] && source ~/.zsh/plugins/zsh-syntax-highlighting/zsh-syntax-highlighting.zsh

# iTerm2 新开窗口或标签页自动进 cc（原版 claude），/exit 退出后回到普通 shell。
# 只在每个标签页的第一个窗格（ITERM_SESSION_ID 是 w*t*p0）触发：分屏不触发，免得 agent teams 的 teammate 窗格（it2 分屏后再往里敲命令）被抢。
# 嵌套 shell、claude 里开的 shell 不触发。临时不要：开新标签前 export NO_AUTO_CC=1；整个关掉：删这段。
if [[ -o interactive && $TERM_PROGRAM == iTerm.app && $ITERM_SESSION_ID == w*t*p0:* && $SHLVL -eq 1 && -z $CLAUDECODE && -z $NO_AUTO_CC ]]; then
  cc
fi

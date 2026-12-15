#!/bin/bash
# 四个 shell 入口共用；保留调用方环境（尤其 watch 传入的 HANDS_EK）。
set -euo pipefail

autowork_load_config() {
  local key i
  local keys=(FEISHU_OWNER_OPEN_ID HANDS_EK SESSION_CWD AUTOWORK_PYTHON CLAUDE_BIN)
  local values=() present=()
  for key in "${keys[@]}"; do
    if declare -p "$key" >/dev/null 2>&1; then
      present+=(1)
      values+=("${!key}")
    else
      present+=(0)
      values+=("")
    fi
  done
  if [ -f "$HOME/.config/claude-autowork/config.env" ]; then
    set -a
    . "$HOME/.config/claude-autowork/config.env"
    set +a
  fi
  for ((i=0; i<${#keys[@]}; i++)); do
    if [ "${present[$i]}" -eq 1 ]; then
      printf -v "${keys[$i]}" '%s' "${values[$i]}"
      export "${keys[$i]}"
    fi
  done
  # Python 的 Path.expanduser() 与 shell 保持一致；配置用字面路径，不写 $HOME。
  SESSION_CWD="${SESSION_CWD:-$HOME/workspace}"
  case "$SESSION_CWD" in '~/'*) SESSION_CWD="$HOME/${SESSION_CWD#\~/}" ;; esac
  case "${HANDS_EK:-}" in '~/'*) HANDS_EK="$HOME/${HANDS_EK#\~/}" ;; esac
  export SESSION_CWD
  # launchd 下的 claude -p 不读 macOS 系统代理；直连出口不被 Anthropic 接受时整天 403。
  # 配了 AUTOWORK_PROXY 且端口连得上才导出，代理没开就照旧直连；调用方已有 HTTPS_PROXY 时不动。
  if [ -n "${AUTOWORK_PROXY:-}" ] && [ -z "${HTTPS_PROXY:-}" ]; then
    local hostport="${AUTOWORK_PROXY#*://}"
    hostport="${hostport%%/*}"
    if /usr/bin/nc -z -G 1 "${hostport%:*}" "${hostport##*:}" >/dev/null 2>&1; then
      export HTTPS_PROXY="$AUTOWORK_PROXY" HTTP_PROXY="$AUTOWORK_PROXY"
      export NO_PROXY="${NO_PROXY:-localhost,127.0.0.1,::1,.local}"
    fi
  fi
}

autowork_load_config
unset -f autowork_load_config

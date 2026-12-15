#!/bin/bash
# 把跑完的无人值守会话交给本人：默认在 iTerm2 当前窗口后台开一个新标签跑 `claude --resume <sid>`，
# 不切标签、不抬窗口；后台开不了就用 AppleScript 开（会切过去再切回来，侧栏闪一下）；
# iTerm2 开不了时退回桌面端侧栏（`claude --desktop --resume`）。
# 用法：handoff_session <sid> <会话目录> <tmux 标签>；成功返回 0，HANDOFF_WHERE 是给人看的位置说明。
# AUTOWORK_HANDOFF=desktop 时只走桌面端。

HANDOFF_WHERE=""
HANDOFF_ITERM_HOW=""
AUTOWORK_ITERM_VENV="${AUTOWORK_ITERM_VENV:-$HOME/.local/share/claude-autowork/iterm-venv}"

handoff_iterm() {
  local sid="$1" cwd="$2" claude="${CLAUDE_BIN:-$HOME/.local/bin/claude}"
  [ -d /Applications/iTerm.app ] || return 1
  local cmd here
  here="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
  # NO_AUTO_CC=1：~/.zshrc 在 iTerm2 新标签里会先自动起一个空白 claude，-c 的命令要等它退出才跑（2026-12-14 实测）。
  cmd="/usr/bin/env NO_AUTO_CC=1 /bin/zsh -lic $(printf '%q' "cd $(printf '%q' "$cwd") && exec $(printf '%q' "$claude") --resume $sid")"
  # 后台开标签（Python API 的 select=False）：本人看着的窗口不切、不闪，也不抬别的窗口。
  if [ -x "$AUTOWORK_ITERM_VENV/bin/python" ] &&
    /opt/homebrew/bin/timeout 30 "$AUTOWORK_ITERM_VENV/bin/python" -B "$here/iterm_tab.py" "$cmd"; then
    HANDOFF_ITERM_HOW="后台"
    return 0
  fi
  HANDOFF_ITERM_HOW="前台"
  # 退路：AppleScript 的 create tab 一定切到新标签，这里再切回原标签，侧栏会闪一下。
  /usr/bin/osascript - "$cmd" <<'APPLESCRIPT'
on run argv
  set cmd to item 1 of argv
  tell application "iTerm2"
    if (count of windows) is 0 then
      create window with default profile command cmd
    else
      tell current window
        set prevTab to current tab
        create tab with default profile command cmd
        select prevTab
      end tell
    end if
  end tell
end run
APPLESCRIPT
}

handoff_desktop() {
  local sid="$1" cwd="$2" label="$3" claude="${CLAUDE_BIN:-$HOME/.local/bin/claude}" tmux
  tmux="$(command -v tmux)" || return 1
  "$tmux" -L "$label" new-session -d -s h -x 160 -y 40 -c "$cwd" \
    "$(printf '%q ' "$claude" --desktop --resume "$sid"); sleep 10"
}

handoff_session() {
  local sid="$1" cwd="$2" label="$3"
  if [ "${AUTOWORK_HANDOFF:-iterm}" != "desktop" ] && handoff_iterm "$sid" "$cwd"; then
    HANDOFF_WHERE="iTerm2 当前窗口的新标签（${HANDOFF_ITERM_HOW}）"
    return 0
  fi
  if handoff_desktop "$sid" "$cwd" "$label"; then
    HANDOFF_WHERE="桌面端侧栏"
    return 0
  fi
  HANDOFF_WHERE="没送出去，终端跑 claude --resume $sid 接着聊"
  return 1
}

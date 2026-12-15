#!/bin/bash
# 安装前自动预检；--check 只读，--status 看状态，--uninstall 卸载。
set -euo pipefail

HERE="$(cd "$(dirname "$0")" && pwd)"
AGENTS="$HOME/Library/LaunchAgents"
DOMAIN="gui/$(id -u)"
# 优先 Homebrew 的 Python；其余依赖按 launchd 同样的 PATH 查找。
export PATH="$HOME/.local/bin:/opt/homebrew/bin:/usr/local/bin:$PATH"
if [ -x /opt/homebrew/bin/python3 ]; then
  PYTHON=/opt/homebrew/bin/python3
else
  PYTHON="$(command -v python3 || true)"
fi

labels() {
  for f in "$HERE"/launchd/*.plist; do basename "$f" .plist; done
}

preflight() {
  local failed=0 python_ok=0
  if [ "$(uname -s)" = Darwin ]; then
    echo "✓ macOS：已就绪"
  else
    echo "✗ macOS：请在 Mac 上安装（launchd 和 EventKit 仅支持 macOS）"
    failed=1
  fi
  if [ -n "$PYTHON" ] && "$PYTHON" -B -c 'import sys; sys.exit(0 if sys.version_info >= (3, 12) else 1)'; then
    echo "✓ python3 ≥ 3.12：$PYTHON"
    python_ok=1
  else
    echo "✗ python3 ≥ 3.12：运行 brew install python，再检查 command -v python3"
    failed=1
  fi
  if [ "$python_ok" -eq 1 ]; then
    (cd "$HERE" && "$PYTHON" -B -m common.check) || failed=1
  else
    echo "! 其余依赖：需要 Python 才能检查，修复后重跑 ./install.sh --check"
  fi
  return "$failed"
}

case "${1:-}" in
  --check)
    preflight
    ;;
  --status)
    for l in $(labels); do
      if launchctl print "$DOMAIN/$l" >/dev/null 2>&1; then
        info=$(launchctl print "$DOMAIN/$l" | grep -E '^\s*(runs|last exit code) =' | tr -s ' ' | tr '\n' ' ')
        echo "$l  loaded  $info"
      else
        echo "$l  NOT loaded"
      fi
    done
    ;;
  --uninstall)
    for l in $(labels); do
      launchctl bootout "$DOMAIN/$l" 2>/dev/null && echo "stopped $l" || true
      rm -f "$AGENTS/$l.plist"
    done
    ;;
  "")
    preflight
    # 交接用的 iTerm2 后台开标签要 iterm2 包；装在独立 venv，不动 Homebrew 的 Python。
    ITERM_VENV="$HOME/.local/share/claude-autowork/iterm-venv"
    if ! "$ITERM_VENV/bin/python" -c 'import iterm2' >/dev/null 2>&1; then
      "$PYTHON" -m venv "$ITERM_VENV"
      "$ITERM_VENV/bin/pip" install -q 'iterm2==2.33'
      echo "installed iterm2 into $ITERM_VENV"
    fi
    # 全部模板生成且 lint 通过后，才触碰已安装的任务。
    staged="$(mktemp -d)"
    trap 'rm -rf "$staged"' EXIT
    "$PYTHON" -B - "$HERE" "$HOME" "$PYTHON" "$staged" <<'PY'
import re
import sys
from pathlib import Path
from xml.sax.saxutils import escape

repo, home, python, staged = sys.argv[1:]
for template in (Path(repo) / "launchd").glob("*.plist"):
    text = template.read_text(encoding="utf-8")
    # 一次替换，避免路径本身包含另一个占位符时再次被替换。
    values = {"__HOME__": home, "__REPO__": repo, "__PYTHON__": python}
    text = re.sub(r"__HOME__|__REPO__|__PYTHON__", lambda m: escape(values[m.group()]), text)
    (Path(staged) / template.name).write_text(text, encoding="utf-8")
PY
    for f in "$staged"/*.plist; do plutil -lint "$f"; done
    mkdir -p "$HERE/logs" "$HERE/state" "$AGENTS"
    for f in "$staged"/*.plist; do
      l=$(basename "$f" .plist)
      cp "$f" "$AGENTS/$l.plist"
      plutil -lint "$AGENTS/$l.plist" >/dev/null
      launchctl bootout "$DOMAIN/$l" 2>/dev/null || true
      # 常驻任务（飞书聊天）的 bootout 会先返回、进程后退出；没卸干净就 bootstrap 会报
      # "Bootstrap failed: 5"（2026-11-25 实测），所以等它从 launchd 里消失，最多 15 秒。
      for _ in $(seq 1 15); do
        launchctl print "$DOMAIN/$l" >/dev/null 2>&1 || break
        sleep 1
      done
      if ! launchctl bootstrap "$DOMAIN" "$AGENTS/$l.plist"; then
        sleep 3
        launchctl bootstrap "$DOMAIN" "$AGENTS/$l.plist"
      fi
      echo "loaded $l"
    done
    ;;
  *)
    echo "usage: $0 [--check|--status|--uninstall]" >&2
    exit 2
    ;;
esac

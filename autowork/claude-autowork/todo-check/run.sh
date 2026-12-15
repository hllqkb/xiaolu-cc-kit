#!/bin/bash
# 14:00 待办检查：launchd com.hllqk.work-todo-check 每天 14:00 调 `claude -p` 跑 prompt.md。机制见 CURRENT.md。
# 2026-11-25 起替代 hands 的 [jobs.todos]（hands 已停）。周期任务走 launchd 不走桌面定时任务：桌面任务切组织就不跑（11-17 定）。
# 跑完把结果文件发飞书，不进侧栏（11-25 用户定）。
# 今天已跑过（结果文件存在）就跳过。
set -euo pipefail

HERE="$(cd "$(dirname "$0")" && pwd)"
ROOT="$(dirname "$HERE")"
. "$ROOT/common/config.sh"
. "$ROOT/common/finish-run.sh"
PY="${AUTOWORK_PYTHON:-python3}"
PROMPT_FILE="$HERE/prompt.md"
OUT_DIR="$ROOT/state/todo-check"
TODAY="$(date +%F)"
OUT="$OUT_DIR/$TODAY.md"
CLAUDE="${CLAUDE_BIN:-$HOME/.local/bin/claude}"
TIMEOUT_S=2700
SID="$(uuidgen | tr 'A-Z' 'a-z')"
CLOG="$OUT_DIR/$TODAY.claude.log"

mkdir -p "$OUT_DIR"
# 周末、节假日不跑；判断出错就照常跑
if [ "$(PYTHONPATH="$ROOT" "$PY" "$ROOT/common/workday.py" 2>/dev/null)" = off ]; then
  echo "[$(date '+%F %T')] non-workday, skip"
  exit 0
fi
echo "[$(date '+%F %T')] start sid=$SID"
if [ -f "$OUT" ]; then
  echo "today's result already exists, skip"
  exit 0
fi

feishu() {
  "$PY" -I "$ROOT/common/feishu.py" "$1" "$2" || echo "feishu send failed"
}

cd "${SESSION_CWD:-$HOME/workspace}"
rc=0
PROMPT="$(cat "$ROOT/common/headless-prompt.md" "$PROMPT_FILE")

## 运行参数
TODO_CHECK_OUT=$OUT
今天：$TODAY"
TODO_CHECK_OUT="$OUT" /opt/homebrew/bin/timeout "$TIMEOUT_S" "$CLAUDE" -p "$PROMPT" \
  --session-id "$SID" --name "14:00 待办检查 $TODAY" \
  --permission-mode auto --permission-prompts none \
  --model opus --effort medium --output-format text < /dev/null > "$CLOG" 2>&1 || rc=$?
cat "$CLOG"
echo "[$(date '+%F %T')] claude exit $rc"

report_footer=$'\n\n'"（要接着聊：终端跑 claude --resume ${SID}）"
TODO_CHECK_OUT="$OUT" finish_report_run "14:00 待办检查" "$rc"

# 到点的「谁：AI」待办没有 Mac 提醒的，补建一条交给提醒会话做；建了的追加进结果文件
"$PY" -I "$HERE/remind_due_ai.py" --out "$OUT" || echo "remind_due_ai failed"

# 2026-12-04 用户定：飞书只发告警。结果只留在 $OUT，不发飞书、不进侧栏；要看或接着聊就 claude --resume <id>
if [ -f "$OUT" ]; then
  echo "result kept at $OUT${report_footer}"
else
  feishu "14:00 待办检查今天没生成结果（${report_reason}），日志 ${ROOT}/logs/work-todo-check.log" "todocheckfail-$TODAY"
fi

[ -f "$OUT" ] || exit 1
echo "[$(date '+%F %T')] done: $OUT"

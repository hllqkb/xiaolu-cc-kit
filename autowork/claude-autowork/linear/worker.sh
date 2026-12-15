#!/bin/bash
# 处理一张打了 ready-for-agent 的 Linear 票：watch.py 起它，用法 worker.sh <sid> <票号> <标题> <issue id> <团队 key>
# `claude -p` 干活 → 结果写 state/linear-runs/<sid>.json → 不管结果都送进侧栏 + 飞书；
set -euo pipefail

SID="$1"; IDENT="$2"; TITLE="$3"
HERE="$(cd "$(dirname "$0")" && pwd)"
ROOT="$(dirname "$HERE")"
. "$ROOT/common/config.sh"
. "$ROOT/common/finish-run.sh"
. "$ROOT/common/handoff.sh"
PY="${AUTOWORK_PYTHON:-python3}"
# 不管怎么结束都摘掉 agent-working（11-25 用户要的「agent 在干」标签）
cleanup() {
  "$PY" -I "$HERE/watch.py" finish "$IDENT" \
    || echo "remove agent-working failed"
}
trap cleanup EXIT
RUNS="$(dirname "$HERE")/state/linear-runs"
OUTF="$RUNS/$SID.out"
CLAUDE="${CLAUDE_BIN:-$HOME/.local/bin/claude}"
TIMEOUT_S=5400
SHORT="${TITLE:0:36}"
mkdir -p "$RUNS"

feishu() {
  "$PY" -I "$ROOT/common/feishu.py" "$1" "$2" || echo "feishu send failed"
}

echo "[$(date '+%F %T')] start sid=$SID $IDENT $TITLE"
PROMPT="$(cat "$ROOT/common/headless-prompt.md" "$HERE/prompt.md")

## 运行参数
票号：${IDENT}
标题：${TITLE}
现在：$(date '+%F %T')"

cd "${SESSION_CWD:-$HOME/workspace}"
rc=0
/opt/homebrew/bin/timeout "$TIMEOUT_S" "$CLAUDE" -p "$PROMPT" \
  --session-id "$SID" --name "${IDENT}：${SHORT}" \
  --add-dir "$HOME/agent-worktrees" "$HOME/code" \
  --permission-mode auto --permission-prompts none \
  --model opus --effort high --output-format text < /dev/null > "$OUTF" 2>>"$RUNS/$SID.err" || rc=$?
echo "[$(date '+%F %T')] claude exit $rc"
finish_worker_run "${IDENT} 自动开工" "$rc"

sent=1
if handoff_session "$SID" "${SESSION_CWD:-$HOME/workspace}" "lin-${SID:0:8}"; then
  where="${HANDOFF_WHERE}「${IDENT}：${SHORT}」可接着聊"
else
  where="$HANDOFF_WHERE"
  sent=""
fi
# 2026-12-04 用户定：飞书只发告警。会话已在侧栏就不发；送不进去才飞书说一声。
if [ -z "$sent" ]; then
  body="$(tail -n 14 "$OUTF")"
  feishu "${IDENT} 自动开工跑完但没送出去："$'\n'"${body}"$'\n\n'"${where}" "lin-$SID"
fi
exit 0

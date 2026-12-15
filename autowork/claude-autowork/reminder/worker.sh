#!/bin/bash
# 处理一条到点的 Mac 提醒：watch.py 起它（每条一个），用法 worker.sh <sid> <提醒 id> <到点时间> <标题>
# `claude -p` 干活 → 结果写 state/reminder-runs/<sid>.json → 交给本人（iTerm2 新标签，开不了退回桌面端侧栏） → 飞书报一句。
set -euo pipefail

SID="$1"; RID="$2"; DUE="$3"; TITLE="$4"
HERE="$(cd "$(dirname "$0")" && pwd)"
ROOT="$(dirname "$HERE")"
. "$ROOT/common/config.sh"
. "$ROOT/common/finish-run.sh"
. "$ROOT/common/handoff.sh"
PY="${AUTOWORK_PYTHON:-python3}"
RUNS="$(dirname "$HERE")/state/reminder-runs"
OUTF="$RUNS/$SID.out"
CLAUDE="${CLAUDE_BIN:-$HOME/.local/bin/claude}"
TIMEOUT_S=2700
SHORT="${TITLE:0:40}"
mkdir -p "$RUNS"

feishu() {
  "$PY" -I "$ROOT/common/feishu.py" "$1" "$2" || echo "feishu send failed"
}

if [ -z "${HANDS_EK:-}" ]; then
  HANDS_EK="$(cd "$ROOT" && "$PY" -c 'from common.ek import find; p = find(); print(p or ""); raise SystemExit(0 if p else 1)')"
fi
export HANDS_EK

echo "[$(date '+%F %T')] start sid=$SID due=$DUE title=$TITLE"
PROMPT="$(cat "$ROOT/common/headless-prompt.md" "$HERE/prompt.md")

## 运行参数
hands-ek 路径：${HANDS_EK}
提醒标题：${TITLE}
提醒 id：${RID}
到点时间：${DUE}
现在：$(date '+%F %T')"

cd "${SESSION_CWD:-$HOME/workspace}"
rc=0
/opt/homebrew/bin/timeout "$TIMEOUT_S" "$CLAUDE" -p "$PROMPT" \
  --session-id "$SID" --name "提醒：${SHORT}" \
  --permission-mode auto --permission-prompts none \
  --model opus --effort medium --output-format text < /dev/null > "$OUTF" 2>>"$RUNS/$SID.err" || rc=$?
echo "[$(date '+%F %T')] claude exit $rc"
finish_worker_run "提醒「${SHORT}」" "$rc"

sent=1
if handoff_session "$SID" "${SESSION_CWD:-$HOME/workspace}" "rem-${SID:0:8}"; then
  where="${HANDOFF_WHERE}「提醒：${SHORT}」可接着聊"
else
  where="$HANDOFF_WHERE"
  sent=""
fi

# 这次办完打了钩：不发飞书（「都打钩了不就是干完了，通知我干嘛」）。
# 读提醒失败时不能当成打了钩（以前 `| grep` 会这么误判），按没打钩处理，照发飞书。
if open_list="$("${HANDS_EK}" open 提醒事项)"; then
  if ! grep -qF "$RID" <<<"$open_list"; then
    echo "[$(date '+%F %T')] ticked, no feishu"
    exit 0
  fi
  # 年份写坏的提醒（osascript 字符串日期造成，比如 12192 年）：会话按待办记忆改好了到期时间就不用叫人，到新时间会再起一次。
  # 只认写坏的这种；正常提醒被顺延照样发飞书。
  rid_line="$(grep -F "$RID" <<<"$open_list" || true)"
  if [[ "$DUE" =~ ^[0-9]{5,}- && "$rid_line" != *"$DUE"* ]]; then
    echo "[$(date '+%F %T')] broken due date fixed, no feishu"
    exit 0
  fi
fi

# 没打钩 = 要你接手。2026-12-04 用户定：飞书只发告警，会话已在侧栏就不发；送不进去才飞书说一声。
[ -n "$sent" ] && exit 0
body="$(tail -n 12 "$OUTF")"
feishu "提醒「${SHORT}」（${DUE}）要你接手："$'\n'"${body}"$'\n\n'"${where}" "rem-$SID"
exit 0

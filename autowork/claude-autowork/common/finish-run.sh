#!/bin/bash
set -euo pipefail

# 供提醒、Linear、待办检查的入口 source：claude -p 跑完后统一收尾。
# 额度用完只发飞书提醒换账号（quota.py），任务留着等，不换模型。

# 提醒和 Linear 共用结果格式。保留 Claude 的失败输出供 watch 判断是不是额度造成的。
finish_worker_run() {
  local name="$1" rc="$2" reason="退出码 $2"
  if [ "$rc" -ne 0 ]; then
    [ "$rc" -ne 124 ] || reason="超过 $((TIMEOUT_S / 60)) 分钟没跑完"
    if "$PY" -I "$ROOT/common/quota.py" "$name" "$OUTF" "$RUNS/$SID.err"; then
      reason="Claude 额度用完"
    fi
  fi
  printf '{"rc": %d, "finished": "%s"}\n' "$rc" "$(date '+%F %T')" > "$RUNS/$SID.json"
  if [ "$rc" -ne 0 ]; then
    echo "[$(date '+%F %T')] failed: $reason"
  fi
  return "$rc"
}

# 定时报告以结果文件为准，失败原因交回入口拼进飞书。
finish_report_run() {
  local name="$1" rc="$2"
  report_reason="claude 退出码 $rc"
  if [ -f "$OUT" ] || [ "$rc" -eq 0 ]; then
    return 0
  fi
  [ "$rc" -ne 124 ] || report_reason="超过 $((TIMEOUT_S / 60)) 分钟没跑完"
  if "$PY" -I "$ROOT/common/quota.py" "$name" "$CLOG"; then
    report_reason="Claude 额度用完，换账号后手动跑 ${HERE}/run.sh"
  fi
}

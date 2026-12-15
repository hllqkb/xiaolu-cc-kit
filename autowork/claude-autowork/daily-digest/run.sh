#!/bin/bash
# 20:00 自检：launchd com.hllqk.work-daily-digest 每天 20:00 跑 health.py（不经模型），有问题才发飞书告警。机制见 CURRENT.md。
# 飞书只发告警；早先的 claude -p 日报不再生成。
set -euo pipefail

HERE="$(cd "$(dirname "$0")" && pwd)"
ROOT="$(dirname "$HERE")"
. "$ROOT/common/config.sh"
PY="${AUTOWORK_PYTHON:-python3}"
TODAY="$(date +%F)"

echo "[$(date '+%F %T')] start"
HEALTH="$("$PY" -I "$HERE/health.py" 2>&1 || echo "自检：自检脚本没跑起来")"
echo "$HEALTH"
if [ "$HEALTH" != "自检：全部正常" ]; then
  "$PY" -I "$ROOT/common/feishu.py" "autowork ${HEALTH}" "health-$TODAY" || echo "feishu send failed"
fi
echo "[$(date '+%F %T')] done"

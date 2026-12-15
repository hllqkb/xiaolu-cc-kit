#!/usr/bin/env python3
"""通过 Linear MCP 接票并启动 worker。机制见 CURRENT.md。"""
from __future__ import annotations

import datetime as dt
import json
import os
import subprocess
import sys
import uuid
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
STATE = ROOT / "state" / "linear-watch.json"
RUNS = ROOT / "state" / "linear-runs"
WORKER = HERE / "worker.sh"
LABEL = "ready-for-agent"
WORKING = "agent-working"  # 11-25 用户要：接单后换上它，干完摘掉
MAX_RUNNING = 2

sys.path.insert(0, str(ROOT))
from common import linear_mcp, quota  # noqa: E402
from common.feishu import send_markdown  # noqa: E402


def names(labels: list) -> list[str]:
    """MCP 的 labels 可能是名字列表，也可能是 {name: ...} 对象列表，统一成名字。"""
    return [lb["name"] if isinstance(lb, dict) else str(lb) for lb in labels or []]


def update_working(ident: str, *, add: bool) -> None:
    issue = linear_mcp.call("get_issue", {"id": ident})
    labels = names(issue.get("labels"))
    keep = [name for name in labels if name.casefold() != WORKING]
    if add:
        keep.append(WORKING)
    if keep != labels:
        linear_mcp.call("save_issue", {"id": ident, "labels": keep})


def finish(ident: str) -> None:
    update_working(ident, add=False)


def list_ready() -> list[dict]:
    args = {"assignee": "me", "label": LABEL, "includeArchived": False, "limit": 50}
    issues = []
    for _ in range(5):
        page = linear_mcp.call("list_issues", args)
        # 已关的票也接（11-26 本人定）：手动打标签就是要 AI 看一遍，核有没有没做完的
        issues.extend(issue for issue in page["issues"] if any(n.casefold() == LABEL for n in names(issue.get("labels"))))
        if not page["hasNextPage"]:
            break
        if not page.get("cursor"):
            raise RuntimeError("Linear 返回下一页但缺少 cursor")
        args["cursor"] = page["cursor"]
    return issues


def log(msg: str) -> None:
    print(f"[{dt.datetime.now():%F %T}] {msg}", flush=True)


def alive(pid: int) -> bool:
    try:
        os.kill(pid, 0)
        return True
    except OSError:
        return False


def load_state() -> dict[str, dict]:
    try:
        return json.loads(STATE.read_text())
    except (FileNotFoundError, json.JSONDecodeError):
        return {}


def save_state(state: dict[str, dict]) -> None:
    STATE.parent.mkdir(parents=True, exist_ok=True)
    tmp = STATE.with_suffix(".tmp")
    tmp.write_text(json.dumps(state, ensure_ascii=False, indent=1))
    tmp.replace(STATE)


def reconcile(state: dict[str, dict]) -> None:
    for key, e in state.items():
        if e.get("status") != "running" or alive(int(e.get("pid", 0))):
            continue
        res = RUNS / f"{e['sid']}.json"
        result = json.loads(res.read_text()) if res.exists() else {}
        rc = result.get("rc", 1)
        e["status"] = "done" if rc == 0 else "failed"
        if (rc != 0 and e.get("issue_id")
                and quota.hit_files(RUNS / f"{e['sid']}.out", RUNS / f"{e['sid']}.err")):
            e["status"] = "quota"
        e["finished"] = f"{dt.datetime.now():%F %T}"
        log(f"{e['status']} {key} rc={rc}")
        if e["status"] == "failed":
            try:
                send_markdown(f"{e['ident']} 自动开工没跑完（退出码 {rc}），要重跑就再打一次 {LABEL} 标签；"
                              f"日志 {RUNS / (e['sid'] + '.err')}",
                              idempotency_key=f"linfail-{e['sid']}")
            except Exception as err:  # noqa: BLE001
                log(f"feishu failed: {err}")


def spawn(ident: str, title: str, issue_id: str, team: str) -> tuple[str, int]:
    sid = str(uuid.uuid4())
    RUNS.mkdir(parents=True, exist_ok=True)
    logf = open(RUNS / f"{sid}.log", "a")
    p = subprocess.Popen(["/bin/bash", str(WORKER), sid, ident, title, issue_id, team],
                         stdin=subprocess.DEVNULL, stdout=logf, stderr=logf, start_new_session=True)
    return sid, p.pid


def retry_quota(state: dict[str, dict], now: dt.datetime) -> int:
    """额度用完失败的票，隔 quota.RETRY_GAP_S 原样重起（补挂标签失败也重起）。返回在跑的数量。"""
    running = sum(1 for e in state.values() if e.get("status") == "running")
    for key, e in state.items():
        if running >= MAX_RUNNING:
            break
        if e.get("status") != "quota":
            continue
        last = dt.datetime.strptime(e["finished"], "%Y-%m-%d %H:%M:%S")
        if (now - last).total_seconds() < quota.RETRY_GAP_S:
            continue
        try:
            update_working(e["ident"], add=True)
        except Exception as err:  # noqa: BLE001
            log(f"re-add {WORKING} failed: {err}")
        e["sid"], e["pid"] = spawn(e["ident"], e["title"], e["issue_id"], e["team"])
        e["status"] = "running"
        e["started"] = f"{now:%F %T}"
        running += 1
        log(f"restart after quota {key} sid={e['sid']} pid={e['pid']}")
    return running


def notify_query_failure(err: Exception) -> None:
    today = dt.date.today().isoformat()
    marker = STATE.with_name("linear-query-alert-date")
    try:
        if marker.exists() and marker.read_text() == today:
            return
        send_markdown(f"Linear 接票停了：{err}。请运行 "
                      "`python3 ~/personal/claude-autowork/common/linear_mcp.py login` 重新授权。",
                      idempotency_key=f"linear-query-{today}")
        marker.write_text(today)
    except Exception as notify_err:
        log(f"Linear 接票故障提醒失败：{notify_err}")


def main() -> int:
    state = load_state()
    reconcile(state)
    running = retry_quota(state, dt.datetime.now())
    save_state(state)
    try:
        issues = list_ready()
    except Exception as err:
        log(f"linear query failed: {err}")
        notify_query_failure(err)
        return 1
    active = {record["ident"] for record in state.values() if record.get("status") in {"running", "quota"}}
    for issue in issues:
        ident = issue.get("identifier") or issue["id"]
        if running >= MAX_RUNNING:
            log(f"slots full, {ident} waits")
            break
        if ident in active:
            continue
        team = issue["team"]
        if isinstance(team, dict):
            team = team.get("key") or team["name"]
        title = issue["title"]
        labels = [name for name in names(issue.get("labels")) if name.casefold() not in {LABEL, WORKING}]
        try:
            linear_mcp.call("save_issue", {"id": ident, "labels": [*labels, WORKING]})
        except Exception as err:
            log(f"{ident} 接单换标签失败：{err}")
            continue
        now = dt.datetime.now()
        key = f"{ident}@{now.isoformat(timespec='microseconds')}"
        sid, pid = spawn(ident, title, ident, team)
        state[key] = {"ident": ident, "title": title, "sid": sid, "pid": pid, "issue_id": ident,
                      "team": team, "status": "running", "started": f"{now:%F %T}"}
        save_state(state)
        active.add(ident)
        running += 1
        log(f"start {key} sid={sid} pid={pid}")
    return 0


if __name__ == "__main__":
    if len(sys.argv) == 3 and sys.argv[1] == "finish":
        finish(sys.argv[2])
    elif len(sys.argv) == 1:
        sys.exit(main())
    else:
        sys.exit("用法：watch.py [finish 票号]")

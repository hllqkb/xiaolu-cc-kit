#!/usr/bin/env python3
"""Mac 提醒到点就处理（2026-11-25 起替代 hands 的 todos-watch）。机制见 CURRENT.md。

launchd com.hllqk.work-reminder-watch 每分钟跑一次（睡醒、开机也会补跑）：
- 用 hands 留下的 EventKit 小工具 hands-ek 读「提醒事项」列表（约 0.1 秒；AppleScript 要几十秒）。
- 到点或已过期、还没处理过的提醒，按到点先后各起一个 worker.sh（claude -p 干活，跑完送进桌面端侧栏、发飞书）。
- 同时最多跑 MAX_RUNNING 个；失败的隔 RETRY_GAP_S 重试，最多 MAX_TRIES 次，用完发飞书。
- 断网时不起 worker、不算次数；因网络失败的那次（探测连不上，或 API 回「网络出口被拒」）也不算，隔 NET_RETRY_GAP_S 再试，
  直到网络好了跑成为止；发不出的飞书联网后补发。
- Claude 额度用完的那次也不算（worker 当场发飞书提醒换账号），隔 quota.RETRY_GAP_S 再试，换了账号或额度恢复就跑通。
- 一条提醒按「uuid + 到点时间」算一件，重复提醒每次到点各算一件。
- 年份写坏的（osascript 字符串日期造成，比如 12192 年）当到点马上起 worker，会话按待办记忆把到期时间改回原定日期。
状态在仓库根的 state/reminder-watch.json，每次运行的输出在 state/reminder-runs/<sid>.*。
"""
from __future__ import annotations

import datetime as dt
import json
import os
import socket
import subprocess
import sys
import uuid
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
STATE = ROOT / "state" / "reminder-watch.json"
RUNS = ROOT / "state" / "reminder-runs"
WORKER = HERE / "worker.sh"
MAX_RUNNING = 2
MAX_TRIES = 3
RETRY_GAP_S = 15 * 60
NET_PROBE = ("api.anthropic.com", 443)  # worker 的 claude -p 连的就是它
NET_RETRY_GAP_S = 5 * 60
# claude -p 输出里出现这些，说明是网络（VPN / 代理 / 出口地区）的问题，不是活本身失败。TCP 探测看不出这种：连得上，但被拒。
# 标题带这几个字的一次性提醒，落在周末节假日也照跑
WEEKEND_OK = "周末照跑"
NET_FAIL_MARKERS = (
    "Request blocked before it reached Anthropic's API",
    # 启动时拉组织设置被出口代理或地区拒（2026-12-05），这句写在 stderr
    "the reply came from a network proxy, not Anthropic",
)

sys.path.insert(0, str(ROOT))
from common import ek, quota, workday  # noqa: E402
from common.feishu import send_markdown  # noqa: E402


def log(msg: str) -> None:
    print(f"[{dt.datetime.now():%F %T}] {msg}", flush=True)


def read_reminders() -> list[dict]:
    path = ek.find()
    if path is None:
        raise RuntimeError("找不到有提醒事项权限的 hands-ek，跑 tools/hands-ek/bin/hands-ek auth 授权")
    out = subprocess.run([str(path), "open", ek.LIST], capture_output=True, text=True, timeout=60)
    if out.returncode != 0:
        raise RuntimeError(f"hands-ek exit {out.returncode}: {out.stdout.strip()} {out.stderr.strip()}")
    return [json.loads(line) for line in out.stdout.splitlines() if line.strip()]


def is_due(due: str, now: dt.datetime) -> bool:
    """到点或过期。年份写坏的（比如 12193 年）解析不了，当过期处理。"""
    if not due:
        return False
    try:
        return dt.datetime.strptime(due, "%Y-%m-%d %H:%M:%S") <= now
    except ValueError:
        return True


def defer_days(r: dict, now: dt.datetime) -> int | None:
    """周末、节假日不干活。返回要顺延的天数（从今天算，hands-ek defer 的口径），None 表示照常起。

    一次性提醒的到点日或今天不是工作日，就挪到之后第一个工作日的原时分；挪到今天且时分已过就直接起。
    重复提醒是本人特意排的日子、标题带「周末照跑」的、年份写坏的，都不拦。
    """
    if r.get("repeat") or WEEKEND_OK in r.get("title", ""):
        return None
    try:
        due = dt.datetime.strptime(r.get("due", ""), "%Y-%m-%d %H:%M:%S")
    except ValueError:
        return None
    today = now.date()
    if workday.is_workday(today) and workday.is_workday(due.date()):
        return None
    target = workday.next_workday(max(due.date(), today))
    if target == today and now.time() >= due.time():
        return None
    return (target - today).days


def defer(r: dict, days: int) -> str:
    path = ek.find()
    if path is None:
        raise RuntimeError("找不到可用的 hands-ek")
    out = subprocess.run([str(path), "op", ek.LIST, "defer", r["id"], str(days)],
                         capture_output=True, text=True, timeout=60)
    if out.returncode != 0:
        raise RuntimeError(f"hands-ek exit {out.returncode}: {out.stdout.strip()} {out.stderr.strip()}")
    return out.stdout.strip()


def online() -> bool:
    """连得上 Claude 的 API 才算有网；连不上的时候起 worker 只会白白失败。"""
    try:
        with socket.create_connection(NET_PROBE, timeout=3):
            return True
    except OSError:
        return False


def notify_failed(e: dict) -> None:
    """次数用完的飞书通知；发不出去（多半断网）就挂着，下一轮再发。"""
    try:
        send_markdown(f"提醒「{e['title'][:40]}」（{e['due']}）试了 {MAX_TRIES} 次都没处理成，"
                      f"日志 {RUNS / (e['sid'] + '.err')}",
                      idempotency_key=f"remfail-{e['sid']}")
        e.pop("notify_pending", None)
    except Exception as err:  # noqa: BLE001
        e["notify_pending"] = True
        log(f"feishu failed: {err}")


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


def reconcile(state: dict[str, dict], is_online: bool) -> None:
    """把跑完的 worker 标成 done / failed。断网时失败的那次不算次数，联网后立刻重跑。"""
    for key, e in state.items():
        if e.get("notify_pending") and is_online:
            notify_failed(e)
        if e.get("status") != "running" or alive(int(e.get("pid", 0))):
            continue
        res = RUNS / f"{e['sid']}.json"
        result = json.loads(res.read_text()) if res.exists() else {}
        rc = result.get("rc", 1)
        out = RUNS / f"{e['sid']}.out"
        e["finished"] = f"{dt.datetime.now():%F %T}"
        if rc == 0:
            e["status"] = "done"
            log(f"done {key}")
            continue
        e["status"] = "failed"
        blocked = any(f.exists() and any(m in f.read_text(errors="replace") for m in NET_FAIL_MARKERS)
                      for f in (out, RUNS / f"{e['sid']}.err"))
        if not is_online or blocked:
            e["tries"] = max(e.get("tries", 1) - 1, 0)
            e["offline_fail"] = True
            log(f"failed {'blocked' if blocked else 'offline'} {key} rc={rc}, not counted")
            continue
        e.pop("offline_fail", None)
        if quota.hit_files(out, RUNS / f"{e['sid']}.err"):
            e["tries"] = max(e.get("tries", 1) - 1, 0)
            e["quota_fail"] = True
            log(f"failed quota {key} rc={rc}, not counted")
            continue
        e.pop("quota_fail", None)
        log(f"failed {key} rc={rc} tries={e['tries']}")
        if e["tries"] >= MAX_TRIES:
            notify_failed(e)


def should_start(e: dict | None, now: dt.datetime) -> bool:
    if e is None:
        return True
    if e.get("status") != "failed" or e.get("tries", 0) >= MAX_TRIES:
        return False
    last = dt.datetime.strptime(e.get("finished") or e["started"], "%Y-%m-%d %H:%M:%S")
    # 网络失败、额度用完的不计次，短间隔一直试到网络好、换了账号或额度恢复
    gap = NET_RETRY_GAP_S if e.get("offline_fail") else quota.RETRY_GAP_S if e.get("quota_fail") else RETRY_GAP_S
    return (now - last).total_seconds() >= gap


def start(r: dict, prev: dict | None, now: dt.datetime) -> dict:
    path = ek.find()
    if path is None:
        raise RuntimeError("找不到可用的 hands-ek")
    sid = str(uuid.uuid4())
    RUNS.mkdir(parents=True, exist_ok=True)
    logf = open(RUNS / f"{sid}.log", "a")
    p = subprocess.Popen(["/bin/bash", str(WORKER), sid, r["id"], r["due"], r["title"]],
                         stdin=subprocess.DEVNULL, stdout=logf, stderr=logf, start_new_session=True,
                         env=dict(os.environ, HANDS_EK=str(path)))
    log(f"start {r['due']} {r['title'][:40]} sid={sid} pid={p.pid}")
    return {"title": r["title"], "due": r["due"], "rid": r["id"], "sid": sid, "pid": p.pid, "status": "running",
            "tries": (prev or {}).get("tries", 0) + 1, "started": f"{now:%F %T}"}


def main() -> int:
    now = dt.datetime.now()
    state = load_state()
    is_online = online()
    reconcile(state, is_online)
    try:
        rems = read_reminders()
    except Exception as err:  # noqa: BLE001
        log(f"read reminders failed: {err}")
        save_state(state)
        return 1
    if not is_online:
        save_state(state)  # 断网：到点的先不起，联网后下一轮补跑，和睡醒补跑一样
        return 0
    running = sum(1 for e in state.values() if e.get("status") == "running")
    due = sorted((r for r in rems if is_due(r.get("due", ""), now)), key=lambda r: r["due"])
    for r in due:
        key = f"{r['uuid']}|{r['due']}"
        if not should_start(state.get(key), now):
            continue  # 跑完等本人的、等重试间隔的不动；挪了日期会变成新的一件、到时再跑一遍
        days = defer_days(r, now)
        if days is not None:
            try:
                log(f"non-workday, deferred {r['due']} +{days}d -> {defer(r, days)} {r['title'][:40]}")
            except Exception as err:  # noqa: BLE001
                log(f"defer failed {r['due']} {r['title'][:40]}: {err}")
            continue
        if running >= MAX_RUNNING:
            continue
        state[key] = start(r, state.get(key), now)
        running += 1
    save_state(state)
    return 0


if __name__ == "__main__":
    sys.exit(main())

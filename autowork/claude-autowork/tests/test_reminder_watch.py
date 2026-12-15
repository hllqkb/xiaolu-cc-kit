"""reminder/watch.py：什么算到点、什么时候起会话、跑完怎么记。"""
from __future__ import annotations

import datetime as dt
import json
from pathlib import Path
from types import ModuleType
from typing import Any

import pytest

NOW = dt.datetime(2026, 11, 25, 16, 0, 0)


def rem(uuid: str, due: str, title: str = "t") -> dict:
    return {"uuid": uuid, "id": uuid.upper(), "due": due, "title": title, "repeat": ""}


@pytest.mark.parametrize(("due", "expected"), [
    ("2026-11-25 15:59:59", True),
    ("2026-11-25 16:00:00", True),
    ("2026-11-25 16:00:01", False),
    ("2026-12-01 10:30:00", False),
    ("", False),
    ("12193-10-11 13:00:00", True),  # hands 写坏的年份：解析不了当过期
])
def test_is_due(reminder: ModuleType, due: str, expected: bool) -> None:
    assert reminder.is_due(due, NOW) is expected


def test_should_start(reminder: ModuleType) -> None:
    assert reminder.should_start(None, NOW)
    assert not reminder.should_start({"status": "running"}, NOW)
    assert not reminder.should_start({"status": "done"}, NOW)
    recent = {"status": "failed", "tries": 1, "started": "2026-11-25 15:50:00", "finished": "2026-11-25 15:55:00"}
    assert not reminder.should_start(recent, NOW)  # 没过重试间隔
    old = dict(recent, finished="2026-11-25 15:40:00")
    assert reminder.should_start(old, NOW)
    used_up = dict(old, tries=reminder.MAX_TRIES)
    assert not reminder.should_start(used_up, NOW)


def run_main(reminder: ModuleType, monkeypatch: pytest.MonkeyPatch, rems: list[dict]) -> list[str]:
    started: list[str] = []

    def fake_start(r: dict, prev: dict | None, now: dt.datetime) -> dict:
        started.append(r["uuid"])
        return {"title": r["title"], "due": r["due"], "rid": r["id"], "sid": f"sid-{r['uuid']}", "pid": 0,
                "status": "running", "tries": (prev or {}).get("tries", 0) + 1, "started": f"{now:%F %T}"}

    monkeypatch.setattr(reminder, "read_reminders", lambda: rems)
    monkeypatch.setattr(reminder, "start", fake_start)
    monkeypatch.setattr(reminder, "alive", lambda pid: True)
    assert reminder.main() == 0
    return started


def test_main_starts_oldest_due_first_up_to_limit(reminder: ModuleType, monkeypatch: pytest.MonkeyPatch) -> None:
    rems = [rem("c", "2026-11-25 10:00:00"), rem("a", "2026-11-23 09:00:00"), rem("future", "2099-01-01 00:00:00"),
            rem("b", "2026-11-24 09:00:00")]
    started = run_main(reminder, monkeypatch, rems)
    assert started == ["a", "b"][: reminder.MAX_RUNNING]
    state = json.loads(Path(reminder.STATE).read_text())
    assert set(state) == {f"{u}|{r['due']}" for u in started for r in rems if r["uuid"] == u}


def test_main_skips_handled_and_counts_running(reminder: ModuleType, monkeypatch: pytest.MonkeyPatch) -> None:
    Path(reminder.STATE).write_text(json.dumps({
        "a|2026-11-23 09:00:00": {"status": "done", "sid": "x"},
        "z|2026-11-20 09:00:00": {"status": "running", "sid": "y", "pid": 1},
    }))
    rems = [rem("a", "2026-11-23 09:00:00"), rem("b", "2026-11-24 09:00:00"), rem("c", "2026-11-25 09:00:00")]
    started = run_main(reminder, monkeypatch, rems)
    assert "a" not in started
    assert len(started) == reminder.MAX_RUNNING - 1  # 已有一个在跑


def test_deferred_reminder_is_a_new_item(reminder: ModuleType, monkeypatch: pytest.MonkeyPatch) -> None:
    Path(reminder.STATE).write_text(json.dumps({"a|2026-11-24 14:00:00": {"status": "done", "sid": "x"}}))
    started = run_main(reminder, monkeypatch, [rem("a", "2026-11-25 14:00:00")])
    assert started == ["a"]


def write_result(reminder: ModuleType, sid: str, rc: int) -> None:
    runs = Path(reminder.RUNS)
    runs.mkdir(parents=True, exist_ok=True)
    (runs / f"{sid}.json").write_text(json.dumps({"rc": rc}))


def test_reconcile_marks_done_and_failed(reminder: ModuleType, monkeypatch: pytest.MonkeyPatch, feishu: Any) -> None:
    monkeypatch.setattr(reminder, "alive", lambda pid: False)
    write_result(reminder, "ok", 0)
    write_result(reminder, "bad", 1)
    state = {
        "k1": {"status": "running", "sid": "ok", "pid": 1, "tries": 1, "title": "t1", "due": "d"},
        "k2": {"status": "running", "sid": "bad", "pid": 2, "tries": 1, "title": "t2", "due": "d"},
        "k3": {"status": "running", "sid": "gone", "pid": 3, "tries": reminder.MAX_TRIES, "title": "t3", "due": "d"},
    }
    reminder.reconcile(state, True)
    assert state["k1"]["status"] == "done"
    assert state["k2"]["status"] == "failed"
    assert state["k3"]["status"] == "failed"  # 没有结果文件也算失败
    assert len(feishu.sent) == 1 and "t3" in feishu.sent[0][0]  # 只有次数用完的才发飞书


def test_reconcile_leaves_live_workers(reminder: ModuleType, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(reminder, "alive", lambda pid: True)
    state = {"k": {"status": "running", "sid": "s", "pid": 1, "tries": 1}}
    reminder.reconcile(state, True)
    assert state["k"]["status"] == "running"


def test_no_usable_ek_exits_one(reminder: ModuleType, monkeypatch: pytest.MonkeyPatch,
                               capsys: pytest.CaptureFixture[str]) -> None:
    monkeypatch.setattr(reminder.ek, "find", lambda: None)
    assert reminder.main() == 1
    assert "hands-ek" in capsys.readouterr().out


def test_worker_inherits_selected_ek(reminder: ModuleType, monkeypatch: pytest.MonkeyPatch,
                                   tmp_path: Path) -> None:
    from types import SimpleNamespace

    selected = tmp_path / "authorized-hands-ek"
    monkeypatch.setattr(reminder.ek, "find", lambda: selected)
    monkeypatch.setenv("HANDS_EK", "/configured/but/unauthorized")

    def popen(args: list[str], **kwargs: Any) -> SimpleNamespace:
        assert kwargs["env"]["HANDS_EK"] == str(selected)
        assert args[:2] == ["/bin/bash", str(reminder.WORKER)]
        assert kwargs["start_new_session"] is True
        return SimpleNamespace(pid=123)

    monkeypatch.setattr(reminder.subprocess, "Popen", popen)
    assert reminder.start(rem("a", "2026-11-25 10:00:00"), None, NOW)["pid"] == 123


def test_offline_starts_nothing(reminder: ModuleType, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(reminder, "online", lambda: False)
    started = run_main(reminder, monkeypatch, [rem("a", "2026-11-23 09:00:00")])
    assert started == []  # 断网不起 worker，也不记一次


def test_offline_failure_not_counted_and_retried_soon(reminder: ModuleType,
                                                      monkeypatch: pytest.MonkeyPatch, feishu: Any) -> None:
    monkeypatch.setattr(reminder, "alive", lambda pid: False)
    write_result(reminder, "bad", 1)
    state = {"k": {"status": "running", "sid": "bad", "pid": 1, "tries": reminder.MAX_TRIES,
                   "title": "t", "due": "d", "started": "2026-11-25 15:59:00"}}
    reminder.reconcile(state, False)
    e = state["k"]
    assert e["status"] == "failed" and e["tries"] == reminder.MAX_TRIES - 1
    assert feishu.sent == []  # 断网失败不算用完次数，不发失败通知
    assert not reminder.should_start(dict(e, finished="2026-11-25 15:59:00"), NOW)
    assert reminder.should_start(dict(e, finished="2026-11-25 15:54:00"), NOW)  # 网络失败用短间隔


def test_api_network_block_not_counted(reminder: ModuleType, monkeypatch: pytest.MonkeyPatch, feishu: Any) -> None:
    monkeypatch.setattr(reminder, "alive", lambda pid: False)
    write_result(reminder, "blocked", 1)
    (Path(reminder.RUNS) / "blocked.out").write_text(
        "API Error: Request blocked before it reached Anthropic's API (HTTP 403) · the network this request "
        "came from isn't allowed")
    write_result(reminder, "real", 1)
    (Path(reminder.RUNS) / "real.out").write_text("some other failure")
    state = {
        "b": {"status": "running", "sid": "blocked", "pid": 1, "tries": reminder.MAX_TRIES, "title": "tb", "due": "d"},
        "r": {"status": "running", "sid": "real", "pid": 2, "tries": 1, "title": "tr", "due": "d"},
    }
    reminder.reconcile(state, True)  # TCP 探测是通的，但 API 拒了这个网络出口
    assert state["b"]["status"] == "failed" and state["b"]["tries"] == reminder.MAX_TRIES - 1
    assert state["b"]["offline_fail"]
    assert state["r"]["tries"] == 1 and "offline_fail" not in state["r"]  # 别的失败照常计次
    assert feishu.sent == []



def test_org_settings_proxy_block_in_stderr_not_counted(reminder: ModuleType, monkeypatch: pytest.MonkeyPatch,
                                                         feishu: Any) -> None:
    monkeypatch.setattr(reminder, "alive", lambda pid: False)
    write_result(reminder, "org", 1)
    (Path(reminder.RUNS) / "org.out").write_text("")
    (Path(reminder.RUNS) / "org.err").write_text(
        "Claude Code couldn't load your organization's settings: the reply came from a network proxy, "
        "not Anthropic (HTTP 403, no request id).")
    state = {"o": {"status": "running", "sid": "org", "pid": 1, "tries": reminder.MAX_TRIES, "title": "to",
                   "due": "d"}}
    reminder.reconcile(state, True)
    assert state["o"]["tries"] == reminder.MAX_TRIES - 1 and state["o"]["offline_fail"]
    assert feishu.sent == []

def test_failure_notice_resent_when_back_online(reminder: ModuleType, monkeypatch: pytest.MonkeyPatch,
                                                feishu: Any) -> None:
    monkeypatch.setattr(reminder, "alive", lambda pid: False)
    write_result(reminder, "bad", 1)
    state = {"k": {"status": "running", "sid": "bad", "pid": 1, "tries": reminder.MAX_TRIES, "title": "t9",
                   "due": "d"}}

    def broken(*args: Any, **kwargs: Any) -> None:
        raise OSError("offline")

    monkeypatch.setattr(reminder, "send_markdown", broken)
    reminder.reconcile(state, True)
    assert state["k"]["notify_pending"]
    monkeypatch.setattr(reminder, "send_markdown", feishu.send_markdown)
    reminder.reconcile(state, False)
    assert feishu.sent == []  # 还断着就不试
    reminder.reconcile(state, True)
    assert len(feishu.sent) == 1 and "t9" in feishu.sent[0][0]
    assert "notify_pending" not in state["k"]


def test_quota_failure_not_counted(reminder: ModuleType, monkeypatch: pytest.MonkeyPatch, feishu: Any) -> None:
    monkeypatch.setattr(reminder, "alive", lambda pid: False)
    write_result(reminder, "q", 1)
    (Path(reminder.RUNS) / "q.out").write_text("You've hit your 5-hour limit · resets 3:10pm (Asia/Shanghai)")
    state = {"k": {"status": "running", "sid": "q", "pid": 1, "tries": reminder.MAX_TRIES, "title": "t", "due": "d"}}
    reminder.reconcile(state, True)
    e = state["k"]
    assert e["status"] == "failed" and e["quota_fail"] and e["tries"] == reminder.MAX_TRIES - 1
    assert feishu.sent == []  # 额度提醒由 worker 发，watch 不报「次数用完」
    soon = dict(e, finished="2026-11-25 15:55:00")
    assert not reminder.should_start(soon, NOW)
    later = dict(e, finished="2026-11-25 15:49:00")
    assert reminder.should_start(later, NOW)  # 过了 quota.RETRY_GAP_S 就重试


@pytest.mark.parametrize(("due", "now", "repeat", "title", "expected"), [
    ("2026-12-04 10:30:00", "2026-12-04 11:00:00", "", "t", None),         # 工作日照常
    ("2026-12-05 10:30:00", "2026-12-05 10:31:00", "", "t", 2),            # 周六到点：挪到周一
    ("2026-12-04 10:30:00", "2026-12-05 09:00:00", "", "t", 2),            # 周五没跑成，周六也不跑
    ("2026-12-05 10:30:00", "2026-12-07 08:00:00", "", "t", 0),            # 周六的睡到周一早上：挪到周一原时分
    ("2026-12-05 10:30:00", "2026-12-07 11:00:00", "", "t", None),         # 周一时分已过：直接起
    ("2026-12-05 10:30:00", "2026-12-05 10:31:00", "每周五、周六", "t", None),  # 重复提醒不拦
    ("2026-12-05 10:30:00", "2026-12-05 10:31:00", "", "ABC-1 周末照跑", None),
    ("12192-10-12 10:30:00", "2026-12-05 10:31:00", "", "t", None),        # 年份写坏的交给会话
])
def test_defer_days(reminder: ModuleType, due: str, now: str, repeat: str, title: str,
                    expected: int | None) -> None:
    r = dict(rem("a", due, title), repeat=repeat)
    assert reminder.real_defer_days(r, dt.datetime.fromisoformat(now)) == expected


def test_main_defers_instead_of_starting(reminder: ModuleType, monkeypatch: pytest.MonkeyPatch) -> None:
    deferred: list[tuple[str, int]] = []
    monkeypatch.setattr(reminder, "defer_days", lambda r, now: 2 if r["uuid"] == "weekend" else None)
    monkeypatch.setattr(reminder, "defer", lambda r, days: deferred.append((r["uuid"], days)) or "2026 12 7 10 30 0")
    started = run_main(reminder, monkeypatch, [rem("weekend", "2026-11-23 09:00:00"), rem("ok", "2026-11-24 09:00:00")])
    assert deferred == [("weekend", 2)]
    assert started == ["ok"]


def test_main_leaves_finished_reminders_alone_on_non_workday(reminder: ModuleType,
                                                              monkeypatch: pytest.MonkeyPatch) -> None:
    deferred: list[str] = []
    monkeypatch.setattr(reminder, "defer_days", lambda r, now: 2)
    monkeypatch.setattr(reminder, "defer", lambda r, days: deferred.append(r["uuid"]) or "")
    reminder.save_state({"old|2026-11-23 09:00:00": {"status": "done", "sid": "s", "pid": 0, "tries": 1}})
    run_main(reminder, monkeypatch, [rem("old", "2026-11-23 09:00:00"), rem("new", "2026-11-24 09:00:00")])
    assert deferred == ["new"]  # 跑完等本人的不挪，挪了会在新日期重跑一遍

"""接票、收尾、配额和故障提醒的离线测试。"""
from __future__ import annotations

import datetime as dt
import json
from types import ModuleType
from typing import Any
from unittest.mock import Mock

import pytest


class FakeLinear:
    def __init__(self) -> None:
        self.issue = {"id": "ENG-12", "title": "修复", "team": "Engineering", "statusType": "unstarted",
                      "labels": ["其他", "READY-for-agent"]}
        self.calls: list[tuple[str, dict]] = []
        self.failure = ""
        self.spawn = Mock(return_value=("sid", 123))

    def call(self, tool: str, args: dict) -> object:
        self.calls.append((tool, args.copy()))
        if tool == self.failure:
            raise RuntimeError("服务不可用")
        if tool == "list_issues":
            assert args == {"assignee": "me", "label": "ready-for-agent", "limit": 50, "includeArchived": False}
            return {"issues": [self.issue], "hasNextPage": False}
        assert args["id"] == "ENG-12"
        if tool == "get_issue":
            return self.issue
        assert tool == "save_issue"
        self.issue["labels"] = args["labels"]
        return self.issue


@pytest.fixture
def fake(linear: ModuleType, monkeypatch: pytest.MonkeyPatch) -> FakeLinear:
    api = FakeLinear()
    monkeypatch.setattr(linear.linear_mcp, "call", api.call)
    monkeypatch.setattr(linear, "spawn", api.spawn)
    monkeypatch.setattr(linear, "alive", lambda pid: True)
    return api


@pytest.mark.parametrize("identifier", [False, True])
def test_claim_and_finish(linear: ModuleType, fake: FakeLinear, identifier: bool) -> None:
    if identifier:
        fake.issue.update(identifier="ENG-12", id="内部编号")
    assert linear.main() == 0
    fake.spawn.assert_called_once_with("ENG-12", "修复", "ENG-12", "Engineering")
    assert fake.issue["labels"] == ["其他", "agent-working"]
    key, record = next(iter(linear.load_state().items()))
    assert key.startswith("ENG-12@") and record["status"] == "running"
    assert record["issue_id"] == "ENG-12"
    fake.issue["labels"] = ["其他", "新标签", "Agent-Working"]
    linear.finish("ENG-12")
    assert fake.issue["labels"] == ["其他", "新标签"]


@pytest.mark.parametrize("status", ["completed", "canceled"])
def test_closed_still_claimed(linear: ModuleType, fake: FakeLinear, status: str) -> None:
    fake.issue["statusType"] = status  # 已关的票打了标签也接
    assert linear.main() == 0
    fake.spawn.assert_called_once()


def test_label_objects(linear: ModuleType, fake: FakeLinear) -> None:
    fake.issue["labels"] = [{"name": "其他"}, {"name": "ready-for-agent"}]
    assert linear.main() == 0
    assert fake.issue["labels"] == ["其他", "agent-working"]


@pytest.mark.parametrize("status", ["running", "quota"])
def test_active_issue_skipped(linear: ModuleType, fake: FakeLinear, status: str) -> None:
    linear.save_state({"旧记录": {"ident": "ENG-12", "pid": 42, "status": status,
                               "finished": f"{dt.datetime.now():%F %T}"}})
    assert linear.main() == 0
    assert [name for name, _ in fake.calls] == ["list_issues"]
    fake.spawn.assert_not_called()


def test_relabel_after_completion(linear: ModuleType, fake: FakeLinear) -> None:
    linear.main()
    state = linear.load_state()
    next(iter(state.values()))["status"] = "done"
    linear.save_state(state)
    linear.finish("ENG-12")
    linear.main()
    assert fake.spawn.call_count == 1
    fake.issue["labels"].append("ready-for-agent")
    linear.main()
    assert fake.spawn.call_count == 2 and len(linear.load_state()) == 2


def test_failed_claim(linear: ModuleType, fake: FakeLinear) -> None:
    fake.failure = "save_issue"
    assert linear.main() == 0
    assert fake.issue["labels"] == ["其他", "READY-for-agent"]
    fake.spawn.assert_not_called()
    assert linear.load_state() == {}


def test_full(linear: ModuleType, fake: FakeLinear, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(linear, "MAX_RUNNING", 0)
    linear.main()
    assert [name for name, _ in fake.calls] == ["list_issues"]
    fake.spawn.assert_not_called()


def test_query_alert_once_per_day(linear: ModuleType, fake: FakeLinear, feishu: Any) -> None:
    fake.failure = "list_issues"
    assert linear.main() == linear.main() == 1
    (message, key), = feishu.sent
    assert "Linear 接票停了" in message and "服务不可用" in message
    assert "python3 ~/personal/claude-autowork/common/linear_mcp.py login" in message
    assert dt.date.today().isoformat() in key


def test_cursor_and_page_cap(linear: ModuleType, monkeypatch: pytest.MonkeyPatch) -> None:
    seen = []

    def page(tool: str, args: dict) -> dict:
        seen.append(args.get("cursor"))
        return {"issues": [], "hasNextPage": True, "cursor": str(len(seen))}

    monkeypatch.setattr(linear.linear_mcp, "call", page)
    assert linear.list_ready() == []
    assert seen == [None, "1", "2", "3", "4"]


@pytest.mark.parametrize("quota_hit,save_failure", [(False, False), (True, False), (True, True)])
def test_reconcile_and_retry(linear: ModuleType, fake: FakeLinear, feishu: Any, monkeypatch: pytest.MonkeyPatch,
                             quota_hit: bool, save_failure: bool) -> None:
    monkeypatch.setattr(linear, "alive", lambda pid: False)
    linear.RUNS.mkdir()
    (linear.RUNS / "s.json").write_text(json.dumps({"rc": 1}))
    if quota_hit:
        (linear.RUNS / "s.err").write_text("You've hit your limit")
    record = {"ident": "ENG-12", "status": "running", "sid": "s", "pid": 12, "title": "修复",
              "issue_id": "旧的内部编号", "team": "ENG"}
    state = {"旧记录": record}
    linear.reconcile(state)
    if not quota_hit:
        assert record["status"] == "failed" and "ENG-12" in feishu.sent[0][0]
        return
    assert record["status"] == "quota" and not feishu.sent
    finished = dt.datetime.strptime(record["finished"], "%Y-%m-%d %H:%M:%S")
    assert linear.retry_quota(state, finished) == 0
    fake.spawn.assert_not_called()
    if save_failure:
        fake.failure = "save_issue"
    assert linear.retry_quota(state, finished + dt.timedelta(seconds=linear.quota.RETRY_GAP_S)) == 1
    assert fake.calls[-1] == ("save_issue", {"id": "ENG-12", "labels": ["其他", "READY-for-agent", "agent-working"]})
    assert record["status"] == "running" and fake.spawn.call_count == 1

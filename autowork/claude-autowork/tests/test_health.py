"""daily-digest/health.py：每一类问题都能被查出来，正常时不误报。"""
from __future__ import annotations

import datetime as dt
import json
import os
from pathlib import Path
from types import ModuleType

import pytest

LAUNCHCTL_OK = """gui/501/com.hllqk.x = {
\tactive count = 0
\tpath = /Users/x/Library/LaunchAgents/com.hllqk.x.plist
\tstate = not running
\truns = 16
\tlast exit code = 0
\tproperties = runatload
\tsubsystem = {
\t\tstate = active
\t}
}
"""


def test_parse_launchctl_reads_top_level_only(health: ModuleType) -> None:
    info = health.parse_launchctl(LAUNCHCTL_OK)
    assert info == {"state": "not running", "runs": "16", "last exit code": "0"}


def test_launchd_problems(health: ModuleType) -> None:
    def read(label: str) -> str | None:
        if label == "com.hllqk.work-todo-check":
            return None
        if label == "com.hllqk.work-linear-watch":
            return LAUNCHCTL_OK.replace("last exit code = 0", "last exit code = 1")
        if label == "com.hllqk.work-feishu-chat":
            return LAUNCHCTL_OK  # state = not running
        return LAUNCHCTL_OK

    probs = health.launchd_problems(read)
    assert "com.hllqk.work-feishu-chat" in health.JOBS
    assert "com.hllqk.hands.chat" not in health.JOBS
    assert len(probs) == 3
    assert any("没加载" in p and "待办检查" in p for p in probs)
    assert any("退出码 1" in p for p in probs)
    assert any("飞书聊天" in p for p in probs)
    assert health.launchd_problems(lambda label: LAUNCHCTL_OK.replace("not running", "running")) == []


def touch(p: Path, when: dt.datetime) -> None:
    p.write_text("{}")
    ts = when.timestamp()
    os.utime(p, (ts, ts))


def test_stale_problems(health: ModuleType, tmp_path: Path) -> None:
    now = dt.datetime(2026, 11, 25, 20, 0)
    touch(tmp_path / "reminder-watch.json", now - dt.timedelta(minutes=2))
    touch(tmp_path / "linear-watch.json", now - dt.timedelta(hours=2))
    probs = health.stale_problems(tmp_path, now)
    assert probs == ["Linear 票自动开工已经 120 分钟没跑"]


def test_failed_today(health: ModuleType, tmp_path: Path) -> None:
    (tmp_path / "linear-watch.json").write_text(json.dumps({
        "a": {"status": "failed", "finished": "2026-11-25 10:00:00", "ident": "ABC-1", "sid": "abcdef12xyz"},
        "b": {"status": "failed", "finished": "2026-11-24 10:00:00", "ident": "ABC-2", "sid": "s"},
        "c": {"status": "done", "finished": "2026-11-25 10:00:00", "ident": "ABC-3", "sid": "s"},
    }))
    probs = health.failed_today(tmp_path, "2026-11-25")
    assert probs == ["Linear 票「ABC-1」今天跑失败了（会话 abcdef12）"]


def test_todo_check_problem(health: ModuleType, tmp_path: Path) -> None:
    assert health.todo_check_problem(tmp_path, dt.datetime(2026, 11, 25, 13, 0)) == []
    assert health.todo_check_problem(tmp_path, dt.datetime(2026, 11, 25, 20, 0)) == ["今天 14:00 的待办检查没有出结果"]
    (tmp_path / "todo-check").mkdir()
    (tmp_path / "todo-check" / "2026-11-25.md").write_text("ok")
    assert health.todo_check_problem(tmp_path, dt.datetime(2026, 11, 25, 20, 0)) == []


def test_misc_problems(health: ModuleType, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(health.ek, "find", lambda: None)
    probs = health.misc_problems(tmp_path)
    assert probs == ["读不了提醒：仓库和老位置的 hands-ek 都没有提醒事项权限，跑 tools/hands-ek/bin/hands-ek auth 授权"]
    monkeypatch.setattr(health.ek, "find", lambda: health.ek.BUNDLED)
    assert health.misc_problems(tmp_path) == []
    monkeypatch.setattr(health.ek, "find", lambda: health.ek.LEGACY.resolve())
    assert "老位置" in health.misc_problems(tmp_path)[0]
    assert "auth" in health.misc_problems(tmp_path)[0]


def test_owner_must_be_saved_in_config(health: ModuleType, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("FEISHU_OWNER_OPEN_ID", "ou_environment")
    assert "FEISHU_OWNER_OPEN_ID" in health.config_problems()[0]
    health.config.CONFIG_FILE.write_text('FEISHU_OWNER_OPEN_ID="ou_file"\n')
    assert health.config_problems() == []


def test_todo_check_problem_skips_non_workday(health: ModuleType, tmp_path: Path) -> None:
    assert health.todo_check_problem(tmp_path, dt.datetime(2026, 12, 5, 20, 0)) == []  # 周六不跑，不算缺


def test_holiday_table_problem(health: ModuleType, monkeypatch: pytest.MonkeyPatch) -> None:
    assert health.holiday_table_problem(dt.datetime(2026, 12, 5, 20, 0)) == []  # 2027 已有表
    assert health.holiday_table_problem(dt.datetime(2027, 11, 30, 20, 0)) == []  # 11 月还不查
    assert "2028" in health.holiday_table_problem(dt.datetime(2027, 12, 1, 20, 0))[0]

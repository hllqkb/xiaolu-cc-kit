"""todo-check/remind_due_ai.py：哪些到点的 AI 待办要补建 Mac 提醒。"""
from __future__ import annotations

import datetime as dt
from pathlib import Path
from types import ModuleType

import pytest

NOW = dt.datetime(2026, 12, 3, 14, 30)


def write_memory(root: Path) -> None:
    (root / "board").mkdir(parents=True)
    (root / "MEMORY.md").write_text(
        "# Memory Index\n## 用户本人\n- [x](not-todo.md) — 不在进行中\n"
        "## 进行中：搜索\n- [a](todo-a.md) — a\n- [b](board/ABC-2.md) — b\n- [c](todo-c.md) — c\n- [gone](todo-gone.md) — 文件没了\n",
        encoding="utf-8")
    (root / "not-todo.md").write_text("下一步：做 ｜ 时间：2026-12-01 10:30 ｜ 谁：AI\n", encoding="utf-8")
    (root / "todo-a.md").write_text(
        "---\nname: a\n---\n\n"
        "下一步：核数关票 ｜ 时间：2026-12-03 10:30 ｜ 谁：AI ｜ 票：ABC-1\n"
        "下一步：定开关 ｜ 时间：2026-12-03 10:30 ｜ 谁：用户 ｜ 要你定：开不开 ｜ 票：ABC-1\n"
        "下一步：明天再看 ｜ 时间：2026-12-04 10:30 ｜ 谁：AI\n"
        "下一步：无 ｜ 时间：无 ｜ 谁：无\n\n正文里的 下一步：别读 ｜ 时间：2026-11-01 ｜ 谁：AI\n", encoding="utf-8")
    (root / "board" / "ABC-2.md").write_text("下一步：只写日期 ｜ 时间：2026-12-03 ｜ 谁：AI ｜ 票：ABC-2\n", encoding="utf-8")
    (root / "todo-c.md").write_text("下一步：下午才到 ｜ 时间：2026-12-03 16:30 ｜ 谁：AI\n", encoding="utf-8")


def test_due_ai_reads_only_in_progress_heads(remind: ModuleType, tmp_path: Path) -> None:
    write_memory(tmp_path)
    items = remind.due_ai(tmp_path, NOW)
    assert [(i["file"], i["ticket"], i["step"]) for i in items] == [
        ("todo-a.md", "ABC-1", "核数关票"),
        ("board/ABC-2.md", "ABC-2", "只写日期"),  # 只写日期按 10:30 算
    ]


@pytest.mark.parametrize(("when", "expected"), [
    ("2026-12-03 10:30", dt.datetime(2026, 12, 3, 10, 30)),
    ("2026-12-03", dt.datetime(2026, 12, 3, 10, 30)),
    ("无", None),
    ("2026-13-01", None),
    ("12-03", None),
])
def test_due_at(remind: ModuleType, when: str, expected: dt.datetime | None) -> None:
    assert remind.due_at(when) == expected


def test_plan_skips_covered_and_already_reminded(remind: ModuleType) -> None:
    items = [
        {"file": "todo-a.md", "ticket": "ABC-1", "step": "核数关票", "when": "2026-12-03 10:30"},
        {"file": "todo-b.md", "ticket": "", "step": "看日志", "when": "2026-12-03 10:30"},
        {"file": "todo-abc-3-x.md", "ticket": "", "step": "出方案", "when": "2026-12-01 10:30"},
        {"file": "todo-d.md", "ticket": "ABC-4", "step": "写结论", "when": "2026-12-02 10:30"},
    ]
    titles = ["ABC-1 核数（步骤见待办记忆）", "出方案（见 todo-abc-3-x.md）"]
    done = {remind.key(items[3]): "2026-12-02 14:30:00"}
    assert [i["file"] for i in remind.plan(items, titles, done)] == ["todo-b.md"]


def test_plan_caps_new_reminders(remind: ModuleType) -> None:
    items = [{"file": f"todo-{n}.md", "ticket": "", "step": "做", "when": "2026-12-03"} for n in range(20)]
    assert len(remind.plan(items, [], {})) == remind.MAX_NEW


def test_title_points_at_memory_file(remind: ModuleType) -> None:
    t = remind.title({"file": "board/ABC-2.md", "ticket": "ABC-2", "step": "只写日期", "when": "2026-12-03"})
    assert t.startswith("ABC-2 只写日期")
    assert "ABC-2.md" in t

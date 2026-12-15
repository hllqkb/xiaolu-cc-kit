"""无人值守会话的提示词：共用开头必须拼上，模块提示词只写和全局 CLAUDE.md 不同的。"""
from __future__ import annotations

from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
HEADER = ROOT / "common" / "headless-prompt.md"
SCRIPTS = ["reminder/worker.sh", "linear/worker.sh", "todo-check/run.sh"]
MODULE_PROMPTS = ["reminder/prompt.md", "linear/prompt.md", "todo-check/prompt.md"]
MAX_LINES = 25

# 全局 CLAUDE.md 已有的规矩和共用「不做」清单不在模块提示词里重抄。
BANNED = [
    "替代 hands",
    "hands 已停",
    "linear-via-codex-mcp",
    "对齐远端",
    "交给 codex exec 读",
    "checkout / switch / reset / pull",
    "不用 emoji",
]


@pytest.mark.parametrize("script", SCRIPTS)
def test_script_prepends_shared_header(script: str) -> None:
    text = (ROOT / script).read_text(encoding="utf-8")
    prompt_lines = [line for line in text.splitlines() if line.startswith('PROMPT="$(cat ')]
    assert len(prompt_lines) == 1
    assert '"$ROOT/common/headless-prompt.md"' in prompt_lines[0]


def test_header_has_stop_list() -> None:
    text = HEADER.read_text(encoding="utf-8")
    for item in ["合并高风险 PR", "Slack", "Statsig", "删数据", "花钱", "checkout / switch / reset / pull"]:
        assert item in text


def test_header_lets_low_risk_prs_merge() -> None:
    """低中风险 PR 过了 CI 和审查由会话自己合并，不停下等本人说「合并」。"""
    text = HEADER.read_text(encoding="utf-8")
    assert "CI 和审查都过了就合并" in text
    assert "合并 PR；" not in text


@pytest.mark.parametrize("prompt", MODULE_PROMPTS)
def test_module_prompt_is_short_and_not_duplicated(prompt: str) -> None:
    text = (ROOT / prompt).read_text(encoding="utf-8")
    assert len([line for line in text.splitlines() if line.strip()]) <= MAX_LINES
    for phrase in BANNED:
        assert phrase not in text, f"{prompt} 里有「{phrase}」"


def test_reminder_prompt_fixes_broken_due_year() -> None:
    """年份写坏的提醒（12192 年这种）要改回原定日期，不能只汇报让本人手改。"""
    text = (ROOT / "reminder/prompt.md").read_text(encoding="utf-8")
    assert "年份不是四位数" in text
    assert "op 提醒事项 defer" in text

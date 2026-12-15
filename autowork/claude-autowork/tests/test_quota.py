"""common/quota.py：认出额度用完、同一窗口只发一次飞书。"""
from __future__ import annotations

from pathlib import Path
from typing import Any

from common import quota

LIMIT = "You've hit your 5-hour limit · resets 3:10pm (Asia/Shanghai)"


def test_hit() -> None:
    assert quota.hit(f"Permission allow rule ...\n{LIMIT}\n") == LIMIT
    assert quota.hit("Claude AI usage limit reached|1764140000") is not None
    assert quota.hit("退出码 1\nsomething else") is None


def test_hit_files_skips_missing(tmp_path: Path) -> None:
    out = tmp_path / "a.out"
    out.write_text(LIMIT)
    assert quota.hit_files(tmp_path / "missing.err", out) == LIMIT
    assert quota.hit_files(tmp_path / "missing.err") is None


def test_alert_once_per_window(feishu: Any) -> None:
    assert quota.alert(LIMIT, "提醒「a」")
    assert not quota.alert(LIMIT, "提醒「b」")  # 同一句原话不重复发
    assert quota.alert(LIMIT.replace("3:10pm", "8:10pm"), "提醒「c」")  # 下一个窗口再发
    assert len(feishu.sent) == 2 and "提醒「a」" in feishu.sent[0][0]
    assert all(key and len(key) <= 50 for _, key in feishu.sent)


def test_main_exit_codes(tmp_path: Path, feishu: Any) -> None:
    out = tmp_path / "x.out"
    out.write_text("nothing")
    assert quota.main(["src", str(out)]) == 1 and feishu.sent == []
    out.write_text(LIMIT)
    assert quota.main(["src", str(out)]) == 0 and len(feishu.sent) == 1

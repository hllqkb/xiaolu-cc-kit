"""common/workday.py：周末、节假日、调休。"""
from __future__ import annotations

import datetime as dt

import pytest

from common import workday


@pytest.mark.parametrize(("day", "expected"), [
    ("2026-12-04", True),   # 周五
    ("2026-12-05", False),  # 周六
    ("2026-12-07", True),   # 周一
    ("2027-01-01", False),  # 元旦
    ("2027-01-31", True),   # 周日调休上班
    ("2027-02-08", False),  # 春节周一
    ("2027-06-09", False),  # 端午周三
    ("2027-10-09", True),   # 周六调休上班
])
def test_is_workday(day: str, expected: bool) -> None:
    assert workday.is_workday(dt.date.fromisoformat(day)) is expected


def test_next_workday() -> None:
    assert workday.next_workday(dt.date(2026, 12, 5)) == dt.date(2026, 12, 7)
    assert workday.next_workday(dt.date(2026, 12, 7)) == dt.date(2026, 12, 7)
    assert workday.next_workday(dt.date(2027, 2, 5)) == dt.date(2027, 2, 14)  # 春节后周日调休

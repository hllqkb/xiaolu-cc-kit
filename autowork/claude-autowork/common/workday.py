"""中国大陆法定节假日和调休：判断哪天是工作日。

表按国务院办公厅每年 11 月发的下一年安排补（daily-digest/health.py 每年 12 月查下一年有没有表）。
没有表的年份只按周六周日算。2026 年 12 月没有节假日，表从 2027 年起。
"""
from __future__ import annotations

import datetime as dt

# 国办发明电〔2026〕10 号，2026-11-05，https://www.gov.cn/zhengce/content/202611/content_7085101.htm
_HOLIDAY_RANGES = {
    2027: [("2027-01-01", "2027-01-03"), ("2027-02-05", "2027-02-13"), ("2027-04-03", "2027-04-05"),
           ("2027-05-01", "2027-05-05"), ("2027-06-09", "2027-06-09"), ("2027-09-15", "2027-09-15"),
           ("2027-10-01", "2027-10-07")],
}
_MAKEUP_WORKDAYS = {
    2027: ["2027-01-31", "2027-02-14", "2027-05-08", "2027-09-26", "2027-10-09"],
}

YEARS = frozenset(_HOLIDAY_RANGES)


def _expand(ranges: list[tuple[str, str]]) -> set[dt.date]:
    days: set[dt.date] = set()
    for start, end in ranges:
        d, last = dt.date.fromisoformat(start), dt.date.fromisoformat(end)
        while d <= last:
            days.add(d)
            d += dt.timedelta(days=1)
    return days


HOLIDAYS = frozenset(d for ranges in _HOLIDAY_RANGES.values() for d in _expand(ranges))
MAKEUP_WORKDAYS = frozenset(dt.date.fromisoformat(s) for days in _MAKEUP_WORKDAYS.values() for s in days)


def is_workday(d: dt.date) -> bool:
    if d in MAKEUP_WORKDAYS:
        return True
    if d in HOLIDAYS:
        return False
    return d.weekday() < 5


def next_workday(d: dt.date) -> dt.date:
    """d 当天或之后的第一个工作日。"""
    while not is_workday(d):
        d += dt.timedelta(days=1)
    return d


if __name__ == "__main__":
    # shell 入口用：今天是工作日打印 on，否则 off
    print("on" if is_workday(dt.date.today()) else "off")

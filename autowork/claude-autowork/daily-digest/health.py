#!/usr/bin/env python3
"""自检：这套自动化今天有没有出问题（2026-11-25 加；12-04 起 20:00 只跑它，有问题才发飞书）。

不经模型，只读本机状态，每发现一个问题打印一行；全部正常打印「自检：全部正常」。退出码永远是 0，
run.sh 按输出决定发不发。机制见 CURRENT.md。

    python3 health.py            # 打印结果
"""
from __future__ import annotations

import datetime as dt
import json
import os
import re
import subprocess
import sys
from collections.abc import Callable
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from common import config, ek, workday  # noqa: E402

STATE = ROOT / "state"

# 要在跑的 launchd 任务：label -> 中文名
JOBS = {
    "com.hllqk.work-linear-watch": "Linear 票自动开工",
    "com.hllqk.work-reminder-watch": "提醒到点处理",
    "com.hllqk.work-todo-check": "14:00 待办检查",
    "com.hllqk.work-daily-digest": "20:00 自检",
    "com.hllqk.work-feishu-chat": "飞书聊天",
}
# 每次运行都会写状态文件的轮询任务：状态文件 -> (中文名, 允许多久没更新)
FRESH = {
    "reminder-watch.json": ("提醒到点处理", dt.timedelta(minutes=10)),
    "linear-watch.json": ("Linear 票自动开工", dt.timedelta(minutes=15)),
}
BIG_BYTES = 500 * 1024 * 1024


def parse_launchctl(text: str) -> dict[str, str]:
    """从 `launchctl print` 的输出里取顶层的 state、runs、last exit code。"""
    out: dict[str, str] = {}
    for key in ("state", "runs", "last exit code"):
        m = re.search(rf"^\t{re.escape(key)} = (.+)$", text, re.M)
        if m:
            out[key] = m.group(1).strip()
    return out


def launchd_problems(read: Callable[[str], str | None]) -> list[str]:
    """read(label) 返回 `launchctl print` 的输出，没加载返回 None。"""
    probs = []
    for label, name in JOBS.items():
        text = read(label)
        if text is None:
            probs.append(f"{name}（{label}）没加载")
            continue
        info = parse_launchctl(text)
        code = info.get("last exit code", "")
        if code and code not in ("0", "(never exited)"):
            probs.append(f"{name}上次退出码 {code}")
        if label == "com.hllqk.work-feishu-chat" and info.get("state") != "running":
            probs.append(f"{name}没在跑（state={info.get('state', '?')}），飞书发消息不会回")
    return probs


def stale_problems(state: Path, now: dt.datetime) -> list[str]:
    probs = []
    for fname, (name, limit) in FRESH.items():
        p = state / fname
        if not p.exists():
            probs.append(f"{name}的状态文件 {fname} 不存在")
            continue
        age = now - dt.datetime.fromtimestamp(p.stat().st_mtime)
        if age > limit:
            probs.append(f"{name}已经 {int(age.total_seconds() // 60)} 分钟没跑")
    return probs


def failed_today(state: Path, today: str) -> list[str]:
    probs = []
    for fname, name in (("reminder-watch.json", "提醒"), ("linear-watch.json", "Linear 票")):
        try:
            entries = json.loads((state / fname).read_text())
        except (FileNotFoundError, json.JSONDecodeError):
            continue
        for e in entries.values():
            if e.get("status") == "failed" and str(e.get("finished", "")).startswith(today):
                what = e.get("ident") or str(e.get("title", ""))[:30]
                probs.append(f"{name}「{what}」今天跑失败了（会话 {str(e.get('sid', ''))[:8]}）")
    return probs


def todo_check_problem(state: Path, now: dt.datetime) -> list[str]:
    if now.time() < dt.time(14, 30) or not workday.is_workday(now.date()):  # 非工作日不跑
        return []
    if not (state / "todo-check" / f"{now:%Y-%m-%d}.md").exists():
        return ["今天 14:00 的待办检查没有出结果"]
    return []


def holiday_table_problem(now: dt.datetime) -> list[str]:
    """国务院每年 11 月发下一年节假日安排；12 月还没补进 common/workday.py 就提醒。"""
    if now.month == 12 and now.year + 1 not in workday.YEARS:
        return [f"common/workday.py 还没有 {now.year + 1} 年的节假日表，按国务院通知补上"]
    return []


def config_problems() -> list[str]:
    if not config.read_file().get("FEISHU_OWNER_OPEN_ID", "").strip():
        return ["~/.config/claude-autowork/config.env 缺少 FEISHU_OWNER_OPEN_ID，请填写本人的飞书 open_id"]
    return []


def misc_problems(root: Path) -> list[str]:
    probs = []
    path = ek.find()
    if path is None:
        probs.append("读不了提醒：仓库和老位置的 hands-ek 都没有提醒事项权限，跑 tools/hands-ek/bin/hands-ek auth 授权")
    elif path == ek.LEGACY.resolve():
        probs.append("正在用老位置的 hands-ek；请跑 tools/hands-ek/bin/hands-ek auth，为仓库那份授权后迁移")
    for d in ("state", "logs"):
        size = sum(f.stat().st_size for f in (root / d).rglob("*") if f.is_file()) if (root / d).exists() else 0
        if size > BIG_BYTES:
            probs.append(f"{d}/ 已经 {size // (1024 * 1024)} MB，该清理了")
    return probs


def launchctl_print(label: str) -> str | None:
    r = subprocess.run(["launchctl", "print", f"gui/{os.getuid()}/{label}"], capture_output=True, text=True, timeout=30)
    return r.stdout if r.returncode == 0 else None


def check(now: dt.datetime | None = None) -> list[str]:
    now = now or dt.datetime.now()
    return (launchd_problems(launchctl_print) + stale_problems(STATE, now) + failed_today(STATE, f"{now:%Y-%m-%d}")
            + todo_check_problem(STATE, now) + holiday_table_problem(now) + config_problems() + misc_problems(ROOT))


def main() -> int:
    try:
        probs = check()
    except Exception as err:  # noqa: BLE001
        probs = [f"自检脚本自己出错了：{err}"]
    if probs:
        print(f"自检：{len(probs)} 个问题")
        for p in probs:
            print(f"- {p}")
    else:
        print("自检：全部正常")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

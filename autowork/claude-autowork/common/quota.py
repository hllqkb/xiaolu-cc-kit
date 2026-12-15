"""Claude 额度用完：认出来、马上发飞书（2026-11-26 用户要：卡在额度上要马上告诉我，我换个账号就行）。

用法（worker 里 claude -p 失败后调）：python3 common/quota.py <卡住的是什么> <输出文件>...
认出额度用完就发一条飞书（同一个额度窗口只发一次）、打印那行原话、退出 0；不是额度问题退出 1。
watch.py 用 hit_files() 判断失败是不是额度造成的：不算重试次数，隔 RETRY_GAP_S 再试，换了账号就能跑通。
"""
from __future__ import annotations

import datetime as dt
import hashlib
import json
import sys
from pathlib import Path

if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from common import feishu

ROOT = Path(__file__).resolve().parent.parent
STATE = ROOT / "state" / "quota.json"
RETRY_GAP_S = 10 * 60
# claude -p 额度用完时的原话，例：You've hit your 5-hour limit · resets 3:10pm (Asia/Shanghai)
MARKERS = ("You've hit your", "usage limit reached")


def hit(text: str) -> str | None:
    """返回额度用完的那行原话；没有就 None。"""
    for line in text.splitlines():
        if any(m in line for m in MARKERS):
            return line.strip()[:160]
    return None


def hit_files(*paths: Path) -> str | None:
    for path in paths:
        try:
            line = hit(Path(path).read_text(errors="replace"))
        except FileNotFoundError:
            continue
        if line:
            return line
    return None


def alert(line: str, source: str) -> bool:
    """同一句额度原话（同一个恢复时间）当天只发一次；发出去返回 True。发失败不记，下次再发。"""
    key = "quota-" + hashlib.sha1(f"{dt.date.today()}|{line}".encode()).hexdigest()[:16]
    try:
        state = json.loads(STATE.read_text())
    except (FileNotFoundError, json.JSONDecodeError):
        state = {}
    if state.get("notified") == key:
        return False
    feishu.send_markdown(
        f"Claude 额度用完了：{line}\n"
        f"先卡住的是：{source}\n"
        "换账号：终端里 claude 跑 /login 换个账号就行，自动任务用钥匙串里 /login 的账号。"
        "config.env 里要是配了 CLAUDE_CODE_OAUTH_TOKEN，它会盖过 /login，得改那里或注释掉。\n"
        f"任务都留着：到点的提醒和 Linear 票每 {RETRY_GAP_S // 60} 分钟自动重试，"
        "不算失败次数，换好账号就接着跑；14:00 待办检查不会自己重跑。",
        idempotency_key=key)
    STATE.parent.mkdir(parents=True, exist_ok=True)
    STATE.write_text(json.dumps({"notified": key, "line": line, "at": f"{dt.datetime.now():%F %T}"},
                                ensure_ascii=False))
    return True


def main(argv: list[str]) -> int:
    if len(argv) < 2:
        print("用法：quota.py <卡住的是什么> <输出文件>...", file=sys.stderr)
        return 2
    line = hit_files(*(Path(p) for p in argv[1:]))
    if not line:
        return 1
    print(line)
    try:
        alert(line, argv[0])
    except Exception as err:  # noqa: BLE001
        print(f"飞书发送失败：{err}", file=sys.stderr)
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))

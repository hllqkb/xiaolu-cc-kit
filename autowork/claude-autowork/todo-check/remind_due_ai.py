#!/usr/bin/env python3
"""14:00 待办检查跑完后：「谁：AI」、时间已到、提醒事项里又没有对应提醒的待办，补建一条 Mac 提醒。机制见 CURRENT.md。

为什么（2026-12-02）：claude-autowork 只按 Mac 提醒起无人值守会话；待办记忆第一行写了「谁：AI」和时间、却没建提醒的，
到点没有任何东西去做，14:00 检查只会报「过期没人接」（12-02 那天报了 6 份）。

- 待办来源：记忆主索引 MEMORY.md 里标题含「进行中」的节链接的文件，读开头连续的固定首行
  「下一步：… ｜ 时间：… ｜ 谁：…」（格式见 ~/.claude/skills/todo-and-reminders/SKILL.md）。
- 算「已有提醒」：没完成的提醒标题里有这份记忆的文件名，或有这一行的票号。
- 同一行（文件 + 时间 + 下一步）只补建一次，记在 state/todo-check/reminded.json；第一行没改、提醒做完了也不再建，
  照旧由 14:00 检查报过期。
- 一次最多建 MAX_NEW 条，到点时间是现在，reminder-watch 下一分钟就接。

用法: remind_due_ai.py [--out <结果文件>] [--dry-run]；建了的追加到结果文件末尾，跟着飞书发出去。
"""
from __future__ import annotations

import argparse
import datetime as dt
import json
import re
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
STATE = ROOT / "state" / "todo-check" / "reminded.json"
MEMORY = Path.home() / ".claude" / "todo-memory"
MAX_NEW = 8
DEFAULT_TIME = "10:30"  # 时间只写了日期的，按这个钟点算到没到

LINK = re.compile(r"\]\(([^)\s]+\.md)\)")
WHEN = re.compile(r"^(20\d\d-\d{2}-\d{2})(?: (\d{1,2}:\d{2}))?$")
TICKET = re.compile(r"(?<![A-Z])[A-Z]{2,6}-\d+")

sys.path.insert(0, str(ROOT))
from common import ek  # noqa: E402


def todo_files(index_text: str) -> list[str]:
    """主索引里「进行中」节链接的文件（相对记忆目录），按出现顺序去重。"""
    out: list[str] = []
    on = False
    for line in index_text.splitlines():
        if line.startswith("#"):
            on = "进行中" in line
        elif on:
            out += [f for f in LINK.findall(line) if f not in out]
    return out


def heads(text: str) -> list[dict[str, str]]:
    """开头连续的固定首行，每行一个 dict（下一步、时间、谁、票……）；不是这个格式就停。"""
    lines = text.splitlines()
    if lines and lines[0].strip() == "---":
        for i in range(1, len(lines)):
            if lines[i].strip() == "---":
                lines = lines[i + 1:]
                break
    out: list[dict[str, str]] = []
    for ln in (x.strip() for x in lines if x.strip()):
        if not ln.startswith("下一步"):
            break
        parts = [p.strip() for p in ln.split("｜")]
        if len(parts) < 3:
            break
        f = {"下一步": re.sub(r"^下一步[：:]\s*", "", parts[0])}
        for p in parts[1:]:
            k, _, v = p.partition("：")
            f[k.strip()] = v.strip()
        out.append(f)
    return out


def due_at(when: str) -> dt.datetime | None:
    m = WHEN.match(when or "")
    if not m:
        return None
    try:
        return dt.datetime.strptime(f"{m.group(1)} {m.group(2) or DEFAULT_TIME}", "%Y-%m-%d %H:%M")
    except ValueError:
        return None


def due_ai(memory: Path, now: dt.datetime) -> list[dict[str, str]]:
    """到点的「谁：AI」待办，每条 {file, ticket, step, when}。"""
    out: list[dict[str, str]] = []
    for rel in todo_files((memory / "MEMORY.md").read_text(encoding="utf-8", errors="replace")):
        path = memory / rel
        if not path.is_file():
            continue
        for f in heads(path.read_text(encoding="utf-8", errors="replace")):
            if f.get("谁") != "AI" or f["下一步"].startswith("无"):
                continue
            at = due_at(f.get("时间", ""))
            if not at or at > now:
                continue
            tk = TICKET.search(f.get("票", "")) or TICKET.search(f["下一步"])
            out.append({"file": rel, "ticket": tk.group(0) if tk else "", "step": f["下一步"], "when": f.get("时间", "")})
    return out


def covered(item: dict[str, str], titles: list[str]) -> bool:
    stem = Path(item["file"]).stem
    return any(stem in t or (item["ticket"] and item["ticket"] in t) for t in titles)


def key(item: dict[str, str]) -> str:
    return f"{item['file']}|{item['when']}|{item['step'][:80]}"


def title(item: dict[str, str]) -> str:
    step = item["step"] if len(item["step"]) <= 50 else item["step"][:50] + "…"
    head = f"{item['ticket']} " if item["ticket"] and item["ticket"] not in step else ""
    return f"{head}{step}（14:00 补建，步骤见待办记忆 {Path(item['file']).name}）"


def plan(items: list[dict[str, str]], titles: list[str], done: dict[str, str]) -> list[dict[str, str]]:
    """要补建的：没有对应提醒、这一行没补建过；最多 MAX_NEW 条。"""
    return [it for it in items if not covered(it, titles) and key(it) not in done][:MAX_NEW]


def load_state() -> dict[str, str]:
    try:
        return json.loads(STATE.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--out", type=Path)
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args()
    now = dt.datetime.now()
    hands_ek = ek.find()
    if hands_ek is None:
        print("找不到有提醒事项权限的 hands-ek，这次不补建", file=sys.stderr)
        return 1
    res = subprocess.run([str(hands_ek), "open", ek.LIST], capture_output=True, text=True, timeout=60)
    if res.returncode != 0:
        print(f"hands-ek open 失败：{res.stderr.strip()}", file=sys.stderr)
        return 1
    titles = [json.loads(ln).get("title", "") for ln in res.stdout.splitlines() if ln.strip()]
    done = load_state()
    todo = plan(due_ai(MEMORY, now), titles, done)
    made: list[str] = []
    for it in todo:
        t = title(it)
        if args.dry_run:
            made.append(t)
            continue
        r = subprocess.run([str(hands_ek), "add", ek.LIST, t, str(now.year), str(now.month), str(now.day),
                            str(now.hour), str(now.minute)], capture_output=True, text=True, timeout=60)
        if r.returncode != 0:
            print(f"建提醒失败（{it['file']}）：{r.stderr.strip()}", file=sys.stderr)
            continue
        done[key(it)] = f"{now:%F %T}"
        made.append(t)
    if not args.dry_run and made:
        STATE.parent.mkdir(parents=True, exist_ok=True)
        STATE.write_text(json.dumps(done, ensure_ascii=False, indent=1), encoding="utf-8")
    print("\n".join(made) or "没有要补建的提醒")
    if made and args.out and args.out.is_file() and not args.dry_run:
        with args.out.open("a", encoding="utf-8") as fh:
            fh.write(f"\n补建了 {len(made)} 条 Mac 提醒，到点的 AI 待办交给提醒会话做：\n" + "\n".join(f"- {t}" for t in made) + "\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())

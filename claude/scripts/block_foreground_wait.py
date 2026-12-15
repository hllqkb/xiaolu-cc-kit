#!/usr/bin/env python3
"""PreToolUse hook (Bash): refuse foreground waiting -- polling loops, long sleeps, CI/k8s watch commands.

A session blocked in the foreground can do nothing else; 2026-11-21..24 sessions spent ~9.7 h this way.
Commands sent with run_in_background are allowed (the session is notified when they exit).
Exit 2 blocks the call and tells the model why; any error in this script lets the call through.
"""
import json
import re
import sys

KW = r"(?:^|[;&|\n(]|\bdo|\bthen)\s*"  # shell keyword position, so 'until' inside a message string is not matched
SLEEP_MIN_S = 10

REASON = (
    "已拦截：前台等待（{what}）。用户定的规矩：不许干等。"
    "改法：把这条命令用 run_in_background 放后台跑，它结束时会自动通知你，期间先做不依赖它的活；"
    "等 CI 就后台跑 `gh pr checks <PR> --watch`。10 秒以内的短 sleep 不拦。"
)


def sleep_seconds(token: str) -> float:
    m = re.fullmatch(r"(\d+(?:\.\d+)?)([smhd]?)", token)
    if not m:
        return 0.0
    return float(m.group(1)) * {"": 1, "s": 1, "m": 60, "h": 3600, "d": 86400}[m.group(2)]


def strip_text(cmd: str) -> str:
    """Drop heredoc bodies and quoted strings: words like 'until' in commit messages or code are not shell."""
    cmd = re.sub(r"<<-?\s*['\"]?(\w+)['\"]?([^\n]*)\n.*?\n\s*\1\b", r"<<\1\2", cmd, flags=re.S)
    cmd = re.sub(r"'[^']*'", "''", cmd)
    return re.sub(r'"(?:\\.|[^"\\])*"', '""', cmd)


def find_wait(cmd: str) -> str | None:
    cmd = strip_text(cmd)
    if re.search(KW + r"until\s[^\n]*?[;\n]\s*do\b", cmd):
        return "until 轮询循环"
    if re.search(KW + r"while\s[^\n]*?[;\n]\s*do\b", cmd) and re.search(r"\bsleep\s", cmd):
        return "while + sleep 轮询循环"
    for m in re.finditer(KW + r"sleep\s+(\d+(?:\.\d+)?[smhd]?)\b", cmd):
        if sleep_seconds(m.group(1)) >= SLEEP_MIN_S:
            return f"sleep {m.group(1)}"
    if re.search(r"\bgh\s+pr\s+checks\b[^\n;&|]*--watch", cmd):
        return "gh pr checks --watch"
    if re.search(r"\bgh\s+run\s+watch\b", cmd):
        return "gh run watch"
    if re.search(r"\bkubectl\b[^\n;&|]*\s(?:-w|--watch)\b", cmd):
        return "kubectl --watch"
    return None


def main() -> None:
    try:
        data = json.loads(sys.stdin.read() or "{}")
        tool_input = data.get("tool_input") or {}
        if tool_input.get("run_in_background"):
            return
        what = find_wait(str(tool_input.get("command", "")))
    except Exception:
        return
    if what:
        print(REASON.format(what=what), file=sys.stderr)
        sys.exit(2)


if __name__ == "__main__":
    main()

"""给本人发飞书：python3 common/feishu.py <text> <idempotency_key>。"""
from __future__ import annotations

import argparse
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from common import config


def send_markdown(text: str, idempotency_key: str | None = None) -> str:
    open_id = (config.get("FEISHU_OWNER_OPEN_ID") or "").strip()
    if not open_id:
        raise RuntimeError("FEISHU_OWNER_OPEN_ID 未设置，请填写 ~/.config/claude-autowork/config.env")
    lark = shutil.which("lark-cli") or "/opt/homebrew/bin/lark-cli"
    env = dict(os.environ, PATH="/opt/homebrew/bin:/usr/local/bin:/usr/bin:/bin",
               LARKSUITE_CLI_NO_UPDATE_NOTIFIER="1", LARKSUITE_CLI_NO_SKILLS_NOTIFIER="1")
    cmd = [lark, "im", "+messages-send", "--as", "bot", "--user-id", open_id, "--markdown", text]
    if idempotency_key:
        cmd += ["--idempotency-key", idempotency_key[:50]]
    proc = subprocess.run(cmd, capture_output=True, text=True, timeout=60, env=env)
    try:
        result = json.loads(proc.stdout or "{}")
    except json.JSONDecodeError:
        result = {}
    message_id = (result.get("data") or {}).get("message_id")
    if proc.returncode != 0 or not result.get("ok") or not message_id:
        raise RuntimeError(f"飞书发送失败（rc={proc.returncode}）：{(proc.stdout or proc.stderr)[:300]}")
    return message_id


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="给配置的本人发飞书 Markdown")
    parser.add_argument("text")
    parser.add_argument("idempotency_key")
    args = parser.parse_args(argv)
    try:
        print(send_markdown(args.text, idempotency_key=args.idempotency_key))
    except Exception as err:
        print(f"飞书发送失败：{err}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

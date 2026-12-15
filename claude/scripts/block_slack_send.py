#!/usr/bin/env python3
"""PreToolUse hook: refuse a command, or a file write, that would send a Slack message.

The owner sends Slack messages himself by pressing Enter in Slack. An AI session may save a draft or paste the
text into the input box, never send it, not even after he replies 「发」. Caught here, in a Bash command or in what Write / Edit / MultiEdit /
NotebookEdit would put in a file (a script written now and run later):
- a browser script (playwright, puppeteer, ...) on Slack that presses Enter or clicks a send button;
- an HTTP call to Slack's message-posting API (chat.postMessage / scheduleMessage / postEphemeral / meMessage,
  incoming webhooks).
Exit 2 blocks the call and tells the model why.
"""
from __future__ import annotations

import json
import os
import re
import sys

SLACK_PAGE = re.compile(r"slack\.com|data-qa=[\\\"']*message_input|ql-editor|texty_|message_container", re.I)
PRESS_ENTER = re.compile(r"""press\s*\(\s*[\\"'`]+(?:Enter|Return|NumpadEnter)[\\"'`]+""", re.I)
SEND_CLICK = re.compile(r"texty_send_button|send_button|aria-label=[\\\"']*(?:Send|发送)|button\[[^\]]*(?:send|发送)", re.I)
SLACK_API = re.compile(r"slack\.com/api/chat\.(?:postMessage|scheduleMessage|postEphemeral|meMessage)|hooks\.slack\.com/services/", re.I)

REASON = ("已拦截：{what}会发出 Slack 消息。用户定的规矩：Slack 消息一律由用户自己在 Slack 里按回车发，"
          "AI 只能存成草稿（slack_send_message_draft）或把原文粘进输入框后停手，用户回「发」也一样。"
          "请改成只粘贴、不按回车不点发送，然后告诉用户草稿放在哪个对话。"
          " (Blocked: this would send a Slack message; paste the text or save a draft, never send.)")



def blocked(text: str) -> bool:
    if SLACK_API.search(text):
        return True
    if not SLACK_PAGE.search(text):
        return False
    # Shift+Enter is a line break in Slack's composer, not a send
    enter = [m for m in PRESS_ENTER.finditer(text) if "shift" not in text[max(0, m.start() - 20):m.end()].lower()]
    return bool(enter) or bool(SEND_CLICK.search(text))


def written(tool: str, inp: dict) -> str:
    """The text a file tool would write: the whole file for Write, the new pieces for the edit tools."""
    if tool == "Write":
        return str(inp.get("content") or "")
    if tool == "Edit":
        return str(inp.get("new_string") or "")
    if tool == "MultiEdit":
        return "\n".join(str(e.get("new_string") or "") for e in inp.get("edits") or [] if isinstance(e, dict))
    if tool == "NotebookEdit":
        return str(inp.get("new_source") or "")
    return ""


def main() -> int:
    try:
        data = json.load(sys.stdin)
    except (json.JSONDecodeError, ValueError):
        return 0
    tool, inp = data.get("tool_name"), data.get("tool_input") or {}
    if tool == "Bash":
        text, what = str(inp.get("command") or ""), "这条命令"
    else:
        target = str(inp.get("file_path") or inp.get("notebook_path") or "")
        if target and os.path.realpath(os.path.expanduser(target)) == os.path.realpath(__file__):
            return 0  # this script spells out the patterns it looks for; editing it is not sending anything
        text, what = written(str(tool), inp), "要写进文件的这段脚本一执行就"
    if text and blocked(text):
        print(REASON.format(what=what), file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())

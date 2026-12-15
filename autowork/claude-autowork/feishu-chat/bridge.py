#!/usr/bin/env python3
"""飞书聊天：只接本人的私聊，顺序交给 Claude。机制见 CURRENT.md。"""
from __future__ import annotations

import datetime as dt
import fcntl
import json
import os
import queue
import shutil
import signal
import subprocess
import sys
import threading
import time
import uuid
from collections.abc import Callable
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
sys.path.insert(0, str(ROOT))
from common import config  # noqa: E402

STATE = ROOT / "state" / "feishu-chat"
LARK = shutil.which("lark-cli") or "/opt/homebrew/bin/lark-cli"
CLAUDE = config.get("CLAUDE_BIN") or str(Path.home() / ".local/bin/claude")
CWD = Path(config.get("SESSION_CWD") or str(Path.home() / "workspace")).expanduser()
# Claude Code 按工作目录给记忆目录起名：/Users/x/workspace -> -Users-x-workspace
ADD_DIRS = [Path.home() / p for p in (
    "agent-worktrees", "code", f".claude/projects/{str(CWD).replace('/', '-')}/memory",
)]
LARK_TIMEOUT_S = 60
TURN_TIMEOUT_S = 30 * 60
RECONNECT_S = 10
MAX_REPLY = 12000
SEEN_KEEP = 500
HISTORY_KEEP = 400
CONTEXT_PUSHES = 5
PUSH_CHARS = 4000
LOOKBACK_FIRST_H = 2
LOOKBACK_MAX_H = 12
NEW_HINT_USD = 5.0
NEW_WORDS = ("/new", "新对话", "重新开始")
NEW_REPLY = "好，开了个新对话，前面的上下文不带了。"
TIMEOUT_REPLY = "这条跑了 30 分钟没跑完，已停。可以再说一次，或者拆小一点。"
DISALLOWED_TOOLS = (
    "mcp__claude_ai_Slack__slack_send_message", "mcp__claude_ai_Slack__slack_schedule_message",
    "mcp__claude-in-chrome", "mcp__Claude_Browser", "mcp__jianying", "mcp__claude_ai_Claude_Docs",
    "mcp__claude_ai_Meetings", "mcp__claude_ai_Claude_Data",
    "Bash(git push --force *)", "Bash(git push -f *)", "Bash(git push --force-with-lease *)",
    "Bash(git push --delete *)", "Bash(gh repo delete *)", "Bash(gh release delete *)",
    "Bash(gh api -X DELETE *)", "Bash(gh api --method DELETE *)", "Bash(rm -rf *)",
    "Bash(rm -fr *)", "Bash(rm -r *)", "Bash(gh pr merge *)",
)


def log(msg: str) -> None:
    print(f"[{dt.datetime.now():%F %T}] {msg}", flush=True)


def read_json(path: Path) -> dict:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {}
    except (FileNotFoundError, json.JSONDecodeError):
        return {}


def write_json(path: Path, data: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")
    tmp.replace(path)


def lark_env() -> dict[str, str]:
    return dict(os.environ, LARKSUITE_CLI_NO_UPDATE_NOTIFIER="1", LARKSUITE_CLI_NO_SKILLS_NOTIFIER="1")


def run_lark(args: list[str]) -> subprocess.CompletedProcess[str]:
    return subprocess.run([LARK, *args], stdin=subprocess.DEVNULL, capture_output=True,
                          text=True, timeout=LARK_TIMEOUT_S, env=lark_env())


def claude_env() -> dict[str, str]:
    """launchd 不读 ~/.zshrc：config.env 里配了 CLAUDE_CODE_OAUTH_TOKEN 就带上，和终端用同一个账号。"""
    env = dict(os.environ)
    token = config.get("CLAUDE_CODE_OAUTH_TOKEN")
    if token:
        env["CLAUDE_CODE_OAUTH_TOKEN"] = token
    return env


def run_claude(cmd: list[str], cwd: Path, timeout_s: int) -> subprocess.CompletedProcess[str]:
    with subprocess.Popen(cmd, cwd=cwd, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                          stderr=subprocess.PIPE, text=True, start_new_session=True, env=claude_env()) as proc:
        try:
            stdout, stderr = proc.communicate(timeout=timeout_s)
        except subprocess.TimeoutExpired:
            # Claude 和它启动的子进程一起停，不能只杀入口进程。
            try:
                os.killpg(proc.pid, signal.SIGKILL)
            except ProcessLookupError:
                pass
            proc.communicate()
            raise
        return subprocess.CompletedProcess(cmd, proc.returncode, stdout, stderr)


def _ms(value: object) -> int:
    try:
        return int(str(value))
    except (TypeError, ValueError):
        return 0


def _iso(ms: int) -> str:
    return dt.datetime.fromtimestamp(ms / 1000, tz=dt.timezone.utc).astimezone().isoformat(timespec="seconds")


def _clip(text: str) -> str:
    text = text.strip()
    return text if len(text) <= PUSH_CHARS else text[:PUSH_CHARS] + "\n（后面截掉了）"


def accept(event: dict, owner: str) -> bool:
    content = event.get("content")
    # lark-cli 输出的事件里不一定带 type，没有就当收消息事件（照 hands 的写法）
    return (bool(owner) and event.get("type", "im.message.receive_v1") == "im.message.receive_v1"
            and event.get("chat_type") == "p2p"
            and event.get("sender_id") == owner and bool(event.get("message_id"))
            and isinstance(content, str) and bool(content.strip()))


class Bridge:
    def __init__(self, owner: str, state_dir: Path = STATE, *,
                 lark: Callable[[list[str]], subprocess.CompletedProcess[str]] = run_lark,
                 claude: Callable[[list[str], Path, int], subprocess.CompletedProcess[str]] = run_claude,
                 logger: Callable[[str], None] = log) -> None:
        self.owner = owner
        self.dir = state_dir
        self.lark = lark
        self.claude = claude
        self.log = logger
        self.q: queue.Queue[dict] = queue.Queue()
        self._queue_lock = threading.Lock()
        self._pending = 0  # 包含正在处理的消息，避免 get() 与忙碌标志之间漏加 Typing。

    def _mark_seen(self, mid: str) -> bool:
        ids = read_json(self.dir / "seen.json").get("ids", [])
        if mid in ids:
            return False
        write_json(self.dir / "seen.json", {"ids": (ids + [mid])[-SEEN_KEEP:]})
        return True

    def new_session(self) -> str:
        sid = str(uuid.uuid4())
        write_json(self.dir / "session.json", {"session_id": sid, "turns": 0, "cost_usd": 0.0,
                                               "session_total_usd": 0.0, "hinted": 0})
        return sid

    def session(self) -> tuple[str, bool]:
        data = read_json(self.dir / "session.json")
        if not data.get("session_id"):
            return self.new_session(), False
        return data["session_id"], data.get("turns", 0) > 0

    def _bump(self, sid: str, reported: float | None) -> tuple[str, float | None]:
        data = read_json(self.dir / "session.json")
        before = data.get("session_total_usd") if data.get("session_id") == sid else None
        cost = reported
        # 与 hands 相同：会话累计数重置时，把新报告视为新基线。
        if reported is not None and isinstance(before, (int, float)) and reported >= before:
            cost = round(reported - before, 6)
        total = float(data.get("cost_usd") or 0) + float(cost or 0)
        hinted = int(data.get("hinted") or 0)
        hint = ""
        if int(total // NEW_HINT_USD) > hinted:
            hinted = int(total // NEW_HINT_USD)
            hint = (f"这个对话已经累计约 ${total:.1f}（按 API 价折算）了，越往后每句越贵。"
                    "换话题的话回 /new 开个新对话；接着聊就不用管。")
        write_json(self.dir / "session.json", {"session_id": sid, "turns": int(data.get("turns", 0)) + 1,
                                               "cost_usd": round(total, 4), "hinted": hinted,
                                               "session_total_usd": reported if reported is not None else before})
        return hint, cost

    def history(self, who: str, text: str, cost: float | None = None) -> None:
        path = self.dir / "history.jsonl"
        path.parent.mkdir(parents=True, exist_ok=True)
        rec = {"at": f"{dt.datetime.now():%Y-%m-%d %H:%M:%S}", "who": who, "text": text[:MAX_REPLY],
               "cost": round(cost, 4) if cost is not None else None}
        with path.open("a", encoding="utf-8") as fh:
            fh.write(json.dumps(rec, ensure_ascii=False) + "\n")
        lines = path.read_text(encoding="utf-8").splitlines()
        if len(lines) > HISTORY_KEEP * 2:
            path.write_text("\n".join(lines[-HISTORY_KEEP:]) + "\n", encoding="utf-8")

    def _lark(self, *args: str) -> bool:
        try:
            result = self.lark(list(args))
            if result.returncode != 0:
                raise RuntimeError(f"退出码 {result.returncode}: {(result.stderr or result.stdout)[-300:]}")
            return True
        except Exception as err:  # 表情和回复失败不能杀掉处理线程。
            self.log(f"lark-cli {args[:2]} failed: {err}")
            return False

    def fetch(self, args: list[str]) -> dict:
        result = self.lark([*args, "--format", "json"])
        if result.returncode != 0:
            raise RuntimeError(f"lark-cli 退出码 {result.returncode}: {(result.stderr or result.stdout)[-300:]}")
        data = json.loads(result.stdout)
        if not isinstance(data, dict):
            raise ValueError("lark-cli 没有返回 JSON 对象")
        return data

    def _since_ms(self, now_ms: int) -> int:
        last = int(read_json(self.dir / "cursor.json").get("last_ms", 0))
        if not last:
            return now_ms - LOOKBACK_FIRST_H * 3_600_000
        return max(last, now_ms - LOOKBACK_MAX_H * 3_600_000)

    def pushes(self, chat_id: str, since_ms: int, until_ms: int) -> list[dict]:
        data = self.fetch(["im", "+chat-messages-list", "--as", "bot", "--chat-id", chat_id, "--no-reactions",
                           "--order", "desc", "--page-size", "50", "--start", _iso(since_ms),
                           "--end", _iso(until_ms + 1000)])
        msgs = (data.get("data") or {}).get("messages") or []
        out = [m for m in msgs if (m.get("sender") or {}).get("sender_type") == "app" and not m.get("reply_to")
               and not m.get("deleted") and (m.get("content") or "").strip()]
        return list(reversed(out[:CONTEXT_PUSHES]))

    def quoted(self, mid: str) -> dict | None:
        data = self.fetch(["im", "+messages-mget", "--as", "bot", "--no-reactions", "--message-ids", mid])
        msgs = (data.get("data") or {}).get("messages") or []
        return msgs[0] if msgs and (msgs[0].get("content") or "").strip() else None

    def prompt(self, event: dict) -> str:
        text = event["content"].strip()
        now_ms = _ms(event.get("create_time")) or int(time.time() * 1000)
        pushed = self.pushes(event["chat_id"], self._since_ms(now_ms), now_ms) if event.get("chat_id") else []
        write_json(self.dir / "cursor.json", {"last_ms": now_ms})
        quoted = self.quoted(event["reply_to"]) if event.get("reply_to") else None
        if quoted and pushed and pushed[-1].get("message_id") == quoted.get("message_id"):
            quoted = None
        if not pushed and not quoted:
            return text
        parts = ["【系统附注，不是他打的字】他发这条消息前在飞书里看到了下面这些，你在对话里看不到；读他的话先对着这些读。"]
        if pushed:
            parts.append("\n## 机器人自上一轮以来推给他的通知（旧到新，最后一条最新）")
            parts += [f"\n--- {m.get('create_time', '')} ---\n{_clip(m['content'])}" for m in pushed]
        if quoted:
            parts.append(f"\n## 他这条是引用回复下面这条消息（{quoted.get('create_time', '')}）\n{_clip(quoted['content'])}")
        parts.append(f"\n【他的消息】\n{text}")
        return "\n".join(parts)

    def react(self, mid: str, emoji: str = "OnIt") -> None:
        self._lark("api", "POST", f"/open-apis/im/v1/messages/{mid}/reactions", "--as", "bot",
                   "--data", json.dumps({"reaction_type": {"emoji_type": emoji}}))

    def reply(self, mid: str, text: str) -> bool:
        if len(text) > MAX_REPLY:
            text = text[:MAX_REPLY] + "\n\n（太长，后面截掉了；要全文说一声）"
        return self._lark("im", "+messages-reply", "--as", "bot", "--message-id", mid, "--markdown", text,
                          "--idempotency-key", f"chat-{mid}"[:50])

    def turn(self, prompt: str) -> tuple[str, float | None]:
        sid, resume = self.session()
        cmd = [CLAUDE, "-p", prompt, "--resume" if resume else "--session-id", sid,
               "--permission-mode", "auto", "--permission-prompts", "none", "--model", "sonnet",
               "--effort", "medium", "--output-format", "json", "--append-system-prompt",
               (HERE / "prompt.md").read_text(encoding="utf-8"), "--disallowedTools", ",".join(DISALLOWED_TOOLS)]
        for path in ADD_DIRS:
            cmd += ["--add-dir", str(path)]
        self.log(f"chat turn start resume={resume} session={sid}")
        try:
            result = self.claude(cmd, CWD, TURN_TIMEOUT_S)
        except subprocess.TimeoutExpired:
            if not resume:
                self.new_session()
            return TIMEOUT_REPLY, None
        except Exception:
            if not resume:
                self.new_session()
            raise
        try:
            data = json.loads(result.stdout)
            data = data if isinstance(data, dict) else {}
        except json.JSONDecodeError:
            data = {}
        out = data.get("result")
        if result.returncode != 0 or not isinstance(out, str) or not out.strip():
            if not resume:
                self.new_session()
            return f"出错了（退出码 {result.returncode}）：{result.stderr[-300:] or '没有输出'}", None
        reported = data.get("total_cost_usd")
        hint, cost = self._bump(data.get("session_id") or sid,
                                float(reported) if isinstance(reported, (int, float)) else None)
        out = out.strip()
        if hint:
            out += "\n\n" + hint
        self.log(f"chat turn end session={sid}: {len(out)} chars ${cost or 0:.2f}")
        return out, cost

    def handle(self, event: dict) -> None:
        mid, text = event["message_id"], event["content"].strip()
        self.react(mid)
        self.history("me", text)
        if text in NEW_WORDS:
            self.new_session()
            self.history("sys", "开了个新对话，前面的上下文不带了")
            self.reply(mid, NEW_REPLY)
            return
        try:
            prompt = self.prompt(event)
        except Exception as err:  # 上下文只是辅助，取不到也要处理他的原话。
            self.log(f"chat context failed: {err}")
            prompt = text
        out, cost = self.turn(prompt)
        self.history("bot", out, cost)
        self.reply(mid, out + (f"\n\n${cost:.2f}" if cost is not None else ""))

    def process_next(self) -> None:
        event = self.q.get()
        try:
            self.handle(event)
        except Exception as err:
            self.log(f"chat turn crashed: {type(err).__name__}: {err}")
            try:
                self.reply(event["message_id"], f"这条处理崩了：{type(err).__name__}: {str(err)[:200]}")
            except Exception:
                pass
        finally:
            with self._queue_lock:
                self._pending -= 1
            self.q.task_done()

    def worker(self) -> None:
        while True:
            self.process_next()

    def offer(self, event: dict) -> bool:
        if not accept(event, self.owner):
            return False
        with self._queue_lock:
            if not self._mark_seen(event["message_id"]):
                return False
            if self._pending:
                self.react(event["message_id"], "Typing")
            self._pending += 1
            self.q.put(event)
        return True

    def run_forever(self) -> None:
        threading.Thread(target=self.worker, daemon=True).start()
        while True:
            try:
                # 长连接不设请求超时；stdin 保持打开，否则 lark-cli 读到 EOF 就退出。
                # stderr 直接交给 launchd，避免无人读取的 PIPE 写满后堵住消费者。
                with subprocess.Popen([LARK, "event", "consume", "im.message.receive_v1", "--as", "bot", "--quiet"],
                                      stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True, env=lark_env()) as proc:
                    self.log("chat: listening for Feishu messages")
                    assert proc.stdout is not None
                    for line in proc.stdout:
                        try:
                            event = json.loads(line)
                            if isinstance(event, dict) and self.offer(event):
                                self.log(f"chat: queued {event['message_id']}")
                        except json.JSONDecodeError:
                            continue
                        except Exception as err:
                            self.log(f"chat: event failed: {err}")
                    rc = proc.wait()
                    self.log(f"chat: consumer exited ({rc}); restarting in {RECONNECT_S}s")
            except OSError as err:
                self.log(f"chat: consumer failed: {err}; restarting in {RECONNECT_S}s")
            time.sleep(RECONNECT_S)


def main() -> int:
    owner = (config.get("FEISHU_OWNER_OPEN_ID") or "").strip()
    if not owner:
        log("FEISHU_OWNER_OPEN_ID 未设置，退出")
        return 1
    STATE.mkdir(parents=True, exist_ok=True)
    with (STATE / "bridge.lock").open("a", encoding="utf-8") as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            log("chat bridge already running，退出")
            return 0
        Bridge(owner).run_forever()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

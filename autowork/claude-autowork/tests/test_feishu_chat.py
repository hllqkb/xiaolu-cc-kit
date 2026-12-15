"""飞书聊天的离线验收；所有外部调用都是假的，只在 CI 里跑。"""
from __future__ import annotations

import json
import signal
import subprocess
from pathlib import Path
from types import ModuleType
from typing import Any

import pytest

OWNER = "ou_owner"


@pytest.fixture(autouse=True)
def no_real_processes(monkeypatch: pytest.MonkeyPatch) -> None:
    def blocked(*args: Any, **kwargs: Any) -> Any:
        raise AssertionError("飞书聊天测试不允许启动真实进程")

    monkeypatch.setattr(subprocess, "run", blocked)
    monkeypatch.setattr(subprocess, "Popen", blocked)


def event(mid: str = "om_1", text: str = "你好", **extra: Any) -> dict:
    return {"type": "im.message.receive_v1", "chat_type": "p2p", "sender_id": OWNER,
            "message_id": mid, "content": text, **extra}


def message(mid: str, text: str, **extra: Any) -> dict:
    return {"message_id": mid, "content": text, "sender": {"sender_type": "app"},
            "create_time": "2026-11-25", **extra}


class FakeIO:
    def __init__(self) -> None:
        self.lark_calls: list[list[str]] = []
        self.claude_calls: list[tuple[list[str], Path, int]] = []
        self.pushes: list[dict] = []
        self.quotes: list[dict] = []
        self.context_error: str = ""
        self.results: list[subprocess.CompletedProcess[str] | Exception] = []
        self.logs: list[str] = []

    def lark(self, args: list[str]) -> subprocess.CompletedProcess[str]:
        self.lark_calls.append(args)
        if args[1] in ("+chat-messages-list", "+messages-mget"):
            if self.context_error == "exception":
                raise RuntimeError("上下文坏了")
            if self.context_error == "exit":
                return subprocess.CompletedProcess(args, 1, "", "上下文坏了")
            if self.context_error == "json":
                return subprocess.CompletedProcess(args, 0, "not json", "")
            items = self.pushes if args[1] == "+chat-messages-list" else self.quotes
            return subprocess.CompletedProcess(args, 0, json.dumps({"data": {"messages": items}}), "")
        return subprocess.CompletedProcess(args, 0, "{}", "")

    def claude(self, cmd: list[str], cwd: Path, timeout: int) -> subprocess.CompletedProcess[str]:
        self.claude_calls.append((cmd, cwd, timeout))
        if self.results:
            result = self.results.pop(0)
            if isinstance(result, Exception):
                raise result
            return result
        return self.answer()

    def answer(self, text: str = "答复", cost: float = 0.25, sid: str = "") -> subprocess.CompletedProcess[str]:
        return subprocess.CompletedProcess([], 0, json.dumps({"result": text, "total_cost_usd": cost,
                                                              "session_id": sid}), "")

    def replies(self) -> list[str]:
        return [args[args.index("--markdown") + 1] for args in self.lark_calls if args[1] == "+messages-reply"]

    def reactions(self) -> list[str]:
        return [json.loads(args[args.index("--data") + 1])["reaction_type"]["emoji_type"]
                for args in self.lark_calls if args[0] == "api"]


@pytest.fixture
def io() -> FakeIO:
    return FakeIO()


@pytest.fixture
def bridge(feishu_chat: ModuleType, tmp_path: Path, io: FakeIO) -> Any:
    return feishu_chat.Bridge(OWNER, tmp_path, lark=io.lark, claude=io.claude, logger=io.logs.append)


@pytest.mark.parametrize("patch", [
    {"type": "other"}, {"type": None}, {"chat_type": "group"}, {"sender_id": "ou_someone_else"},
    {"message_id": ""}, {"message_id": None}, {"content": ""}, {"content": " \n "},
    {"content": None}, {"content": {"text": "你好"}},
])
def test_accept_rejects_other_events(feishu_chat: ModuleType, patch: dict) -> None:
    assert not feishu_chat.accept({**event(), **patch}, OWNER)


def test_accept_requires_every_field_and_owner(feishu_chat: ModuleType) -> None:
    assert feishu_chat.accept(event(), OWNER)
    for key in event():
        partial = event()
        del partial[key]
        # lark-cli 的事件不一定带 type：缺了照样接；缺别的字段就不接
        assert feishu_chat.accept(partial, OWNER) is (key == "type")
    assert not feishu_chat.accept(event(sender_id=""), "")


def test_dedup_persists_and_caps_history(bridge: Any, feishu_chat: ModuleType, io: FakeIO) -> None:
    assert bridge.offer(event())
    assert not bridge.offer(event())
    reloaded = feishu_chat.Bridge(OWNER, bridge.dir, lark=io.lark, claude=io.claude)
    assert not reloaded.offer(event())
    for index in range(501):
        assert bridge._mark_seen(f"om_{index + 10}")
    ids = feishu_chat.read_json(bridge.dir / "seen.json")["ids"]
    assert len(ids) == 500
    assert ids[0] == "om_11" and ids[-1] == "om_510"
    assert not bridge.offer(event(sender_id="other"))
    assert bridge.q.qsize() == 1


def test_queue_is_sequential_and_reacts(bridge: Any, io: FakeIO) -> None:
    bridge.offer(event("a", "先处理"))
    assert io.reactions() == []
    bridge.offer(event("b", "后处理"))
    assert io.reactions() == ["Typing"]
    bridge.process_next()
    bridge.process_next()
    assert [call[0][2] for call in io.claude_calls] == ["先处理", "后处理"]
    assert io.reactions() == ["Typing", "OnIt", "OnIt"]
    assert bridge._pending == 0 and bridge.q.unfinished_tasks == 0


def test_message_arriving_during_turn_gets_typing(bridge: Any, io: FakeIO) -> None:
    def run(cmd: list[str], cwd: Path, timeout: int) -> subprocess.CompletedProcess[str]:
        assert bridge.q.empty()
        bridge.offer(event("b"))
        return io.answer()

    bridge.claude = run
    bridge.offer(event("a"))
    bridge.process_next()
    assert io.reactions() == ["OnIt", "Typing"]
    assert bridge._pending == 1


@pytest.mark.parametrize("word", ["/new", "新对话", "重新开始"])
def test_new_clears_session_without_calling_claude(bridge: Any, feishu_chat: ModuleType, io: FakeIO, word: str) -> None:
    sid, _ = bridge.session()
    bridge._bump(sid, 6)
    bridge.handle(event(text=f" {word} "))
    data = feishu_chat.read_json(bridge.dir / "session.json")
    assert data == {"session_id": data["session_id"], "turns": 0, "cost_usd": 0,
                    "session_total_usd": 0, "hinted": 0}
    assert data["session_id"] != sid
    assert io.replies() == ["好，开了个新对话，前面的上下文不带了。"]
    assert io.claude_calls == []


def test_claude_command_and_resume(bridge: Any, feishu_chat: ModuleType, io: FakeIO) -> None:
    bridge.handle(event())
    bridge.handle(event("om_2"))
    first, cwd, timeout = io.claude_calls[0]
    second = io.claude_calls[1][0]
    assert first[:3] == [feishu_chat.CLAUDE, "-p", "你好"]
    assert "--session-id" in first and "--resume" not in first
    assert "--resume" in second and "--session-id" not in second
    assert first[first.index("--session-id") + 1] == second[second.index("--resume") + 1]
    for flag, value in (("--permission-mode", "auto"), ("--permission-prompts", "none"),
                        ("--model", "sonnet"), ("--effort", "medium"), ("--output-format", "json")):
        assert first[first.index(flag) + 1] == value
    assert first[first.index("--append-system-prompt") + 1] == (feishu_chat.HERE / "prompt.md").read_text()
    denied = first[first.index("--disallowedTools") + 1].split(",")
    assert denied == list(feishu_chat.DISALLOWED_TOOLS) and len(denied) == 20
    assert [first[i + 1] for i, arg in enumerate(first) if arg == "--add-dir"] == [
        str(Path.home() / p) for p in ("agent-worktrees", "code", f".claude/projects/{str(Path.home() / 'workspace').replace('/', '-')}/memory")]
    assert cwd == Path.home() / "workspace" and timeout == 1800


@pytest.mark.parametrize("rc,stdout", [(1, '{"result":"partial"}'), (0, ""), (0, '{"result":" "}'),
                                       (0, "invalid json"), (0, "[]")])
def test_first_failure_replaces_id(bridge: Any, io: FakeIO, rc: int, stdout: str) -> None:
    old, _ = bridge.session()
    io.results.append(subprocess.CompletedProcess([], rc, stdout, "失败原因"))
    bridge.handle(event())
    fresh, resume = bridge.session()
    assert fresh != old and not resume
    bridge.handle(event("next"))
    cmd = io.claude_calls[-1][0]
    assert cmd[cmd.index("--session-id") + 1] == fresh


def test_resumed_failure_preserves_id(bridge: Any, io: FakeIO) -> None:
    bridge.handle(event())
    old, _ = bridge.session()
    io.results.append(subprocess.CompletedProcess([], 2, "", "失败原因"))
    bridge.handle(event("next"))
    assert bridge.session() == (old, True)


def test_cost_is_delta_and_hint_crosses_each_multiple(bridge: Any, feishu_chat: ModuleType, io: FakeIO) -> None:
    for cost in (4.9, 5.1, 5.4, 10.2):
        io.results.append(io.answer(cost=cost))
        bridge.handle(event())
    replies = io.replies()
    assert [reply.splitlines()[-1] for reply in replies] == ["$4.90", "$0.20", "$0.30", "$4.80"]
    assert "/new" not in replies[0] and "/new" not in replies[2]
    assert "这个对话已经累计约 $5.1（按 API 价折算）了，越往后每句越贵。" in replies[1]
    assert "换话题的话回 /new 开个新对话；接着聊就不用管。" in replies[3]
    data = feishu_chat.read_json(bridge.dir / "session.json")
    assert data["cost_usd"] == 10.2 and data["session_total_usd"] == 10.2
    assert data["hinted"] == 2 and data["turns"] == 4


def test_returned_session_id_and_zero_cost(bridge: Any, feishu_chat: ModuleType, io: FakeIO) -> None:
    io.results = [io.answer(cost=0, sid="returned-id")]
    bridge.handle(event())
    assert bridge.session() == ("returned-id", True)
    assert io.replies()[0].endswith("$0.00")
    assert feishu_chat.read_json(bridge.dir / "session.json")["session_total_usd"] == 0


def test_context_filters_limits_and_orders_pushes(bridge: Any, feishu_chat: ModuleType, io: FakeIO) -> None:
    io.pushes = [message("user", "不是机器人", sender={"sender_type": "user"}),
                 message("reply", "回复", reply_to="om_parent"), message("deleted", "删除", deleted=True),
                 message("blank", " "), *[message(f"p{i}", f"通知{i}") for i in range(7, 0, -1)]]
    now = 1_800_000_000_000
    prompt = bridge.prompt(event(text="发 1", chat_id="oc_1", create_time=str(now)))
    assert "【系统附注，不是他打的字】" in prompt
    assert "机器人自上一轮以来推给他的通知（旧到新，最后一条最新）" in prompt
    assert prompt.index("通知3") < prompt.index("通知4") < prompt.index("通知7")
    assert "通知2" not in prompt and "不是机器人" not in prompt and "删除" not in prompt
    assert prompt.endswith("【他的消息】\n发 1")
    assert io.lark_calls[0] == ["im", "+chat-messages-list", "--as", "bot", "--chat-id", "oc_1", "--no-reactions",
                               "--order", "desc", "--page-size", "50", "--start", feishu_chat._iso(now - 7_200_000),
                               "--end", feishu_chat._iso(now + 1000), "--format", "json"]
    assert feishu_chat.read_json(bridge.dir / "cursor.json") == {"last_ms": now}


def test_cursor_lookback(bridge: Any, feishu_chat: ModuleType) -> None:
    now = 1_800_000_000_000
    assert bridge._since_ms(now) == now - 2 * 3_600_000
    feishu_chat.write_json(bridge.dir / "cursor.json", {"last_ms": now - 24 * 3_600_000})
    assert bridge._since_ms(now) == now - 12 * 3_600_000
    feishu_chat.write_json(bridge.dir / "cursor.json", {"last_ms": now - 1000})
    assert bridge._since_ms(now) == now - 1000


@pytest.mark.parametrize("which,expected", [("new", 1), ("old", 2), ("other", 1)])
def test_quote_latest_push_is_not_duplicated(bridge: Any, io: FakeIO, which: str, expected: int) -> None:
    io.pushes = [message("new", "最新通知"), message("old", "旧通知")]
    quote = message(which, {"new": "最新通知", "old": "旧通知", "other": "别的消息"}[which])
    io.quotes = [quote]
    prompt = bridge.prompt(event(chat_id="oc_1", reply_to=which))
    assert prompt.count(quote["content"]) == expected
    assert ("他这条是引用回复下面这条消息" in prompt) == (which != "new")
    assert io.lark_calls[1] == ["im", "+messages-mget", "--as", "bot", "--no-reactions",
                               "--message-ids", which, "--format", "json"]


def test_quote_without_pushes_and_clipping(bridge: Any, io: FakeIO) -> None:
    io.quotes = [message("q", "长" * 4001)]
    prompt = bridge.prompt(event(reply_to="q"))
    assert "他这条是引用回复下面这条消息" in prompt
    assert "长" * 4000 + "\n（后面截掉了）" in prompt and "长" * 4001 not in prompt
    io.quotes = [message("q", " ")]
    assert bridge.prompt(event(reply_to="q")) == "你好"


@pytest.mark.parametrize("error", ["exception", "exit", "json"])
@pytest.mark.parametrize("context", [{"chat_id": "oc_1"}, {"reply_to": "q"}])
def test_failed_context_sends_original_text(bridge: Any, io: FakeIO, error: str, context: dict) -> None:
    io.context_error = error
    bridge.handle(event(text=" 原话 ", **context))
    assert io.claude_calls[0][0][2] == "原话"
    assert io.replies() == ["答复\n\n$0.25"]
    assert any("context failed" in line for line in io.logs)


def test_reply_truncation_and_idempotency(bridge: Any, io: FakeIO) -> None:
    mid = "m" * 70
    assert bridge.reply(mid, "字" * 12001)
    assert io.replies() == ["字" * 12000 + "\n\n（太长，后面截掉了；要全文说一声）"]
    assert io.lark_calls[0] == ["im", "+messages-reply", "--as", "bot", "--message-id", mid,
                               "--markdown", io.replies()[0], "--idempotency-key", ("chat-" + mid)[:50]]
    bridge.reply("short", "字" * 12000)
    assert io.replies()[-1] == "字" * 12000


def test_timeout_reply_and_new_id(bridge: Any, io: FakeIO) -> None:
    sid, _ = bridge.session()
    io.results.append(subprocess.TimeoutExpired("claude", 1800))
    bridge.handle(event())
    assert io.replies() == ["这条跑了 30 分钟没跑完，已停。可以再说一次，或者拆小一点。"]
    assert bridge.session()[0] != sid


def test_error_reply_uses_stderr_tail(bridge: Any, io: FakeIO) -> None:
    io.results.append(subprocess.CompletedProcess([], 9, "", "前缀" + "错" * 300))
    bridge.handle(event())
    assert io.replies() == ["出错了（退出码 9）：" + "错" * 300]
    io.results.append(subprocess.CompletedProcess([], 0, "", ""))
    bridge.handle(event())
    assert io.replies()[-1] == "出错了（退出码 0）：没有输出"


def test_crashed_turn_does_not_block_next_message(bridge: Any, io: FakeIO) -> None:
    io.results.append(ValueError("坏" * 201))
    bridge.offer(event("a"))
    bridge.offer(event("b"))
    bridge.process_next()
    bridge.process_next()
    assert io.replies()[0] == "这条处理崩了：ValueError: " + "坏" * 200
    assert io.replies()[1] == "答复\n\n$0.25"
    assert bridge._pending == 0 and bridge.q.unfinished_tasks == 0
    assert any("turn crashed" in line for line in io.logs)


def test_history_fields_and_retention(bridge: Any) -> None:
    path = bridge.dir / "history.jsonl"
    path.write_text("\n".join(json.dumps({"text": str(i)}) for i in range(800)) + "\n")
    bridge.history("bot", "答复", 0.25)
    records = [json.loads(line) for line in path.read_text().splitlines()]
    assert len(records) == 400 and records[0]["text"] == "401"
    assert records[-1] == {"at": records[-1]["at"], "who": "bot", "text": "答复", "cost": 0.25}


def test_lark_transport_environment_and_timeout(feishu_chat: ModuleType, monkeypatch: pytest.MonkeyPatch) -> None:
    def run(cmd: list[str], **kwargs: Any) -> subprocess.CompletedProcess[str]:
        assert cmd == ["/opt/homebrew/bin/lark-cli", "im", "+messages-mget"]
        assert kwargs["timeout"] == 60
        assert kwargs["env"]["LARKSUITE_CLI_NO_UPDATE_NOTIFIER"] == "1"
        assert kwargs["env"]["LARKSUITE_CLI_NO_SKILLS_NOTIFIER"] == "1"
        return subprocess.CompletedProcess(cmd, 0, "{}", "")

    monkeypatch.setattr(feishu_chat.subprocess, "run", run)
    feishu_chat.run_lark(["im", "+messages-mget"])


def test_timeout_kills_claude_process_group(feishu_chat: ModuleType, monkeypatch: pytest.MonkeyPatch) -> None:
    killed: list[tuple[int, int]] = []

    class Process:
        pid = 12345
        returncode = -9

        def __init__(self, cmd: list[str], **kwargs: Any) -> None:
            assert kwargs["start_new_session"] is True
            assert kwargs["stdin"] == subprocess.DEVNULL
            self.calls = 0

        def __enter__(self) -> Process:
            return self

        def __exit__(self, *args: Any) -> None:
            assert self.calls == 2

        def communicate(self, timeout: int | None = None) -> tuple[str, str]:
            self.calls += 1
            if timeout is not None:
                raise subprocess.TimeoutExpired("claude", timeout)
            return "", ""

    monkeypatch.setattr(feishu_chat.subprocess, "Popen", Process)
    monkeypatch.setattr(feishu_chat.os, "killpg", lambda pid, sig: killed.append((pid, sig)))
    with pytest.raises(subprocess.TimeoutExpired):
        feishu_chat.run_claude(["claude"], Path("/tmp"), 1800)
    assert killed == [(12345, signal.SIGKILL)]


def test_claude_env_carries_token(feishu_chat: ModuleType, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("CLAUDE_CODE_OAUTH_TOKEN", raising=False)
    assert "CLAUDE_CODE_OAUTH_TOKEN" not in feishu_chat.claude_env()
    monkeypatch.setenv("CLAUDE_CODE_OAUTH_TOKEN", "tok")
    assert feishu_chat.claude_env()["CLAUDE_CODE_OAUTH_TOKEN"] == "tok"


def test_missing_owner_exits_without_starting(feishu_chat: ModuleType, monkeypatch: pytest.MonkeyPatch,
                                            tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    monkeypatch.delenv("FEISHU_OWNER_OPEN_ID", raising=False)
    monkeypatch.setattr(feishu_chat, "STATE", tmp_path / "state")
    assert feishu_chat.main() == 1
    assert not (tmp_path / "state").exists()
    assert "FEISHU_OWNER_OPEN_ID" in capsys.readouterr().out


def test_duplicate_instance_exits_zero(feishu_chat: ModuleType, monkeypatch: pytest.MonkeyPatch,
                                     tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    def flock(fd: Any, flags: int) -> None:
        assert flags == feishu_chat.fcntl.LOCK_EX | feishu_chat.fcntl.LOCK_NB
        raise BlockingIOError()

    monkeypatch.setenv("FEISHU_OWNER_OPEN_ID", OWNER)
    monkeypatch.setattr(feishu_chat, "STATE", tmp_path)
    monkeypatch.setattr(feishu_chat.fcntl, "flock", flock)
    assert feishu_chat.main() == 0
    assert "already running" in capsys.readouterr().out


def test_consumer_keeps_stdin_open_and_reconnects(bridge: Any, feishu_chat: ModuleType,
                                               monkeypatch: pytest.MonkeyPatch, io: FakeIO) -> None:
    starts: list[str] = []
    delays: list[int] = []

    class StopLoop(Exception):
        pass

    class Thread:
        def __init__(self, *, target: Any, daemon: bool) -> None:
            assert target == bridge.worker and daemon

        def start(self) -> None:
            starts.append("worker")

    class Consumer:
        def __init__(self, cmd: list[str], **kwargs: Any) -> None:
            starts.append("consumer")
            assert cmd == ["/opt/homebrew/bin/lark-cli", "event", "consume", "im.message.receive_v1",
                           "--as", "bot", "--quiet"]
            assert kwargs["stdin"] == subprocess.PIPE and kwargs["stdout"] == subprocess.PIPE
            assert kwargs["env"]["LARKSUITE_CLI_NO_UPDATE_NOTIFIER"] == "1"
            assert kwargs["env"]["LARKSUITE_CLI_NO_SKILLS_NOTIFIER"] == "1"
            self.stdout = iter(["not json\n", "[]\n", json.dumps(event()) + "\n"])

        def __enter__(self) -> Consumer:
            return self

        def __exit__(self, *args: Any) -> None:
            pass

        def wait(self) -> int:
            return 7

    def sleep(seconds: int) -> None:
        delays.append(seconds)
        if len(delays) == 2:
            raise StopLoop()

    monkeypatch.setattr(feishu_chat.threading, "Thread", Thread)
    monkeypatch.setattr(feishu_chat.subprocess, "Popen", Consumer)
    monkeypatch.setattr(feishu_chat.time, "sleep", sleep)
    with pytest.raises(StopLoop):
        bridge.run_forever()
    assert starts == ["worker", "consumer", "consumer"]
    assert delays == [10, 10]
    assert bridge.q.qsize() == 1  # 重连重复投递的同一条消息没有再入队。
    assert any("consumer exited (7)" in line for line in io.logs)

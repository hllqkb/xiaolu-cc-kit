"""公共依赖离线测试；只在 CI 运行，不调用真实的 hands-ek 或 lark-cli。"""
from __future__ import annotations

import os
import subprocess
from pathlib import Path
from typing import Any

import pytest

from common import config, ek, feishu


def test_config_comments_quotes_and_environment(monkeypatch: pytest.MonkeyPatch) -> None:
    config.CONFIG_FILE.write_text('''# 注释

FEISHU_OWNER_OPEN_ID="ou_file" # 行尾注释
HANDS_EK='/tmp/a b/hands-ek'
HASH="contains # hash"
EMPTY=
PLAIN=hello
''')
    assert config.get("FEISHU_OWNER_OPEN_ID") == "ou_file"
    assert config.get("HANDS_EK") == "/tmp/a b/hands-ek"
    assert config.get("HASH") == "contains # hash"
    assert config.get("EMPTY") == ""
    assert config.get("PLAIN") == "hello"
    monkeypatch.setenv("FEISHU_OWNER_OPEN_ID", "ou_environment")
    assert config.get("FEISHU_OWNER_OPEN_ID") == "ou_environment"
    monkeypatch.setenv("FEISHU_OWNER_OPEN_ID", "")
    assert config.get("FEISHU_OWNER_OPEN_ID") == ""


def test_config_missing_file_and_defaults() -> None:
    assert config.read_file() == {}
    assert config.get("MISSING") is None
    assert config.get("MISSING", "fallback") == "fallback"
    assert config.get("SESSION_CWD") == str(Path.home() / "workspace")


@pytest.mark.parametrize("content", ['BROKEN', 'KEY="unterminated', 'KEY=two words'])
def test_config_reports_bad_line_without_value(content: str) -> None:
    config.CONFIG_FILE.write_text(content)
    with pytest.raises(ValueError, match="config.env:1"):
        config.read_file()


@pytest.mark.parametrize("codes,expected_index", [
    ([0, 0, 0], 0), ([3, 0, 0], 1), ([3, 3, 0], 2), ([3, 4, 3], None),
])
def test_ek_candidates_and_permission_fallback(tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
                                              codes: list[int], expected_index: int | None) -> None:
    configured = tmp_path / "configured"
    paths = [configured, ek.BUNDLED, ek.LEGACY]
    for path in paths:
        path.touch()
    monkeypatch.setenv("HANDS_EK", str(configured))
    calls: list[str] = []

    def run(cmd: list[str], **kwargs: Any) -> subprocess.CompletedProcess[str]:
        assert cmd[1:] == ["open", ek.LIST]
        calls.append(cmd[0])
        return subprocess.CompletedProcess(cmd, codes[paths.index(Path(cmd[0]))], "", "")

    monkeypatch.setattr(ek.subprocess, "run", run)
    expected = paths[expected_index] if expected_index is not None else None
    assert ek.find() == expected
    expected_calls = [str(p) for p in paths[:expected_index + 1]] if expected_index is not None else [str(p) for p in paths]
    assert calls == expected_calls
    assert ek.find() == expected  # 包括 None 也在进程内缓存，不重复探测。
    assert calls == expected_calls


def test_ek_skips_missing_and_unexecutable(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("HANDS_EK", str(tmp_path / "missing"))
    ek.BUNDLED.touch()
    ek.LEGACY.touch()
    calls: list[str] = []

    def run(cmd: list[str], **kwargs: Any) -> subprocess.CompletedProcess[str]:
        calls.append(cmd[0])
        if Path(cmd[0]) == ek.BUNDLED:
            raise PermissionError("not executable")
        return subprocess.CompletedProcess(cmd, 0, "", "")

    monkeypatch.setattr(ek.subprocess, "run", run)
    assert ek.find() == ek.LEGACY
    assert calls == [str(ek.BUNDLED), str(ek.LEGACY)]


def test_feishu_builds_bot_command(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("FEISHU_OWNER_OPEN_ID", "ou_test")
    monkeypatch.setattr(feishu.shutil, "which", lambda command: "/test/lark-cli")

    def run(cmd: list[str], **kwargs: Any) -> subprocess.CompletedProcess[str]:
        assert cmd == ["/test/lark-cli", "im", "+messages-send", "--as", "bot", "--user-id", "ou_test",
                       "--markdown", "正文\n第二行", "--idempotency-key", "x" * 50]
        assert kwargs["timeout"] == 60
        assert kwargs["env"]["LARKSUITE_CLI_NO_UPDATE_NOTIFIER"] == "1"
        assert kwargs["env"]["LARKSUITE_CLI_NO_SKILLS_NOTIFIER"] == "1"
        return subprocess.CompletedProcess(cmd, 0, '{"ok":true,"data":{"message_id":"om_test"}}', "")

    monkeypatch.setattr(feishu.subprocess, "run", run)
    assert feishu.send_markdown("正文\n第二行", "x" * 60) == "om_test"


def test_feishu_cli_arguments(monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]) -> None:
    sent: list[tuple[str, str | None]] = []

    def send(text: str, idempotency_key: str | None = None) -> str:
        sent.append((text, idempotency_key))
        return "om_test"

    monkeypatch.setattr(feishu, "send_markdown", send)
    assert feishu.main(["含 空格\n两行", "digest-2026-11-25"]) == 0
    assert sent == [("含 空格\n两行", "digest-2026-11-25")]
    assert capsys.readouterr().out.strip() == "om_test"
    with pytest.raises(SystemExit) as err:
        feishu.main(["missing key"])
    assert err.value.code == 2


def test_feishu_cli_reports_failure(monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]) -> None:
    def send(text: str, idempotency_key: str | None = None) -> str:
        raise RuntimeError("bot unavailable")

    monkeypatch.setattr(feishu, "send_markdown", send)
    assert feishu.main(["text", "key"]) == 1
    assert "bot unavailable" in capsys.readouterr().err


def test_feishu_missing_owner_fails_before_subprocess(monkeypatch: pytest.MonkeyPatch) -> None:
    def run(*args: Any, **kwargs: Any) -> None:
        pytest.fail("missing owner must not invoke lark-cli")

    monkeypatch.setattr(feishu.subprocess, "run", run)
    with pytest.raises(RuntimeError, match="FEISHU_OWNER_OPEN_ID"):
        feishu.send_markdown("text")


@pytest.mark.parametrize("override", [False, True])
def test_shell_config_preserves_worker_environment(tmp_path: Path, override: bool) -> None:
    """仅在 CI 跑 shell 配置加载，不调用 worker 或外部服务。"""
    config_dir = tmp_path / ".config/claude-autowork"
    config_dir.mkdir(parents=True)
    (config_dir / "config.env").write_text('HANDS_EK="/configured/unauthorized"\nSESSION_CWD="~/work dir"\n')
    env = dict(os.environ, HOME=str(tmp_path))
    for key in ("HANDS_EK", "SESSION_CWD"):
        env.pop(key, None)
    if override:
        env.update(HANDS_EK="/selected/authorized", SESSION_CWD="/existing/session dir")
    script = Path(__file__).resolve().parent.parent / "common/config.sh"
    result = subprocess.run(["/bin/bash", "-c", '. "$1"; printf "%s\\n%s\\n" "$HANDS_EK" "$SESSION_CWD"',
                             "config-test", str(script)], capture_output=True, text=True, env=env)
    assert result.returncode == 0, result.stderr
    expected = ["/selected/authorized", "/existing/session dir"] if override else [
        "/configured/unauthorized", str(tmp_path / "work dir")]
    assert result.stdout.splitlines() == expected

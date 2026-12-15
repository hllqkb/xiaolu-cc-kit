"""测试共用：按文件路径加载各模块（几个模块都叫 watch.py），并把飞书推送换成假的。

只在 CI 里跑（全局规矩：本机不跑测试）。不碰网络、launchd 和真实的提醒事项。
"""
from __future__ import annotations

import importlib.util
import sys
from pathlib import Path
from types import ModuleType

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from common import config, ek, feishu as feishu_module, linear_mcp, quota  # noqa: E402


@pytest.fixture(autouse=True)
def isolated_config(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """测试不读取开发机的配置、密钥，也不沿用其他测试的工具探测缓存。"""
    monkeypatch.setattr(config, "CONFIG_FILE", tmp_path / "config.env")
    monkeypatch.setattr(linear_mcp, "TOKEN_FILE", tmp_path / "linear-mcp.json")
    monkeypatch.setattr(quota, "STATE", tmp_path / "quota.json")
    monkeypatch.setattr(Path, "home", classmethod(lambda cls: tmp_path))
    for key in ("FEISHU_OWNER_OPEN_ID", "HANDS_EK", "SESSION_CWD", "CLAUDE_BIN", "CLAUDE_CODE_OAUTH_TOKEN"):
        monkeypatch.delenv(key, raising=False)
    monkeypatch.setattr(ek, "BUNDLED", tmp_path / "bundled-hands-ek")
    monkeypatch.setattr(ek, "LEGACY", tmp_path / "legacy-hands-ek")
    ek.find.cache_clear()


class FakeFeishu:
    def __init__(self) -> None:
        self.sent: list[tuple[str, str | None]] = []

    def send_markdown(self, text: str, idempotency_key: str | None = None) -> str:
        self.sent.append((text, idempotency_key))
        return "om_fake"


@pytest.fixture
def feishu(monkeypatch: pytest.MonkeyPatch) -> FakeFeishu:
    fake = FakeFeishu()
    monkeypatch.setattr(feishu_module, "send_markdown", fake.send_markdown)
    return fake


def load(rel: str, name: str) -> ModuleType:
    spec = importlib.util.spec_from_file_location(name, ROOT / rel)
    assert spec and spec.loader
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


@pytest.fixture
def reminder(feishu: FakeFeishu, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> ModuleType:
    mod = load("reminder/watch.py", "reminder_watch")
    mod.send_markdown = feishu.send_markdown
    mod.online = lambda: True  # 测试不碰网络；断网的用例自己改成 False
    mod.real_defer_days = mod.defer_days
    mod.defer_days = lambda r, now: None  # main 用真实时钟，周末跑 CI 不能被工作日闸门挡；闸门的用例自己换回来
    monkeypatch.setattr(mod, "STATE", tmp_path / "reminder-watch.json")
    monkeypatch.setattr(mod, "RUNS", tmp_path / "reminder-runs")
    return mod


@pytest.fixture
def linear(feishu: FakeFeishu, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> ModuleType:
    mod = load("linear/watch.py", "linear_watch")
    mod.send_markdown = feishu.send_markdown
    monkeypatch.setattr(mod, "STATE", tmp_path / "linear-watch.json")
    monkeypatch.setattr(mod, "RUNS", tmp_path / "linear-runs")
    return mod


@pytest.fixture
def health() -> ModuleType:
    return load("daily-digest/health.py", "health")


@pytest.fixture
def feishu_chat() -> ModuleType:
    return load("feishu-chat/bridge.py", "feishu_chat")


@pytest.fixture
def remind() -> ModuleType:
    return load("todo-check/remind_due_ai.py", "remind_due_ai")

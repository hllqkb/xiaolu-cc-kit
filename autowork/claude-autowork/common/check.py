"""install.sh 的只读依赖预检；不会登录、发消息或加载任务。"""
from __future__ import annotations

import os
import re
import shutil
import subprocess
from pathlib import Path

from common import config, ek, linear_mcp


def main() -> int:
    missing = 0

    def report(ok: bool, name: str, fix: str, required: bool = True) -> None:
        nonlocal missing
        if not ok and required:
            missing += 1
        mark = "✓" if ok else "✗" if required else "!"
        print(f"{mark} {name}：{'已就绪' if ok else fix}", flush=True)

    home = Path.home()
    claude = home / ".local/bin/claude"
    version = None
    try:
        proc = subprocess.run([str(claude), "--version"], capture_output=True, text=True, timeout=15)
        match = re.search(r"\b(\d+)\.(\d+)\.(\d+)\b", proc.stdout)
        if proc.returncode == 0 and match:
            version = tuple(map(int, match.groups()))
    except (OSError, subprocess.TimeoutExpired):
        pass
    report(version is not None and version >= (2, 1, 285), "~/.local/bin/claude ≥ 2.1.285",
           "安装或更新 Claude Code 原生 CLI，并在终端登录")
    report(shutil.which("tmux") is not None, "tmux", "运行 brew install tmux")
    report(os.access("/opt/homebrew/bin/timeout", os.X_OK), "/opt/homebrew/bin/timeout",
           "运行 brew install coreutils（本仓库默认 Apple Silicon Homebrew 路径）")
    lark = shutil.which("lark-cli")
    if not lark and os.access("/opt/homebrew/bin/lark-cli", os.X_OK):
        lark = "/opt/homebrew/bin/lark-cli"
    report(lark is not None, "lark-cli", "按 README 安装 @larksuite/cli 并配置机器人应用")
    if lark:
        try:
            proc = subprocess.run([lark, "auth", "status"], capture_output=True, text=True, timeout=15,
                                  env=dict(os.environ, LARKSUITE_CLI_NO_UPDATE_NOTIFIER="1",
                                           LARKSUITE_CLI_NO_SKILLS_NOTIFIER="1"))
            report(proc.returncode == 0, "lark-cli auth status（只读）",
                   "状态命令失败；手动检查机器人应用配置和登录状态", required=False)
        except (OSError, subprocess.TimeoutExpired):
            report(False, "lark-cli auth status（只读）", "命令不可用或超时；手动检查登录状态", required=False)

    try:
        values = config.read_file()
    except (OSError, ValueError) as err:
        report(False, "config.env", str(err))
        values = {}
        valid_config = False
    else:
        valid_config = True
    report(bool(values.get("FEISHU_OWNER_OPEN_ID", "").strip()), "config.env 的 FEISHU_OWNER_OPEN_ID",
           "复制 config.env.example 到 ~/.config/claude-autowork/config.env，并填写本人 open_id")
    if valid_config:
        path = ek.find()
        report(path is not None, "hands-ek 提醒事项权限",
               "运行 tools/hands-ek/bin/hands-ek auth，并在提醒事项 App 建立「提醒事项」列表")
        if path is not None:
            print(f"  使用 {path}")
        if path == ek.LEGACY.resolve():
            report(False, "hands-ek 正在回退老位置", "给 tools/hands-ek/bin/hands-ek auth 授权后迁移", required=False)
        cwd = Path(config.get("SESSION_CWD") or str(home / "workspace")).expanduser()
        report(cwd.is_dir(), f"会话工作目录 {cwd}", "恢复该目录，或在 config.env 设置存在的 SESSION_CWD")
    else:
        report(False, "hands-ek / SESSION_CWD", "先修复配置格式后重新预检")
    venv_py = home / ".local/share/claude-autowork/iterm-venv/bin/python"
    try:
        venv_ok = subprocess.run([str(venv_py), "-c", "import iterm2"], capture_output=True,
                                 timeout=15).returncode == 0
    except (OSError, subprocess.TimeoutExpired):
        venv_ok = False
    report(venv_ok, "iTerm2 后台开标签用的 iterm2 包",
           "./install.sh 会自动装；没装时交接退回前台开标签，侧栏会闪", required=False)
    report(linear_mcp.TOKEN_FILE.is_file(), "Linear MCP 凭据",
           "运行 python3 common/linear_mcp.py login 授权后才能接票", required=False)

    for command in ("codex", "gh"):
        report(shutil.which(command) is not None, command, f"按 README 安装并登录 {command}", required=False)
    for path, fix in (
        (home / ".claude/todo-memory/MEMORY.md", "待办检查要读的待办记忆索引，格式见 README"),
        (Path("/Applications/Claude.app"), "安装并登录 Claude 桌面端，否则无法从侧栏接手"),
    ):
        report(path.exists(), str(path), fix, required=False)
    if missing:
        print(f"✗ 缺少 {missing} 项必需依赖，未安装；修复后重跑 ./install.sh --check")
        return 1
    print("✓ 必需项检查通过；以上 ! 为建议项，--check 不安装或加载任务")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

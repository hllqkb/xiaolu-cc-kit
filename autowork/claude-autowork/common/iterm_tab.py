"""在 iTerm2 当前窗口后台开一个标签跑给定命令：不切标签、不抬窗口。

用法：<venv>/bin/python common/iterm_tab.py <命令>；成功退出 0，失败非 0，handoff.sh 退回 AppleScript。
要 iterm2 包（install.sh 装进 ~/.local/share/claude-autowork/iterm-venv）和 iTerm2 3.7.8 以后的 Python API：
AppleScript 的 create tab 写死了切到新标签、抬起窗口，只有 Python API 的 select=False 能在后台开。
"""
from __future__ import annotations

import sys

import iterm2


def main() -> int:
    if len(sys.argv) != 2 or not sys.argv[1]:
        print("usage: iterm_tab.py <command>", file=sys.stderr)
        return 2
    cmd = sys.argv[1]
    done: list[bool] = []

    async def run(connection: iterm2.Connection) -> None:
        app = await iterm2.async_get_app(connection)
        win = app.current_terminal_window
        if win is None and app.terminal_windows:
            win = app.terminal_windows[0]
        if win is None:
            # 一个窗口都没有：只能新开窗口，它会出现在前面。
            await iterm2.Window.async_create(connection, command=cmd)
        else:
            await win.async_create_tab(command=cmd, select=False)
        done.append(True)

    iterm2.run_until_complete(run)
    return 0 if done else 1


if __name__ == "__main__":
    sys.exit(main())

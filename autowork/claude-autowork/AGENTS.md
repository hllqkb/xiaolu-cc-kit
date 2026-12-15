# 改这个目录的规矩

launchd 定时叫醒 `claude -p` 去干活，要人接手时在 iTerm2 开新标签跑 `claude --resume`（开不了退回桌面端侧栏）。模块和流程见 [README.md](README.md)。

- 改了机制就改模块的 `CURRENT.md`。`CURRENT.md` 只写机制，不写间隔、超时、并发数这类数值，它们在 plist 和脚本常量里。
- 无人值守会话共用的开头和「不做」清单只在 `common/headless-prompt.md` 改，三个启动脚本（提醒、Linear、待办检查）把它拼在模块提示词前面，`tests/test_prompts.py` 会查。
- 改了 `watch.py` 或 `health.py` 的判断逻辑，同时改或加对应的测试。测试在 `tests/`（pytest，不碰网络、launchd 和真实提醒）。
- launchd 跑的就是这个检出。改 watch / worker 前先看 `state/*.json` 里有没有 `"status": "running"` 的，有就等它跑完再改；改 plist 后跑 `./install.sh` 重新加载。
- `state/`、`logs/` 不进库，真实配置放 `~/.config/claude-autowork/config.env`，密钥不进库。
- `tools/hands-ek/bin/hands-ek` 是附带的 arm64 二进制，源码在同目录，重编用 `build.sh`。换电脑后在终端运行它的 `auth` 授权，launchd 下弹不出授权框。

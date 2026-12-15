# 公共依赖：现在怎么工作

`config.py` 从 `~/.config/claude-autowork/config.env` 读取简单键值，支持注释和引号；文件不存在视为空，环境变量优先。会话目录默认在用户目录下的 `workspace`。Python 不执行配置内容，也不展开变量或命令替换。

`config.sh` 供 shell 入口 source，在导出文件里的配置后恢复调用方已有值，保证环境优先；路径中的 `~/` 转成用户目录。配置仅允许可信的简单赋值，示例见根目录 `config.env.example`。

`linear_mcp.py` 用本机浏览器和回环地址完成 OAuth 授权，独立保存只有本人可读写的凭据。watch 和 worker 在文件锁内续期，原子替换轮换后的令牌。每次工具调用都先建立 MCP 会话，支持 JSON 和事件流响应。服务拒绝令牌时刷新并重新握手。安装预检只检查凭据文件是否存在。

`feishu.py` 从配置读取本人 open_id，通过 PATH 或 Homebrew 默认位置的 lark-cli 以机器人身份发 Markdown，保留幂等键和结果校验。既能作为模块导入，也能按 `<text> <idempotency_key>` 直接运行；失败写标准错误并退出非零。

`ek.py` 按配置路径、仓库二进制、老位置探测 hands-ek，文件存在且能读「提醒事项」才采用。无权限或读失败就继续；成功路径或找不到的结果只在本进程缓存。导入模块不运行外部命令。

`check.py` 由 `install.sh` 的预检调用。系统和 Python 先由 shell 检查，其余依赖通过文件、CLI 版本、提醒列表和 lark-cli 只读状态检查；必需项缺失阻止安装，建议项只警告。预检不安装、不登录、不发消息、不加载任务，也不生成 Python 缓存。

launchd 模板中的用户目录、仓库目录、Python 占位符在安装时替换并转义 XML；所有模板校验通过后才写入 LaunchAgents 并重新加载。任务从仓库启动，各会话入口再读取会话工作目录。

`headless-prompt.md` 是无人值守会话的共用开头：说明全局 CLAUDE.md 照常适用、下面只写不同的，以及「不做」清单。提醒、Linear、待办检查、日报四个启动脚本把它拼在模块提示词前面；飞书聊天是本人在线对话，不用它。

`quota.py` 认 `claude -p` 输出里额度用完的原话。四个启动脚本在 `claude -p` 失败后调它：是额度问题就给本人发一条飞书，说哪个任务卡住了、换账号后哪些会自动重跑。同一句原话（同一个恢复时间）当天只发一次，发出的记在 `state/quota.json`，发失败不记、下次再发。提醒和 Linear 的 watch 用它判断失败是不是额度造成的。

`finish-run.sh` 供提醒、Linear、待办检查的入口共用：`claude -p` 跑完后写结果、调 `quota.py` 判断是不是额度用完并给出失败原因。额度用完不换模型接手，任务留着等换账号。

Claude 账号：launchd 不读 `~/.zshrc`。默认用钥匙串里 `/login` 的账号，换账号就在终端 `/login`。config.env 里配了 `CLAUDE_CODE_OAUTH_TOKEN` 时，四个 shell 入口 source 配置会导出它，飞书聊天起 claude 时也带上，它会盖过 `/login`。本机 2026-12-04 起没配。额度提醒里的换账号说法跟着这个写。

代理：launchd 起的 `claude -p` 不读 macOS 系统代理，直连出口不被 Anthropic 接受时会 403。config.env 配了 `AUTOWORK_PROXY` 时，`config.sh` 探一下这个端口，连得上才导出 `HTTPS_PROXY`、`HTTP_PROXY`（调用方已有就不动），连不上照旧直连。Python 入口（飞书聊天、各 watch）不经过这里。

工作日：`workday.py` 判断某天是不是中国大陆工作日（周末、国务院公布的法定节假日放假，调休上班算工作日），提醒和待办检查靠它避开周末节假日。表按年补，没表的年份只看周末；自检每年 12 月查下一年有没有表。

交接：`handoff.sh` 用 `iterm_tab.py`（iTerm2 Python API，`select=False`）在本人当前窗口后台开新标签，不切标签、不抬窗口；`iterm2` 包在 `install.sh` 装的独立 venv 里。后台开失败退回 AppleScript 前台开（会切过去再切回来）。标签里用登录交互 zsh 跑 `claude --resume`，带 `NO_AUTO_CC=1` 关掉 `~/.zshrc` 里新标签自动进 cc 的钩子，否则标签里先起的是空白会话；iTerm2 开不了才退回桌面端侧栏。

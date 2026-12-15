# claude-autowork

让本机的 Claude Code 自己接活、自己干，只在需要你的时候出现。

它是一组 launchd 定时任务：到点或被触发时起一个 `claude -p` 无人值守会话，干完把会话交到 iTerm2 的新标签里（`claude --resume`），你点开就能接着聊。只有出问题才发飞书。

这套东西是照作者自己的工作流写的，开源出来当参考实现。提示词假设你有一份全局规矩文件（`~/.claude/` 下的 `CLAUDE.md`），待办检查假设你有一套固定格式的待办记忆（见下面「待办记忆的格式」）。照搬能跑，但多半要按自己的习惯改提示词。

## 它做什么

| 模块 | 什么时候触发 | 做什么 | 什么时候来找你 |
| --- | --- | --- | --- |
| [Linear 票自动开工](linear/CURRENT.md) | 指派给你的票带有 `ready-for-agent` 标签 | 换上 `agent-working`，开一个 Claude 会话：低中风险开 PR、过 CI 和审查后合并；高风险只开草稿 PR | 会话交到 iTerm2 新标签；失败或交不过去才发飞书 |
| [Mac 提醒到点处理](reminder/CURRENT.md) | 「提醒事项」里的提醒到点（含过期没处理的） | 一条提醒开一个 Claude 会话去办，彻底办完才在提醒事项里打钩 | 同上 |
| [14:00 待办检查](todo-check/CURRENT.md) | 工作日每天 14:00 | 只读核对全部待办记忆和指派给你的 Linear 票，更新待办第一行 | 结果留在 `state/todo-check/`；没出结果才发飞书 |
| [20:00 自检](daily-digest/CURRENT.md) | 每天 20:00 | 不经模型，查哪个任务挂了、哪个没在跑 | 有问题才发飞书 |
| [飞书聊天](feishu-chat/CURRENT.md) | 你私聊自己的飞书机器人 | 按顺序交给 Claude，保留会话并显示本轮费用 | 直接在飞书回复 |
| [hands-ek](tools/hands-ek/CURRENT.md) | 被上面的模块调用 | 用 EventKit 读写「提醒事项」，0.1 秒（AppleScript 要几十秒） | 不找你 |

流程：

```
触发（launchd 定时 / Linear 标签 / 提醒到点）
   → claude -p 无人值守会话干活
   → iTerm2 当前窗口后台开新标签跑 claude --resume（开不了退回桌面端侧栏）
   → 飞书只发告警：失败、额度用完、授权失效、交不过去、20:00 自检有问题
```

Claude 额度用完时只发飞书提醒换账号，任务留着：提醒和 Linear 换好账号后自动重跑，待办检查手动重跑。不换别的模型接手。

周末和中国大陆法定节假日不起一次性提醒的会话，挪到下一个工作日；重复提醒和标题带「周末照跑」的不拦。节假日表在 `common/workday.py`，每年要补一次。

## 每个会话守的线

无人值守会话照你的全局规矩文件干活，另外这几件一律不做，走到那一步就停下写清楚要你说什么。清单在 [common/headless-prompt.md](common/headless-prompt.md)，启动脚本把它拼在各自提示词前面。

| 不做 | 原因 |
| --- | --- |
| 发 Slack、飞书、邮件等对外消息 | 对外消息由你自己发；飞书只由外层脚本发给你本人 |
| 动线上开关、配置 | 线上变更要你点头 |
| 删除数据、花钱 | 不可逆 |
| 在主检出里 checkout / switch / reset / pull | 别的会话可能正在用 |
| 合并高风险 PR | 高风险只开草稿 PR，合并你来 |

低、中风险 PR 过了 CI 和审查由会话自己合并。不想这样就改 `common/headless-prompt.md`。

## 怎么用

**让 Claude 接一张 Linear 票**：给指派给你的票打上 `ready-for-agent`。2 分钟内标签变成 `agent-working` 表示已接单，干完自动摘掉。再打一次标签就重跑。

**让 Claude 到点办一件事**：在「提醒事项」App 的「提醒事项」列表里建一条带时间的提醒，标题写清要办什么。到点后 1 分钟内开工；电脑睡着错过的，醒来补上。

**飞书里直接聊**：给机器人发私聊即可接着同一个 Claude 会话；发 `/new`、`新对话` 或 `重新开始` 清空上下文。

常用命令：

```bash
./install.sh --check    # 只读预检，缺必需项就退出非零
./install.sh            # 装上或更新全部 launchd 任务
./install.sh --status   # 看每个任务的状态和最后退出码
./install.sh --uninstall
tail -f logs/work-linear-watch.log logs/work-reminder-watch.log
launchctl kickstart gui/$(id -u)/com.hllqk.work-todo-check   # 立刻跑一次待办检查
python3 -I daily-digest/health.py                            # 立刻自检一次
```

## 依赖

面向 Apple Silicon Mac，Homebrew 在 `/opt/homebrew`。Python 只用标准库。

| 依赖 | 怎么来 | 用途 |
| --- | --- | --- |
| Python 3.12 以上 | `brew install python` | 各 watch、聊天和脚本入口 |
| Claude Code CLI 2.1.285 以上 | 官方原生安装到 `~/.local/bin/claude`，终端里登录 | 无人值守会话 |
| iTerm2 3.7.8 以上，开 Python API | 设置 → 通用 → Magic → Enable Python API | 后台开标签交接会话 |
| tmux、coreutils | `brew install tmux coreutils`，`timeout` 要在 `/opt/homebrew/bin/timeout` | 超时控制、桌面端交接 |
| lark-cli | `npx @larksuite/cli@latest install`，配自己的飞书机器人应用 | 发告警、飞书聊天 |
| 你的飞书 open_id | `~/.config/claude-autowork/config.env` 的 `FEISHU_OWNER_OPEN_ID` | 必填；只发给你、只接你的私聊 |
| Linear MCP 授权 | `python3 common/linear_mcp.py login` | 可选；要接票才需要 |
| hands-ek | 附带 arm64 二进制（ad-hoc 签名），源码和 `build.sh` 在 `tools/hands-ek/` | 读写提醒事项 |
| 会话工作目录 | `SESSION_CWD`，默认 `~/workspace`，要先存在 | 会话在哪个目录起 |
| Claude 桌面端 | 可选 | iTerm2 开不了标签时的退路 |

## 安装

1. 装依赖并登录 Claude Code：

   ```bash
   brew install python tmux coreutils node
   curl -fsSL https://claude.ai/install.sh | bash
   ~/.local/bin/claude
   ```

2. 装 lark-cli 并配好自己的飞书机器人应用。应用要有发消息权限、机器人能力和 `im.message.receive_v1` 长连接订阅。应用密钥只在交互提示里填，不进仓库。

   ```bash
   npx @larksuite/cli@latest install
   lark-cli config init
   lark-cli auth status
   ```

3. 写本机配置。可选键和写法见 [config.env.example](config.env.example)，一行一个 `KEY=VALUE`，路径写绝对路径或 `"~/..."`。

   ```bash
   mkdir -p ~/.config/claude-autowork
   cp config.env.example ~/.config/claude-autowork/config.env
   chmod 600 ~/.config/claude-autowork/config.env
   ```

4. 要接 Linear 票就授权一次，`whoami` 核对账号：

   ```bash
   python3 common/linear_mcp.py login
   python3 common/linear_mcp.py whoami
   ```

5. 授权提醒事项。在 macOS 弹窗里允许访问，并确认提醒事项 App 里有名为「提醒事项」的列表。launchd 下弹不出授权框，所以要先在终端跑这一次。不想用附带的二进制就先跑 `tools/hands-ek/build.sh` 自己编。

   ```bash
   tools/hands-ek/bin/hands-ek auth
   ```

6. 预检，再安装。`✓` 是满足，`✗` 是缺必需项，`!` 是建议项。

   ```bash
   ./install.sh --check
   ./install.sh
   ./install.sh --status
   ```

安装时按本机 HOME、仓库路径和 Python 路径生成 plist，全部通过 `plutil -lint` 后才加载。launchd 不读 `~/.zshrc`，长期配置写进 config.env。

用代理上网的注意：launchd 起的 `claude -p` 不读 macOS 系统代理，在 config.env 里配 `AUTOWORK_PROXY`。

## 待办记忆的格式

待办检查和「给到点的待办补建提醒」读 `~/.claude/todo-memory/`（路径写在 `todo-check/prompt.md`、`todo-check/remind_due_ai.py`、`common/check.py` 和提醒、Linear 两个模块的提示词里，要换就改这几处）：

- `MEMORY.md` 是索引，标题含「进行中」的节下面每行链接一份待办文件。
- 每份待办文件开头是固定首行，可以有几行：`下一步：… ｜ 时间：2026-12-03 10:30 ｜ 谁：AI ｜ 票：ABC-1`。「谁」写 AI 或用户，时间可以只写日期或写「无」。

你没有这套记忆就别装待办检查：删掉 `launchd/com.hllqk.work-todo-check.plist` 再跑 `./install.sh`。

## 目录

```
claude-autowork/
├── install.sh             预检 / 装 / 更新 / 卸载 launchd 任务
├── config.env.example     本机配置样例（不含密钥）
├── common/                配置、飞书推送、hands-ek 查找、安装预检、会话交接
├── launchd/               带 __HOME__ / __REPO__ / __PYTHON__ 的 plist 模板
├── linear/                watch.py 轮询、worker.sh 干活、prompt.md 会话提示词
├── reminder/              同上
├── todo-check/            run.sh、prompt.md、remind_due_ai.py
├── daily-digest/          run.sh、health.py
├── feishu-chat/           bridge.py 常驻聊天、prompt.md 系统提示词
├── tools/hands-ek/        EventKit 小工具源码和 bin/hands-ek
├── tests/                 pytest
├── state/                 运行状态（不进库）
└── logs/                  日志（不进库）
```

每个模块目录的 `CURRENT.md` 写它现在怎么工作。launchd 任务名带 `com.hllqk.` 前缀，想换就改 `launchd/` 下的文件名和 Label，再改 `daily-digest/health.py` 里的 `JOBS`。

## 已知情况

- 只在作者自己的 Mac 上跑过，没有在第二台机器上装过。
- 开源前把作者机器上的路径和名字换成了通用的（会话目录、待办记忆目录、测试里的票号），这一版改完只做了静态检查，测试没有重跑。

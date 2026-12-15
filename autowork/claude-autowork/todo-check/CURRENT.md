# 14:00 待办检查：现在怎么工作

## 触发

`launchd/com.hllqk.work-todo-check.plist` 每天固定时间跑 [run.sh](run.sh)。当天的结果文件已经存在就跳过，所以手动补跑不会重复。周末和法定节假日不跑，没结果的待办留到下一个工作日那次一起核。

## 干活

`claude -p` 用共用开头 [headless-prompt.md](../common/headless-prompt.md) 加 [prompt.md](prompt.md)（名字「14:00 待办检查 日期」）：

1. 读记忆主索引 `MEMORY.md` 里所有「进行中」节链接的待办记忆，逐份读第一行。
2. 「谁：AI」且到时间的：只读核对 PR、CI、票的现状，变了就改那份记忆的第一行并在末尾追加一句进展。
3. 「谁：用户」的：只列出来。
4. 拉指派给本人、没关的 Linear 票；没有待办记忆的票也看状态和最近评论，列出来，不建记忆、不评论。
5. 结果写进 `state/todo-check/<日期>.md`。

这个会话比另外两个更收紧：不合并、不 push、不开关 PR、不改 Linear、不发任何消息，只改记忆第一行。

会话跑完后，外层脚本跑 [remind_due_ai.py](remind_due_ai.py)：「进行中」待办里「谁：AI」、时间已到、提醒事项里没有带这份记忆文件名或票号的提醒的，补建一条到点时间为现在的 Mac 提醒，交给 reminder-watch 去做；同一行只补建一次，记在 `state/todo-check/reminded.json`；建了哪些追加进当天结果。

## 收尾

结果只留在结果文件，不发飞书、不进侧栏；要接着聊在终端 `claude --resume <id>`。没生成结果才飞书说一声。

## 状态

`state/todo-check/<日期>.md`。补建过的提醒在 `state/todo-check/reminded.json`。

## 配置和依赖

入口通过 `common/config.sh` 读取 `~/.config/claude-autowork/config.env`，保留环境变量优先级；Python、Claude CLI 和会话目录可配置。飞书发送调用仓库 `common/feishu.py` 的命令行入口。

`claude -p` 的输出先写进 `state/todo-check/<日期>.claude.log` 再打到运行日志。Claude 退出失败且没生成结果时，`common/quota.py` 认出额度用完就发额度提醒，换账号后手动重跑。

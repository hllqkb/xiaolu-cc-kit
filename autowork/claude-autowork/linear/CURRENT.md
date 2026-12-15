# Linear 票自动开工：现在怎么工作

## 触发

`launchd/com.hllqk.work-linear-watch.plist` 定时跑 [watch.py](watch.py)。它通过 Linear MCP 分页查指派给本人、带 `ready-for-agent` 的未归档票，已完成、已取消的也接（手动打标签就是要 AI 核一遍有没有没做完的）。任何人都可以打标签。查询失败时本轮退出并记录原因，当天首次故障通过飞书提醒本人重新授权。飞书发送失败会在下次查询失败时再试。

## 接单

同票号已有 running 或 quota 记录就跳过，并发已满就留标签等下一轮。接单时保留票上的其他标签，把 `ready-for-agent` 换成 `agent-working`，标签名忽略大小写。写入成功后才在独立进程组启动 [worker.sh](worker.sh)，按「票号@接单时间」记状态。换标签失败只记日志。上次运行结束后再打接单标签，可以重新接票。

## 干活

worker 用共用开头 [headless-prompt.md](../common/headless-prompt.md)、[prompt.md](prompt.md) 加票号起 `claude -p`（固定 session id，名字是「票号：标题」）。会话照全局 CLAUDE.md 干：读票、查有没有人在做、定风险；低中风险开 worktree、开 PR、过审查和 CI 后可以合并并做上线验证；高风险挂开关、只开草稿 PR、停下问。「不做」清单、低中风险可合并、合并或有结论时发一条 Linear 评论，都写在共用开头。最后一行必须是 `需要你接手：否` 或 `需要你接手：是（原因）`。

## 收尾

- worker 不管怎么退出都会读取票的当前标签并尝试摘掉 `agent-working`（`trap EXIT` 调 `watch.py finish`）。
- 退出码非 0：watch 下一轮把它标成 failed，飞书告诉本人；不自动重跑，要重跑就再打标签。
- 例外是 Claude 额度用完：worker 当场发飞书提醒换账号，watch 标成 quota，隔一段时间按状态里存的票原样重起（尝试补挂 agent-working，失败只记日志），不用再打标签，也不查 Linear 的接单条件。
- Claude 成功时用 `common/handoff.sh` 交到 iTerm2 当前窗口后台开的新标签（开不了退回桌面端侧栏）。送进去了就不发飞书；送不进去才飞书附最后消息和续聊方式。开了 PR 的在侧栏里点 Auto-fix 跟进。

## 状态

`state/linear-watch.json`（每次接单一条：sid、pid、status、票号和团队；status 多一种 quota，表示额度用完等重起），`state/linear-runs/<sid>.{log,out,err,json}`。

## 配置和依赖

首次接票前按 [README](../README.md) 登录。watch 和 worker 使用 [linear_mcp.py](../common/linear_mcp.py) 的独立凭据和自动续期。飞书推送用 `common.feishu.send_markdown`。worker 从 `common/config.sh` 读取 Python、Claude CLI 和会话目录配置。

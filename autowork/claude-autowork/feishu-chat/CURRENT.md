# 飞书聊天：现在怎么工作

## 接收和排队

`launchd/com.hllqk.work-feishu-chat.plist` 保持 [bridge.py](bridge.py) 常驻，用 lark-cli 长连接接收消息。消费者的标准输入保持打开，断开后等待再连接；长连接本身不设请求超时，其余 lark-cli 调用都有超时，并关闭更新和技能通知。

只接受收消息事件（事件里没有类型字段也当收消息）、由 `FEISHU_OWNER_OPEN_ID` 本人发来的私聊，消息标识和文字都必须非空。通过 `common.config` 读取：环境变量优先，其次本机 config.env；两处都没设就记录日志退出。消息标识落盘去重，接收后的消息按队列顺序处理；有消息正在处理或等待时加 `Typing`，开始处理时加 `OnIt`。队列在内存中，进程退出后不补发已接收的消息。

起 claude 时带上 config.env 里的 `CLAUDE_CODE_OAUTH_TOKEN`（配了的话），和终端用同一个账号。

`bridge.lock` 用文件锁保证当前状态目录只有一个实例；重复启动记录日志后正常退出。

## 附注和会话

每轮在原话前附上机器人自上轮以来推送的通知和本人引用的消息。推送只取机器人发出的、非回复、未删除且内容非空的消息，按旧到新排列；引用正好是最新通知时不再重复。游标限定回看范围，附注限制条数和长度；取上下文失败就只交原话给 Claude。

Claude 在配置 `SESSION_CWD` 指定的目录运行，未设置时使用 `~/workspace`，系统提示词来自 [prompt.md](prompt.md)。新会话指定 session id，后续恢复同一会话；`/new`、`新对话`、`重新开始` 清空会话计数和费用，保留聊天记录、去重记录和通知游标。新会话首轮失败就更换 id，避免半成品占用它。超时杀掉 Claude 进程组。

模块只依赖 Python 标准库，不导入 hands。Claude 和 lark-cli 的单次调用可从构造参数替换，供离线测试使用。没有 hands 暂停开关、看板状态、重发或 echo。

## 回复和费用

Claude 的 JSON 结果提供回复、会话 id 和会话累计费用。恢复会话时用累计费用差计算本轮花费，回复附本轮金额；对话累计费用跨过提醒档位时建议 `/new`。费用缺失时不编造金额。

回复引用原消息，用消息 id 派生幂等键；太长的正文截断并标明。单条处理崩溃时记录日志、尽量回复原因，继续处理后续消息。飞书回复失败只记录日志，不自动重发。Slack 只准备草稿或粘到输入框，永远由本人按回车；工具禁用清单同时限制发送、删除和合并等操作。

## 状态和日志

`state/feishu-chat/` 下保存 `seen.json`、`cursor.json`、`session.json`、`history.jsonl` 和 `bridge.lock`。会话记录包含 id、轮数、累计花费、Claude 上次报告的累计费用和已提醒档位；聊天记录按 me / bot / sys 追加并定期截短。日志写标准输出，由 launchd 收进 `logs/work-feishu-chat.log`。

数值在脚本常量和 plist 里。

## 安装和可选依赖

lark-cli 按 PATH 查找，找不到时尝试 Homebrew 默认位置；Claude CLI 默认在用户目录，也可通过 `CLAUDE_BIN` 指定。launchd 从仓库启动，不再在 plist 中保存本人 open_id。聊天的身份过滤、会话恢复和费用规则保持不变。

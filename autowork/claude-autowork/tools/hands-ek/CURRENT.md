# hands-ek：现在怎么工作

用 EventKit 读写「提醒事项」的命令行小工具，源码 [hands-ek.swift](hands-ek.swift) 从 hands 仓库（`hands/eventkit/`）原样拷来。AppleScript 读一次要几十秒、两个同时跑要几分钟，还看不到重复规则；EventKit 不到一秒。

本仓库用到的命令：

| 命令 | 输出 |
| --- | --- |
| `hands-ek auth` | 在终端请求提醒事项权限 |
| `hands-ek open <列表>` | 每条未完成提醒一行 JSON：`id`、`uuid`、`title`、`due`、`repeat` |
| `hands-ek op <列表> complete <id>` | 打钩；`id` 用 `open` 输出里的 `id`（2026-11-25 实测可用） |
| `hands-ek add <列表> <标题> <年> <月> <日> <时> <分>` | 新建一条带时间的提醒 |

退出码 3 是没有提醒事项权限，4 是没有这个列表。

## 二进制在哪

仓库附带的二进制是 [bin/hands-ek](bin/hands-ek)：arm64、ad-hoc 签名，标识 `com.hllqk.hands-ek`。本次搬入的二进制内容不改。需要重编时用 [build.sh](build.sh)，默认输出到这个 bin 目录；仅显式设置 `HANDS_EK` 才输出到指定路径。

新电脑先在终端运行 `tools/hands-ek/bin/hands-ek auth`，允许访问提醒事项，并确认存在「提醒事项」列表；launchd 下不能靠弹窗完成授权。换位置或重签名后需要重新确认授权，不能把旧电脑的授权当成可携带文件。

运行入口通过 [common/ek.py](../../common/ek.py) 选择路径：配置 `HANDS_EK` → 仓库 `tools/hands-ek/bin/hands-ek` → 老位置 `~/.local/share/hands/bin/hands-ek`。只有文件存在且 `open 提醒事项` 成功才选用；无权限、不可执行或读失败就试下一份，结果只在本进程缓存。仓库那份没权限时允许靠旧二进制继续跑，日报自检会提示给仓库那份授权；老位置只是回退，不再是安装前提。

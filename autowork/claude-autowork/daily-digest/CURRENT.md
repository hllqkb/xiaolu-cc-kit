# 20:00 自检：现在怎么工作

`launchd/com.hllqk.work-daily-digest.plist` 每天固定时间跑 [run.sh](run.sh)。它只跑 [health.py](health.py)（不经模型），输出不是「自检：全部正常」时把结果发飞书；全部正常不发。早先这里还用 `claude -p` 写一份日报，已停。

## 自检查什么

- 各 launchd 任务（轮询和定时任务、自检自己、独立的飞书聊天 `com.hllqk.work-feishu-chat`）有没有加载、上次退出码是不是正常，飞书聊天是不是在跑；
- 提醒和 Linear 两个轮询的状态文件多久没更新（它们每轮都写）；
- 今天跑失败的提醒和票；
- 工作日下午之后当天的待办检查有没有出结果（非工作日不跑，不算缺）；
- 每年 12 月 `common/workday.py` 里有没有下一年的节假日表；
- hands-ek 还能不能读提醒、`state/` 和 `logs/` 是不是太大。

## 配置和依赖

入口通过 `common/config.sh` 读取本机配置，Python 可配置。飞书发送用仓库内的 `common/feishu.py`。自检用公共 hands-ek 查找：全部不可用就报授权指引，选到老位置时提醒给仓库那份授权。另检查配置文件本身是否填写 `FEISHU_OWNER_OPEN_ID`。

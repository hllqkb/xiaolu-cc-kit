# 小鹭 · xiaolu-cc-kit

[English](README.en.md)

<img src="docs/images/xiaolu.png" alt="小鹭" width="200" align="right">

一套 iTerm2 加 Claude Code CLI 的配置，从一台天天在用的 Mac 上导出来的：

- **小鹭**：住在 Claude Code 状态栏里的看板娘，按上下文占用、额度、报错和时间换表情和台词。纯规则，不调模型，不花 token。
- **白鹭主题**：宣纸米色底、朱红主色，深色模式自动换夜墨配色。iTerm2 和 Claude Code 用同一套颜色。
- **cc 启动器**：`cc` 进 Claude Code，`cc dp` / `cc gm` / `cc gp` 换别家模型跑；iTerm2 新标签自动进 `cc`。
- **四个钩子**：拦 `rm -rf ~` 这类危险命令、拦前台干等、拦 AI 替你发 Slack、拦 AppleScript 用字符串造日期。
- **claude-autowork**（可选）：一组 launchd 定时任务，到点叫醒 Claude 自己干活，干完把会话交到 iTerm2 新标签。

只支持 macOS。包里没有任何密钥和账号。

<br clear="right">

## 小鹭长什么样

![真实截图](docs/images/screenshot.png)

真实截图（会话内容和标签名打了码）。下面是各个状态的示意：

![状态栏示意](docs/images/statusline-preview.svg)

小鹭接在 [claude-hud](https://github.com/jarrodwatts/claude-hud) 第一行末尾；没装 claude-hud 就自己占一行。从上到下第一个命中的算数：

| 什么时候 | 她说 |
| --- | --- |
| 5 小时额度用到 90% | 力竭了 |
| 上下文用到 80% | 脑子快装满了 |
| 上一个工具报错 | 绷不住了，报错了 |
| 凌晨 1 点到 6 点 | 该睡啦（会话超过 90 分钟：再熬明天起不来） |
| 周额度用到 85% | 这周额度快用完了 |
| main 分支上有没提交的改动 | 主检出有改动，该开 worktree 了 |
| 有工具正在跑 | 在跑 Bash（工具名） |
| 上下文用到 50% | 有点撑了 |
| 10:30 后当天第一个会话的前 10 分钟 | 开工，可以可以 |
| 午饭、晚饭点 | 该吃午饭了 / 晚饭吃了没 |
| 离开 30 分钟 | 等你回来 / 不急，我在这 / 歇够了就接着干 |
| 其余 | 认真干活中 / 稳稳推进 / 元气满满 / 今天也加油 |

表情只用全角字符和 ASCII，在霞鹜文楷等宽字体里不会叠字。

### 改名字、台词和作息

不用碰代码。建一个 `~/.claude/xiaolu.config.json`，只写要改的键，其余用默认值；配置写错了也只是退回默认，不会让状态栏空掉。样例在 [`claude/xiaolu.config.example.json`](claude/xiaolu.config.example.json)。

```json
{
  "name": "阿鹭",
  "workStart": "09:00",
  "lunch": ["12:00", "13:00"],
  "night": ["00:30", "06:00"],
  "off": ["dirtyMain"],
  "lines": {
    "quota5h": "额度见底了",
    "fresh": ["元气满满", "今天也加油"]
  }
}
```

| 键 | 意思 | 默认 |
| --- | --- | --- |
| `name` | 她叫什么 | 小鹭 |
| `workStart` | 这个点之后当天第一个会话说开工 | `10:30` |
| `lunch`、`dinner`、`night` | 午饭、晚饭、该睡的时间段，可以跨零点 | `12:00`-`13:30`、`18:30`-`19:30`、`01:00`-`06:00` |
| `off` | 不想要的状态，写 `lines` 里的键名 | 空 |
| `lines` | 每个状态的台词，一句或一组（一组的每 5 分钟换一句） | 见上表 |

`lines` 的键：`quota5h`、`contextFull`、`error`、`night`、`nightLong`、`quotaWeek`、`dirtyMain`、`tool`（`{tool}` 会换成工具名）、`contextHalf`、`firstOfDay`、`lunch`、`dinner`、`idle`、`working`、`fresh`。表情和判断顺序在 [`claude/statusline-xiaolu.mjs`](claude/statusline-xiaolu.mjs) 里，想改直接改。

白鹭主题下 Claude Code 的回复（配 [prismantis](https://github.com/NahumLitvin/prismantis) 插件）：

![代码块](docs/images/prismantis-code.png)
![表格](docs/images/prismantis-tables.png)

## 只要小鹭

不想装整套，拷一个文件就行：

```bash
git clone https://github.com/hllqkb/xiaolu-cc-kit.git
cp xiaolu-cc-kit/claude/statusline-xiaolu.mjs ~/.claude/
```

然后在 `~/.claude/settings.json` 里加：

```json
{
  "statusLine": {
    "type": "command",
    "command": "node \"$HOME/.claude/statusline-xiaolu.mjs\"",
    "refreshInterval": 300
  }
}
```

要和 claude-hud 一起显示，先装 claude-hud 并跑一次它的 `/claude-hud:hud`，让它把 `statusline.mjs` 放到 `~/.claude/plugins/claude-hud/`。

## 装整套

先装这些：

```bash
brew install --cask iterm2 font-lxgw-wenkai
brew install node fzf eza bat
```

再装 Claude Code 并登录一次（`claude` 能进去就行），然后退出。iTerm2 要 3.7 以上，标签页上的 Claude 状态靠它自带的 `it2`。

```bash
git clone https://github.com/hllqkb/xiaolu-cc-kit.git
cd xiaolu-cc-kit
bash install.sh --dry-run   # 先看它要动哪些文件，不改任何东西
bash install.sh
```

脚本做五件事，已有的文件内容不同就先备份到 `~/.claude/kit-backup-<时间>/`：

1. Claude Code：主题、小鹭状态栏脚本、白鹭外观 mod、四个钩子脚本、`todo-and-reminders` skill 放进 `~/.claude/`；`settings.json` 是合并，你原有的键保留，包里有的键以包里为准。
2. iTerm2：白鹭描述文件放进 DynamicProfiles，配色和小鹭背景图放进 `~/.config/iterm2-bailu/`。
3. zsh：`~/.config/cc-kit/kit.zsh`，并在 `~/.zshrc` 末尾加一行 source。
4. 插件：联网装 claude-hud、prismantis、last30days 三个；没网就加 `--bundled-plugins` 用包里的副本。
5. prismantis 装到的正好是 0.54.0 时，换成带两处补丁的 `render.tsx`（工具输出行不超出窗口、靠右的提问框里短行也靠右）。

| 参数 | 作用 |
| --- | --- |
| `--bundled-plugins` | 不联网，直接用包里 `plugins/` 下的三个插件副本（claude-hud 0.15.5、打过补丁的 prismantis 0.54.0、last30days 4.10.0） |
| `--no-plugins` | 不碰插件 |
| `--no-zsh` | 不改 `~/.zshrc` |
| `--cswap` | 装 [claude-swap](https://github.com/realiti4/claude-swap) 1.5.0（多账号自动切换）和它的菜单栏常驻服务，要先 `brew install uv` |
| `--autowork` | 把 claude-autowork 放到 `~/claude-autowork`，只跑只读预检，不装定时任务 |

装完手动做：

1. 完全退出再打开 iTerm2。设置 → 描述文件 → 选「白鹭」→ 其他操作 → 设为默认。
2. 重启 Claude Code，`/plugin` 里确认三个插件是启用的，`/theme` 里是 `bailu`。
3. iTerm2 第一次看到 Claude Code 会弹「Claude Code Integration」向导。里面开 Python API 那一步要做（没走向导就到 设置 → 通用 → Magic 勾上 Enable Python API）：标签页状态的钩子和 agent teams 分窗格用的 `it2` 靠它连 iTerm2。「Auto-Enter Workgroup」这一步跳过：装了的话，每次进 `cc` 窗口顶上都会多出 Chat / Diff / Code Review 一栏。白鹭描述文件不带这两条触发器，也故意没设 `Rewritable`，向导加不进去；代价是在 iTerm2 设置里改白鹭不会保存，要改就直接改 `~/Library/Application Support/iTerm2/DynamicProfiles/白鹭.json`。别的描述文件已经被加上的，到 设置 → 描述文件 → 高级 → 触发器 里删掉 Enter Workgroup 和 Exit Workgroup 两条，新开窗口生效。
4. 要用别家模型：`cc dp setup`、`cc gm setup`、`cc gp setup` 各跑一次，填 base URL、模型名和 key。key 存在钥匙串里，不落盘。

## zsh 里多了什么

- `cc` 等于 `claude`；`cc dp`、`cc gm`、`cc gp` 用 DeepSeek、Gemini、GPT 的模型跑 Claude Code，走 Anthropic 兼容接口。`dp` 默认指向 DeepSeek 官方，`gm`、`gp` 没有默认地址，要填你自己的网关。要用 C 编译器写 `command cc`。
- iTerm2 新开窗口或标签页自动进 `cc`，`/exit` 后回到普通 shell；分屏不触发。不想要就删 `kit.zsh` 最后那段，或开标签前 `export NO_AUTO_CC=1`。
- 极简提示符、Tab 补全、5 万条共享历史、fzf、命令建议和语法高亮；自己敲命令时 `ls` 换成 eza、`cat` 换成 bat，Claude Code 里不换。

## settings.json 里有什么

- 外观：`theme: custom:bailu`、全屏界面、状态栏（小鹭加 claude-hud）、118 条转圈小提示和 689 条中文转圈动词。
- 模型：默认 `fable`，子 agent 用 `claude-sonnet-5-5`，agent teams 已开。不想要就改 `model` 和 `env`。
- 通知走 iTerm2 自带的，切走窗口才弹。
- 钩子：iTerm2 的 `it2 handle-agent-hook`（更新标签页状态），加四个拦截脚本：

  | 脚本 | 拦什么 |
  | --- | --- |
  | `safety_check.py` | `rm -rf ~`、`mkfs`、连带删表的 SQL 这类危险命令，按 shell 规则切词，引号里的文字不误拦 |
  | `block_foreground_wait.py` | 前台长时间 sleep、轮询循环、`gh pr checks --watch`，让模型改用后台任务 |
  | `block_slack_send.py` | 会真的发出 Slack 消息的命令或脚本（调发消息接口、浏览器脚本里按回车或点发送）。只让 AI 存草稿，发由你自己按 |
  | `block_applescript_date.py` | `osascript` 里用字符串造日期。有的系统区域设置下年份会变成一万多年后，提醒建出来当场过期 |

  不想要哪个，就从 `settings.json` 的 `hooks.PreToolUse` 里删掉那一行。
- 权限：只带 5 条 deny（`rm -rf /`、`sudo` 等），权限模式不动，用你自己的。
- `CLAUDE_CODE_DISABLE_ACCOUNT_DIALOG=1`：切账号后开着的会话不弹「属于另一个账号」停住，配合 `--cswap` 用。

作者自己还开了跳过权限确认，包里默认没带，因为它让 Claude 执行命令、改文件都不再问你，只靠 deny 和 `safety_check.py` 兜底。清楚后果再往 `settings.json` 里加：

```json
{
  "permissions": { "defaultMode": "bypassPermissions" },
  "skipDangerousModePermissionPrompt": true
}
```

另一个没带的是 `"remoteControlAtStartup": true`：每个会话启动就开 Remote Control，手机上的 Claude App 能接着聊。

## 多账号自动切换（`--cswap`）

用的是开源工具 claude-swap，命令 `cswap`。它在菜单栏常驻，每 60 秒查一次用量，当前号的 5 小时或 7 天额度用到 90% 就切到剩余最多的号。切的是钥匙串里的登录凭据，开着的 Claude Code 会话下一次请求就用新号。

1. `bash install.sh --cswap`：装工具、把当前登录的号加进去、装菜单栏服务并打开自动切换。
2. 其余的号逐个 `cswap login`。
3. `cswap list` 看有哪些号和各自用量，`cswap switch 2` 手动切，`cswap menubar --uninstall-service` 停掉。

`~/.zshrc` 里不能有 `CLAUDE_CODE_OAUTH_TOKEN`，它会盖过钥匙串，切号就不生效。

## claude-autowork（`--autowork`）

Linear 票打上 `ready-for-agent` 标签、Mac「提醒事项」到点、每天 14:00 待办检查，都会叫醒 `claude -p` 无人值守干活，干完把会话交到 iTerm2 的新标签里，出问题才发飞书。完整说明在 [`autowork/claude-autowork/README.md`](autowork/claude-autowork/README.md)。

它是照作者自己的工作流写的，装之前要配自己的飞书机器人和 `lark-cli`，待办检查还要一套固定格式的待办记忆。这套格式写成了 skill [`todo-and-reminders`](claude/skills/todo-and-reminders/SKILL.md)，安装脚本会放进 `~/.claude/skills/`，Claude 写待办时照它来。`--autowork` 只把代码放好并跑 `./install.sh --check`，不装任何任务；配好后自己在 `~/claude-autowork` 里跑 `./install.sh`。

## 已知情况

- 安装脚本只在作者机器和 CI 的临时家目录里跑过（[CI](.github/workflows/ci.yml) 每次提交在 macOS 上装两遍并跑小鹭和 autowork 的测试），没有在第二台真机上装过。联网装插件和 `--cswap` 这两条路 CI 不跑。
- `--bundled-plugins` 是直接往 `installed_plugins.json` 登记，如果 `/plugin` 里看不到，就在 Claude Code 里手动装：`/plugin marketplace add jarrodwatts/claude-hud`、`NahumLitvin/prismantis`、`mvanhorn/last30days-skill`，再 `/plugin install` 对应插件。
- claude-autowork 没有在作者以外的环境真的装过任务。
- prismantis 的补丁只对 0.54.0。装到别的版本时不打补丁，补丁原文在 `claude/plugins-config/local-patches/`。
- 字体没装时 iTerm2 会退回系统默认等宽字体，中文会对不齐。

## 卸载

把 `~/.claude/kit-backup-<时间>/` 里的 `settings.json`、`.zshrc` 拷回原处；删掉 `~/Library/Application Support/iTerm2/DynamicProfiles/白鹭.json`、`~/.config/iterm2-bailu`、`~/.config/cc-kit`、`~/.claude/statusline-xiaolu.mjs`；`/plugin` 里卸掉三个插件。装了 cswap 的跑 `cswap menubar --uninstall-service` 再 `uv tool uninstall claude-swap`；装了 autowork 任务的在它目录里跑 `./install.sh --uninstall`。

## 作者的其他东西

- [video-publisher-skill](https://github.com/hllqkb/video-publisher-skill)：把视频、标题和封面准备成多平台的已核验草稿，停在发布按钮前。
- [meme-explainer-video-skill](https://github.com/hllqkb/meme-explainer-video-skill)：把一份文档做成「表情包加截图加大字」的讲解视频。
- [bailu-theme](https://github.com/hllqkb/bailu-theme)：白鹭配色单独的仓库。

## 致谢和许可

本仓库自己的代码、配色和小鹭立绘按 [MIT](LICENSE) 给。立绘是 AI 生成的原创角色。`plugins/` 下是别人的插件副本，版权归原作者，清单和各自的许可证见 [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md)。

用到或带上的别人的东西：

- [claude-hud](https://github.com/jarrodwatts/claude-hud)（MIT，Jarrod Watts）：状态栏主体，包里带 0.15.5 的副本。
- [prismantis](https://github.com/NahumLitvin/prismantis)（MIT，Nahum Litvin）：回复渲染，包里带 0.54.0 的副本，`hooks/render.tsx` 有两处改动。
- [last30days-skill](https://github.com/mvanhorn/last30days-skill)（MIT，Matt Van Horn）：包里带 4.10.0 的副本。
- 转圈动词来自 [claude-spinner-zh](https://github.com/UreMySunshine/claude-spinner-zh)（MIT），转圈小提示来自 [claude-code-spinner-tips](https://github.com/dongsheng123132/claude-code-spinner-tips)（MIT）。
- 字体是[霞鹜文楷](https://github.com/lxgw/LxgwWenKai)，不随包分发。

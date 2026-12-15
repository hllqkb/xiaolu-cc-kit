# 第三方代码

根目录的 [LICENSE](LICENSE)（MIT）只管本仓库自己的代码、配色和小鹭立绘。下面这些是别人的东西，版权归原作者，按各自的许可证分发，许可证原文在各自目录里。

## 随仓库带上的插件副本（`plugins/`）

给 `install.sh --bundled-plugins` 离线安装用，是从 Claude Code 插件缓存里原样拷出来的。

| 目录 | 项目 | 版本 | 版权 | 许可证 |
| --- | --- | --- | --- | --- |
| `plugins/claude-hud/claude-hud/0.15.5/` | [jarrodwatts/claude-hud](https://github.com/jarrodwatts/claude-hud) | 0.15.5（5fc08cb） | Jarrod Watts | MIT，见目录里的 `LICENSE` |
| `plugins/prismantis/prismantis/0.54.0/` | [NahumLitvin/prismantis](https://github.com/NahumLitvin/prismantis) | 0.54.0 | Nahum Litvin | MIT，见目录里的 `LICENSE` 和 `THIRD_PARTY_NOTICES.md` |
| `plugins/last30days-skill/last30days/4.10.0/` | [mvanhorn/last30days-skill](https://github.com/mvanhorn/last30days-skill) | 4.10.0（2f6d243） | Matt Van Horn | MIT，见目录里的 `LICENSE` |

改动：prismantis 的 `hooks/render.tsx` 有两处本地修改（工具输出行不超出窗口、靠右的提问框里短行也靠右），差异在 [`claude/plugins-config/local-patches/prismantis-0.54.0-render.patch`](claude/plugins-config/local-patches/prismantis-0.54.0-render.patch)。另外两个没改。

claude-hud 目录里的 `node_modules/` 是它自己的依赖（TypeScript 等），各包的许可证在各自的包目录里。

## 写进 settings.json 的内容

- 转圈动词：[UreMySunshine/claude-spinner-zh](https://github.com/UreMySunshine/claude-spinner-zh)，MIT。去掉了每条末尾的省略号。
- 转圈小提示：[dongsheng123132/claude-code-spinner-tips](https://github.com/dongsheng123132/claude-code-spinner-tips)，MIT。箭头和破折号换成了 ASCII。

## 其他

- `claude/local-mods/bailu-look/hooks/make-colors.js` 是 Claude Code 插件脚手架生成的文件，原样带上。
- `claude/plugins-config/claude-hud/statusline.mjs` 是 claude-hud 的启动文件。

#!/bin/bash
# xiaolu-cc-kit 安装脚本。用法见 README.md。
#   bash install.sh --dry-run          只打印要做什么
#   bash install.sh                    装 Claude Code 配置、iTerm2 主题、zsh 启动器，联网装插件
#   bash install.sh --bundled-plugins  不联网，直接用包里带的插件副本
#   bash install.sh --no-plugins       不碰插件
#   bash install.sh --no-zsh           不改 ~/.zshrc
#   bash install.sh --cswap            另外装 claude-swap 1.5.0 和菜单栏自动切号服务
#   bash install.sh --autowork         另外把 claude-autowork 放到 ~/claude-autowork 并跑只读预检
set -euo pipefail

KIT="$(cd "$(dirname "$0")" && pwd)"
DRY=0; PLUGINS=online; ZSH=1; CSWAP=0; AUTOWORK=0
for a in "$@"; do
  case "$a" in
    --dry-run) DRY=1 ;;
    --bundled-plugins) PLUGINS=bundled ;;
    --no-plugins) PLUGINS=none ;;
    --no-zsh) ZSH=0 ;;
    --cswap) CSWAP=1 ;;
    --autowork) AUTOWORK=1 ;;
    *) echo "不认识的参数：$a"; exit 2 ;;
  esac
done

TS="$(date +%Y%m%d-%H%M%S)"
BACKUP="$HOME/.claude/kit-backup-$TS"
CLAUDE="$HOME/.claude"
ITERM_UTIL="/Applications/iTerm.app/Contents/Resources/utilities"

say() { printf '%s\n' "$*"; }
run() { if [ "$DRY" = 1 ]; then say "  [预览] $*"; else "$@"; fi; }

# 把一个文件放到目标位置：已有且内容不同就先备份；文本里的 __HOME__ 换成真实家目录
put() {  # $1 源文件 $2 目标文件 $3 = sub 时替换 __HOME__
  local src="$1" dst="$2" mode="${3:-}" tmp=""
  if [ "$mode" = sub ]; then
    tmp="$(mktemp -t cc-kit-put)"
    sed "s|__HOME__|${HOME}|g" "$src" > "$tmp"
    src="$tmp"
  fi
  if [ -e "$dst" ] && ! cmp -s "$src" "$dst"; then
    local rel="${dst#"$HOME"/}"
    run mkdir -p "$BACKUP/$(dirname "$rel")"
    run cp -p "$dst" "$BACKUP/$rel"
    say "  备份 ${dst}"
  fi
  run mkdir -p "$(dirname "$dst")"
  run cp "$src" "$dst"
  [ -z "$tmp" ] || rm -f "$tmp"
}

put_tree() {  # $1 源目录 $2 目标目录
  local src="$1" dst="$2" f
  while IFS= read -r -d '' f; do
    put "$f" "$dst/${f#"$src"/}"
  done < <(find "$src" -type f -print0)
}

say "== 1. 检查环境"
[ "$(uname)" = Darwin ] || { say "只支持 macOS"; exit 1; }
command -v python3 >/dev/null || { say "缺 python3（装 Xcode 命令行工具：xcode-select --install）"; exit 1; }
[ -d /Applications/iTerm.app ] || say "  提醒：没找到 /Applications/iTerm.app，iTerm2 相关配置装了也要等你装好 iTerm2 才生效"
command -v claude >/dev/null || say "  提醒：没找到 claude 命令，先装 Claude Code 并登录，插件那步会跳过"
# 状态栏用绝对路径调 node：先认 Homebrew 的，没有就用 PATH 里找到的（Intel Mac、nvm 等）
NODE=/opt/homebrew/bin/node
[ -x "$NODE" ] || NODE="$(command -v node || true)"
if [ -z "$NODE" ]; then
  NODE=/opt/homebrew/bin/node
  say "  提醒：没找到 node，状态栏要用它（brew install node），装好后重跑本脚本"
fi
ls "$HOME/Library/Fonts" /Library/Fonts 2>/dev/null | grep -qi 'LXGWWenKaiMono' || say "  提醒：没装霞鹜文楷等宽字体（brew install --cask font-lxgw-wenkai）"

say "== 2. Claude Code 配置：${CLAUDE}"
put_tree "$KIT/claude/themes" "$CLAUDE/themes"
put "$KIT/claude/statusline-xiaolu.mjs" "$CLAUDE/statusline-xiaolu.mjs"
put_tree "$KIT/claude/local-mods" "$CLAUDE/local-mods"
put_tree "$KIT/claude/scripts" "$CLAUDE/scripts"
put_tree "$KIT/claude/skills" "$CLAUDE/skills"
put_tree "$KIT/claude/plugins-config/claude-hud" "$CLAUDE/plugins/claude-hud"
put_tree "$KIT/claude/plugins-config/local-patches" "$CLAUDE/plugins/local-patches"

say "  合并 settings.json（你已有的键保留，包里有的键以包里为准，hooks 和列表追加去重）"
if [ -e "$CLAUDE/settings.json" ]; then
  run mkdir -p "$BACKUP"
  run cp -p "$CLAUDE/settings.json" "$BACKUP/settings.json"
fi
if [ "$DRY" = 0 ]; then
  mkdir -p "$CLAUDE"
  python3 -I - "$KIT/claude/settings.json" "$CLAUDE/settings.json" "$HOME" "$NODE" <<'PY'
import json, os, sys
kit_path, dst, home, node = sys.argv[1:5]
kit = json.loads(open(kit_path, encoding="utf-8").read().replace("__HOME__", home).replace("__NODE__", node))
cur = json.load(open(dst, encoding="utf-8")) if os.path.exists(dst) else {}

def merge(a, b):
    if isinstance(a, dict) and isinstance(b, dict):
        out = dict(a)
        for k, v in b.items():
            out[k] = merge(a[k], v) if k in a else v
        return out
    if isinstance(a, list) and isinstance(b, list):
        return a + [x for x in b if x not in a]
    return b

out = merge(cur, kit)
tmp = dst + ".kit-tmp"
with open(tmp, "w", encoding="utf-8") as f:
    json.dump(out, f, ensure_ascii=False, indent=2)
    f.write("\n")
os.replace(tmp, dst)
PY
fi

say "== 3. iTerm2 主题"
while IFS= read -r -d '' f; do
  case "$f" in
    *.json) put "$f" "$HOME/.config/iterm2-bailu/${f#"$KIT/iterm2/iterm2-bailu"/}" sub ;;
    *) put "$f" "$HOME/.config/iterm2-bailu/${f#"$KIT/iterm2/iterm2-bailu"/}" ;;
  esac
done < <(find "$KIT/iterm2/iterm2-bailu" -type f -print0)
put "$KIT/iterm2/DynamicProfiles/白鹭.json" "$HOME/Library/Application Support/iTerm2/DynamicProfiles/白鹭.json" sub
run mkdir -p "$HOME/.config/iterm2"
for u in it2 cc-status; do
  if [ -e "$ITERM_UTIL/$u" ] && [ ! -e "$HOME/.config/iterm2/$u" ]; then
    run ln -s "$ITERM_UTIL/$u" "$HOME/.config/iterm2/$u"
  fi
done
[ -e "$HOME/.config/iterm2/it2" ] || [ "$DRY" = 1 ] || say "  提醒：$HOME/.config/iterm2/it2 没建成（iTerm2 版本低于 3.7 没有 it2），标签页的 Claude 状态不会更新，其他不受影响"

if [ "$ZSH" = 1 ]; then
  say "== 4. zsh：cc 启动器和终端增强"
  put "$KIT/zsh/kit.zsh" "$HOME/.config/cc-kit/kit.zsh"
  LINE='[[ -f ~/.config/cc-kit/kit.zsh ]] && source ~/.config/cc-kit/kit.zsh  # xiaolu-cc-kit'
  if grep -qF 'cc-kit/kit.zsh' "$HOME/.zshrc" 2>/dev/null; then
    say "  ~/.zshrc 里已经有 source 这行"
  else
    [ -e "$HOME/.zshrc" ] && { run mkdir -p "$BACKUP"; run cp -p "$HOME/.zshrc" "$BACKUP/.zshrc"; }
    if [ "$DRY" = 1 ]; then say "  [预览] 在 ~/.zshrc 末尾加：$LINE"; else printf '\n%s\n' "$LINE" >> "$HOME/.zshrc"; fi
  fi
  for p in zsh-autosuggestions zsh-syntax-highlighting; do
    if [ ! -d "$HOME/.zsh/plugins/$p" ]; then
      run mkdir -p "$HOME/.zsh/plugins"
      run git clone --depth 1 "https://github.com/zsh-users/$p.git" "$HOME/.zsh/plugins/$p" || say "  $p 没克隆下来，之后手动 git clone"
    fi
  done
fi

register_bundled() {
  python3 -I - "$KIT/plugins/installed_entries.json" "$CLAUDE/plugins/installed_plugins.json" "$HOME" <<'PY'
import json, os, sys
src, dst, home = sys.argv[1:4]
kit = json.loads(open(src, encoding="utf-8").read().replace("__HOME__", home))
cur = json.load(open(dst, encoding="utf-8")) if os.path.exists(dst) else {"version": kit["version"], "plugins": {}}
for name, entries in kit["plugins"].items():
    if name in cur.get("plugins", {}):
        print("  已登记过，保留你原来的：", name)
        continue
    cur.setdefault("plugins", {})[name] = entries
    print("  登记", name, entries[0]["version"])
with open(dst, "w", encoding="utf-8") as f:
    json.dump(cur, f, indent=2)
    f.write("\n")
PY
}

copy_bundled() {  # $1 = 市场/插件/版本
  local rel="$1"
  if [ -d "$CLAUDE/plugins/cache/$rel" ]; then
    say "  已有 ${rel}，不覆盖"
  else
    run mkdir -p "$CLAUDE/plugins/cache/$(dirname "$rel")"
    run cp -R "$KIT/plugins/$rel" "$CLAUDE/plugins/cache/$rel"
    say "  放入 $rel"
  fi
}

BUNDLED="claude-hud/claude-hud/0.15.5 prismantis/prismantis/0.54.0 last30days-skill/last30days/4.10.0"

case "$PLUGINS" in
  online)
    say "== 5. 插件（联网装）"
    if command -v claude >/dev/null; then
      for m in jarrodwatts/claude-hud NahumLitvin/prismantis mvanhorn/last30days-skill; do
        run claude plugin marketplace add "$m" || say "  市场 $m 没加上（已加过也会报这个，可忽略）"
      done
      for p in claude-hud@claude-hud prismantis@prismantis last30days@last30days-skill; do
        run claude plugin install "$p" || say "  $p 没装上：进 Claude Code 用 /plugin 手动装，或重跑时加 --bundled-plugins"
      done
      # prismantis 有两处本地补丁（工具行不超出窗口、靠右提问框里的字也靠右），只在版本对得上时盖
      PR="$CLAUDE/plugins/cache/prismantis/prismantis/0.54.0/hooks/render.tsx"
      if [ -f "$PR" ]; then
        put "$KIT/plugins/prismantis/prismantis/0.54.0/hooks/render.tsx" "$PR"
        say "  prismantis 0.54.0 已换成带补丁的 render.tsx"
      elif [ "$DRY" = 0 ]; then
        say "  装到的 prismantis 不是 0.54.0，没打补丁；补丁在 $CLAUDE/plugins/local-patches/"
      fi
    else
      say "  没有 claude 命令，跳过。装好 Claude Code 后重跑，或加 --bundled-plugins"
    fi
    ;;
  bundled)
    say "== 5. 插件（用包里的副本，不联网）"
    for rel in $BUNDLED; do copy_bundled "$rel"; done
    if [ "$DRY" = 0 ]; then register_bundled; else say "  [预览] 往 installed_plugins.json 登记 3 个插件"; fi
    ;;
  none) say "== 5. 插件：跳过" ;;
esac

if [ "$CSWAP" = 1 ]; then
  say "== 6. claude-swap：多账号自动切换"
  if ! command -v uv >/dev/null; then
    say "  缺 uv（brew install uv），跳过"
  else
    run uv tool install 'claude-swap[menubar]==1.5.0' || say "  claude-swap 没装上"
    CSWAP_BIN="$HOME/.local/bin/cswap"
    if [ -x "$CSWAP_BIN" ] || [ "$DRY" = 1 ]; then
      run "$CSWAP_BIN" add || say "  当前登录的号没加进去（没登录 Claude Code 或已加过）"
      run "$CSWAP_BIN" menubar --install-service --auto-switch || say "  菜单栏服务没装上，手动跑：cswap menubar --install-service --auto-switch"
      say "  其余的号逐个加：cswap login（在浏览器里先切到目标组织再授权）；看状态：cswap list"
    fi
  fi
fi

if [ "$AUTOWORK" = 1 ]; then
  say "== 7. claude-autowork：到点叫醒 Claude 自己干活"
  AW="$HOME/claude-autowork"
  if [ -e "$AW" ]; then
    say "  已有 ${AW}，不覆盖"
  else
    run cp -R "$KIT/autowork/claude-autowork" "$AW"
    say "  已放到 ${AW}"
  fi
  if [ ! -e "$HOME/.config/claude-autowork/config.env" ]; then
    run mkdir -p "$HOME/.config/claude-autowork"
    run cp "$KIT/autowork/claude-autowork/config.env.example" "$HOME/.config/claude-autowork/config.env"
    say "  配置样例已放到 ~/.config/claude-autowork/config.env，FEISHU_OWNER_OPEN_ID 要你自己填"
  fi
  if [ "$DRY" = 0 ]; then
    (cd "$AW" && ./install.sh --check) || say "  预检没过，照上面缺的补齐；补完在 ${AW} 里跑 ./install.sh 才会真的装 launchd 任务"
  fi
  say "  这一步只做预检，没有装任何定时任务。照 ${AW}/README.md 的「安装」配好后再跑 ./install.sh"
fi

say ""
if [ "$DRY" = 1 ]; then say "预览结束，没改任何东西。"; exit 0; fi
say "装完了。被替换的旧文件（如有）备份在 ${BACKUP}"
say "接下来：完全退出再打开 iTerm2；设置 → 描述文件里选「白鹭」→ 其他操作 → 设为默认；重启 Claude Code。"
say "cc dp / cc gm / cc gp 第一次用之前各跑一次 setup，比如：cc gp setup"

# Xiaolu · xiaolu-cc-kit

[中文](README.md)

<img src="docs/images/xiaolu.png" alt="Xiaolu" width="200" align="right">

An iTerm2 + Claude Code CLI setup exported from a Mac in daily use. macOS only. No keys or accounts are included.

- **Xiaolu (小鹭)**: a mascot in the Claude Code status line. Her face and line change with context usage, rate limits, tool errors and the time of day. Rules only, no model calls, no tokens.
- **Bailu theme**: rice-paper background with a vermilion accent, and a night-ink variant for dark mode, shared by iTerm2 and Claude Code.
- **`cc` launcher**: `cc` starts Claude Code; `cc dp` / `cc gm` / `cc gp` run it on other providers through an Anthropic-compatible endpoint. New iTerm2 tabs start `cc`.
- **Two safety hooks**: one blocks commands like `rm -rf ~`, the other blocks foreground waiting.
- **claude-autowork** (optional): launchd jobs that wake Claude Code to work on Linear issues and due Reminders, then hand the session to a new iTerm2 tab.

<br clear="right">

![Screenshot](docs/images/screenshot.png)

![Status line preview](docs/images/statusline-preview.svg)

Xiaolu's lines are in Chinese; edit [`claude/statusline-xiaolu.mjs`](claude/statusline-xiaolu.mjs) to change them.

## Xiaolu only

```bash
git clone https://github.com/hllqkb/xiaolu-cc-kit.git
cp xiaolu-cc-kit/claude/statusline-xiaolu.mjs ~/.claude/
```

Then add to `~/.claude/settings.json`:

```json
{
  "statusLine": {
    "type": "command",
    "command": "node \"$HOME/.claude/statusline-xiaolu.mjs\"",
    "refreshInterval": 300
  }
}
```

With [claude-hud](https://github.com/jarrodwatts/claude-hud) installed she sits at the end of its first line; without it she takes a line of her own.

## Everything

```bash
brew install --cask iterm2 font-lxgw-wenkai
brew install node fzf eza bat
git clone https://github.com/hllqkb/xiaolu-cc-kit.git
cd xiaolu-cc-kit
bash install.sh --dry-run   # prints what it would change
bash install.sh
```

Files that differ are backed up to `~/.claude/kit-backup-<time>/` first. The full guide, options and caveats are in the [Chinese README](README.md).

## License

[MIT](LICENSE) for this repository's own code, palette and artwork. `plugins/` holds copies of other people's plugins for offline install (`bash install.sh --bundled-plugins`); they stay under their own licenses, listed in [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md).

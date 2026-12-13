# reels-agent

**Productivity: outsourced.** A Claude Code plugin. You press Enter, Claude starts working, and a side agent opens a pane next to it and starts doomscrolling short-form videos, rendered as truecolor pixel art right in your terminal. When Claude finishes, the pane closes and you're back to "work".

```
┌───────────────────────────────┬─────────────────────┐
│ claude                        │ 🤖 side-agent · 12  │
│ ✻ Refactoring auth module…    │ ╭──────━━━━──────╮  │
│                               │ │▛▀▜▄▟ a reel ▙▄▟│  │
│                               │ │▄▟▙▀▜▛▀▜▄▟▙▀▜▛▀▜│  │
│                               │ ╰━━━━━━━━━───────╯  │
│                               │ @someone            │
│                               │ ♥ 1.2M  💬 33K  ↗   │
│                               │ claude is working.  │
│                               │ you are not.        │
└───────────────────────────────┴─────────────────────┘
```

## Install

| Where you use Claude | How to install |
|---|---|
| **Claude Code in a terminal** | type `/plugin install reels-agent --marketplace AnasKhan0607/reels-agent` |
| **Claude desktop app (Code tab)** | click **+** next to the prompt box → **Add plugins** → add marketplace `AnasKhan0607/reels-agent` → install **reels-agent** |
| **VS Code / Cursor extension** | type `/plugins` → **Marketplaces** → add `AnasKhan0607/reels-agent` → **Plugins** → install **reels-agent** |
| **JetBrains** | same as terminal (it runs Claude Code in the IDE terminal) |

On older Claude Code versions, add the marketplace first:

```
/plugin marketplace add AnasKhan0607/reels-agent
/plugin install reels-agent@reels-agent
```

### Where the reels show up

| Claude is running in… | reels open in… |
|---|---|
| tmux | a pane split to the right |
| [herdr](https://herdr.dev) | a pane split to the right |
| anything else on macOS (plain terminal, desktop app, VS Code, …) | a small Terminal window that closes when Claude finishes |
| anything else on Linux | nothing yet: run Claude inside tmux |

The first time on macOS without tmux, macOS asks once whether Claude may control Terminal. Click OK. Scripted `claude -p` and SDK runs never open anything.

**Not supported:** regular claude.ai chat and Claude Code on the web. They can't run commands on your computer, so there's nowhere to put the pane.

### Team install

To offer it to everyone who opens a repo, commit this to the repo's `.claude/settings.json`:

```json
{
  "extraKnownMarketplaces": {
    "reels-agent": { "source": { "source": "github", "repo": "AnasKhan0607/reels-agent" } }
  },
  "enabledPlugins": { "reels-agent@reels-agent": true }
}
```

### Requirements

- macOS or Linux
- `python3`, `ffmpeg`, and `node` (or `deno`/`bun`, used by yt-dlp to talk to YouTube)
  - macOS: `brew install ffmpeg node`
  - Debian/Ubuntu: `sudo apt install ffmpeg nodejs python3-venv`

On first run, the player installs its Python dependencies (yt-dlp, numpy) into `~/.local/share/reels-agent/venv`. This takes a few seconds, once.

## Turning it on and off

Type into the Claude prompt:

| prompt | does |
|---|---|
| `/reels` | flip on/off |
| `/reels off` | turn off and close any open reels pane (touch grass mode) |
| `/reels on` | turn back on, reels open on your next prompt |
| `/reels status` | show whether it's on |

These are handled instantly by the plugin's hook and never sent to Claude.

## How it works

The plugin is three Claude Code hooks and one slash command:

| hook | runs |
|---|---|
| `UserPromptSubmit` | opens the side pane (`tmux split-window`, `herdr pane split`, or a Terminal window), or handles `/reels …` |
| `Stop` | closes the pane when Claude finishes |
| `SessionEnd` | closes the pane when you quit |

The pane runs a small player:

- **Videos:** YouTube Shorts (480p) from random hashtags, fetched with yt-dlp. A few are pre-downloaded in the background so swipes don't stall, and each clip is deleted after it plays. Playback is muted.
- **Viewing:** each reel is watched for 3–11 s, then auto-swiped with an ease-out slide. There's a 30% chance of a "like".
- **Rendering:** each terminal cell draws a 2×2 block of pixels using Unicode quadrant characters, in 24-bit color, with synchronized output so frames don't tear. Run with `--mode half` for smoother color with softer edges.

Hooks only use the Python standard library, so they never slow down your prompt.

## Run it by hand

```bash
scripts/reels-agent play              # doomscroll in the current terminal
scripts/reels-agent play --mode half  # smoother colour, softer edges
scripts/reels-agent toggle off        # same as /reels off
```

## Uninstall

```
/plugin uninstall reels-agent
```

Then optionally `rm -rf ~/.local/share/reels-agent ~/.cache/reels-agent`.

To keep the plugin but never open separate windows, set `REELS_AGENT_WINDOW=0` in your environment.

## License

MIT

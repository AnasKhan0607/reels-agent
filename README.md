# reels-agent

You press Enter. Claude starts working. A side agent opens a pane next to it in [herdr](https://herdr.dev) and starts doomscrolling short-form videos, rendered as truecolor pixel art right in the terminal. When Claude finishes, the pane closes and you're back to "work".

```
┌──────────────────────────────┬────────────────┐
│ claude                       │ 🤖 side-agent  │
│ ✻ Refactoring auth module…   │ @someone · lol │
│                              │ ▀▀▀▀▀▀▀▀▀▀▀▀▀▀ │
│                              │ ▀▀ (a reel) ▀▀ │
│                              │ ▀▀▀▀▀▀▀▀▀▀▀▀▀▀ │
│                              │ ♥ 1.2M 💬 33K  │
└──────────────────────────────┴────────────────┘
```

Videos are YouTube Shorts (480p) from random hashtags, muted, each watched for 3–11 s before auto-swiping (with a 30% chance of a like). They play inside a phone frame with a reel progress bar and a Reels-style caption.

Each character cell draws a 2×2 block of pixels using Unicode quadrant characters, with sharpened scaling and synchronized output, so frames don't tear. Use `--mode half` for smoother colour with softer edges.

## Setup

Requires herdr, ffmpeg and node (yt-dlp uses node to talk to YouTube).

```bash
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt
```

Hooks in `~/.claude/settings.json`:

```json
"UserPromptSubmit": [{ "hooks": [{ "type": "command", "timeout": 10,
  "command": "cd ~/Desktop/reels-agent && .venv/bin/python -m reels_agent hook-start" }] }],
"Stop":       [{ "hooks": [{ "type": "command", "timeout": 10,
  "command": "cd ~/Desktop/reels-agent && .venv/bin/python -m reels_agent hook-stop" }] }],
"SessionEnd": [{ "hooks": [{ "type": "command", "timeout": 10,
  "command": "cd ~/Desktop/reels-agent && .venv/bin/python -m reels_agent hook-stop" }] }]
```

The hooks do nothing outside herdr.

## Turning it on and off

Type into the Claude prompt:

| prompt | does |
|---|---|
| `/reels` | flip on/off |
| `/reels off` | turn off and close any open reels pane (touch grass mode) |
| `/reels on` | turn back on, reels open on your next prompt |
| `/reels status` | show whether it's on |

The `UserPromptSubmit` hook catches these, applies them instantly and doesn't send them to Claude. A `/reels` command file in `~/.claude/commands/reels.md` registers the name and works as a fallback:

```markdown
---
description: Turn the reels side agent on or off
argument-hint: "[on|off|status]"
allowed-tools: Bash(cd ~/Desktop/reels-agent && .venv/bin/python -m reels_agent toggle:*)
---
!`cd ~/Desktop/reels-agent && .venv/bin/python -m reels_agent toggle $ARGUMENTS`

Reply with only the status line above, nothing else.
```

## Commands

```bash
.venv/bin/python -m reels_agent play           # doomscroll in the current terminal (--mode quad|half)
.venv/bin/python -m reels_agent off            # stop opening the pane, close open ones
.venv/bin/python -m reels_agent on             # resume brainrot
.venv/bin/python -m reels_agent toggle         # flip it
```

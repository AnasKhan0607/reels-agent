---
description: Turn the reels side agent on or off (/reels, /reels on, /reels off, /reels status)
argument-hint: "[on|off|status]"
allowed-tools: Bash(bash "${CLAUDE_PLUGIN_ROOT}/scripts/reels-agent" toggle:*)
---
!`bash "${CLAUDE_PLUGIN_ROOT}/scripts/reels-agent" toggle $ARGUMENTS`

Reply with only the status line above, nothing else.

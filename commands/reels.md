---
description: Turn the reels side agent on or off and pair your phone to send it reels (/reels, /reels on, /reels off, /reels status, /reels pair)
argument-hint: "[on|off|status|pair]"
allowed-tools: Bash(bash "${CLAUDE_PLUGIN_ROOT}/scripts/reels-agent" toggle:*)
---
!`bash "${CLAUDE_PLUGIN_ROOT}/scripts/reels-agent" toggle $ARGUMENTS`

Reply with only the output above, exactly as printed, nothing else.

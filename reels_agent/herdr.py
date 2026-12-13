"""Claude Code hooks: open a reels pane beside Claude while it works, close it when done."""
import json
import os
import re
import shlex
import subprocess
import sys
from pathlib import Path

from .feed import CACHE

STATE = CACHE / "panes"
DISABLED = CACHE / "disabled"
ROOT = Path(__file__).resolve().parent.parent


def _herdr(*args):
    r = subprocess.run(["herdr", *args], capture_output=True, text=True, timeout=10)
    try:
        return json.loads(r.stdout) if r.returncode == 0 else None
    except json.JSONDecodeError:
        return None


def _state_file():
    pane = os.environ.get("HERDR_PANE_ID", "")
    return STATE / re.sub(r"[^A-Za-z0-9_-]", "_", pane)


def _in_herdr():
    return os.environ.get("HERDR_ENV") == "1" and os.environ.get("HERDR_PANE_ID")


def start():
    if not _in_herdr() or DISABLED.exists():
        return
    sf = _state_file()
    if sf.exists():
        pane = sf.read_text().strip()
        if pane and _herdr("pane", "get", pane):
            return  # already scrolling
    res = _herdr("pane", "split", "--current", "--direction", "right", "--ratio", "0.6", "--no-focus")
    try:
        pane = res["result"]["pane"]["pane_id"]
    except (TypeError, KeyError):
        return
    STATE.mkdir(parents=True, exist_ok=True)
    sf.write_text(pane)
    cmd = f"cd {shlex.quote(str(ROOT))} && clear && exec {shlex.quote(sys.executable)} -m reels_agent play"
    _herdr("pane", "rename", pane, "🤖 side-agent")
    _herdr("pane", "run", pane, cmd)


def stop():
    if not _in_herdr():
        return
    sf = _state_file()
    if not sf.exists():
        return
    pane = sf.read_text().strip()
    sf.unlink(missing_ok=True)
    if pane:
        _herdr("pane", "close", pane)


def is_enabled():
    return not DISABLED.exists()


def set_enabled(on):
    """Turn the side agent on/off. Turning it off also closes any open side panes."""
    DISABLED.parent.mkdir(parents=True, exist_ok=True)
    if on:
        DISABLED.unlink(missing_ok=True)
        return
    DISABLED.touch()
    for sf in STATE.glob("*") if STATE.exists() else []:
        pane = sf.read_text().strip()
        sf.unlink(missing_ok=True)
        if pane:
            _herdr("pane", "close", pane)


TOGGLE = re.compile(r"^\s*/?reels(?:[\s-]+(on|off|toggle|status))?\s*$", re.I)


def handle_toggle(prompt):
    """If the prompt is a toggle command, apply it and return a status message, else None."""
    m = TOGGLE.match(prompt or "")
    if not m:
        return None
    action = (m.group(1) or "toggle").lower()
    if action == "toggle":
        set_enabled(not is_enabled())
    elif action in ("on", "off"):
        set_enabled(action == "on")
    return status()


def status():
    return ("🤖 side agent ON: reels open while Claude works" if is_enabled()
            else "🌱 side agent OFF: touch grass mode")


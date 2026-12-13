"""Open/close the side pane next to Claude. Supports herdr and tmux. Standard library only,
so the Claude Code hooks run with plain python3 and never wait on a dependency install."""
import json
import os
import re
import shlex
import subprocess
from pathlib import Path

CACHE = Path(os.environ.get("XDG_CACHE_HOME", Path.home() / ".cache")) / "reels-agent"
STATE = CACHE / "panes"
DISABLED = CACHE / "disabled"
ROOT = Path(__file__).resolve().parent.parent
LAUNCHER = ROOT / "bin" / "reels-agent"
PANE_SHARE = 40  # % of Claude's pane the reels take


def _run(cmd):
    try:
        return subprocess.run(cmd, capture_output=True, text=True, timeout=10)
    except (OSError, subprocess.TimeoutExpired):
        return None


class Herdr:
    name = "herdr"

    @staticmethod
    def detect():
        return os.environ.get("HERDR_ENV") == "1" and os.environ.get("HERDR_PANE_ID")

    def _json(self, *args):
        r = _run(["herdr", *args])
        try:
            return json.loads(r.stdout) if r and r.returncode == 0 else None
        except json.JSONDecodeError:
            return None

    def caller(self):
        return os.environ["HERDR_PANE_ID"]

    def open(self, cmd):
        res = self._json("pane", "split", "--current", "--direction", "right",
                         "--ratio", str(1 - PANE_SHARE / 100), "--no-focus")
        try:
            pane = res["result"]["pane"]["pane_id"]
        except (TypeError, KeyError):
            return None
        self._json("pane", "rename", pane, "🤖 side-agent")
        self._json("pane", "run", pane, f"clear && exec {cmd}")
        return pane

    def alive(self, pane):
        return self._json("pane", "get", pane) is not None

    def close(self, pane):
        self._json("pane", "close", pane)


class Tmux:
    name = "tmux"

    @staticmethod
    def detect():
        return os.environ.get("TMUX") and os.environ.get("TMUX_PANE")

    def caller(self):
        return os.environ["TMUX_PANE"]

    def open(self, cmd):
        r = _run(["tmux", "split-window", "-h", "-d", "-t", self.caller(), "-l", f"{PANE_SHARE}%",
                  "-P", "-F", "#{pane_id}", cmd])
        return r.stdout.strip() if r and r.returncode == 0 and r.stdout.strip() else None

    def alive(self, pane):
        r = _run(["tmux", "display-message", "-p", "-t", pane, "#{pane_id}"])
        return bool(r and r.returncode == 0 and r.stdout.strip() == pane)

    def close(self, pane):
        _run(["tmux", "kill-pane", "-t", pane])


# tmux first: if both are set, Claude is in tmux running inside a herdr pane (innermost wins)
BACKENDS = {b.name: b for b in (Tmux, Herdr)}


def backend():
    for b in BACKENDS.values():
        if b.detect():
            return b()
    return None


def _state_file(be):
    return STATE / f"{be.name}-{re.sub(r'[^A-Za-z0-9_-]', '_', be.caller())}"


def start():
    be = backend()
    if not be or not is_enabled():
        return
    sf = _state_file(be)
    if sf.exists():
        pane = sf.read_text().strip()
        if pane and be.alive(pane):
            return  # already scrolling
    pane = be.open(f"{shlex.quote(str(LAUNCHER))} play")
    if pane:
        STATE.mkdir(parents=True, exist_ok=True)
        sf.write_text(pane)


def stop():
    be = backend()
    if not be:
        return
    sf = _state_file(be)
    if sf.exists():
        pane = sf.read_text().strip()
        sf.unlink(missing_ok=True)
        if pane:
            be.close(pane)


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
        kind, _, _ = sf.name.partition("-")
        pane = sf.read_text().strip()
        sf.unlink(missing_ok=True)
        if pane and kind in BACKENDS:
            BACKENDS[kind]().close(pane)


TOGGLE = re.compile(r"^\s*/?reels(?:-agent:reels)?(?:[\s-]+(on|off|toggle|status))?\s*$", re.I)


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
    where = backend()
    note = "" if where else " (open Claude inside herdr or tmux to see it)"
    return ("🤖 side agent ON: reels open while Claude works" + note if is_enabled()
            else "🌱 side agent OFF: touch grass mode")

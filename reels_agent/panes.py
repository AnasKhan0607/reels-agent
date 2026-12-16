"""Open/close the side pane next to Claude: a tmux or herdr pane, or a macOS Terminal window. Standard library only,
so the Claude Code hooks run with plain python3 and never wait on a dependency install."""
import json
import os
import re
import shlex
import signal
import subprocess
import sys
import time
from pathlib import Path

CACHE = Path(os.environ.get("XDG_CACHE_HOME", Path.home() / ".cache")) / "reels-agent"
STATE = CACHE / "panes"
DISABLED = CACHE / "disabled"
ROOT = Path(__file__).resolve().parent.parent
LAUNCHER = ROOT / "scripts" / "reels-agent"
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


def _applescript_str(s):
    return '"' + s.replace("\\", "\\\\").replace('"', '\\"') + '"'


class MacWindow:
    """Fallback for macOS when Claude isn't in a multiplexer (plain terminal, desktop app,
    IDE extension): open the reels in a small Terminal.app window instead of a pane."""
    name = "window"

    @staticmethod
    def detect():
        if sys.platform != "darwin" or os.environ.get("REELS_AGENT_WINDOW") == "0":
            return False
        if os.environ.get("CLAUDE_CODE_ENTRYPOINT", "").startswith("sdk"):
            return False  # scripted `claude -p` / SDK runs: nobody is watching
        return os.environ.get("CLAUDE_CODE_SESSION_ATTENDED") != "0"

    def caller(self):
        return os.environ.get("CLAUDE_CODE_SESSION_ID") or os.environ.get("CLAUDE_PID") or str(os.getppid())

    def _pidfile(self, wid):
        return STATE / "pids" / f"{wid}.pid"

    def _osa(self, script):
        r = _run(["osascript", "-e", script])
        return r.stdout.strip() if r and r.returncode == 0 else None

    def open(self, cmd):
        (STATE / "pids").mkdir(parents=True, exist_ok=True)
        tmp = STATE / "pids" / f"pending-{os.getpid()}"
        shell = f"printf '\\033]0;🤖 side-agent\\007'; echo $$ > {shlex.quote(str(tmp))}; exec {cmd}"
        wid = self._osa(f'''
            tell application "Terminal"
                set t to do script {_applescript_str(shell)}
                set number of columns of t to 52
                set number of rows of t to 46
                set w to first window whose tabs contains t
                return id of w
            end tell''')
        if not wid:
            return None
        for _ in range(20):  # wait for the shell to write its pid
            if tmp.exists():
                tmp.rename(self._pidfile(wid))
                break
            time.sleep(0.05)
        return wid

    def alive(self, wid):
        return self._osa(f'tell application "Terminal" to return exists window id {int(wid)}') == "true"

    def close(self, wid):
        pf = self._pidfile(wid)
        try:
            os.kill(int(pf.read_text().strip()), signal.SIGTERM)  # stop the player so Terminal won't ask
            time.sleep(0.3)
        except (OSError, ValueError):
            pass
        pf.unlink(missing_ok=True)
        self._osa(f'tell application "Terminal" to close (every window whose id is {int(wid)}) saving no')


# Innermost wins: tmux inside a herdr pane beats herdr; a separate window is the last resort.
BACKENDS = {b.name: b for b in (Tmux, Herdr, MacWindow)}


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
        if not sf.is_file():
            continue
        kind, _, _ = sf.name.partition("-")
        pane = sf.read_text().strip()
        sf.unlink(missing_ok=True)
        if pane and kind in BACKENDS:
            BACKENDS[kind]().close(pane)


TOGGLE = re.compile(r"^\s*/?reels(?:-agent:reels)?(?:[\s-]+(on|off|toggle|status|pair(?:\s+new)?))?\s*$", re.I)


def handle_toggle(prompt):
    """If the prompt is a toggle command, apply it and return a status message, else None."""
    m = TOGGLE.match(prompt or "")
    if not m:
        return None
    action = " ".join((m.group(1) or "toggle").lower().split())
    if action.startswith("pair"):
        from . import inbox
        return inbox.instructions(inbox.pair(new=action == "pair new"))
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

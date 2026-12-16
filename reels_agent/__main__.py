import argparse
import json
import os
import sys


def main():
    p = argparse.ArgumentParser(prog="reels_agent", description="A side agent that doomscrolls while Claude works.")
    sub = p.add_subparsers(dest="cmd", required=True)
    pl = sub.add_parser("play", help="doomscroll in this terminal")
    pl.add_argument("--min", type=float, default=3.0, help="min seconds per reel")
    pl.add_argument("--max", type=float, default=11.0, help="max seconds per reel")
    pl.add_argument("--mode", choices=["quad", "half"], default="quad",
                    help="quad = sharper (2x2 px per cell), half = smoother colour (1x2 px per cell)")
    sub.add_parser("hook-start", help="(hook) open the side pane (herdr or tmux)")
    sub.add_parser("hook-stop", help="(hook) close the side pane")
    sub.add_parser("on", help="enable auto-open while Claude works")
    sub.add_parser("off", help="disable auto-open and close open panes (touch grass mode)")
    t = sub.add_parser("toggle", help="flip on/off, or set it: toggle on|off|status")
    t.add_argument("state", nargs="*", default=["toggle"], help="on | off | toggle | status | pair [new]")
    pr = sub.add_parser("pair", help="set up sending reels from your phone")
    pr.add_argument("new", nargs="?", help="'new' makes a fresh private link")
    pr.add_argument("--server", default="https://ntfy.sh", help="ntfy server (self-host for full privacy)")
    sh = sub.add_parser("share", help="send a reel to the side agent from this machine")
    sh.add_argument("url")
    sub.add_parser("status", help="show whether it's on")
    a = p.parse_args()

    if a.cmd == "play":
        from .player import main as play
        play(min_watch=a.min, max_watch=a.max, mode=a.mode)
    elif a.cmd in ("hook-start", "hook-stop"):
        if os.environ.get("REELS_AGENT_CHILD"):
            return  # the side agent's own `claude -p` reaction run
        raw = sys.stdin.read() if not sys.stdin.isatty() else ""
        try:
            from . import panes
            if a.cmd == "hook-start":
                try:
                    prompt = json.loads(raw).get("prompt", "") if raw.strip() else ""
                except (json.JSONDecodeError, AttributeError):
                    prompt = ""
                msg = panes.handle_toggle(prompt)
                if msg:  # a "/reels ..." prompt: apply it and don't send it to Claude
                    print(json.dumps({"decision": "block", "reason": msg}))
                    return
                panes.start()
            else:
                panes.stop()
        except Exception as e:  # hooks must never break Claude
            print(f"reels-agent: {e}", file=sys.stderr)
    elif a.cmd == "pair":
        from . import inbox
        print(inbox.instructions(inbox.pair(a.server, new=a.new == "new")))
    elif a.cmd == "share":
        from . import inbox
        print("📲", inbox.share(a.url))
    elif a.cmd in ("on", "off", "toggle", "status"):
        from . import panes
        want = " ".join(a.state) if a.cmd == "toggle" else a.cmd
        if want.startswith("pair"):
            print(panes.handle_toggle("reels " + want) or "usage: pair [new]")
            return
        if want == "toggle":
            panes.set_enabled(not panes.is_enabled())
        elif want != "status":
            panes.set_enabled(want == "on")
        print(panes.status())


if __name__ == "__main__":
    main()

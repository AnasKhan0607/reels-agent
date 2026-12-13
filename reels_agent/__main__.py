import argparse
import sys


def main():
    p = argparse.ArgumentParser(prog="reels_agent", description="A side agent that doomscrolls while Claude works.")
    sub = p.add_subparsers(dest="cmd", required=True)
    pl = sub.add_parser("play", help="doomscroll in this terminal")
    pl.add_argument("--min", type=float, default=3.0, help="min seconds per reel")
    pl.add_argument("--max", type=float, default=11.0, help="max seconds per reel")
    pl.add_argument("--mode", choices=["quad", "half"], default="quad",
                    help="quad = sharper (2x2 px per cell), half = smoother colour (1x2 px per cell)")
    sub.add_parser("hook-start", help="(hook) open the side pane in herdr")
    sub.add_parser("hook-stop", help="(hook) close the side pane")
    sub.add_parser("on", help="enable auto-open while Claude works")
    sub.add_parser("off", help="disable auto-open (touch grass mode)")
    a = p.parse_args()

    if a.cmd == "play":
        from .player import main as play
        play(min_watch=a.min, max_watch=a.max, mode=a.mode)
    elif a.cmd in ("hook-start", "hook-stop"):
        sys.stdin.read() if not sys.stdin.isatty() else None
        try:
            from . import herdr
            herdr.start() if a.cmd == "hook-start" else herdr.stop()
        except Exception as e:  # hooks must never break Claude
            print(f"reels-agent: {e}", file=sys.stderr)
    elif a.cmd in ("on", "off"):
        from .herdr import DISABLED
        DISABLED.parent.mkdir(parents=True, exist_ok=True)
        if a.cmd == "off":
            DISABLED.touch()
            print("side agent disabled. go touch grass.")
        else:
            DISABLED.unlink(missing_ok=True)
            print("side agent enabled. brainrot resumes on your next prompt.")


if __name__ == "__main__":
    main()

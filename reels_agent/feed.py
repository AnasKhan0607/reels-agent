"""Finds short-form videos and keeps a few downloaded ahead of time."""
import json
import os
import queue
import shutil
import random
import subprocess
import sys
import threading
import time
from pathlib import Path

from .panes import CACHE
CLIPS = CACHE / "clips" / str(os.getpid())  # per player, so parallel panes don't clash
YTDLP = str(Path(sys.executable).with_name("yt-dlp"))
TAGS = ["funny", "memes", "satisfying", "cats", "dogs", "fyp", "viral", "comedy", "skit", "fails", "asmr", "cooking"]


JS = next((j for j in ("node", "deno", "bun") if shutil.which(j)), None)


def _run(args, timeout):
    js = ["--js-runtimes", JS] if JS else []
    return subprocess.run([YTDLP, "-q", "--no-warnings", *js, *args],
                          capture_output=True, text=True, timeout=timeout)


def list_ids(tag, n=30):
    r = _run(["--flat-playlist", "--print", "id", "--playlist-end", str(n),
              f"https://www.youtube.com/hashtag/{tag}/shorts"], timeout=60)
    return [x.strip() for x in r.stdout.splitlines() if x.strip()]


def download(url, name, max_size="15M", max_len=90):
    """Returns a clip dict (path, title, channel, desc, duration) or None."""
    out = CLIPS / f"{name}.mp4"
    out.parent.mkdir(parents=True, exist_ok=True)
    r = _run(["-S", "res:480,vcodec:h264", "-f", "bv*[ext=mp4]/b[ext=mp4]/bv*/b", "--max-filesize", max_size,
              "--match-filter", f"duration<={max_len}", "-o", str(out), "--force-overwrites", "--no-playlist",
              "--print", "%(.{title,channel,uploader,description,duration})j", "--no-simulate", url], timeout=120)
    if r.returncode != 0 or not out.exists():
        return None
    try:
        meta = json.loads((r.stdout.strip().splitlines() or ["{}"])[-1])
    except ValueError:
        meta = {}
    return {"path": out, "title": meta.get("title") or "", "channel": meta.get("channel") or meta.get("uploader") or "",
            "desc": meta.get("description") or "", "duration": meta.get("duration")}


def _alive(pid):
    try:
        os.kill(pid, 0)
        return True
    except (OSError, ValueError):
        return False


def _clean_dead():
    """Remove clip folders left behind by players whose pane was closed."""
    for d in (CACHE / "clips").glob("*"):
        if not (d.is_dir() and d.name.isdigit() and _alive(int(d.name))):
            shutil.rmtree(d, ignore_errors=True)


class Feed:
    def __init__(self, ahead=3):
        self.ready = queue.Queue(maxsize=ahead)
        self.seen = set()
        self.shared = queue.Queue()   # reels sent from your phone jump the line
        self.status = "warming up the algorithm…"
        self.note = None              # short-lived message, e.g. a share that couldn't be opened
        _clean_dead()
        threading.Thread(target=self._fill, daemon=True).start()
        threading.Thread(target=self._inbox, daemon=True).start()

    def _inbox(self):
        from . import inbox
        from .react import react
        n = 0
        while True:
            try:
                for url in inbox.fetch():
                    n += 1
                    self.note = "📲 incoming reel from your phone…"
                    clip = download(url, f"shared{n}", max_size="60M", max_len=180)
                    if not clip:
                        self.note = "📲 couldn't open that link (private, or the site wants a login)"
                        continue
                    self.note = "📲 got it, watching…"
                    work = CLIPS / f"shared{n}"
                    work.mkdir(parents=True, exist_ok=True)
                    clip["reaction"] = react(clip["path"], clip["title"], clip["channel"], clip["desc"],
                                             clip["duration"], work)
                    clip["shared"] = True
                    self.note = None
                    self.shared.put(clip)
            except Exception:
                pass  # offline / server hiccup: try again
            time.sleep(4)

    def _fill(self):
        pending = []
        while True:
            try:
                if not pending:
                    tag = random.choice(TAGS)
                    self.status = f"searching #{tag}…"
                    pending = [v for v in list_ids(tag) if v not in self.seen]
                    random.shuffle(pending)
                    if not pending:
                        continue
                vid = pending.pop()
                self.seen.add(vid)
                self.status = "buffering brainrot…"
                clip = download(f"https://www.youtube.com/shorts/{vid}", vid)
                if clip:
                    self.ready.put(clip)  # blocks while we're far enough ahead
            except Exception as e:  # network hiccup: keep trying
                self.status = f"algorithm hiccup: {type(e).__name__}"

    def has_shared(self):
        return not self.shared.empty()

    def next(self, timeout=0.2):
        try:
            return self.shared.get_nowait()
        except queue.Empty:
            pass
        try:
            return self.ready.get(timeout=timeout)
        except queue.Empty:
            return None

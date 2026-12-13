"""Finds short-form videos and keeps a few downloaded ahead of time."""
import os
import queue
import shutil
import random
import subprocess
import sys
import threading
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


def download(vid):
    """Returns (path, title, channel) or None."""
    out = CLIPS / f"{vid}.mp4"
    out.parent.mkdir(parents=True, exist_ok=True)
    r = _run(["-S", "res:480,vcodec:h264", "-f", "bv*[ext=mp4]/b[ext=mp4]/bv*/b", "--max-filesize", "15M",
              "--match-filter", "duration<=90", "-o", str(out), "--force-overwrites",
              "--print", "%(title)s\t%(channel)s", "--no-simulate",
              f"https://www.youtube.com/shorts/{vid}"], timeout=90)
    if r.returncode != 0 or not out.exists():
        return None
    title, _, channel = (r.stdout.strip().splitlines() or ["\t"])[-1].partition("\t")
    return out, title, channel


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
        self.status = "warming up the algorithm…"
        _clean_dead()
        threading.Thread(target=self._fill, daemon=True).start()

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
                clip = download(vid)
                if clip:
                    self.ready.put(clip)  # blocks while we're far enough ahead
            except Exception as e:  # network hiccup: keep trying
                self.status = f"algorithm hiccup: {type(e).__name__}"

    def next(self, timeout=0.2):
        try:
            return self.ready.get(timeout=timeout)
        except queue.Empty:
            return None

"""Plays clips in the terminal as truecolor half-block pixel art and auto-swipes."""
import os
import random
import signal
import subprocess
import sys
import time

import numpy as np

from .feed import Feed

FPS = 15
HEADER, FOOTER = 2, 3

# fixed-width cell: ESC[38;2;RRR;GGG;BBB;48;2;RRR;GGG;BBBm▀  (zero-padded so numpy can fill digits)
CELL = np.frombuffer(b"\x1b[38;2;000;000;000;48;2;000;000;000m\xe2\x96\x80", dtype=np.uint8)
FG = [(7, 0), (11, 1), (15, 2)]
BG = [(24, 0), (28, 1), (32, 2)]

PINK, DIM, WHITE, RESET = "\x1b[38;2;255;92;147m", "\x1b[38;2;139;148;158m", "\x1b[38;2;230;237;243m", "\x1b[0m"

QUIPS = [
    "claude is working. you are not.",
    "this is called 'parallel processing'",
    "letting the agent cook 🍳",
    "productivity: outsourced",
    "touching grass: deprecated",
    "your PR is being written by someone else",
    "senior enter-key engineer at work",
    "reviewing claude's code (not really)",
]


def _out(s):
    sys.stdout.write(s)
    sys.stdout.flush()


def render(img, top_row, left_col):
    """img: (2*rows, cols, 3) uint8 -> one ANSI string."""
    rows, cols = img.shape[0] // 2, img.shape[1]
    up, lo = img[0::2], img[1::2]
    buf = np.tile(CELL, (rows, cols, 1))
    for src, offs in ((up, FG), (lo, BG)):
        for pos, ch in offs:
            v = src[:, :, ch]
            buf[:, :, pos] = 48 + v // 100
            buf[:, :, pos + 1] = 48 + (v // 10) % 10
            buf[:, :, pos + 2] = 48 + v % 10
    lines = [f"\x1b[{top_row + r};{left_col}H".encode() + buf[r].tobytes() + b"\x1b[0m" for r in range(rows)]
    return b"".join(lines).decode()


def _fmt_k(n):
    return f"{n/1_000_000:.1f}M" if n >= 1_000_000 else f"{n/1000:.1f}K" if n >= 1000 else str(n)


class Player:
    def __init__(self, min_watch=3.0, max_watch=11.0):
        self.min_watch, self.max_watch = min_watch, max_watch
        self.feed = Feed()
        self.count = 0
        self.last = None
        self.started = time.time()

    # geometry -------------------------------------------------------------
    def geometry(self):
        cols, rows = os.get_terminal_size()
        vid_rows = max(rows - HEADER - FOOTER, 4)
        h = vid_rows * 2
        w = min(cols, int(h * 9 / 16 + 0.5) or 1)  # portrait, ~square pixels with half-blocks
        w -= w % 2
        left = (cols - w) // 2 + 1
        return cols, rows, w, h, left

    # chrome ---------------------------------------------------------------
    def header(self, cols, title, channel):
        mins = int((time.time() - self.started) // 60)
        line1 = f" 🤖 side-agent · reel #{self.count} · {mins}m doomscrolled"
        line2 = f" @{channel or 'unknown'} · {title}"
        _out(f"\x1b[1;1H\x1b[2K{PINK}{line1[:cols]}{RESET}\x1b[2;1H\x1b[2K{DIM}{line2[:cols-1]}{RESET}")

    def footer(self, cols, rows, liked, likes, quip):
        heart = f"{PINK}♥{RESET}" if liked else "♡"
        l1 = f" {heart} {_fmt_k(likes)}   💬 {_fmt_k(likes // 37)}   ↗ share"
        _out(f"\x1b[{rows-2};1H\x1b[2K{WHITE}{l1}{RESET}"
             f"\x1b[{rows-1};1H\x1b[2K{DIM} {quip[:cols-2]}{RESET}"
             f"\x1b[{rows};1H\x1b[2K{DIM} ctrl+c to touch grass{RESET}")

    def waiting(self):
        cols, rows, *_ = self.geometry()
        dots = "." * (int(time.time() * 3) % 4)
        msg = f"{self.feed.status}{dots}"
        _out(f"\x1b[{rows // 2};1H\x1b[2K\x1b[{max((cols - len(msg)) // 2, 1)}G{DIM}{msg}{RESET}")

    # playback -------------------------------------------------------------
    def frames(self, path, w, h):
        cmd = ["ffmpeg", "-v", "quiet", "-stream_loop", "-1", "-i", str(path), "-an", "-vf",
               f"fps={FPS},scale={w}:{h}:force_original_aspect_ratio=decrease,"
               f"pad={w}:{h}:(ow-iw)/2:(oh-ih)/2", "-f", "rawvideo", "-pix_fmt", "rgb24", "-"]
        proc = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
        size = w * h * 3
        try:
            while True:
                data = proc.stdout.read(size)
                if len(data) < size:
                    return
                yield np.frombuffer(data, np.uint8).reshape(h, w, 3)
        finally:
            proc.kill()
            proc.wait()

    def swipe(self, old, new, top, left):
        h = old.shape[0]
        for k in range(1, 7):
            off = (h * k // 6) & ~1
            frame = np.concatenate([old[off:], new[:off]])
            _out(render(frame, top, left))
            time.sleep(1 / 60)

    def play_one(self, clip):
        path, title, channel = clip
        cols, rows, w, h, left = self.geometry()
        self.count += 1
        _out("\x1b[2J")
        self.header(cols, title, channel)
        watch = random.uniform(self.min_watch, self.max_watch)
        likes = random.randint(800, 4_000_000)
        liked = False
        like_at = random.uniform(1.0, watch) if random.random() < 0.3 else None
        quip = random.choice(QUIPS)
        self.footer(cols, rows, liked, likes, quip)
        t0 = time.monotonic()
        first = True
        frame = None
        for i, frame in enumerate(self.frames(path, w, h)):
            if first and self.last is not None and self.last.shape == frame.shape:
                self.swipe(self.last, frame, HEADER + 1, left)
            first = False
            _out(render(frame, HEADER + 1, left))
            el = time.monotonic() - t0
            if like_at is not None and not liked and el >= like_at:
                liked, likes = True, likes + 1
                self.footer(cols, rows, liked, likes, quip)
            if el >= watch or os.get_terminal_size() != (cols, rows):
                break
            time.sleep(max(0.0, t0 + (i + 1) / FPS - time.monotonic()))
        self.last = frame
        try:
            path.unlink()
        except OSError:
            pass

    def run(self):
        _out("\x1b[?1049h\x1b[?25l\x1b[2J")
        try:
            while True:
                clip = self.feed.next()
                if clip is None:
                    self.waiting()
                    continue
                self.play_one(clip)
        finally:
            _out("\x1b[0m\x1b[?25h\x1b[?1049l")


def main(**kw):
    signal.signal(signal.SIGHUP, lambda *_: sys.exit(0))
    signal.signal(signal.SIGTERM, lambda *_: sys.exit(0))
    try:
        Player(**kw).run()
    except KeyboardInterrupt:
        pass

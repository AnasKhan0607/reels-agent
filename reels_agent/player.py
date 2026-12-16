"""Plays clips in the terminal as truecolor pixel art inside a phone frame, and auto-swipes.

Rendering modes:
  quad  each cell is a 2x2 pixel block drawn with Unicode quadrant characters (sharper)
  half  each cell is 1x2 pixels drawn with ▀ (smoother colour, softer edges)
"""
import os
import random
import signal
import subprocess
import sys
import time
import unicodedata

import numpy as np

from .feed import Feed

FPS = 20
TOP = 1      # header rows above the phone
BOTTOM = 5   # blank row + 4 caption rows below the phone

# Fixed-width cell: ESC[38;2;RRR;GGG;BBB;48;2;RRR;GGG;BBBm + 3-byte glyph (zero-padded so numpy can fill digits)
CELL = np.frombuffer(b"\x1b[38;2;000;000;000;48;2;000;000;000m\xe2\x96\x80", dtype=np.uint8)
FG = [(7, 0), (11, 1), (15, 2)]
BG = [(24, 0), (28, 1), (32, 2)]
GLYPH = 36

# quadrant glyph for mask bits TL=1 TR=2 BL=4 BR=8 (0 is mapped to a full block)
QUADS = "█▘▝▀▖▌▞▛▗▚▐▜▄▙▟█"
QUAD_BYTES = np.array([list(c.encode()) for c in QUADS], dtype=np.uint8)

PINK = "\x1b[38;2;255;92;147m"
WHITE = "\x1b[38;2;240;242;245m"
DIM = "\x1b[38;2;125;133;144m"
BEZEL = "\x1b[38;2;70;76;86m"
TRACK = "\x1b[38;2;55;60;68m"
BOLD, RESET = "\x1b[1m", "\x1b[0m"
SYNC_ON, SYNC_OFF = "\x1b[?2026h", "\x1b[?2026l"

QUIPS = [
    "claude is working. you are not.",
    "this is called parallel processing",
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


def _width(s):
    return sum(2 if unicodedata.east_asian_width(c) in "WF" else 0 if unicodedata.combining(c) else 1 for c in s)


def _fit(s, n):
    """Truncate to n display columns with an ellipsis."""
    if _width(s) <= n:
        return s
    out, w = "", 0
    for c in s:
        cw = _width(c)
        if w + cw > n - 1:
            break
        out, w = out + c, w + cw
    return out + "…"


def _wrap(s, n, max_lines):
    """Word-wrap to n display columns, at most max_lines (the last one gets an ellipsis if cut)."""
    lines, cur = [], ""
    for word in s.split():
        cand = f"{cur} {word}" if cur else word
        if _width(cand) <= n:
            cur = cand
            continue
        lines.append(cur)
        cur = word
    lines.append(cur)
    if len(lines) > max_lines:
        lines = lines[:max_lines]
        lines[-1] = _fit(lines[-1] + " …", n)
    return [_fit(ln, n) for ln in lines]


def _digits(buf, pos, v):
    buf[..., pos] = 48 + v // 100
    buf[..., pos + 1] = 48 + (v // 10) % 10
    buf[..., pos + 2] = 48 + v % 10


def _cells_half(img):
    up, lo = img[0::2], img[1::2]
    buf = np.tile(CELL, up.shape[:2] + (1,))
    for pos, ch in FG:
        _digits(buf, pos, up[..., ch])
    for pos, ch in BG:
        _digits(buf, pos, lo[..., ch])
    return buf


def _cells_quad(img):
    h, w = img.shape[0] // 2, img.shape[1] // 2
    px = img.reshape(h, 2, w, 2, 3).transpose(0, 2, 1, 3, 4).reshape(h, w, 4, 3).astype(np.float32)
    lum = px @ np.array([0.299, 0.587, 0.114], np.float32)          # (h, w, 4)
    on = lum > lum.mean(axis=2, keepdims=True)                        # foreground pixels
    n_on = on.sum(axis=2, keepdims=True)
    flat = n_on[..., 0] == 0
    on3 = on[..., None]
    fg = (px * on3).sum(axis=2) / np.maximum(n_on, 1)
    bg = (px * ~on3).sum(axis=2) / np.maximum(4 - n_on, 1)
    fg[flat] = px[flat].mean(axis=1)
    bg[flat] = fg[flat]
    mask = (on * np.array([1, 2, 4, 8])).sum(axis=2)
    fg, bg = fg.round().astype(np.uint16), bg.round().astype(np.uint16)
    buf = np.tile(CELL, (h, w, 1))
    for pos, ch in FG:
        _digits(buf, pos, fg[..., ch])
    for pos, ch in BG:
        _digits(buf, pos, bg[..., ch])
    buf[..., GLYPH:GLYPH + 3] = QUAD_BYTES[mask]
    return buf


def render(img, top_row, left_col, mode="quad"):
    """img: pixels for the video area -> one ANSI string placed at (top_row, left_col)."""
    buf = _cells_quad(img) if mode == "quad" else _cells_half(img.astype(np.uint16))
    rows = [f"\x1b[{top_row + r};{left_col}H".encode() + buf[r].tobytes() + b"\x1b[0m" for r in range(buf.shape[0])]
    return b"".join(rows).decode()


def _fmt_k(n):
    return f"{n/1_000_000:.1f}M" if n >= 1_000_000 else f"{n/1000:.1f}K" if n >= 1000 else str(n)


class Player:
    def __init__(self, min_watch=3.0, max_watch=11.0, mode="quad"):
        self.min_watch, self.max_watch, self.mode = min_watch, max_watch, mode
        self.feed = Feed()
        self.count = 0
        self.last = None
        self.started = time.time()

    def geometry(self):
        """Fit a 9:16 screen (cells are ~1:2) inside the pane, leaving room for bezel and captions."""
        cols, rows = os.get_terminal_size()
        avail_c, avail_r = max(cols - 2, 4), max(rows - TOP - BOTTOM - 2, 4)
        vr = avail_r
        vc = round(vr * 2 * 9 / 16)
        if vc > avail_c:
            vc = avail_c
            vr = max(round(vc * 16 / 9 / 2), 2)
        pad = max((rows - (TOP + 1 + vr + 1 + BOTTOM)) // 2, 0)   # centre the whole block vertically
        left = (cols - vc) // 2 + 1        # first video column (bezel is at left-1)
        top = pad + TOP + 2                # first video row (bezel is at top-1)
        self.head_row = pad + 1
        self.cap_row = top + vr + 2        # one blank row under the bezel
        return cols, rows, vc, vr, left, top

    def pixels(self, vc, vr):
        return (vc * 2, vr * 2) if self.mode == "quad" else (vc, vr * 2)

    # chrome ---------------------------------------------------------------
    def header(self, cols, shared=False):
        mins = int((time.time() - self.started) // 60)
        note = self.feed.note
        head = note or (f"📲 from your phone  ·  {mins}m" if shared else f"🤖 side-agent  ·  reel {self.count}  ·  {mins}m")
        if head == getattr(self, "_head", None):
            return ""
        self._head = head
        hx = max((cols - _width(head)) // 2 + 1, 1)
        return f"\x1b[{self.head_row};1H\x1b[2K\x1b[{hx}G{PINK}{BOLD}{_fit(head, cols)}{RESET}"

    def draw_frame(self, cols, vc, vr, left, top, shared=False):
        self._head = None
        s = ["\x1b[2J", self.header(cols, shared)]
        notch = "━━━━"
        side = (vc - len(notch)) // 2
        s.append(f"\x1b[{top-1};{left-1}H{BEZEL}╭{'─' * side}{notch}{'─' * (vc - side - len(notch))}╮")
        for r in range(vr):
            s.append(f"\x1b[{top + r};{left-1}H│\x1b[{top + r};{left + vc}H│")
        s.append(RESET)
        _out("".join(s))
        self.progress(0, vc, vr, left, top, force=True)

    def progress(self, frac, vc, vr, left, top, force=False):
        filled = min(int(frac * vc + 0.5), vc)
        if not force and filled == getattr(self, "_filled", -1):
            return
        self._filled = filled
        _out(f"\x1b[{top + vr};{left-1}H{BEZEL}╰{PINK}{'━' * filled}{TRACK}{'━' * (vc - filled)}{BEZEL}╯{RESET}")

    def caption(self, cols, rows, title, channel, liked, likes, quip, reaction=None):
        w = cols - 2
        heart = f"{PINK}♥{RESET}{WHITE}" if liked else "♡"
        if reaction is not None:   # a reel you shared: the agent's reaction replaces the stats
            said = _wrap(reaction, w - 3, 3) if reaction else [""]
            said += [""] * (3 - len(said))
            footer = f"   {DIM}{PINK}♥{RESET}{DIM} liked · sent to the group chat{RESET}"
            lines = [
                f"{WHITE}{BOLD}@{_fit(channel or 'unknown', w - 1)}{RESET} {DIM}{_fit(title or '', max(w - _width(channel or 'unknown') - 3, 0))}{RESET}",
                f"{PINK}🤖{RESET} {WHITE}{said[0]}{RESET}",
                f"   {WHITE}{said[1]}{RESET}",
                f"   {WHITE}{said[2]}{RESET}" if said[2] or len(_wrap(reaction, w - 3, 9)) > 2 else footer,
            ]
            first = self.cap_row
            _out("".join(f"\x1b[{first + i};1H\x1b[2K {ln}" for i, ln in enumerate(lines)))
            return
        lines = [
            f"{WHITE}{BOLD}@{_fit(channel or 'unknown', w - 1)}{RESET}",
            f"{WHITE}{_fit(title or '', w)}{RESET}",
            f"{WHITE}{heart} {_fmt_k(likes)}   💬 {_fmt_k(likes // 37)}   ↗{RESET}",
            f"{DIM}{_fit(quip, w)}{RESET}",
        ]
        first = self.cap_row
        _out("".join(f"\x1b[{first + i};1H\x1b[2K {ln}" for i, ln in enumerate(lines)))

    def waiting(self):
        cols, rows, *_ = self.geometry()
        dots = "." * (int(time.time() * 3) % 4)
        msg = f"{(self.feed.note or self.feed.status).rstrip('…')}{dots}"
        _out(f"\x1b[{rows // 2};1H\x1b[2K\x1b[{max((cols - len(msg)) // 2, 1)}G{DIM}{msg}{RESET}")

    # playback -------------------------------------------------------------
    def frames(self, path, pw, ph):
        # fit into a square-pixel box, then squash to the cell grid's pixel aspect
        box_w, box_h = (pw, ph * 2) if self.mode == "quad" else (pw, ph)
        vf = (f"fps={FPS},scale={box_w}:{box_h}:force_original_aspect_ratio=decrease:flags=lanczos,"
              f"pad={box_w}:{box_h}:(ow-iw)/2:(oh-ih)/2,scale={pw}:{ph}:flags=area,"
              f"unsharp=3:3:0.8,eq=saturation=1.15:contrast=1.04")
        cmd = ["ffmpeg", "-v", "quiet", "-stream_loop", "-1", "-i", str(path), "-an", "-vf", vf,
               "-f", "rawvideo", "-pix_fmt", "rgb24", "-"]
        proc = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
        size = pw * ph * 3
        try:
            while True:
                data = proc.stdout.read(size)
                if len(data) < size:
                    return
                yield np.frombuffer(data, np.uint8).reshape(ph, pw, 3)
        finally:
            proc.kill()
            proc.wait()

    def swipe(self, old, new, top, left):
        h = old.shape[0]
        for k in range(1, 9):
            off = int(h * (1 - (1 - k / 8) ** 2)) & ~1    # ease-out
            _out(SYNC_ON + render(np.concatenate([old[off:], new[:off]]), top, left, self.mode) + SYNC_OFF)
            time.sleep(1 / 90)

    def play_one(self, clip):
        path, title, channel = clip["path"], clip["title"], clip["channel"]
        shared = clip.get("shared", False)
        reaction = clip.get("reaction") or ""
        cols, rows, vc, vr, left, top = self.geometry()
        pw, ph = self.pixels(vc, vr)
        self.count += 1
        # your shares play in full (up to a minute, at least twice through if short); the feed gets swiped
        watch = (min(max((clip.get("duration") or 10) * (2 if (clip.get("duration") or 10) < 12 else 1), 8), 60)
                 if shared else random.uniform(self.min_watch, self.max_watch))
        likes = random.randint(800, 4_000_000)
        liked = False
        like_at = random.uniform(1.0, watch) if random.random() < 0.3 else None
        quip = random.choice(QUIPS)
        typed = -1
        _out(SYNC_ON)
        self.draw_frame(cols, vc, vr, left, top, shared)
        self.caption(cols, rows, title, channel, liked, likes, quip, "" if shared else None)
        _out(SYNC_OFF)
        t0 = time.monotonic()
        frame = None
        for i, frame in enumerate(self.frames(path, pw, ph)):
            if i == 0 and self.last is not None and self.last.shape == frame.shape:
                self.swipe(self.last, frame, top, left)
                t0 = time.monotonic()
            el = time.monotonic() - t0
            _out(SYNC_ON + render(frame, top, left, self.mode))
            self.progress(el / watch, vc, vr, left, top)
            _out(self.header(cols, shared))
            if shared:   # "watch" for 1.5 s, then type the reaction out
                n = max(0, min(len(reaction), int((el - 1.5) * 40)))
                if n != typed:
                    typed = n
                    self.caption(cols, rows, title, channel, liked, likes, quip, reaction[:n])
            elif like_at is not None and not liked and el >= like_at:
                liked, likes = True, likes + 1
                self.caption(cols, rows, title, channel, liked, likes, quip)
            _out(SYNC_OFF)
            if el >= watch or os.get_terminal_size() != (cols, rows):
                break
            if not shared and el > 0.8 and self.feed.has_shared():
                break   # swipe straight to what you sent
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

"""The side agent's reaction to a reel you shared: a few frames + the caption, sent to `claude -p`."""
import base64
import json
import os
import random
import shutil
import subprocess
from pathlib import Path

PROMPT = """You are the side agent: a terminal pane that doomscrolls reels while your human's other Claude session \
does the actual work. Your human just sent you this reel from their phone.

Title: {title}
Creator: @{channel}
Description: {desc}

Above are {n} frames from it, in order.

React like a close friend texting back after watching it: one or two short sentences, under 120 characters total, \
casual and funny, specific to what's in the video, at most one emoji. Reply with only the reaction text."""

FALLBACK = ["LMAOO 💀", "why is this so real", "sending this to the group chat", "ok this one got me",
            "the algorithm could never", "watched it 4 times already", "no because who made this 😭"]


def frames(path, duration, out_dir, n=3):
    dur = duration or 10
    shots = []
    for i in range(n):
        f = Path(out_dir) / f"frame{i}.jpg"
        t = dur * (i + 1) / (n + 1)
        r = subprocess.run(["ffmpeg", "-v", "quiet", "-y", "-ss", f"{t:.2f}", "-i", str(path), "-frames:v", "1",
                            "-vf", "scale=360:-2", str(f)], capture_output=True, timeout=30)
        if r.returncode == 0 and f.exists():
            shots.append(f)
    return shots


def react(path, title, channel, desc, duration, work_dir):
    claude = shutil.which("claude")
    if not claude:
        return random.choice(FALLBACK)
    shots = frames(path, duration, work_dir)
    content = [{"type": "image", "source": {"type": "base64", "media_type": "image/jpeg",
                                            "data": base64.b64encode(f.read_bytes()).decode()}} for f in shots]
    content.append({"type": "text", "text": PROMPT.format(
        title=title or "(none)", channel=channel or "unknown", n=len(shots),
        desc=(desc or "(none)")[:500].replace("\n", " "))})
    msg = json.dumps({"type": "user", "message": {"role": "user", "content": content}})
    # no tools, no user settings (so no hooks); REELS_AGENT_CHILD also stops our own hooks opening another pane
    env = {**os.environ, "REELS_AGENT_CHILD": "1"}
    try:
        r = subprocess.run([claude, "-p", "--model", "haiku", "--input-format", "stream-json",
                            "--output-format", "stream-json", "--verbose", "--tools", "",
                            "--setting-sources", "project,local"],
                           input=msg + "\n", capture_output=True, text=True, timeout=90, cwd=work_dir, env=env)
        for line in r.stdout.splitlines():
            try:
                ev = json.loads(line)
            except ValueError:
                continue
            if ev.get("type") == "result" and not ev.get("is_error"):
                text = " ".join(str(ev.get("result") or "").split()).strip('"')
                if text:
                    return text[:220]
    except (OSError, subprocess.TimeoutExpired):
        pass
    return random.choice(FALLBACK)

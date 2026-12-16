"""Phone -> side agent inbox. Standard library only.

Your phone posts a link to a private ntfy topic (https://ntfy.sh, or your own ntfy server). The player polls the
topic, downloads whatever was shared (YouTube Shorts, TikTok, Instagram Reels: anything yt-dlp can open), and the
side agent reacts to it. Links can also be dropped in from this machine with `reels-agent share <url>`.
"""
import json
import os
import re
import secrets
import time
import urllib.parse
import urllib.request
from pathlib import Path

from .panes import CACHE

CONFIG = Path(os.environ.get("XDG_CONFIG_HOME", Path.home() / ".config")) / "reels-agent" / "inbox.json"
LOCAL = CACHE / "inbox"          # links shared from this machine, one file each
CLAIMED = CACHE / "inbox-claimed"  # ntfy message ids already taken by a player
URL_RE = re.compile(r"https?://\S+")


def config():
    try:
        return json.loads(CONFIG.read_text())
    except (OSError, ValueError):
        return None


def pair(server="https://ntfy.sh", new=False):
    cfg = config()
    if not cfg or new or cfg.get("server") != server.rstrip("/"):
        cfg = {"server": server.rstrip("/"), "topic": "reels-" + secrets.token_urlsafe(15).replace("-", "x").replace("_", "y"),
               }
        CONFIG.parent.mkdir(parents=True, exist_ok=True)
        CONFIG.write_text(json.dumps(cfg, indent=2))
        CONFIG.chmod(0o600)
    return cfg


def topic_url(cfg):
    return f"{cfg['server']}/{cfg['topic']}"


def instructions(cfg):
    url = topic_url(cfg)
    return f"""📲 Send reels from your phone to the side agent

Your private inbox:  {url}
(anyone with this link can send you reels: keep it to yourself. New link: /reels pair new)

iPhone: Share Sheet shortcut (once, ~1 min)
  1. Shortcuts app → + → name it "Send to side agent"
  2. Tap ⓘ → turn on "Show in Share Sheet" → receives: URLs, Safari web pages, Text
  3. Add action "Get Contents of URL"
       URL: {cfg['server']}      Method: POST      Request Body: JSON
       add field  topic   (Text) = {cfg['topic']}
       add field  message (Text) = Shortcut Input
  4. In Instagram / YouTube / TikTok: Share → "Send to side agent"

Android: install the ntfy app → subscribe to topic "{cfg['topic']}" (server {cfg['server']})
  then Share → ntfy → pick the topic → send

Any phone, no setup: open {url} in the browser, paste the link, send.

Shared reels play next, with a reaction, the next time Claude is working
(or right away if the reels pane is already open)."""


def share(url):
    """Queue a link from this machine."""
    cfg = config()
    if cfg:
        req = urllib.request.Request(topic_url(cfg), data=url.encode(), method="POST")
        urllib.request.urlopen(req, timeout=10).read()
        return "sent to your inbox"
    LOCAL.mkdir(parents=True, exist_ok=True)
    (LOCAL / f"{time.time_ns()}.url").write_text(url)
    return "queued locally (not paired with a phone)"


def _claim(key):
    CLAIMED.mkdir(parents=True, exist_ok=True)
    for old in CLAIMED.iterdir():  # ntfy keeps messages ~12h; forget claims after 2 days
        if old.stat().st_mtime < time.time() - 2 * 86400:
            old.unlink(missing_ok=True)
    try:
        os.close(os.open(CLAIMED / re.sub(r"[^\w.-]", "_", key), os.O_CREAT | os.O_EXCL | os.O_WRONLY))
        return True
    except FileExistsError:
        return False


def fetch():
    """New shared links, each taken by exactly one player."""
    links = []
    for f in sorted(LOCAL.glob("*.url")) if LOCAL.exists() else []:
        try:
            text = f.read_text()
            f.unlink()
        except OSError:
            continue  # another player took it
        links += URL_RE.findall(text)[:1]
    cfg = config()
    if cfg:
        q = urllib.parse.urlencode({"poll": "1", "since": "all"})
        with urllib.request.urlopen(f"{topic_url(cfg)}/json?{q}", timeout=10) as r:
            for line in r.read().decode().splitlines():
                try:
                    m = json.loads(line)
                except ValueError:
                    continue
                if m.get("event") != "message" or not _claim(m.get("id", "")):
                    continue
                text = " ".join(filter(None, [m.get("message"), (m.get("attachment") or {}).get("url"),
                                              *((a.get("url") or "") for a in m.get("actions") or [])]))
                links += URL_RE.findall(text)[:1]
    return [u.rstrip(").,>\"'") for u in links]

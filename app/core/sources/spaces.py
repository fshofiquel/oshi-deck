"""X Spaces of followed talents, found through the tweet feed (core/sources/tweets.py): a talent who
starts a Space usually tweets its link (x.com/i/spaces/<id>). For Spaces tweeted in the last few hours,
yt-dlp (with your X sign-in) says whether the Space is live / scheduled / over - only a handful of
requests, and only when a Space was actually shared. Live ones show up in Followed streams (played with
the app's X Spaces route: yt-dlp -> Streamlink) and are announced like other streams.

Not found: Spaces nobody tweeted a link to (Holodex still lists the ones its editors add).
"""
import json
import os
import re
import shutil
import subprocess
import tempfile
import time

from core.common.job import LookupJob
from core.desktop.settings import TMP_DIR

SPACE_RE = re.compile(r"(?:x|twitter)\.com/i/spaces/([A-Za-z0-9]{6,})", re.I)
RECENT = 24 * 3600             # Spaces tweeted this long ago or less are checked (incl. ones announced a day ahead)
LIVE_RECHECK = 180             # a live Space: is it still on?
WAIT_RECHECK = 600             # a scheduled Space: has it started?
RETRY = 300                   # a check that failed (network, sign-in): try again
MAX_FAILS = 5                 # ... this many times, then leave it
ENDED_AFTER_FAILS = 2         # a live / scheduled Space that stops answering has ended (no replay)
CREATE_NO_WINDOW = 0x08000000


def space_ids(text):
    """The Space ids linked in a tweet's text."""
    return list(dict.fromkeys(SPACE_RE.findall(text or "")))


def parse_ytdlp(out):
    """yt-dlp -J output -> {"state": live|upcoming|ended|unknown, "title"}"""
    try:
        d = json.loads(out or "")
    except ValueError:
        return {"state": "unknown", "title": ""}
    if not isinstance(d, dict):
        return {"state": "unknown", "title": ""}
    st = d.get("live_status") or ""
    state = {"is_live": "live", "is_upcoming": "upcoming", "was_live": "ended", "post_live": "ended",
             "not_live": "ended"}.get(st)
    if state is None:
        state = "live" if d.get("is_live") else "unknown"
    return {"state": state, "title": d.get("title") or d.get("description") or ""}


class Spaces(LookupJob):
    name = "X Spaces"
    SPACING = 10
    IDLE_WAIT = 60
    FAIL_WAIT = 120
    CLEAR_ACTION = True

    def __init__(self, settings, log, on_update, tweets, cookies_path, avatar_fn=None):
        super().__init__(os.path.join(TMP_DIR, "spaces-state.json"))     # small, re-built from the feed
        self.settings = settings
        self.log = log
        self.on_update = on_update          # fn() when a Space went live / ended
        self.tweets = tweets
        self._cookies = cookies_path
        self._avatar_fn = avatar_fn or (lambda key: "")
        self.cache.setdefault("spaces", {})
        self._started = False
        self._cand_memo = (0.0, {})

    def start(self):
        if not self._started:
            self._started = True
            self._start_thread()

    def enabled(self):
        try:
            return self.tweets.enabled() and os.path.isfile(self._cookies)
        except Exception:
            return False

    # ------------------------------------------------------------ candidates
    def _candidates(self, now=None):
        """{space id: the tweet that linked it} for Spaces tweeted recently."""
        now = now or time.time()
        at, memo = self._cand_memo
        if 0 <= now - at < 5:
            return memo                     # streams() runs on every monitor update: don't re-sort the feed each time
        out = {}
        try:
            feed = self.tweets.feed(limit=1000)
        except Exception:
            return out
        for t in feed:
            if now - (t.get("date") or 0) > RECENT:
                continue
            for sid in space_ids(t.get("text")):
                out.setdefault(sid, t)
        self._cand_memo = (now, out)
        return out

    def _next(self):
        if not self.enabled():
            return None
        now = time.time()
        cands = self._candidates(now)
        with self._lock:
            known = dict(self.cache.get("spaces") or {})
        for sid in cands:
            s = known.get(sid)
            if s is None:
                return sid, (sid,), f"Space {sid}"
            wait = {"live": LIVE_RECHECK, "upcoming": WAIT_RECHECK}.get(s.get("state"))
            if s.get("state") == "unknown" and (s.get("fails") or 0) < MAX_FAILS:
                wait = RETRY
            if wait and now - (s.get("checked") or 0) > wait:
                return sid, (sid,), f"Space {sid}"
        return None

    # ----------------------------------------------------------------- check
    def _run_ytdlp(self, url):
        exe = (self.settings.get("ytdlp_path") or "").strip() or shutil.which("yt-dlp") or "yt-dlp"
        # yt-dlp writes the cookie file back when it exits: give it a throwaway copy
        fd, tmp = tempfile.mkstemp(suffix=".txt", dir=TMP_DIR)
        os.close(fd)
        try:
            shutil.copyfile(self._cookies, tmp)
            r = subprocess.run([exe, "--cookies", tmp, "-J", "--skip-download", "--no-warnings", url],
                               capture_output=True, text=True, encoding="utf-8", errors="replace",
                               timeout=40, creationflags=CREATE_NO_WINDOW)
            return r.stdout, r.stderr
        finally:
            try:
                os.remove(tmp)
            except OSError:
                pass

    def _fetch(self, sid):
        now = time.time()
        out, err = self._run_ytdlp(f"https://x.com/i/spaces/{sid}")
        info = parse_ytdlp(out)
        with self._lock:
            old = dict((self.cache.get("spaces") or {}).get(sid) or {})
        if info["state"] == "unknown":
            info["fails"] = (old.get("fails") or 0) + 1
            if old.get("state") in ("live", "upcoming") and info["fails"] >= ENDED_AFTER_FAILS:
                info["state"] = "ended"           # over without a replay: yt-dlp finds nothing any more
            elif old.get("state"):
                info["state"] = old["state"]      # one failed check keeps what we knew
        else:
            info["fails"] = 0
        info["checked"] = now
        info["since"] = old.get("since") or (now if info["state"] == "live" else None)
        if info["state"] != "live":
            info["since"] = None
        info["error"] = (err or "").strip().splitlines()[-1][:200] if not out and err else ""
        return info

    def _store(self, sid, entry):
        with self._lock:
            old = (self.cache.get("spaces") or {}).get(sid) or {}
            self._flip = (old.get("state") == "live") != (entry.get("state") == "live")
            self.cache.setdefault("spaces", {})[sid] = entry
            # forget Spaces that weren't tweeted recently
            keep = set(self._candidates())
            for k in [k for k in self.cache["spaces"] if keep and k not in keep and k != sid]:
                del self.cache["spaces"][k]
        self._save()

    def _stored(self, sid, entry):
        if getattr(self, "_flip", False) and self.on_update:
            try:
                self.on_update()
            except Exception:
                pass

    # --------------------------------------------------------------- results
    def streams(self):
        """Live Spaces as stream dicts (provider "x"), for Followed streams."""
        if not self.enabled():
            return []
        cands = self._candidates()
        with self._lock:
            known = dict(self.cache.get("spaces") or {})
        out = []
        for sid, s in known.items():
            t = cands.get(sid)
            if s.get("state") != "live" or not t:
                continue
            key = t.get("key") or ""
            out.append({"key": f"x:space:{sid}", "provider": "x", "channel_key": key,
                        "channel": t.get("name") or t.get("handle") or "", "handle": t.get("handle") or "",
                        "title": s.get("title") or "X Space", "status": "live", "started_at": s.get("since") or t.get("date"),
                        "viewers": None, "thumbnail": "", "url": f"https://x.com/i/spaces/{sid}",
                        "avatar": self._avatar_fn(key), "space_id": sid})
        return out

    def states(self):
        """{space id: state} for the Posts page (live / upcoming / ended)."""
        with self._lock:
            return {k: v.get("state") for k, v in (self.cache.get("spaces") or {}).items()}

    def activity(self):
        return {"enabled": self.enabled(), "action": self.action, "error": self.error,
                "live": sum(1 for v in (self.cache.get("spaces") or {}).values() if v.get("state") == "live")}

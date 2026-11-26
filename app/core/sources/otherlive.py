"""Live checks for followed accounts on the other streaming platforms (Kick, TwitCasting, SOOP, SHOWROOM,
bilibili live rooms): Streamlink's own plugins decide whether the account is live.

One account per lookup (SPACING), each re-checked every ~5 min (every ~2 min while it is live):
    streamlink --retry-streams 0 --retry-max 1 --json <account url>
(`--retry-streams 0` overrides a retry-streams line in the user's Streamlink config, which would
otherwise make an offline account hang until the timeout). Checked against Streamlink 8.6.3:

  live     {"plugin": "kick", "metadata": {"id": "...", "author": "xqc", "category": "Rob Run",
            "title": "..."}, "streams": {"160p": {"type": "hls", "url": ...}, ..., "best": {...}}}
  offline  {"error": "No playable streams found on this URL: https://kick.com/<name>"}  (same for
           twitcasting, showroom, soop, bilibili; takes 2-20 s)
  no plugin {"error": "No plugin can handle URL: ..."}  -> "unsupported" (OPENREC user pages: its plugin
           only knows /live/<id> broadcasts; bilibili space.bilibili.com/<uid>; niconico accounts)
  other    {"error": "Unable to open URL: ... (404 ...)"} -> a failed check (error recorded, state kept)

niconico accounts and bilibili uid pages can't be checked this way (no plugin for an account page, and
resolving the live room needs a login-free API we don't use): they are listed as "unsupported".

data/otherlive.json: {"since": {key: first-seen-live time}, "seen": {key: last live check}} so "live since"
survives a restart.
The live state itself is only kept in memory.
"""
import json
import os
import re
import subprocess
import time

from core.common.job import LookupJob
from core.desktop.settings import DATA_DIR
from core.sources.newchannels import account_url
from core.sources.platforms import PLATFORMS, name as platform_name

CACHE_FILE = os.path.join(DATA_DIR, "otherlive.json")
CREATE_NO_WINDOW = 0x08000000
TIMEOUT = 40
RECHECK = 300           # seconds between checks of an account
RECHECK_LIVE = 120      # ... while it is live
SEEN_MAX = 900          # a "live since" from before a restart is only trusted this long after the last live check
PIDS = tuple(p for p in PLATFORMS if p not in ("youtube", "twitch", "x"))
_OFFLINE = re.compile(r"no playable streams|offline|not (?:currently )?(?:live|streaming|broadcasting)|"
                      r"is not (?:on air|live)|no streams? found", re.I)


def parse_streamlink_json(text):
    """The output of `streamlink --json` -> (live, metadata).
    live: True (non-empty "streams"), False (offline), or None (can't tell: garbage, an error that isn't
    "offline", no plugin). metadata: {"title", "author", "category"} of what's there (strings), plus
    "error" (text) when streamlink reported one and "unsupported": True when no plugin handles the URL."""
    try:
        data = json.loads(text or "")
    except (TypeError, ValueError):
        return None, {"error": "unreadable streamlink output"}
    if not isinstance(data, dict):
        return None, {"error": "unreadable streamlink output"}
    meta = {}
    md = data.get("metadata")
    if isinstance(md, dict):
        for k in ("title", "author", "category"):
            v = md.get(k)
            if isinstance(v, str) and v.strip():
                meta[k] = v.strip()
    streams = data.get("streams")
    if isinstance(streams, dict) and streams:
        return True, meta
    err = data.get("error")
    if isinstance(err, str) and err:
        if err.startswith("No plugin can handle"):
            meta.update(error=err, unsupported=True)
            return None, meta
        if _OFFLINE.search(err):
            return False, meta
        meta["error"] = err
        return None, meta
    return False, meta


def unsupported(pid, value):
    """Why an account can't be live-checked (text), or "" when it can."""
    v = str(value or "")
    if pid == "niconico":
        return "niconico accounts can't be checked (Streamlink has no plugin for a user / channel page)"
    if pid == "openrec":
        return "OPENREC user pages can't be checked (Streamlink only opens single broadcasts)"
    if pid == "bilibili" and v.startswith("uid:"):
        return "a bilibili user page can't be checked (needs the live room number)"
    return ""


def _env():
    env = dict(os.environ)
    env["PYTHONIOENCODING"] = "utf-8"
    env["PYTHONUTF8"] = "1"
    return env


class OtherLive(LookupJob):
    name = "Other platforms"
    SPACING = 15.0
    IDLE_WAIT = 120
    FAIL_WAIT = 60

    def __init__(self, settings, log=None, on_update=None, follows_fn=None, cache_file=None):
        super().__init__(cache_file or CACHE_FILE, root=None, default=lambda: {"since": {}, "seen": {}})
        self.settings, self._log, self.on_update = settings, log, on_update
        self._follows_fn = follows_fn or (lambda: [])
        self.state = {}               # key -> {"live", "title", "author", "category", "since", "checked", "error"}

    # ------------------------------------------------------------------ api
    def start(self, follows_fn=None):
        if follows_fn:
            self._follows_fn = follows_fn
        self._start_thread()

    @staticmethod
    def _key(f):
        return f"{f['provider']}:{f['id']}"

    def _follows(self):
        try:
            return [f for f in self._follows_fn() or [] if f.get("provider") in PIDS and f.get("id")]
        except Exception:
            return []

    def _url(self, f):
        return account_url(f["provider"], str(f["id"])) or f.get("url") or ""

    def streams(self):
        """Stream dicts (shaped like the monitor's Twitch streams) of the followed accounts that are live."""
        out = []
        for f in self._follows():
            key = self._key(f)
            st = self.state.get(key)
            if not st or not st.get("live"):
                continue
            pid = f["provider"]
            out.append({"key": key, "provider": pid, "channel_key": key, "channel": f.get("name") or str(f["id"]),
                        "handle": str(f.get("handle") or f["id"]).lstrip("@"),
                        "title": st.get("title") or f"{f.get('name') or f['id']} is live on {platform_name(pid)}",
                        "status": "live", "started_at": st.get("since"), "viewers": None, "thumbnail": "",
                        "url": self._url(f), "avatar": f.get("avatar") or ""})
        return out

    def status(self):
        """{key: state dict (+ "unsupported" text)} of every followed account, for a settings / debug view."""
        out = {}
        for f in self._follows():
            key = self._key(f)
            out[key] = dict(self.state.get(key) or {}, unsupported=unsupported(f["provider"], f["id"]))
        return out

    def activity(self):
        fs = [f for f in self._follows() if not unsupported(f["provider"], f["id"])]
        done = sum(1 for f in fs if self._key(f) in self.state)
        return {"total": len(fs), "done": done, "action": self.action, "busy": done < len(fs),
                "error": self.error, "spacing": self.SPACING}

    # ----------------------------------------------------------------- loop
    def _next(self):
        now = time.time()
        best = None
        for f in self._follows():
            if unsupported(f["provider"], f["id"]):
                continue
            st = self.state.get(self._key(f))
            due = 0 if not st else st["checked"] + (RECHECK_LIVE if st.get("live") else RECHECK)
            if due <= now and (best is None or due < best[0]):
                best = (due, f)
        if not best:
            return None
        f = best[1]
        return self._key(f), (f,), f.get("name") or str(f["id"])

    def _exe(self):
        try:
            exe = self.settings.get("streamlink_path")
        except Exception:
            exe = None
        return exe or "streamlink"

    def _run(self, url):
        r = subprocess.run([self._exe(), "--retry-streams", "0", "--retry-max", "1", "--json", url],
                           capture_output=True, timeout=TIMEOUT, env=_env(), creationflags=CREATE_NO_WINDOW)
        return r.stdout.decode("utf-8", "replace")

    def _fetch(self, f):
        """One check -> the new state entry. Only a missing Streamlink raises (the loop then waits FAIL_WAIT)."""
        key, now = self._key(f), time.time()
        old = self.state.get(key) or {}
        try:
            text = self._run(self._url(f))
        except subprocess.TimeoutExpired:
            return dict(old, checked=now, error=f"timed out after {TIMEOUT} s")
        live, meta = parse_streamlink_json(text)
        if live is None:
            return dict(old, checked=now, error=meta.get("error") or "no answer")   # state kept
        since = None
        if live:
            with self._lock:
                saved, seen = self.cache["since"].get(key), self.cache["seen"].get(key)
            if old.get("live") and old.get("since"):
                since = old["since"]
            elif isinstance(saved, (int, float)) and isinstance(seen, (int, float)) and now - seen < SEEN_MAX:
                since = saved             # live before a restart (and not for long gone)
            else:
                since = now
        return {"live": live, "title": meta.get("title", ""), "author": meta.get("author", ""),
                "category": meta.get("category", ""), "since": since, "checked": now, "error": ""}

    def _store(self, key, entry):
        old = self.state.get(key) or {}
        # seen offline at some point this session: a later "live" is a real go-live (announce it);
        # an account already live at startup isn't announced (like YouTube / Twitch at startup)
        entry["seen_offline"] = bool(old.get("seen_offline") or (not entry.get("live") and not entry.get("error")))
        self.state[key] = entry
        changed = False
        with self._lock:
            since, seen = self.cache["since"], self.cache["seen"]
            if entry.get("live") and not entry.get("error"):
                since[key], seen[key] = entry["since"], entry["checked"]
                changed = True
            elif not entry.get("live") and not entry.get("error") and key in since:
                del since[key]
                seen.pop(key, None)
                changed = True
        if changed:
            self._save()
        self._flip = bool(old.get("live")) != bool(entry.get("live"))

    def _stored(self, key, entry):
        if getattr(self, "_flip", False) and self.on_update:
            try:
                self.on_update()
            except Exception:
                pass

    def _failed(self, label, error):
        if self._log:
            try:
                self._log(f"{self.name}: {label}: {error}", "debug")
            except Exception:
                pass

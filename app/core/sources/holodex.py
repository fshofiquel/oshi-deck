"""Holodex (https://holodex.net): tags, collabs, guest appearances and events - for followed channels
that Holodex tracks, and only those.

Holodex API license (docs.holodex.net): your own API key (Account Settings on holodex.net) in the
X-APIKEY header; no excessive use (no published limits, so this stays light); one key per app;
attribution (Settings > About). Requests:

* /channels/{id}: each followed YouTube channel once (org / group), one every few seconds, live
  channels first; cached 30 days (untracked channels are remembered too).
* /users/live for your tracked channels (1 request per 50, every 15 min): stream topics (Minecraft,
  Singing...), who's in each stream (collabs), and streams on channels you don't follow that your
  talents appear in.
* /live?type=placeholder per org you follow (every 20 min): events, streams on other platforms
  (TwitCasting, niconico, X Spaces...) and announced streams - filtered to your channels.
* Nothing is sent without an API key. Monitoring itself never depends on Holodex.
"""
import os
import time

import requests

from core.common.job import BackgroundJob
from core.desktop.settings import DATA_DIR

API = "https://holodex.net/api/v2"
CACHE_FILE = os.path.join(DATA_DIR, "holodex.json")
CHANNEL_TTL = 30 * 86400          # channel tags change rarely
SWEEP_SOON = 2 * 60               # a live channel was just found on Holodex: its topic in ~2 min
CHANNEL_SPACING = 4               # seconds between channel lookups
RETRY_AFTER = 6 * 3600
GUEST_INTERVAL = 5 * 60           # /users/live sweep: your channels' live/upcoming streams (the monitor
                                  # then skips their RSS), topics, collab members, guest streams
COVER_SECONDS = 20 * 60           # the sweep must have worked this recently to stand in for RSS
PLACEHOLDER_INTERVAL = 20 * 60    # events / streams elsewhere: one request per followed org every 20 min
PLACEHOLDER_PAGES = {"Independents": 4}   # big orgs need a few pages of 50 (filtered to your channels)            # after an error, leave that channel alone for a while


class Holodex(BackgroundJob):
    name = "holodex"

    def __init__(self, settings, log, on_update):
        # the whole file is the cache: {"channels": {...}, "videos": {...}}
        super().__init__(CACHE_FILE, root=None, default=lambda: {"channels": {}, "videos": {}})
        self.settings = settings
        self.log = log
        self.on_update = on_update            # fn(tags) when something new was learned
        self._new_live_tracked = False        # a live channel was just found on Holodex: topics soon
        self.on_placeholders = None           # fn(list of stream dicts) when the placeholders change
        self.placeholders = []                # Holodex placeholders of followed channels, as streams
        self._last_placeholders = 0
        self.guests = []                      # streams on channels you don't follow with your talents in them
        self.placeholders_loaded = False      # each batch fetched at least once (notification baseline)
        self.on_streams = None                # fn([(video id, channel id, title)]): your channels' live/upcoming
        self._sweep_ok_at = 0                 # last fully successful sweep
        self.guests_loaded = False
        self._last_guests = 0
        self._last_activity = None
        self._stop = False
        self._session = requests.Session()
        self._session.headers.update({"User-Agent": "StreamlinkYouTubeGUI (personal use)"})

    # ------------------------------------------------------------------ api
    def key(self):
        return (self.settings.get("holodex_key") or "").strip()

    def start(self, follows_fn, live_fn):
        self._follows_fn = follows_fn          # -> followed channels
        self._live_fn = live_fn                # -> currently live/upcoming streams
        self._start_thread()

    @staticmethod
    def _suborg(name):
        # Holodex always prefixes suborgs with two sort characters ("c 1st Generation", "TGTokyo ...")
        name = (name or "").strip()
        return name[2:].strip()           # just a prefix (e.g. "ZZ" = no group): nothing

    def mentions_of(self, video_id):
        """Who's in this stream (Holodex "mentions"): [[channel id, name, photo]] - [] if unknown."""
        with self._lock:
            v = self.cache["videos"].get(video_id) or {}
            return [list(m) for m in v.get("mentions") or []]

    def tags(self):
        """{channels: {channel_id: {org, suborg, group}}, videos: {video_id: topic}} (tracked only)."""
        with self._lock:
            ch = {}
            for cid, c in self.cache["channels"].items():
                if c.get("tracked"):
                    t = {k: v for k, v in c.items() if k in ("org", "lang") and v}
                    # the clean group name ("Tokyo Hacker Girls"); else the suborg without its sort prefix
                    group = (c.get("group") or "").strip() or self._suborg(c.get("suborg"))
                    if group:
                        t["suborg"] = group
                        # Holodex's raw suborg ("ea3rd Generation (Fantasy)"): its first two characters
                        # put the groups of an org in generation order (seen in the data, not documented)
                        if (c.get("suborg") or "").strip():
                            t["sort"] = c["suborg"].strip()
                    ch[cid] = t
            vids = {vid: v["topic"] for vid, v in self.cache["videos"].items() if v.get("topic")}
            mentions = {vid: v["mentions"] for vid, v in self.cache["videos"].items() if v.get("mentions")}
        return {"channels": ch, "videos": vids, "mentions": mentions}

    @staticmethod
    def _needs_lookup(c, now):
        """A channel entry (or None) that's due: never looked up, a tracked one from before "inactive"
        was recorded (once more), or its time is up. A failed lookup waits RETRY_AFTER either way."""
        if c is None:
            return True
        if not c.get("ok", True):
            return now - c.get("fetched", 0) > RETRY_AFTER
        if c.get("tracked") and "inactive" not in c:
            return True
        return now - c.get("fetched", 0) > CHANNEL_TTL

    def activity(self):
        """Progress of the tag lookups, for the panel on the Followed pages."""
        try:
            follows = [f for f in self._follows_fn() if f.get("provider") == "youtube"]
        except Exception:
            follows = []
        now = time.time()
        with self._lock:
            cache = self.cache["channels"]
            # "looked up" = up to date (the ones due once more - e.g. from before 1.22 - count as to do)
            looked = sum(1 for f in follows if not self._needs_lookup(cache.get(f["id"]), now))
            tracked = sum(1 for f in follows if cache.get(f["id"], {}).get("tracked"))
            topics = len(self.cache["videos"])
        return {"enabled": bool(self.key()), "total": len(follows), "looked_up": looked, "tracked": tracked,
                "topics": topics, "action": self.action, "error": self.error,
                "busy": bool(self.key()) and looked < len(follows),
                "last_topics": self._last_guests or None,
                "next_topics": (self._last_guests + (SWEEP_SOON if self._new_live_tracked else GUEST_INTERVAL))
                if self._last_guests else None, "spacing": CHANNEL_SPACING, "now": now}

    def _emit_activity(self):
        if not self.on_activity:
            return
        try:
            a = self.activity()
            sig = (a["enabled"], a["looked_up"], a["tracked"], a["topics"], a["action"], a["error"], a["last_topics"])
            if sig != self._last_activity:
                self._last_activity = sig
                self.on_activity(a)
        except Exception:
            pass

    def forget_videos(self, vids):
        with self._lock:
            gone = [v for v in vids if self.cache["videos"].pop(v, None) is not None]
        if gone:
            self._save()

    def covers(self, cid):
        """Does a recent successful sweep cover this channel's live/upcoming streams?"""
        if not self.key() or time.time() - self._sweep_ok_at > COVER_SECONDS:
            return False
        with self._lock:
            return bool((self.cache["channels"].get(cid) or {}).get("tracked"))

    def test_key(self, key):
        r = self._session.get(f"{API}/live", params={"limit": 1}, headers={"X-APIKEY": key}, timeout=20)
        if r.status_code in (401, 403):
            raise ValueError("Holodex rejected this key")
        r.raise_for_status()
        return True

    # ----------------------------------------------------------------- loop
    def _get(self, path, params=None):
        r = self._session.get(f"{API}{path}", params=params or {}, headers={"X-APIKEY": self.key()}, timeout=20)
        if r.status_code in (401, 403):
            self.error = "Holodex rejected the API key"
            raise PermissionError(self.error)
        return r

    def _loop(self):
        while not self._stop:
            self._tick("Holodex lookups")
            changed = False
            if self.key():
                try:
                    changed |= self._channel_step()
                    self._placeholder_step()
                    self._guest_step()
                    self.error = ""
                except PermissionError:
                    self._waiting(3600)
                    self._wake.wait(3600)            # bad key: don't hammer Holodex
                    self._wake.clear()
                    continue
                except Exception as e:
                    self.error = str(e)
                    self.log("holodex", "warning", f"Holodex: {e}")
            self._emit_activity()
            if changed:
                self._save()
                try:
                    self.on_update(self.tags())
                except Exception:
                    pass
            self._waiting(CHANNEL_SPACING)
            self._wake.wait(CHANNEL_SPACING)
            self._wake.clear()

    def _channel_step(self):
        """Look up at most ONE followed channel per call (calls are a few seconds apart)."""
        now = time.time()
        # asked BEFORE taking the lock: these call into the monitor / graduation, which read this
        # job's cache under the same lock (1.24.0 - 1.25.1: a deadlock that froze the checks)
        try:
            live = {x.get("channel_id") for x in self._live_fn() if x.get("provider") == "youtube"}
        except Exception:
            live = set()
        follows = [f for f in self._follows_fn() if f.get("provider") == "youtube"]
        follows.sort(key=lambda f: f["id"] not in live)
        with self._lock:
            cache = self.cache["channels"]
            due = None
            for f in follows:
                if self._needs_lookup(cache.get(f["id"]), now):
                    due = f["id"]
                    break
        if not due:
            if self.action.startswith("Looking up"):
                self.action = ""
            return False
        name = next((f.get("name") for f in follows if f["id"] == due), due)
        self.action = f"Looking up {name}" + (" (live now)" if due in live else "")
        self._emit_activity()
        try:
            r = self._get(f"/channels/{due}")
        except PermissionError:
            raise
        except Exception:
            # network trouble: this channel waits RETRY_AFTER (else it'd be retried every few seconds)
            with self._lock:
                self.cache["channels"][due] = dict(self.cache["channels"].get(due) or {}, fetched=now, ok=False)
            raise
        entry = {"fetched": now}
        if r.status_code == 404:
            entry.update(tracked=False)                       # not a Holodex channel: no tags
        elif r.ok:
            try:
                d = r.json() or {}
            except ValueError:
                d = {}
            entry.update(tracked=bool(d.get("id")), org=d.get("org"), suborg=d.get("suborg"),
                         group=d.get("group"), lang=d.get("lang"), inactive=bool(d.get("inactive")))
        else:
            # server trouble: keep what we knew (tracked / org / group), try again later
            with self._lock:
                entry = dict(self.cache["channels"].get(due) or {}, fetched=now, ok=False)
        with self._lock:
            self.cache["channels"][due] = entry
        if entry.get("tracked") and due in live:
            self._new_live_tracked = True
        return entry.get("tracked", False)

    # ------------------------------------------------------------ guests
    def _guest_step(self):
        """One /users/live sweep for your tracked channels (1 request per 50 channels, every 15 min,
        or ~2 min after a live channel was newly found on Holodex) gives: each stream's topic, who's in
        it (Holodex "mentions" -> collabs), and streams on channels you don't follow that your talents
        appear in (guests)."""
        now = time.time()
        if now - self._last_guests < (SWEEP_SOON if self._new_live_tracked else GUEST_INTERVAL):
            return
        self._last_guests = now
        self._new_live_tracked = False
        follows = {f["id"]: f for f in self._follows_fn() if f.get("provider") == "youtube"}
        with self._lock:
            tracked = sorted(cid for cid, c in self.cache["channels"].items() if c.get("tracked") and cid in follows)
        if not tracked:
            return
        self.action = "Checking collabs your talents appear in"
        self._emit_activity()
        seen, guests, changed = set(), [], False
        found, failed = [], False
        try:
            for n in range(0, len(tracked), 50):
                r = self._get("/users/live", {"channels": ",".join(tracked[n:n + 50])})
                if not r.ok:
                    failed = True
                    continue
                for v in r.json() or []:
                    if not isinstance(v, dict) or not v.get("id") or v["id"] in seen:
                        continue
                    seen.add(v["id"])
                    # topic + who's in it (Holodex "mentions": the talents of a collab)
                    men = [[m["id"], (follows.get(m["id"]) or {}).get("name") or m.get("english_name") or m.get("name") or "",
                            m.get("photo") or ""]
                           for m in (v.get("mentions") or []) if m.get("id")]
                    entry = {"topic": v.get("topic_id"), "fetched": now}
                    if men:
                        entry["mentions"] = men
                    with self._lock:
                        old = self.cache["videos"].get(v["id"]) or {}
                        if (old.get("topic"), old.get("mentions")) != (entry["topic"], entry.get("mentions")):
                            self.cache["videos"][v["id"]] = entry
                            changed = True
                    host = (v.get("channel") or {}).get("id")
                    if host in follows and v.get("status") in ("live", "upcoming") and v.get("type", "stream") == "stream":
                        found.append((v["id"], host, v.get("title") or ""))
                    if host in follows or v.get("status") not in ("live", "upcoming"):
                        continue
                    names = [follows[m["id"]].get("name") or m.get("english_name") or m.get("name")
                             for m in (v.get("mentions") or []) if m.get("id") in follows]
                    if names:
                        from core.monitoring.streamflags import flags
                        g = _guest_stream(v, names)
                        g.update(flags(g["title"], v.get("topic_id")))
                        guests.append(g)
        except Exception:
            failed = True
            raise
        finally:
            self.action = ""
        if not failed:
            self._sweep_ok_at = now
        if found and self.on_streams:
            try:
                self.on_streams(found)
            except Exception:
                pass
        with self._lock:                                       # forget videos older than a week
            for vid in [k for k, v in self.cache["videos"].items() if now - v.get("fetched", now) > 7 * 86400]:
                self.cache["videos"].pop(vid, None)
                changed = True
        if changed:
            self._save()
            try:
                self.on_update(self.tags())
            except Exception:
                pass
        first = not self.guests_loaded
        self.guests_loaded = True
        if first or [g["key"] + g["status"] for g in guests] != [g["key"] + g["status"] for g in self.guests]:
            self.guests = guests
            if self.on_placeholders:
                try:
                    self.on_placeholders(self.placeholders + self.guests)
                except Exception:
                    pass

    # ------------------------------------------------------- placeholders
    def _placeholder_step(self):
        """Holodex placeholders: events (concerts, 3D lives...), streams on other platforms
        (TwitCasting, niconico, X Spaces...) and YouTube streams announced before their page exists.
        /users/live doesn't return them, so: /live?type=placeholder per org of your tracked
        channels, filtered to your channels."""
        now = time.time()
        if now - self._last_placeholders < PLACEHOLDER_INTERVAL:
            return
        self._last_placeholders = now
        from core.sources import platforms
        follows = {f["id"]: f for f in self._follows_fn() if f.get("provider") == "youtube"}
        with self._lock:
            orgs = sorted({c.get("org") for cid, c in self.cache["channels"].items()
                           if c.get("tracked") and c.get("org") and cid in follows})
        self.action = "Checking events and streams on other platforms"
        self._emit_activity()
        found = []
        try:
            for org in orgs:
                for page in range(PLACEHOLDER_PAGES.get(org, 1)):
                    r = self._get("/live", {"type": "placeholder", "org": org, "limit": 50, "offset": page * 50,
                                            "max_upcoming_hours": 168})
                    if not r.ok:
                        break
                    items = r.json() or []
                    found += [v for v in items if isinstance(v, dict) and (v.get("channel") or {}).get("id") in follows]
                    if len(items) < 50:
                        break
        finally:
            self.action = ""
        out = {}
        for v in found:
            f = follows[v["channel"]["id"]]
            kind = v.get("placeholderType") or "event"
            link = v.get("link") or ""
            if kind == "event":
                provider = "event"
            elif kind == "scheduled-yt-stream":
                provider = "youtube"
            else:
                provider = platforms.from_url(link) or "web"     # a site we don't know: opens in the browser
            out["holodex:" + v["id"]] = {
                "key": "holodex:" + v["id"], "provider": provider, "status": v.get("status") or "upcoming",
                "placeholder": kind, "certainty": v.get("certainty") or "certain",
                "channel_key": "youtube:" + f["id"], "channel_id": f["id"],
                "channel": f.get("name") or (v.get("channel") or {}).get("name"), "handle": f.get("handle"),
                "avatar": f.get("avatar"), "title": v.get("title") or v.get("jp_name") or "",
                "thumbnail": v.get("thumbnail") or "", "url": link, "viewers": None, "game": "",
                "scheduled_at": _iso(v.get("start_scheduled")), "started_at": _iso(v.get("start_actual")),
                "topic": v.get("topic_id"),
            }
            from core.monitoring.streamflags import flags
            out["holodex:" + v["id"]].update(flags(out["holodex:" + v["id"]]["title"], v.get("topic_id")))
        lst = [x for x in out.values() if x["status"] in ("live", "upcoming")]
        first = not self.placeholders_loaded
        self.placeholders_loaded = True
        if first or [x["key"] + x["status"] for x in lst] != [x["key"] + x["status"] for x in self.placeholders]:
            self.placeholders = lst
            if self.on_placeholders:
                try:
                    self.on_placeholders(lst + self.guests)
                except Exception:
                    pass


def _iso(t):
    if not t:
        return None
    try:
        from datetime import datetime
        return datetime.fromisoformat(t.replace("Z", "+00:00")).timestamp()
    except ValueError:
        return None


def _guest_stream(v, guests):
    from core.sources import youtube
    ch = v.get("channel") or {}
    vid = v["id"]
    live = v.get("status") == "live"
    return {
        "key": "youtube:" + vid, "provider": "youtube", "status": v.get("status"), "video_id": vid,
        "channel_key": "youtube:" + ch.get("id", ""), "channel_id": ch.get("id"),
        "channel": ch.get("english_name") or ch.get("name") or "", "avatar": ch.get("photo"),
        "host_org": ch.get("org"), "guests": guests,
        "title": v.get("title") or "", "viewers": v.get("live_viewers"),
        "scheduled_at": _iso(v.get("start_scheduled")), "started_at": _iso(v.get("start_actual")),
        "thumbnail": youtube.live_thumb(vid, live), "url": youtube.watch_url(vid), "game": "", "premiere": False,
    }

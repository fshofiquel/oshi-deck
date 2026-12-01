"""The song library for the Music page: songs from the setlists of your followed talents' streams.

Official Holodex API only (docs.holodex.net): GET /videos?channel_id=..&topic=singing&include=songs&type=stream
(each video carries its songs: name, original_artist, start, end, art), through the Holodex client's own session
and API key. Only followed YouTube channels that Holodex tracks; oshi first (higher star tier first).

* First fill: up to FIRST_PAGES pages of 50 videos per channel; afterwards page 1 again every REFRESH_EVERY.
* One request every SPACING seconds at most, on a background thread (watchdog-registered like the other jobs).
* data/songs.json: {"channels": {channel_key: {"fetched", "pages", "complete", "videos": [
      {video_id, title, date, songs: [{name, artist, start, end, art}]}]}}}  (written with store.write_json).
* Song id: "<video_id>:<start>" (stable).  Credit: "Song data from Holodex".
"""
import os
import time

from core.common.job import BackgroundJob
from core.sources.clips import setlist
from core.desktop.settings import DATA_DIR

SONGS_FILE = os.path.join(DATA_DIR, "songs.json")
PAGE = 50
FIRST_PAGES = 4                  # first fill: 4 x 50 videos per channel
REFRESH_EVERY = 12 * 3600        # afterwards only page 1, this often
REFRESH_NO_SONGS = 3 * 86400      # ...or this often for a channel with no setlists at all (most non-singers)
SPACING = 3.0                    # seconds between requests (at least)
IDLE_WAIT = 60.0
RETRY_AFTER = 3600               # a channel whose request failed waits this long


def song_id(video_id, start):
    return f"{video_id}:{int(start or 0)}"


def parse_videos(items):
    """Holodex video dicts (include=songs) -> [{video_id, title, date, songs: [...]}], songs keep their `art`."""
    out = []
    for v in items or []:
        s = setlist(v)
        if s:
            art = _art_map(v)
            songs = [dict(x, art=art[(x["name"], x["start"])]) if (x["name"], x["start"]) in art else dict(x)
                     for x in s["songs"]]
            out.append({"video_id": s["video_id"], "title": s["title"], "date": s["date"], "songs": songs})
    return out


def _art_map(v):
    """(name, start) -> album art URL of a raw Holodex video's songs."""
    art = {}
    for raw in v.get("songs") or []:
        if isinstance(raw, dict) and raw.get("art"):
            art[(raw.get("name") or raw.get("title") or "", int(raw.get("start") or 0))] = raw["art"]
    return art


class SongLibrary(BackgroundJob):
    name = "Music library"        # shown in Settings > General > Health (and the Log)

    def __init__(self, holodex, follows_fn, tier_fn, log, on_event=None, path=None, clock=time.time):
        """holodex: the Holodex client (key(), tags(), _get()). follows_fn() -> followed channels (not graduated).
        tier_fn(channel_key) -> 0..3 (oshi stars). on_event(name, payload) for the window."""
        super().__init__(path or SONGS_FILE, root="channels")
        self.holodex = holodex
        self.follows_fn = follows_fn
        self.tier_fn = tier_fn
        self.log = log
        self.on_event = on_event
        self.clock = clock
        self._stop = False
        self._failed = {}                 # channel key -> time of the last failed request
        self._lib = None                  # cached library() result until something changes
        self._last_status = None

    # ------------------------------------------------------------- channels
    def _channels(self):
        """[(key, follow)] of the followed YouTube channels Holodex tracks, oshi first (then by name)."""
        try:
            tracked = set((self.holodex.tags() or {}).get("channels") or {})
        except Exception:
            tracked = set()
        rows = []
        for f in self.follows_fn() or []:
            if f.get("provider") == "youtube" and f.get("id") in tracked:
                key = f"youtube:{f['id']}"
                rows.append((-int(self.tier_fn(key) or 0), (f.get("name") or "").lower(), key, f))
        rows.sort(key=lambda r: r[:3])
        return [(r[2], r[3]) for r in rows]

    def _first_fill_done(self, e):
        return bool(e) and (e.get("complete") or e.get("pages", 0) >= FIRST_PAGES)

    def next_job(self, now=None):
        """-> (channel key, follow, offset) of the next request that's due, or None. Pure: no requests."""
        now = self.clock() if now is None else now
        chans = self._channels()              # asked before taking our lock (it calls into other objects)
        with self._lock:
            for key, f in chans:
                if now - self._failed.get(key, -10 ** 9) < RETRY_AFTER:
                    continue
                e = self.cache.get(key)
                if not self._first_fill_done(e):
                    return key, f, (e or {}).get("pages", 0) * PAGE
                every = REFRESH_EVERY if e.get("videos") else REFRESH_NO_SONGS     # no setlists yet: ask less often
                if now - e.get("fetched", 0) >= every:
                    return key, f, 0
        return None

    def status(self):
        chans = self._channels()
        with self._lock:
            done = sum(1 for k, _ in chans if self._first_fill_done(self.cache.get(k)))
        return {"channels_done": done, "channels_total": len(chans),
                "busy": bool(self.holodex.key()) and done < len(chans)}

    # ----------------------------------------------------------------- data
    def step(self):
        """Fetch at most one page. -> True when a request was made."""
        job = self.next_job()
        if not job:
            return False
        key, f, offset = job
        self.action = f"Collecting songs of {f.get('name') or key}"
        self._emit_status(False)
        try:
            items = self._request(f["id"], offset)
        except PermissionError:
            raise
        except Exception as e:
            self._failed[key] = self.clock()
            self.error = f"Songs: {e}"
            self.log("songs", "warning", f"Songs of {f.get('name') or key}: {e}")
            return True
        finally:
            self.action = ""
        self.error = ""
        self.apply_page(key, offset, items)
        return True

    def _request(self, channel_id, offset):
        r = self.holodex._get("/videos", {"channel_id": channel_id, "topic": "singing", "include": "songs",
                                          "type": "stream", "limit": PAGE, "offset": offset})
        if not r.ok:
            raise RuntimeError(f"HTTP {r.status_code}")
        d = r.json()
        if isinstance(d, dict):
            d = d.get("items")
        return d if isinstance(d, list) else []

    def apply_page(self, key, offset, items):
        """Store one fetched page (raw Holodex videos) for a channel; page 1 refreshes, later pages extend."""
        vids = parse_videos(items)
        now = self.clock()
        with self._lock:
            e = self.cache.get(key) or {"pages": 0, "complete": False, "videos": []}
            by = {v["video_id"]: v for v in e["videos"]}
            for v in vids:
                by[v["video_id"]] = v
            e["videos"] = sorted(by.values(), key=lambda v: -v["date"])
            e["fetched"] = now
            if offset == 0 and e["pages"] == 0:
                e["pages"] = 1
            elif offset == e["pages"] * PAGE:
                e["pages"] += 1
            if len(items) < PAGE:
                e["complete"] = True
            self.cache[key] = e
            self._lib = None
        self._save()
        self._emit_status(True)

    def library(self):
        """{songs: [newest first], status}. A song: {id, video_id, start, end, name, artist, art, channel_key,
        channel, stream_title, date}."""
        with self._lock:
            lib = self._lib
        if lib is None:
            follows = {f"{f['provider']}:{f['id']}": f for f in self.follows_fn() or []}
            songs = []
            with self._lock:
                for key, e in self.cache.items():
                    f = follows.get(key)
                    if not f:
                        continue
                    for v in e.get("videos", []):
                        for s in v["songs"]:
                            songs.append({"id": song_id(v["video_id"], s["start"]), "video_id": v["video_id"],
                                          "start": s["start"], "end": s["end"], "name": s["name"],
                                          "artist": s.get("artist", ""), "art": s.get("art", ""), "channel_key": key,
                                          "channel": f.get("name") or "", "stream_title": v["title"], "date": v["date"]})
            songs.sort(key=lambda s: (-s["date"], s["start"]))
            lib = songs
            with self._lock:
                self._lib = lib
        return {"songs": lib, "status": self.status()}

    def by_id(self, ids):
        """{id: song} for the ids that are in the library."""
        want = set(ids)
        return {s["id"]: s for s in self.library()["songs"] if s["id"] in want}

    def drop_channels(self, keys, only=None, before=None):
        n = super().drop_channels(keys, only=only, before=before)
        if n:
            with self._lock:
                self._lib = None
        return n

    # ----------------------------------------------------------------- loop
    def start(self):
        self._start_thread()

    def stop(self):
        self._stop = True
        self.poke()

    def _emit_status(self, changed):
        if not self.on_event:
            return
        try:
            st = dict(self.status(), changed=bool(changed))
            sig = (st["channels_done"], st["channels_total"], st["busy"], st["changed"])
            if changed or sig != self._last_status:
                self._last_status = sig
                self.on_event("music-library", st)
        except Exception:
            pass

    def _loop(self):
        while not self._stop:
            self._tick("Collecting songs")
            wait = IDLE_WAIT
            try:
                if self.holodex.key() and self.step():
                    wait = SPACING
                elif self.holodex.key():
                    self._emit_status(False)
            except PermissionError:
                wait = 3600                        # bad key: don't hammer Holodex
            except Exception as e:
                self.error = f"Songs: {e}"
                self.log("songs", "warning", f"Songs: {e}")
                wait = 60
            self._waiting(wait)
            if wait == SPACING:
                time_sleep(wait)                  # a fixed pause between requests (poke doesn't shorten it)
            else:
                self._wake.wait(wait)
                self._wake.clear()


def time_sleep(s):
    time.sleep(s)

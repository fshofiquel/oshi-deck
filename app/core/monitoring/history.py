"""Past streams for the calendar: every stream the monitor saw live, with when it started / ended.

data/history.json = {"version": 1, "entries": {id: entry}}. The id is the stream key
("youtube:<video id>", "holodex:<id>"); a Twitch key names the channel, not one broadcast, so its
id gets "@<start time>" added. Entries keep the title (tags can be recomputed from it), so the
file stays small: ~400 bytes per stream, at most MAX_ENTRIES streams, at most a year back.

Saves are atomic (tmp file + os.replace) and throttled (SAVE_EVERY seconds; flush() on exit).
An unreadable file is never overwritten silently: it's copied to history-unreadable-<time>.json
first (and if even that fails, nothing is saved this session).
"""
import json
import os
import shutil
import threading
import time

from core.common.store import write_text
from core.desktop.settings import DATA_DIR

HISTORY_FILE = os.path.join(DATA_DIR, "history.json")
SAVE_EVERY = 60                 # seconds between saves (at most)
MAX_AGE_DAYS = 365
MAX_ENTRIES = 20000             # ~8 MB at most; the oldest go first
STALE_END = 3600                # an end reported > 1 h after the stream was last seen live (the app was
                                # closed / the PC slept): it ended when it was last seen

FIELDS = ("key", "video_id", "provider", "channel_key", "channel_id", "channel", "handle", "avatar",
          "title", "url", "premiere", "members_only", "karaoke", "unarchived", "events", "topic",
          "placeholder", "guests", "scheduled_at", "collab")


class History:
    def __init__(self, path=None, clock=time.time):
        self.path = path or HISTORY_FILE
        self.clock = clock
        self._lock = threading.RLock()
        self.entries = {}               # id -> entry
        self._current = {}              # stream key -> id of its latest entry
        self._dirty = False
        self.enrich = None              # fn(stream) -> extra fields (main.py: the collab partners from Holodex)
        self._last_save = 0
        self._readonly = False          # the file couldn't be read nor backed up: don't overwrite it
        self.unreadable_copy = None     # where an unreadable file was copied to
        self._load()
        self.prune()

    # ------------------------------------------------------------- file
    def _load(self):
        try:
            with open(self.path, "r", encoding="utf-8") as f:
                data = json.load(f)
            entries = data.get("entries") if isinstance(data, dict) else None
            if not isinstance(entries, dict):
                raise ValueError("unexpected format")
        except FileNotFoundError:
            return
        except (OSError, ValueError) as e:
            self._keep_unreadable()
            return
        self.entries = {k: v for k, v in entries.items() if isinstance(v, dict) and v.get("key")}
        for i, e in sorted(self.entries.items(), key=lambda x: x[1].get("started_at") or 0):
            self._current[e["key"]] = i

    def _keep_unreadable(self):
        stamp = time.strftime("%Y%m%d-%H%M%S", time.localtime(self.clock()))
        dest = os.path.join(os.path.dirname(self.path), f"history-unreadable-{stamp}.json")
        try:
            shutil.copy2(self.path, dest)
            self.unreadable_copy = dest
        except OSError:
            self._readonly = True

    def _save(self):
        if self._readonly:
            return
        with self._lock:
            data = json.dumps({"version": 1, "entries": self.entries}, ensure_ascii=False, separators=(",", ":"))
            self._dirty = False
            self._last_save = self.clock()
        try:
            write_text(self.path, data)
        except OSError:
            with self._lock:
                self._dirty = True              # try again next time

    def _maybe_save(self):
        if self._dirty and self.clock() - self._last_save >= SAVE_EVERY:
            self._save()

    def flush(self):
        """Write pending changes now (call on exit)."""
        if self._dirty:
            self._save()

    # -------------------------------------------------------------- api
    @staticmethod
    def _id(s):
        key = s["key"]
        if not s.get("video_id") and s.get("provider") == "twitch" and s.get("started_at"):
            return f"{key}@{int(s['started_at'])}"
        return key

    def seen_live(self, stream):
        """A stream is live right now: record it, or update its title / last seen time."""
        if not stream or not stream.get("key"):
            return
        if self.enrich is not None:        # asked before taking our lock (it reads another job's data)
            try:
                extra = self.enrich(stream)
                if extra:
                    stream = dict(stream, **extra)
            except Exception:
                pass
        now = self.clock()
        i = self._id(stream)
        with self._lock:
            e = self.entries.get(i)
            if e is None:
                e = self.entries[i] = {"id": i, "started_at": stream.get("started_at") or now}
            elif stream.get("started_at"):
                e["started_at"] = stream["started_at"]
            for k in FIELDS:
                if stream.get(k) not in (None, "", []):
                    e[k] = stream[k]
            e["last_seen"] = now
            e.pop("ended_at", None)            # same broadcast again: it was only missing for a check
            prev = self.entries.get(self._current.get(stream["key"]))
            if prev is not None and prev is not e and not prev.get("ended_at"):
                prev["ended_at"] = prev.get("last_seen") or prev.get("started_at")   # Twitch: a new broadcast
            self._current[stream["key"]] = i
            self._dirty = True
        self._maybe_save()

    def ended(self, key, ended_at=None):
        """The stream with this key isn't live any more (ended_at: when that was noticed)."""
        with self._lock:
            e = self.entries.get(self._current.get(key))
            if e is None or e.get("ended_at"):
                return
            last = e.get("last_seen") or e.get("started_at") or self.clock()
            if not ended_at or ended_at - last > STALE_END or ended_at < last:
                ended_at = last
            e["ended_at"] = ended_at
            self._dirty = True
        self._maybe_save()

    def open_keys(self):
        """Stream keys whose latest entry hasn't ended (e.g. live when the app was closed)."""
        with self._lock:
            return [k for k, i in self._current.items() if i in self.entries and not self.entries[i].get("ended_at")]

    def range(self, start, end):
        """Entries that overlap [start, end] (epoch seconds), oldest first."""
        with self._lock:
            out = [dict(e) for e in self.entries.values()
                   if (e.get("started_at") or 0) <= end and (e.get("ended_at") or e.get("last_seen") or 0) >= start]
        out.sort(key=lambda e: e.get("started_at") or 0)
        return out

    def prune(self, max_age_days=MAX_AGE_DAYS, max_entries=MAX_ENTRIES):
        """Drop entries that ended more than max_age_days ago, then the oldest beyond max_entries."""
        cut = self.clock() - max_age_days * 86400
        with self._lock:
            n = len(self.entries)
            for i in [i for i, e in self.entries.items() if (e.get("ended_at") or e.get("last_seen") or 0) < cut]:
                del self.entries[i]
            if len(self.entries) > max_entries:
                order = sorted(self.entries, key=lambda i: self.entries[i].get("started_at") or 0)
                for i in order[:len(self.entries) - max_entries]:
                    del self.entries[i]
            if len(self.entries) != n:
                self._current = {k: i for k, i in self._current.items() if i in self.entries}
                self._dirty = True
            return n - len(self.entries)

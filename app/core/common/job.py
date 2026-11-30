"""Background jobs that keep a cache file up to date (Holodex, the VTuber wiki, talent profiles).

BackgroundJob - the plumbing every job had its own copy of: a lock, a cache loaded from / saved to a
                JSON file (core/common/store.py), a wake-up event (poke), the background thread, and
                the "activity" callback for the progress panel (action / error / counts).
LookupJob     - BackgroundJob + the loop of the per-channel lookups: pick the next due channel, look
                it up, store the entry, tell the app, wait SPACING seconds (IDLE_WAIT when nothing
                is due, FAIL_WAIT after a failed lookup). Subclasses implement _next() and _fetch().
"""
import json
import threading
import time

from core.common import watchdog
from core.common.store import JsonFile, read_json


class BackgroundJob:
    name = "job"                 # thread name; also the prefix of error messages
    WATCHDOG_LIMIT = 600         # seconds without progress (outside a planned wait) = stuck (core/common/watchdog.py)
    beat = None                  # the watchdog heartbeat, from the moment the thread starts

    def __init__(self, cache_file, root="channels", default=None):
        """root: the key the entries live under in the file ({"channels": {...}}); None = the whole
        file is the cache (then `default` is its empty shape)."""
        self._lock = threading.Lock()
        self._wake = threading.Event()
        self._root = root
        self.on_activity = None          # fn(activity dict) for the progress panel
        self.action = ""                 # what it's doing right now
        self.error = ""
        data = read_json(cache_file, None)
        if root is None:
            self.cache = default() if callable(default) else (default if default is not None else {})
            if isinstance(data, dict):
                for k in self.cache:
                    if isinstance(data.get(k), type(self.cache[k])):
                        self.cache[k] = data[k]
        else:
            self.cache = (data.get(root) if isinstance(data, dict) else None) or {}
        self._file = JsonFile(cache_file, self._snapshot)

    # ----------------------------------------------------------------- file
    def _snapshot(self):
        with self._lock:                 # serialised under the lock: entries may change meanwhile
            return json.dumps(self.cache if self._root is None else {self._root: self.cache}, ensure_ascii=False)

    def _save(self):
        err = self._file.save()
        if err:
            self.error = f"{self.name}: could not save its cache ({err})"

    def drop_channels(self, keys, only=None, before=None):
        """Remove these channels' entries (keys as the file has them; only: fn(entry) -> keep it out of
        the removal unless True). before(path) runs first (e.g. a copy of the file) and may raise to stop.
        Saved right away, so the file and this copy agree. -> how many were removed; OSError if not saved."""
        with self._lock:
            ch = self.cache if self._root is not None else self.cache.get("channels")
            if not isinstance(ch, dict):
                return 0
            gone = [k for k in keys if isinstance(ch.get(k), dict) and (only is None or only(ch[k]))]
        if not gone:
            return 0
        if before:
            before(self._file.path)
        with self._lock:
            for k in gone:
                ch.pop(k, None)
        err = self._file.save()
        if err:
            raise err
        return len(gone)

    # --------------------------------------------------------------- thread
    def _start_thread(self):
        self.beat = watchdog.register(self.name, self.WATCHDOG_LIMIT)
        threading.Thread(target=self._loop, name=self.name, daemon=True).start()

    def _tick(self, doing=""):
        if self.beat is not None:
            self.beat.tick(doing)

    def _waiting(self, seconds):
        if self.beat is not None:
            self.beat.waiting(seconds)

    def poke(self):
        """Wake the loop up now."""
        self._wake.set()

    def _sleep(self, seconds):
        """Wait, but wake up early on poke()."""
        self._waiting(seconds)
        self._wake.wait(seconds)
        self._wake.clear()
        self._tick()

    def _loop(self):
        raise NotImplementedError

    # ------------------------------------------------------------- activity
    def activity(self):
        return {"action": self.action, "error": self.error}

    def _emit_activity(self):
        if self.on_activity:
            try:
                self.on_activity(self.activity())
            except Exception:
                pass


class LookupJob(BackgroundJob):
    SPACING = 6.0                # seconds between lookups
    IDLE_WAIT = 60.0             # nothing due (poke() wakes it up earlier)
    FAIL_WAIT = 60.0             # the last lookup failed
    CLEAR_ACTION = True          # False: the panel keeps showing the last lookup until the next one

    def _next(self):
        """-> (key, args for _fetch, label for the panel) of the next due channel, or None."""
        raise NotImplementedError

    def _fetch(self, *args):
        """-> the entry to store (may be a "miss" entry), or None when the lookup failed."""
        raise NotImplementedError

    def _stored(self, key, entry):
        """After an entry was saved: tell the app (subclass hook)."""

    def _store(self, key, entry):
        with self._lock:
            self.cache[key] = entry
        self._save()

    def _loop(self):
        while True:
            self._tick("finding what's due")
            try:
                job = self._next()
            except Exception as e:
                job = None
                self.error = f"{self.name}: {e}"
            if job is None:
                if self.action:
                    self.action = ""
                    self._emit_activity()
                self._sleep(self.IDLE_WAIT)
                continue
            key, args, label = job
            self.action = f"Looking up {label}"
            self._tick(self.action)
            self._emit_activity()
            failure = None
            try:
                entry = self._fetch(*args)
                self.error = ""
            except Exception as e:
                self.error = f"{self.name}: {e}"
                self._failed(label, e)
                entry, failure = None, e
            if entry is not None:
                try:
                    self._store(key, entry)
                    self._stored(key, entry)
                except Exception as e:
                    self.error = f"{self.name}: {e}"
            if self.CLEAR_ACTION:
                self.action = ""
            self._emit_activity()
            # a fixed pause (keeps the request rate down even when poke() is called a lot);
            # only the idle wait above wakes up early
            pause = self.SPACING if entry is not None else self._fail_wait(failure)
            self._waiting(pause)
            time.sleep(pause)

    def _failed(self, label, error):
        """A lookup raised (subclass hook, e.g. to log it)."""

    def _fail_wait(self, error):
        """Seconds to wait after a failed lookup (subclass hook: e.g. long only for rate limits)."""
        return self.FAIL_WAIT

"""Caches stop only growing: data collected for channels you followed and then unfollowed is removed
after a grace period (docs/plan-step7.md C15).

data/unfollowed.json: {"youtube:UC..": <unix time it was unfollowed>, ...}
    Follows notes a channel here when it leaves follows.json and clears the note when it's followed
    again. Channels you never followed are never noted, so their data is never touched.

The daily prune (at startup, then every 24 h) removes the entries of channels noted longer ago than
GRACE_DAYS from the caches below - through the object that owns each file, so the copy in memory
and the file agree. A talent you still follow keeps the data of all its linked accounts. Before a
file changes it's copied as <name>.before-prune.json (one copy, replaced by the next prune).
"""
import threading
import time

from core.common.store import copy_before, read_json, write_json

GRACE_DAYS = 30
DAY = 86400


class Unfollowed:
    """data/unfollowed.json: channel key -> when it was unfollowed."""

    def __init__(self, path, log=None, clock=time.time):
        self.path = path
        self.log = log
        self.clock = clock
        self._lock = threading.Lock()
        d = read_json(path, {})
        self._data = {k: v for k, v in d.items() if isinstance(v, (int, float)) and not isinstance(v, bool)} if isinstance(d, dict) else {}

    def all(self):
        with self._lock:
            return dict(self._data)

    def note(self, keys):
        """These channels were just unfollowed (an earlier date is kept)."""
        now = int(self.clock())
        self._change(lambda d: [d.setdefault(k, now) for k in keys])

    def clear(self, keys):
        """Followed again / pruned: no note any more."""
        self._change(lambda d: [d.pop(k, None) for k in keys])

    def _change(self, fn):
        with self._lock:                 # this file only, nothing else runs under it
            before = dict(self._data)
            fn(self._data)
            if self._data == before:
                return
            try:
                write_json(self.path, self._data, indent=1)
            except OSError as e:
                if self.log:
                    self.log("app", "warning", f"Couldn't save unfollowed.json: {e}")

    def due(self, grace_days=GRACE_DAYS):
        """Channels unfollowed more than grace_days ago."""
        cutoff = self.clock() - grace_days * DAY
        with self._lock:
            return [k for k, t in self._data.items() if t <= cutoff]


def protected(follow_keys, links=(), pages=None):
    """Channels whose data stays: the ones you follow, and every account linked to a talent you
    still follow (your own links, or the same VTuber wiki page)."""
    keep = set(follow_keys)
    for group in links or ():
        if any(k in keep for k in group):
            keep.update(group)
    pages = pages or {}
    followed_pages = {pages[k] for k in follow_keys if pages.get(k)}
    keep.update(k for k, p in pages.items() if p in followed_pages)
    return keep


def _holodex_ids(keys):
    """holodex.json uses bare YouTube channel ids."""
    return [k.split(":", 1)[1] for k in keys if k.startswith("youtube:")]


def owners(app):
    """(file name, drop function) for every cache the prune covers. drop(keys, before) -> count."""
    from core.monitoring.langs import PROFILES as LANGS
    return [
        ("profiles.json", app.profiles.drop_channels),
        ("vtwiki.json", app.vtwiki.drop_channels),
        ("talentlogos.json", app.talentlogos.drop_channels),
        ("langs.json", LANGS.drop_channels),
        ("songs.json", app.songs.drop_channels),
        # only entries looked up because you followed them; guests / hosts stay
        ("holodex.json", lambda keys, before: app.holodex.drop_channels(
            _holodex_ids(keys), only=lambda e: bool(e.get("tracked")), before=before)),
    ]


def run(unfollowed, follows_fn, talents, files, log, grace_days=GRACE_DAYS):
    """One prune. files: [(name, drop)] (see owners). -> {name: count removed}. Never raises."""
    try:
        follows = [f for f in follows_fn() or [] if f.get("provider") and f.get("id")]
    except Exception as e:
        log("app", "warning", f"Cache clean-up skipped: couldn't read your follows ({e})")
        return {}
    if not follows:
        return {}                        # an empty list (couldn't be read?) never prunes anything
    follow_keys = {f"{f['provider']}:{f['id']}" for f in follows}
    unfollowed.clear([k for k in unfollowed.all() if k in follow_keys])     # followed again
    due = unfollowed.due(grace_days)
    if not due:
        return {}
    try:
        keep = protected(follow_keys, list(getattr(talents, "links", []) or []), talents.pages() if talents else {})
    except Exception as e:
        log("app", "warning", f"Cache clean-up skipped: couldn't read the talent links ({e})")
        return {}
    keys = [k for k in due if k not in keep]
    try:                                  # followed again while this ran? never drop those
        now_followed = {f"{f['provider']}:{f['id']}" for f in (follows_fn() or [])}
    except Exception:
        return {}
    keys = [k for k in keys if k not in now_followed]
    if not keys:
        return {}
    done, ok = {}, True
    for name, drop in files:
        try:
            n = drop(keys, before=lambda path: copy_before(path, "before-prune"))
        except Exception as e:
            ok = False
            log("app", "warning", f"Cache clean-up: {name} not changed ({e})")
            continue
        done[name] = n
        if n:
            stem = name.rsplit(".", 1)[0]
            log("app", "info", f"Cache clean-up: removed {n} unfollowed channel(s) from {name} "
                               f"(the file as it was: {stem}.before-prune.json)")
    if ok:
        unfollowed.clear(keys)           # a file that failed keeps the notes: tried again tomorrow
    return done


class DailyPrune:
    """Runs the prune at startup (after `first_wait` seconds), then every 24 h, on its own thread."""

    def __init__(self, job, log, first_wait=60, every=DAY):
        self.job = job
        self.log = log
        self.first_wait = first_wait
        self.every = every
        self._stop = threading.Event()

    def start(self):
        threading.Thread(target=self._loop, name="cache-prune", daemon=True).start()

    def stop(self):
        self._stop.set()

    def _loop(self):
        wait = self.first_wait
        while not self._stop.wait(wait):
            try:
                self.job()
            except Exception as e:      # run() logs its own errors; this is only a safety net
                self.log("app", "warning", f"Cache clean-up failed: {e}")
            wait = self.every

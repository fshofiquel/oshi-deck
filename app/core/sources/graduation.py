"""Graduated talents: their channels get a badge and nothing checks them any more (live status,
notifications, profiles, logos, tweets, new channels).

Graduated when (for any of the talent's linked channels, core/sources/talents.py):
* you marked it so (right-click > Mark as graduated) - and "Mark as active" always wins too;
* their VTuber wiki page lists a retirement / graduation date (read by core/sources/newchannels.py);
* Holodex marks their YouTube channel inactive (core/sources/holodex.py).

data/graduated.json holds only your own marks: {"marks": {"provider:id": true | false}}.
"""
import os
import threading
import time

from core.common.store import read_json, write_json
from core.desktop.settings import DATA_DIR

FILE = os.path.join(DATA_DIR, "graduated.json")


class Graduation:
    def __init__(self, follows_fn, talents=None, vtwiki=None, newchannels=None, holodex=None, path=None):
        self.follows_fn = follows_fn
        self.talents, self.vtwiki, self.newchannels, self.holodex = talents, vtwiki, newchannels, holodex
        self.path = path or FILE
        self._lock = threading.Lock()
        data = read_json(self.path, {})
        marks = data.get("marks") if isinstance(data, dict) else None
        self.marks = {k: bool(v) for k, v in (marks or {}).items() if isinstance(k, str)}
        self._memo = None

    @staticmethod
    def _copy(job, attr="cache"):
        c = getattr(job, attr, None) if job is not None else None
        if not isinstance(c, dict):
            return {}
        lock = getattr(job, "_lock", None)
        if lock is not None:
            # never wait long for another job's lock: called from many places, a wait here must not
            # be able to freeze them all (a slightly stale answer is fine; it's asked again in 3 s)
            if not lock.acquire(timeout=2):
                return {}
            try:
                return dict(c)
            finally:
                lock.release()
        return dict(c)

    def all(self):
        """{followed key: reason} of every graduated followed channel (cached a few seconds: the background
        lookups ask on every step)."""
        now = time.time()
        if self._memo is not None and now - self._memo[0] < 3:
            return dict(self._memo[1])
        out = self._compute()
        self._memo = (now, out)
        return dict(out)

    def _compute(self):
        try:
            keys = [f"{f['provider']}:{f['id']}" for f in self.follows_fn() or [] if f.get("provider") and f.get("id")]
        except Exception:
            return {}
        pages = {k: v.get("page") for k, v in self._copy(self.vtwiki).items() if isinstance(v, dict) and v.get("page")}
        wiki = (self._copy(self.newchannels).get("talents") or {})
        hd = (self._copy(self.holodex).get("channels") or {})
        try:
            groups = self.talents.mapping() if self.talents is not None else {}
        except Exception:
            groups = {}
        members = {}
        for k, main in groups.items():
            members.setdefault(main, []).append(k)

        def wiki_reason(k):
            page = pages.get(k)
            g = page and (wiki.get(page) or {}).get("graduated")
            return (f"Graduated ({g})" if g is not True else "Graduated") if g else None

        def holodex_state(k):
            """"inactive" / "active" (tracked by Holodex and not inactive) / None (unknown)."""
            h = hd.get(k[8:]) if k.startswith("youtube:") else None
            if not isinstance(h, dict) or not h.get("tracked") or "inactive" not in h:
                return None                         # unknown (e.g. looked up before this was recorded)
            return "inactive" if h["inactive"] else "active"

        with self._lock:
            marks = dict(self.marks)
        out = {}
        for k in keys:
            group = members.get(groups.get(k), [k])
            mark = next((marks[x] for x in [k] + group if x in marks), None)      # your mark (any channel of the talent)
            if mark is False:
                continue
            if mark is True:
                out[k] = "Marked as graduated by you"
                continue
            state = holodex_state(k)
            if state == "inactive":                    # this YouTube channel itself
                out[k] = "Inactive on Holodex"
                continue
            if state == "active":                      # Holodex sees it active: not graduated by the wiki
                continue
            reason = next((r for r in (wiki_reason(x) for x in group) if r), None)      # the talent's wiki page
            if reason:
                out[k] = reason
        return out

    def is_graduated(self, key, cache=None):
        return key in (cache if cache is not None else self.all())

    def active(self, follows):
        """The follows that aren't graduated (what the background checks look at)."""
        grad = self.all()
        return [f for f in follows or [] if f"{f.get('provider')}:{f.get('id')}" not in grad]

    def mark(self, key, graduated):
        """Your mark: True = graduated, False = active (wins over the automatic signs), None = automatic again."""
        with self._lock:
            if graduated is None:
                self.marks.pop(key, None)
            else:
                self.marks[key] = bool(graduated)
            try:
                write_json(self.path, {"marks": self.marks}, indent=1)
            except OSError:
                pass
            self._memo = None
        return self.all()

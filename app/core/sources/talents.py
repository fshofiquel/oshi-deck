"""Talents: a talent's channels on several platforms (YouTube + Twitch...) belong together.

follows.json stays one entry per channel; this only says which followed channels are the same
talent. Automatically: channels that vtwiki.py matched to the same VTuber wiki page (each of those
matches was checked against the channel itself). By hand: right-click > Link with... / Unlink.

data/talents.json:
    {"links": [["youtube:UC..", "twitch:123"], ...],    your links (always win)
     "unlinked": ["twitch:456", ...],                    channels you split off (never auto-linked)
     "talents": {"youtube:UC..": ["youtube:UC..", "twitch:123"], ...}}   the current result, to read

Each talent's main channel is its YouTube channel (the one Holodex, profiles and logos know); the
others take its company, group, logo and profile.
"""
import os
import threading

from core.common.store import read_json, write_json
from core.desktop.settings import DATA_DIR

FILE = os.path.join(DATA_DIR, "talents.json")


_SIDE = ("sub", "ura", "clip", "切り抜き", "bot", "archive", "vod")


def _main_key(keys, info=None):
    """The talent's main channel: YouTube first, then not a sub / ura / clips / bot channel (by its
    name), then the one followed first; info: {key: {"name", "added"}}."""
    info = info or {}

    def rank(k):
        i = info.get(k) or {}
        side = any(w in (i.get("name") or "").lower() for w in _SIDE)
        return (not k.startswith("youtube:"), side, i.get("added") or 0, k)
    return sorted(keys, key=rank)[0]


def build(follow_keys, pages, links=(), unlinked=(), info=None):
    """-> {main key: [its channels]} for talents with 2+ followed channels.
    follow_keys: followed "provider:id"; pages: {key: wiki page}; links: manual pairs; unlinked: keys."""
    follow_keys = set(follow_keys)
    unlinked = set(unlinked)
    parent = {k: k for k in follow_keys}

    def find(k):
        while parent[k] != k:
            parent[k] = parent[parent[k]]
            k = parent[k]
        return k

    def union(a, b):
        if a in parent and b in parent:
            parent[find(a)] = find(b)

    by_page = {}
    for k in sorted(follow_keys):
        page = pages.get(k)
        if page and k not in unlinked:
            if page in by_page:
                union(k, by_page[page])
            else:
                by_page[page] = k
    for a, b in links:
        union(a, b)
    groups = {}
    for k in follow_keys:
        groups.setdefault(find(k), []).append(k)
    out = {}
    for g in groups.values():
        if len(g) > 1:
            main = _main_key(g, info)
            out[main] = sorted(g, key=lambda k: (k != main, not k.startswith("youtube:"), k))
    return out


class Talents:
    def __init__(self, vtwiki, follows_fn, path=None):
        self.vtwiki = vtwiki
        self.follows_fn = follows_fn
        self.path = path or FILE
        self._lock = threading.Lock()
        data = read_json(self.path, {})
        data = data if isinstance(data, dict) else {}
        self.links = [list(p) for p in data.get("links") or [] if isinstance(p, list) and len(p) == 2]
        self.unlinked = [k for k in data.get("unlinked") or [] if isinstance(k, str)]
        self._last = data.get("talents") if isinstance(data.get("talents"), dict) else None

    def _pages(self):
        cache = getattr(self.vtwiki, "cache", None)
        if not isinstance(cache, dict):
            return {}
        lock = getattr(self.vtwiki, "_lock", None)
        if lock is not None:
            with lock:
                cache = dict(cache)
        return {k: v["page"] for k, v in cache.items() if isinstance(v, dict) and v.get("page")}

    def pages(self):
        """{channel key: VTuber wiki page} for every channel the wiki lookup knows."""
        return self._pages()

    def groups(self):
        """{main key: [channels]} - recomputed (cheap); saved when it changed."""
        try:
            follows = [f for f in self.follows_fn() or [] if f.get("provider") and f.get("id")]
        except Exception:
            follows = []
        info = {f"{f['provider']}:{f['id']}": {"name": f.get("name"), "added": f.get("added")} for f in follows}
        if not info:
            return dict(self._last or {})
        with self._lock:
            g = build(list(info), self._pages(), self.links, self.unlinked, info)
            if g != self._last:
                self._last = g
                self._save()
        return g

    def mapping(self):
        """{channel key: main key} for every channel that belongs to a talent with 2+ channels."""
        return {k: main for main, ks in self.groups().items() for k in ks}

    def link(self, a, b):
        """Your link: a and b are the same talent."""
        if not a or not b or a == b:
            return False
        try:
            followed = {f"{f['provider']}:{f['id']}" for f in self.follows_fn() or []}
        except Exception:
            followed = set()
        if a not in followed or b not in followed:
            return False
        with self._lock:
            self.unlinked = [k for k in self.unlinked if k not in (a, b)]
            # an old link of a or b to a channel you've since unfollowed (e.g. a mis-click, then unfollowed) goes:
            # it would otherwise come back the day that channel is followed again
            self.links = [p for p in self.links if not ((a in p or b in p) and any(k not in followed for k in p))]
            if [a, b] not in self.links and [b, a] not in self.links:
                self.links.append([a, b])
            self._save()
        return True

    def unlink(self, key):
        """Split this channel off its talent (also from your own links) - it's never auto-linked again."""
        with self._lock:
            self.links = [p for p in self.links if key not in p]
            if key not in self.unlinked:
                self.unlinked.append(key)
            self._save()
        return True

    def _save(self):
        try:
            write_json(self.path, {"links": self.links, "unlinked": self.unlinked, "talents": self._last or {}}, indent=1)
            self.error = ""
        except OSError as e:
            # your manual links / unlinks: never lose them silently
            self.error = f"Couldn't save the talent links ({e})"
            if getattr(self, "log", None):
                try:
                    self.log("talents", "warning", self.error)
                except Exception:
                    pass

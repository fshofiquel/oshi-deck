"""Your music playlists + liked songs: data/playlists.json
{"playlists": [{"id", "name", "songs": [song id, ...], "created"}], "liked": [song id, ...]}.
Songs are only referenced by id ("<video_id>:<start>"); one that left the library shows greyed out on the page.
"""
import os
import threading
import time
import uuid

from core.common.store import read_json, write_json
from core.desktop.settings import DATA_DIR

PLAYLISTS_FILE = os.path.join(DATA_DIR, "playlists.json")
MAX_NAME = 80


def _ids(v):
    return [x for x in (v or []) if isinstance(x, str) and x] if isinstance(v, list) else []


class Playlists:
    def __init__(self, path=None, clock=time.time):
        self.path = path or PLAYLISTS_FILE
        self.clock = clock
        self._lock = threading.Lock()
        d = read_json(self.path, {})
        d = d if isinstance(d, dict) else {}
        self._pl = []
        for p in d.get("playlists") if isinstance(d.get("playlists"), list) else []:
            if isinstance(p, dict) and isinstance(p.get("id"), str) and p["id"]:
                self._pl.append({"id": p["id"], "name": self._name(p.get("name")), "songs": _ids(p.get("songs")),
                                 "created": int(p.get("created") or 0)})
        self._liked = _ids(d.get("liked"))

    @staticmethod
    def _name(n):
        return (str(n or "").strip() or "New playlist")[:MAX_NAME]

    def _save(self):
        write_json(self.path, {"playlists": self._pl, "liked": self._liked}, indent=1)

    def _find(self, pid):
        return next((p for p in self._pl if p["id"] == pid), None)

    def all(self):
        with self._lock:
            return {"playlists": [dict(p, songs=list(p["songs"])) for p in self._pl], "liked": list(self._liked)}

    def get(self, pid):
        with self._lock:
            p = self._find(pid)
            return dict(p, songs=list(p["songs"])) if p else None

    def save(self, pl):
        """Create (no id / unknown id) or update (name, songs) a playlist. -> the saved playlist."""
        pl = pl if isinstance(pl, dict) else {}
        with self._lock:
            p = self._find(pl.get("id"))
            if p is None:
                p = {"id": uuid.uuid4().hex[:10], "name": "", "songs": [], "created": int(self.clock())}
                self._pl.append(p)
            if "name" in pl or not p["name"]:
                p["name"] = self._name(pl.get("name"))
            if "songs" in pl:
                p["songs"] = _ids(pl["songs"])
            self._save()
            return dict(p, songs=list(p["songs"]))

    def create(self, name, songs=None):
        return self.save({"name": name, "songs": songs or []})

    def rename(self, pid, name):
        return self.save({"id": pid, "name": name}) if self.get(pid) else None

    def delete(self, pid):
        with self._lock:
            n = len(self._pl)
            self._pl = [p for p in self._pl if p["id"] != pid]
            if len(self._pl) != n:
                self._save()
            return len(self._pl) != n

    def add(self, pid, ids):
        """Append songs (ones already in the playlist are skipped)."""
        with self._lock:
            p = self._find(pid)
            if p is None:
                return None
            have = set(p["songs"])
            for i in _ids(ids):
                if i not in have:
                    p["songs"].append(i)
                    have.add(i)
            self._save()
            return dict(p, songs=list(p["songs"]))

    def remove(self, pid, song_id):
        with self._lock:
            p = self._find(pid)
            if p is None:
                return None
            if song_id in p["songs"]:
                p["songs"].remove(song_id)
                self._save()
            return dict(p, songs=list(p["songs"]))

    def reorder(self, pid, ids):
        """New order of the playlist's songs: the ids given first (that are in it), then any it didn't list."""
        with self._lock:
            p = self._find(pid)
            if p is None:
                return None
            cur = list(p["songs"])
            first = []
            for i in _ids(ids):
                if i in cur:
                    cur.remove(i)
                    first.append(i)
            p["songs"] = first + cur
            self._save()
            return dict(p, songs=list(p["songs"]))

    def set_liked(self, song_id, on):
        """-> the liked list (newest like first)."""
        with self._lock:
            if on and song_id not in self._liked:
                self._liked.insert(0, song_id)
                self._save()
            elif not on and song_id in self._liked:
                self._liked.remove(song_id)
                self._save()
            return list(self._liked)

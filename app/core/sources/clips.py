"""Clips & songs for the talent page (asked when you open the tab; kept 6 hours per talent, in memory).

- Fan clips: Holodex GET /channels/{id}/clips?lang=en - clips by fan clipper ("subber") channels that Holodex
  links to the talent, English only.
- Their own clip channels: the talent's other followed YouTube channels (e.g. "... Clips", "... VODs") - their
  latest uploads from YouTube's public channel feed (core/sources/ytcheck.rss).
- Collabs: Holodex GET /channels/{id}/collabs - other channels' streams that mention the talent.
- Songs: Holodex GET /channels/{id}/videos?include=songs - their streams with song timestamps (setlists).
Holodex parts need your Holodex key (official API); without it only the own clip channels show.
Docs: https://docs.holodex.net/
"""
import threading
import time

TTL = 6 * 3600


def _ts(iso):
    if not iso:
        return 0
    try:
        from datetime import datetime
        return int(datetime.fromisoformat(str(iso).replace("Z", "+00:00")).timestamp())
    except ValueError:
        return 0


def holo_video(v):
    """A Holodex video -> the page's shape (None when unusable)."""
    if not isinstance(v, dict) or not v.get("id"):
        return None
    ch = v.get("channel") if isinstance(v.get("channel"), dict) else {}
    return {"video_id": v["id"], "title": v.get("title") or "", "date": _ts(v.get("available_at") or v.get("published_at")),
            "duration": int(v.get("duration") or 0), "status": v.get("status") or "", "channel": ch.get("english_name") or ch.get("name") or "",
            "channel_id": ch.get("id") or v.get("channel_id") or "", "photo": ch.get("photo") or "",
            "thumb": f"https://i.ytimg.com/vi/{v['id']}/mqdefault.jpg"}


def setlist(v):
    """A Holodex video with include=songs -> {video_id, title, date, songs: [{name, artist, start, end}]} or None."""
    songs = v.get("songs") if isinstance(v, dict) else None
    if not isinstance(songs, list) or not songs:
        return None
    base = holo_video(v)
    if not base:
        return None
    out = []
    for s in songs:
        if not isinstance(s, dict):
            continue
        name = s.get("name") or s.get("title") or ""
        if not name:
            continue
        out.append({"name": name, "artist": s.get("original_artist") or s.get("artist") or "",
                    "start": int(s.get("start") or 0), "end": int(s.get("end") or 0)})
    if not out:
        return None
    out.sort(key=lambda s: s["start"])
    return dict(base, songs=out)


class TalentMedia:
    def __init__(self, holodex, rss=None):
        self.holodex = holodex
        if rss is None:
            from core.sources import ytcheck
            rss = ytcheck.rss
        self.rss = rss
        self._cache = {}
        self._lock = threading.Lock()

    def get(self, main_key, yt_ids, own_clip_ids, force=False):
        """-> {holodex: bool, error, clips, collabs, setlists, own: [{channel, videos}], fetched}"""
        now = time.time()
        with self._lock:
            c = self._cache.get(main_key)
            if c and not force and now - c["fetched"] < TTL:
                return c
        out = {"holodex": bool(self.holodex and self.holodex.key()), "error": "", "clips": [], "collabs": [], "setlists": [],
               "own": [], "fetched": now}
        cid = yt_ids[0] if yt_ids else None
        if out["holodex"] and cid:
            try:
                out["clips"] = self._list(f"/channels/{cid}/clips", {"lang": "en", "limit": 30})
                out["collabs"] = [v for v in self._list(f"/channels/{cid}/collabs", {"limit": 30}) if v["status"] in ("past", "live", "")]
                vids = self._get(f"/channels/{cid}/videos", {"include": "songs", "limit": 50})
                out["setlists"] = [s for s in (setlist(v) for v in vids) if s][:12]
            except PermissionError as e:
                out["error"] = str(e)
            except Exception as e:
                out["error"] = f"Holodex: {e}"
        for oid in own_clip_ids:
            try:
                name, entries = self.rss(oid)
            except Exception:
                continue
            vids = [{"video_id": e["video_id"], "title": e["title"], "date": int(e.get("published") or 0),
                     "thumb": f"https://i.ytimg.com/vi/{e['video_id']}/mqdefault.jpg"} for e in (entries or [])[:12]]
            if vids:
                out["own"].append({"channel_id": oid, "channel": name or "", "videos": vids})
        with self._lock:
            self._cache[main_key] = out
            while len(self._cache) > 50:
                self._cache.pop(next(iter(self._cache)))
        return out

    def _get(self, path, params):
        r = self.holodex._get(path, params)
        if not r.ok:
            raise RuntimeError(f"HTTP {r.status_code}")
        d = r.json()
        return d if isinstance(d, list) else (d.get("items") if isinstance(d, dict) else []) or []

    def _list(self, path, params):
        return [v for v in (holo_video(x) for x in self._get(path, params)) if v]

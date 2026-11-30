"""Checks clips & songs for the talent page (core/sources/clips.py): Holodex videos / setlists read (song fields
under either name), English fan clips + collabs + setlists asked with the right parameters, their own clip
channels from the feed, the 6-hour cache, no Holodex key, a rejected key. Holodex and the feed are stubbed.

Run:  python tests/test_clips.py
"""
import os
import sys

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "app"))
from core.sources import clips  # noqa: E402

ok = True


def check(cond, msg):
    global ok
    print(("ok   " if cond else "FAIL ") + msg)
    ok &= bool(cond)


v = clips.holo_video({"id": "abc", "title": "Pekora funny [ENG SUB]", "available_at": "2026-11-01T12:00:00.000Z", "duration": 125,
                      "status": "past", "channel": {"id": "UCclip", "name": "クリップ", "english_name": "Peko Clips", "photo": "p.png"}})
check(v["video_id"] == "abc" and v["channel"] == "Peko Clips" and v["duration"] == 125 and v["date"] > 0 and v["thumb"].endswith("/abc/mqdefault.jpg"),
      "a Holodex video read")
check(clips.holo_video({"title": "no id"}) is None and clips.holo_video("x") is None, "unusable entries dropped")
sl = clips.setlist({"id": "k1", "title": "Karaoke!", "songs": [{"name": "B", "original_artist": "Y", "start": 900, "end": 1100},
                                                             {"title": "A", "artist": "X", "start": 300}, {"start": 5}]})
check([s["name"] for s in sl["songs"]] == ["A", "B"] and sl["songs"][0]["artist"] == "X" and sl["songs"][1]["end"] == 1100,
      "setlist: songs in order, either field name, nameless ones dropped")
check(clips.setlist({"id": "k2", "songs": []}) is None and clips.setlist({"id": "k3", "songs": 4}) is None, "no song list: not a setlist")


class Resp:
    def __init__(self, data, code=200):
        self._d, self.status_code, self.ok = data, code, code == 200

    def json(self):
        return self._d


class Holo:
    def __init__(self, key="K"):
        self._key, self.calls, self.fail = key, [], None

    def key(self):
        return self._key

    def _get(self, path, params=None):
        self.calls.append((path, dict(params or {})))
        if self.fail:
            raise self.fail
        if path.endswith("/clips"):
            return Resp([{"id": "c1", "title": "clip", "channel": {"name": "Clipper"}}])
        if path.endswith("/collabs"):
            return Resp([{"id": "x1", "status": "past", "channel": {"name": "Marine"}}, {"id": "x2", "status": "upcoming"}])
        return Resp([{"id": "s1", "title": "Karaoke", "songs": [{"name": "Song", "start": 60}]}, {"id": "s2", "title": "Minecraft", "songs": []}])


feed_calls = []


def rss(cid):
    feed_calls.append(cid)
    return "Peko VODs", [{"video_id": "v1", "title": "VOD 1", "published": 1_800_000_000}]


h = Holo()
tm = clips.TalentMedia(h, rss=rss)
r = tm.get("youtube:UCmain", ["UCmain", "UCvods"], ["UCvods"])
check([c["video_id"] for c in r["clips"]] == ["c1"] and [c["video_id"] for c in r["collabs"]] == ["x1"] and [s["video_id"] for s in r["setlists"]] == ["s1"],
      "fan clips, past collabs, setlists")
check(("/channels/UCmain/clips", {"lang": "en", "limit": 30}) in h.calls and any(p == "/channels/UCmain/videos" and q.get("include") == "songs" for p, q in h.calls),
      "English clips asked; songs included")
check(r["own"] == [{"channel_id": "UCvods", "channel": "Peko VODs", "videos": [{"video_id": "v1", "title": "VOD 1", "date": 1_800_000_000,
                                                                                "thumb": "https://i.ytimg.com/vi/v1/mqdefault.jpg"}]}], "their own clip channel from the feed")
n = len(h.calls)
tm.get("youtube:UCmain", ["UCmain"], [])
check(len(h.calls) == n, "kept for 6 hours: no new requests")
tm.get("youtube:UCmain", ["UCmain"], [], force=True)
check(len(h.calls) > n, "Refresh asks again")
nokey = clips.TalentMedia(Holo(key=""), rss=rss).get("youtube:B", ["UCb"], ["UCbclips"])
check(not nokey["holodex"] and nokey["clips"] == [] and nokey["own"], "no Holodex key: only their own clip channels")
bad = Holo()
bad.fail = PermissionError("Holodex rejected the API key")
r2 = clips.TalentMedia(bad, rss=rss).get("youtube:C", ["UCc"], [])
check("rejected" in r2["error"] and r2["clips"] == [], "a rejected key is reported, nothing breaks")

print("ALL OK" if ok else "SOME FAILED")
sys.exit(0 if ok else 1)

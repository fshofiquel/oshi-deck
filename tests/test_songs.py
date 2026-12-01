"""Checks the song library (core/sources/songs.py): built from fake Holodex answers (no network), oshi first, the
paging rules (first fill = 4 pages of 50, then only page 1 every 12 h; a short page ends the fill), art kept, song
ids, library order, the file round-trip, prune (drop_channels) and failed requests. Simulated clock; temp folder.

Run:  python tests/test_songs.py
"""
import os
import shutil
import sys
import tempfile

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "app"))
from core.sources import songs as S  # noqa: E402

ok = True


def check(cond, msg):
    global ok
    print(("ok   " if cond else "FAIL ") + msg)
    ok &= bool(cond)


class Resp:
    def __init__(self, data, status=200):
        self.data, self.status_code, self.ok = data, status, status < 400

    def json(self):
        return self.data


def video(vid, day, n_songs=2, art=True):
    return {"id": vid, "title": f"Stream {vid}", "available_at": f"2026-01-{day:02d}T10:00:00.000Z",
            "channel": {"id": "UCx", "name": "X"},
            "songs": [{"name": f"Song {vid}-{i}", "original_artist": "Artist", "start": 100 * i + 10, "end": 100 * i + 90,
                       **({"art": f"https://art/{vid}/{i}.jpg"} if art and i == 0 else {})} for i in range(n_songs)]}


class FakeHolodex:
    def __init__(self, tracked):
        self.tracked, self.calls, self.fail, self.pages = tracked, [], set(), {}

    def key(self):
        return "k"

    def tags(self):
        return {"channels": {c: {} for c in self.tracked}}

    def _get(self, path, params):
        self.calls.append((path, dict(params)))
        if params["channel_id"] in self.fail:
            return Resp(None, 500)
        n = self.pages.get(params["channel_id"], 10)         # number of videos the channel has
        off = params["offset"]
        return Resp([video(f"{params['channel_id']}v{i}", 1 + (i % 28)) for i in range(off, min(n, off + 50))])


follows = [{"provider": "youtube", "id": "UCaaa", "name": "Aaa"}, {"provider": "youtube", "id": "UCbbb", "name": "Bbb"},
           {"provider": "youtube", "id": "UCnot", "name": "Untracked"}, {"provider": "twitch", "id": "tw", "name": "Tw"}]
tiers = {"youtube:UCbbb": 3}
tmp = tempfile.mkdtemp(prefix="songs-test-")
try:
    path = os.path.join(tmp, "songs.json")
    now = [1_000_000.0]
    hd = FakeHolodex({"UCaaa", "UCbbb"})
    log = []
    events = []
    lib = S.SongLibrary(hd, lambda: follows, lambda k: tiers.get(k, 0), lambda *a: log.append(a),
                        lambda n, p: events.append((n, p)), path=path, clock=lambda: now[0])

    job = lib.next_job()
    check(job and job[0] == "youtube:UCbbb" and job[2] == 0, "oshi channel first (3 stars before the others)")
    check(lib.status() == {"channels_done": 0, "channels_total": 2, "busy": True},
          "status counts only followed YouTube channels Holodex tracks (untracked / Twitch left out)")

    check(lib.step() is True, "one step = one request")
    path0, params0 = hd.calls[0]
    check(path0 == "/videos" and params0 == {"channel_id": "UCbbb", "topic": "singing", "include": "songs",
                                              "type": "stream", "limit": 50, "offset": 0},
          "request: /videos?channel_id&topic=singing&include=songs&type=stream&limit=50&offset=0")
    check(lib.status()["channels_done"] == 1, "a short page (10 videos) completes the channel")
    check(lib.next_job()[0] == "youtube:UCaaa", "next: the other channel")
    lib.step()
    check(lib.next_job() is None, "everything filled: nothing due")
    check(lib.status() == {"channels_done": 2, "channels_total": 2, "busy": False}, "status: done, not busy")
    check(any(n == "music-library" and p["changed"] for n, p in events), "music-library event (changed) emitted")

    L = lib.library()["songs"]
    check(len(L) == 40, "2 channels x 10 videos x 2 songs = 40 songs")
    s0 = L[0]
    check(set(s0) == {"id", "video_id", "start", "end", "name", "artist", "art", "channel_key", "channel",
                      "stream_title", "date"}, "song fields as planned (+ art)")
    check(s0["id"] == f"{s0['video_id']}:{s0['start']}", "song id = video_id:start")
    check(all(L[i]["date"] >= L[i + 1]["date"] for i in range(len(L) - 1)), "newest first")
    check(any(s["art"].startswith("https://art/") for s in L), "album art kept")
    check({s["channel"] for s in L} == {"Aaa", "Bbb"} and all(s["channel_key"].startswith("youtube:UC") for s in L),
          "channel name / key on every song")
    check(lib.by_id([s0["id"], "nope:1"]) == {s0["id"]: s0}, "by_id finds the known ids only")

    # persistence
    lib2 = S.SongLibrary(hd, lambda: follows, lambda k: 0, lambda *a: None, path=path, clock=lambda: now[0])
    check(len(lib2.library()["songs"]) == 40, "file round-trip: a new instance has the same songs")
    check(lib2.next_job() is None, "...and knows what's done")

    # refresh after 12 h: only page 1
    now[0] += 12 * 3600 - 5
    check(lib.next_job() is None, "before 12 h: nothing due")
    now[0] += 10
    job = lib.next_job()
    check(job and job[2] == 0 and job[0] == "youtube:UCbbb", "after 12 h: page 1 of the oshi channel again")
    n = len(hd.calls)
    lib.step()
    check(hd.calls[n][1]["offset"] == 0 and lib.next_job()[0] == "youtube:UCaaa", "refresh = offset 0, then the next channel")
    check(len(lib.library()["songs"]) == 40, "refresh doesn't duplicate songs")

    # paging: a channel with 130 videos -> 3 pages (full, full, short)
    hd2 = FakeHolodex({"UCaaa"})
    hd2.pages["UCaaa"] = 130
    lib3 = S.SongLibrary(hd2, lambda: follows, lambda k: 0, lambda *a: None, path=os.path.join(tmp, "p.json"), clock=lambda: now[0])
    while lib3.step():
        pass
    check([c[1]["offset"] for c in hd2.calls] == [0, 50, 100], "first fill pages by offset 0, 50, 100 and stops at the short page")
    # a channel with no singing streams: asked again only every 3 days, not every 12 h
    hd5 = FakeHolodex({"UCaaa"})
    hd5.pages["UCaaa"] = 0
    lib6 = S.SongLibrary(hd5, lambda: follows, lambda k: 0, lambda *a: None, path=os.path.join(tmp, "z.json"), clock=lambda: now[0])
    while lib6.step():
        pass
    t0 = now[0]
    now[0] = t0 + 13 * 3600
    check(not any(j and j[0] == "youtube:UCaaa" for j in [lib6.next_job()]), "no setlists: not asked again after 12 h")
    now[0] = t0 + 3 * 86400 + 5
    j = lib6.next_job()
    check(j and j[0] == "youtube:UCaaa" and j[2] == 0, "...but after 3 days")
    now[0] = t0
    # a channel with 500 videos: stops after FIRST_PAGES
    hd3 = FakeHolodex({"UCaaa"})
    hd3.pages["UCaaa"] = 500
    lib4 = S.SongLibrary(hd3, lambda: follows, lambda k: 0, lambda *a: None, path=os.path.join(tmp, "q.json"), clock=lambda: now[0])
    while lib4.step():
        pass
    check([c[1]["offset"] for c in hd3.calls] == [0, 50, 100, 150], "first fill is capped at 4 pages (200 videos)")
    check(len(lib4.library()["songs"]) == 400, "...200 videos x 2 songs")
    now[0] += 13 * 3600
    lib4.step()
    check(hd3.calls[-1][1]["offset"] == 0 and len(hd3.calls) == 5, "later refresh: page 1 only")

    # failures
    hd4 = FakeHolodex({"UCaaa", "UCbbb"})
    hd4.fail = {"UCbbb"}
    lib5 = S.SongLibrary(hd4, lambda: follows, lambda k: tiers.get(k, 0), lambda *a: log.append(a), path=os.path.join(tmp, "f.json"),
                         clock=lambda: now[0])
    lib5.step()
    check(lib5.next_job()[0] == "youtube:UCaaa" and "Songs" in lib5.error, "a failed channel waits (others go on), error kept")
    lib5.step()
    check(lib5.next_job() is None, "nothing else due while the failed one waits")
    now[0] += S.RETRY_AFTER + 1
    check(lib5.next_job()[0] == "youtube:UCbbb", "...and is tried again after the wait")

    # channels no longer followed / graduated (not in follows_fn) vanish from the library
    only_a = [f for f in follows if f["id"] != "UCbbb"]
    lib6 = S.SongLibrary(hd, lambda: only_a, lambda k: 0, lambda *a: None, path=path, clock=lambda: now[0])
    check({s["channel"] for s in lib6.library()["songs"]} == {"Aaa"}, "songs of channels no longer followed are hidden")

    # prune
    copies = []
    n = lib.drop_channels(["youtube:UCbbb", "youtube:UCzzz"], before=lambda p: copies.append(p))
    check(n == 1 and copies == [path], "drop_channels removes only known channels, runs before()")
    check({s["channel"] for s in lib.library()["songs"]} == {"Aaa"}, "library updated after the prune")
    check(S.SongLibrary(hd, lambda: follows, lambda k: 0, lambda *a: None, path=path).status()["channels_done"] == 1,
          "the file agrees with memory after the prune")

    # parse: odd data doesn't break
    check(S.parse_videos([None, {"id": "a"}, {"id": "b", "songs": []}, {"id": "c", "songs": [{"name": ""}]}]) == [],
          "videos without usable songs are dropped")
finally:
    shutil.rmtree(tmp, ignore_errors=True)

print("\nALL OK" if ok else "\nFAILED")
sys.exit(0 if ok else 1)

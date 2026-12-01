"""Checks the music player (core/playback/music.py) with no mpv and no pipe: the loadfile commands, queue / shuffle /
repeat / previous rule, the next song appended ahead, mpv events (loaded, position, end, error) -> state events,
the Oshi radio (star weights, no repeats in the last 30, 10 queued ahead), a missing mpv, stop, and the pipe reader.
A fake link records what would be sent to mpv; temp folders only.

Run:  python tests/test_music_player.py
"""
import os
import random
import shutil
import sys
import tempfile
import threading

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "app"))
from core.playback import music as M  # noqa: E402

ok = True


def check(cond, msg):
    global ok
    print(("ok   " if cond else "FAIL ") + msg)
    ok &= bool(cond)


class FakeSettings:
    def __init__(self, **kw):
        self.data = dict(kw)

    def get(self, k, d=None):
        return self.data.get(k, d)

    def update(self, v):
        self.data.update(v)


class FakeLink:
    def __init__(self, pipe, on_event, on_close):
        self.pipe, self.on_event, self.on_close, self.sent, self.closed = pipe, on_event, on_close, [], False

    def send(self, *c):
        self.sent.append(list(c))

    def close(self):
        self.closed = True


class FakeProc:
    killed = False

    def kill(self):
        self.killed = True


def song(n, start=10, end=70, ch="youtube:UCa"):
    return {"id": f"v{n}:{start}", "video_id": f"v{n}", "start": start, "end": end, "name": f"S{n}", "artist": "A",
            "channel_key": ch, "channel": "Ch", "stream_title": "T", "date": 1000 - n}


class Rig:
    def __init__(self, pool=None, tiers=None, mpv="mpv.exe", seed=1):
        self.events, self.links, self.spawned, self.logs = [], [], [], []
        self.now = [100.0]
        self.settings = FakeSettings()

        def factory(pipe, on_event, on_close):
            lk = FakeLink(pipe, on_event, on_close)
            self.links.append(lk)
            return lk

        def spawn(cmd):
            self.spawned.append(cmd)
            return FakeProc()
        self.p = M.MusicPlayer(self.settings, lambda *a: self.logs.append(a), lambda n, d: self.events.append((n, d)),
                               pool_fn=lambda: pool or [], tier_fn=lambda k: (tiers or {}).get(k, 0),
                               rng=random.Random(seed), clock=lambda: self.now[0], find_mpv=lambda s: mpv, spawn=spawn,
                               link_factory=factory, tmp_dir=tempfile.gettempdir())

    @property
    def sent(self):
        return self.links[-1].sent if self.links else []

    def ev(self, **e):
        # real mpv says start-file for the loaded song before any end-file; stale=True = an eof of the OLD song racing a new load
        if e.get("event") == "end-file" and not e.pop("stale", False):
            self.p.on_mpv_event({"event": "start-file"})
        self.p.on_mpv_event(e)


# ------------------------------------------------------------------ commands
check(M.loadfile(song(1, 5, 7), "replace") == ["loadfile", "https://www.youtube.com/watch?v=v1", "replace", -1, "start=5,end=7"],
      "loadfile command: url, replace, -1, start/end options")
check(M.loadfile(song(1, 5, 0), "append")[4] == "start=5" and M.loadfile(song(1, 5, 3), "append")[4] == "start=5",
      "no / bad end -> start only")

# ---------------------------------------------------------------- basic play
r = Rig()
songs = [song(i) for i in range(1, 5)]
r.p.play(songs, 1)
st = r.p.state()
check(st["state"] == "loading" and st["index"] == 1 and st["song"]["id"] == "v2:10" and st["queue"] == [s["id"] for s in songs],
      "play(queue, index): loading, index, song, queue ids")
cmd = r.spawned[0]
check(cmd[0] == "mpv.exe" and "--no-video" in cmd and "--idle=yes" in cmd and "--force-window=no" in cmd
      and "--ytdl-format=bestaudio/best" in cmd and any(c.startswith("--input-ipc-server=ytslgui-music-") for c in cmd),
      "mpv: hidden, audio only, idle, IPC server")
check(r.links[0].pipe.startswith("\\\\.\\pipe\\ytslgui-music-"), "pipe path is \\\\.\\pipe\\<name>")
check(r.sent[0] == M.loadfile(songs[1], "replace") and r.sent[-1] == M.loadfile(songs[2], "append"),
      "sends: replace current, then append the next one")
check(["set_property", "pause", False] in r.sent, "unpauses")
r.p.play(songs, 2)
check(len(r.links) == 1 and len(r.spawned) == 1, "a second play reuses the same mpv")

r.ev(event="file-loaded")
check(r.p.state()["state"] == "playing", "file-loaded -> playing")
r.ev(event="property-change", name="time-pos", data=25.4)
check(r.p.state()["pos"] == 15.4 and r.p.state()["duration"] == 60, "pos = time-pos - start, duration = end - start")
n = len(r.events)
r.ev(event="property-change", name="time-pos", data=26.0)
check(len(r.events) == n, "position events are not forwarded more than once a second")
r.now[0] += 1.5
r.ev(event="property-change", name="time-pos", data=27.0)
check(len(r.events) == n + 1 and r.events[-1][0] == "music", "...but a second later they are, as 'music' events")
r.ev(event="property-change", name="pause", data=True)
check(r.p.state()["state"] == "paused" and r.p.state()["paused"], "pause property -> paused")
r.p.toggle_pause()
check(["set_property", "pause", False] == r.sent[-1] and r.p.state()["state"] == "playing", "toggle_pause resumes")
r.ev(event="property-change", name="volume", data=64.0)
check(r.p.state()["volume"] == 64, "volume property")
r.p.set_volume(150)
check(r.p.state()["volume"] == 100 and r.settings.data["music_volume"] == 100 and r.sent[-1] == ["set_property", "volume", 100],
      "volume is clamped, sent and remembered")

# --------------------------------------------------------- end of a song
before = len(r.sent)
r.ev(event="end-file", reason="stop")
check(len(r.sent) == before and r.p.state()["index"] == 2, "end-file 'stop' (our own replace) is ignored")
r.ev(event="end-file", reason="eof")
check(r.p.state()["index"] == 3 and r.p.state()["state"] == "loading", "eof -> mpv moved on to the appended song: index+1")
check(r.sent[-2:] == [["playlist-clear"]] + [["playlist-clear"]][:0] or r.sent[-1][0] == "playlist-clear",
      "...and the queue behind it is re-synced (last song: nothing to append)")
r.ev(event="file-loaded")
r.ev(event="end-file", reason="eof")
check(r.p.state()["state"] == "ended" and r.p.state()["index"] == 3, "last song ends, repeat off -> ended")

# ------------------------------------------------------------------- repeat
r = Rig()
r.p.play(songs, 3)
r.p.set_repeat("all")
check(r.sent[-2:] == [["playlist-clear"], M.loadfile(songs[0], "append")], "repeat all on the last song: first song is appended")
r.ev(event="file-loaded")
r.ev(event="end-file", reason="eof")
check(r.p.state()["index"] == 0 and r.p.state()["repeat"] == "all", "repeat all wraps to the start")
r.p.set_repeat("one")
check(r.sent[-1] == ["playlist-clear"], "repeat one: nothing appended")
r.ev(event="end-file", reason="eof")
check(r.p.state()["index"] == 0 and r.sent[-2] == M.loadfile(songs[0], "replace"), "repeat one reloads the same song")
r.p.next()
check(r.p.state()["index"] == 1, "a manual next still moves on under repeat one")
r.p.set_repeat("bogus")
check(r.p.state()["repeat"] == "off", "bad repeat value -> off")

# --------------------------------------------------------------- next / prev
r = Rig()
r.p.play(songs, 0)
r.p.next()
check(r.p.state()["index"] == 1, "next")
r.ev(event="file-loaded")
r.ev(event="property-change", name="time-pos", data=10 + 4.5)
r.p.prev()
check(r.p.state()["index"] == 1 and r.sent[-1] == ["seek", 10, "absolute"], "prev after 3 s: restarts the song")
r.ev(event="property-change", name="time-pos", data=10 + 1.0)
r.p.prev()
check(r.p.state()["index"] == 0, "prev within 3 s: the previous song")
r.p.prev()
check(r.p.state()["index"] == 0 and r.sent[-3] == M.loadfile(songs[0], "replace"), "prev on the first song restarts it")
r.p.set_repeat("all")
r.p.prev()
check(r.p.state()["index"] == 3, "prev on the first song with repeat all: the last song")
r.p.seek(20)
check(r.sent[-1] == ["seek", 30, "absolute"] and r.p.state()["pos"] == 20, "seek is relative to the song start")
r.p.seek(9999)
check(r.sent[-1][1] <= 69.5, "seek is kept inside the song")
r2 = Rig()
r2.p.play(songs, 3)
r2.p.next()
check(r2.p.state()["index"] == 3, "next on the last song (repeat off) stays")

# ------------------------------------------------------------------ shuffle
r = Rig(seed=3)
r.p.play(songs, 2)
r.p.set_shuffle(True)
st = r.p.state()
check(st["index"] == 0 and st["queue"][0] == "v3:10" and sorted(st["queue"]) == sorted(s["id"] for s in songs),
      "shuffle: the current song stays (first), the same songs")
r.p.set_shuffle(False)
st = r.p.state()
check(st["queue"] == [s["id"] for s in songs] and st["index"] == 2, "shuffle off: original order, current song still current")

# ------------------------------------------------------------ queue editing
r = Rig()
r.p.play(songs[:2], 0)
r.p.enqueue([songs[2]], next_up=False)
check(r.p.state()["queue"][-1] == "v3:10" and r.sent[-1] == M.loadfile(songs[1], "append"), "enqueue at the end")
r.p.enqueue([songs[3]], next_up=True)
check(r.p.state()["queue"] == ["v1:10", "v4:10", "v2:10", "v3:10"] and r.sent[-1] == M.loadfile(songs[3], "append"),
      "play next: right after the current one, and mpv's next song follows")
r.p.remove(2)
check(r.p.state()["queue"] == ["v1:10", "v4:10", "v3:10"], "remove another song")
r.p.next()
r.p.remove(0)
check(r.p.state()["index"] == 0 and r.p.state()["song"]["id"] == "v4:10", "removing an earlier song keeps the current one")
r.p.remove(0)
check(r.p.state()["song"]["id"] == "v3:10" and r.sent[-2] == M.loadfile(songs[2], "replace"), "removing the current song loads the next")
r.p.enqueue([songs[0]])
r.p.clear()
check(r.p.state()["queue"] == ["v3:10"], "clear keeps only the current song")
r3 = Rig()
r3.p.enqueue([songs[0]])
check(r3.p.state()["state"] == "loading" and r3.sent[0] == M.loadfile(songs[0], "replace"), "enqueue into an empty queue starts playing")

# ------------------------------------------------------------------ failures
r = Rig()
r.p.play(songs, 0)
r.ev(event="end-file", reason="error")
check(r.p.state()["index"] == 1 and r.p.state()["state"] == "loading" and r.logs, "a song that fails to load: logged, skipped to the next")
for _ in range(4):
    r.ev(event="end-file", reason="error")
check(r.p.state()["state"] == "error" and r.p.state()["error"], "several in a row: gives up with an error state")
r.p.play(songs, 0)
r.ev(event="file-loaded")
check(r.p.state()["state"] == "playing", "a new play works again")
r4 = Rig()
r4.p.play([songs[0]], 0)
r4.ev(event="end-file", reason="error")
check(r4.p.state()["state"] == "error", "the only song failing -> error")

r = Rig(mpv="")
r.p.play(songs, 0)
check(r.p.state()["state"] == "error" and "mpv" in r.p.state()["error"] and not r.spawned and r.events[-1][1]["state"] == "error",
      "no mpv found: error state with the hint (and the event says so)")

r = Rig()
r.p.play(songs, 0)
r.ev(event="file-loaded")
lk, proc = r.links[0], None
r.p.stop()
check(["quit"] in lk.sent and lk.closed and r.p.state()["state"] == "idle" and r.p.state()["queue"] == [], "stop: quits mpv, empties the queue")
lk.on_close()
check(r.p.state()["state"] == "idle", "the closing pipe after stop is no 'crash'")
r.p.play(songs, 0)
check(len(r.links) == 2, "play after stop starts a new mpv")
r.links[0].on_close()
check(r.p.state()["state"] == "loading" and len(r.links) == 2, "a late close of the OLD mpv doesn't touch the new one")
r.links[1].on_close()
check(len(r.links) == 3 and r.p.state()["index"] == 1, "mpv dying while playing: restarted once, on the next song")
r.links[2].on_close()
check(r.p.state()["state"] == "error", "...but a second death is an error")

# -------------------------------------------------------------------- radio
pool = [song(i, ch="youtube:UC3") for i in range(1, 6)] + [song(i, ch="youtube:UC2") for i in range(6, 11)] \
    + [song(i, ch="youtube:UC1") for i in range(11, 16)] + [song(i, ch="youtube:UC0") for i in range(16, 21)]
tiers = {"youtube:UC3": 3, "youtube:UC2": 2, "youtube:UC1": 1}


class SpyRng(random.Random):
    weights = None

    def choices(self, pop, weights=None, k=1):
        self.weights = list(weights)
        return super().choices(pop, weights=weights, k=k)


rng = SpyRng(5)
s = M.pick_radio(pool, lambda k: tiers.get(k, 0), [], rng)
check(s["channel_key"] != "youtube:UC0" and len(rng.weights) == 15 and sorted(set(rng.weights)) == [1, 2, 3]
      and rng.weights.count(3) == 5 and rng.weights.count(2) == 5, "radio: oshi songs only, weight = stars")
check(M.pick_radio(pool[15:], lambda k: 0, [], rng)["channel_key"] == "youtube:UC0" and set(rng.weights) == {1},
      "no oshi songs at all: everyone, equal weight")
check(M.pick_radio([], lambda k: 3, []) is None, "empty pool -> None")
recent = [s["id"] for s in pool[:14]]
check(M.pick_radio(pool, lambda k: tiers.get(k, 0), recent, rng)["id"] == pool[14]["id"], "recent songs are skipped")
only = pool[:2]
check(M.pick_radio(only, lambda k: 1, [only[0]["id"], only[1]["id"]], rng)["id"] == only[0]["id"],
      "everything recent: any but the very last one")
counts = {1: 0, 2: 0, 3: 0}
rg = random.Random(7)
for _ in range(3000):
    counts[tiers[M.pick_radio(pool, lambda k: tiers.get(k, 0), [], rg)["channel_key"].replace("youtube:UC", "youtube:UC")]] += 1
check(counts[3] > counts[2] > counts[1] and 2.4 < counts[3] / counts[1] < 3.6, f"3-star songs come ~3x as often as 1-star ({counts})")

big = [song(i, ch=f"youtube:UC{1 + i % 3}") for i in range(100, 160)] + [song(i, ch="youtube:UC0") for i in range(200, 210)]
r = Rig(pool=big, tiers=tiers, seed=2)
r.p.start_radio()
st = r.p.state()
check(st["radio"] and st["state"] == "loading" and len(st["queue"]) == 11 and st["index"] == 0,
      "radio: current song + 10 queued ahead")
check(len(set(st["queue"])) == 11 and all(r.p.q.items[i]["channel_key"] != "youtube:UC0" for i in range(11)),
      "...no repeats, only oshi songs")
seen = list(st["queue"])
for _ in range(45):
    r.ev(event="file-loaded")
    r.ev(event="end-file", reason="eof")
    st = r.p.state()
    check_len = len(st["queue"]) - 1 - st["index"]
    if check_len != 10:
        check(False, "radio keeps 10 ahead")
        break
else:
    check(True, "radio keeps 10 ahead through 45 songs")
q = r.p.q.items
check(all(len({s["id"] for s in q[max(0, i - 29):i + 1]}) == len(q[max(0, i - 29):i + 1]) for i in range(len(q))),
      "no song repeats within any 30 in a row")
check(len(q) < 80, "played radio songs are trimmed behind the current one")
r.p.next()
check(r.p.state()["index"] == r.p.q.index and len(r.p.state()["queue"]) - 1 - r.p.state()["index"] == 10, "radio next also tops up")
r.p.play(songs, 0)
check(not r.p.state()["radio"] and len(r.p.state()["queue"]) == 4, "a normal play ends the radio")
check(Rig(pool=[], tiers={}).p.start_radio()["state"] == "error", "radio without any songs: an error, not a crash")

# ---------------------------------------------------------------- pipe reader
lines = (b'{"event":"file-loaded"}\n{"event":"property-change","id":1,"name":"time-pos","data":3.5}\nnot json\n'
         b'{"data":null,"error":"success"}\n{"event":"end-fi')
rest = b'le","reason":"eof"}\n'


class FakeFile:
    def __init__(self):
        self.chunks, self.written = [lines, rest], b""

    def write(self, b):
        self.written += b

    def read(self, n):
        return self.chunks.pop(0) if self.chunks else b""

    def close(self):
        pass


got, closed, files = [], threading.Event(), []


def opener(p):
    f = FakeFile()
    files.append(f)
    return f


link = M.MpvLink("pipe", got.append, closed.set, opener=opener, sleep=lambda s: None)
check(closed.wait(5), "the reader ends when the pipe ends and reports it")
check([e["event"] for e in got] == ["file-loaded", "property-change", "end-file"] and got[2]["reason"] == "eof",
      "events are parsed, replies / junk ignored, a line split over two reads is joined")
check(b"observe_property" in files[0].written and b"time-pos" in files[0].written, "the reader subscribes to the properties")
link.close()

# stale eof: the old song ends just as next was pressed -> ignored (no extra skip); review fixes
r = Rig()
songs = [song(i) for i in range(1, 5)]
r.p.play(songs, 0)
r.ev(event="start-file")
r.p.next()
r.ev(event="end-file", reason="eof", stale=True)
check(r.p.state()["index"] == 1, "a stale eof of the old song after next is ignored")
r.ev(event="end-file", reason="eof")
check(r.p.state()["index"] == 2, "...the real end of the new song moves on")
# queue changes while ended don't start mpv by itself
r = Rig()
r.p.play([song(1)], 0)
r.ev(event="end-file", reason="eof")
n = len(r.sent)
r.p.enqueue([song(2)])
check(r.p.state()["state"] == "ended" and not any(c[0] == "loadfile" for c in r.sent[n:]), "enqueue after the end: nothing appended to the idle mpv")
# removing the current song when it is the last one ends the queue
r = Rig()
r.p.play([song(1), song(2)], 1)
r.p.remove(1)
check(r.p.state()["state"] == "ended" and r.sent[-1] == ["stop"], "remove the playing last song: stops, doesn't jump back")

# Health row (Settings > General > Health)
from core.common import watchdog  # noqa: E402
r = Rig()
r.p.play([song(1), song(2)], 0)
b = watchdog._beats.get("Music player")
check(b is not None and b.doing == "loading a song" and b.state()[0] == "working", "Health: a 'Music player' row, working while a song loads")
r.p.stop()
check(b.state()[0] == "waiting", "Health: stopped / idle = a planned wait (never 'stuck')")

# ------------------------------------------------- direct audio addresses (AudioUrls)
calls, t = [], [0.0]
au = M.AudioUrls(lambda: "", lambda: "", lambda: tempfile.gettempdir(), run=lambda v: calls.append(v) or f"http://a/{v}",
                 clock=lambda: t[0], threaded=False)
done = []
au.prefetch("v1", done.append)
check(au.get("v1") == "http://a/v1" and done == ["v1"] and calls == ["v1"], "lookup: cached, callback told")
au.prefetch("v1", done.append)
check(calls == ["v1"], "a known address isn't looked up again")
t[0] = M.AudioUrls.TTL + 1
check(au.get("v1") is None, "addresses expire after TTL")
au2 = M.AudioUrls(lambda: "", lambda: "", lambda: "", run=lambda v: f"http://a/{v}", threaded=False)
au2._busy["v9"] = []                                  # a lookup already running
waited = []
au2.prefetch("v9", waited.append)
check(au2._busy["v9"] == [waited.append], "a second asker waits on the running lookup (not dropped)")
au2._busy.pop("v9")
au2.prefetch("v8")
au2.forget("v8")
check(au2.get("v8") is None, "forget drops an address (expired / failed)")
au3 = M.AudioUrls(lambda: "", lambda: "", lambda: "", run=lambda v: None, threaded=False)
au3.prefetch("v7", waited.append)
check(au3.get("v7") is None and "v7" not in au3._busy and waited == [], "a failed lookup: nothing cached, nobody told")

# the player uses a known address; the next song is queued again once its address arrives; jump
class FakeUrls:
    def __init__(self):
        self.known, self.cbs = {}, {}

    def get(self, v):
        return self.known.get(v)

    def prefetch(self, v, on_done=None):
        if on_done:
            self.cbs[v] = on_done

    def forget(self, v):
        self.known.pop(v, None)


fu = FakeUrls()
fu.known["v1"] = "http://direct/v1"
r = Rig()
r.p.urls = fu
songs = [song(1), song(2), song(3)]
r.p.play(songs, 0)
check(r.sent[0][1] == "http://direct/v1" and r.sent[-1][1] == "https://www.youtube.com/watch?v=v2",
      "known address used for the current song; the next one goes via the watch page for now")
fu.known["v2"] = "http://direct/v2"
fu.cbs["v2"]("v2")
check(r.sent[-2] == ["playlist-clear"] and r.sent[-1][1] == "http://direct/v2" and r.sent[-1][2] == "append",
      "address arrives: the next song is queued again with it")
r.p.jump(2)
check(r.p.state()["index"] == 2 and any(c[:1] == ["loadfile"] and c[2] == "replace" and "v3" in c[1] for c in r.sent),
      "jump: plays that queue position now")
r.ev(event="end-file", reason="error")
check("v3" not in fu.known, "a song that fails: its cached address is forgotten")

print("\nALL OK" if ok else "\nFAILED")
sys.exit(0 if ok else 1)

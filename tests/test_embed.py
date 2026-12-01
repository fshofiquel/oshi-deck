"""Checks the in-app video player's backend with FAKES: no WinForms, no window, no mpv, no network.
Rect conversion (dpr, rounding, clamping, unchanged -> no call), coalescing, fullscreen and back, the
one-embedded-session rule, the extra mpv args, the settings defaults, non-embedded launches unchanged.

Run:  python tests/test_embed.py      (~1 s)
"""
import os
import sys
import threading
import time

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "app"))
from core.playback import embed, player, streaming  # noqa: E402
from core.desktop import settings as settings_mod  # noqa: E402

ok = True


def check(cond, msg):
    global ok
    print(("ok   " if cond else "FAIL ") + msg)
    ok &= bool(cond)


class FakeHost:
    def __init__(self):
        self.calls, self.size, self.created, self.gate = [], (1000, 700), 0, None

    def invoke(self, form, fn):
        if self.gate:
            self.gate.wait(2)
        fn()

    def create(self, form):
        self.created += 1
        return object()

    def handle(self, panel):
        return 4242

    def client_size(self, form):
        return self.size

    def set_bounds(self, panel, x, y, w, h):
        self.calls.append(("bounds", x, y, w, h))

    def set_visible(self, panel, v):
        self.calls.append(("visible", bool(v)))


def make(iv=0):
    host = FakeHost()
    return embed.VideoPanel(lambda: object(), None, host=host, min_interval=iv), host


# ---- rect conversion
check(embed.css_to_device(10, 20, 640, 360, 1.25) == (13, 25, 800, 450), "dpr 1.25: 10,20,640,360 -> 13,25,800,450")
check(embed.css_to_device(10, 20, 640, 360, 1.5) == (15, 30, 960, 540), "dpr 1.5 scales")
check(embed.css_to_device(0.4, 0.4, 0.2, 0, 1) == (0, 0, 1, 1), "w / h are clamped to at least 1 px")
check(embed.css_to_device(1, 1, 10, 10, None) == (1, 1, 10, 10) and embed.css_to_device(1, 1, 10, 10, 0) == (1, 1, 10, 10),
      "a bad dpr counts as 1")

p, h = make()
check(p.show(10, 20, 640, 360, 1.25), "show returns True when something changed")
p.wait_idle()
check(h.calls == [("bounds", 13, 25, 800, 450), ("visible", True)], f"show -> bounds then visible: {h.calls}")
n = len(h.calls)
check(not p.show(10, 20, 640, 360, 1.25), "the same rect again -> ignored")
p.wait_idle()
check(len(h.calls) == n, "...and no window call")
p.show(10, 20, 640, 361, 1.25)
p.wait_idle()
check(h.calls[-2:] == [("bounds", 13, 25, 800, 451), ("visible", True)], "a changed rect -> applied")
check(h.created == 1, "the panel is created once")
p.hide()
p.wait_idle()
check(h.calls[-1] == ("visible", False), "hide hides")
check(not p.hide(), "hide twice -> nothing")
n = len(h.calls)
p.show(10, 20, 640, 361, 1.25)
p.wait_idle()
check(h.calls[n:] == [("bounds", 13, 25, 800, 451), ("visible", True)], "show after hide shows again")

# ---- coalescing: while the UI thread is busy, only the latest rect gets through
p, h = make()
p.show(0, 0, 100, 100, 1)
p.wait_idle()
h.calls.clear()
h.gate = threading.Event()
p.show(1, 1, 100, 100, 1)          # the worker takes this one and waits on the gate
for i in range(2, 50):
    p.show(i, i, 100, 100, 1)       # a burst (scroll)
h.gate.set()
p.wait_idle()
bounds = [c for c in h.calls if c[0] == "bounds"]
check(len(bounds) <= 2 and bounds[-1] == ("bounds", 49, 49, 100, 100),
      f"a burst of 49 rects -> {len(bounds)} window calls, the latest wins")
p, h = make(iv=0.02)
t = time.time()
for i in range(1, 7):
    p.show(i, 0, 50, 50, 1)
    p.wait_idle()
check(time.time() - t >= 0.08, "updates are spaced (rate limit)")

# ---- fullscreen and back
p, h = make()
p.show(10, 20, 640, 360, 1)
p.wait_idle()
h.calls.clear()
check(p.fullscreen(True), "fullscreen on")
p.wait_idle()
check(h.calls == [("bounds", 0, 0, 1000, 700), ("visible", True)], f"covers the whole client area: {h.calls}")
p.show(30, 40, 320, 180, 1)          # the page keeps sending its box: remembered, not applied
p.wait_idle()
check(("bounds", 30, 40, 320, 180) not in h.calls, "page rects don't leave fullscreen")
p.fullscreen(False)
p.wait_idle()
check(h.calls[-2:] == [("bounds", 30, 40, 320, 180), ("visible", True)], "fullscreen off -> the last page rect")
check(not p.fullscreen(False), "fullscreen off twice -> nothing")

# ---- hwnd / no window
p, h = make()
check(p.hwnd() == 4242 and p.hwnd() == 4242 and h.created == 1, "hwnd creates the panel once")
check(embed.VideoPanel(lambda: None, None, host=FakeHost()).hwnd() is None, "no window yet -> hwnd None")

# ---- mpv args
a = embed.mpv_args(777)
check(a[:7] == ["--wid=777", "--keep-open=yes", "--force-window=yes", "--no-border", "--osc=no", "--input-vo-keyboard=no", "--input-cursor=no"]
      and any(x.startswith("--script-opts-append=uosc-disable_elements=") and "timeline" in x and "controls" in x for x in a),
      f"mpv args (no mpv input: keys stay with the page; uosc's on-screen bar off): {a}")


# ---- sessions
class Settings:
    def __init__(self, **d):
        self.data = d

    def get(self, k, default=None):
        return self.data.get(k, default)

    def update(self, d):
        self.data.update(d)


class FakeProgress:
    def get(self, vid):
        return {}

    def set(self, *a, **k):
        pass


for cls in (player.VodSession, streaming.Session):       # no threads, no processes
    cls.start = lambda self: None
    cls.abort = lambda self: setattr(self, "_aborted", True)

events = []
mgr = streaming.StreamManager(Settings(quality="best"), events.append, lambda *a, **k: None, lambda s: None,
                              lambda: None, None, FakeProgress())
p, h = make()
mgr.panel = p


def vid(n):
    return {"key": f"youtube:{n}", "provider": "youtube", "status": "video", "video_id": n,
            "url": f"https://youtu.be/{n}", "channel": "c", "title": "t"}


live = {"key": "youtube:L", "provider": "youtube", "status": "live", "video_id": "L", "url": "https://youtu.be/L",
        "channel": "c", "title": "t"}

d1 = mgr.launch(vid("a"))
check(d1["embed"] is True, "YouTube video: embedded by default (video_in_app)")
check(mgr.sessions[d1["id"]].wid == 4242, "the session got the panel's handle")
d2 = mgr.launch(vid("b"))
check(d2["embed"] is True and d1["id"] not in mgr.sessions and d2["id"] in mgr.sessions, "a 2nd embedded session replaces the 1st")
check(sum(1 for s in mgr.sessions.values() if s.embed) == 1, "only one embedded session")
check(mgr.launch(vid("b"))["id"] == d2["id"], "the same video again reuses its session")

dc = mgr.launch(vid("c"), embed=False)
check(dc["embed"] is False and mgr.sessions[dc["id"]].wid is None, "embed=False: a normal window")
check(d2["id"] in mgr.sessions, "...and it doesn't close the embedded one")
dl = mgr.launch(live)
check(dl["embed"] is False and mgr.sessions[dl["id"]].extra_player_args is None, "live: not embedded by default (live_in_app off)")
mgr.settings.update({"live_in_app": True})
dl2 = mgr.launch(dict(live, key="youtube:L2"))
sl2 = mgr.sessions[dl2["id"]]
check(dl2["embed"] is True and "--wid=4242" in sl2.extra_player_args and "--osc=no" in sl2.extra_player_args,
      f"live with live_in_app: embedded via extra_player_args ({sl2.extra_player_args})")
check(d2["id"] not in mgr.sessions, "...and it replaced the embedded video")
cmd = streaming.build_command(Settings(player_args="--x"), "https://x", "best", sl2.extra_player_args, True)
check("--player-args" in cmd and "--wid=4242" in cmd[cmd.index("--player-args") + 1], "streamlink gets --wid inside --player-args")

dt = mgr.launch({"key": "twitch:x", "provider": "twitch", "status": "video", "url": "https://twitch.tv/videos/1", "channel": "x"})
check(dt["embed"] is False, "Twitch never embeds")
mgr.settings.update({"video_in_app": False})
check(mgr.launch(vid("d"))["embed"] is False, "video_in_app off -> separate window")
mgr.settings.update({"video_in_app": True})
mgr.panel = None
check(mgr.launch(vid("e"))["embed"] is False, "no panel -> falls back to a separate window")
mgr.panel = p

# hiding the panel
p.show(1, 1, 100, 100, 1)
p.wait_idle()
mgr.close(next(sid for sid, s in mgr.sessions.items() if s.embed))
p.wait_idle()
check(h.calls[-1] == ("visible", False), "closing the embedded session hides the panel")
d = mgr.launch(vid("f"))
p.show(1, 1, 100, 100, 1)
p.wait_idle()
mgr.sessions[d["id"]].state = "ended"
mgr.changed(mgr.sessions[d["id"]])
p.wait_idle()
check(h.calls[-1] == ("visible", False), "an ended embedded session hides the panel")
check(mgr.restart(d["id"])["embed"] is True, "restart keeps the session embedded")

# ---- the mpv command line of a VOD (Popen replaced: nothing starts)
seen = {}


def fake_popen(cmd, **k):
    seen["cmd"] = cmd
    raise OSError("stop")


real_popen, real_find = player.subprocess.Popen, player.find_mpv
player.subprocess.Popen, player.find_mpv = fake_popen, lambda s: "mpv.exe"
try:
    for emb in (True, False):
        v = player.VodSession(mgr, vid("z"), "best")
        v.embed, v.wid = emb, 99
        seen.clear()
        v._play()
        c = seen["cmd"]
        if emb:
            check(all(x in c for x in embed.mpv_args(99)) and "--force-window=immediate" in c,
                  "embedded VOD: the extra args are on the mpv command")
        else:
            check(not any(x.startswith("--wid") or x in ("--keep-open=yes", "--osc=no") for x in c),
                  "non-embedded VOD: command unchanged")
        check(any(x.startswith("--input-ipc-server=") for x in c), "IPC pipe stays (controls keep working)")
finally:
    player.subprocess.Popen, player.find_mpv = real_popen, real_find

# ---- settings defaults
dflt = settings_mod._defaults()
check(dflt.get("video_in_app") is True and dflt.get("live_in_app") is False, "settings defaults: video_in_app True, live_in_app False")

print("ALL OK" if ok else "SOME FAILED")
sys.exit(0 if ok else 1)

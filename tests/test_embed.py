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

    def enable_children(self, panel, focus=False):
        self.calls.append(("enable", bool(focus)))
        return 1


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
check(a[:6] == ["--wid=777", "--keep-open=yes", "--force-window=yes", "--no-border", "--osc=no", "--window-dragging=no"]
      and any(x.startswith("--script-opts-append=uosc-disable_elements=") and "timeline" in x and "controls" in x for x in a),
      f"mpv args (uosc's on-screen bar off): {a}")
check("--input-vo-keyboard=no" not in a and "--input-cursor=no" not in a, "mpv gets the mouse + keyboard (the overlay needs them)")
osc = [x for x in a if x.startswith("--script=")]
check(len(osc) == 1 and osc[0][9:] == embed.osc_dir().replace(chr(92), "/") and osc[0].endswith("mpv/oshi-osc"), f"--script points at app/mpv/oshi-osc: {osc}")
check(not any("sub-langs" in x for x in a), "live / plain embedded player: no subtitle options")
av = embed.mpv_args(777, vod=True)
check("--ytdl-raw-options-append=write-auto-subs=" in av and "--ytdl-raw-options-append=sub-langs=en.*,ja.*" in av, "embedded VOD: asks yt-dlp for en / ja subtitles")

# the real host's create(): System.Windows.Forms replaced by fakes
import types as _t  # noqa: E402
_made = {}


class _Panel:
    def __init__(self):
        _made["p"] = self
        self.Enabled = "untouched"

    def BringToFront(self):
        pass


class _Form:
    class Controls:
        @staticmethod
        def Add(x):
            pass


_swf = _t.ModuleType("System.Windows.Forms")
_swf.Panel = _Panel
_draw = _t.ModuleType("System.Drawing")
_draw.Color = _t.SimpleNamespace(Black=0)
_sysm = _t.ModuleType("System")
_names = ("System", "System.Windows", "System.Windows.Forms", "System.Drawing")
_saved = {k: sys.modules.get(k) for k in _names}
sys.modules.update({"System": _sysm, "System.Windows": _t.ModuleType("System.Windows"), "System.Windows.Forms": _swf, "System.Drawing": _draw})
try:
    embed._WinFormsHost().create(_Form())
    check(_made["p"].Enabled is True, "the panel is enabled (clicking the video gives mpv the keyboard)")
finally:
    for k, v in _saved.items():
        if v is None:
            sys.modules.pop(k, None)
        else:
            sys.modules[k] = v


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
mgr = streaming.StreamManager(Settings(quality="best", player_path="C:/fake/mpv.exe"), events.append, lambda *a, **k: None, lambda s: None,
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
mgr.settings.update({"live_in_app": False})
dl2 = mgr.launch(dict(live, key="youtube:L2"))
sl2 = mgr.sessions[dl2["id"]]
check(dl2["embed"] is True and "--wid=4242" in sl2.extra_player_args and "--osc=no" in sl2.extra_player_args
      and "--wid=" in sl2.extra_player_args,
      f"2.9.0: live embeds by default, even with live_in_app off ({sl2.extra_player_args})")
check(d2["id"] not in mgr.sessions, "...and it replaced the embedded video")
cmd = streaming.build_command(Settings(player_args="--x"), "https://x", "best", sl2.extra_player_args, True)
check("--player-args" in cmd and "--wid=4242" in cmd[cmd.index("--player-args") + 1], "streamlink gets --wid inside --player-args")

dt = mgr.launch({"key": "twitch:x", "provider": "twitch", "status": "live", "url": "https://twitch.tv/x", "channel": "x",
                 "handle": "x"})
check(dt["embed"] is True and "--wid=4242" in mgr.sessions[dt["id"]].extra_player_args, "Twitch live embeds (Streamlink + --wid)")
check(dl2["id"] not in mgr.sessions, "...replacing the embedded live stream")
mgr.settings.update({"video_in_app": False})
check(mgr.launch(vid("d"))["embed"] is True, "video_in_app off is ignored now: still in the app")
mgr.settings.update({"video_in_app": True})
dx = mgr.launch({"key": "x:1", "provider": "x", "status": "live", "url": "https://x.com/i/spaces/1", "channel": "s"})
check(dx["embed"] is False, "other platforms (X Spaces) keep their own window")
mgr.settings.update({"player_path": "C:/fake/vlc.exe"})
dv = mgr.launch(dict(live, key="youtube:L3"))
check(dv["embed"] is False and mgr.sessions[dv["id"]].extra_player_args is None, "live with a non-mpv player -> separate window")
check(mgr.launch(vid("g"))["embed"] is True, "...a video still embeds (VodSession always uses mpv)")
mgr.settings.update({"player_path": "C:/fake/mpv.exe"})
dcol = mgr.launch(dict(live, key="youtube:C1"), embed=False)
check(dcol["embed"] is False, "multi-stream (collab passes embed=False): separate window")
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
            check(all(x in c for x in embed.mpv_args(99, vod=True)) and "--force-window=immediate" in c,
                  "embedded VOD: the extra args are on the mpv command")
        else:
            check(not any(x.startswith("--wid") or x in ("--keep-open=yes", "--osc=no") for x in c),
                  "non-embedded VOD: command unchanged")
        check(any(x.startswith("--input-ipc-server=") for x in c), "IPC pipe stays (controls keep working)")
    v = player.VodSession(mgr, vid("z"), "best")
    v.start_muted = True
    v._play()
    check("--mute=yes" in seen["cmd"] and v._started_muted, "the pop-out switch: the new VOD player starts muted")
    v._play()
    check("--mute=yes" in seen["cmd"], "...also when it restarts before taking over (quality change)")
    v.start_muted = False                        # (the takeover turns it off)
    v._play()
    check("--mute=yes" not in seen["cmd"], "...not after the takeover")
finally:
    player.subprocess.Popen, player.find_mpv = real_popen, real_find

# ---- a stream YouTube is still processing (post_live): stopped with a clear message instead of ~80 s and a failure


class FakeProc:
    pid = 1

    def __init__(self):
        self.done = False

    def poll(self):
        return 0 if self.done else None


killed = []
real_run, real_ls, real_exe = player.subprocess.run, player.live_status, player.ytdlp_exe
player.subprocess.run = lambda cmd, **k: killed.append(cmd)
player.ytdlp_exe = lambda s, m=None: "yt-dlp.exe"
try:
    for status, want in (("post_live", True), ("was_live", False), (None, False)):
        player.live_status = lambda exe, url, timeout=40, _s=status: _s
        v = player.VodSession(mgr, vid("pl"), "best")
        v.state = "launching"
        killed.clear()
        got = v._check_processing(FakeProc(), "mpv.exe", wait=0)
        check(got is want and v._processing is want and bool(killed) is want, f"live_status {status}: player stopped = {want}")
    player.live_status = lambda *a, **k: "post_live"
    v = player.VodSession(mgr, vid("pl"), "best")
    v.state = "watching"
    check(v._check_processing(FakeProc(), "mpv.exe", wait=0) is False, "already playing: never checked / stopped")
    v.state = "launching"
    pr = FakeProc(); pr.done = True
    check(v._check_processing(pr, "mpv.exe", wait=0) is False, "mpv already gone: nothing")
    v._aborted = True
    check(v._check_processing(FakeProc(), "mpv.exe", wait=0) is False, "closed meanwhile: nothing")
finally:
    player.subprocess.run, player.live_status, player.ytdlp_exe = real_run, real_ls, real_exe
check(player.PROCESSING_AFTER >= 10, "the check only runs for a video that hasn't loaded after ~12 s (normal ones load sooner)")

# ---- the overlay's messages (mpv -> app) and setup (app -> script), with fakes
import json  # noqa: E402

sent, evs = [], []
streaming.send = lambda pipe, *cmd: sent.append((pipe,) + cmd) or True
mgr2 = streaming.StreamManager(Settings(quality="best", accent="red"), lambda d: None, lambda *a, **k: None, lambda s: None,
                               lambda: None, None, FakeProgress())
mgr2._async = lambda fn: fn()                       # inline instead of a thread
mgr2._claim_start = lambda fn: fn()
mgr2._sleep_claim = lambda sec: None
mgr2.emit = lambda name, data: evs.append((name, data))
p2, h2 = make()
mgr2.panel = p2
sv = mgr2.launch(vid("o"))
vs = mgr2.sessions[sv["id"]]
vs.stream = dict(vs.stream, channel="Chan", title="Title")
vs.quality = "720p"
calls = []
vs.change_quality = lambda q: calls.append(q)
sess_id = vs.id


def msg(*args):
    sent.clear()
    evs.clear()
    calls.clear()
    mgr2.player_message(vs, list(args))
    p2.wait_idle()


msg("oshideck", "fullscreen", "toggle")
check(p2.is_full() and evs == [("player-action", {"sid": sess_id, "action": "fullscreen", "on": True})], f"fullscreen toggle -> panel fullscreen + page event: {evs}")
check(sent and sent[0][1:4] == ("script-message-to", "oshi_osc", "oshi-osc-state") and json.loads(sent[0][4]) == {"fullscreen": True},
      f"...and the overlay's state follows: {sent}")
msg("oshideck", "fullscreen", "toggle")
check(not p2.is_full() and evs[0][1]["on"] is False, "toggle again -> back")
msg("oshideck", "fullscreen", "on")
check(p2.is_full() and evs[0][1]["on"] is True, "fullscreen on")
msg("oshideck", "fullscreen", "on")
check(p2.is_full() and evs[0][1]["on"] is True and not sent, "fullscreen on twice: nothing changes, no extra state")
msg("oshideck", "escape")
check(not p2.is_full() and evs == [("player-action", {"sid": sess_id, "action": "fullscreen", "on": False})], "escape leaves fullscreen")
msg("oshideck", "escape")
check(not evs and not sent, "escape outside fullscreen: nothing")
msg("oshideck", "fullscreen", "off")
check(not p2.is_full(), "fullscreen off")
msg("oshideck", "mini")
check(evs == [("player-action", {"sid": sess_id, "action": "mini"})], "mini -> event for the page (back to the previous page)")
p2.fullscreen(True)
msg("oshideck", "mini")
check(not p2.is_full() and evs[-1][1]["action"] == "mini" and evs[0][1] == {"sid": sess_id, "action": "fullscreen", "on": False}, "mini from fullscreen leaves fullscreen first")
msg("oshideck", "theater")
check(evs == [("player-action", {"sid": sess_id, "action": "theater"})], "theater -> event (the page toggles its layout)")
msg("oshideck", "next")
check(evs == [("player-action", {"sid": sess_id, "action": "next"})], "next -> event")
h2.calls.clear()
msg("oshideck", "focus")
check(h2.calls == [("enable", True)] and not evs, f"focus (video clicked) -> mpv's window enabled + keyboard focus: {h2.calls}")
h2.calls.clear()
sent.clear()
mgr2.player_ready(vs)
check(("enable", False) in h2.calls, f"file loaded -> mpv's window enabled (mouse), no focus grab: {h2.calls}")
p_none = embed.VideoPanel(lambda: None, None, host=FakeHost(), min_interval=0)
check(p_none.claim_input(True) == 0, "claim_input without a panel / window: nothing, no error")
# mpv's window not there yet -> retried, then logged
logged = []
mgr2.log = lambda *a: logged.append(a)
tries = []
real_claim = p2.claim_input
p2.claim_input = lambda focus=False: tries.append(focus) or (1 if len(tries) >= 3 else 0)
mgr2._claim_input(False)
check(tries == [False, False, False] and not logged, f"window found on the 3rd look -> 3 tries, no warning: {tries}")
tries.clear()
p2.claim_input = lambda focus=False: tries.append(focus) or 0
mgr2._claim_input(True)
check(len(tries) == streaming.CLAIM_TRIES and all(tries) and len(logged) == 1, f"never found -> {streaming.CLAIM_TRIES} tries + one warning: {logged}")
# requests while one runs are merged; a focus request wins
tries.clear()
started = []
mgr2._claim_start = lambda fn: started.append(fn)
p2.claim_input = lambda focus=False: tries.append(focus) or 1
mgr2._claim_input(False)
mgr2._claim_input(True)
mgr2._claim_input(False)
check(len(started) == 1, f"three quick requests -> one worker: {len(started)}")
started[0]()
check(tries == [True], f"...doing one pass, with the keyboard focus: {tries}")
mgr2._claim_input(False)
check(len(started) == 2, "after the worker finished, a new request starts a new one")
started[1]()
mgr2._claim_start = lambda fn: fn()
p2.claim_input = real_claim
msg("oshideck", "quality", "1080p60")
check(calls == ["1080p60"] and not evs, "quality -> change_quality")
msg("oshideck", "quality", "720p")
check(not calls, "the current quality again -> nothing")
msg("oshideck", "quality", "bogus")
check(not calls, "an unknown quality id is ignored")
msg("other", "mini")
msg("oshideck")
mgr2.player_message(vs, None)
check(not evs and not calls, "foreign / short / broken messages are ignored")
other_sess = player.VodSession(mgr2, vid("zz"), "best")
other_sess.embed = True
mgr2.player_message(other_sess, ["oshideck", "mini"])
check(not evs, "a message from a session that is no longer registered is ignored")

# setup JSON
sent.clear()
mgr2.player_ready(vs)
st = sent[0]
setup = json.loads(st[4])
check(st[1:4] == ("script-message-to", "oshi_osc", "oshi-osc-setup") and st[0] == vs.ipc_pipe, f"setup goes to oshi_osc over the session's pipe: {st[:4]}")
check(setup["title"] == "Chan - Title" and setup["quality"] == "720p" and setup["accent"] == "#ff0033"
      and setup["theater"] is False and setup["fullscreen"] is False and setup["has_next"] is False, f"setup values: {setup}")
check(setup["qualities"][0] == {"id": "best", "label": "Best"} and {"id": "1080p60", "label": "1080p60"} in setup["qualities"]
      and len(setup["qualities"]) == len(streaming.QUALITIES), "setup lists the app's qualities")
mgr2.settings.update({"accent": "purple"})
sent.clear()
mgr2.set_theater(True)
check(vs.theater is True and json.loads(sent[0][4]) == {"theater": True} and sent[0][3] == "oshi-osc-state", "the page's theater -> sess.theater + state message")
sent.clear()
mgr2.player_ready(vs)
setup = json.loads(sent[0][4])
check(setup["accent"] == "#6441a5" and setup["theater"] is True, "purple accent; theater remembered in the next setup")
sent.clear()
mgr2.set_theater(True)
check(not sent, "theater unchanged -> no message")
mgr2.close(vs.id)
sent.clear()
mgr2.player_ready(vs)
check(not sent, "no setup for a closed session")

# the observer hands file-loaded / client-message events on
from core.playback import controls  # noqa: E402
got = []
data = (b'{"event":"file-loaded"}\n{"event":"client-message","args":["oshideck","mini",""]}\n'
        b'{"event":"property-change","name":"pause","data":true}\n')


class _Pipe:
    def __init__(self):
        self.n = 0

    def write(self, b):
        pass

    def read(self, n):
        self.n += 1
        return data if self.n == 1 else b""

    def close(self):
        pass


props = []
controls.PlayerObserver("x", props.append, opener=lambda p: _Pipe(), on_event=got.append).run()
check([e["event"] for e in got] == ["file-loaded", "client-message"] and got[1]["args"][1] == "mini" and props == [{"paused": True}],
      f"PlayerObserver reports file-loaded / client-message to on_event: {got}")

# ---- settings defaults
dflt = settings_mod._defaults()
check(dflt.get("video_in_app") is True and dflt.get("live_in_app") is False, "settings defaults: video_in_app True, live_in_app False")

# review fixes: the overlay sender keeps order; a quality double click restarts once
m2 = streaming.StreamManager(Settings(quality="best"), lambda *a: None, lambda *a, **k: None, lambda s: None,
                             lambda: None, None, None)
order, done = [], threading.Event()
for i in range(20):
    m2._queue_send(lambda i=i: order.append(i))
m2._queue_send(done.set)
check(done.wait(3) and order == list(range(20)), "overlay sends run one after another, in the order asked")


class QSess:
    embed, quality, id = True, "best", "q1"

    def __init__(self):
        self.calls = []

    def change_quality(self, q):
        time.sleep(0.2)
        self.calls.append(q)


qs = QSess()
m3 = streaming.StreamManager(Settings(quality="best"), lambda *a: None, lambda *a, **k: None, lambda s: None,
                             lambda: None, None, None)
m3.sessions[qs.id] = qs
m3.player_message(qs, ["oshideck", "quality", "720p60"])
m3.player_message(qs, ["oshideck", "quality", "720p60"])        # double click while the first restart runs
fin = threading.Event()
m3._queue_send(fin.set)
check(fin.wait(3) and qs.calls == ["720p60"], f"a quality double click restarts once ({qs.calls})")

# ---- 2.10.1 / 2.10.2: pop out = the normal mpv window. No gap: the new player starts muted BESIDE the old one and takes
# over once it plays (videos at the old one's second, the sound moves over), then the old one closes.
FORM = object()
pevs, cmds = [], []
mgr4 = streaming.StreamManager(Settings(quality="best", player_path="C:/fake/mpv.exe"), lambda d: None,
                               lambda *a, **k: None, lambda s: None, lambda: None, None, FakeProgress())
mgr4._async = lambda fn: fn()
mgr4._claim_start = lambda fn: None
mgr4.emit = lambda name, data: pevs.append((name, data))
mgr4.player_command = lambda sid, *c: cmds.append((sid,) + c) or True
p4 = embed.VideoPanel(lambda: FORM, None, host=FakeHost(), min_interval=0, settings=Settings())
mgr4.panel = p4
check(mgr4.pop_to_window() is None, "pop out with nothing playing in the app: nothing")
check(not hasattr(p4, "popout") and not hasattr(embed, "popout_bounds"), "2.9.0's pop-out box is gone")
s4 = mgr4.sessions[mgr4.launch(vid("p"), "720p")["id"]]
s4.state, s4.pos, s4.volume, s4.controls = "watching", 125.0, 60, True
p4.show(0, 0, 320, 180)
p4.wait_idle()
mgr4.set_fullscreen(True)
pevs.clear()
mgr4.player_message(s4, ["oshideck", "popout"])
w4 = [x for x in mgr4.sessions.values() if x is not s4]
w4 = w4[0] if w4 else None
check(s4.id in mgr4.sessions and w4 and not w4.embed and w4.stream["key"] == "youtube:p" and len(mgr4.sessions) == 2,
      "overlay Pop out: the in-app video keeps playing while the same video starts in the mpv window")
check(w4.quality == s4.quality and w4.start_at == 125.0 and w4.skip_choose and w4.start_muted and w4.open_chat is False,
      f"...same quality, from the same second, no quality question, muted, no chat window ({w4.quality}, {w4.start_at})")
check(pevs and pevs[-1][1] == {"sid": s4.id, "action": "reopening", "to": w4.id, "embed": False}, f"...the page is told it's on its way: {pevs[-1:]}")
check(("player-action", {"sid": s4.id, "action": "fullscreen", "on": False}) in pevs and not p4.is_full(), "...the overlay's Pop out leaves fullscreen at once")
check(mgr4.pop_to_window(s4.id) is None and len(mgr4.sessions) == 2, "a double click while switching: no 3rd player")
w4.state = "watching"
mgr4.changed(w4)
check(s4.id in mgr4.sessions, "the window says 'watching' but mpv has no position yet: the old one still plays")
pevs.clear()
s4.pos = 131.0                                   # the old one went on meanwhile
w4.pos = 125.5
mgr4.player_changed(w4)
check(s4.id not in mgr4.sessions and w4.id in mgr4.sessions and len(mgr4.sessions) == 1, "the window plays -> it takes over, the in-app one closes")
check((w4.id, "seek", 131.0, "absolute") in cmds and (w4.id, "set_property", "volume", 60) in cmds
      and (w4.id, "set_property", "mute", False) in cmds, f"...at the old one's second, its volume, sound on: {cmds}")
check(not p4.is_full() and not p4._visible, "...fullscreen left + the panel hidden")
acts = [e[1]["action"] for e in pevs if e[0] == "player-action"]
check(acts == ["reopened"] and pevs[-1][1]["session"]["id"] == w4.id, f"...the page follows: {acts}")
check(getattr(w4, "_takeover", None) is None, "...done once")
cmds.clear(); pevs.clear()
mgr4.player_changed(w4)
check(cmds == [] and pevs == [], "later updates don't take over again")
check(mgr4.pop_to_window(w4.id) is None, "pop out a window session again: nothing")
# back into the app
w4.pos, w4.muted = 200.0, True
back = mgr4.pop_to_app(w4.id)
e5 = mgr4.sessions.get(back["id"]) if back else None
check(e5 is not None and e5.embed and e5.start_at == 200.0 and w4.id in mgr4.sessions and e5.skip_choose,
      "Play here instead: starts in the app at the window's second, the window plays on meanwhile")
e5.state, e5.pos = "watching", 200.2
mgr4.player_changed(e5)
check(w4.id not in mgr4.sessions and (e5.id, "set_property", "mute", True) in cmds, "...takes over (the mute the window had stays)")
check(mgr4.pop_to_app(e5.id) is None and mgr4.pop_to_app("nope") is None, "Play here for an in-app / unknown session: nothing")
check("popped" not in mgr4._osc_payload(e5), "the overlay isn't told about a pop-out state any more")
# the new player fails: the old one plays on, the page is told
pevs.clear()
e5.state, e5.pos = "watching", 10.0
nw = mgr4.sessions[mgr4.pop_to_window(e5.id)["id"]]
nw.state, nw.error = "error", {"kind": "player", "message": "mpv exited"}
mgr4.changed(nw)
check(e5.id in mgr4.sessions and nw.id not in mgr4.sessions and getattr(e5, "_reopening", None) is None,
      "the window failed: it's removed, the in-app video plays on")
check(pevs[-1] == ("player-action", {"sid": e5.id, "action": "reopen-failed", "to": nw.id, "message": "mpv exited"}), f"...the page is told: {pevs[-1]}")
# timed out
nw2 = mgr4.sessions[mgr4.pop_to_window(e5.id)["id"]]
mgr4._takeover_timeout(nw2.id)
check(nw2.id not in mgr4.sessions and e5.id in mgr4.sessions and pevs[-1][1]["action"] == "reopen-failed", "a window that never plays: given up")
# the new one is closed some other way before it took over: the page is told, the old one can switch again later
pevs.clear()
nw4 = mgr4.sessions[mgr4.pop_to_window(e5.id)["id"]]
mgr4.close(nw4.id)
check(pevs[-1][1]["action"] == "reopen-failed" and getattr(e5, "_reopening", None) is None, f"the new player closed early: reopen-failed, old free again: {pevs[-1]}")
# a pop out clicked on the switch's new player: no 2nd switch
nw5 = mgr4.sessions[mgr4.pop_to_window(e5.id)["id"]]
check(mgr4.pop_to_app(nw5.id) is None and len(mgr4.sessions) == 2, "the switch's new player can't start another switch")
check(mgr4.embedded() is e5, "the strip / taskbar keep the player you hear (not the silent new one)")
# the takeover was claimed but the old one gets stopped before it runs: no ghost adopted
queued = []
mgr4._async = queued.append
nw5.state, nw5.pos = "watching", 1.0
mgr4.player_changed(nw5)
pevs.clear()
mgr4.close(e5.id)
for job in queued:
    job()
mgr4._async = lambda fn: fn()
check(not mgr4.sessions and not any(e[1].get("action") == "reopened" for e in pevs), f"stopped right as it took over: nothing adopted: {pevs}")
# stopped while switching: the new one goes too (no window turning up after you pressed stop)
e5 = mgr4.sessions[mgr4.launch(vid("p2"), "720p")["id"]]
e5.state, e5.pos = "watching", 10.0
nw3 = mgr4.sessions[mgr4.pop_to_window(e5.id)["id"]]
pevs.clear()
mgr4.close(e5.id)
check(nw3.id not in mgr4.sessions and not mgr4.sessions and not any(e[1].get("action") == "reopen-failed" for e in pevs),
      "stopped while switching: the new player is closed too (no failure message - you stopped it)")
# a paused video stays paused in the new player; restart while switching drops the switch
e5 = mgr4.sessions[mgr4.launch(vid("p3"), "720p")["id"]]
e5.state, e5.pos, e5.paused = "watching", 10.0, True
nw6 = mgr4.sessions[mgr4.pop_to_window(e5.id)["id"]]
cmds.clear()
nw6.state, nw6.pos = "watching", 10.0
mgr4.player_changed(nw6)
check((nw6.id, "set_property", "pause", True) in cmds and not nw6.start_muted, f"paused before -> paused after; later restarts have sound: {cmds}")
mgr4.close(nw6.id)
e5 = mgr4.sessions[mgr4.launch(vid("p4"), "720p")["id"]]
e5.state, e5.pos = "watching", 10.0
nw7 = mgr4.sessions[mgr4.pop_to_window(e5.id)["id"]]
r8 = mgr4.restart(e5.id)
check(nw7.id not in mgr4.sessions and list(mgr4.sessions) == [r8["id"]], "restart while switching: the switch is dropped")
mgr4.close(r8["id"])
# a live stream: the window gets Streamlink with the normal player (no --wid), quality kept, not asked again, muted
l6 = mgr4.sessions[mgr4.launch(dict(live, key="youtube:L6"), "480p")["id"]]
check(l6.embed and "--wid" in (l6.extra_player_args or ""), "live stream: in the app (--wid)")
lw = mgr4.sessions[mgr4.pop_to_window(l6.id)["id"]]
check(not lw.embed and "--wid" not in (lw.extra_player_args or "") and lw.quality == l6.quality and lw.skip_choose and lw.start_muted,
      f"...popped out: the normal player, same quality, no question, muted ({lw.quality}, {lw.extra_player_args})")
check(lw.open_chat is False, "...no extra chat window next to mpv (the watch page keeps showing the chat)")
lw.state, lw.pos = "watching", 3.0
mgr4.player_changed(lw)
check(l6.id not in mgr4.sessions and not any(c[1] == "seek" for c in cmds if c[0] == lw.id), "live: takes over, no seek (it's at the live edge)")
# the closed session's late "ended" (after its "removed") isn't sent: the page would list it again as a ghost
sent = []
mgr4._on_change = sent.append
l6.state = "ended"
mgr4.changed(l6)
mgr4.player_changed(l6)
check(sent == [], f"a closed session's late updates aren't sent: {sent}")
mgr4._on_change = lambda d: None
# restarts (Try again / Replay / the quality menu's restart) never ask for the quality again
r7 = mgr4.restart(lw.id)
r7s = mgr4.sessions[r7["id"]]
check(r7s.skip_choose and r7s.quality == lw.quality and not r7s.embed, "restart: same quality, not asked again, still in the window")
mgr4.close(r7s.id)
check(mgr4.can_embed(vid("z")) and mgr4.can_embed(live), "can play in the app: videos; live with mpv as the player")
mgr4.settings.data["player_path"] = "C:/x/vlc.exe"
check(mgr4.can_embed(vid("z")) and not mgr4.can_embed(live), "...live with another player: no")
mgr4.settings.data["player_path"] = "C:/fake/mpv.exe"
del mgr4.player_command                          # the real one again for the tests below

# ---- the taskbar hook / actions
seen_states = []
mgr4.on_player = seen_states.append
s6 = mgr4.sessions[mgr4.launch(vid("r"))["id"]]
s6.state, s6.ipc = "watching", True
mgr4.changed(s6)
check(seen_states[-1] == {"sid": s6.id, "paused": False, "vod": True}, f"player state -> taskbar: {seen_states[-1:]}")
n = len(seen_states)
mgr4.player_changed(s6)
check(len(seen_states) == n, "unchanged state: not sent again")
s6.paused = True
mgr4.player_changed(s6)
check(seen_states[-1]["paused"] is True, "pause -> the taskbar's icon follows")
sent.clear()
check(mgr4.taskbar_action("playpause") and sent[-1][1:] == ("cycle", "pause"), f"play-pause -> cycle pause: {sent[-1:]}")
mgr4.taskbar_action("back")
mgr4.taskbar_action("forward")
check([c[1:] for c in sent[-2:]] == [("seek", -10, "relative"), ("seek", 10, "relative")], f"back / forward -> seek -10 / +10: {sent[-2:]}")
mgr4.close(s6.id)
check(seen_states[-1] is None and mgr4.taskbar_action("playpause") is False, "nothing in the app -> buttons hidden, clicks do nothing")
sl = mgr4.sessions[mgr4.launch(live)["id"]]
sl.state, sl.ipc = "watching", True
mgr4.changed(sl)
sent.clear()
check(seen_states[-1]["vod"] is False and mgr4.taskbar_action("back") is False and not sent, "live: no seeking from the taskbar")
_real_mc = embed.media_controls_ok
embed.media_controls_ok = lambda p: p == "new-mpv"
check("--media-controls=yes" in embed.mpv_args(1, mpv_path="new-mpv"), "embedded mpv 0.38+ registers with Windows' media controls")
check("--media-controls=yes" not in embed.mpv_args(1, mpv_path="old-mpv") and "--media-controls=yes" not in embed.mpv_args(1),
      "an older / unknown mpv doesn't get the flag (it would refuse to start)")
embed.media_controls_ok = _real_mc
check(embed.media_controls_ok(None) is False and embed.media_controls_ok("C:/no-such-folder/mpv.exe") is False, "version check: no mpv -> no flag")

# ---- chat iframe URLs
cu = embed.chat_embed_url
check(cu(live, "127.0.0.1") == "https://www.youtube.com/live_chat?v=L&dark_theme=1&embed_domain=127.0.0.1", "YouTube live chat")
check(cu(vid("abc"), "127.0.0.1:8123") == "https://www.youtube.com/live_chat_replay?v=abc&dark_theme=1&embed_domain=127.0.0.1", "VOD: chat replay, port dropped")
check(cu({"provider": "youtube", "status": "upcoming", "url": "https://www.youtube.com/watch?v=dQw4w9WgXcQ"}, "localhost")
      == "https://www.youtube.com/live_chat?v=dQw4w9WgXcQ&dark_theme=1&embed_domain=localhost", "id from the URL (waiting room chat)")
check(cu({"provider": "twitch", "status": "live", "handle": "SomeOne"}, "http://127.0.0.1:9000/index.html")
      == "https://www.twitch.tv/embed/someone/chat?parent=127.0.0.1&darkpopout", "Twitch: login from the handle, host from a URL")
check(cu({"provider": "twitch", "status": "live", "url": "https://www.twitch.tv/abc_1"}, "127.0.0.1")
      == "https://www.twitch.tv/embed/abc_1/chat?parent=127.0.0.1&darkpopout", "Twitch: login from the URL")
check(cu({"provider": "twitch", "status": "video", "handle": "x"}, "h") is None, "Twitch VOD: no chat")
check(cu({"provider": "youtube", "status": "live", "url": "https://www.youtube.com/@x/live"}, "h") is None, "no video id: no chat")
check(cu({"provider": "x", "status": "live"}, "h") is None and cu(None, "h") is None, "other platforms / nothing: no chat")
check(cu({"provider": "youtube", "video_id": "a&b=c"}, "h") is None, "a strange id isn't put into the URL")
check(cu(live, "").endswith("embed_domain=127.0.0.1") and cu(live, "[::1]:80").endswith("embed_domain=%3A%3A1"), "empty host -> 127.0.0.1; IPv6 port stripped, host escaped")

print("ALL OK" if ok else "SOME FAILED")
sys.exit(0 if ok else 1)

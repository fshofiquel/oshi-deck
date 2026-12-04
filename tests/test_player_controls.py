"""Checks the bottom bar's player controls (core/playback/controls.py + the session / API wiring) with a FAKE
mpv IPC: no real mpv, no real pipe, no streamlink. The IPC argument is added for mpv players only (and merged
with collab's), the API methods send the right mpv commands, observed properties become light session updates
(position at most once a second), and the observer stops with its session.

Run:  python tests/test_player_controls.py      (~1 s)
"""
import os
import queue
import subprocess
import sys
import threading
import time

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "app"))
from api.streams import StreamsApi  # noqa: E402
from core.playback import controls, streaming  # noqa: E402

ok = True


def check(cond, msg):
    global ok
    print(("ok   " if cond else "FAIL ") + msg)
    ok &= bool(cond)


class Settings:
    def __init__(self, **d):
        self.data = d

    def get(self, k, default=None):
        return self.data.get(k, default)


class FakePipe:
    """What open(pipe, "r+b") gives: write() records commands, read() blocks until push() / close()."""

    def __init__(self):
        self.q, self.written, self.closed = queue.Queue(), b"", False

    def write(self, data):
        self.written += data

    def read(self, n):
        return self.q.get()

    def push(self, name, data):
        import json
        self.q.put(json.dumps({"event": "property-change", "name": name, "data": data}).encode() + b"\n")

    def close(self):
        self.closed = True
        self.q.put(b"")


class Manager:
    def __init__(self, settings):
        self.settings, self.updates, self.sessions = settings, [], {}

    def log(self, *a):
        pass

    def changed(self, s):
        pass

    def player_changed(self, s):
        self.updates.append({k: getattr(s, k) for k in controls.PATCH_KEYS})

    player_command = streaming.StreamManager.player_command


def wait_for(cond, secs=3):
    end = time.time() + secs
    while time.time() < end and not cond():
        time.sleep(0.01)
    return cond()


# ---- which players get the IPC pipe
check(controls.is_mpv_path(r"C:\tools\mpv\mpv.exe") and controls.is_mpv_path("mpv.com"), "mpv.exe / mpv.com are mpv")
check(not controls.is_mpv_path(r"C:\VLC\vlc.exe") and not controls.is_mpv_path(""), "vlc / nothing are not")
check(controls.with_ipc_arg("", "ytslgui-a") == "--input-ipc-server=ytslgui-a", "no other arguments: just the IPC flag")
col = "--input-ipc-server=ytslgui-a --mute=yes"
check(controls.with_ipc_arg(col, "ytslgui-a") == col, "collab's own IPC flag is kept, not doubled")
check(controls.with_ipc_arg("--mute=yes", "x") == "--mute=yes --input-ipc-server=x", "other collab arguments are merged")


def spawn_cmd(player, extra=None, player_args="", muted=False):
    """The streamlink command a session builds (Popen is faked to fail right after)."""
    cmds = []

    def fake_popen(cmd, **kw):
        cmds.append(cmd)
        raise OSError("fake")
    st = Settings(streamlink_path=os.path.abspath(__file__), player_path=player, player_args=player_args)
    sess = streaming.Session(Manager(st), {"url": "https://example.com/x", "key": "k"}, "best")
    sess.extra_player_args = extra
    sess.start_muted = muted
    real = streaming.subprocess.Popen
    streaming.subprocess.Popen = fake_popen
    try:
        sess._spawn("https://example.com/x")
    finally:
        streaming.subprocess.Popen = real
    return sess, cmds[0] if cmds else []


def player_args(cmd):
    return cmd[cmd.index("--player-args") + 1] if "--player-args" in cmd else ""


sess, cmd = spawn_cmd(r"C:\mpv\mpv.exe")
check(sess.ipc and player_args(cmd).count(f"--input-ipc-server={sess.ipc_name}") == 1, "mpv player: the IPC server arg is added")
sess, cmd = spawn_cmd(r"C:\mpv\mpv.exe", player_args="--window-minimized=yes --volume=50")
check("--window-minimized=yes" in player_args(cmd) and "--volume=50" in player_args(cmd), "a plain stream keeps the user's own player args")
sess, cmd = spawn_cmd(r"C:\mpv\mpv.exe", extra=f"--input-ipc-server=ytslgui-zz --mute=yes", player_args="--window-minimized=yes")
check(player_args(cmd).count("--input-ipc-server") == 1 and "--mute=yes" in player_args(cmd) and "--window-minimized" not in player_args(cmd),
      "collab args: IPC not duplicated, mute kept, minimized stripped (as before)")
sess, cmd = spawn_cmd(r"C:\mpv\mpv.exe", muted=True, player_args="--volume=50")
check("--mute=yes" in player_args(cmd) and "--volume=50" in player_args(cmd) and sess._started_muted and sess.start_muted,
      "the pop-out switch: the new live player starts muted (the user's args kept)")
sess, cmd = spawn_cmd(r"C:\VLC\vlc.exe", muted=True)
check("--mute=yes" not in " ".join(cmd), "...not with another player (it couldn't be unmuted over the pipe)")
sess, cmd = spawn_cmd(r"C:\VLC\vlc.exe")
check(not sess.ipc and "--input-ipc-server" not in " ".join(cmd), "another player: no IPC argument, no controls")

# ---- API methods -> mpv commands
sent = []
streaming.send = lambda pipe, *c: (sent.append((pipe, c)) or True)
mgr = Manager(Settings())
live = streaming.Session(mgr, {"url": "u", "key": "a"}, "best")
live.ipc = True
vod = streaming.Session(mgr, {"url": "u", "key": "b"}, "best")
vod.ipc, vod.vod = True, True
plain = streaming.Session(mgr, {"url": "u", "key": "c"}, "best")
mgr.sessions = {s.id: s for s in (live, vod, plain)}


class App:
    streams = mgr


api = StreamsApi()
api._app = App()
check(api.player_pause(live.id, True) and sent[-1] == (live.ipc_pipe, ("set_property", "pause", True)), "player_pause -> set_property pause")
api.player_mute(live.id, False)
check(sent[-1][1] == ("set_property", "mute", False), "player_mute -> set_property mute")
api.player_volume(live.id, 500)
check(sent[-1][1] == ("set_property", "volume", 130), "player_volume is capped at 130")
api.player_volume(live.id, -3)
check(sent[-1][1] == ("set_property", "volume", 0), "player_volume has a floor of 0")
check(api.player_seek(vod.id, 90) and sent[-1][1] == ("seek", 90.0, "absolute"), "player_seek (VOD) -> absolute seek")
n = len(sent)
check(api.player_seek(live.id, 5) is False and len(sent) == n, "no seeking in a live stream")
check(api.player_pause(plain.id, True) is False and api.player_volume("nope", 5) is False and api.player_volume(live.id, "x") is False and len(sent) == n,
      "no pipe / unknown session / junk value: False, nothing sent")
streaming.send = lambda pipe, *c: False        # mpv doesn't answer
check(api.player_pause(live.id, True) is False, "a dead pipe: False")
check(live.ipc_pipe.startswith("\\\\.\\pipe\\ytslgui-"), "pipe name follows the collab pattern")

# ---- the observer: properties -> session updates, position throttled, stops with the session
clock = [100.0]
pipe = FakePipe()
s2 = streaming.Session(mgr, {"url": "u", "key": "d"}, "best")
s2.ipc = True
obs = controls.PlayerObserver("fake", lambda p: s2._on_props(p), opener=lambda p: pipe, clock=lambda: clock[0])
mgr.updates.clear()
obs.start()
check(wait_for(lambda: b"observe_property" in pipe.written) and all(n.encode() in pipe.written for n in ("time-pos", "pause", "volume", "mute")),
      "the observer asks mpv for pause / volume / mute / time-pos / duration")
pipe.push("pause", True)
pipe.push("volume", 70.0)
check(wait_for(lambda: s2.paused is True and s2.volume == 70), "pause + volume changes reach the session")
check(s2.controls and mgr.updates and mgr.updates[-1]["paused"] is True, "...as a light player update (controls on)")
pipe.push("time-pos", 10.5)
check(wait_for(lambda: s2.pos == 10.5), "first position passes")
n = len(mgr.updates)
clock[0] += 0.3
pipe.push("time-pos", 10.8)
pipe.push("pause", False)                       # flush marker: processed after the dropped position
check(wait_for(lambda: s2.paused is False) and s2.pos == 10.5, "a position 0.3 s later is dropped (at most 1 per second)")
clock[0] += 1.2
pipe.push("time-pos", 12.0)
check(wait_for(lambda: s2.pos == 12.0), "a position 1.2 s later passes")
pipe.push("duration", 3600)
pipe.push("mute", True)
check(wait_for(lambda: s2.muted is True) and s2.duration is None, "live: a duration is ignored (only VODs have a length)")
s3 = streaming.Session(mgr, {"url": "u", "key": "e"}, "best")
s3.vod = True
controls.apply_props(s3, {"duration": 3600})
check(s3.duration == 3600.0, "VOD: the duration is kept")
s2._observer = obs
s2._stop_observer()                              # stop() only sets the flag (closing a pipe mid-read can hang on Windows)
before = len(mgr.updates)
pipe.push("pause", True)
time.sleep(0.1)
check(len(mgr.updates) == before and s2._observer is None, "no updates after stopping")
pipe.q.put(b"")                                  # the player quits (abort kills it first): EOF ends the read
check(wait_for(lambda: pipe.closed) and wait_for(lambda: not obs._thread.is_alive()),
      "the observer's thread ends and closes its own pipe once the player is gone")

# never connects (player gone before the pipe exists): the thread gives up, no hang
obs2 = controls.PlayerObserver("fake", lambda p: None, opener=lambda p: (_ for _ in ()).throw(OSError()), sleep=lambda s: None, tries=3)
t = obs2.start()._thread
t.join(2)
check(not t.is_alive(), "no pipe ever: the observer gives up")

# manager message shape
got = []
m = streaming.StreamManager(Settings(), got.append, lambda *a: None, None, None, None, None)
m.sessions[s2.id] = s2          # only a listed session's updates are sent (a closed one's late ones aren't)
m.player_changed(s2)
check(got and got[0]["id"] == s2.id and "patch" in got[0] and "log" not in got[0]["patch"], "player_changed sends a slim patch (no log)")
check({"ipc", "controls", "paused", "pos", "duration"} <= set(s2.to_dict()), "session dicts carry ipc / controls / paused / pos / duration")

# only mpv itself counts as mpv; plain streams get the pipe only when their player args are known for sure
check(controls.is_mpv_path(r'C:\mpv\mpv.exe') and not controls.is_mpv_path(r'C:\x\mpvnet.exe'), 'mpv.exe yes, mpvnet.exe no')
import tempfile as _tf
_appdata = _tf.mkdtemp()
_old_appdata = os.environ.get('APPDATA')
os.environ['APPDATA'] = _appdata                 # never the real Streamlink config
try:
    class _S(dict):
        def get(self, k, d=None): return dict.get(self, k, d)
    check(controls.plain_ipc_ok(_S()), 'no config, no args: ok')
    check(not controls.plain_ipc_ok(_S(player_args='--input-ipc-server=mine')), 'your own IPC pipe in the args: respected (no controls)')
    os.makedirs(os.path.join(_appdata, 'streamlink'))
    with open(os.path.join(_appdata, 'streamlink', 'config'), 'w') as _f:
        _f.write('player-args=--title "{title}"' + chr(10))
    check(not controls.plain_ipc_ok(_S()), 'a config with templates / quotes: left to Streamlink (no controls)')
    with open(os.path.join(_appdata, 'streamlink', 'config'), 'w') as _f:
        _f.write('player-args=--no-border' + chr(10))
    check(controls.plain_ipc_ok(_S()), 'one simple config line: ok')
finally:
    if _old_appdata is None: os.environ.pop('APPDATA', None)
    else: os.environ['APPDATA'] = _old_appdata
    import shutil as _sh; _sh.rmtree(_appdata, ignore_errors=True)

print("ALL OK" if ok else "SOME FAILED")
sys.exit(0 if ok else 1)

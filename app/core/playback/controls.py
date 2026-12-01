"""Player controls for the bottom "Now playing" bar: mpv's JSON IPC pipe, one observer per session.

Every session whose player is mpv gets --input-ipc-server=ytslgui-<id> (VODs always; live streams via
Streamlink's player args, merged with collab's own). The observer follows pause / volume / mute /
time-pos / duration and reports changes through a callback; the API sends commands with mpv_command.
"""
import json
import os
import re
import threading
import time

IPC_FLAG = "--input-ipc-server"
POS_INTERVAL = 1.0           # time-pos reaches the UI at most once a second
_PROPS = (("time-pos", 1), ("duration", 2), ("pause", 3), ("volume", 4), ("mute", 5))
_KEYS = {"time-pos": "pos", "duration": "duration", "pause": "paused", "volume": "volume", "mute": "muted"}
PATCH_KEYS = ("paused", "volume", "muted", "pos", "duration", "controls")


def is_mpv_path(path):
    """mpv itself only (not e.g. mpv.net / a wrapper - they may not accept --input-ipc-server)."""
    return os.path.basename(str(path or "").strip().strip('"')).lower() in ("mpv.exe", "mpv.com", "mpv")


def plain_ipc_ok(settings):
    """May a plain (non-multi-stream) stream get the IPC pipe? Adding it makes the app pass --player-args itself, so
    the user's player args must be known for sure: Settings > Player args, or ONE simple "player-args" line in
    Streamlink's config (several lines / {} templates / quotes are left to Streamlink - no controls then). A user's
    own --input-ipc-server is respected (no controls either)."""
    own = (settings.get("player_args") or "").strip()
    if own:
        return IPC_FLAG not in own
    cfg = os.path.join(os.environ.get("APPDATA", ""), "streamlink", "config")
    try:
        with open(cfg, "r", encoding="utf-8", errors="replace") as f:
            lines = [ln.split("=", 1)[1].strip() for ln in f if ln.strip().startswith("player-args") and "=" in ln]
    except OSError:
        return True                          # no config: nothing to lose
    if not lines:
        return True
    return len(lines) == 1 and not any(ch in lines[0] for ch in "{}\"'") and IPC_FLAG not in lines[0]


def configured_player(settings):
    """The player Streamlink will start: Settings > Player, else "player=" in streamlink's config."""
    p = settings.get("player_path")
    if p:
        return p
    cfg = os.path.join(os.environ.get("APPDATA", ""), "streamlink", "config")
    try:
        with open(cfg, "r", encoding="utf-8", errors="replace") as f:
            for line in f:
                m = re.match(r"\s*player\s*=\s*\"?([^\"\r\n]+?)\"?\s*$", line)
                if m:
                    return m.group(1)
    except OSError:
        pass
    return ""


def player_is_mpv(settings):
    return is_mpv_path(configured_player(settings))


def with_ipc_arg(extra, ipc_name):
    """Add --input-ipc-server to the player arguments unless they already carry one (collab's)."""
    extra = extra or ""
    if IPC_FLAG in extra:
        return extra
    return f"{extra} {IPC_FLAG}={ipc_name}".strip()


def send(pipe, *command):
    from core.playback.collab import mpv_command
    return bool(mpv_command(pipe, *command))


class PlayerObserver:
    """Reads mpv's IPC events and calls on_props({"pos"|"duration"|"paused"|"volume"|"muted": value}).
    The callback runs on the observer thread, never under a lock of ours.
    on_event(event dict) gets the "file-loaded" and "client-message" events (the in-app overlay's messages)."""

    def __init__(self, pipe, on_props, opener=None, clock=time.monotonic, sleep=time.sleep, tries=150, on_event=None):
        self.pipe, self.on_props, self.on_event = pipe, on_props, on_event
        self._open = opener or (lambda p: open(p, "r+b", buffering=0))
        self._clock, self._sleep, self._tries = clock, sleep, tries
        self._stop = threading.Event()
        self._f = None
        self._thread = None
        self._last_pos = None

    def start(self):
        self._thread = threading.Thread(target=self.run, name="player-observer", daemon=True)
        self._thread.start()
        return self

    def stop(self):
        # only the flag: closing the pipe from another thread while run() is blocked reading it can hang on
        # Windows (until mpv writes again - a paused mpv never does). The read ends when mpv quits (EOF).
        self._stop.set()

    def run(self):
        try:
            self._run()
        finally:                              # the reading thread closes its own pipe (see stop)
            f, self._f = self._f, None
            if f:
                try:
                    f.close()
                except (OSError, ValueError):
                    pass

    def _run(self):
        f = None
        for _ in range(self._tries):
            if self._stop.is_set():
                return
            try:
                f = self._open(self.pipe)
                break
            except OSError:
                self._sleep(0.2)
        if f is None:
            return
        self._f = f
        try:
            f.write("".join(json.dumps({"command": ["observe_property", i, n]}) + "\n" for n, i in _PROPS).encode())
        except (OSError, ValueError):
            return
        buf = b""
        while not self._stop.is_set():
            try:
                chunk = f.read(4096)
            except (OSError, ValueError):
                break
            if not chunk:
                break
            buf += chunk
            lines = buf.split(b"\n")
            buf = lines.pop()
            changes = {}
            for line in lines:
                try:
                    ev = json.loads(line)
                except ValueError:
                    continue
                if self.on_event and ev.get("event") in ("file-loaded", "client-message") and not self._stop.is_set():
                    try:
                        self.on_event(ev)
                    except Exception:
                        pass
                key = _KEYS.get(ev.get("name")) if ev.get("event") == "property-change" else None
                if key and ev.get("data") is not None:
                    changes[key] = ev["data"]
            self._report(changes)
        self.stop()

    def _report(self, changes):
        if "pos" in changes:
            now = self._clock()
            if self._last_pos is not None and now - self._last_pos < POS_INTERVAL:
                del changes["pos"]
            else:
                self._last_pos = now
        if changes and not self._stop.is_set():       # stopped: nothing more reaches the session
            try:
                self.on_props(changes)
            except Exception:
                pass


def apply_props(sess, props):
    """Copy observed values onto the session; True when something changed."""
    changed = False
    for key, val in props.items():
        if key == "pos":
            val = float(val)
        elif key == "duration":
            if not getattr(sess, "vod", False) or not val:
                continue                       # only VODs have a length to show
            val = float(val)
        elif key in ("paused", "muted"):
            val = bool(val)
        elif key == "volume":
            val = int(round(float(val)))
        if getattr(sess, key, None) != val:
            setattr(sess, key, val)
            changed = True
    if not sess.controls:
        sess.controls = changed = True
    return changed

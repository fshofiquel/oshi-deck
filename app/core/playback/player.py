"""Playing regular videos and past streams (VODs) in mpv - streamlink can only do live streams.

mpv opens the YouTube URL through its ytdl hook with your yt-dlp.exe and a throwaway copy of the
account cookies (members-only works), resumes at the last position, and reports the position over
its IPC pipe. Positions are saved locally (data/progress.json) and reported to YouTube's
watch-time statistics so your YouTube history / red progress bar follow along.
"""
import json
import os
import random
import re
import shutil
import string
import subprocess
import threading
import time
import uuid

from core.common.store import read_json, write_json
from core.desktop.settings import DATA_DIR, TMP_DIR

CREATE_NO_WINDOW = 0x08000000
PROGRESS_FILE = os.path.join(DATA_DIR, "progress.json")
# a stream that just ended and YouTube is still processing ("post_live", manifestless): mpv's ytdl hook chews ~80 s on
# its thousands of pieces and fails. A video that hasn't loaded after this long gets one quick yt-dlp look.
PROCESSING_AFTER = 12
PROCESSING_MSG = ("YouTube is still processing this stream (it ended a short while ago), so it can't be played yet - "
                  "usually it's ready within a few hours. Open it on YouTube meanwhile.")


def ytdlp_exe(settings, mpv=None):
    """The yt-dlp the player uses: Settings > yt-dlp, else the one next to mpv, else on PATH; None if there's none."""
    p = settings.get("ytdlp_path")
    if p and os.path.isfile(p):
        return p
    if mpv:
        near = os.path.join(os.path.dirname(mpv), "yt-dlp.exe")
        if os.path.isfile(near):
            return near
    return shutil.which("yt-dlp")


def live_status(ytdlp, url, timeout=40):
    """yt-dlp's live_status of a video ("post_live", "was_live", "not_live", ...) or None when it can't tell."""
    try:
        r = subprocess.run([ytdlp, "--no-update", "--no-warnings", "--skip-download", "--no-playlist",
                            "--print", "live_status", url], capture_output=True, timeout=timeout,
                           stdin=subprocess.DEVNULL, creationflags=CREATE_NO_WINDOW)
    except (OSError, subprocess.SubprocessError):
        return None
    out = r.stdout.decode("utf-8", "replace").strip().splitlines()
    return out[-1].strip() if out else None

def vod_format(quality):
    """Quality preset / stream name ("1080p", "720p60", "best", ...) -> yt-dlp format selector."""
    from core.playback.streaming import normalize_quality
    q = normalize_quality(quality)
    if q == "best":
        return "bv*+ba/b"
    if q == "worst":
        return "wv*+wa/w"
    if q == "audio":
        return "ba/b"
    m = re.match(r"(\d+)p(\d+)?", q)
    if m:
        h, fps = m.group(1), 60 if int(m.group(2) or 30) > 30 else 30
        return (f"bv*[height<={h}][fps<={fps}]+ba/bv*[height<={h}]+ba/b[height<={h}]/bv*+ba/b")
    return "bv*+ba/b"


class Progress:
    def __init__(self):
        self._lock = threading.Lock()
        self.data = read_json(PROGRESS_FILE, {})        # video id -> {pos, duration, updated, ...}

    def get(self, vid):
        with self._lock:
            return dict(self.data.get(vid) or {})

    def set(self, vid, **info):
        with self._lock:
            cur = self.data.get(vid) or {}
            cur.update(info, updated=int(time.time()))
            self.data[vid] = cur
            write_json(PROGRESS_FILE, self.data)

    def percentages(self):
        with self._lock:
            return {vid: round(100 * p["pos"] / p["duration"]) for vid, p in self.data.items()
                    if p.get("duration") and p.get("pos")}

    def recent(self, n=60):
        with self._lock:
            items = sorted(self.data.items(), key=lambda kv: -kv[1].get("updated", 0))[:n]
        return [dict(v, video_id=k) for k, v in items]


def find_mpv(settings):
    p = settings.get("mpv_path")
    if p and os.path.isfile(p):
        return p
    # same player as streamlink: read "player=" from streamlink's config
    cfg = os.path.join(os.environ.get("APPDATA", ""), "streamlink", "config")
    try:
        with open(cfg, "r", encoding="utf-8", errors="replace") as f:
            for line in f:
                m = re.match(r"\s*player\s*=\s*\"?([^\"\r\n]+?)\"?\s*$", line)
                if m and os.path.isfile(m.group(1)):
                    return m.group(1)
    except OSError:
        pass
    return shutil.which("mpv") or ""


class WatchTime:
    """Reports playback progress to YouTube (the same statistics pings youtube.com's player sends)."""

    def __init__(self, innertube, video_id, log):
        self.it = innertube
        self.vid = video_id
        self.log = log
        self.cpn = "".join(random.choice(string.ascii_letters + string.digits + "-_") for _ in range(16))
        self.playback_url = self.watchtime_url = None
        self.last = 0.0
        self.t0 = time.time()
        self.ok = False

    def start(self, pos, length):
        try:
            if not self.it.signed_in_cookies():
                return
            pr = self.it.call("player", {"videoId": self.vid})
            pt = pr.get("playbackTracking") or {}
            self.playback_url = (pt.get("videostatsPlaybackUrl") or {}).get("baseUrl")
            self.watchtime_url = (pt.get("videostatsWatchtimeUrl") or {}).get("baseUrl")
            if self.playback_url:
                self._get(self.playback_url, {"ver": 2, "cpn": self.cpn, "cmt": f"{pos:.3f}",
                                              "len": f"{length:.3f}" if length else None})
                self.ok = True
            self.last = pos
        except Exception as e:
            self.log("player", "warning", f"YouTube progress sync unavailable: {e}")

    def report(self, pos, length, state="playing"):
        if not self.watchtime_url or pos is None:
            return
        try:
            rt = time.time() - self.t0
            self._get(self.watchtime_url, {"ver": 2, "cpn": self.cpn, "cmt": f"{pos:.3f}",
                                           "st": f"{self.last:.3f}", "et": f"{pos:.3f}",
                                           "len": f"{length:.3f}" if length else None, "state": state,
                                           "rt": f"{rt:.3f}", "rtn": f"{rt:.3f}", "final": 1 if state == "paused" else None})
            self.last = pos
        except Exception as e:
            self.log("player", "warning", f"YouTube progress report failed: {e}")

    def _get(self, base, params):
        jar = self.it.signed_in_cookies()
        sess = self.it._session()
        q = {k: v for k, v in params.items() if v is not None}
        r = sess.get(base, params=q, cookies=jar, timeout=10)
        r.raise_for_status()


class VodSession:
    """Same interface/states as streaming.Session so the dialog + Watching page handle both."""

    def __init__(self, manager, stream, quality, start_at=None):
        self.manager = manager
        self.id = uuid.uuid4().hex[:10]
        self.stream = dict(stream)
        self.quality = quality
        self.state = "preparing"
        self.error = None
        self.warning = False
        self.log = []
        self.started = int(time.time())
        self._proc = None
        self._aborted = False
        self._restart_quality = None
        self.start_at = start_at
        self.pos = None
        self.duration = None
        self.paused = False
        self.volume = 100
        self.muted = False
        self.vod = True
        self.ipc = True
        self.controls = False
        self.embed = False             # plays inside the app's video page (panel handle in wid)
        self.wid = None
        self.start_muted = False       # the pop-out switch: silent until it takes over
        self._started_muted = False
        self._processing = False       # YouTube is still processing it (post_live): the player was stopped

    @property
    def ipc_name(self):
        return f"ytslgui-{self.id}"

    @property
    def ipc_pipe(self):
        return rf"\\.\pipe\{self.ipc_name}"

    def to_dict(self):
        return {"id": self.id, "stream": self.stream, "quality": self.quality, "state": self.state,
                "error": self.error, "warning": self.warning, "log": self.log[-300:], "started": self.started,
                "vod": True, "pos": self.pos, "duration": self.duration, "available": [], "playing": None,
                "paused": self.paused, "volume": self.volume, "muted": self.muted, "ipc": True, "controls": self.controls,
                "embed": bool(self.embed)}

    def _log(self, line, level="info"):
        line = (line or "").rstrip()
        if not line:
            return
        self.log.append({"t": int(time.time()), "level": level, "line": line})
        self.manager.log("mpv", level, f"[{self.stream.get('channel', '')}] {line}")
        self.manager.changed(self)

    def _set(self, state, error=None):
        self.state = state
        if error:
            self.error = error
        self.manager.changed(self)

    def start(self):
        threading.Thread(target=self._run, name=f"vod-{self.id}", daemon=True).start()

    def player_pid(self):
        """mpv's process id (for docking the chat), or None."""
        proc = self._proc
        return proc.pid if proc and proc.poll() is None else None

    def abort(self):
        self._aborted = True
        if self._proc and self._proc.poll() is None:
            subprocess.run(["taskkill", "/PID", str(self._proc.pid), "/T", "/F"],
                           stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, creationflags=CREATE_NO_WINDOW)

    def change_quality(self, quality):
        self.quality = quality
        if self._proc and self._proc.poll() is None:
            self._restart_quality = quality
            self.start_at = self.pos
            subprocess.run(["taskkill", "/PID", str(self._proc.pid), "/T", "/F"],
                           stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, creationflags=CREATE_NO_WINDOW)
        self.manager.changed(self)

    def _run(self):
        while True:
            self._restart_quality = None
            self._play()
            if self._restart_quality and not self._aborted:
                continue
            break

    def _play(self):
        s = self.manager.settings
        mpv = find_mpv(s)
        if not mpv:
            self._set("error", {"kind": "player", "message": "mpv was not found. Set it in Settings > Player."})
            return
        ytdlp = s.get("ytdlp_path")
        vid = self.stream["video_id"]
        prog = self.manager.progress.get(vid)
        start = self.start_at
        if start is None and prog.get("pos") and prog.get("duration") and prog["pos"] < prog["duration"] * 0.95:
            start = max(0, prog["pos"] - 3)
        self.start_at = None
        pipe = self.ipc_pipe
        title = " - ".join(x for x in (self.stream.get("channel"), self.stream.get("title")) if x)
        cmd = [mpv, self.stream["url"], "--force-window=immediate", f"--input-ipc-server={pipe}",
               f"--ytdl-format={vod_format(self.quality)}"]
        if self.embed and self.wid:
            from core.playback.embed import mpv_args
            cmd += mpv_args(self.wid, vod=True, mpv_path=mpv)
        if title:
            cmd.append(f"--force-media-title={title}")
        if start:
            cmd.append(f"--start={int(start)}")
        if self.start_muted:                   # the pop-out switch: silent until it takes over (also after a restart)
            cmd.append("--mute=yes")
            self._started_muted = True
        if ytdlp and os.path.isfile(ytdlp):
            cmd.append(f"--script-opts-append=ytdl_hook-ytdl_path={ytdlp}")
        tmp_cookies = None
        cookies = self.manager.cookies_path()
        if cookies and os.path.isfile(cookies):
            tmp_cookies = os.path.join(TMP_DIR, f"mpv-cookies-{self.id}.txt")
            shutil.copyfile(cookies, tmp_cookies)
            cmd.append(f"--ytdl-raw-options-append=cookies={tmp_cookies}")
        if s.get("mark_watched", True):
            cmd.append("--ytdl-raw-options-append=mark-watched=")
        shown = [c if not c.startswith("--ytdl-raw-options-append=cookies") else "--ytdl-raw-options-append=cookies=<copy>" for c in cmd]
        self._log("$ " + subprocess.list2cmdline(shown), "debug")
        if start:
            self._log(f"Resuming at {int(start) // 60}:{int(start) % 60:02d}")
        self._set("launching")
        try:
            self._proc = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                                          stdin=subprocess.DEVNULL, creationflags=CREATE_NO_WINDOW)
        except OSError as e:
            self._set("error", {"kind": "player", "message": str(e)})
            return
        threading.Thread(target=self._read_output, daemon=True).start()
        threading.Thread(target=self._check_processing, args=(self._proc, mpv), daemon=True).start()
        sync = WatchTime(self.manager.innertube, vid, self.manager.log)
        self._ipc(pipe, sync)
        self._proc.wait()
        if tmp_cookies:
            try:
                os.remove(tmp_cookies)
            except OSError:
                pass
        if self.pos is not None:
            self.manager.progress.set(vid, pos=self.pos, duration=self.duration, title=self.stream.get("title"),
                                      channel=self.stream.get("channel"), channel_id=self.stream.get("channel_id"))
            sync.report(self.pos, self.duration, "paused")
        if self._restart_quality and not self._aborted:
            return
        if self._processing and not self._aborted:
            self._set("error", {"kind": "processing", "message": PROCESSING_MSG})
            return
        if self.state == "watching" or self._aborted:
            self._set("ended")
        else:
            errs = [l["line"] for l in self.log if l["level"] == "error"]
            self._set("error", {"kind": "player", "message": errs[-1] if errs else "mpv exited before playback started."})

    def _check_processing(self, proc, mpv, wait=None):
        """Still not loaded after PROCESSING_AFTER s: is it a stream YouTube is still processing? Then stop mpv (it would
        only fail after ~80 s) - _play turns that into a clear message. Normal videos load before this ever runs."""
        deadline = time.time() + (PROCESSING_AFTER if wait is None else wait)
        while time.time() < deadline:
            if proc.poll() is not None or self.state != "launching" or self._aborted:
                return False
            time.sleep(0.25)
        if self.state != "launching" or self._aborted:
            return False
        exe = ytdlp_exe(self.manager.settings, mpv)
        if not exe or live_status(exe, self.stream.get("url") or "") != "post_live":
            return False
        if self.state != "launching" or self._aborted or proc.poll() is not None:
            return False
        self._log("YouTube is still processing this stream (post_live) - stopping the player", "warning")
        self._processing = True
        subprocess.run(["taskkill", "/PID", str(proc.pid), "/T", "/F"],
                       stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, creationflags=CREATE_NO_WINDOW)
        return True

    def _read_output(self):
        for raw in iter(self._proc.stdout.readline, b""):
            line = raw.decode("utf-8", "replace").rstrip()
            # skip mpv's per-frame status line ("AV: 00:01:45 / 00:03:17 ...")
            if line and not line.lstrip("\r\x1b[K ").startswith(("AV:", "A:", "V:", "(Paused)", "(Buffering)")):
                low = line.lower()
                self._log(line, "error" if ("error" in low or "failed" in low) else "info")

    def _ipc(self, pipe, sync):
        """Connect to mpv's JSON IPC and follow time-pos/duration."""
        f = None
        for _ in range(150):
            if self._proc.poll() is not None:
                return
            try:
                f = open(pipe, "r+b", buffering=0)
                break
            except OSError:
                time.sleep(0.2)
        if not f:
            return
        f.write(b'{"command":["observe_property",1,"time-pos"]}\n{"command":["observe_property",2,"duration"]}\n'
                b'{"command":["observe_property",3,"pause"]}\n{"command":["observe_property",4,"volume"]}\n'
                b'{"command":["observe_property",5,"mute"]}\n')
        last_save = last_report = last_push = time.time()
        paused = False
        buf = b""
        while True:
            try:
                chunk = f.read(4096)
            except OSError:
                break
            if not chunk:
                break
            buf += chunk
            while b"\n" in buf:
                line, buf = buf.split(b"\n", 1)
                try:
                    ev = json.loads(line)
                except ValueError:
                    continue
                if ev.get("event") == "file-loaded" or (ev.get("event") == "property-change" and ev.get("name") == "time-pos"
                                                        and ev.get("data") is not None and self.state == "launching"):
                    if self.state == "launching":
                        self._set("watching")
                        sync.start(self.pos or 0, self.duration)
                if self.embed and ev.get("event") == "file-loaded":
                    self.manager.player_ready(self)              # the overlay gets its setup (title, qualities, ...)
                elif self.embed and ev.get("event") == "client-message":
                    self.manager.player_message(self, ev.get("args"))
                if ev.get("event") == "property-change":
                    name, data = ev.get("name"), ev.get("data")
                    if name == "time-pos" and data is not None:
                        self.pos = float(data)
                    elif name == "duration" and data:
                        self.duration = float(data)
                    elif name == "volume" and data is not None:
                        self.volume = int(round(float(data)))
                        self.controls = True
                        self.manager.player_changed(self)
                    elif name == "mute" and data is not None:
                        self.muted = bool(data)
                        self.manager.player_changed(self)
                    elif name == "pause":
                        paused = bool(data)
                        self.paused = paused
                        self.controls = True
                        self.manager.player_changed(self)
                        if paused and self.pos is not None:
                            sync.report(self.pos, self.duration, "paused")
            now = time.time()
            if self.pos is not None and now - last_push >= 1:
                last_push = now
                self.manager.player_changed(self)             # position for the bar's seek bar, 1x per second
            if self.pos is not None and now - last_save > 10:
                last_save = now
                self.manager.progress.set(self.stream["video_id"], pos=self.pos, duration=self.duration,
                                          title=self.stream.get("title"), channel=self.stream.get("channel"),
                                          channel_id=self.stream.get("channel_id"))
                self.manager.changed(self)
            if self.pos is not None and not paused and now - last_report > 20:
                last_report = now
                sync.report(self.pos, self.duration, "playing")
        try:
            f.close()
        except OSError:
            pass

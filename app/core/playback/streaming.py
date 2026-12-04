"""Launching streams - same approach as Streamlink Twitch GUI.

YouTube streams first go through the yt-dlp handover (cookies -> direct
HLS URL, needed for members-only streams), shown as the "Preparing" state. Then:

    streamlink [custom params] [--player X] [--player-args Y] [--player-fifo | --player-continuous-http |
               --player-passthrough hls] [--player-no-close] [--hls-live-edge N --stream-segment-threads N]
               --retry-open N --retry-streams N [--stream-sorting-excludes EXPR] <url> <quality>

Your streamlink config file is still read by streamlink (player, cache args, title, ...).
The launch dialog switches to "watching" once streamlink prints "Starting player: ...",
exactly like Twitch GUI does.
"""
import ctypes
import json
import os
import re
import shlex
from ctypes import wintypes
import shutil
import subprocess
import threading
import time
import uuid

from core.desktop.settings import TMP_DIR
from core.playback.controls import (PATCH_KEYS, PlayerObserver, apply_props, configured_player, plain_ipc_ok,
                                     player_is_mpv, send, with_ipc_arg)

CREATE_NO_WINDOW = 0x08000000
_PRINT_FIELDS = ("%(.{id,title,channel,channel_id,uploader_id,live_status,manifest_url,"
                 "concurrent_view_count,release_timestamp})j")

# Quality presets by resolution. "best" below a cap uses Streamlink's --stream-sorting-excludes
# (the same mechanism Twitch GUI uses), so a stream without e.g. 1080p plays the next lower one.
QUALITIES = [
    {"id": "best", "label": "Best", "quality": "best", "exclude": ""},
    {"id": "2160p60", "label": "4K60 (2160p60)", "quality": "best", "exclude": ">2160p60"},
    {"id": "2160p", "label": "4K (2160p)", "quality": "best", "exclude": ">2160p30"},
    {"id": "1440p60", "label": "1440p60", "quality": "best", "exclude": ">1440p60"},
    {"id": "1440p", "label": "1440p", "quality": "best", "exclude": ">1440p30"},
    {"id": "1080p60", "label": "1080p60", "quality": "best", "exclude": ">1080p60"},
    {"id": "1080p", "label": "1080p", "quality": "best", "exclude": ">1080p30"},
    {"id": "720p60", "label": "720p60", "quality": "best", "exclude": ">720p60"},
    {"id": "720p", "label": "720p", "quality": "best", "exclude": ">720p30"},
    {"id": "480p", "label": "480p", "quality": "best", "exclude": ">480p30"},
    {"id": "360p", "label": "360p", "quality": "best", "exclude": ">360p30"},
    {"id": "worst", "label": "Worst", "quality": "worst", "exclude": ""},
    {"id": "audio", "label": "Audio only", "quality": "audio_only,audio,worst", "exclude": ""},
]
QUALITY_BY_ID = {q["id"]: q for q in QUALITIES}
# settings from before the switch to resolutions
LEGACY_QUALITY = {"source": "best", "high": "720p", "medium": "480p", "low": "360p"}
OSC_SCRIPT = "oshi_osc"                  # the in-app overlay's script name in mpv (folder oshi-osc)
OSC_ACCENT, OSC_ACCENT_RED = "#6441a5", "#ff0033"
SEEK_STEP = 10                         # taskbar previous / next: seconds back / forward (VODs)
CLAIM_TRIES, CLAIM_RETRY = 10, 0.2       # mpv's embedded window not there yet: look again for ~2 s
_RE_AVAILABLE = re.compile(r"^Available streams: (.+)$")
_RE_OPENING = re.compile(r"^Opening stream: (\S+)")


def normalize_quality(q):
    return LEGACY_QUALITY.get(q, q) or "best"

_RE_PREFIX = re.compile(r"^\[[^\]]+\]\[[^\]]+\]\s+")
_RE_PLAYER_STARTED = re.compile(r"^Starting player: \S+")


def _env():
    env = dict(os.environ)
    env["PYTHONIOENCODING"] = "utf-8"
    env["PYTHONUTF8"] = "1"
    return env


class _ProcessEntry(ctypes.Structure):
    _fields_ = [("dwSize", wintypes.DWORD), ("cntUsage", wintypes.DWORD), ("th32ProcessID", wintypes.DWORD),
                ("th32DefaultHeapID", ctypes.c_size_t), ("th32ModuleID", wintypes.DWORD),
                ("cntThreads", wintypes.DWORD), ("th32ParentProcessID", wintypes.DWORD),
                ("pcPriClassBase", ctypes.c_long), ("dwFlags", wintypes.DWORD), ("szExeFile", ctypes.c_wchar * 260)]


def _descendants(pid):
    """All child/grandchild processes of pid -> [(pid, exe name lowercase)] (Toolhelp32 snapshot)."""
    k = ctypes.windll.kernel32
    k.CreateToolhelp32Snapshot.restype = wintypes.HANDLE
    k.Process32FirstW.argtypes = (wintypes.HANDLE, ctypes.POINTER(_ProcessEntry))
    k.Process32NextW.argtypes = (wintypes.HANDLE, ctypes.POINTER(_ProcessEntry))
    snap = k.CreateToolhelp32Snapshot(0x2, 0)          # TH32CS_SNAPPROCESS
    if not snap or snap == wintypes.HANDLE(-1).value:
        return []
    procs = []
    try:
        e = _ProcessEntry()
        e.dwSize = ctypes.sizeof(_ProcessEntry)
        ok = k.Process32FirstW(snap, ctypes.byref(e))
        while ok:
            procs.append((e.th32ProcessID, e.th32ParentProcessID, e.szExeFile.lower()))
            ok = k.Process32NextW(snap, ctypes.byref(e))
    finally:
        k.CloseHandle(snap)
    found, frontier = {}, {pid}
    while frontier:
        nxt = {p for p, parent, _ in procs if parent in frontier and p not in found and p != pid}
        for p, parent, name in procs:
            if p in nxt:
                found[p] = name
        frontier = nxt
    return list(found.items())


# processes streamlink itself runs (its Python, ffmpeg for muxing); anything else is the player
_HELPERS = {"python.exe", "pythonw.exe", "streamlink.exe", "ffmpeg.exe", "conhost.exe"}


def _kill_tree(proc):
    if proc and proc.poll() is None:
        subprocess.run(["taskkill", "/PID", str(proc.pid), "/T", "/F"],
                       stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, creationflags=CREATE_NO_WINDOW)


def config_player_args():
    """player-args from streamlink's own config file (so extra args can be added, not replace them)."""
    cfg = os.path.join(os.environ.get("APPDATA", ""), "streamlink", "config")
    try:
        with open(cfg, "r", encoding="utf-8", errors="replace") as f:
            for line in f:
                m = re.match(r"\s*player-args\s*=\s*(.*?)\s*$", line)
                if m:
                    return m.group(1)
    except OSError:
        pass
    return ""


def build_command(settings, url, quality_id, extra_player_args=None, strip_minimized=True):
    """extra_player_args: added to the player arguments (collab: mute / IPC / not minimized)."""
    s = settings.data
    cmd = [s.get("streamlink_path") or "streamlink"]
    if s.get("advanced") and s.get("custom_params", "").strip():
        cmd += shlex.split(s["custom_params"], posix=False)
    if s.get("player_path"):
        cmd += ["--player", s["player_path"]]
    if extra_player_args:
        base = s.get("player_args") or config_player_args()
        if strip_minimized:
            base = re.sub(r"\s*--window-minimized(=\S+)?", "", base)      # collab windows must be visible
        cmd += ["--player-args", f"{base} {extra_player_args}".strip()]
    elif s.get("player_args"):
        cmd += ["--player-args", s["player_args"]]
    pin = s.get("player_input", "stdin")
    if pin == "fifo":
        cmd += ["--player-fifo"]
    elif pin == "http":
        cmd += ["--player-continuous-http"]
    elif pin == "passthrough":
        cmd += ["--player-passthrough", "hls"]
    if s.get("player_no_close"):
        cmd += ["--player-no-close"]
    if s.get("advanced"):
        cmd += ["--hls-live-edge", str(s.get("hls_live_edge", 3)),
                "--stream-segment-threads", str(s.get("stream_segment_threads", 1))]
    cmd += ["--retry-open", str(s.get("retry_open", 1)), "--retry-streams", str(s.get("retry_streams", 1))]

    quality_id = normalize_quality(quality_id)
    preset = QUALITY_BY_ID.get(quality_id)
    if preset:
        quality, exclude = preset["quality"], preset["exclude"]
    elif re.fullmatch(r"\d+p\d*", quality_id or ""):
        # an exact stream name from the stream's own list (e.g. "720p60"): that one, or the next lower
        quality, exclude = "best", f">{quality_id}"
    else:
        quality, exclude = f"{quality_id},best", ""
    if exclude:
        cmd += ["--stream-sorting-excludes", exclude]
    cmd += [url, quality]
    return cmd


class Session:
    def __init__(self, manager, stream, quality):
        self.manager = manager
        self.id = uuid.uuid4().hex[:10]
        self.stream = dict(stream)
        self.quality = normalize_quality(quality)
        self.available = []           # stream names streamlink reported, e.g. ["144p", ..., "1080p60"]
        self.playing = None           # the one streamlink opened
        self.state = "preparing"      # preparing | launching | watching | ended | error
        self.error = None             # {kind, message}
        self.warning = False
        self.log = []
        self.started = int(time.time())
        self._proc = None
        self._aborted = False
        self._restart_quality = None
        self._choice = threading.Event()
        self._chosen = None
        self._player_closed = False
        self.open_chat = None          # launch dialog's "Open chat" choice (None = the setting)
        self._chat_opened = False
        self.extra_player_args = None  # collab: mute / mpv control pipe / not minimized
        self.skip_choose = False       # collab: quality was picked in the collab dialog
        self.collab = None             # collab group id
        self.chat_docked = None        # collab: chat docked (True), separate window (False)
        self.muted = False             # collab: sound off
        self.volume = 100              # collab: player volume
        self.vod = False
        self.pos = None                # player controls (mpv IPC): position, length (VODs), pause
        self.duration = None
        self.paused = False
        self.controls = False          # True once mpv's IPC answered: the bar shows the controls
        self.ipc = False               # this session's player was started with an IPC pipe
        self.embed = False             # plays inside the app's video page (extra_player_args has --wid)
        self._observer = None

    @property
    def ipc_name(self):
        # a plain name: mpv adds the \\.\pipe\ prefix itself, and backslashes wouldn't survive
        # streamlink's splitting of the player arguments
        return f"ytslgui-{self.id}"

    @property
    def ipc_pipe(self):
        return rf"\\.\pipe\{self.ipc_name}"

    def to_dict(self):
        return {"id": self.id, "stream": self.stream, "quality": self.quality, "state": self.state,
                "error": self.error, "warning": self.warning, "log": self.log[-300:], "started": self.started,
                "available": self.available, "playing": self.playing, "collab": self.collab,
                "muted": self.muted, "volume": self.volume, "ipc": self.ipc, "controls": self.controls,
                "paused": self.paused, "pos": self.pos, "duration": self.duration, "embed": bool(self.embed)}

    def _log(self, line, level="info"):
        line = line.rstrip()
        if not line:
            return
        self.log.append({"t": int(time.time()), "level": level, "line": line})
        self.manager.log("streamlink", level, f"[{self.stream.get('channel', '')}] {line}")
        m = _RE_AVAILABLE.match(line)
        if m:
            names = [re.sub(r"\s*\(.*\)$", "", n.strip()) for n in m.group(1).split(",")]
            self.available = [n for n in names if n and n not in ("best", "worst")]
        m = _RE_OPENING.match(line)
        if m:
            self.playing = m.group(1)
        self.manager.changed(self)

    def _set(self, state, error=None):
        self.state = state
        if error:
            self.error = error
        self.manager.changed(self)

    def start(self):
        threading.Thread(target=self._run, name=f"stream-{self.id}", daemon=True).start()

    def abort(self):
        self._aborted = True
        self._choice.set()
        _kill_tree(self._proc)          # the player first: its pipe closes and the observer's read ends by itself
        self._stop_observer()

    def _observe(self):
        """Follow mpv's pause / volume / mute / position over its IPC pipe (mpv players only)."""
        self._stop_observer()
        if self.ipc:
            self._observer = PlayerObserver(self.ipc_pipe, self._on_props,
                                            on_event=self._on_event if self.embed else None).start()

    def _stop_observer(self):
        obs, self._observer = self._observer, None
        if obs:
            obs.stop()

    def _on_props(self, props):
        if apply_props(self, props):
            self.manager.player_changed(self)

    def _on_event(self, ev):
        """The in-app overlay: its messages, and "mpv loaded the stream" (-> the overlay's setup)."""
        if ev.get("event") == "file-loaded":
            self.manager.player_ready(self)
        else:
            self.manager.player_message(self, ev.get("args"))

    def change_quality(self, quality):
        """Twitch GUI behaviour: changing the quality restarts streamlink with the new quality."""
        self.quality = normalize_quality(quality)
        self.playing = None
        if self._proc and self._proc.poll() is None:
            self._restart_quality = quality
            _kill_tree(self._proc)
        self.manager.changed(self)

    def player_pid(self):
        """Process id of the player streamlink started (for docking the chat), or None."""
        proc = self._proc
        if not proc or proc.poll() is not None:
            return None
        try:
            return next((pid for pid, n in _descendants(proc.pid) if n not in _HELPERS), None)
        except Exception:
            return None

    def _watch_player(self, proc):
        """Streamlink in player-continuous-http mode keeps running after the player is closed,
        waiting for it to reconnect. Watch the player process itself; when it's gone, stop streamlink."""
        seen = False
        while proc.poll() is None and not self._aborted and self._proc is proc:
            time.sleep(2)
            try:
                players = [n for _, n in _descendants(proc.pid) if n not in _HELPERS]
            except Exception:
                continue
            if players:
                seen = True
            elif seen and proc.poll() is None and not self._restart_quality:
                self._player_closed = True
                _kill_tree(proc)
                return

    def choose(self, quality):
        """The quality picked in the launch dialog."""
        self._chosen = quality
        self._choice.set()

    def _list_streams(self, target):
        """Ask streamlink which qualities this stream has (no playback)."""
        exe = self.manager.settings.get("streamlink_path")
        try:
            r = subprocess.run([exe, "--json", target], capture_output=True, timeout=45, env=_env(),
                               creationflags=CREATE_NO_WINDOW)
            data = json.loads(r.stdout.decode("utf-8", "replace") or "{}")
        except Exception as e:
            self._log(f"Could not list qualities: {e}", "debug")
            return []
        if data.get("error"):
            self._log(data["error"], "error")
        names = [n for n in (data.get("streams") or {}) if n not in ("best", "worst") and not n.endswith("_alt")]
        return names

    def _run(self):
        target = self.stream["url"]
        provider = self.stream.get("provider") or "youtube"
        from core.sources import platforms
        if platforms.via_ytdlp(provider):
            # no Streamlink plugin (niconico live, X Spaces): yt-dlp finds the stream, Streamlink plays it
            target = self._resolve_other(provider)
            if not target or self._aborted:
                return
        elif provider == "youtube" and self.manager.settings.get("ytdlp_handover", True):
            target = self._resolve_youtube()
            if not target or self._aborted:
                return
        s = self.manager.settings
        if s.get("confirm_quality", True) and s.get("show_modal", True) and not self.skip_choose:
            names = self._list_streams(target)
            if self._aborted:
                return
            if names:
                self.available = names
                self._set("choosing")
                self._choice.wait()
                if self._aborted:
                    return
                if self._chosen:
                    self.quality = normalize_quality(self._chosen)
        while True:
            self._restart_quality = None
            self._spawn(target)
            if self._restart_quality and not self._aborted:
                self.error = None
                self.warning = False
                continue
            break

    def _resolve_youtube(self):
        """The yt-dlp handover: yt-dlp (with a temporary copy of cookies.txt) marks the
        video watched, solves YouTube's JS challenge and prints the HLS manifest URL. That pre-signed
        URL works for members-only streams too, and streamlink plays it as a generic HLS stream."""
        s = self.manager.settings
        ytdlp = s.get("ytdlp_path")
        if not ytdlp or not os.path.isfile(ytdlp):
            self._set("error", {"kind": "provider",
                                "message": "yt-dlp.exe could not be found. Set its path in Settings > Streaming."})
            return None
        cmd = [ytdlp, "--no-update", "--no-sponsorblock"]
        tmp_cookies = None
        cookies = self.manager.cookies_path()
        if cookies and os.path.isfile(cookies):
            tmp_cookies = os.path.join(TMP_DIR, f"yt-cookies-{self.id}.txt")
            shutil.copyfile(cookies, tmp_cookies)   # yt-dlp rewrites the file it is given
            cmd += ["--cookies", tmp_cookies]
        else:
            self._log("No cookies.txt set - members-only streams will fail.", "error")
        if s.get("mark_watched", True):
            cmd += ["--mark-watched"]
        # YouTube now serves live video and audio as separate HLS renditions, so yt-dlp's default
        # format is a merge ("270+234") whose top-level manifest_url is NA. Every format still carries
        # the master playlist URL, so print that one as well.
        cmd += ["--print", _PRINT_FIELDS, "--print", "%(formats.-1.manifest_url)s", self.stream["url"]]
        self._log("yt-dlp: marking video as watched and getting stream URL...")
        self._log("$ " + subprocess.list2cmdline([c if c != tmp_cookies else "<cookies copy>" for c in cmd]), "debug")
        try:
            # run from yt-dlp's folder so its portable yt-dlp.conf applies, as with your script
            self._proc = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                                          stdin=subprocess.DEVNULL, cwd=os.path.dirname(ytdlp),
                                          env=_env(), creationflags=CREATE_NO_WINDOW)
            out, err = self._proc.communicate()
        except OSError as e:
            self._set("error", {"kind": "provider", "message": str(e)})
            return None
        finally:
            if tmp_cookies:
                try:
                    os.remove(tmp_cookies)
                except OSError:
                    pass
        if self._aborted:
            return None
        out = out.decode("utf-8", "replace")
        err = err.decode("utf-8", "replace")
        for line in err.splitlines():
            if line.strip():
                self._log(line, "error" if line.startswith("ERROR") else "info")
        info = None
        for line in reversed(out.splitlines()):
            if line.startswith("{"):
                try:
                    info = json.loads(line)
                    break
                except ValueError:
                    pass
        if not info:
            errline = next((l for l in reversed(err.splitlines()) if l.startswith("ERROR")), "")
            msg = errline.replace("ERROR: ", "") or "yt-dlp could not open the video."
            from core.desktop.ytdlp_update import OUTDATED
            if OUTDATED.search(err):
                self._set("error", {"kind": "ytdlp-outdated", "message": msg})
                return None
            low = msg.lower()
            if any(w in low for w in ("member", "sign in", "login", "private", "cookies")):
                msg += ("\n\nThis usually means cookies.txt is missing or expired. Export a fresh one "
                        "from a browser where you're signed in to YouTube.")
            self._set("error", {"kind": "unable-to-open", "message": msg})
            return None
        for src, dst in (("title", "title"), ("channel", "channel"), ("channel_id", "channel_id"),
                         ("uploader_id", "handle"), ("concurrent_view_count", "viewers"), ("id", "video_id")):
            if info.get(src):
                self.stream[dst] = info[src]
        if info.get("live_status") == "is_live" and info.get("release_timestamp"):
            self.stream["started_at"] = info["release_timestamp"]
        if self.stream.get("video_id") and not self.stream.get("thumbnail"):
            self.stream["thumbnail"] = f"https://i.ytimg.com/vi/{self.stream['video_id']}/mqdefault_live.jpg"
        manifest = info.get("manifest_url")
        if not manifest or manifest == "NA":
            manifest = next((l.strip() for l in out.splitlines() if l.strip().startswith("https://")), "")
        if info.get("live_status") == "is_upcoming":
            self._set("error", {"kind": "no-streams-found", "message": "This stream hasn't started yet."})
            return None
        if not manifest or manifest == "NA":
            self._set("error", {"kind": "no-streams-found",
                                "message": "yt-dlp returned no HLS manifest (video not live, or extraction failed)."})
            return None
        return "hls://" + manifest

    def _resolve_other(self, provider):
        """yt-dlp -> direct stream URL for platforms Streamlink has no plugin for. X Spaces need the
        X sign-in (Settings > Streaming); niconico works without one for public streams."""
        from core.sources import platforms
        s = self.manager.settings
        ytdlp = s.get("ytdlp_path")
        if not ytdlp or not os.path.isfile(ytdlp):
            self._set("error", {"kind": "provider",
                                "message": "yt-dlp.exe could not be found. Set its path in Settings > Streaming."})
            return None
        cmd = [ytdlp, "--no-update", "-f", "best", "--print", "%(url)s", "--print", "%(title)s"]
        tmp_cookies = None
        cookies = self.manager.other_cookies(provider)
        if cookies and os.path.isfile(cookies):
            tmp_cookies = os.path.join(TMP_DIR, f"{provider}-cookies-{self.id}.txt")
            shutil.copyfile(cookies, tmp_cookies)
            cmd += ["--cookies", tmp_cookies]
        elif provider == "x":
            self._set("error", {"kind": "unable-to-open",
                                "message": "X Spaces need you to be signed in to X: Settings > Accounts & keys > X sign-in."})
            return None
        cmd.append(self.stream["url"])
        self._log(f"yt-dlp: getting the {platforms.name(provider)} stream URL...")
        try:
            self._proc = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                                          stdin=subprocess.DEVNULL, cwd=os.path.dirname(ytdlp),
                                          env=_env(), creationflags=CREATE_NO_WINDOW)
            out, err = self._proc.communicate()
        except OSError as e:
            self._set("error", {"kind": "provider", "message": str(e)})
            return None
        finally:
            if tmp_cookies:
                try:
                    os.remove(tmp_cookies)
                except OSError:
                    pass
        if self._aborted:
            return None
        err = err.decode("utf-8", "replace")
        for line in err.splitlines():
            if line.strip():
                self._log(line, "error" if line.startswith("ERROR") else "info")
        lines = [l.strip() for l in out.decode("utf-8", "replace").splitlines() if l.strip()]
        url = next((l for l in lines if l.startswith("https://")), "")
        if not url:
            errline = next((l for l in reversed(err.splitlines()) if l.startswith("ERROR")), "")
            from core.desktop.ytdlp_update import OUTDATED
            if OUTDATED.search(err):
                self._set("error", {"kind": "ytdlp-outdated", "message": errline.replace("ERROR: ", "")})
                return None
            msg = errline.replace("ERROR: ", "") or f"yt-dlp could not open this {platforms.name(provider)} stream."
            if provider == "x" and any(w in msg.lower() for w in ("login", "log in", "auth", "cookies", "401", "403")):
                msg += "\n\nYour X sign-in may have expired: Settings > Accounts & keys > X sign-in."
            self._set("error", {"kind": "unable-to-open", "message": msg})
            return None
        if len(lines) > 1 and not lines[1].startswith("https://") and not self.stream.get("title"):
            self.stream["title"] = lines[1]
        return "hls://" + url if ".m3u8" in url else url

    def _spawn(self, target):
        s = self.manager.settings
        exe = s.get("streamlink_path")
        if not exe or not os.path.isfile(exe):
            self._set("error", {"kind": "provider",
                                "message": "Streamlink could not be found. Set its path in Settings > Streaming."})
            return
        extra, strip = self.extra_player_args, True
        # a multi-stream window passes its args already; a plain stream only when its player args are known for sure
        self.ipc = player_is_mpv(s) and (bool(extra) or plain_ipc_ok(s))
        if self.ipc:
            strip = bool(extra)               # collab windows must be visible; a plain stream keeps the user's args
            extra = with_ipc_arg(extra, self.ipc_name)
            if getattr(self, "start_muted", False):
                extra += " --mute=yes"        # the pop-out switch: silent until it takes over (unmuted over the pipe)
                self._started_muted = True    # (start_muted stays until the takeover: a quality restart is muted too)
        cmd = build_command(s, target, self.quality, extra, strip)
        if target.startswith("hls://"):
            # generic HLS has no metadata, so {author}/{title} from your config would be empty
            title = " - ".join(x for x in (self.stream.get("channel"), self.stream.get("title")) if x)
            if title:
                cmd[1:1] = ["--title", title.replace("{", "(").replace("}", ")")]
        self._set("launching")
        shown = [("hls://<yt-dlp stream URL>" if c.startswith("hls://") else c) for c in cmd]
        self._log("$ " + subprocess.list2cmdline(shown), "debug")
        try:
            self._proc = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                                          stdin=subprocess.DEVNULL, env=_env(), creationflags=CREATE_NO_WINDOW)
        except OSError as e:
            self._set("error", {"kind": "provider", "message": str(e)})
            return

        errors = []

        def read_err():
            for raw in iter(self._proc.stderr.readline, b""):
                line = raw.decode("utf-8", "replace").rstrip()
                if line:
                    errors.append(line)
                    self.warning = True
                    self._log(line, "error")

        t = threading.Thread(target=read_err, daemon=True)
        t.start()
        for raw in iter(self._proc.stdout.readline, b""):
            line = _RE_PREFIX.sub("", raw.decode("utf-8", "replace").rstrip())
            if not line:
                continue
            low = line.lower()
            is_err = low.startswith("error:")
            if is_err:
                errors.append(line)
                self.warning = True
            self._log(line, "error" if is_err else "info")
            if self.state == "launching" and _RE_PLAYER_STARTED.match(line):
                self._set("watching")
                self._observe()
                threading.Thread(target=self._watch_player, args=(self._proc,), daemon=True).start()
                want_chat = s.get("chat_on_launch") if self.open_chat is None else self.open_chat
                if want_chat and not self._chat_opened and not self.embed:      # in-app: the watch page has the chat
                    self._chat_opened = True        # once per session (not again after a quality change)
                    if self.chat_docked is None:
                        self.manager.open_chat(self.stream)
                    else:
                        self.manager.open_chat(self.stream, docked=self.chat_docked)
        self._proc.wait()
        self._stop_observer()
        t.join(timeout=2)

        if self._restart_quality and not self._aborted:
            return
        if self._player_closed and not self._aborted:
            # you closed the player: like Twitch GUI, the stream just leaves the Watching list
            self._log("Player closed")
            self.manager.close(self.id)
            return
        if self._aborted or self.state == "watching":
            self._set("ended")
            return
        msg = errors[-1] if errors else "Streamlink exited before the player was started."
        low = " ".join(errors).lower()
        kind = "log"
        if "no playable streams found" in low:
            kind = "no-streams-found"
        elif "unable to open url" in low or "could not open stream" in low or "failed to open" in low:
            kind = "unable-to-open"
        elif "player" in low and ("not found" in low or "failed to start" in low or "does not exist" in low):
            kind = "player"
        elif "no plugin can handle" in low:
            kind = "unable-to-open"
        elif "timeout" in low:
            kind = "timeout"
        self._set("error", {"kind": kind, "message": msg})


class StreamManager:
    def __init__(self, settings, on_change, log, open_chat, cookies_path, innertube, progress):
        self.settings = settings
        self._on_change = on_change
        self.log = log
        self.open_chat = open_chat
        self.cookies_path = cookies_path      # fn -> account cookies.txt (or the manual one)
        self.other_cookies = lambda provider: None   # fn(platform) -> its cookies file (X Spaces)
        self.innertube = innertube
        self.progress = progress
        self.sessions = {}
        self.panel = None                     # core.playback.embed.VideoPanel (set by the app)
        self.emit = lambda name, data: None   # fn(event name, data) -> the page (set by the app)
        self._async = self._queue_send          # tests replace it; the real one keeps the order of sends
        self._launch_lock = threading.RLock()  # find / replace / register a session as one step (no two at once)
        self._claim_lock = threading.Lock()    # mpv's window input (see _claim_input)
        self._claim_want = None                # None = nothing asked, False = enable, True = enable + keyboard
        self._claim_busy = False
        self.on_player = None                  # fn(player_state() or None): the taskbar buttons (must not block)
        self._player_seen = object()

    def _queue_send(self, fn):
        """Run fn on ONE background sender, in the order queued (overlay state messages, a quality restart): never
        on the IPC reader / page thread, and two quick toggles can't overtake each other."""
        with self._launch_lock:
            q = getattr(self, "_sendq", None)
            if q is None:
                import queue
                q = self._sendq = queue.Queue()

                def run():
                    while True:
                        job = q.get()
                        try:
                            job()
                        except Exception:
                            pass
                threading.Thread(target=run, name="osc-send", daemon=True).start()
        q.put(fn)

    def changed(self, session):
        # a closed session reports "ended" late (after its "removed"): not sent - the page would list it again (a
        # ghost "Finished" session for a stream that now plays elsewhere) and it must not hide the new video's panel
        if self.sessions.get(session.id) is not session:
            return
        if getattr(session, "embed", False) and session.state in ("ended", "error"):
            self._hide_panel()
        try:
            self._on_change(session.to_dict())
        except Exception:
            pass
        self._player_hook()
        self._check_takeover(session)

    def player_changed(self, session):
        """A light update (no log) for the bar's controls."""
        if self.sessions.get(session.id) is not session:
            return
        try:
            self._on_change({"id": session.id, "patch": {k: getattr(session, k, None) for k in PATCH_KEYS}})
        except Exception:
            pass
        self._player_hook()
        self._check_takeover(session)

    # ---- the in-app session for the taskbar buttons (core/desktop/taskbar.py)
    def embedded(self):
        """The in-app (embedded) session that is still running, or None (an ended / failed one stays listed until
        it's closed, but nothing plays)."""
        for sess in list(self.sessions.values()):
            if getattr(sess, "embed", False) and getattr(sess, "state", "") not in ("ended", "error")                     and not getattr(sess, "_takeover", None):       # a switch's silent new player isn't the one you hear yet
                return sess
        return None

    def player_state(self):
        """{"sid", "paused", "vod"} of the in-app session while it plays; None when nothing plays in the app."""
        sess = self.embedded()
        if sess is None or sess.state not in ("launching", "watching"):
            return None
        return {"sid": sess.id, "paused": bool(getattr(sess, "paused", False)), "vod": bool(getattr(sess, "vod", False))}

    def _player_hook(self):
        fn = self.on_player
        if fn is None:
            return
        st = self.player_state()
        if st == self._player_seen:
            return
        self._player_seen = st
        try:
            fn(st)
        except Exception:
            pass

    def taskbar_action(self, action):
        """A taskbar button: playpause / back / forward (10 s, VODs only) for the in-app session."""
        st = self.player_state()
        if st is None:
            return False
        if action == "playpause":
            return self.player_command(st["sid"], "cycle", "pause")
        if action in ("back", "forward") and st["vod"]:
            return self.player_command(st["sid"], "seek", -SEEK_STEP if action == "back" else SEEK_STEP, "relative")
        return False

    # ---- pop out = the normal mpv window (2.10.1 - replaces 2.9's always-on-top box): the same stream / video is
    # opened again there (videos at the same second, live streams at the live edge), in the quality it had
    def pop_to_window(self, sid=None):
        """The in-app session -> the same stream in the normal (separate) mpv window. -> the new session dict or None.
        Slow (closes + starts a player): not on the IPC reader / UI thread."""
        sess = self.sessions.get(sid) if sid else self.embedded()
        if sess is None or not getattr(sess, "embed", False):
            return None
        return self._reopen(sess, embed=False)

    def can_embed(self, stream):
        """Can this stream play in the app's watch page? (a video panel; live streams need mpv as Streamlink's player)"""
        if self.panel is None:
            return False
        if stream.get("status") == "video" and stream.get("provider", "youtube") == "youtube":
            return True
        return player_is_mpv(self.settings)

    def pop_to_app(self, sid):
        """The reverse: a separate-window session -> back into the app's watch page. -> the new session dict or None."""
        sess = self.sessions.get(sid)
        if sess is None or getattr(sess, "embed", False):
            return None
        return self._reopen(sess, embed=True)

    # 2.10.2: no gap - the old player keeps playing while the new one starts (muted, beside it); once the new one
    # plays (mpv reports a position) it takes over: videos jump to the old one's second, the sound moves, the old closes
    REOPEN_TIMEOUT = 90                     # s: a new player that never plays is given up (the old one plays on)

    def _reopen(self, sess, embed):
        stream, quality, old_id = sess.stream, sess.quality, sess.id
        if getattr(sess, "_reopening", None) or getattr(sess, "_takeover", None):
            return None                     # a double click / the new player of a switch: the first one is on its way
        pos = getattr(sess, "pos", None) if getattr(sess, "vod", False) else None

        def setup(s):
            s.skip_choose = True            # the quality it had: no second question
            s.open_chat = False             # the watch page keeps showing the chat: no extra chat window
            s.start_muted = True            # beside the old one: silent until it takes over
            s._takeover = old_id
            sess._reopening = s.id
            # before the new session's first event: the page knows it's the switch, not a new stream to open
            self.emit("player-action", {"sid": old_id, "action": "reopening", "to": s.id, "embed": bool(embed)})
        try:
            new = self.launch(stream, quality, pos, setup=setup, embed=embed, twin=True)
        except Exception:
            sess._reopening = None
            raise
        if new and new.get("id") != getattr(sess, "_reopening", None):
            sess._reopening = None          # launch gave back something else (shouldn't happen): nothing to wait for
            return new
        nid = new and new.get("id")
        timer = threading.Timer(self.REOPEN_TIMEOUT, lambda: self._takeover_timeout(nid))
        timer.daemon = True
        timer.start()
        return new

    def _check_takeover(self, new):
        """After every update of a switching-in session: plays now -> take over; failed -> give up."""
        old_id = getattr(new, "_takeover", None)
        if not old_id:
            return
        failed = new.state in ("error", "ended")
        # playing = mpv reported a position; a player without the pipe can't say -> once it's "watching"
        ready = new.state == "watching" and (getattr(new, "pos", None) is not None or not getattr(new, "ipc", False))
        if not (failed or ready):
            return
        with self._launch_lock:
            if getattr(new, "_takeover", None) != old_id:
                return                      # already handled (two updates at once)
            new._takeover = None
        if failed:
            self._async(lambda: self._reopen_failed(new, old_id))
        else:
            self._async(lambda: self._take_over(new, old_id))

    def _takeover_timeout(self, nid):
        new = self.sessions.get(nid)
        if new is None:
            return
        with self._launch_lock:
            old_id = getattr(new, "_takeover", None)
            if not old_id:
                return
            new._takeover = None
        self._async(lambda: self._reopen_failed(new, old_id, "The player didn't start in time"))

    def _take_over(self, new, old_id):
        if self.sessions.get(new.id) is not new:
            return                          # closed meanwhile (the old one was stopped): nothing to take over
        old = self.sessions.get(old_id)
        if old is not None:
            if getattr(old, "paused", False):
                self.player_command(new.id, "set_property", "pause", True)          # it was paused: stays paused
            if getattr(old, "vod", False) and getattr(new, "vod", False) and getattr(old, "pos", None) is not None:
                self.player_command(new.id, "seek", float(old.pos), "absolute")      # the second the old one is at now
            if getattr(old, "ipc", False) and getattr(old, "controls", False):
                self.player_command(new.id, "set_property", "volume", int(getattr(old, "volume", 100) or 0))
            if getattr(old, "embed", False) and self.panel and self.panel.is_full():
                self.set_fullscreen(False)
                self.emit("player-action", {"sid": old_id, "action": "fullscreen", "on": False})
        if getattr(new, "start_muted", False) or getattr(new, "_started_muted", False):
            new.start_muted = False         # a later restart (quality change) starts with sound
            self.player_command(new.id, "set_property", "mute", bool(old is not None and getattr(old, "muted", False)))
        # the page follows first (whoever asked: its button, the overlay's menu, the mini player strip), then the old
        # one closes - the page never shows "the player is closed" in between
        self.emit("player-action", {"sid": old_id, "action": "reopened", "session": new.to_dict()})
        if old is not None:
            old._reopening = None
            self.close(old_id)

    def _reopen_failed(self, new, old_id, message=None):
        if self.sessions.get(new.id) is not new:
            return
        err = getattr(new, "error", None) or {}
        msg = message or err.get("message") or "The player didn't start"
        old = self.sessions.get(old_id)
        if old is not None:
            old._reopening = None
        self.close(new.id)
        self.log("app", "warning", f"Switching the player failed: {msg}")
        self.emit("player-action", {"sid": old_id, "action": "reopen-failed", "to": new.id, "message": msg})

    # ---- the in-app overlay (app/mpv/oshi-osc): mpv -> app messages, app -> script setup / state
    def _osc_payload(self, sess):
        red = self.settings.get("accent") == "red"
        return {"title": " - ".join(x for x in (sess.stream.get("channel"), sess.stream.get("title")) if x)
                or sess.stream.get("title") or "",
                "qualities": [{"id": q["id"], "label": q["label"]} for q in QUALITIES],
                "quality": normalize_quality(sess.quality), "accent": OSC_ACCENT_RED if red else OSC_ACCENT,
                "theater": bool(getattr(sess, "theater", False)), "url": sess.stream.get("url") or "",
                "fullscreen": bool(self.panel and self.panel.is_full()), "has_next": False}

    def _osc_send(self, sess, name, data):
        """script-message-to the overlay, on a short-lived thread (the IPC reader / the UI never wait for the pipe)."""
        msg = json.dumps(data, ensure_ascii=False)
        pipe = sess.ipc_pipe
        self._async(lambda: send(pipe, "script-message-to", OSC_SCRIPT, name, msg))

    def player_ready(self, sess):
        """mpv loaded the file (again after a quality change): give the overlay everything it shows."""
        if getattr(sess, "embed", False) and self.sessions.get(sess.id) is sess:
            self._osc_send(sess, "oshi-osc-setup", self._osc_payload(sess))
            self._claim_input(focus=False)            # mpv's (new) window: mouse on, so the overlay gets clicks

    def _claim_input(self, focus):
        """mpv disables its embedded window (no real clicks / keys): turn it on, optionally with the keyboard focus.
        On its own short thread (it waits for the UI thread - never on the overlay's send queue); requests that come
        while one runs are merged (a burst of clicks = one more pass). mpv's window not there yet -> a few retries."""
        panel = self.panel
        if panel is None or not hasattr(panel, "claim_input"):
            return
        with self._claim_lock:
            self._claim_want = bool(self._claim_want) or bool(focus)    # a focus request wins
            if self._claim_busy:
                return
            self._claim_busy = True

        def run():
            while True:
                with self._claim_lock:
                    want = self._claim_want
                    if want is None:
                        self._claim_busy = False
                        return
                    self._claim_want = None
                found = 0
                for i in range(CLAIM_TRIES):
                    found = panel.claim_input(focus=want)
                    if found:
                        break
                    self._sleep_claim(CLAIM_RETRY)
                if not found:
                    self.log("player", "warning", "In-app video: mpv's window wasn't found - its controls may not react")
        self._claim_start(run)

    def _claim_start(self, fn):
        threading.Thread(target=fn, name="video-input", daemon=True).start()

    def _sleep_claim(self, sec):
        time.sleep(sec)

    def osc_state(self, **state):
        """A partial update (theater / fullscreen / quality ...) for the embedded session's overlay."""
        for sess in list(self.sessions.values()):
            if getattr(sess, "embed", False) and sess.ipc:
                self._osc_send(sess, "oshi-osc-state", state)

    def set_theater(self, on):
        """The page's theater layout changed: remember it and tell the overlay."""
        on = bool(on)
        for sess in list(self.sessions.values()):
            if getattr(sess, "embed", False) and bool(getattr(sess, "theater", False)) != on:
                sess.theater = on
                self.osc_state(theater=on)

    def set_fullscreen(self, on):
        """Panel fullscreen + the overlay's state; the page is told by the caller (an event) when the overlay asked."""
        changed = bool(self.panel and self.panel.fullscreen(bool(on)))
        if changed:
            self.osc_state(fullscreen=bool(on))
        return changed

    def player_message(self, sess, args):
        """A `script-message oshideck <action> <arg>` from the overlay (on the IPC reader thread: nothing slow here)."""
        if not isinstance(args, list) or len(args) < 2 or args[0] != "oshideck" or not getattr(sess, "embed", False):
            return
        if self.sessions.get(sess.id) is not sess:
            return
        action = str(args[1])
        arg = str(args[2]) if len(args) > 2 and args[2] is not None else ""
        full = bool(self.panel and self.panel.is_full())
        if action == "focus":                         # the video was clicked: mpv gets the keyboard (YouTube + clip keys)
            self._claim_input(focus=True)
        elif action == "fullscreen":
            on = (not full) if arg in ("", "toggle") else arg == "on"
            self.set_fullscreen(on)
            self.emit("player-action", {"sid": sess.id, "action": "fullscreen", "on": on})
        elif action == "escape":
            if full:
                self.set_fullscreen(False)
                self.emit("player-action", {"sid": sess.id, "action": "fullscreen", "on": False})
        elif action == "mini":
            if full:
                self.set_fullscreen(False)
                self.emit("player-action", {"sid": sess.id, "action": "fullscreen", "on": False})
            self.emit("player-action", {"sid": sess.id, "action": "mini"})
        elif action == "popout":                      # the right-click menu's "Pop out": the normal mpv window
            if full:
                self.set_fullscreen(False)
                self.emit("player-action", {"sid": sess.id, "action": "fullscreen", "on": False})
            self._async(lambda: self.pop_to_window(sess.id))      # closes this mpv: never on its own reader thread
        elif action in ("theater", "next", "open"):         # open = the right-click menu's "Open on YouTube"
            self.emit("player-action", {"sid": sess.id, "action": action})
        elif action == "quality" and arg in QUALITY_BY_ID and arg != normalize_quality(sess.quality)                 and arg != getattr(sess, "_quality_asked", None):
            # the restart (kills mpv, starts it again at the current position, same panel) is slow: not on this thread;
            # claimed right away so a double click doesn't start two restarts
            sess._quality_asked = arg

            def go():
                try:
                    sess.change_quality(arg)
                finally:
                    sess._quality_asked = None
            self._async(go)

    def player_command(self, sid, *command):
        """One mpv command for a session; False when it has no IPC pipe (other player) or mpv doesn't answer."""
        sess = self.sessions.get(sid)
        if sess is None or not sess.ipc:
            return False
        return send(sess.ipc_pipe, *command)

    def find(self, key):
        for sess in self.sessions.values():
            if sess.stream.get("key") == key and sess.state in ("preparing", "choosing", "launching", "watching"):
                return sess
        return None

    def _hide_panel(self):
        """The in-app session went away: hide the panel (the page shows its own box again)."""
        panel = self.panel
        try:
            if panel:
                panel.hide()
        except Exception:
            pass

    def wants_embed(self, stream):
        """2.9.0: every single stream plays in the app's watch page - YouTube (live + videos) and Twitch; other
        platforms (X Spaces, ...) keep their own window. video_in_app / live_in_app are no longer asked here.
        A live stream through Streamlink needs mpv as the player (the --wid args); else the separate window."""
        provider = stream.get("provider", "youtube")
        if provider not in ("youtube", "twitch"):
            return False
        if stream.get("status") == "video" and provider == "youtube":
            return True                     # VodSession always plays in mpv
        return bool(player_is_mpv(self.settings))

    def launch(self, stream, quality=None, start_at=None, setup=None, embed=None, twin=False):
        """embed: True / False, or None = what the settings say (collab / multiview pass False).
        twin: a second player of a stream that already plays (the pop-out switch: both run for a moment)."""
        if embed is None:
            embed = self.wants_embed(stream)
        elif embed and not (stream.get("status") == "video" and stream.get("provider", "youtube") == "youtube")                 and not player_is_mpv(self.settings):
            embed = False                   # a live stream in the app needs mpv as the player (--wid etc.)
        wid = None
        if embed:
            # the panel's window first, outside the lock: it waits for the window's UI thread once
            try:
                wid = self.panel.hwnd() if self.panel else None
            except Exception:
                wid = None
        with self._launch_lock:
            existing = None if twin else self.find(stream.get("key"))
            if existing:
                return existing.to_dict()
            sess = self._new_session(stream, quality, start_at, wid, setup)
        sess.start()
        return sess.to_dict()

    def _new_session(self, stream, quality, start_at, wid, setup):
        """Under the launch lock: replace finished / other embedded sessions, make + register the new one."""
        # a finished/failed earlier session of the same stream is replaced, not stacked
        for sid, old in list(self.sessions.items()):
            if old.stream.get("key") == stream.get("key") and old.state in ("ended", "error"):
                self.close(sid)
        q = normalize_quality(quality or self.settings.get("quality") or "best")
        if stream.get("status") == "video" and stream.get("provider") != "twitch":
            from core.playback.player import VodSession
            sess = VodSession(self, stream, q, start_at)
        else:
            sess = Session(self, stream, q)
        if wid:
            for sid, old in list(self.sessions.items()):     # one embedded player at a time
                if getattr(old, "embed", False):
                    self.close(sid)                          # the new one takes over the panel
            sess.embed = True
            if getattr(sess, "vod", False):
                sess.wid = wid
            else:
                from core.playback.embed import mpv_args
                # streamlink splits --player-args itself: an argument with a space (the overlay's folder) is quoted
                sess.extra_player_args = " ".join(f'"{a}"' if " " in a else a for a in mpv_args(wid, mpv_path=configured_player(self.settings)))
        if setup:
            setup(sess)                    # e.g. collab options, before the session starts
        self.sessions[sess.id] = sess
        self.changed(sess)
        return sess

    def close(self, sid):
        sess = self.sessions.pop(sid, None)
        if sess:
            pending = getattr(sess, "_reopening", None)
            if pending:
                sess._reopening = None
                self.close(pending)           # stopped while switching: the new player goes too (no surprise window)
            from_id = getattr(sess, "_takeover", None)
            if from_id:                       # a switch's new player closed before it took over (another launch, ...)
                sess._takeover = None
                old = self.sessions.get(from_id)
                if old is not None:           # (not when the old one was stopped: then nothing is left to switch)
                    old._reopening = None
                    self.emit("player-action", {"sid": from_id, "action": "reopen-failed", "to": sid, "message": "it was closed"})
            sess.abort()
            if getattr(sess, "embed", False):
                self._hide_panel()
            self._on_change({"id": sid, "removed": True})
            self._player_hook()
        return True

    def restart(self, sid, from_start=False):
        sess = self.sessions.pop(sid, None)
        if not sess:
            return None
        pending = getattr(sess, "_reopening", None)
        if pending:
            sess._reopening = None
            self.close(pending)                 # a switch on its way: dropped (the restarted one is the player now)
        sess.abort()
        if getattr(sess, "embed", False):
            self._hide_panel()
        self._on_change({"id": sid, "removed": True})
        # the quality it had: no second "confirm quality" question (Try again / Replay / Restart)
        return self.launch(sess.stream, sess.quality, 0 if from_start else None,
                           setup=lambda s: setattr(s, "skip_choose", True), embed=bool(getattr(sess, "embed", False)))

    def confirm(self, sid, quality, make_default=False, open_chat=None):
        """Launch dialog: start the stream in the chosen quality (and with or without chat)."""
        sess = self.sessions.get(sid)
        if not sess or not hasattr(sess, "choose"):
            return None
        if open_chat is not None:
            sess.open_chat = bool(open_chat)
        if make_default:
            preset = normalize_quality(quality)
            if preset not in QUALITY_BY_ID:
                # e.g. "1080p50" -> 1080p60, "540p" -> nearest lower preset
                m = re.match(r"(\d+)p(\d+)?", quality or "")
                if m:
                    h, fps = int(m.group(1)), int(m.group(2) or 30)
                    cands = [q["id"] for q in QUALITIES if re.fullmatch(r"\d+p(60)?", q["id"])]
                    def key(qid):
                        qm = re.match(r"(\d+)p(\d+)?", qid)
                        return int(qm.group(1)), int(qm.group(2) or 30)
                    lower = [c for c in cands if key(c) <= (h, 60 if fps > 30 else 30)]
                    preset = max(lower, key=key) if lower else "worst"
            if preset in QUALITY_BY_ID:
                self.settings.update({"quality": preset})
        sess.choose(quality)
        return sess.to_dict()

    def set_quality(self, sid, quality):
        sess = self.sessions.get(sid)
        if sess:
            sess.change_quality(quality)
            return sess.to_dict()
        return None

    def all(self):
        return [s.to_dict() for s in self.sessions.values()]

    def shutdown(self):
        for s in list(self.sessions.values()):
            s.abort()

"""The in-app video page's native host: one WinForms Panel inside the app's window that mpv renders into
(`--wid=<panel handle>`), so a video plays inside the page instead of a separate window.

The page sends the rect of its player box (CSS px) while it scrolls / resizes; this moves the panel to match.
Rect calls are coalesced (the latest wins, applied at most ~60 times a second) on a small worker thread, so the
caller (a pywebview API call) never waits for the UI thread. WinForms is only imported inside _WinFormsHost,
so tests can hand in a fake host.

Airspace: HTML can't be drawn over the panel; the page hides it (visible=False) while a modal / menu would overlap.
mpv's own fullscreen doesn't apply with --wid, so "fullscreen" = the panel covers the whole client area.

Pop out (2.10.1): the stream / video re-opens in the normal mpv window (core/playback/streaming.py pop_to_window);
2.9.0's always-on-top box that the panel moved into is gone.
"""
import math
import os
import threading
import time
from urllib.parse import quote

from core.desktop.settings import APP_DIR

MIN_INTERVAL = 1 / 60           # at most this many rect updates per second reach the window


def osc_dir():
    """The overlay script's folder (app/mpv/oshi-osc; in the packaged exe inside _MEIPASS)."""
    return os.path.join(APP_DIR, "mpv", "oshi-osc")


_MC_OK = {}


def media_controls_ok(mpv_path):
    """True when this mpv knows --media-controls (mpv 0.38+). An older mpv refuses unknown options and wouldn't start
    at all, so the flag is only added when the version says so (asked once per path, cached; unknown -> no)."""
    if not mpv_path:
        return False
    if mpv_path in _MC_OK:
        return _MC_OK[mpv_path]
    ok = False
    try:
        import re
        import subprocess
        out = subprocess.run([mpv_path, "--version"], capture_output=True, text=True, timeout=8,
                             creationflags=0x08000000).stdout or ""                 # CREATE_NO_WINDOW
        m = re.search(r"mpv v?(\d+)\.(\d+)", out)
        ok = bool(m) and (int(m.group(1)), int(m.group(2))) >= (0, 38)
    except Exception:
        ok = False
    _MC_OK[mpv_path] = ok
    return ok


def mpv_args(hwnd, vod=False, mpv_path=None):
    """The mpv arguments of an embedded player. The controls are the oshi-osc overlay script drawn inside the video
    (mouse + keyboard go to mpv while the video has focus; clicking the page gives them back). vod: also ask yt-dlp
    for YouTube's subtitle tracks (the overlay's CC menu lists them)."""
    # uosc (a popular mpv UI script, if you use it) draws its own bar inside the video: its on-screen parts are switched off here
    # (the overlay has the controls) - the script itself stays loaded, as do the clip scripts
    # --window-dragging=no: mpv drags its own window on a click-and-move; embedded, that moved the video around
    # inside the page (once 2.7.1 let real clicks through)
    args = [f"--wid={int(hwnd)}", "--keep-open=yes", "--force-window=yes", "--no-border", "--osc=no",
            "--window-dragging=no",
            f"--script={osc_dir().replace(chr(92), '/')}",
            "--script-opts-append=uosc-disable_elements=timeline,controls,volume,top_bar,speed,buffer_indicator,"
            "pause_indicator,window_border,idle_indicator,audio_indicator"]
    if media_controls_ok(mpv_path):
        args.append("--media-controls=yes")            # Windows' media card + media keys (mpv 0.38+)
    if vod:
        args += ["--ytdl-raw-options-append=write-subs=", "--ytdl-raw-options-append=write-auto-subs=",
                 "--ytdl-raw-options-append=sub-langs=en.*,ja.*"]
    return args


def _host_of(host):
    """A bare host name for embed_domain / parent: no scheme, no port, no path."""
    h = str(host or "").strip()
    if "://" in h:
        h = h.split("://", 1)[1]
    h = h.split("/", 1)[0].split("?", 1)[0]
    if h.startswith("["):                    # [::1]:port
        h = h[1:].split("]", 1)[0]
    elif h.count(":") == 1:
        h = h.split(":", 1)[0]
    return h or "127.0.0.1"


def chat_embed_url(stream, host):
    """The chat iframe of the watch page: YouTube live chat / chat replay, Twitch's chat embed; None = no chat."""
    if not isinstance(stream, dict):
        return None
    h = quote(_host_of(host), safe="")
    provider = stream.get("provider") or "youtube"
    if provider == "twitch":
        if stream.get("status") == "video":
            return None                         # Twitch VODs have no embeddable chat
        login = stream.get("handle") or stream.get("login") or ""
        if not login:
            url = str(stream.get("url") or "")
            if "twitch.tv/" in url:
                login = url.split("twitch.tv/", 1)[1].split("/")[0].split("?")[0]
        login = str(login).strip().lstrip("@").lower()
        if not login or not all(c.isalnum() or c == "_" for c in login):
            return None
        return f"https://www.twitch.tv/embed/{login}/chat?parent={h}&darkpopout"
    if provider != "youtube":
        return None
    vid = stream.get("video_id")
    if not vid:
        from core.sources import youtube
        vid = youtube.video_id_from(str(stream.get("url") or ""))
    vid = str(vid or "")
    if not vid or not all(c.isalnum() or c in "-_" for c in vid):
        return None
    page = "live_chat_replay" if stream.get("status") == "video" else "live_chat"
    return f"https://www.youtube.com/{page}?v={vid}&dark_theme=1&embed_domain={h}"


def css_to_device(x, y, w, h, dpr):
    """CSS px from the page -> device px in the form's client area, rounded, at least 1 px wide / high."""
    try:
        k = float(dpr)
    except (TypeError, ValueError):
        k = 1.0
    if k <= 0 or math.isnan(k):                 # zero, negative or NaN
        k = 1.0

    def r(v):
        return int(math.floor(float(v) * k + 0.5))

    return r(x), r(y), max(1, r(w)), max(1, r(h))


class _WinFormsHost:
    """The real thing (pythonnet). Every method runs on the UI thread through invoke()."""

    def invoke(self, form, fn):
        if not form.InvokeRequired:         # already on the UI thread: Invoke would wait on itself
            fn()
            return
        from System import Action
        form.Invoke(Action(fn))

    def create(self, form):
        from System.Drawing import Color
        from System.Windows.Forms import Panel
        p = Panel()
        p.BackColor = Color.Black
        p.Visible = False
        p.Enabled = True         # clicking the video gives mpv (the overlay) the mouse + keyboard; clicking the page takes them back
        form.Controls.Add(p)
        p.BringToFront()
        return p

    def handle(self, panel):
        return int(panel.Handle.ToInt64())

    def client_size(self, form):
        cs = form.ClientSize
        return int(cs.Width), int(cs.Height)

    def set_bounds(self, panel, x, y, w, h):
        from System.Drawing import Rectangle
        panel.Bounds = Rectangle(x, y, w, h)

    def set_fill(self, panel, on):
        """Fullscreen: docked to fill the window, so it follows every resize by itself."""
        from System.Windows.Forms import DockStyle
        panel.Dock = DockStyle.Fill if on else getattr(DockStyle, "None")     # "None" is a Python keyword
        if on:
            panel.BringToFront()

    def set_visible(self, panel, visible):
        panel.Visible = bool(visible)
        if visible:
            panel.BringToFront()

    def enable_children(self, panel, focus=False):
        """mpv disables its own window when embedded (w32_common.c: `if (w32->parent) EnableWindow(w32->window, 0)`) -
        a disabled window gets no real mouse / keyboard input, so the overlay never saw a click. Turn mpv's window(s)
        back on; focus: also give mpv's window the keyboard (mpv never takes the focus itself; parent and child share
        one input queue, so SetFocus works across the two processes). -> number of windows found"""
        import ctypes
        from ctypes import wintypes as W
        u32 = ctypes.WinDLL("user32")              # own instance: the restypes below don't touch other callers
        enum_proc = ctypes.WINFUNCTYPE(W.BOOL, W.HWND, W.LPARAM)
        u32.EnumChildWindows.argtypes = [W.HWND, enum_proc, W.LPARAM]
        for name in ("GetParent", "GetFocus", "SetFocus", "GetForegroundWindow", "GetAncestor"):
            getattr(u32, name).restype = W.HWND
        u32.GetParent.argtypes = u32.SetFocus.argtypes = [W.HWND]
        u32.GetAncestor.argtypes = [W.HWND, W.UINT]
        u32.IsWindowEnabled.argtypes = [W.HWND]
        u32.EnableWindow.argtypes = [W.HWND, W.BOOL]
        found = []
        cb = enum_proc(lambda h, _l: found.append(h) or True)
        parent = int(panel.Handle.ToInt64())
        u32.EnumChildWindows(parent, cb, 0)
        kids = [h for h in found if (u32.GetParent(h) or 0) == parent]      # mpv's own window, not its children
        for h in kids:
            if not u32.IsWindowEnabled(h):
                u32.EnableWindow(h, True)
        if kids and not focus:
            # a new mpv window (quality change restarts mpv): the old one had the keyboard -> the focus is now
            # nowhere (or on the panel); give it to the new one - only while the app is the active window
            cur = u32.GetFocus() or 0
            fg = u32.GetForegroundWindow() or 0
            focus = cur in (0, parent) and fg != 0 and fg == (u32.GetAncestor(parent, 2) or 0)    # GA_ROOT
        if focus and kids:
            u32.SetFocus(kids[0])
        return len(kids)


class VideoPanel:
    def __init__(self, form_getter, log=None, host=None, min_interval=MIN_INTERVAL, settings=None):
        self._form_getter = form_getter       # fn -> the WinForms Form, or None while there is no window yet
        self._log = log or (lambda *a, **k: None)
        self._host = host or _WinFormsHost()
        self._min_interval = min_interval
        self._panel = None
        self._hwnd = None
        self._lock = threading.RLock()
        self._cv = threading.Condition(self._lock)
        self._rect = None                     # last page rect, device px (x, y, w, h)
        self._visible = False
        self._full = False
        self._applied = None                  # what the window shows now
        self._dirty = False
        self._busy = False
        self._worker = None
        self._settings = settings             # core.desktop.settings.Settings (unused since 2.10.1's pop-out = mpv's window)

    # ---- the page's side (cheap, never wait for the UI thread)
    def show(self, x, y, w, h, dpr=1.0):
        """Put the panel at the page rect (CSS px) and show it. Nothing changed -> nothing happens."""
        try:
            rect = css_to_device(x, y, w, h, dpr)
        except (TypeError, ValueError):
            return False
        with self._lock:
            if rect == self._rect and self._visible:
                return False
            self._rect, self._visible = rect, True
            self._poke()
        return True

    def hide(self):
        with self._lock:
            if not self._visible and not self._full:
                return False
            self._visible = False
            self._full = False
            self._poke()
        return True

    def fullscreen(self, on):
        """The panel covers the whole client area; off -> back to the last page rect."""
        on = bool(on)
        with self._lock:
            if on == self._full:
                return False
            self._full = on
            if on:
                self._visible = True
            self._poke()
        return True

    def claim_input(self, focus=False):
        """Let mpv's window get the mouse (and with focus=True the keyboard) - see _WinFormsHost.enable_children.
        Waits for the UI thread: call it off the IPC reader thread. -> number of mpv windows found (0: none yet)"""
        with self._lock:
            panel = self._panel
        form = self._form_getter()
        fn = getattr(self._host, "enable_children", None)
        if panel is None or form is None or fn is None:
            return 0
        box = {"n": 0}

        def run():
            box["n"] = fn(panel, focus)
        try:
            self._host.invoke(form, run)
        except Exception as e:
            self._log("app", "warning", f"Video panel input: {e}")
        return box["n"]

    def is_full(self):
        with self._lock:
            return self._full

    def wait_idle(self, timeout=2.0):
        """Block until everything asked for is on screen (tests, and callers that must be sure)."""
        with self._cv:
            return self._cv.wait_for(lambda: not self._dirty and not self._busy, timeout)

    def hwnd(self):
        """The panel's window handle for mpv's --wid (created on first use); None when it can't be made."""
        with self._lock:
            if self._hwnd:
                return self._hwnd
        form = self._form_getter()
        if form is None:
            return None
        box = {}

        def make():
            box["p"] = self._ensure_panel(form)
        try:
            self._host.invoke(form, make)
        except Exception as e:
            self._log("app", "warning", f"Video panel: {e}")
            return None
        return self._hwnd

    # ---- internals
    def _poke(self):
        self._dirty = True
        if self._worker is None or not self._worker.is_alive():
            self._worker = threading.Thread(target=self._loop, name="video-panel", daemon=True)
            self._worker.start()
        self._cv.notify_all()

    def _want(self):
        if not self._visible:
            return ("hidden",)
        if self._full:
            return ("full",)
        if self._rect is None:               # fullscreen left before the page ever sent its box
            return ("hidden",)
        return ("rect",) + tuple(self._rect)

    def _ensure_panel(self, form):
        """On the UI thread."""
        if self._panel is None:
            self._panel = self._host.create(form)
            self._hwnd = self._host.handle(self._panel)
        return self._panel

    def _loop(self):
        while True:
            with self._cv:
                if not self._dirty:
                    # nothing to do: leave; _poke starts a new worker when needed
                    self._worker = None
                    self._cv.notify_all()
                    return
                self._dirty = False
                self._busy = True
                want = self._want()
            try:
                self._apply(want)
            except Exception as e:
                self._log("app", "warning", f"Video panel: {e}")
            finally:
                with self._cv:
                    self._busy = False
                    self._cv.notify_all()
            if self._min_interval:
                time.sleep(self._min_interval)

    def _apply(self, want):
        if want == self._applied:
            return
        form = self._form_getter()
        if form is None:
            return
        host = self._host

        def run():
            if want[0] == "hidden":
                if self._panel is not None:
                    host.set_visible(self._panel, False)
                return
            self._place(host, form, self._ensure_panel(form), want)
        host.invoke(form, run)
        self._applied = want

    @staticmethod
    def _place(host, form, panel, want):
        """On the UI thread: fullscreen (docked - follows window resizes) or the page rect, then shown."""
        fill = getattr(host, "set_fill", None)
        if want[0] == "full":
            if fill:
                fill(panel, True)
            else:
                w, h = host.client_size(form)
                host.set_bounds(panel, 0, 0, max(1, w), max(1, h))
        else:
            if fill:
                fill(panel, False)
            host.set_bounds(panel, *want[1:])
        host.set_visible(panel, True)

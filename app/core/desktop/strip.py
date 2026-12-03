"""The mini player strip (2.10.0): one thin always-on-top line above the tray for what plays in the app - the in-app
video / stream or the music player - while the app itself isn't in front (minimized, in the tray, behind other
windows). Like foobar2000's foo_strip: play-pause, LIVE or back / forward, talent + title, the time, pop out, stop.

A plain WinForms window painted with GDI+ (no second browser): it never takes the focus (WS_EX_NOACTIVATE), checks
the state once a second, and only animates (the title scrolling) while the mouse is over it. Hidden while the app
is in front, while the video is popped out (that window has its own controls), and while another app is fullscreen
(games, presentations). Drag it to move (snaps to the screen edges, the spot is remembered); double-click opens the
app. Settings > Gui "Mini player" and the tray menu switch it on / off (setting mini_strip).

Everything above MiniStrip is pure (tested in tests/test_strip.py); MiniStrip is the window."""
import ctypes
import ctypes.wintypes as W
import os
import threading

from core.desktop.taskbar import icon_polygons

BASE_W, BASE_H = 470, 30            # 96-dpi size of the strip
MARGIN = 8                          # default gap to the work area's corner (above the tray)
SNAP = 14                           # px to a screen edge that snaps it there
TICK_MS = 1000                      # state check
SCROLL_MS = 40                      # the title's scroll step while hovered
SCROLL_PX = 1.5

ACCENTS = {"purple": (0x64, 0x41, 0xA5), "red": (0xCC, 0x00, 0x00)}
THEMES = {
    "black": {"bg": (22, 22, 22), "border": (58, 58, 58), "text": (240, 240, 240), "dim": (160, 160, 160), "hover": (50, 50, 50)},
    "grey": {"bg": (40, 40, 40), "border": (72, 72, 72), "text": (240, 240, 240), "dim": (175, 175, 175), "hover": (64, 64, 64)},
}
LIVE_RED = (0xE5, 0x24, 0x2B)


# ---------------------------------------------------------------- what it shows (pure)
def fmt_time(sec):
    try:
        s = max(0, int(float(sec)))
    except (TypeError, ValueError):
        return ""
    h, m, s = s // 3600, s // 60 % 60, s % 60
    return f"{h}:{m:02d}:{s:02d}" if h else f"{m}:{s:02d}"


def video_view(sess, popped=False):
    """The in-app session (StreamManager.embedded()) -> the strip's view, or None while nothing plays."""
    if sess is None or getattr(sess, "state", "") not in ("launching", "watching"):
        return None
    st = getattr(sess, "stream", None) or {}
    vod = bool(getattr(sess, "vod", False))
    return {"kind": "video", "sid": getattr(sess, "id", None), "live": not vod,
            "paused": bool(getattr(sess, "paused", False)), "popped": bool(popped),
            "name": st.get("channel") or st.get("handle") or "", "title": st.get("title") or "",
            "pos": getattr(sess, "pos", None) if vod else None, "dur": getattr(sess, "duration", None) if vod else None}


def music_view(state):
    """MusicPlayer.state() -> the view, or None (idle / no song)."""
    if not isinstance(state, dict) or state.get("state") not in ("playing", "paused") or not state.get("song"):
        return None
    song = state["song"]
    return {"kind": "music", "live": False, "paused": state.get("state") == "paused" or bool(state.get("paused")),
            "popped": False, "name": song.get("channel") or "", "title": song.get("name") or song.get("stream_title") or "",
            "pos": state.get("pos"), "dur": state.get("duration")}


def pick(video, music, prefer):
    """Both play? The one not paused; both / neither paused -> prefer (the one that started last), else the video."""
    if not video or not music:
        return video or music
    if video["paused"] != music["paused"]:
        return music if video["paused"] else video
    return music if prefer == "music" else video


def time_text(view):
    if not view or view.get("live") or not view.get("dur"):
        return ""
    return f"{fmt_time(view.get('pos') or 0)} / {fmt_time(view['dur'])}"


def controls(view):
    """(left buttons, right buttons): [(action, icon)]. Live: play-pause; videos: back / play-pause / forward
    (10 s); music: previous / play-pause / next song. Right: pop out (videos only), stop."""
    pp = ("playpause", "play" if view["paused"] else "pause")
    if view["kind"] == "music":
        left = [("prev", "prev"), pp, ("next", "next")]
    elif view["live"]:
        left = [pp]
    else:
        left = [("back", "back"), pp, ("forward", "forward")]
    right = ([("popout", "clone")] if view["kind"] == "video" else []) + [("stop", "close")]
    return left, right


def should_show(enabled, view, app_front, fullscreen):
    return bool(enabled and view and not view.get("popped") and not app_front and not fullscreen)


def layout(view, w, h, scale, time_w=0, badge_w=0):
    """The parts' rectangles (x, y, w, h) in a w x h strip: {"buttons": [(action, icon, rect)], "badge", "text", "time"}."""
    pad, b = round(4 * scale), round(24 * scale)
    y = (h - b) // 2
    left, right = controls(view)
    out, x = [], pad
    for action, icon in left:
        out.append((action, icon, (x, y, b, b)))
        x += b
    badge = None
    if view.get("live") and badge_w:
        x += round(4 * scale)
        badge = (x, (h - round(16 * scale)) // 2, badge_w, round(16 * scale))
        x += badge_w
    rx = w - pad
    for action, icon in reversed(right):
        rx -= b
        out.append((action, icon, (rx, y, b, b)))
    tm = None
    if time_w:
        rx -= round(6 * scale)
        tm = (rx - time_w, 0, time_w, h)
        rx -= time_w
    gap = round(8 * scale)
    text = (x + gap, 0, max(0, rx - gap - (x + gap)), h)
    return {"buttons": out, "badge": badge, "text": text, "time": tm}


def hit(lay, x, y):
    """-> the action under (x, y), "text" (drag / double-click area) or None."""
    for action, _icon, (bx, by, bw, bh) in lay["buttons"]:
        if bx <= x < bx + bw and by <= y < by + bh:
            return action
    return "text"


def default_pos(w, h, work):
    l, t, r, b = work
    return r - w - MARGIN, b - h - MARGIN


def snap_pos(x, y, w, h, work):
    """Kept inside the work area; within SNAP px of an edge -> on it (MARGIN away)."""
    l, t, r, b = work
    x, y = max(l, min(int(x), r - w)), max(t, min(int(y), b - h))
    if x - l < SNAP:
        x = l + MARGIN
    elif r - (x + w) < SNAP:
        x = r - w - MARGIN
    if y - t < SNAP:
        y = t + MARGIN
    elif b - (y + h) < SNAP:
        y = b - h - MARGIN
    return x, y


def place(saved, w, h, works, primary):
    """The remembered spot when it's still fully on one screen's work area, else the default above the tray."""
    try:
        x, y = int(saved["x"]), int(saved["y"])
        for l, t, r, b in works:
            if l <= x and t <= y and x + w <= r and y + h <= b:
                return x, y
    except (TypeError, KeyError, ValueError):
        pass
    return default_pos(w, h, primary)


def strip_icon(kind, size):
    """Shapes for a glyph in a size x size square: [("poly", points)] / [("line", (x1, y1, x2, y2))] /
    [("rect", (x, y, w, h))] (rect = an outline)."""
    s = float(size)
    m = s * 0.28
    lo, hi, mid = m, s - m, s / 2
    if kind in ("play", "pause", "back", "forward"):
        return [("poly", p) for p in icon_polygons(kind, size)]
    if kind in ("prev", "next"):
        bar = s * 0.09
        if kind == "prev":
            return [("poly", [(lo, lo), (lo + bar, lo), (lo + bar, hi), (lo, hi)]), ("poly", [(hi, lo), (hi, hi), (lo + bar, mid)])]
        return [("poly", [(lo, lo), (hi - bar, mid), (lo, hi)]), ("poly", [(hi - bar, lo), (hi, lo), (hi, hi), (hi - bar, hi)])]
    if kind == "close":
        return [("line", (lo, lo, hi, hi)), ("line", (hi, lo, lo, hi))]
    if kind == "clone":
        d = (hi - lo) * 0.3
        return [("rect", (lo + d, lo, hi - lo - d, hi - lo - d)), ("rect", (lo, lo + d, hi - lo - d, hi - lo - d))]
    return []


def colors(settings):
    get = getattr(settings, "get", None) or (lambda k, d=None: d)
    pal = dict(THEMES.get(get("theme", "black"), THEMES["black"]))
    pal["accent"] = ACCENTS.get(get("accent", "purple"), ACCENTS["purple"])
    return pal


# ---------------------------------------------------------------- what the buttons do
def run_action(action, view, streams, music):
    """A strip button -> the player (on a worker thread: these talk to mpv / wait for the UI thread)."""
    if not view:
        return False
    if view["kind"] == "music":
        if action == "playpause":
            return music.toggle_pause()
        if action == "prev":
            return music.prev()
        if action == "next":
            return music.next()
        if action == "stop":
            return music.stop()
        return False
    if action in ("playpause", "back", "forward"):
        return streams.taskbar_action(action)
    if action == "popout":
        return streams.set_popout(True)
    if action == "stop" and view.get("sid"):
        return streams.close(view["sid"])
    return False


class Chooser:
    """Remembers which source started playing last (video / music), for pick()."""

    def __init__(self):
        self.prefer = None
        self._was = {"video": False, "music": False}

    def choose(self, video, music):
        for kind, v in (("video", video), ("music", music)):
            now = bool(v and not v["paused"])
            if now and not self._was[kind]:
                self.prefer = kind
            self._was[kind] = now
        return pick(video, music, self.prefer)


# ---------------------------------------------------------------- the window (Windows only)
WS_EX_TOOLWINDOW, WS_EX_TOPMOST, WS_EX_NOACTIVATE = 0x80, 0x8, 0x08000000
GWL_EXSTYLE = -20
SW_HIDE, SW_SHOWNOACTIVATE = 0, 4
SWP_NOSIZE, SWP_NOMOVE, SWP_NOACTIVATE = 0x1, 0x2, 0x10
HWND_TOPMOST = -1
QUNS_BUSY, QUNS_D3D_FULL, QUNS_PRESENTATION = 2, 3, 4


def _fullscreen_busy():
    """Another app is fullscreen (game / video / presentation): Windows' own "busy" state (what notifications use)."""
    try:
        st = ctypes.c_int(0)
        if ctypes.windll.shell32.SHQueryUserNotificationState(ctypes.byref(st)) == 0:
            return st.value in (QUNS_BUSY, QUNS_D3D_FULL, QUNS_PRESENTATION)
    except Exception:
        pass
    return False


def _app_in_front():
    """The foreground window is one of ours (the app, its pop-out / chat windows)."""
    try:
        u = ctypes.windll.user32
        fg = u.GetForegroundWindow()
        if not fg:
            return False
        pid = W.DWORD()
        u.GetWindowThreadProcessId(fg, ctypes.byref(pid))
        if pid.value != os.getpid():
            return False
        # the tray icon's hidden window / its menu are ours too: they don't count (the strip would blink)
        return bool(u.IsWindowVisible(fg)) and u.GetWindowTextLengthW(fg) > 0
    except Exception:
        return False


class MiniStrip:
    """get_views() -> (video view, music view) - cheap, on the UI thread once a second. on_action(action, view) and
    on_open() run on worker threads. Made + used on the main window's UI thread (install())."""

    def __init__(self, settings, get_views, on_action, on_open, log=None):
        self.settings = settings
        self.get_views = get_views
        self.on_action = on_action
        self.on_open = on_open
        self._log = log or (lambda *a, **k: None)
        self.form = None
        self.view = None
        self.chooser = Chooser()
        self._shown = False
        self._hover = None
        self._press = None
        self._drag = None
        self._scroll = 0.0
        self._lay = None
        self._scale = 1.0

    # ---- setup
    def install(self):
        import clr
        clr.AddReference("System.Windows.Forms")
        clr.AddReference("System.Drawing")
        from System import EventHandler
        from System.Drawing import Size, Point
        from System.Reflection import BindingFlags
        from System.Windows.Forms import Form, FormBorderStyle, FormStartPosition, Timer, Control, MouseEventHandler, PaintEventHandler

        f = Form()
        f.FormBorderStyle = getattr(FormBorderStyle, "None")
        f.ShowInTaskbar = False
        f.TopMost = True
        f.StartPosition = FormStartPosition.Manual
        f.Text = "Oshi Deck mini player"
        prop = clr.GetClrType(Control).GetProperty("DoubleBuffered", BindingFlags.NonPublic | BindingFlags.Instance)
        prop.SetValue(f, True, None)
        hwnd = int(f.Handle.ToInt64())
        self.form, self.hwnd = f, hwnd
        self._styles()
        self._scale = self._dpi_scale()
        w, h = round(BASE_W * self._scale), round(BASE_H * self._scale)
        f.Size = Size(w, h)
        x, y = place(self.settings.get("mini_strip_pos"), w, h, self._works(), self._primary())
        f.Location = Point(x, y)
        self._make_tools()

        f.Paint += PaintEventHandler(lambda s, e: self._safe(self._paint, e.Graphics))
        f.MouseDown += MouseEventHandler(lambda s, e: self._safe(self._down, e))
        f.MouseMove += MouseEventHandler(lambda s, e: self._safe(self._move, e))
        f.MouseUp += MouseEventHandler(lambda s, e: self._safe(self._up, e))
        f.MouseDoubleClick += MouseEventHandler(lambda s, e: self._safe(self._dbl, e))
        f.MouseLeave += EventHandler(lambda s, e: self._safe(self._leave))

        self.timer = Timer()
        self.timer.Interval = TICK_MS
        self.timer.Tick += EventHandler(lambda s, e: self._safe(self.refresh))
        self.scroller = Timer()
        self.scroller.Interval = SCROLL_MS
        self.scroller.Tick += EventHandler(lambda s, e: self._safe(self._scroll_step))
        self.timer.Start()
        self.refresh()
        return True

    def _styles(self):
        """Never takes the focus, no taskbar / Alt+Tab entry, on top (again if WinForms ever re-made the handle)."""
        u = ctypes.windll.user32
        u.GetWindowLongW.restype = ctypes.c_long
        self.hwnd = int(self.form.Handle.ToInt64())
        want = WS_EX_TOOLWINDOW | WS_EX_NOACTIVATE | WS_EX_TOPMOST
        cur = u.GetWindowLongW(self.hwnd, GWL_EXSTYLE)
        if cur & want != want:
            u.SetWindowLongW(self.hwnd, GWL_EXSTYLE, cur | want)

    def _dpi_scale(self):
        try:
            return (ctypes.windll.user32.GetDpiForWindow(self.hwnd) or 96) / 96.0
        except Exception:
            return 1.0

    def _make_tools(self):
        """Fonts + brushes made once (per scale / theme), not on every paint (the scroll repaints 25x a second)."""
        from System.Drawing import Color, Font, FontStyle, GraphicsUnit, Pen, SolidBrush, StringAlignment, StringFormat, StringFormatFlags
        for old in (getattr(self, "_tools", None) or {}).values():
            try:
                old.Dispose()
            except Exception:
                pass
        pal = colors(self.settings)
        col = lambda rgb: Color.FromArgb(255, *rgb)
        center = StringFormat()
        center.Alignment = center.LineAlignment = StringAlignment.Center
        vcenter = StringFormat()
        vcenter.LineAlignment = StringAlignment.Center
        nofmt = StringFormat(StringFormat.GenericTypographic)      # no padding around measured text
        nofmt.FormatFlags = nofmt.FormatFlags | StringFormatFlags.NoWrap | StringFormatFlags.MeasureTrailingSpaces
        nofmt.LineAlignment = StringAlignment.Center
        self._tools = {
            "f_b": Font("Segoe UI", 9.0, FontStyle.Bold, GraphicsUnit.Point),
            "f_r": Font("Segoe UI", 9.0, FontStyle.Regular, GraphicsUnit.Point),
            "f_s": Font("Segoe UI", 7.0, FontStyle.Bold, GraphicsUnit.Point),
            "text": SolidBrush(col(pal["text"])), "dim": SolidBrush(col(pal["dim"])), "hover": SolidBrush(col(pal["hover"])),
            "live": SolidBrush(col(LIVE_RED)), "white": SolidBrush(Color.White),
            "border": Pen(col(pal["border"])), "icon": Pen(col(pal["text"]), max(1.2, 1.4 * self._scale)),
            "center": center, "vcenter": vcenter, "nowrap": nofmt,
        }
        self._pal = pal
        self._tools_key = (pal.get("bg"), pal.get("accent"), self._scale)

    def _safe(self, fn, *a):
        try:
            return fn(*a)
        except Exception as e:
            if not getattr(self, "_logged", False):
                self._logged = True
                self._log("app", "warning", f"Mini player strip: {e}")

    def _works(self):
        from System.Windows.Forms import Screen
        return [(s.WorkingArea.Left, s.WorkingArea.Top, s.WorkingArea.Right, s.WorkingArea.Bottom) for s in Screen.AllScreens]

    def _primary(self):
        from System.Windows.Forms import Screen
        a = Screen.PrimaryScreen.WorkingArea
        return a.Left, a.Top, a.Right, a.Bottom

    def _work_of(self):
        from System.Windows.Forms import Screen
        a = Screen.FromHandle(self.form.Handle).WorkingArea
        return a.Left, a.Top, a.Right, a.Bottom

    # ---- state (once a second)
    def refresh(self):
        scale = self._dpi_scale()
        if abs(scale - self._scale) > 0.01:               # moved to a screen with other scaling
            from System.Drawing import Size
            self._scale = scale
            self.form.Size = Size(round(BASE_W * scale), round(BASE_H * scale))
            self._make_tools()
            self.form.Invalidate()
        pal = colors(self.settings)
        if (pal.get("bg"), pal.get("accent"), self._scale) != self._tools_key:        # theme changed
            self._make_tools()
            self.form.Invalidate()
        self._styles()
        video, music = self.get_views()
        view = self.chooser.choose(video, music)
        show = should_show(self.settings.get("mini_strip", True), view, _app_in_front(), _fullscreen_busy())
        if view != self.view:
            if not view or not self.view or (view.get("title"), view.get("kind")) != (self.view.get("title"), self.view.get("kind")):
                self._scroll = 0.0
            self.view = view
            if show:
                self.form.Invalidate()
        u = ctypes.windll.user32
        if show and not self._shown:
            self._shown = True
            u.ShowWindow(self.hwnd, SW_SHOWNOACTIVATE)
            u.SetWindowPos(self.hwnd, HWND_TOPMOST, 0, 0, 0, 0, SWP_NOSIZE | SWP_NOMOVE | SWP_NOACTIVATE)
            self.form.Invalidate()
        elif not show and self._shown:
            self._shown = False
            self._drag = self._press = self._hover = None
            self.scroller.Stop()
            u.ShowWindow(self.hwnd, SW_HIDE)

    # ---- painting
    def _paint(self, g):
        from System import Array
        from System.Drawing import Color, PointF, Rectangle, RectangleF
        from System.Drawing.Drawing2D import SmoothingMode
        from System.Drawing.Text import TextRenderingHint
        view, T, pal = self.view, self._tools, self._pal
        w, h, sc = self.form.ClientSize.Width, self.form.ClientSize.Height, self._scale
        g.SmoothingMode = SmoothingMode.AntiAlias
        g.TextRenderingHint = TextRenderingHint.ClearTypeGridFit
        g.Clear(Color.FromArgb(255, *pal["bg"]))
        g.DrawRectangle(T["border"], 0, 0, w - 1, h - 1)
        if not view:
            return
        f_b, f_r, f_s = T["f_b"], T["f_r"], T["f_s"]
        tt = time_text(view)
        time_w = int(g.MeasureString(tt, f_r).Width) + 2 if tt else 0
        badge_w = int(g.MeasureString("LIVE", f_s).Width + 6 * sc) if view.get("live") else 0
        lay = layout(view, w, h, sc, time_w, badge_w)
        self._lay = lay
        white, dim, pen = T["text"], T["dim"], T["icon"]
        for action, icon, (bx, by, bw, bh) in lay["buttons"]:
            if self._hover == action or self._press == action:
                g.FillRectangle(T["hover"], bx, by, bw, bh)
            for kind, data in strip_icon(icon, bw):
                if kind == "poly":
                    g.FillPolygon(white, Array[PointF]([PointF(bx + px, by + py) for px, py in data]))
                elif kind == "line":
                    g.DrawLine(pen, bx + data[0], by + data[1], bx + data[2], by + data[3])
                elif kind == "rect":
                    g.DrawRectangle(pen, bx + data[0], by + data[1], data[2], data[3])
        if lay["badge"]:
            bx, by, bw, bh = lay["badge"]
            g.FillRectangle(T["live"], bx, by, bw, bh)
            g.DrawString("LIVE", f_s, T["white"], RectangleF(bx, by, bw, bh), T["center"])
        if lay["time"]:
            tx, ty, tw, th = lay["time"]
            g.DrawString(tt, f_r, dim, RectangleF(tx, ty, tw, th), T["vcenter"])
        tx, ty, tw, th = lay["text"]
        if tw <= 0:
            return
        name, title = view.get("name") or "", view.get("title") or ""
        nofmt = T["nowrap"]
        nw = g.MeasureString(name, f_b, 10000, nofmt).Width if name else 0
        sep = "  ·  " if name and title else ""
        rest = sep + title
        full = nw + (g.MeasureString(rest, f_r, 10000, nofmt).Width if rest else 0)
        self._overflow = full > tw
        g.SetClip(Rectangle(tx, ty, tw, th))
        x0 = tx - (self._scroll if self._overflow else 0)
        if name:
            g.DrawString(name, f_b, white, RectangleF(x0, ty, nw + 4, th), nofmt)
        if rest:
            g.DrawString(rest, f_r, dim, RectangleF(x0 + nw, ty, full - nw + 8, th), nofmt)
        if self._overflow:                        # fade the cut-off end into the background
            from System.Drawing.Drawing2D import LinearGradientBrush, WrapMode
            fw = round(24 * sc)
            bg = pal["bg"]
            fade = LinearGradientBrush(Rectangle(tx + tw - fw - 1, ty, fw + 1, th), Color.FromArgb(0, *bg), Color.FromArgb(255, *bg), 0.0)
            fade.WrapMode = WrapMode.TileFlipX            # no hard 1 px line at the gradient's start
            g.FillRectangle(fade, tx + tw - fw, ty, fw, th)
            fade.Dispose()
        g.ResetClip()
        self._loop_w = full + 40 * sc

    def _scroll_step(self):
        if not getattr(self, "_overflow", False):
            self.scroller.Stop()
            return
        self._scroll += SCROLL_PX * self._scale
        if self._scroll > getattr(self, "_loop_w", 0):
            self._scroll = -float(self._lay["text"][2]) if self._lay else 0.0
        self.form.Invalidate()

    # ---- mouse
    def _down(self, e):
        if not self._lay:
            return
        what = hit(self._lay, e.X, e.Y)
        if what == "text":
            from System.Windows.Forms import Cursor
            p = Cursor.Position
            self._drag = (p.X, p.Y, self.form.Left, self.form.Top, False)
        else:
            self._press = what
            self.form.Invalidate()

    def _move(self, e):
        if self._drag:
            from System.Windows.Forms import Cursor
            p = Cursor.Position
            sx, sy, fx, fy, moved = self._drag
            dx, dy = p.X - sx, p.Y - sy
            if moved or abs(dx) + abs(dy) > 3:
                from System.Drawing import Point
                self._drag = (sx, sy, fx, fy, True)
                self.form.Location = Point(fx + dx, fy + dy)
            return
        what = hit(self._lay, e.X, e.Y) if self._lay else None
        hov = None if what == "text" else what
        if hov != self._hover:
            self._hover = hov
            self.form.Invalidate()
        if getattr(self, "_overflow", False) and not self.scroller.Enabled:
            self.scroller.Start()

    def _up(self, e):
        if self._drag:
            moved = self._drag[4]
            self._drag = None
            if moved:
                from System.Drawing import Point
                x, y = snap_pos(self.form.Left, self.form.Top, self.form.Width, self.form.Height, self._work_of())
                self.form.Location = Point(x, y)
                pos = {"x": int(x), "y": int(y)}
                threading.Thread(target=lambda: self.settings.update({"mini_strip_pos": pos}), daemon=True).start()
            return
        pressed, self._press = self._press, None
        if pressed:
            self.form.Invalidate()
        if pressed and self._lay and hit(self._lay, e.X, e.Y) == pressed:
            view = self.view
            threading.Thread(target=self._act, args=(pressed, view), name="strip-action", daemon=True).start()

    def _act(self, action, view):
        try:
            self.on_action(action, view)
        except Exception as e:
            self._log("app", "warning", f"Mini player strip: {e}")
        if self.form is not None:
            try:
                from System import Action
                self.form.BeginInvoke(Action(lambda: self._safe(self.refresh)))
            except Exception:
                pass

    def _dbl(self, e):
        if self._lay and hit(self._lay, e.X, e.Y) == "text":
            self._drag = None
            threading.Thread(target=self.on_open, name="strip-open", daemon=True).start()

    def _leave(self):
        self._hover = None
        self.scroller.Stop()
        self._scroll = 0.0
        if self.form is not None:
            self.form.Invalidate()

"""Docks a chat window to the left side of a stream's mpv window.

The chat sits flush against mpv's left edge at the same height and follows it when mpv is moved
or resized (mpv's position is checked ~30 times a second - negligible CPU). It hides while mpv is
minimized or fullscreen and closes when mpv closes. If mpv is against the left edge of the
screen, the chat docks on its right instead. Dragging the chat's edge changes its width, which is
remembered.
"""
import ctypes
import threading
import time
from ctypes import wintypes

_u = ctypes.windll.user32
_dwm = ctypes.windll.dwmapi
_u.GetForegroundWindow.restype = wintypes.HWND
_u.MonitorFromWindow.restype = wintypes.HANDLE
_u.MonitorFromWindow.argtypes = (wintypes.HWND, wintypes.DWORD)
_u.SetWindowPos.argtypes = (wintypes.HWND, wintypes.HWND, ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int,
                            wintypes.UINT)
_u.ShowWindowAsync.argtypes = (wintypes.HWND, ctypes.c_int)
_u.GetWindowRect.argtypes = (wintypes.HWND, ctypes.POINTER(wintypes.RECT))
_dwm.DwmGetWindowAttribute.argtypes = (wintypes.HWND, wintypes.DWORD, ctypes.c_void_p, wintypes.DWORD)

SWP_NOSIZE, SWP_NOMOVE, SWP_NOZORDER, SWP_NOACTIVATE, SWP_ASYNC = 0x1, 0x2, 0x4, 0x10, 0x4000
SW_HIDE, SW_SHOWNOACTIVATE = 0, 4
DWMWA_EXTENDED_FRAME_BOUNDS = 9


class _MonitorInfo(ctypes.Structure):
    _fields_ = [("cbSize", wintypes.DWORD), ("rcMonitor", wintypes.RECT), ("rcWork", wintypes.RECT),
                ("dwFlags", wintypes.DWORD)]


def _frame(hwnd):
    """Visible bounds (without the invisible resize borders Windows 10/11 add)."""
    r = wintypes.RECT()
    if _dwm.DwmGetWindowAttribute(wintypes.HWND(hwnd), DWMWA_EXTENDED_FRAME_BOUNDS, ctypes.byref(r),
                                  ctypes.sizeof(r)) != 0:
        _u.GetWindowRect(wintypes.HWND(hwnd), ctypes.byref(r))
    return r.left, r.top, r.right, r.bottom


def _window_rect(hwnd):
    r = wintypes.RECT()
    _u.GetWindowRect(wintypes.HWND(hwnd), ctypes.byref(r))
    return r.left, r.top, r.right, r.bottom


def _monitor(hwnd):
    mi = _MonitorInfo()
    mi.cbSize = ctypes.sizeof(mi)
    _u.GetMonitorInfoW.argtypes = (wintypes.HANDLE, ctypes.POINTER(_MonitorInfo))
    _u.GetMonitorInfoW(_u.MonitorFromWindow(wintypes.HWND(hwnd), 2), ctypes.byref(mi))
    m, w = mi.rcMonitor, mi.rcWork
    return (m.left, m.top, m.right, m.bottom), (w.left, w.top, w.right, w.bottom)


def _fully_on_screen(left, top, right, bottom):
    """True if the rectangle lies completely inside one monitor's work area (taskbar excluded)."""
    _u.MonitorFromRect.restype = wintypes.HANDLE
    _u.MonitorFromRect.argtypes = (ctypes.POINTER(wintypes.RECT), wintypes.DWORD)
    r = wintypes.RECT(int(left), int(top), int(right), int(bottom))
    mon = _u.MonitorFromRect(ctypes.byref(r), 0)          # MONITOR_DEFAULTTONULL
    if not mon:
        return False
    mi = _MonitorInfo()
    mi.cbSize = ctypes.sizeof(mi)
    _u.GetMonitorInfoW.argtypes = (wintypes.HANDLE, ctypes.POINTER(_MonitorInfo))
    _u.GetMonitorInfoW(mon, ctypes.byref(mi))
    w = mi.rcWork
    return left >= w.left - 2 and top >= w.top - 2 and right <= w.right + 2 and bottom <= w.bottom + 2


def dock_x(mpv_frame, width):
    """Left of mpv if that is fully on a screen, else right of it, else inside mpv's left edge."""
    left, top, right, bottom = mpv_frame
    if _fully_on_screen(left - width, top, left, bottom):
        return left - width
    if _fully_on_screen(right, top, right + width, bottom):
        return right
    return left


HWND_TOPMOST, HWND_NOTOPMOST = -1, -2
GW_HWNDPREV = 3


def raise_above(hwnd):
    """Bring a window to the front without activating it. Windows refuses a plain "move to top"
    from a background app, but allows toggling always-on-top - which leaves it at the top."""
    flags = SWP_NOMOVE | SWP_NOSIZE | SWP_NOACTIVATE
    _u.SetWindowPos(wintypes.HWND(hwnd), wintypes.HWND(HWND_TOPMOST), 0, 0, 0, 0, flags)
    _u.SetWindowPos(wintypes.HWND(hwnd), wintypes.HWND(HWND_NOTOPMOST), 0, 0, 0, 0, flags)


def keep_above(win, below):
    """Keep `win` directly above `below` in the window stack, without jumping above other apps:
    if something else got between them, slot `win` back in right above `below`."""
    _u.GetWindow.restype = wintypes.HWND
    prev = _u.GetWindow(wintypes.HWND(below), GW_HWNDPREV)
    if prev == win:
        return
    _u.GetWindowLongW.restype = ctypes.c_long
    if not prev or _u.GetWindowLongW(wintypes.HWND(prev), -20) & 0x8:      # WS_EX_TOPMOST above it
        raise_above(win)                     # `below` is the top normal window: go to the top
    else:
        _u.SetWindowPos(wintypes.HWND(win), wintypes.HWND(prev), 0, 0, 0, 0,
                        SWP_NOMOVE | SWP_NOSIZE | SWP_NOACTIVATE)


def dark_frame(hwnd):
    """Dark window border instead of the white line Windows draws on a frame without a title bar."""
    attrs = ((20, 1),                       # DWMWA_USE_IMMERSIVE_DARK_MODE
             (34, 0x000F0F0F),              # DWMWA_BORDER_COLOR (COLORREF 0x00BBGGRR)
             (35, 0x000F0F0F))              # DWMWA_CAPTION_COLOR
    for attr, value in attrs:
        v = wintypes.DWORD(value)
        _dwm.DwmSetWindowAttribute(wintypes.HWND(hwnd), attr, ctypes.byref(v), ctypes.sizeof(v))


def _dpi_aware_thread():
    """Work in real pixels: window frames from DWM are never scaled, so everything else must match."""
    try:
        _u.SetThreadDpiAwarenessContext(ctypes.c_void_p(-4))   # PER_MONITOR_AWARE_V2
    except Exception:
        pass


def find_main_window(pid):
    """The visible top-level window of a process (mpv's video window)."""
    found = []

    def cb(h, _):
        p = wintypes.DWORD()
        _u.GetWindowThreadProcessId(h, ctypes.byref(p))
        if p.value == pid and (_u.IsWindowVisible(h) or _u.IsIconic(h)) and _u.GetWindow(h, 4) == 0:   # no owner
            r = _window_rect(h)
            if r[2] - r[0] > 100 or _u.IsIconic(h):
                found.append(h)
        return True
    _u.EnumWindows(ctypes.WINFUNCTYPE(ctypes.c_bool, wintypes.HWND, wintypes.LPARAM)(cb), 0)
    return found[0] if found else None


class ChatDock:
    def __init__(self, app, chat_window, session_ref, close_chat):
        self.app = app
        self.win = chat_window
        self.session_ref = session_ref        # fn -> the stream session (or None once it's gone)
        self.close_chat = close_chat
        self.stop = False

    def start(self):
        threading.Thread(target=self._run, name="chat-dock", daemon=True).start()

    def _chat_hwnd(self):
        for _ in range(200):
            try:
                if self.win.native is not None:
                    return int(self.win.native.Handle.ToInt64())
            except Exception:
                pass
            time.sleep(0.05)
        return None

    def _current_handle(self):
        """The chat form's handle now (it changes if WinForms recreates the window), or None if closed."""
        from System import Func
        try:
            form = self.win.native
            if form is None or form.IsDisposed:
                return None
            return int(form.Invoke(Func[object](lambda: form.Handle.ToInt64())))
        except Exception:
            return None

    def _style_as_panel(self, hwnd):
        """No title bar, resizable border, no taskbar button - done with window styles directly.
        (Changing the WinForms border style instead makes WinForms recreate the window, and the
        browser control inside stays attached to the destroyed one and draws nothing.)"""
        GWL_STYLE, GWL_EXSTYLE = -16, -20
        WS_CAPTION, WS_SYSMENU, WS_MINIMIZEBOX, WS_MAXIMIZEBOX, WS_THICKFRAME = 0xC00000, 0x80000, 0x20000, 0x10000, 0x40000
        WS_EX_TOOLWINDOW, WS_EX_APPWINDOW = 0x80, 0x40000
        _u.GetWindowLongW.restype = ctypes.c_long
        style = _u.GetWindowLongW(wintypes.HWND(hwnd), GWL_STYLE)
        style = (style & ~(WS_CAPTION | WS_SYSMENU | WS_MINIMIZEBOX | WS_MAXIMIZEBOX)) | WS_THICKFRAME
        _u.SetWindowLongW(wintypes.HWND(hwnd), GWL_STYLE, ctypes.c_long(style))
        ex = _u.GetWindowLongW(wintypes.HWND(hwnd), GWL_EXSTYLE)
        ex = (ex | WS_EX_TOOLWINDOW) & ~WS_EX_APPWINDOW
        _u.SetWindowLongW(wintypes.HWND(hwnd), GWL_EXSTYLE, ctypes.c_long(ex))
        _u.SetWindowPos(wintypes.HWND(hwnd), None, 0, 0, 0, 0,
                        SWP_NOMOVE | SWP_NOSIZE | SWP_NOZORDER | SWP_NOACTIVATE | 0x20)   # SWP_FRAMECHANGED
        # the taskbar only drops the button after the window is hidden and shown again
        _u.ShowWindow(wintypes.HWND(hwnd), SW_HIDE)
        _u.ShowWindow(wintypes.HWND(hwnd), SW_SHOWNOACTIVATE)

    def _run(self):
        _dpi_aware_thread()
        chat = self._chat_hwnd()           # wait for the window to exist
        if not chat:
            return
        self._style_as_panel(chat)
        self.app.log("chat", "info", f"dock: chat window handle = {chat}")
        if not chat:
            return
        dark_frame(chat)
        width = int((self.app.settings.get("chat_dock") or {}).get("width") or 0) or 380
        mpv = None
        shown = False
        last_set = None
        deadline = time.time() + 90          # mpv can take a moment to open its window
        while not self.stop:
            time.sleep(0.033)
            sess = self.session_ref()
            pid = sess.player_pid() if sess else None
            if mpv is None or not _u.IsWindow(wintypes.HWND(mpv)):
                if mpv is not None or (pid is None and time.time() > deadline) or sess is None:
                    break                    # mpv (or the whole stream) was closed
                mpv = find_main_window(pid) if pid else None
                if mpv:
                    self.app.log("chat", "info", f"dock: player pid {pid}, window {mpv}")
                continue
            try:
                if not _u.IsWindow(wintypes.HWND(chat)):
                    chat = self._current_handle()
                    if not chat:
                        return               # chat window closed by the user
                    self._style_as_panel(chat)
                    dark_frame(chat)
                    last_set, shown = None, False
                m = _frame(mpv)
                monitor, _work = _monitor(mpv)
                hidden = bool(_u.IsIconic(wintypes.HWND(mpv))) or not _u.IsWindowVisible(wintypes.HWND(mpv)) \
                    or m == monitor          # minimized, hidden or fullscreen
                if hidden:
                    if shown:
                        _u.ShowWindowAsync(wintypes.HWND(chat), SW_HIDE)
                        shown = False
                    continue
                # the user dragged the chat's edge: keep the new width
                cf = _frame(chat)
                if last_set and shown and abs((cf[2] - cf[0]) - width) > 3 and ctypes.windll.user32.GetAsyncKeyState(1) & 0x8000:
                    width = max(250, cf[2] - cf[0])
                    self.app.settings.data["chat_dock"] = {"width": width}
                # place: left of mpv, or right of it if there's no room on the left
                height = m[3] - m[1]
                x = dock_x(m, width)
                want = (x, m[1], width, height)
                if want != last_set:
                    wr = _window_rect(chat)
                    l, t = cf[0] - wr[0], cf[1] - wr[1]
                    r, b = wr[2] - cf[2], wr[3] - cf[3]
                    _u.SetWindowPos(wintypes.HWND(chat), None, x - l, m[1] - t, width + l + r, height + t + b,
                                    SWP_NOZORDER | SWP_NOACTIVATE | SWP_ASYNC)
                    last_set = want
                if not shown:
                    _u.ShowWindowAsync(wintypes.HWND(chat), SW_SHOWNOACTIVATE)
                    shown = True
                # when mpv comes to the front, bring the chat up with it
                keep_above(chat, mpv)
            except Exception as e:
                if not getattr(self, "_logged", False):
                    self._logged = True
                    self.app.log("chat", "warning", f"dock: {e!r}")
                continue
        self.close_chat()

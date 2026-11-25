"""Frameless look, native behaviour for the main window.

pywebview's frameless window is a WinForms form without any frame styles, so Windows treats it as
a plain popup: no drag-to-top maximize, no edge/corner snapping, no Win+arrow keys, and a
"maximize" that would cover the taskbar. This gives the window the normal styles (caption, sizing
border, minimize/maximize box) and then hides the frame Windows would draw for them by making the
whole window client area (WM_NCCALCSIZE). The app keeps drawing its own Twitch-GUI title bar; a
mousedown on it is handed to Windows as a caption drag (system.native_drag), so Windows does the
moving and all its snapping. Maximized, the window is fitted to the monitor's work area (taskbar
stays visible).
"""
import ctypes
from ctypes import wintypes

_u = ctypes.windll.user32
_c = ctypes.windll.comctl32

GWL_STYLE = -16
WS_CAPTION, WS_THICKFRAME, WS_SYSMENU = 0x00C00000, 0x00040000, 0x00080000
WS_MINIMIZEBOX, WS_MAXIMIZEBOX = 0x00020000, 0x00010000
SWP_NOSIZE, SWP_NOMOVE, SWP_NOZORDER, SWP_NOACTIVATE, SWP_FRAMECHANGED = 0x1, 0x2, 0x4, 0x10, 0x20
WM_SIZE, WM_NCCALCSIZE, WM_NCACTIVATE, WM_NCDESTROY = 0x0005, 0x0083, 0x0086, 0x0082
SIZE_RESTORED, SIZE_MINIMIZED, SIZE_MAXIMIZED = 0, 1, 2
SW_MAXIMIZE, SW_RESTORE = 3, 9
MONITOR_DEFAULTTONEAREST = 2

LRESULT = ctypes.c_ssize_t
SUBCLASSPROC = ctypes.WINFUNCTYPE(LRESULT, wintypes.HWND, wintypes.UINT, ctypes.c_size_t, ctypes.c_ssize_t,
                                  ctypes.c_size_t, ctypes.c_size_t)
_c.SetWindowSubclass.argtypes = [wintypes.HWND, SUBCLASSPROC, ctypes.c_size_t, ctypes.c_size_t]
_c.DefSubclassProc.argtypes = [wintypes.HWND, wintypes.UINT, ctypes.c_size_t, ctypes.c_ssize_t]
_c.DefSubclassProc.restype = LRESULT
_u.GetWindowLongPtrW.restype = ctypes.c_ssize_t
_u.GetWindowLongPtrW.argtypes = [wintypes.HWND, ctypes.c_int]
_u.SetWindowLongPtrW.restype = ctypes.c_ssize_t
_u.SetWindowLongPtrW.argtypes = [wintypes.HWND, ctypes.c_int, ctypes.c_ssize_t]
_u.MonitorFromWindow.restype = wintypes.HMONITOR


class NCCALCSIZE_PARAMS(ctypes.Structure):
    _fields_ = [("rgrc", wintypes.RECT * 3), ("lppos", ctypes.c_void_p)]


class MONITORINFO(ctypes.Structure):
    _fields_ = [("cbSize", wintypes.DWORD), ("rcMonitor", wintypes.RECT), ("rcWork", wintypes.RECT),
                ("dwFlags", wintypes.DWORD)]


class NativeFrame:
    def __init__(self, hwnd, on_maximized=None):
        self.hwnd = hwnd
        self.on_maximized = on_maximized      # fn(bool) when the maximized state changes (UI thread!)
        self._max = None
        self._min_from_max = False            # minimized while maximized: restore maximized again
        self._proc = SUBCLASSPROC(self._wndproc)   # keep a reference: Windows calls it

    def install(self):
        """Call on the window's UI thread."""
        h = wintypes.HWND(self.hwnd)
        style = _u.GetWindowLongPtrW(h, GWL_STYLE)
        style |= WS_CAPTION | WS_THICKFRAME | WS_SYSMENU | WS_MINIMIZEBOX | WS_MAXIMIZEBOX
        _u.SetWindowLongPtrW(h, GWL_STYLE, style)
        _c.SetWindowSubclass(h, self._proc, 0x59545347, 0)       # "YTSG"
        _u.SetWindowPos(h, None, 0, 0, 0, 0,
                        SWP_NOMOVE | SWP_NOSIZE | SWP_NOZORDER | SWP_NOACTIVATE | SWP_FRAMECHANGED)

    def maximized(self):
        return bool(_u.IsZoomed(wintypes.HWND(self.hwnd)))

    def set_maximized(self, on):
        # async: safe from any thread, never waits for the UI thread
        _u.ShowWindowAsync(wintypes.HWND(self.hwnd), SW_MAXIMIZE if on else SW_RESTORE)

    def _wndproc(self, hwnd, msg, wp, lp, uid, ref):
        try:
            if msg == WM_NCCALCSIZE and wp:
                if _u.IsZoomed(hwnd):
                    # maximized windows overhang the screen by the (hidden) frame: fit the work area
                    mi = MONITORINFO()
                    mi.cbSize = ctypes.sizeof(MONITORINFO)
                    if _u.GetMonitorInfoW(_u.MonitorFromWindow(hwnd, MONITOR_DEFAULTTONEAREST), ctypes.byref(mi)):
                        NCCALCSIZE_PARAMS.from_address(lp).rgrc[0] = mi.rcWork
                return 0                       # the whole window is client area: no Windows frame
            if msg == WM_NCACTIVATE:
                # don't let Windows repaint a (hidden) frame on focus changes
                return _c.DefSubclassProc(hwnd, msg, wp, -1)
            if msg == WM_SIZE and wp == SIZE_MINIMIZED:
                self._min_from_max = bool(self._max)
            elif msg == WM_SIZE and wp == SIZE_RESTORED and self._min_from_max:
                # restored from the taskbar / tray / Alt+Tab: it was maximized, so maximize again
                # (WinForms brings a borderless form back at its normal size)
                self._min_from_max = False
                _u.ShowWindowAsync(hwnd, SW_MAXIMIZE)
                return _c.DefSubclassProc(hwnd, msg, wp, lp)
            if msg == WM_SIZE and wp in (SIZE_RESTORED, SIZE_MAXIMIZED):
                m = wp == SIZE_MAXIMIZED
                if m != self._max:
                    self._max = m
                    if self.on_maximized:
                        self.on_maximized(m)
        except Exception:
            pass
        return _c.DefSubclassProc(hwnd, msg, wp, lp)

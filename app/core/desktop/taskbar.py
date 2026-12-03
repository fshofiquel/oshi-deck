"""Taskbar thumbnail buttons for the app's main window: back 10 s / play-pause / forward 10 s for the video playing
in the app (the watch page / pop-out). Windows' ITaskbarList3 (COM, called through its vtable with ctypes - no
comtypes): ThumbBarAddButtons once the taskbar button exists ("TaskbarButtonCreated"), ThumbBarUpdateButtons when
the state changes. Clicks come to the main window as WM_COMMAND (HIWORD = THBN_CLICKED): the window is subclassed
(SetWindowSubclass, its own id next to nativeframe's) and every other message goes on to the original procedure.

The pure parts (button_specs, command_action, icon_polygons) and the Taskbar class run with fakes in the tests; a
failing COM call never stops the app - it's logged once and the buttons just don't show.
"""
import ctypes
import threading
from ctypes import wintypes as W

BTN_BACK, BTN_PLAY, BTN_FORWARD = 0x4F01, 0x4F02, 0x4F03
ACTIONS = {BTN_BACK: "back", BTN_PLAY: "playpause", BTN_FORWARD: "forward"}
WM_COMMAND = 0x0111
THBN_CLICKED = 0x1800
THB_ICON, THB_TOOLTIP, THB_FLAGS = 0x2, 0x4, 0x8
THBF_ENABLED, THBF_DISABLED, THBF_HIDDEN = 0x0, 0x1, 0x8
SUBCLASS_ID = 0x54424254                      # "TBBT" (nativeframe uses its own id)
CLSID_TASKBARLIST = "{56FDF344-FD6D-11d0-958A-006097C9A090}"
IID_ITASKBARLIST3 = "{EA1AFB91-9E28-4B86-90E9-9E9F8A5EEFAF}"
# ITaskbarList3 vtable slots (IUnknown 0-2, ITaskbarList 3-7, ITaskbarList2 8, ITaskbarList3 9-)
V_RELEASE, V_HRINIT, V_ADD_BUTTONS, V_UPDATE_BUTTONS = 2, 3, 15, 16


def button_specs(state):
    """StreamManager.player_state() (or None) -> [(id, icon kind, tooltip, flags)] for the three buttons.
    Nothing plays in the app -> all hidden; a live stream -> back / forward disabled (nothing to seek)."""
    if not state:
        return [(BTN_BACK, "back", "Back 10 seconds", THBF_HIDDEN),
                (BTN_PLAY, "pause", "Pause", THBF_HIDDEN),
                (BTN_FORWARD, "forward", "Forward 10 seconds", THBF_HIDDEN)]
    seek = THBF_ENABLED if state.get("vod") else THBF_DISABLED
    paused = bool(state.get("paused"))
    return [(BTN_BACK, "back", "Back 10 seconds", seek),
            (BTN_PLAY, "play" if paused else "pause", "Play" if paused else "Pause", THBF_ENABLED),
            (BTN_FORWARD, "forward", "Forward 10 seconds", seek)]


def command_action(wparam):
    """A WM_COMMAND's wParam -> "back" / "playpause" / "forward" when it's one of our buttons, else None."""
    try:
        wp = int(wparam)
    except (TypeError, ValueError):
        return None
    if (wp >> 16) & 0xFFFF != THBN_CLICKED:
        return None
    return ACTIONS.get(wp & 0xFFFF)


def icon_polygons(kind, size):
    """The icon shapes (filled polygons of (x, y) points) in a size x size square, with a small margin."""
    s = float(size)
    m = s * 0.18
    lo, hi, mid = m, s - m, s / 2
    if kind == "play":
        return [[(lo + s * 0.08, lo), (hi, mid), (lo + s * 0.08, hi)]]
    if kind == "pause":
        w = (hi - lo) * 0.34
        return [[(lo, lo), (lo + w, lo), (lo + w, hi), (lo, hi)],
                [(hi - w, lo), (hi, lo), (hi, hi), (hi - w, hi)]]
    if kind == "back":                  # two triangles pointing left (rewind)
        return [[(mid, lo), (mid, hi), (lo, mid)], [(hi, lo), (hi, hi), (mid, mid)]]
    if kind == "forward":
        return [[(lo, lo), (mid, mid), (lo, hi)], [(mid, lo), (hi, mid), (mid, hi)]]
    return []


class THUMBBUTTON(ctypes.Structure):
    _fields_ = [("dwMask", W.DWORD), ("iId", W.UINT), ("iBitmap", W.UINT), ("hIcon", W.HICON),
                ("szTip", W.WCHAR * 260), ("dwFlags", W.DWORD)]


class GUID(ctypes.Structure):
    _fields_ = [("Data1", W.DWORD), ("Data2", W.WORD), ("Data3", W.WORD), ("Data4", ctypes.c_ubyte * 8)]


class _Com:
    """ITaskbarList3 through its vtable. Every call on the window's UI thread (an STA)."""

    def __init__(self):
        self._ptr = None

    @staticmethod
    def _guid(text):
        g = GUID()
        hr = ctypes.windll.ole32.CLSIDFromString(ctypes.c_wchar_p(text), ctypes.byref(g))
        if hr != 0:
            raise OSError(f"CLSIDFromString {hr:#x}")
        return g

    def _call(self, slot, argtypes, *args):
        obj = self._ptr.value
        vtbl = ctypes.cast(obj, ctypes.POINTER(ctypes.c_void_p))[0]
        fn = ctypes.cast(vtbl, ctypes.POINTER(ctypes.c_void_p))[slot]
        proto = ctypes.WINFUNCTYPE(ctypes.c_long, ctypes.c_void_p, *argtypes)
        return proto(fn)(obj, *args) & 0xFFFFFFFF

    def ensure(self):
        if self._ptr is not None:
            return
        ole32 = ctypes.windll.ole32
        ole32.CoInitialize(None)                 # the UI thread is an STA already: S_FALSE, harmless
        clsid, iid = self._guid(CLSID_TASKBARLIST), self._guid(IID_ITASKBARLIST3)
        ptr = ctypes.c_void_p()
        hr = ole32.CoCreateInstance(ctypes.byref(clsid), None, 1, ctypes.byref(iid), ctypes.byref(ptr)) & 0xFFFFFFFF
        if hr != 0 or not ptr.value:
            raise OSError(f"CoCreateInstance(TaskbarList) {hr:#x}")
        self._ptr = ptr
        hr = self._call(V_HRINIT, ())
        if hr != 0:
            self._ptr = None
            raise OSError(f"ITaskbarList3.HrInit {hr:#x}")

    def _buttons(self, buttons):
        arr = (THUMBBUTTON * len(buttons))()
        for i, (bid, hicon, tip, flags) in enumerate(buttons):
            arr[i].dwMask = THB_ICON | THB_TOOLTIP | THB_FLAGS
            arr[i].iId = bid
            arr[i].hIcon = hicon or None
            arr[i].szTip = tip[:259]
            arr[i].dwFlags = flags
        return arr

    def add(self, hwnd, buttons):
        self.ensure()
        arr = self._buttons(buttons)
        return self._call(V_ADD_BUTTONS, (W.HWND, W.UINT, ctypes.c_void_p), hwnd, len(buttons), ctypes.addressof(arr))

    def update(self, hwnd, buttons):
        self.ensure()
        arr = self._buttons(buttons)
        return self._call(V_UPDATE_BUTTONS, (W.HWND, W.UINT, ctypes.c_void_p), hwnd, len(buttons),
                          ctypes.addressof(arr))


def _make_icon(kind, size=None):
    """A white glyph on transparent as an HICON (System.Drawing; on the UI thread)."""
    import clr
    clr.AddReference("System.Drawing")          # loaded by pywebview already; harmless again
    from System import Array
    from System.Drawing import Bitmap, Color, Graphics, PointF, SolidBrush
    from System.Drawing.Drawing2D import SmoothingMode
    if not size:
        size = ctypes.windll.user32.GetSystemMetrics(49) or 16        # SM_CXSMICON
    bmp = Bitmap(size, size)
    g = Graphics.FromImage(bmp)
    try:
        g.SmoothingMode = SmoothingMode.AntiAlias
        g.Clear(Color.Transparent)
        brush = SolidBrush(Color.White)
        for poly in icon_polygons(kind, size):
            g.FillPolygon(brush, Array[PointF]([PointF(float(x), float(y)) for x, y in poly]))
    finally:
        g.Dispose()
    return int(bmp.GetHicon().ToInt64())


LRESULT = ctypes.c_ssize_t
SUBCLASSPROC = ctypes.WINFUNCTYPE(LRESULT, W.HWND, W.UINT, ctypes.c_size_t, ctypes.c_ssize_t,
                                  ctypes.c_size_t, ctypes.c_size_t)


def _comctl():
    c = ctypes.WinDLL("comctl32")                # own instance: these argtypes don't touch other callers
    c.SetWindowSubclass.argtypes = [W.HWND, SUBCLASSPROC, ctypes.c_size_t, ctypes.c_size_t]
    c.SetWindowSubclass.restype = W.BOOL
    c.DefSubclassProc.argtypes = [W.HWND, W.UINT, ctypes.c_size_t, ctypes.c_ssize_t]
    c.DefSubclassProc.restype = LRESULT
    return c


_KEEP = []        # the window procedures handed to Windows (never collected while the window lives)


class Taskbar:
    """hwnd: the main window. on_action(action) runs on its own thread (it talks to mpv). invoke(fn): run fn on the
    window's UI thread without waiting (form.BeginInvoke). com / make_icon / comctl: fakes in the tests."""

    def __init__(self, hwnd, on_action, log=None, invoke=None, com=None, make_icon=None, comctl=None):
        self.hwnd = int(hwnd)
        self.on_action = on_action
        self._log = log or (lambda *a, **k: None)
        self._invoke = invoke or (lambda fn: fn())
        self._com = com or _Com()
        self._make_icon = make_icon or _make_icon
        self._comctl = comctl
        self._icons = {}
        self._lock = threading.Lock()
        self._state = None
        self._shown = None                      # the specs on the taskbar now
        self._added = False
        self._broken = False                    # a COM failure: logged once, then quiet
        self._created_msg = None
        self._proc = SUBCLASSPROC(self._wndproc)   # keep a reference: Windows calls it
        _KEEP.append(self._proc)                # ... for good: the window stays subclassed even if this object goes

    # ---- setup (UI thread)
    def install(self):
        try:
            u32 = ctypes.windll.user32
            u32.RegisterWindowMessageW.restype = W.UINT
            self._created_msg = u32.RegisterWindowMessageW("TaskbarButtonCreated")
            for m in (self._created_msg, WM_COMMAND):   # also when the app runs elevated
                try:
                    u32.ChangeWindowMessageFilterEx(W.HWND(self.hwnd), m, 1, None)   # MSGFLT_ALLOW
                except Exception:
                    pass
            if self._comctl is None:
                self._comctl = _comctl()
            if not self._comctl.SetWindowSubclass(W.HWND(self.hwnd), self._proc, SUBCLASS_ID, 0):
                raise OSError("SetWindowSubclass failed")
        except Exception as e:
            self._fail(f"Taskbar buttons unavailable: {e}")
            return False
        self._apply(quiet=True)                 # the taskbar button usually exists already
        return True

    # ---- state (any thread, never waits)
    def update(self, state):
        with self._lock:
            self._state = dict(state) if state else None
        try:
            self._invoke(self._apply)
        except Exception as e:
            self._fail(f"Taskbar buttons: {e}")

    # ---- internals
    def _fail(self, text):
        if not self._broken:
            self._broken = True
            self._log("app", "warning", text)

    def _icon(self, kind):
        if kind not in self._icons:
            try:
                self._icons[kind] = self._make_icon(kind)
            except Exception:
                self._icons[kind] = 0
        return self._icons[kind]

    def _apply(self, quiet=False):
        """On the UI thread: add the buttons (first time / after Explorer restarted) or update them."""
        with self._lock:
            specs = button_specs(self._state)
        if self._added and specs == self._shown:
            return
        buttons = [(bid, self._icon(kind), tip, flags) for bid, kind, tip, flags in specs]
        try:
            if self._added:
                hr = self._com.update(self.hwnd, buttons)
            else:
                hr = self._com.add(self.hwnd, buttons)
                if hr == 0:
                    self._added = True
        except Exception as e:
            self._fail(f"Taskbar buttons unavailable: {e}")
            return
        if hr != 0:
            if not quiet:                       # before the taskbar button exists an add fails: expected
                self._fail(f"Taskbar buttons: error {hr:#x}")
            return
        self._shown = specs

    def _wndproc(self, hwnd, msg, wp, lp, uid, ref):
        try:
            if self._created_msg and msg == self._created_msg:
                self._added = False             # a new taskbar button (start / Explorer restarted): add again
                self._shown = None
                self._apply()
            elif msg == WM_COMMAND:
                act = command_action(wp)
                if act:
                    threading.Thread(target=self._fire, args=(act,), name="taskbar-click", daemon=True).start()
                    return 0
        except Exception:
            pass
        return self._comctl.DefSubclassProc(hwnd, msg, wp, lp)

    def _fire(self, action):
        try:
            self.on_action(action)
        except Exception as e:
            self._log("app", "warning", f"Taskbar button: {e}")

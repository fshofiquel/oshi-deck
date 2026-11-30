"""Windows integration: frameless window drag/resize, tray icon, toast notifications,
single-instance + notification click handling."""
import ctypes
import os
import time
import socket
import sys
import threading
import winreg

from PIL import Image, ImageDraw

from core.desktop.settings import APP_DIR, DATA_DIR, TMP_DIR

APP_ID = "Streamlink YouTube GUI"
PROTOCOL = "ytslgui"
IPC_PORT = 47831
ICON_PNG = os.path.join(DATA_DIR, "icon.png")
ICON_ICO = os.path.join(DATA_DIR, "icon.ico")

_user32 = ctypes.windll.user32
WM_NCLBUTTONDOWN = 0x00A1
HIT = {"caption": 2, "left": 10, "right": 11, "top": 12, "topleft": 13, "topright": 14,
       "bottom": 15, "bottomleft": 16, "bottomright": 17}


# ------------------------------------------------------------------ icon
def make_icon(accent=(100, 65, 165)):
    """Square accent tile with a white play triangle (the app/tray/toast icon)."""
    size = 256
    im = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    d.rounded_rectangle((8, 8, size - 8, size - 8), radius=44, fill=accent + (255,))
    d.polygon([(96, 70), (96, 186), (192, 128)], fill=(255, 255, 255, 255))
    im.save(ICON_PNG)
    im.save(ICON_ICO, sizes=[(16, 16), (24, 24), (32, 32), (48, 48), (64, 64), (256, 256)])
    return im


# ------------------------------------------------------- window helpers
def _hwnd(window):
    try:
        return int(window.native.Handle.ToInt64())
    except Exception:
        return 0


def native_drag(window, where="caption"):
    """Hand the mouse to Windows so it performs a native move/resize (keeps Aero Snap)."""
    hit = HIT.get(where)
    hwnd = _hwnd(window)
    if not hit or not hwnd:
        return

    def run():
        _user32.ReleaseCapture()
        _user32.SendMessageW(hwnd, WM_NCLBUTTONDOWN, hit, 0)

    try:
        from System import Action  # pythonnet, available through pywebview's winforms backend
        window.native.Invoke(Action(run))
    except Exception:
        run()


def set_app_user_model_id():
    try:
        ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID(APP_ID)
    except Exception:
        pass


# ---------------------------------------------------- protocol + toasts
def register_protocol():
    """HKCU\\Software\\Classes\\ytslgui -> lets a click on a notification launch the stream."""
    if getattr(sys, "frozen", False):
        cmd = f'"{sys.executable}" "%1"'
    else:
        pyw = sys.executable
        if pyw.lower().endswith("python.exe"):
            cand = pyw[:-10] + "pythonw.exe"
            if os.path.isfile(cand):
                pyw = cand
        main = os.path.join(APP_DIR, "main.py")
        cmd = f'"{pyw}" "{main}" "%1"'
    try:
        with winreg.CreateKey(winreg.HKEY_CURRENT_USER, rf"Software\Classes\{PROTOCOL}") as k:
            winreg.SetValueEx(k, "", 0, winreg.REG_SZ, f"URL:{APP_ID}")
            winreg.SetValueEx(k, "URL Protocol", 0, winreg.REG_SZ, "")
        with winreg.CreateKey(winreg.HKEY_CURRENT_USER, rf"Software\Classes\{PROTOCOL}\shell\open\command") as k:
            winreg.SetValueEx(k, "", 0, winreg.REG_SZ, cmd)
    except OSError:
        pass


RUN_KEY = r"Software\Microsoft\Windows\CurrentVersion\Run"
RUN_NAME = "StreamlinkYouTubeGUI"


def _start_command():
    if getattr(sys, "frozen", False):
        return f'"{sys.executable}" --minimized'
    pyw = sys.executable
    if pyw.lower().endswith("python.exe") and os.path.isfile(pyw[:-10] + "pythonw.exe"):
        pyw = pyw[:-10] + "pythonw.exe"
    return f'"{pyw}" "{os.path.join(APP_DIR, "main.py")}" --minimized'


def set_autostart(enabled):
    """Start with Windows (minimized to the tray): the current user's Run key, as Task Manager lists it."""
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_KEY, 0, winreg.KEY_SET_VALUE) as k:
            if enabled:
                winreg.SetValueEx(k, RUN_NAME, 0, winreg.REG_SZ, _start_command())
            else:
                try:
                    winreg.DeleteValue(k, RUN_NAME)
                except FileNotFoundError:
                    pass
        return True
    except OSError:
        return False


def autostart_command():
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_KEY) as k:
            return winreg.QueryValueEx(k, RUN_NAME)[0]
    except OSError:
        return None


# --- full screen: notifications are held (or dropped) while something covers the whole screen
_held = []
_held_lock = threading.Lock()
_held_thread = None
_fullscreen_mode = lambda: "hold"          # main.py: settings["notify_fullscreen"] (hold | skip | show)


def fullscreen_busy():
    """True while a full-screen app / game / video (also borderless, e.g. mpv) or presentation is in front."""
    try:
        state = ctypes.c_int(0)
        if ctypes.windll.shell32.SHQueryUserNotificationState(ctypes.byref(state)) == 0 and state.value in (2, 3, 4):
            return True                     # busy (full screen) / Direct3D full screen / presentation mode
    except Exception:
        pass
    try:
        from ctypes import wintypes
        u = ctypes.windll.user32
        hwnd = u.GetForegroundWindow()
        if not hwnd or hwnd in (u.GetShellWindow(), u.GetDesktopWindow()):
            return False
        cls = ctypes.create_unicode_buffer(64)
        u.GetClassNameW(hwnd, cls, 64)
        if cls.value in ("Progman", "WorkerW", "Shell_TrayWnd"):
            return False
        if u.IsZoomed(hwnd) or not u.IsWindowVisible(hwnd):
            return False                    # a maximized window overhangs the screen too, but isn't full screen
        r = wintypes.RECT()
        u.GetWindowRect(hwnd, ctypes.byref(r))

        class MONITORINFO(ctypes.Structure):
            _fields_ = [("cbSize", wintypes.DWORD), ("rcMonitor", wintypes.RECT), ("rcWork", wintypes.RECT), ("dwFlags", wintypes.DWORD)]
        mi = MONITORINFO()
        mi.cbSize = ctypes.sizeof(MONITORINFO)
        if not u.GetMonitorInfoW(u.MonitorFromWindow(hwnd, 2), ctypes.byref(mi)):
            return False
        m = mi.rcMonitor
        return r.left <= m.left and r.top <= m.top and r.right >= m.right and r.bottom >= m.bottom
    except Exception:
        return False


def _release_held():
    """Shows what was held back once full screen ends: one notification, or one summary for several."""
    global _held_thread
    while True:
        time.sleep(5)
        if fullscreen_busy():
            continue
        with _held_lock:
            items, _held[:] = list(_held), []
            _held_thread = None
        if len(items) == 1:
            _show(*items[0])
        elif items:
            titles = ", ".join(dict.fromkeys(it[0] for it in items))
            _show(f"{len(items)} notifications while you were in full screen", titles[:200], None, f"{PROTOCOL}://show")
        return


def notify(title, message, icon_path=None, launch=None, priority=0):
    """priority (oshi tiers, core/desktop/oshi.py): 2+ another sound, 3 stays on screen and isn't held in full screen."""
    global _held_thread
    try:
        mode = _fullscreen_mode() or "hold"
    except Exception:
        mode = "hold"
    if mode != "show" and priority < 3 and fullscreen_busy():
        if mode == "skip":
            return
        with _held_lock:
            _held.append((title, message, icon_path, launch, priority))
            del _held[:-50]
            if _held_thread is None:
                _held_thread = threading.Thread(target=_release_held, name="notify-held", daemon=True)
                _held_thread.start()
        return
    _show(title, message, icon_path, launch, priority)


def _show(title, message, icon_path=None, launch=None, priority=0):
    try:
        from winotify import Notification, audio
        n = Notification(app_id=APP_ID, title=title, msg=message,
                         icon=icon_path if icon_path and os.path.isfile(icon_path) else ICON_PNG,
                         launch=launch or "")
        n.set_audio(audio.Reminder if priority >= 2 else audio.Default, loop=False)
        if priority >= 3:
            # Windows' "reminder" toast stays on screen until you act on it (it needs a button: Watch)
            n.duration = 'long" scenario="reminder'
            if launch:
                n.add_actions(label="Watch", launch=launch)
        n.show()
    except Exception:
        pass


def drop_avatar(key):
    try:
        os.remove(os.path.join(TMP_DIR, "avatar-" + "".join(c for c in key if c.isalnum()) + ".png"))
    except OSError:
        pass


def cache_avatar(url, key):
    """Toasts need a local image file."""
    if not url:
        return None
    path = os.path.join(TMP_DIR, "avatar-" + "".join(c for c in key if c.isalnum()) + ".png")
    if os.path.isfile(path):
        return path
    try:
        import io
        import requests
        r = requests.get(url, timeout=10)
        r.raise_for_status()
        Image.open(io.BytesIO(r.content)).convert("RGBA").resize((96, 96)).save(path)
        return path
    except Exception:
        return None


# ------------------------------------------------------ single instance
def send_to_running(message):
    """Returns True if another instance received the message."""
    try:
        with socket.create_connection(("127.0.0.1", IPC_PORT), timeout=1.5) as s:
            s.sendall(message.encode("utf-8"))
        return True
    except OSError:
        return False


def listen(handler):
    srv = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    try:
        srv.bind(("127.0.0.1", IPC_PORT))
    except OSError:
        return False
    srv.listen(5)

    def loop():
        while True:
            try:
                conn, _ = srv.accept()
                with conn:
                    data = conn.recv(65536).decode("utf-8", "replace")
                handler(data)
            except Exception:
                pass

    threading.Thread(target=loop, name="ipc", daemon=True).start()
    return True


# ----------------------------------------------------------------- tray
class Tray:
    def __init__(self, on_toggle, on_quit):
        import pystray
        self._icon = pystray.Icon(
            "ytslgui", Image.open(ICON_PNG), APP_ID,
            menu=pystray.Menu(
                pystray.MenuItem("Toggle window", lambda: on_toggle(), default=True),
                pystray.MenuItem("Close application", lambda: on_quit()),
            ))

    def start(self):
        self._icon.run_detached()

    def stop(self):
        try:
            self._icon.stop()
        except Exception:
            pass

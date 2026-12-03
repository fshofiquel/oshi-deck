"""Windows integration: frameless window drag/resize, tray icon, toast notifications,
single-instance + notification click handling."""
import ctypes
import json
import os
import subprocess
import tempfile
import time
import socket
import sys
import threading
import winreg

from PIL import Image, ImageDraw

from core.desktop.settings import APP_DIR, DATA_DIR, TMP_DIR

APP_ID = "Oshi Deck"
PROTOCOL = "oshideck"                 # links in new notifications
OLD_PROTOCOL = "ytslgui"              # before 2.0 - stays registered so old notifications keep working
PROTOCOLS = (PROTOCOL, OLD_PROTOCOL)
EXE_NAME = "Oshi Deck.exe"
OLD_EXE_NAME = "Streamlink YouTube GUI.exe"
LNK_NAME = "Oshi Deck.lnk"
OLD_LNK_NAME = "Streamlink YouTube GUI.lnk"
IPC_PORT = 47831
ICON_PNG = os.path.join(DATA_DIR, "icon.png")
ICON_ICO = os.path.join(DATA_DIR, "icon.ico")

_user32 = ctypes.windll.user32
WM_NCLBUTTONDOWN = 0x00A1
HIT = {"caption": 2, "left": 10, "right": 11, "top": 12, "topleft": 13, "topright": 14,
       "bottom": 15, "bottomleft": 16, "bottomright": 17}


# ------------------------------------------------------------------ icon
def make_icon(accent=(100, 65, 165)):
    """Accent tile with three fanned cards and a play mark on the front one (the app/tray/toast icon)."""
    size = 256
    im = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    d.rounded_rectangle((8, 8, 248, 248), radius=44, fill=accent + (255,))
    # back card, middle card, front card: each drawn on its own layer, turned about the bottom middle
    for fill, angle in (((255, 255, 255, 110), -14), ((255, 255, 255, 170), -5), ((255, 255, 255, 255), 8)):
        layer = Image.new("RGBA", (size, size), (0, 0, 0, 0))
        ImageDraw.Draw(layer).rounded_rectangle((78, 52, 178, 196), radius=14, fill=fill)
        im.alpha_composite(layer.rotate(angle, resample=Image.BICUBIC, center=(128, 200)))
    cx, cy, h = 136, 124, 52
    ImageDraw.Draw(im).polygon([(cx - h * 0.42, cy - h * 0.5), (cx - h * 0.42, cy + h * 0.5), (cx + h * 0.5, cy)],
                               fill=accent + (255,))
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
def _write_protocol(name, cmd):
    """HKCU\\Software\\Classes\\<name> -> cmd (tests replace this)."""
    with winreg.CreateKey(winreg.HKEY_CURRENT_USER, rf"Software\Classes\{name}") as k:
        winreg.SetValueEx(k, "", 0, winreg.REG_SZ, f"URL:{APP_ID}")
        winreg.SetValueEx(k, "URL Protocol", 0, winreg.REG_SZ, "")
    with winreg.CreateKey(winreg.HKEY_CURRENT_USER, rf"Software\Classes\{name}\shell\open\command") as k:
        winreg.SetValueEx(k, "", 0, winreg.REG_SZ, cmd)


def register_protocol(exe=None):
    """oshideck:// and the old ytslgui:// -> lets a click on a notification launch the stream.
    exe: the program to register (build.py passes the new exe); else this one. -> the names registered."""
    if exe:
        cmd = f'"{exe}" "%1"'
    elif getattr(sys, "frozen", False):
        cmd = f'"{sys.executable}" "%1"'
    else:
        pyw = sys.executable
        if pyw.lower().endswith("python.exe"):
            cand = pyw[:-10] + "pythonw.exe"
            if os.path.isfile(cand):
                pyw = cand
        main = os.path.join(APP_DIR, "main.py")
        cmd = f'"{pyw}" "{main}" "%1"'
    done = []
    for name in PROTOCOLS:
        try:
            _write_protocol(name, cmd)
            done.append(name)
        except OSError:
            pass
    return done


RUN_KEY = r"Software\Microsoft\Windows\CurrentVersion\Run"
RUN_NAME = "OshiDeck"
OLD_RUN_NAME = "StreamlinkYouTubeGUI"           # before 2.0: removed by migrate_rename / set_autostart(False)


class _RunKey:
    """The current user's Run key (Task Manager > Startup). Tests swap `run_key` for a dict-backed fake."""

    def get(self, name):
        try:
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_KEY) as k:
                return winreg.QueryValueEx(k, name)[0]
        except OSError:
            return None

    def set(self, name, value):
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_KEY, 0, winreg.KEY_SET_VALUE) as k:
            winreg.SetValueEx(k, name, 0, winreg.REG_SZ, value)

    def delete(self, name):
        """-> True when there was a value to remove."""
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_KEY, 0, winreg.KEY_SET_VALUE) as k:
            try:
                winreg.DeleteValue(k, name)
                return True
            except FileNotFoundError:
                return False


run_key = _RunKey()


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
        if enabled:
            run_key.set(RUN_NAME, _start_command())
        else:
            for name in (RUN_NAME, OLD_RUN_NAME):
                run_key.delete(name)
        return True
    except OSError:
        return False


def autostart_command():
    return run_key.get(RUN_NAME)


# ------------------------------------------- the 2.0 rename (Oshi Deck)
def _desktop_dir():
    buf = ctypes.create_unicode_buffer(260)
    try:
        if ctypes.windll.shell32.SHGetFolderPathW(None, 0x10, None, 0, buf) == 0 and buf.value:   # CSIDL_DESKTOPDIRECTORY
            return buf.value
    except Exception:
        pass
    return os.path.join(os.path.expanduser("~"), "Desktop")


def shortcut_folders():
    """The user's own shortcut folders: [(folder, with sub-folders, is the taskbar pins folder)].
    Not the public desktop, nothing else."""
    appdata = os.environ.get("APPDATA") or os.path.join(os.path.expanduser("~"), "AppData", "Roaming")
    return [(_desktop_dir(), False, False),
            (os.path.join(appdata, "Microsoft", "Windows", "Start Menu", "Programs"), True, False),
            (os.path.join(appdata, "Microsoft", "Internet Explorer", "Quick Launch", "User Pinned", "TaskBar"), False, True)]


def _norm(path):
    return os.path.normcase(os.path.normpath(os.path.abspath(path))) if path else ""


def _lnk_files(folder, recursive):
    if not os.path.isdir(folder):
        return []
    if not recursive:
        return [os.path.join(folder, n) for n in sorted(os.listdir(folder)) if n.lower().endswith(".lnk")]
    out = []
    for root, _dirs, names in os.walk(folder):
        out += [os.path.join(root, n) for n in sorted(names) if n.lower().endswith(".lnk")]
    return out


def _mentions(path, name):
    """Cheap first look: does the .lnk file mention this exe name at all (ANSI or UTF-16)?"""
    try:
        with open(path, "rb") as f:
            data = f.read(1 << 20).lower()
    except OSError:
        return False
    name = name.lower()
    return name.encode("utf-8") in data or name.encode("utf-16-le") in data


_PS_READ = r"""$ErrorActionPreference = 'Stop'
$job = Get-Content -LiteralPath $env:OSHI_LNK_JOB -Raw -Encoding UTF8 | ConvertFrom-Json
$sh = New-Object -ComObject WScript.Shell
$out = @{}
foreach ($p in @($job.paths)) { try { $out[$p] = $sh.CreateShortcut($p).TargetPath } catch { } }
ConvertTo-Json $out -Compress | Set-Content -LiteralPath $env:OSHI_LNK_OUT -Encoding UTF8
"""
_PS_WRITE = r"""$ErrorActionPreference = 'Stop'
$job = Get-Content -LiteralPath $env:OSHI_LNK_JOB -Raw -Encoding UTF8 | ConvertFrom-Json
$sh = New-Object -ComObject WScript.Shell
$l = $sh.CreateShortcut($job.path)
$l.TargetPath = $job.target
$l.WorkingDirectory = $job.workdir
$icon = ($l.IconLocation -split ',')[0]
if ([string]::IsNullOrEmpty($icon) -or ($icon -ieq $job.old)) { $l.IconLocation = $job.target + ',0' }
$l.Save()
"""


class _ShortcutIO:
    """Reads / changes .lnk files with Windows' own WScript.Shell, through PowerShell. The paths go in a temp JSON
    file named by an environment variable - never pasted into the script. Tests swap `shortcut_io` for a fake."""

    def _ps(self, script, job):
        fd, job_file = tempfile.mkstemp(suffix=".json")
        out_file = job_file[:-5] + "-out.json"
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as f:
                json.dump(job, f)
            env = dict(os.environ, OSHI_LNK_JOB=job_file, OSHI_LNK_OUT=out_file)
            r = subprocess.run(["powershell", "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass",
                                "-Command", script], env=env, capture_output=True, text=True, timeout=120,
                               creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
            if r.returncode != 0:
                raise OSError((r.stderr or r.stdout or f"PowerShell exit {r.returncode}").strip()[:300])
            if os.path.isfile(out_file):
                with open(out_file, encoding="utf-8-sig") as f:
                    return json.load(f)
            return None
        finally:
            for p in (job_file, out_file):
                try:
                    os.remove(p)
                except OSError:
                    pass

    def targets(self, paths, hint=None):
        """{path: target} for these .lnk files; with hint, only the files that mention it are opened."""
        paths = [p for p in paths if not hint or _mentions(p, hint)]
        if not paths:
            return {}
        res = self._ps(_PS_READ, {"paths": paths})
        return res if isinstance(res, dict) else {}

    def retarget(self, path, target, workdir):
        """Points the shortcut to `target` (target, working folder, icon)."""
        self._ps(_PS_WRITE, {"path": path, "target": target, "workdir": workdir,
                             "old": os.path.join(workdir, OLD_EXE_NAME)})


shortcut_io = _ShortcutIO()


def old_exe_shortcuts(app_dir, folders=None, io=None):
    """[(path, is a taskbar pin)] of the shortcuts whose target is exactly the old exe in app_dir."""
    io = io or shortcut_io
    old = _norm(os.path.join(app_dir, OLD_EXE_NAME))
    found = []
    for folder, recursive, pin in (shortcut_folders() if folders is None else folders):
        paths = _lnk_files(folder, recursive)
        if not paths:
            continue
        targets = io.targets(paths, hint=OLD_EXE_NAME)
        found += [(p, pin) for p in paths if _norm(targets.get(p) or "") == old]
    return found


class MigrationLog(list):
    """migrate_rename's lines; .ok is False when any part failed (build.py then keeps the old exe)."""
    ok = True


def migrate_rename(app_dir, run_at_startup, log=print, exe=None, folders=None):
    """The 1.x -> 2.0 rename: old autostart value, both link protocols, shortcuts to the old exe. Safe to repeat;
    each part logs what it did, a failure is logged and the rest goes on. build.py calls it right after Oshi Deck.exe
    is in place; the app once on its first 2.0 start. exe: the new exe (None = a source run: no links / shortcuts).
    folders: see shortcut_folders (tests pass temp folders). -> the lines logged (MigrationLog; .ok)."""
    lines = MigrationLog()

    def note(msg, failed=False):
        lines.append(msg)
        if failed:
            lines.ok = False
        try:
            log(msg)
        except Exception:
            pass

    # autostart: carried over exactly as Windows has it - the old entry becomes the new one (pointing at the new
    # exe); no old entry, nothing added (turned off in Task Manager stays off). run_at_startup: not used here any
    # more - the app's own start (started()) applies the setting as before.
    try:
        if run_key.get(OLD_RUN_NAME) is not None:
            run_key.set(RUN_NAME, f'"{exe}" --minimized' if exe else _start_command())
            run_key.delete(OLD_RUN_NAME)
            note(f"Autostart: moved from '{OLD_RUN_NAME}' to '{RUN_NAME}' ({exe or 'the app'})")
    except Exception as e:
        note(f"Autostart couldn't be updated: {e}", failed=True)
    if not exe:
        return lines
    # links in notifications: oshideck:// and ytslgui:// -> the new exe
    try:
        done = register_protocol(exe)
        note("Links registered: " + (", ".join(n + "://" for n in done) or "none"))
    except Exception as e:
        note(f"Links couldn't be registered: {e}", failed=True)
    # shortcuts
    try:
        found = old_exe_shortcuts(app_dir, folders, shortcut_io)
    except Exception as e:
        note(f"Shortcuts couldn't be searched: {e}", failed=True)
        found = []
    for path, pin in found:
        try:
            shortcut_io.retarget(path, exe, app_dir)
            new_path = os.path.join(os.path.dirname(path), LNK_NAME)
            # a taskbar pin keeps its file name (Windows remembers the pin by it)
            if not pin and os.path.basename(path).lower() == OLD_LNK_NAME.lower() and not os.path.exists(new_path):
                os.replace(path, new_path)
                note(f"Shortcut now opens {EXE_NAME} and is called {LNK_NAME}: {new_path}")
            else:
                note(f"Shortcut now opens {EXE_NAME}: {path}")
        except Exception as e:
            note(f"Shortcut couldn't be updated ({e}): {path}", failed=True)
    if not found:
        note("Shortcuts: none pointed to the old exe")
    return lines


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
    def __init__(self, on_toggle, on_quit, strip=None):
        """strip: (is_on(), toggle()) for the "Mini player strip" check item, or None."""
        import pystray
        items = [pystray.MenuItem("Toggle window", lambda: on_toggle(), default=True)]
        if strip:
            is_on, toggle = strip
            items.append(pystray.MenuItem("Mini player strip", lambda: toggle(), checked=lambda item: bool(is_on())))
        items.append(pystray.MenuItem("Close application", lambda: on_quit()))
        self._icon = pystray.Icon("ytslgui", Image.open(ICON_PNG), APP_ID, menu=pystray.Menu(*items))

    def start(self):
        self._icon.run_detached()

    def refresh(self):
        """Re-read the menu's check marks (a setting changed)."""
        try:
            self._icon.update_menu()
        except Exception:
            pass

    def stop(self):
        try:
            self._icon.stop()
        except Exception:
            pass

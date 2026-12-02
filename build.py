r"""Builds "Oshi Deck.exe" into this folder.

    python build.py

Result (next to this file):
    Oshi Deck.exe   <- double-click this
    _internal\       <- the exe's libraries (keep next to the exe)
    data\            <- your settings, followed channels, account session
PyInstaller's temporary build files are deleted afterwards.
It stops when the app (old or new name) is running. Only for installs from before 2.0 (when the app was called
"Streamlink YouTube GUI"): after the build the old exe is removed and its shortcuts / autostart entry are moved over
to Oshi Deck.exe (core/desktop/system.migrate_rename) - on a fresh setup this does nothing.
"""
import json
import os
import re
import shutil
import subprocess
import sys

ROOT = os.path.dirname(os.path.abspath(__file__))
NAME = "Oshi Deck"
OLD_NAME = "Streamlink YouTube GUI"             # the exe's name before 2.0
WORK = os.path.join(ROOT, "build-tmp")


def version_file():
    """Windows version info for the exe (Properties > Details), from VERSION in app/appinfo.py."""
    with open(os.path.join(ROOT, "app", "appinfo.py"), encoding="utf-8") as f:
        v = re.search(r'^VERSION = "(\d+)\.(\d+)\.(\d+)"', f.read(), re.M).groups()
    dotted, nums = ".".join(v), ", ".join(v + ("0",))
    path = os.path.join(WORK, "version_info.txt")
    os.makedirs(WORK, exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        f.write(f"""VSVersionInfo(
  ffi=FixedFileInfo(filevers=({nums}), prodvers=({nums}), mask=0x3f, flags=0x0, OS=0x40004, fileType=0x1, subtype=0x0, date=(0, 0)),
  kids=[StringFileInfo([StringTable('040904B0', [
    StringStruct('FileDescription', '{NAME}'), StringStruct('ProductName', '{NAME}'),
    StringStruct('FileVersion', '{dotted}'), StringStruct('ProductVersion', '{dotted}'),
    StringStruct('OriginalFilename', '{NAME}.exe')])]),
    VarFileInfo([VarStruct('Translation', [1033, 1200])])]
)""")
    return path, dotted


def running_copies():
    """The app's exe names (old and new) that are running now, from tasklist."""
    try:
        out = subprocess.run(["tasklist", "/FO", "CSV", "/NH"], capture_output=True, text=True, timeout=30).stdout
    except (OSError, subprocess.SubprocessError):
        return []
    names = {line.split(",", 1)[0].strip('"').lower() for line in out.splitlines() if line.strip()}
    return [n + ".exe" for n in (NAME, OLD_NAME) if (n + ".exe").lower() in names]


def _setting(name, default=None):
    """One of the app's own settings (read only)."""
    try:
        with open(os.path.join(ROOT, "data", "settings.json"), encoding="utf-8") as f:
            return json.load(f).get(name, default)
    except (OSError, ValueError, AttributeError):
        return default


def run_at_startup():
    return bool(_setting("run_at_startup"))


def main():
    busy = running_copies()
    if busy:
        # removing a running exe fails, and _internal would end up half old / half new
        sys.exit(f"Close the app first - running: {', '.join(busy)}. Nothing was built.")
    sys.path.insert(0, os.path.join(ROOT, "app"))
    from core.desktop import system  # noqa: E402  (creates data/icon.ico)
    # the exe's own icon (taskbar pins, Explorer) in the accent colour you use - the same tile the app draws at start
    system.make_icon((204, 0, 0) if _setting("accent") == "red" else (100, 65, 165))

    # the browser extensions aren't in the repository: fetch the pinned official releases (+ our patch) if missing
    sys.path.insert(0, os.path.join(ROOT, "tools"))
    import fetch_extensions  # noqa: E402
    fetch_extensions.fetch()

    shutil.rmtree(WORK, ignore_errors=True)
    vfile, version = version_file()
    print("Version", version)
    cmd = [
        sys.executable, "-m", "PyInstaller", "--noconfirm", "--clean", "--windowed", "--onedir",
        "--name", NAME,
        "--icon", os.path.join(ROOT, "data", "icon.ico"),
        "--version-file", vfile,
        "--paths", os.path.join(ROOT, "app"),
        "--add-data", f"{os.path.join(ROOT, 'app', 'ui')}{os.pathsep}ui",
        "--add-data", f"{os.path.join(ROOT, 'app', 'extensions')}{os.pathsep}extensions",
        "--add-data", f"{os.path.join(ROOT, 'app', 'extpatch')}{os.pathsep}extpatch",   # the updater re-applies it
        "--add-data", f"{os.path.join(ROOT, 'app', 'mpv')}{os.pathsep}mpv",      # the in-app player's overlay script
        "--collect-submodules", "yt_dlp",
        "--collect-submodules", "gallery_dl",      # its site modules are loaded by name (tweet feed)
        "--exclude-module", "numpy",      # only optional imports of other libraries pull it in (27 MB)
        "--hidden-import", "pystray._win32",
        "--hidden-import", "winotify",
        "--distpath", os.path.join(WORK, "dist"),
        "--workpath", os.path.join(WORK, "work"),
        "--specpath", WORK,
        os.path.join(ROOT, "app", "main.py"),
    ]
    print(" ".join(cmd))
    subprocess.check_call(cmd)

    out = os.path.join(WORK, "dist", NAME)
    exe_dst = os.path.join(ROOT, NAME + ".exe")
    internal_dst = os.path.join(ROOT, "_internal")
    if os.path.exists(exe_dst):
        os.remove(exe_dst)
    shutil.rmtree(internal_dst, ignore_errors=True)
    shutil.move(os.path.join(out, NAME + ".exe"), exe_dst)
    shutil.move(os.path.join(out, "_internal"), internal_dst)
    shutil.rmtree(WORK, ignore_errors=True)
    print(f"\nBuilt: {exe_dst}")

    # the 2.0 rename: shortcuts, the old autostart entry and the links move over to the new exe
    print("\nMoving shortcuts / autostart over to " + os.path.basename(exe_dst) + ":")
    ok = False
    try:
        ok = system.migrate_rename(ROOT, run_at_startup(), log=lambda msg: print("  " + msg), exe=exe_dst).ok
    except Exception as e:
        print(f"  Couldn't move them over ({e}) - the app tries again on its first start")
    old_exe = os.path.join(ROOT, OLD_NAME + ".exe")
    if os.path.exists(old_exe) and not ok:     # something didn't move over: the old exe stays so nothing points at nothing
        print(f"Kept the old {os.path.basename(old_exe)} (not everything moved over - see above); "
              "Oshi Deck tries again on its first start - delete the old exe after that")
    elif os.path.exists(old_exe):
        try:
            os.remove(old_exe)
            print(f"Removed the old {os.path.basename(old_exe)}")
        except OSError as e:
            print(f"Couldn't remove the old {os.path.basename(old_exe)} ({e}) - delete it by hand")


if __name__ == "__main__":
    main()

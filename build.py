r"""Builds "Streamlink YouTube GUI.exe" into this folder.

    python build.py

Result (next to this file):
    Streamlink YouTube GUI.exe   <- double-click this
    _internal\                    <- the exe's libraries (keep next to the exe)
    data\                         <- your settings, followed channels, account session
PyInstaller's temporary build files are deleted afterwards.
"""
import os
import re
import shutil
import subprocess
import sys

ROOT = os.path.dirname(os.path.abspath(__file__))
NAME = "Streamlink YouTube GUI"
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


def main():
    sys.path.insert(0, os.path.join(ROOT, "app"))
    from core.desktop import system  # noqa: E402  (creates data/icon.ico)
    system.make_icon()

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


if __name__ == "__main__":
    main()

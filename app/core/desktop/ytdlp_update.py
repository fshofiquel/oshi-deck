"""Keeping yt-dlp current. YouTube changes its player every few weeks/months; an older yt-dlp then
fails with "n challenge solving failed" / "The page needs to be reloaded" until it's updated (the
yt-dlp team usually ships a fix within a day or two). Nothing here runs without a click: the
stream's error dialog and Settings > Streaming offer the check / update.
"""
import glob
import os
import re
import shutil
import subprocess

import requests

CREATE_NO_WINDOW = 0x08000000
LATEST_URL = "https://api.github.com/repos/yt-dlp/yt-dlp/releases/latest"
# yt-dlp errors that mean "this yt-dlp can't handle YouTube's current player"
OUTDATED = re.compile(r"n challenge solving failed|page needs to be reloaded|nsig extraction failed|"
                      r"signature extraction failed|unable to extract .{0,40}player|player .{0,40}not (?:yet )?supported",
                      re.I)


def _run(exe, *args, timeout=60):
    r = subprocess.run([exe, *args], capture_output=True, text=True, encoding="utf-8", errors="replace",
                       cwd=os.path.dirname(exe), timeout=timeout, creationflags=CREATE_NO_WINDOW)
    return r.returncode, (r.stdout or "") + (r.stderr or "")


def installed(exe):
    r = subprocess.run([exe, "--version"], capture_output=True, text=True, encoding="utf-8", errors="replace",
                       cwd=os.path.dirname(exe), timeout=60, creationflags=CREATE_NO_WINDOW)
    # stdout only (warnings go to stderr), and only a line that looks like a version
    m = re.search(r"^\s*(\d{4}\.\d+\.\d+(?:\.\d+)?)\s*$", r.stdout or "", re.M)
    return m.group(1) if r.returncode == 0 and m else None


def latest():
    r = requests.get(LATEST_URL, headers={"User-Agent": "yt-dlp-version-check"}, timeout=20)
    r.raise_for_status()
    return (r.json().get("tag_name") or "").strip() or None


def check(exe):
    cur = installed(exe)
    try:
        new = latest()
    except Exception as e:
        return {"ok": False, "current": cur, "message": f"Couldn't reach GitHub: {e}"}
    return {"ok": True, "current": cur, "latest": new, "outdated": bool(cur and new and cur != new)}


def update(exe):
    """Back up the current yt-dlp.exe (one backup kept, next to it), then `yt-dlp -U`."""
    before = installed(exe)
    folder = os.path.dirname(exe)
    backup = os.path.join(folder, f"yt-dlp {before or 'previous'} (backup).exe")
    try:
        for old in glob.glob(os.path.join(folder, "yt-dlp * (backup).exe")):
            if os.path.normcase(old) != os.path.normcase(backup):
                os.remove(old)
        shutil.copy2(exe, backup)
    except OSError as e:
        return {"ok": False, "message": f"Couldn't back up yt-dlp.exe: {e}"}
    try:
        code, out = _run(exe, "-U", timeout=240)
    except subprocess.TimeoutExpired:
        return {"ok": False, "message": "The update took too long - try again later."}
    after = installed(exe)
    if code != 0 or not after:
        tail = " ".join(out.strip().splitlines()[-2:])
        return {"ok": False, "message": f"Update failed: {tail[:300]}"}
    if after == before:
        return {"ok": True, "updated": False, "version": after, "message": f"yt-dlp {after} is already the latest version."}
    return {"ok": True, "updated": True, "version": after, "backup": backup,
            "message": f"Updated yt-dlp {before} -> {after} (the old one is kept as {os.path.basename(backup)})."}

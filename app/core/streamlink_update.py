"""Keeping Streamlink current (its YouTube / Twitch plugins break when the sites change).

Streamlink on Windows comes from the official installer (github.com/streamlink/windows-builds) and
has no self-updater: "Check for update" compares versions (one GitHub request, only on a click) and
offers the release page - you download and install it yourself.
"""
import re
import subprocess

import requests


CREATE_NO_WINDOW = 0x08000000
LATEST_URL = "https://api.github.com/repos/streamlink/windows-builds/releases/latest"


def _ver(text):
    m = re.search(r"(\d+(?:\.\d+)+)", text or "")
    return m.group(1) if m else None


def _key(v):
    return tuple(int(x) for x in v.split("."))


def installed(exe):
    r = subprocess.run([exe, "--version"], capture_output=True, text=True, encoding="utf-8", errors="replace",
                       timeout=60, creationflags=CREATE_NO_WINDOW)
    return _ver(r.stdout or r.stderr)


def latest():
    """-> (version, installer download URL, release page)"""
    r = requests.get(LATEST_URL, headers={"User-Agent": "streamlink-version-check"}, timeout=20)
    r.raise_for_status()
    j = r.json()
    url = next((a["browser_download_url"] for a in j.get("assets", [])
                if a["name"].endswith(".exe") and "x86_64" in a["name"]), None)
    return _ver(j.get("tag_name")), url, j.get("html_url")


def check(exe):
    cur = installed(exe)
    try:
        new, url, page = latest()
    except Exception as e:
        return {"ok": False, "current": cur, "message": f"Couldn't reach GitHub: {e}"}
    outdated = bool(cur and new and _key(new) > _key(cur))
    return {"ok": True, "current": cur, "latest": new, "outdated": outdated, "installer": url, "page": page}

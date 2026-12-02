"""Update checks for the other components the app depends on (Settings > Streaming > Updates).
Nothing runs without a click; each check is one small GitHub request.

* deno     - yt-dlp's challenge solver. yt-dlp only needs a minimum version (2.3.0 since
             yt-dlp 2026.06.09), so a newer deno is offered, not pushed. Updated with winget
             (it was installed with winget).
* mpv      - updated with its own updater.bat (shinchiro builds), which only replaces files in the
             mpv folder. Your scripts / uosc / mpv.conf live in %APPDATA%\\mpv and are fingerprinted
             before and after, to prove they weren't touched. Refused while mpv is running.
* uBOLite  - official Edge build, our fixed extension "key" re-added.
* LiveTL   - official Chrome build, our WebView2 patch re-applied (see extpatch/README.md). If the
             code it patches changed, the update is cancelled and the working version kept.
Updated extensions go to data/extensions (the bundled copies stay as the fallback), so a rebuild of
the app doesn't undo them; the old copy is kept as <name>.backup. They load after an app restart.
"""
import hashlib
import io
import json
import os
import re
import shutil
import subprocess
import zipfile

import requests

from core.common.store import write_json
from core.desktop.settings import APP_DIR, DATA_DIR, TMP_DIR

CREATE_NO_WINDOW, CREATE_NEW_CONSOLE = 0x08000000, 0x00000010
DENO_MIN = "2.3.0"                       # yt-dlp's minimum (release notes 2026.06.09)
BUNDLED_EXT = os.path.join(APP_DIR, "extensions")
USER_EXT = os.path.join(DATA_DIR, "extensions")
_UA = {"User-Agent": "oshideck-update-check"}


def _gh_latest(repo):
    r = requests.get(f"https://api.github.com/repos/{repo}/releases/latest", headers=_UA, timeout=20)
    r.raise_for_status()
    return r.json()


def _ver(text):
    m = re.search(r"(\d+(?:\.\d+)+)", text or "")
    return m.group(1) if m else None


def _key(v):
    return tuple(int(x) for x in re.findall(r"\d+", v or "0"))


def _run(args, timeout=60, cwd=None):
    r = subprocess.run(args, capture_output=True, text=True, encoding="utf-8", errors="replace",
                       timeout=timeout, cwd=cwd, creationflags=CREATE_NO_WINDOW)
    return r.returncode, (r.stdout or "") + (r.stderr or "")


# ------------------------------------------------------------------ extensions
def extension_dir(name):
    """The extension folder to load: an updated copy in data/extensions, else the bundled one."""
    user = os.path.join(USER_EXT, name)
    if os.path.isfile(os.path.join(user, "manifest.json")):
        return user
    return os.path.join(BUNDLED_EXT, name)


def _manifest(path):
    with open(os.path.join(path, "manifest.json"), "r", encoding="utf-8") as f:
        return json.load(f)


def _ext_check(name, repo, strip=""):
    cur = _manifest(extension_dir(name)).get("version")
    try:
        tag = _gh_release(repo, prefix=strip).get("tag_name") or ""
    except Exception as e:
        return {"ok": False, "current": cur, "message": f"Couldn't reach GitHub: {e}"}
    new = tag[len(strip):] if strip and tag.startswith(strip) else tag
    return {"ok": True, "current": cur, "latest": new, "outdated": _key(new) > _key(cur),
            "note": "Takes effect after an app restart."}


def _install_extension(name, new_dir):
    """Swap the prepared folder in: data/extensions/<name> (old copy kept as <name>.backup)."""
    os.makedirs(USER_EXT, exist_ok=True)
    dest = os.path.join(USER_EXT, name)
    backup = os.path.join(USER_EXT, name + ".backup")
    if os.path.isdir(backup):
        shutil.rmtree(backup)
    if os.path.isdir(dest):
        os.replace(dest, backup)
    try:
        os.replace(new_dir, dest)
    except OSError:
        if os.path.isdir(backup) and not os.path.isdir(dest):
            os.replace(backup, dest)              # keep the working copy
        raise


PATCH_DIR = os.path.join(APP_DIR, "extpatch")       # what this project adds to the extensions (extpatch/README.md)
PINNED = {"uBOLite": "2026.1116.1650", "LiveTL": "10.0.2"}   # the versions a fresh build fetches (tools/fetch_extensions.py)


def _our_key(name):
    """The fixed manifest "key" (extension id) of an extension, from extpatch/keys.json."""
    try:
        with open(os.path.join(PATCH_DIR, "keys.json"), "r", encoding="utf-8") as f:
            return (json.load(f) or {}).get(name)
    except (OSError, ValueError):
        return None


def _gh_release(repo, tag=None, prefix=""):
    """A release of `repo`: `tag` (tried as is, with `prefix`, with "v"), or the newest one. With a prefix the newest
    one is the newest non-beta release whose tag starts with it - LiveTL/LiveTL also releases HyperChat and
    YtcFilter, so its "latest" release is often not LiveTL (2.8.4 fix: the update check compared the wrong thing)."""
    if not tag and not prefix:
        return _gh_latest(repo)
    if not tag:
        r = requests.get(f"https://api.github.com/repos/{repo}/releases", params={"per_page": 30}, headers=_UA, timeout=20)
        r.raise_for_status()
        for rel in r.json() or []:
            t = rel.get("tag_name") or ""
            if t.startswith(prefix) and not rel.get("prerelease") and not rel.get("draft") and "beta" not in t:
                return rel
        raise RuntimeError(f"{repo} has no {prefix} release")
    for t in dict.fromkeys((prefix + tag if prefix else tag, tag, "v" + tag)):   # repos tag with or without a "v"
        r = requests.get(f"https://api.github.com/repos/{repo}/releases/tags/{t}", headers=_UA, timeout=20)
        if r.status_code == 200:
            return r.json()
    raise RuntimeError(f"{repo} has no release {tag}")


def _download_zip(repo, asset_test, tag=None, prefix=""):
    rel = _gh_release(repo, tag, prefix)
    asset = next((a for a in rel.get("assets", []) if asset_test(a["name"])), None)
    if not asset:
        raise RuntimeError("the release has no matching download")
    data = requests.get(asset["browser_download_url"], headers=_UA, timeout=120).content
    return rel.get("tag_name"), zipfile.ZipFile(io.BytesIO(data))


def _extract(z, name):
    tmp = os.path.join(TMP_DIR, f"ext-{name}-new")
    shutil.rmtree(tmp, ignore_errors=True)
    z.extractall(tmp)
    # some zips have one top folder
    entries = os.listdir(tmp)
    if not os.path.isfile(os.path.join(tmp, "manifest.json")) and len(entries) == 1:
        inner = os.path.join(tmp, entries[0])
        if os.path.isfile(os.path.join(inner, "manifest.json")):
            return inner
    if not os.path.isfile(os.path.join(tmp, "manifest.json")):
        raise RuntimeError("the download has no manifest.json")
    return tmp


def _write_manifest(path, manifest):
    write_json(os.path.join(path, "manifest.json"), manifest, indent=2)


def prepare_ubol(tag=None):
    """Download the official Edge build (the latest, or `tag`) and add our fixed key -> the prepared folder."""
    key = _our_key("uBOLite") or _manifest(extension_dir("uBOLite")).get("key")
    _, z = _download_zip("uBlockOrigin/uBOL-home", lambda n: n.endswith(".edge.zip"), tag)
    new = _extract(z, "uBOLite")
    m = _manifest(new)
    if key:
        m = {"key": key, **{k: v for k, v in m.items() if k != "key"}}   # same extension id as before
    _write_manifest(new, m)
    return new


def update_ubol():
    new = prepare_ubol()
    m = _manifest(new)
    _install_extension("uBOLite", new)
    return {"ok": True, "message": f"uBlock Origin Lite updated to {m.get('version')} - restart the app to load it."}


_POPUP = re.compile(r'(\w+)\.type==="createPopup"&&chrome\.windows\.create\(\{url:\1\.url,type:"popup"\},\(\)=>\{\}\)')
_LISTENER = re.compile(r'chrome\.runtime\.onMessage\.addListener\(\((\w+),(\w+),(\w+)\)=>\{')


def _patch_livetl(new_dir):
    """Re-apply the WebView2 patch (extpatch/README.md). Raises if the code it needs changed."""
    bg = os.path.join(new_dir, "js", "pages", "background.js")
    with open(bg, "r", encoding="utf-8") as f:
        code = f.read()
    m = _POPUP.search(code)
    if not m:
        raise RuntimeError("LiveTL's popup code changed - it needs a manual patch")
    lis = [x for x in _LISTENER.finditer(code) if x.start() < m.start()]
    if not lis or lis[-1].group(1) != m.group(1):
        raise RuntimeError("LiveTL's message handler changed - it needs a manual patch")
    msg, sender = lis[-1].group(1), lis[-1].group(2)
    patched = (f'{msg}.type==="createPopup"&&({sender}.tab&&{sender}.tab.id!=null?chrome.tabs.sendMessage('
               f'{sender}.tab.id,{{type:"ytsl-open",url:{msg}.url}},{{frameId:{sender}.frameId}}).catch(()=>{{}})'
               f':chrome.windows.create({{url:{msg}.url,type:"popup"}},()=>{{}}))')
    with open(bg, "w", encoding="utf-8") as f:
        f.write(code[:m.start()] + patched + code[m.end():])
    # the content script that opens the popup with window.open (the app turns that into a window): extpatch/
    shutil.copy2(os.path.join(PATCH_DIR, "ytsl-open.js"), os.path.join(new_dir, "ytsl-open.js"))
    man = _manifest(new_dir)
    with open(os.path.join(PATCH_DIR, "livetl-content-script.json"), "r", encoding="utf-8") as f:
        ours = json.load(f)
    man.setdefault("content_scripts", []).append(ours)
    key = _our_key("LiveTL")
    if key:
        man = {"key": key, **{k: v for k, v in man.items() if k != "key"}}
    _write_manifest(new_dir, man)


def prepare_livetl(tag=None):
    """Download the official Chrome build (the latest, or `tag`) and apply our WebView2 patch -> the prepared
    folder. Raises if the code the patch needs changed."""
    _, z = _download_zip("LiveTL/LiveTL", lambda n: n == "LiveTL-Chrome.zip", tag, prefix="livetl-v")
    new = _extract(z, "LiveTL")
    try:
        _patch_livetl(new)
    except Exception:
        shutil.rmtree(new, ignore_errors=True)
        raise
    return new


def update_livetl():
    try:
        new = prepare_livetl()
    except Exception as e:
        shutil.rmtree(os.path.join(TMP_DIR, "ext-LiveTL-new"), ignore_errors=True)
        return {"ok": False, "message": f"Update cancelled, your working LiveTL is kept: {e}."}
    v = _manifest(new).get("version")
    _install_extension("LiveTL", new)
    return {"ok": True, "message": f"LiveTL updated to {v} (WebView2 patch re-applied) - restart the app to load it."}


# ------------------------------------------------------------------ deno
def _deno():
    return shutil.which("deno")


def deno_check():
    exe = _deno()
    if not exe:
        return {"ok": False, "message": "deno isn't installed (yt-dlp needs it for YouTube)."}
    _, out = _run([exe, "--version"])
    cur = _ver(out)
    try:
        new = _ver(_gh_latest("denoland/deno").get("tag_name"))
    except Exception as e:
        return {"ok": False, "current": cur, "message": f"Couldn't reach GitHub: {e}"}
    meets = _key(cur) >= _key(DENO_MIN)
    return {"ok": True, "current": cur, "latest": new, "outdated": _key(new) > _key(cur), "meets_minimum": meets,
            "note": (f"Meets yt-dlp's minimum ({DENO_MIN}) - updating is optional." if meets
                     else f"Below yt-dlp's minimum ({DENO_MIN}) - YouTube streams will fail until it's updated.")}


def deno_update():
    if not shutil.which("winget"):
        return {"ok": False, "message": "winget isn't available - update deno from its release page."}
    code, out = _run(["winget", "upgrade", "--id", "DenoLand.Deno", "--silent", "--disable-interactivity",
                      "--accept-source-agreements", "--accept-package-agreements"], timeout=600)
    exe = _deno()
    cur = _ver(_run([exe, "--version"])[1]) if exe else None
    if code != 0 and "No available upgrade" not in out and "No newer package" not in out:
        tail = " ".join(l.strip() for l in out.strip().splitlines()[-2:])
        return {"ok": False, "message": f"winget couldn't update deno: {tail[:250]}"}
    return {"ok": True, "message": f"deno is now {cur}."}


# ------------------------------------------------------------------ mpv
def _mpv_build_date(exe):
    com = os.path.join(os.path.dirname(exe), "mpv.com")
    _, out = _run([com if os.path.isfile(com) else exe, "--no-config", "--version"])
    m = re.search(r"built on (\w{3})\s+(\d+)\s+(\d{4})", out)
    if not m:
        return None, out.splitlines()[0] if out else None
    from datetime import datetime
    d = datetime.strptime(f"{m.group(1)} {m.group(2)} {m.group(3)}", "%b %d %Y")
    return d.strftime("%Y%m%d"), out.splitlines()[0]


def mpv_check(exe):
    if not exe or not os.path.isfile(exe):
        return {"ok": False, "message": "mpv not found (Settings > Player)."}
    built, line = _mpv_build_date(exe)
    try:
        rel = _gh_latest("shinchiro/mpv-winbuild-cmake")
    except Exception as e:
        return {"ok": False, "current": built, "message": f"Couldn't reach GitHub: {e}"}
    new = re.sub(r"\D", "", rel.get("tag_name") or "")[:8]
    has_updater = os.path.isfile(os.path.join(os.path.dirname(exe), "updater.bat"))
    return {"ok": True, "current": f"build {built[:4]}-{built[4:6]}-{built[6:]}" if built else (line or "?"),
            "latest": f"build {new[:4]}-{new[4:6]}-{new[6:]}" if new else "?",
            "outdated": bool(built and new and new > built), "can_update": has_updater,
            "page": rel.get("html_url"),
            "note": "Your scripts, uosc and mpv.conf (%APPDATA%\\mpv) aren't touched by the update."}


def _fingerprint(root):
    """sha256 of every file under root (to prove an update didn't touch it)."""
    out = {}
    for dp, dn, fn in os.walk(root):
        for f in fn:
            p = os.path.join(dp, f)
            try:
                with open(p, "rb") as fh:
                    out[os.path.relpath(p, root)] = hashlib.sha256(fh.read()).hexdigest()
            except OSError:
                pass
    return out


def _mpv_updater_settings(folder):
    """mpv's updater keeps its choices in settings.xml. Fill in the ones still "unset" (yours are
    kept): channel "daily" = shinchiro's GitHub builds - the same source the check above uses (the
    default "weekly" channel reads SourceForge, which refuses the updater's requests (403), so it
    never finds a build); your current build type; delete the download; no extra ffmpeg. With
    nothing unset it also runs without questions."""
    import xml.etree.ElementTree as ET
    path = os.path.join(folder, "settings.xml")
    if not os.path.isfile(path):
        return
    tree = ET.parse(path)
    root = tree.getroot()
    want = {"channel": "daily", "autodelete": "true", "getffmpeg": "false"}
    changed = False
    for tag, value in want.items():
        el = root.find(tag)
        if el is None:
            el = ET.SubElement(root, tag)
        if (el.text or "unset").strip() == "unset":
            el.text = value
            changed = True
    arch = root.find("arch")
    if arch is not None and (arch.text or "unset").strip() == "unset":
        arch.text = "x86_64"
        changed = True
    if changed:
        tree.write(path, encoding="utf-8")


def mpv_update(exe):
    folder = os.path.dirname(exe)
    updater = os.path.join(folder, "updater.bat")
    if not os.path.isfile(updater):
        return {"ok": False, "message": "This mpv has no updater.bat - use the release page."}
    _, out = _run(["tasklist", "/FI", "IMAGENAME eq mpv.exe"])
    if "mpv.exe" in out:
        return {"ok": False, "message": "mpv is running - close all players first, then update."}
    _mpv_updater_settings(folder)
    config = os.path.join(os.environ.get("APPDATA", ""), "mpv")
    before = _fingerprint(config)
    built_before, _ = _mpv_build_date(exe)
    # its own updater, in a console you can watch; its questions take their defaults after 9 s
    p = subprocess.Popen(["cmd", "/c", updater], cwd=folder, creationflags=CREATE_NEW_CONSOLE)
    try:
        p.wait(timeout=1200)
    except subprocess.TimeoutExpired:
        return {"ok": False, "message": "The mpv updater is still running - check its window."}
    after = _fingerprint(config)
    changed = sorted(k for k in set(before) | set(after) if before.get(k) != after.get(k))
    built_after, _ = _mpv_build_date(exe)
    msg = (f"mpv updated: build {built_before} -> {built_after}." if built_after != built_before
           else f"mpv build {built_after} - the updater didn't install a newer build (see its window for why).")
    if changed:
        msg += f" Note: {len(changed)} file(s) in %APPDATA%\\mpv changed during the update: {', '.join(changed[:5])}"
    else:
        msg += " Your scripts, uosc and mpv.conf are untouched (checked)."
    return {"ok": True, "message": msg, "config_changed": changed}

"""WebView2 browser-extension support for the app's windows (used for LiveTL in the chat window).

pywebview starts WebView2 through the WinForms CreationProperties, which can't switch extensions
on. This swaps in a WebView2 subclass that first creates the WebView2 environment itself, with
AreBrowserExtensionsEnabled, using the same data folder and browser arguments pywebview set up.
It also routes new-window requests for extension pages (LiveTL's "Open LiveTL", "TL Popout", ...)
to app windows instead of the system browser, which can't open them.
"""
import base64
import glob
import hashlib
import json
import os
import re
import shutil
import threading
import time

from core.common import store

_enabled = False
CACHE_ARGS = "--disk-cache-size=67108864"     # 64 MB browser cache (stream thumbnails pile up otherwise)
_new_window_handler = None


def enable(new_window_handler):
    """Call before the first window is created. new_window_handler(url) opens an app window."""
    global _enabled, _new_window_handler
    _new_window_handler = new_window_handler
    if _enabled:
        return
    from webview.platforms import edgechromium
    from System import Action
    from System.Threading.Tasks import TaskScheduler
    from Microsoft.Web.WebView2.Core import CoreWebView2Environment, CoreWebView2EnvironmentOptions
    from Microsoft.Web.WebView2.WinForms import WebView2

    class ExtWebView2(WebView2):
        __namespace__ = "StreamlinkYouTubeGui"

        def EnsureCoreWebView2Async(self, env=None):
            props = self.CreationProperties
            opts = CoreWebView2EnvironmentOptions()
            opts.AreBrowserExtensionsEnabled = True
            opts.AdditionalBrowserArguments = (props.AdditionalBrowserArguments or "") + " " + CACHE_ARGS
            sched = TaskScheduler.FromCurrentSynchronizationContext()
            task = CoreWebView2Environment.CreateAsync(None, props.UserDataFolder, opts)
            me = self

            def created(t):
                super(ExtWebView2, me).EnsureCoreWebView2Async(t.Result)

            task.ContinueWith(Action[type(task)](created), sched)
            return task

    edgechromium.WebView2 = ExtWebView2

    original = edgechromium.EdgeChrome.on_new_window_request

    def on_new_window_request(self, sender, args):
        url = str(args.get_Uri())
        # extensions open "welcome"/"first run" pages and their homepage when installed: ignore those
        if (url.startswith("chrome-extension://") and re.search(r"/(welcome|first-?run|dashboard)\.html", url)) \
                or url.rstrip("/") in ("https://livetl.app",):
            args.set_Handled(True)
            return
        if url.startswith("chrome-extension://") and _new_window_handler:
            args.set_Handled(True)
            # create the window off the UI thread (create_window waits for the UI thread)
            threading.Thread(target=_new_window_handler, args=(url,), daemon=True).start()
            return
        return original(self, sender, args)

    edgechromium.EdgeChrome.on_new_window_request = on_new_window_request
    _enabled = True


def install(window, path, log, on_ok=None):
    """Install an unpacked extension into the (shared) profile of the app's windows.
    on_ok() runs when the install worked."""
    from System import Action

    def run():
        try:
            core = window.native.browser.webview.CoreWebView2
            task = core.Profile.AddBrowserExtensionAsync(path)

            def done(t):
                if t.IsFaulted:
                    msg = str(t.Exception.InnerException or t.Exception)
                    # reading back the extension object fails in the .NET interop layer even though
                    # the install itself succeeds; only report real failures
                    if "ICoreWebView2BrowserExtension" not in msg:
                        log("extensions", "warning", f"Could not load {os.path.basename(path)}: {msg[:200]}")
                        return
                if on_ok:
                    on_ok()
            task.ContinueWith(Action[type(task)](done))
        except Exception as e:
            log("extensions", "warning", f"Could not load {os.path.basename(path)}: {e}")

    try:
        window.native.Invoke(Action(run))
    except Exception as e:
        log("extensions", "warning", f"Could not load {os.path.basename(path)}: {e}")


def sync(window, wanted, known, log, storage_dir=None, record=None):
    """Install the wanted extensions (once); switch off known ones that aren't wanted any more.
    record: the file that counts the starts where each extension loaded fine (see loaded_fine)."""
    for path in wanted:
        ok = (lambda p=path: loaded_fine(p, record, log)) if record else None
        if storage_dir and registered_path(storage_dir, path):
            if ok:
                ok()            # already installed from this folder and WebView2 started with it
            continue            # already installed from this folder: don't reinstall on every start
        install(window, path, log, on_ok=ok)
    unwanted = {os.path.normcase(os.path.abspath(p)) for p in known} - \
               {os.path.normcase(os.path.abspath(p)) for p in wanted}
    # wanted ones already installed may have been switched off at runtime (set_enabled): on again
    rewanted = [p for p in wanted if storage_dir and registered_path(storage_dir, p)]
    if not unwanted and not rewanted:
        return
    from System import Action
    from System.Threading.Tasks import TaskScheduler

    def run():
        try:
            core = window.native.browser.webview.CoreWebView2
            task = core.Profile.GetBrowserExtensionsAsync()

            def got(t):
                try:
                    keywords = [keyword(u) for u in unwanted]
                    on_words = [keyword(u) for u in rewanted]
                    for ext in t.Result:
                        try:
                            name = str(ext.Name).lower()
                            if ext.IsEnabled and any(k in name for k in keywords):
                                ext.EnableAsync(False)
                            elif not ext.IsEnabled and any(k in name for k in on_words):
                                ext.EnableAsync(True)
                        except Exception:
                            pass
                except Exception as e:
                    log("extensions", "warning", f"Could not list extensions: {e}")
            # back on the UI thread: WebView2's extension objects can't be read from a pool thread (E_NOINTERFACE)
            task.ContinueWith(Action[type(task)](got), TaskScheduler.FromCurrentSynchronizationContext())
        except Exception as e:
            log("extensions", "warning", f"Could not list extensions: {e}")
    window.native.Invoke(Action(run))


def keyword(path):
    """Folder name -> a word in the extension's display name."""
    base = os.path.basename(os.path.normpath(path)).lower()
    return {"livetl": "livetl", "ubolite": "ublock"}.get(base, base)


def set_enabled(window, path, on, log, timeout=5.0):
    """Switch an installed extension on / off while the app runs (the profile's extension list -> EnableAsync).
    Not installed yet and on -> installed now. -> True when done, False when it can't be done at runtime (the
    browser has no extension support this run, no window, a timeout) - then the next start applies the setting."""
    done, box = threading.Event(), {"ok": False}
    word = keyword(path)
    try:
        from System import Action
        from System.Threading.Tasks import TaskScheduler
        form = window.native
    except Exception:
        return False

    def finish(ok):
        box["ok"] = bool(ok)
        done.set()

    def run():
        try:
            core = form.browser.webview.CoreWebView2
            if core is None:
                finish(False)
                return
            task = core.Profile.GetBrowserExtensionsAsync()

            def got(t):
                try:
                    if t.IsFaulted:
                        finish(False)
                        return
                    found = False
                    for ext in t.Result:
                        if word in str(ext.Name).lower():
                            found = True
                            if bool(ext.IsEnabled) != bool(on):
                                ext.EnableAsync(bool(on))
                    if found or not on:
                        finish(True)
                    else:
                        install(window, path, log, on_ok=lambda: finish(True))
                except Exception as e:
                    log("extensions", "warning", f"Could not switch {os.path.basename(path)}: {e}")
                    finish(False)
            # back on the UI thread (see the sweep above); finish() only sets an Event, so nothing waits there
            task.ContinueWith(Action[type(task)](got), TaskScheduler.FromCurrentSynchronizationContext())
        except Exception as e:
            log("extensions", "warning", f"Could not switch {os.path.basename(path)}: {e}")
            finish(False)

    try:
        form.BeginInvoke(Action(run))         # never waits on the UI thread itself; the wait below has a timeout
    except Exception as e:
        log("extensions", "warning", f"Could not switch {os.path.basename(path)}: {e}")
        return False
    return done.wait(timeout) and box["ok"]


# ------------------------------------------------ old copies of updated extensions
KEEP_STARTS = 2                  # good starts with an updated version before its .backup goes...
KEEP_DAYS = 7                    # ...and at least a week of use ("registered" isn't proof it really works)
_ok_lock = threading.Lock()
_ok_seen = set()                 # counted once per app start


def _version(path):
    m = store.read_json(os.path.join(path, "manifest.json"), {})
    return str(m.get("version") or "") if isinstance(m, dict) else ""


def loaded_fine(path, record, log, now=None):
    try:
        _loaded_fine(path, record, log, now if now is not None else time.time())
    except Exception as e:           # runs on a WebView2 callback thread: never fail silently
        log("extensions", "warning", f"Couldn't record the extension start: {e}")


def _loaded_fine(path, record, log, now):
    """This start the extension in `path` loaded fine: count it for its version (record = a JSON file
    {folder name: {"version", "starts"}}). After KEEP_STARTS such starts with the same version, the
    roll-back copy core/desktop/components.py made when it was updated (<path>.backup) is removed."""
    name = os.path.basename(os.path.normpath(path))
    ver = _version(path)
    with _ok_lock:                   # the record file only
        if name.lower() in _ok_seen:
            return
        _ok_seen.add(name.lower())
        data = store.read_json(record, {})
        data = data if isinstance(data, dict) else {}
        cur = data.get(name) if isinstance(data.get(name), dict) else {}
        same = cur.get("version") == ver
        prev = cur.get("starts") if isinstance(cur.get("starts"), int) and not isinstance(cur.get("starts"), bool) else 0
        since = cur.get("since") if same and isinstance(cur.get("since"), (int, float)) and not isinstance(cur.get("since"), bool) else now
        starts = prev + 1 if same else 1
        data[name] = {"version": ver, "starts": starts, "since": since}
        try:
            store.write_json(record, data, indent=1)
        except OSError as e:
            log("extensions", "warning", f"Couldn't save {os.path.basename(record)}: {e}")
            return
    backup = os.path.normpath(path) + ".backup"
    if starts >= KEEP_STARTS and now - since >= KEEP_DAYS * 86400 and os.path.isdir(backup):
        try:
            shutil.rmtree(backup)
            log("extensions", "info", f"Removed the old copy of {name} ({os.path.basename(backup)}): "
                                      f"version {ver or '?'} has run fine for {KEEP_DAYS}+ days ({starts} starts)")
        except OSError as e:
            log("extensions", "warning", f"Couldn't remove {os.path.basename(backup)}: {e}")


def prune_other_copies(storage_dir, wanted, log):
    """Before WebView2 starts: drop old installs of our extensions whose id came from their folder
    path (before the manifests had a fixed "key"), so LiveTL/HyperChat isn't injected twice.
    With the key every folder (source or the exe's _internal) gives the same id, so nothing is
    removed on later starts. WebView2's extension list can't be read through the .NET bridge, so
    the profile's registry is edited directly (entry + its integrity record)."""
    names = {os.path.basename(p).lower() for p in wanted}
    keep_ids = {manifest_id(p) for p in wanted} - {None}
    removed = 0
    for f in glob.glob(os.path.join(storage_dir, "**", "*Preferences"), recursive=True):
        try:
            with open(f, "r", encoding="utf-8") as fh:
                d = json.load(fh)
        except (OSError, ValueError):
            continue
        settings = (d.get("extensions") or {}).get("settings") or {}
        stale = [eid for eid, e in settings.items()
                 if e.get("path") and os.path.basename(e["path"]).lower() in names and eid not in keep_ids]
        if not stale:
            continue
        macs = (((d.get("protection") or {}).get("macs") or {}).get("extensions") or {}).get("settings") or {}
        for eid in stale:
            settings.pop(eid, None)
            macs.pop(eid, None)
        store.write_json(f, d, compact=True, ensure_ascii=True)
        removed += len(stale)
    if removed:
        log("extensions", "info", f"Removed {removed} old extension install(s) (one-time switch to fixed extension ids)")


def webview_class():
    """The WebView2 control class to use for extra views (extension-enabled if enable() ran)."""
    from webview.platforms import edgechromium
    return edgechromium.WebView2


def manifest_id(path):
    """The extension id fixed by the manifest's "key" (the same from any folder), or None."""
    try:
        with open(os.path.join(path, "manifest.json"), "r", encoding="utf-8") as fh:
            key = json.load(fh).get("key")
    except (OSError, ValueError):
        return None
    if not key:
        return None
    digest = hashlib.sha256(base64.b64decode(key)).hexdigest()[:32]
    return "".join(chr(ord("a") + int(c, 16)) for c in digest)


def _registered(storage_dir):
    """{extension id: folder} of the unpacked extensions in the profile's (Secure) Preferences."""
    out = {}
    for f in glob.glob(os.path.join(storage_dir, "**", "*Preferences"), recursive=True):
        try:
            with open(f, "r", encoding="utf-8") as fh:
                d = json.load(fh)
        except (OSError, ValueError):
            continue
        for eid, e in ((d.get("extensions") or {}).get("settings") or {}).items():
            if e.get("path"):
                out[eid] = e["path"]
    return out


def registered_path(storage_dir, path):
    """True when this extension is installed from exactly this folder."""
    want = os.path.normcase(os.path.abspath(path))
    eid = manifest_id(path)
    for i, p in _registered(storage_dir).items():
        if os.path.normcase(os.path.abspath(p)) == want and (eid is None or i == eid):
            return True
    return False


def extension_id(storage_dir, path):
    """The installed extension's id: fixed by its manifest key (else looked up by folder)."""
    eid = manifest_id(path)
    if eid:
        return eid          # fixed id (the profile file is written lazily, so don't wait for it)
    want = os.path.normcase(os.path.abspath(path))
    for i, p in _registered(storage_dir).items():
        if os.path.normcase(os.path.abspath(p)) == want:
            return i
    return None

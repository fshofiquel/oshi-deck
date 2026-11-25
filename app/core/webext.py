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
import threading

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


def install(window, path, log):
    """Install an unpacked extension into the (shared) profile of the app's windows."""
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
            task.ContinueWith(Action[type(task)](done))
        except Exception as e:
            log("extensions", "warning", f"Could not load {os.path.basename(path)}: {e}")

    try:
        window.native.Invoke(Action(run))
    except Exception as e:
        log("extensions", "warning", f"Could not load {os.path.basename(path)}: {e}")


def sync(window, wanted, known, log, storage_dir=None):
    """Install the wanted extensions (once); switch off known ones that aren't wanted any more."""
    for path in wanted:
        if storage_dir and registered_path(storage_dir, path):
            continue            # already installed from this folder: don't reinstall on every start
        install(window, path, log)
    unwanted = {os.path.normcase(os.path.abspath(p)) for p in known} - \
               {os.path.normcase(os.path.abspath(p)) for p in wanted}
    if not unwanted:
        return
    from System import Action

    def run():
        try:
            core = window.native.browser.webview.CoreWebView2
            task = core.Profile.GetBrowserExtensionsAsync()

            def got(t):
                try:
                    # folder name -> word in the extension's display name
                    keywords = [{"livetl": "livetl", "ubolite": "ublock"}.get(os.path.basename(u).lower(),
                                                                               os.path.basename(u).lower())
                                for u in unwanted]
                    for ext in t.Result:
                        try:
                            name = str(ext.Name).lower()
                            if ext.IsEnabled and any(k in name for k in keywords):
                                ext.EnableAsync(False)
                        except Exception:
                            pass
                except Exception as e:
                    log("extensions", "warning", f"Could not list extensions: {e}")
            task.ContinueWith(Action[type(task)](got))
        except Exception as e:
            log("extensions", "warning", f"Could not list extensions: {e}")
    window.native.Invoke(Action(run))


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
        tmp = f + ".tmp"
        with open(tmp, "w", encoding="utf-8") as fh:
            json.dump(d, fh, separators=(",", ":"))
        os.replace(tmp, f)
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

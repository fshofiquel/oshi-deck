"""Oshi Deck (until 1.47: Streamlink YouTube GUI) - a Streamlink Twitch GUI style desktop app for YouTube live streams.

Run with:  pythonw app\\main.py   (or run.bat)
"""
import collections
import ctypes
import os
import sys
import threading
import time
import traceback

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import webview  # noqa: E402

from core.desktop import system  # noqa: E402
from core.sources.innertube import InnerTube  # noqa: E402
from core.monitoring.monitor import Monitor  # noqa: E402
from core.playback.player import Progress  # noqa: E402
from core.desktop.settings import DATA_DIR, Follows, Settings  # noqa: E402
from core.playback.streaming import StreamManager  # noqa: E402
from appinfo import LIVETL_DIR, UBOL_DIR, UI_INDEX, WEBVIEW_DIR, X_COOKIES  # noqa: E402
from api import Api  # noqa: E402

from shell.accounts import AccountsMixin  # noqa: E402
from shell.events import EventsMixin  # noqa: E402
from shell.notify import NotifyMixin  # noqa: E402
from shell.talentdata import TalentDataMixin  # noqa: E402
from shell.window import WindowMixin  # noqa: E402


class App(AccountsMixin, EventsMixin, NotifyMixin, TalentDataMixin, WindowMixin):
    """The desktop app: state here (__init__), behaviour in the mixins (app/shell/)."""

    def __init__(self):
        self.settings = Settings()
        self.follows = Follows()
        self.window = None
        self.ready = False
        system._fullscreen_mode = lambda: self.settings.get("notify_fullscreen") or "hold"
        # events for the window go through one delivery thread (see emit): a background job never waits
        # for the window itself
        self._evq = collections.deque()
        self._evq_cv = threading.Condition()
        self._ev_thread = None
        self._ev_stuck = 0
        self._like_lock = threading.Lock()  # one background like at a time (shell/accounts.py _like_one)
        self._window_at_close = None
        self.quitting = False
        self.logbuf = collections.deque(maxlen=2000)
        self.tray = None
        self.pending_launch = []
        self.account = None
        self.chat_windows = {}
        self.frame = None             # core.nativeframe.NativeFrame: native snapping / maximize
        self.progress = Progress()
        self.innertube = InnerTube(self.cookies_path)
        self.collabs = {}             # collab group id -> CollabGroup
        from core.sources.holodex import Holodex
        self.holodex = Holodex(self.settings, self.log, self._on_tags)
        self.holodex.on_activity = lambda a: self.emit("holodex-activity", a)
        self.holodex.on_placeholders = self._on_placeholders
        from core.sources.orgdir import OrgDir
        # company / branch / group pages: every talent of an org (Holodex), wiki summaries
        self.orgdir = OrgDir(self.settings, self.log, self.emit, self.holodex.tags, lambda: self.follows.all())
        from core.desktop.updates import UpdateWatch
        self.updates = UpdateWatch(self.emit, self.log)       # daily component update check
        from core.sources.vtwiki import VTWiki
        # oshi marks; a newly matched wiki page also lets its talent's profile be looked up
        self.vtwiki = VTWiki(self.log, lambda info: (self.emit("wiki", info), self.profiles.poke(), self.talentlogos.poke(),
                                                     self._emit_talents()))
        self.vtwiki.on_activity = lambda a: self.emit("wiki-activity", a)
        from core.sources.profiles import Profiles
        # talent profiles (official site, else the VTuber wiki): profile page, calendar dates, birthday notifications
        self.profiles = Profiles(self.settings, self.log, lambda: self.emit("profiles", self.profiles_index()), self.vtwiki)
        self.profiles.on_activity = lambda a: self.emit("profiles-activity", a)
        from core.sources.talentlogos import TalentLogos
        # talents' name logos (Hololive Fan Wiki) for the cards, channel list and profiles
        self.talentlogos = TalentLogos(self.log, self._emit_talent_logos, self.vtwiki)
        self._logos_sent = {}         # key -> logo already sent to the UI (only new ones are sent)
        from core.sources.clips import TalentMedia
        self.talent_media_src = TalentMedia(self.holodex)      # clips & songs on the talent page (on demand)
        from core.desktop.oshi import Oshi
        self.oshi = Oshi()                # your oshi: 1-3 stars per talent (core/desktop/oshi.py)
        from core.sources.outfits import Outfits
        # talents' outfits (About > Outfits on the talent page), new ones checked daily
        self.outfits = Outfits(self.log, self._on_new_outfits, self.vtwiki, follows_fn=self.active_follows)
        self._logos_lock = threading.Lock()
        from core.sources.songs import SongLibrary
        from core.playback.music import MusicPlayer
        from core.desktop.playlists import Playlists
        # the Music page: songs of your talents' setlists (Holodex), the hidden-mpv player, playlists
        self.songs = SongLibrary(self.holodex, self.active_follows, self.oshi_tier, self.log, self.emit)
        self.music = MusicPlayer(self.settings, self.log, self.emit, self.cookies_path,
                                 pool_fn=lambda: self.songs.library()["songs"], tier_fn=self.oshi_tier)
        self.playlists = Playlists()
        from core.sources.avatars import Avatars
        # local copies of followed channels' avatars (the image servers rate-limit a page full of them)
        self.avatars = Avatars(self.log, self._emit_avatar)
        from core.sources.talents import Talents
        # a talent's channels on several platforms belong together (data/talents.json)
        self.talents = Talents(self.vtwiki, self.follows.all)
        self.talents.log = self.log
        from core.desktop import prune
        # data of channels you unfollowed: noted in data/unfollowed.json, removed from the caches after 30 days
        self.unfollowed = prune.Unfollowed(os.path.join(DATA_DIR, "unfollowed.json"), self.log)
        self.follows.unfollowed = self.unfollowed
        self._talents_sent = None
        self._talents_lock = threading.Lock()
        from core.sources.newchannels import NewChannels
        # channels of followed talents that you don't follow yet (e.g. they started a Twitch channel)
        self.newchannels = NewChannels(self.vtwiki, self.profiles, on_update=self._on_new_channels)
        self.newchannels.on_activity = lambda a: self.emit("newchannels-activity", a)
        from core.sources.graduation import Graduation
        # graduated talents: a badge, and nothing checks them any more (data/graduated.json = your marks)
        self.graduation = Graduation(self.follows.all, self.talents, self.vtwiki, self.newchannels, self.holodex)
        from core.sources.posts import Posts
        # YouTube community posts (incl. members-only ones with your YouTube sign-in) for the Posts feed
        self.posts = Posts(self.log, self._on_new_posts, self.innertube,
                           lambda: [f"youtube:{f['id']}" for f in self.active_follows() if f.get("provider") == "youtube"])
        self.posts.on_activity = lambda a: self.emit("posts-activity", a)
        from core.desktop.backup import Backup
        from core.desktop.gdrive import GDrive
        # backups of your follows / talents / settings: a local folder, and your Google Drive when signed in
        self.gdrive = GDrive(self.settings, self.log, on_signed_in=lambda st: self.emit("backup", self.backup_status()))
        from core.sources.ytdata import YouTubeData
        self.ytdata = YouTubeData(self.settings, self.log, on_signed_in=lambda st: self.emit("ytaccount", st))
        self.backup = Backup(self.settings, self.log, on_update=lambda st: self.emit("backup", self.backup_status()))
        self.backup.after_backup = lambda path: self.gdrive.upload(path) if self.gdrive.is_signed_in() else None
        from core.sources.otherlive import OtherLive
        # followed accounts on Kick / TwitCasting / bilibili / SOOP / SHOWROOM...: live checks via Streamlink
        self.otherlive = OtherLive(self.settings, self.log, self._on_other_live, self.active_follows)
        self.otherlive.on_activity = lambda a: self.emit("otherlive-activity", a)
        self._other_live_keys = set()
        from core.sources.tweets import Tweets
        # followed talents' own tweets via your X sign-in + gallery-dl (off until switched on)
        # new tweets may include the official org accounts' (Home > Official news): refresh that list too
        self.tweets = Tweets(self.settings, self.log, lambda n: (self.emit("tweets", n), self.emit("news", self._home_news())),
                             self._active_x_handles, X_COOKIES)
        self.tweets.on_activity = lambda a: self.emit("tweets-activity", a)
        from core.sources.officialnews import OfficialNews
        # hololive's official news feed (Home); the official X accounts come through self.tweets
        self.officialnews = OfficialNews(self.log, lambda n: self.emit("news", self._home_news()))
        from core.sources.spaces import Spaces
        # X Spaces the talents tweeted a link to: live ones in Followed streams (needs the tweet feed)
        self.spaces = Spaces(self.settings, self.log, self._on_spaces, self.tweets, X_COOKIES, avatar_fn=self._avatar_of)
        self._spaces_live = set()
        self.talentlogos.on_activity = lambda a: self.emit("talent-logos-activity", a)
        from core.monitoring.history import History
        self.history = History()      # past streams for the calendar (data/history.json)
        # each recorded stream keeps who was in it (Holodex), for "collab partners" on the talent page
        self.history.enrich = lambda s: ({"collab": self.holodex.mentions_of(s["video_id"])}
                                         if s.get("video_id") and s.get("provider") == "youtube" else None)
        self.monitor = Monitor(self.settings, self.follows, self._on_monitor, self._on_went_live, self.log,
                               history=self.history)
        self.monitor.on_uploads = lambda: self.emit("uploads", self.monitor.recent_uploads())
        self.monitor.active_fn = self.graduation.active     # graduated talents aren't checked
        # Holodex's sweep finds your Holodex channels' streams, so their RSS is only an hourly backup
        self.holodex.on_streams = self.monitor.add_candidates
        self.monitor.covered_fn = self.holodex.covers
        # Holodex placeholders (events, other platforms, announced streams) join the stream list
        self.monitor.extra_fn = lambda: (self.holodex.placeholders + self.holodex.guests + self.otherlive.streams()
                                         + self.spaces.streams())
        self._ph_seen = {}            # Holodex extra key -> status, for their notifications
        self._ph_baselined = set()    # Holodex batches ("placeholder", "guest") seen once since start
        self._notified = self._load_notified()     # "live:<key>" / "soon:<key>" -> time (14 days)
        self.monitor.on_progress = lambda p: self.emit("monitor-progress", p)   # live progress bar
        self.streams = StreamManager(self.settings, self._on_session, self.log, self.open_chat,
                                     self.cookies_path, self.innertube, self.progress)
        self.streams.other_cookies = lambda p: X_COOKIES if p == "x" else None
        # the native panel mpv renders into on the in-app video page (the window is created later)
        from core.playback.embed import VideoPanel
        self.video_panel = VideoPanel(lambda: getattr(self.window, "native", None) if self.window else None, self.log,
                                      settings=self.settings)
        self.video_panel.on_popped_in = self.streams.popout_closed      # you closed the pop-out window
        self.streams.panel = self.video_panel
        self.taskbar = None           # core.desktop.taskbar.Taskbar (made once the window is shown)
        self.strip = None             # core.desktop.strip.MiniStrip (the mini player above the tray)
        self.streams.emit = lambda name, data: self.emit(name, data)        # the overlay's "player-action"s -> the page


def _wait_for_exit(pid, timeout_ms=60000):
    """Restart: wait until the previous copy of the app (pid) has exited. -> False only if it's still running
    after the timeout (then a pending restore must not be applied - it would race the old app's last writes)."""
    k32 = ctypes.windll.kernel32
    h = k32.OpenProcess(0x00100000, False, pid)                 # SYNCHRONIZE
    if not h:
        return True                                             # already gone
    try:
        return k32.WaitForSingleObject(h, timeout_ms) == 0      # WAIT_OBJECT_0 = it exited
    finally:
        k32.CloseHandle(h)


def _rename_2_0(app):
    """First start as Oshi Deck: a backup first, then autostart / links / shortcuts moved over to this exe
    (system.migrate_rename - safe to repeat; each step logged, a failure never stops the app)."""
    try:
        res = app.backup.run("before the 2.0 rename")
        app.log("backup", "info" if res.get("ok") else "warning", "Before the 2.0 rename: " + (res.get("message") or ""))
    except Exception as e:
        app.log("backup", "warning", f"The backup before the 2.0 rename failed: {e}")
    exe = sys.executable if getattr(sys, "frozen", False) else None      # a source run has no exe / shortcuts
    ok = False
    try:
        ok = system.migrate_rename(os.path.dirname(exe) if exe else "", bool(app.settings.get("run_at_startup")),
                                   log=lambda msg: app.log("app", "info", "2.0 rename: " + msg), exe=exe).ok
    except Exception as e:
        app.log("app", "warning", f"2.0 rename: {e}")
    if ok:                                           # a part that failed is tried again on the next start
        app.settings.update({"renamed_2_0": True})


def main():
    wait = next((a for a in sys.argv[1:] if a.startswith("--wait-for=")), None)
    old_gone = True
    if wait:
        try:
            old_gone = _wait_for_exit(int(wait.split("=", 1)[1]))
        except ValueError:
            pass
    from core.desktop.settings import clean_tmp
    threading.Thread(target=clean_tmp, daemon=True).start()
    args = sys.argv[1:]
    start_hidden = "--minimized" in args            # started with Windows: straight to the tray
    arg = next((a for a in args if not a.startswith("--")), "")
    # second instance? hand over and exit (a startup launch while already running does nothing)
    if system.send_to_running(arg or ("noop" if start_hidden else "show")):
        return

    # before anything loads data: a restore chosen last time (core/desktop/restore.py), then format upgrades
    # (core/common/migrate.py). Only this, the one running copy, and only once the old copy has exited.
    from core.common import migrate
    from core.desktop import restore
    startup_notes = []
    if old_gone:
        try:
            restored = restore.apply_pending(DATA_DIR)
        except Exception as e:                           # never stop the app from starting
            restored = {"ok": False, "kind": "restore", "message": f"The restore couldn't be applied ({e})"}
    else:
        restored = {"ok": False, "kind": "restore", "message": "The previous window didn't close in time - the restore "
                    "waits for the next start"} if restore.pending(DATA_DIR) else None
    startup_notes += migrate.run(DATA_DIR)

    system.set_app_user_model_id()
    app = App()
    app.restore_result = restored
    if restored:
        app.log("backup", "info" if restored.get("ok") else "warning", restored.get("message") or "")
    for note in startup_notes:
        app.log("app", "info", note)
    system.make_icon((204, 0, 0) if app.settings.get("accent") == "red" else (100, 65, 165))
    system.register_protocol()
    if not app.settings.get("renamed_2_0"):        # first 2.0 start (build.py normally did it already)
        threading.Thread(target=_rename_2_0, args=(app,), name="rename-2-0", daemon=True).start()
    system.listen(app.handle_command)
    if arg.startswith(tuple(p + "://" for p in system.PROTOCOLS)):
        threading.Timer(1.0, lambda: app.handle_command(arg)).start()

    api = Api(app)
    win = app.settings.get("window") or {}
    pos = {}
    if os.environ.get("YTSLGUI_TEST_POS"):          # automated UI tests: place the window off-screen
        x, y = os.environ["YTSLGUI_TEST_POS"].split(",")
        pos = {"x": int(x), "y": int(y), "focus": False}   # and never take focus from the user
    # a version stamp on the page URL so WebView2 never shows a stale cached copy of the UI after an update
    app.window = webview.create_window(
        "Oshi Deck", f"{UI_INDEX}?v={int(time.time())}", js_api=api,
        width=int(win.get("width") or 1200), height=int(win.get("height") or 720),
        min_size=(960, 540), frameless=True, easy_drag=False,
        background_color="#212121" if app.settings.get("theme") == "grey" else "#000000",
        hidden=bool(app.settings.get("start_minimized")) or start_hidden,
        text_select=False, **pos,
    )

    def on_closing():
        if app.quitting:
            return True
        if app.settings.get("close_to_tray") and app.tray:
            app.window.hide()
            return False
        app.remember_window()
        app.quitting = True
        app.monitor.stop()
        if app.tray:
            app.tray.stop()
        return True

    def on_resized(width, height):
        if app.quitting:
            return                  # being closed: not a size you picked
        if app.expanded:
            return                  # don't remember the maximized size as the normal size
        try:
            from System.Windows.Forms import FormWindowState
            if app.window.native.WindowState == FormWindowState.Minimized:
                return
        except Exception:
            pass
        w = dict(app.settings.get("window") or {})
        w["width"], w["height"] = width, height
        app.settings.data["window"] = w

    # browser extensions for the app's windows: LiveTL (chat) and uBlock Origin Lite (ads)
    extensions = []
    if app.settings.get("chat_livetl", True) and os.path.isdir(LIVETL_DIR):
        extensions.append(LIVETL_DIR)
    if app.settings.get("adblock", True) and os.path.isdir(UBOL_DIR):
        extensions.append(UBOL_DIR)
    if extensions:
        try:
            from core.desktop import webext
            # drop copies installed from another folder (source vs exe) before WebView2 starts
            webext.prune_other_copies(WEBVIEW_DIR, [LIVETL_DIR, UBOL_DIR], app.log)
            webext.enable(app.open_extension_page)
        except Exception:
            extensions = []
            app.log("extensions", "warning", "Browser extensions unavailable: " + traceback.format_exc(limit=1))

    def on_shown():
        if extensions:
            from core.desktop import webext

            def install_all():
                webext.sync(app.window, extensions, [LIVETL_DIR, UBOL_DIR], app.log, WEBVIEW_DIR,
                            record=os.path.join(DATA_DIR, "extensions-loaded.json"))
            # give WebView2 a moment to finish initialising before installing
            threading.Timer(2.0, install_all).start()
        # touch the WinForms form only from its own UI thread (doing it from another thread deadlocks)
        try:
            from System import Action
            from System.Drawing import Icon
            form = app.window.native
            form.BeginInvoke(Action(lambda: setattr(form, "Icon", Icon(system.ICON_ICO))))
        except Exception:
            pass
        # native window behaviour behind the app's own title bar (snapping, real maximize)
        try:
            from System import Action
            from core.desktop.nativeframe import NativeFrame
            form = app.window.native

            def install_frame():
                try:
                    app.frame = NativeFrame(int(form.Handle.ToInt64()), app._on_maximized)
                    app.frame.install()
                    if win.get("maximized") and not pos:
                        if form.Visible:
                            app.frame.set_maximized(True)
                        else:
                            # started hidden (tray): maximizing would show it - wait until it's shown
                            def on_visible(sender, args):
                                if form.Visible:
                                    form.VisibleChanged -= on_visible
                                    app.frame.set_maximized(True)
                            form.VisibleChanged += on_visible
                except Exception:
                    app.frame = None
                    app.log("app", "warning", "Native window frame unavailable: " + traceback.format_exc(limit=1))
            form.BeginInvoke(Action(install_frame))

            def install_taskbar():
                # back 10 s / play-pause / forward 10 s on the taskbar thumbnail, for the video playing in the app
                try:
                    from core.desktop.taskbar import Taskbar
                    app.taskbar = Taskbar(int(form.Handle.ToInt64()), app.streams.taskbar_action, app.log,
                                          invoke=lambda fn: form.BeginInvoke(Action(fn)))
                    if app.taskbar.install():
                        app.streams.on_player = app.taskbar.update
                        app.taskbar.update(app.streams.player_state())
                except Exception:
                    app.taskbar = None
                    app.log("app", "warning", "Taskbar buttons unavailable: " + traceback.format_exc(limit=1))
            form.BeginInvoke(Action(install_taskbar))

            def install_strip():
                # the mini player strip above the tray (2.10.0) - while the app isn't in front
                try:
                    from core.desktop import strip

                    def views():
                        panel = app.streams.panel
                        popped = bool(panel and hasattr(panel, "is_popped") and panel.is_popped())
                        return strip.video_view(app.streams.embedded(), popped), strip.music_view(app.music.state())

                    app.strip = strip.MiniStrip(app.settings, views,
                                                lambda action, view: strip.run_action(action, view, app.streams, app.music),
                                                app.show_window, app.log)
                    app.strip.install()
                except Exception:
                    app.strip = None
                    app.log("app", "warning", "Mini player strip unavailable: " + traceback.format_exc(limit=1))
            form.BeginInvoke(Action(install_strip))

            def memory_level(*_):
                # hidden in the tray / minimized: let WebView2 trim memory; back to normal when shown
                from System.Windows.Forms import FormWindowState
                from Microsoft.Web.WebView2.Core import CoreWebView2MemoryUsageTargetLevel as Level
                low = (not form.Visible) or form.WindowState == FormWindowState.Minimized
                if getattr(app, "_memory_low", None) == low:
                    return
                try:
                    core = form.browser.webview.CoreWebView2
                    if core is None:
                        return                      # browser not ready yet: the next change applies it
                    core.MemoryUsageTargetLevel = Level.Low if low else Level.Normal
                    app._memory_low = low
                except Exception:
                    pass

            def hook_memory_level():
                form.VisibleChanged += memory_level
                form.Resize += memory_level
                memory_level()
                # started hidden: the browser may not be ready yet - apply once more a bit later
                threading.Timer(20, lambda: form.BeginInvoke(Action(memory_level))).start()
            form.BeginInvoke(Action(hook_memory_level))
        except Exception:
            app.log("app", "warning", "Native window frame unavailable: " + traceback.format_exc(limit=1))

    app.window.events.shown += on_shown
    capped = []

    def on_loaded():
        # once, after the window's page has loaded (WebView2 is up): WebView2 storage over its cap ->
        # clear its HTTP cache (the size check walks the folder: on its own thread)
        if not capped:
            capped.append(True)
            threading.Thread(target=app._cap_webview_storage, args=(WEBVIEW_DIR,), name="webview-cap",
                             daemon=True).start()
    app.window.events.loaded += on_loaded
    app.window.events.closing += on_closing
    app.window.events.resized += on_resized

    def started():
        if app.settings.get("run_at_startup"):
            system.set_autostart(True)              # keep the entry pointing at this exe
        try:
            app.tray = system.Tray(app.toggle_window, app.quit,
                                   strip=(lambda: app.settings.get("mini_strip", True),
                                          lambda: app.set_mini_strip(not app.settings.get("mini_strip", True))))
            app.tray.start()
        except Exception:
            app.log("app", "warning", "Tray icon unavailable: " + traceback.format_exc(limit=1))
        app.monitor.start()
        from core.common.watchdog import Watchdog
        from core.desktop.logfiles import LOG_DIR
        app.watchdog = Watchdog(app.log, LOG_DIR)
        app.watchdog.start()
        app.updates.start(api.component_check)
        threading.Thread(target=app._soon_loop, name="notify-soon", daemon=True).start()
        app.holodex.start(app.follows.all, lambda: app.monitor.state()["streams"])
        if app.settings.get("org_frames", True):
            app.vtwiki.start(app.follows.all, lambda: app.monitor.state()["streams"])
        app.profiles.start(app.active_follows, lambda: app.monitor.state()["streams"])
        app.talentlogos.start(app.active_follows)
        app.outfits.start()
        app.songs.start()
        app.avatars.start(app.follows.all)
        app.newchannels.start(app.follows.all)
        app.tweets.start()
        app.officialnews.start()
        app.posts.start()
        app.backup.start()
        app.otherlive.start()
        app.spaces.start()
        from core.desktop import prune
        app.prune = prune.DailyPrune(lambda: prune.run(app.unfollowed, app.follows.all, app.talents,
                                                       prune.owners(app), app.log), app.log)
        app.prune.start()                              # caches of channels unfollowed 30+ days ago
        try:
            keep = {f"{f['provider']}:{f['id']}" for f in app.follows.all()}
            if keep:                                   # an empty list (couldn't be read?) never deletes copies
                app.avatars.prune(keep)                # unfollowed channels' copies
        except Exception:
            app.log("app", "warning", "Avatar clean-up failed: " + traceback.format_exc(limit=1))

        def account_startup():
            try:
                app.refresh_cookies()
            except Exception:
                app.log("account", "warning", traceback.format_exc(limit=1))
            app.load_account()
            while not app.quitting:          # Google rotates session cookies; keep the export fresh
                time.sleep(4 * 3600)
                try:
                    app.refresh_cookies()
                except Exception:
                    app.log("account", "warning", "Cookie refresh failed: " + traceback.format_exc(limit=1))
        threading.Thread(target=account_startup, name="account", daemon=True).start()

    webview.start(started, gui="edgechromium", http_server=True, private_mode=False, storage_path=WEBVIEW_DIR)
    if app._window_at_close:
        app.settings.data["window"] = app._window_at_close
    app.settings.save()
    try:
        from core.desktop import logfiles
        logfiles.save(app.logbuf)                # data/logs, newest 30 / 14 days kept
    except Exception:
        try:                                     # the log files themselves failed: leave a note in data/ instead
            with open(os.path.join(DATA_DIR, "logs-save-error.txt"), "w", encoding="utf-8") as f:
                f.write(traceback.format_exc())
        except OSError:
            pass
    os._exit(0)


if __name__ == "__main__":
    main()

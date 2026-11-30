"""Streamlink YouTube GUI - a Streamlink Twitch GUI style desktop app for YouTube live streams.

Run with:  pythonw app\\main.py   (or run.bat)
"""
import collections
import json
import ctypes
import os
import re
import subprocess
import sys
import threading
import time
import traceback
import webbrowser
from urllib.parse import quote, unquote

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import webview  # noqa: E402

from email.utils import parsedate_to_datetime  # noqa: E402

from core.desktop import system  # noqa: E402
from core.sources import youtube  # noqa: E402
from core.sources.innertube import InnerTube  # noqa: E402
from core.monitoring.monitor import Monitor  # noqa: E402
from core.playback.player import Progress  # noqa: E402
from core.desktop.settings import DATA_DIR, Follows, Settings  # noqa: E402
from core.playback.streaming import StreamManager  # noqa: E402

from appinfo import (ACCOUNT_COOKIES, LIVETL_DIR, SIGNIN_URL, UBOL_DIR, UI_INDEX,  # noqa: E402
                     WEBVIEW_DIR, X_COOKIES)
from api import Api  # noqa: E402


def write_netscape_cookies(cookies, path):
    """pywebview cookie list (SimpleCookie objects) -> Netscape cookies.txt for yt-dlp / requests."""
    lines = ["# Netscape HTTP Cookie File", "# Exported by Streamlink YouTube GUI from its signed-in session", ""]
    n = 0
    for c in cookies:
        for name, m in c.items():
            domain = m["domain"] or ".youtube.com"
            try:
                exp = int(parsedate_to_datetime(m["expires"]).timestamp()) if m["expires"] else 0
            except (TypeError, ValueError, OverflowError):
                exp = 0
            if exp < 0 or exp > 4102444800:
                exp = 0
            lines.append("\t".join([domain, "TRUE" if domain.startswith(".") else "FALSE", m["path"] or "/",
                                    "TRUE" if m["secure"] else "FALSE", str(exp), name, m.value]))
            n += 1
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8", newline="\n") as f:
        f.write("\n".join(lines) + "\n")
    os.replace(tmp, path)
    return n


def _ordinal(n):
    return f"{n}{'th' if 10 <= n % 100 <= 20 else {1: 'st', 2: 'nd', 3: 'rd'}.get(n % 10, 'th')}"


class App:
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
        self._like_lock = threading.Lock()  # one background like at a time (main.py _like_one)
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
        from core.sources.avatars import Avatars
        # local copies of followed channels' avatars (the image servers rate-limit a page full of them)
        self.avatars = Avatars(self.log, self._emit_avatar)
        from core.sources.talents import Talents
        # a talent's channels on several platforms belong together (data/talents.json)
        self.talents = Talents(self.vtwiki, self.follows.all)
        self.talents.log = self.log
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
        self.backup = Backup(self.settings, self.log, on_update=lambda st: self.emit("backup", self.backup_status()))
        self.backup.after_backup = lambda path: self.gdrive.upload(path) if self.gdrive.is_signed_in() else None
        from core.sources.otherlive import OtherLive
        # followed accounts on Kick / TwitCasting / bilibili / SOOP / SHOWROOM...: live checks via Streamlink
        self.otherlive = OtherLive(self.settings, self.log, self._on_other_live, self.active_follows)
        self.otherlive.on_activity = lambda a: self.emit("otherlive-activity", a)
        self._other_live_keys = set()
        from core.sources.tweets import Tweets
        # followed talents' own tweets via your X sign-in + gallery-dl (off until switched on)
        self.tweets = Tweets(self.settings, self.log, lambda n: self.emit("tweets", n),
                             self._active_x_handles, X_COOKIES)
        self.tweets.on_activity = lambda a: self.emit("tweets-activity", a)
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

    # ------------------------------------------------------------ account
    def cookies_path(self):
        """Signed-in account session first, otherwise the manually set cookies.txt."""
        if self.settings.get("cookies_source", "account") != "file" and os.path.isfile(ACCOUNT_COOKIES):
            return ACCOUNT_COOKIES
        return self.settings.get("cookies_path") or ""

    def load_account(self):
        try:
            self.account = self.innertube.account()
            if self.account:
                # which way it's signed in: the app's own sign-in, or the cookies.txt you set
                self.account["via"] = "app" if self.cookies_path() == ACCOUNT_COOKIES else "cookies"
        except Exception as e:
            self.log("account", "warning", f"Could not read account info: {e}")
            self.account = None
        self.emit("account", self.account)
        return self.account

    def login(self):
        """Google sign-in inside the app. The session lives in the app's WebView2 profile
        (data/webview) and is exported to data/youtube-cookies.txt for yt-dlp and the API."""
        win = webview.create_window("Sign in to YouTube", SIGNIN_URL, width=520, height=720,
                                    min_size=(400, 500), background_color="#FFFFFF")
        state = {"closed": False}
        win.events.closed += lambda: state.update(closed=True)

        def poll():
            deadline = time.time() + 30 * 60
            while not state["closed"] and time.time() < deadline:
                time.sleep(1.5)
                try:
                    url = win.get_current_url() or ""
                except Exception:
                    continue
                if not url.startswith("https://www.youtube.com"):
                    continue
                try:
                    cookies = win.get_cookies()
                except Exception:
                    continue
                names = {n for c in cookies for n in c.keys()}
                if "SAPISID" in names or "__Secure-3PAPISID" in names:
                    time.sleep(2)
                    n = write_netscape_cookies(win.get_cookies(), ACCOUNT_COOKIES)
                    self.log("account", "info", f"Signed in, exported {n} cookies")
                    try:
                        win.destroy()
                    except Exception:
                        pass
                    self.load_account()
                    return
            self.emit("account-login-failed", "Sign-in window closed before signing in.")

        threading.Thread(target=poll, daemon=True).start()

    def login_x(self):
        """X sign-in inside the app, for X Spaces (yt-dlp needs a logged-in session). Only the x.com
        cookies are exported, to data/x-cookies.txt."""
        win = webview.create_window("Sign in to X", "https://x.com/i/flow/login", width=520, height=720,
                                    min_size=(400, 500), background_color="#000000")
        state = {"closed": False}
        win.events.closed += lambda: state.update(closed=True)

        def poll():
            deadline = time.time() + 30 * 60
            while not state["closed"] and time.time() < deadline:
                time.sleep(1.5)
                try:
                    url = win.get_current_url() or ""
                    if not re.match(r"https://(www\.)?x\.com/", url):
                        continue
                    cookies = win.get_cookies()
                except Exception:
                    continue
                names = {n for c in cookies for n in c.keys()}
                if "auth_token" in names and "ct0" in names:
                    time.sleep(1)
                    keep = [c for c in win.get_cookies()
                            if all((m["domain"] or "").lstrip(".").endswith(("x.com", "twitter.com")) for m in c.values())]
                    n = write_netscape_cookies(keep, X_COOKIES)
                    self.log("account", "info", f"Signed in to X, exported {n} cookies")
                    try:
                        win.destroy()
                    except Exception:
                        pass
                    self.emit("x-account", True)
                    self.tweets.poke()                 # the tweet feed can start now (if switched on)
                    return
            self.emit("x-account", os.path.isfile(X_COOKIES))

        threading.Thread(target=poll, daemon=True).start()

    # clicks X's own Like page (the official like intent) in a hidden window: X's confirm button, else a
    # button labelled Like, else the post's own like button; "already" when it's liked already
    _LIKE_JS = r"""(() => {
        const q = s => document.querySelector(s);
        if (q('[data-testid="unlike"]')) return "already";
        let b = q('[data-testid="confirmationSheetConfirm"]');
        if (!b) b = [...document.querySelectorAll('[role="button"], button')].find(x =>
            /^(like|liken|gef\u00e4llt mir|\u3044\u3044\u306d|\uc88b\uc544\uc694|me gusta|j[\u2019']aime|suka|curtir|mi piace)$/i.test((x.innerText || "").trim()));
        if (!b) b = q('[data-testid="like"]');
        if (b) { b.click(); return "clicked"; }
        if (/\/login|\/flow\//.test(location.pathname)) return "login";
        return "wait";
    })()"""
    _LIKE_DONE_JS = r"""(() => !!document.querySelector('[data-testid="unlike"]') || !/\/intent\//.test(location.pathname)
        || !document.querySelector('[data-testid="confirmationSheetConfirm"]'))()"""

    def _like_auto(self, tweet_id):
        """Like a tweet in the background: X's own Like page in a hidden window (signed in through the app's
        X sign-in), its Like button clicked for you. When that can't be done (X wants a sign-in, the page
        looks different) the window is shown so you can finish it. Reports "tweet-like" {tid, state}."""
        tid = str(tweet_id or "")
        if not tid.isdigit():
            return False
        threading.Thread(target=self._like_one, args=(tid,), daemon=True).start()
        return True

    @staticmethod
    def _eval_js(win, js, timeout=5):
        """evaluate_js with a time limit (pywebview's waits forever when WebView2 drops the script)."""
        out, done = {}, threading.Event()

        def run():
            try:
                out["v"] = win.evaluate_js(js)
            except Exception:
                pass
            finally:
                done.set()
        threading.Thread(target=run, daemon=True).start()
        return out.get("v") if done.wait(timeout) else None

    def _like_one(self, tid):
        with self._like_lock:                       # one at a time
            state = "failed"
            win = None
            try:
                win = webview.create_window("Like on X", f"https://x.com/intent/like?tweet_id={tid}", width=480, height=560,
                                            min_size=(380, 420), background_color="#000000", hidden=True)
                deadline = time.time() + 15
                seen = "wait"
                while time.time() < deadline:
                    time.sleep(1)
                    try:
                        seen = self._eval_js(win, self._LIKE_JS) or "wait"
                    except Exception:
                        continue
                    if seen in ("already", "login"):
                        break
                    if seen == "clicked":
                        for _ in range(6):
                            time.sleep(0.5)
                            try:
                                if self._eval_js(win, self._LIKE_DONE_JS):
                                    break
                            except Exception:
                                pass
                        break
                if seen in ("clicked", "already"):
                    state = "done" if seen == "clicked" else "already"
                    win.destroy()
                    win = None
                else:
                    # couldn't do it by itself: show X's page so you can (sign in / click Like)
                    state = "login" if seen == "login" else "manual"
                    try:
                        url = win.get_current_url()
                    except Exception:
                        url = ""
                    self.log("tweets", "warning", f"Like: couldn't click X's Like button by itself ({seen}, {url}) - showing the window")
                    win.show()
                    win = None
            except Exception as e:
                self.log("tweets", "warning", f"Like failed: {e}")
                if win is not None:
                    try:
                        win.destroy()
                    except Exception:
                        pass
            self.emit("tweet-like", {"tid": tid, "state": state})

    def like_tweet(self, tweet_id):
        """X's own Like page for a tweet (its official web intent) in a small app window - signed in through
        the app's X sign-in, so it's one click on Like. Closes by itself once X moves on from the intent page.
        With settings["x_auto_like"] (opt-in) the Like button there is clicked for you, out of sight."""
        tid = str(tweet_id or "")
        if not tid.isdigit():
            return False
        if self.settings.get("x_auto_like") is True:
            return self._like_auto(tid)
        url = f"https://x.com/intent/like?tweet_id={tid}"
        win = getattr(self, "_like_win", None)
        if win is not None:
            try:
                win.load_url(url)               # one like window: reuse it
                win.show()
                return True
            except Exception:
                self._like_win = None
        win = webview.create_window("Like on X", url, width=480, height=560, min_size=(380, 420),
                                    background_color="#000000", on_top=True)
        self._like_win = win
        state = {"closed": False}

        def closed():
            state["closed"] = True
            if getattr(self, "_like_win", None) is win:
                self._like_win = None
        win.events.closed += closed

        def poll():
            # after the like X leaves /intent/ (to the post or home): that's our cue to close
            seen_intent = False
            deadline = time.time() + 15 * 60
            while not state["closed"] and time.time() < deadline:
                time.sleep(1)
                try:
                    cur = win.get_current_url() or ""
                except Exception:
                    continue
                if "/intent/" in cur:
                    seen_intent = True
                elif seen_intent and re.match(r"https://(www\.)?(x|twitter)\.com/", cur) and "/login" not in cur and "/flow/" not in cur:
                    try:
                        win.destroy()
                    except Exception:
                        pass
                    return
        threading.Thread(target=poll, daemon=True).start()
        return True

    def open_x_page(self, url):
        """A tweet on x.com (its replies) in an app window, signed in through the app's X sign-in: normal
        browsing, nothing read by the app. One window, reused."""
        url = str(url or "")
        if not re.match(r"https://(www\.)?(x|twitter)\.com/[A-Za-z0-9_]+/status/\d+", url):
            return False
        win = getattr(self, "_x_win", None)
        if win is not None:
            try:
                win.load_url(url)
                win.show()
                return True
            except Exception:
                self._x_win = None
        win = webview.create_window("X", url, width=600, height=860, min_size=(420, 500), background_color="#000000")
        self._x_win = win

        def closed():
            if getattr(self, "_x_win", None) is win:
                self._x_win = None
        win.events.closed += closed
        return True

    def logout_x(self):
        # only the exported file: the X session in the app's browser profile is left alone
        try:
            os.remove(X_COOKIES)
        except OSError:
            pass
        self.emit("x-account", False)

    def refresh_cookies(self):
        """Re-export the session (Google rotates some cookies) through a hidden window."""
        if not os.path.isfile(ACCOUNT_COOKIES):
            return
        done = threading.Event()
        win = webview.create_window("yt-refresh", "https://www.youtube.com/feed/library", hidden=True,
                                    width=400, height=300)

        def loaded():
            try:
                time.sleep(2)
                cookies = win.get_cookies()
                names = {n for c in cookies for n in c.keys()}
                if "SAPISID" in names or "__Secure-3PAPISID" in names:
                    write_netscape_cookies(cookies, ACCOUNT_COOKIES)
                    self.log("account", "info", "Refreshed YouTube session cookies")
                else:
                    self.log("account", "warning", "YouTube session has expired - sign in again")
            finally:
                done.set()
                try:
                    win.destroy()
                except Exception:
                    pass
        win.events.loaded += loaded
        done.wait(60)

    def logout(self):
        win = webview.create_window("yt-logout", "https://www.youtube.com/", hidden=True, width=400, height=300)

        def loaded():
            try:
                win.clear_cookies()
            finally:
                try:
                    win.destroy()
                except Exception:
                    pass
        win.events.loaded += loaded
        try:
            os.remove(ACCOUNT_COOKIES)
        except OSError:
            pass
        self.account = None
        self.emit("account", None)

    # ------------------------------------------------------------ events
    # these only matter in their latest version: a newer one replaces a queued older one
    _EV_LATEST = {"monitor", "monitor-progress", "tags", "talents", "spaces", "backup", "tweets-activity",
                  "posts-activity"}
    EV_TIMEOUT = 15

    def emit(self, name, data):
        """Send an event to the window. Never blocks: it's queued and delivered by one thread. (pywebview's
        evaluate_js waits for the window with no time limit - and forever if WebView2 drops the script,
        e.g. while busy or reloading. Called straight from the monitor, that froze the whole check.)"""
        if not self.window or not self.ready:
            return
        try:
            js = f"window.__evt && window.__evt({json.dumps(name)}, {json.dumps(data, ensure_ascii=False)})"
        except (TypeError, ValueError):
            return
        with self._evq_cv:
            if name in self._EV_LATEST:
                for i, (n, _) in enumerate(self._evq):
                    if n == name:
                        del self._evq[i]
                        break
            self._evq.append((name, js))
            if len(self._evq) > 2000:              # the window stopped answering for a long time
                self._evq.popleft()
            self._evq_cv.notify()
            if self._ev_thread is None or not self._ev_thread.is_alive():
                self._ev_thread = threading.Thread(target=self._deliver_events, name="ui-events", daemon=True)
                self._ev_thread.start()

    def _deliver_events(self):
        from core.common import watchdog
        beat = watchdog.register("Window updates", 180)    # each update gives up after EV_TIMEOUT anyway
        while not self.quitting:
            with self._evq_cv:
                while not self._evq:
                    beat.waiting(6)
                    self._evq_cv.wait(5)
                    if self.quitting:
                        return
                name, js = self._evq.popleft()
            beat.tick(f"sending '{name}' to the window")
            done = threading.Event()

            def run(js=js, done=done):         # bound per update: a late finisher can't mark the next one done
                try:
                    self.window.evaluate_js(js)
                except Exception:
                    pass
                finally:
                    done.set()
            threading.Thread(target=run, name="ui-event", daemon=True).start()
            if not done.wait(self.EV_TIMEOUT):
                # dropped by WebView2: that call never returns (its thread is left behind); carry on
                self._ev_stuck += 1
                if self._ev_stuck <= 5:
                    entry = {"t": int(time.time()), "source": "app", "level": "warning",
                             "line": f"The window didn't take a '{name}' update within {self.EV_TIMEOUT} s - skipped it"}
                    self.logbuf.append(entry)

    def log(self, source, level, line):
        entry = {"t": int(time.time()), "source": source, "level": level, "line": line}
        self.logbuf.append(entry)
        self.emit("log", entry)

    # every stream list for the UI goes through here: karaoke / big events / unarchived / members-only
    # are computed once, in core/monitoring/streamflags.py (the cards only display them)
    # (+ the stream's language from its title, and whether that's unusual for the channel: core/monitoring/langs.py)
    def flagged(self, items):
        from core.monitoring.streamflags import tag
        from core.monitoring.langs import stream_lang
        topics = (self.holodex.tags().get("videos") or {})
        out = []
        for i in items or []:
            if isinstance(i, dict) and i.get("title") is not None:
                i = tag(i, topics.get(i.get("video_id") or ""))
                i["lang"], i["lang_unusual"] = stream_lang(i)
            out.append(i)
        return out

    def ui_state(self, state=None):
        from core.monitoring.langs import PROFILES
        state = state or self.monitor.state()
        return dict(state, streams=self.flagged(state.get("streams")), channel_langs=PROFILES.all())

    def _on_tags(self, tags):
        self.emit("tags", tags)
        self.emit("monitor", self.ui_state())        # new topics can change a stream's tags

    def _on_monitor(self, state):
        self.emit("monitor", self.ui_state(state))
        if time.time() - getattr(self, "_dates_checked", 0) > 600:      # birthdays etc.: every 10 min at most
            self._dates_checked = time.time()
            try:
                self._check_dates()
            except Exception:
                self.log("notify", "warning", "Date check failed: " + traceback.format_exc(limit=1))
        self.holodex.poke()           # new live streams may need a topic (rate-limited inside)
        self._prune_ended(state)

    def _prune_ended(self, state):
        """Streams that left Live / Upcoming: drop their cached data right away (Holodex topic +
        collab info, the monitor's per-video data, notification pictures of channels with nothing
        live or upcoming any more) and, at most once an hour, the browser cache (thumbnails)."""
        if state.get("error"):
            return                    # a failed check isn't a stream ending
        streams = state.get("streams") or []
        cur = {s["key"]: s for s in streams if s.get("status") in ("live", "upcoming")}
        prev, self._live_keys = getattr(self, "_live_keys", None), cur
        if prev is None:
            return
        ended = [s for k, s in prev.items() if k not in cur]
        if not ended:
            return
        vids = [s["video_id"] for s in ended if s.get("video_id")]
        self.monitor.forget_videos(vids)
        self.holodex.forget_videos(vids)
        active_channels = {s.get("channel_key") for s in cur.values()}
        for s in ended:
            if s.get("channel_key") and s["channel_key"] not in active_channels:
                system.drop_avatar(s["channel_key"])
        if time.time() - getattr(self, "_cache_cleared", 0) >= 3600:
            self._cache_cleared = time.time()
            self._clear_browser_cache(len(ended))

    def _clear_browser_cache(self, n):
        """WebView2 can only clear its whole HTTP cache (thumbnails, page files) - not cookies,
        logins, extensions or settings. Pages just re-fetch what they need."""
        try:
            from System import Action
            from Microsoft.Web.WebView2.Core import CoreWebView2BrowsingDataKinds
            form = self.window.native

            def run():
                core = form.browser.webview.CoreWebView2
                if core is not None:
                    core.Profile.ClearBrowsingDataAsync(CoreWebView2BrowsingDataKinds.DiskCache)
            form.BeginInvoke(Action(run))
            self.log("app", "info", f"{n} stream(s) ended: cleared their data and the browser cache")
        except Exception as e:
            self.log("app", "warning", f"Could not clear the browser cache: {e}")

    def _on_placeholders(self, lst):
        """Holodex extras changed: refresh the lists; notify like streams. Placeholders and guest
        streams arrive in separate batches at different times: the first load of EACH batch after
        the app starts is only a baseline (what's already running), not news."""
        self.emit("monitor", self.ui_state())
        shown = {x["key"]: x for x in self.monitor.extra_streams()}
        src = lambda x: "guest" if x.get("guests") else "placeholder"
        loaded = {"placeholder": self.holodex.placeholders_loaded, "guest": self.holodex.guests_loaded}
        new = []
        for k, x in shown.items():
            if self._ph_seen.get(k) == x["status"]:
                continue
            if src(x) in self._ph_baselined:
                new.append(x)
        for name, ok in loaded.items():
            if ok:
                self._ph_baselined.add(name)
        self._ph_seen = {k: x["status"] for k, x in shown.items()}
        if new:
            self._on_went_live(new)

    def _on_session(self, sess):
        self.emit("session", sess)

    # ---------------------------------------------------- notifications
    def _load_notified(self):
        try:
            with open(os.path.join(DATA_DIR, "notified.json"), "r", encoding="utf-8") as f:
                d = json.load(f)
            cutoff = time.time() - 14 * 86400
            return {k: t for k, t in d.items() if t > cutoff}
        except (OSError, ValueError):
            return {}

    def _mark_notified(self, keys):
        now = time.time()
        for k in keys:
            self._notified[k] = now
        try:
            tmp = os.path.join(DATA_DIR, "notified.json.tmp")
            with open(tmp, "w", encoding="utf-8") as f:
                json.dump(self._notified, f)
            os.replace(tmp, os.path.join(DATA_DIR, "notified.json"))
        except OSError:
            pass

    # ---------------------------------------------------- calendar
    def calendar(self, start, end):
        """Everything for the calendar between two epoch times: streams (past from the history, live,
        upcoming incl. the ones beyond the Upcoming window) and talent dates (birthdays, debut
        anniversaries from the profiles)."""
        start, end = float(start), float(end)
        blocked = self.monitor.blocked_keys()
        now_list = self.monitor.calendar_streams()
        current = {s.get("key") for s in now_list}

        def when(s):
            return s.get("started_at") or s.get("scheduled_at") or 0
        streams = [s for s in now_list if start <= when(s) < end]
        for h in self.history.range(start, end):
            if h.get("key") in current or h.get("channel_key") in blocked:
                continue
            streams.append(dict(h, status="ended"))
        return {"streams": self.flagged(streams), "dates": self.talent_dates(start, end)}

    def _on_new_channels(self):
        """A talent turned out to have a channel you don't follow: tell the UI, and notify once."""
        try:
            self.emit("newchannels", self.new_channel_candidates())
        except Exception:
            return
        if not self.settings.get("notify") or not self.settings.get("notify_new_channels", True):
            return                      # not marked as announced: they're announced once it's switched on
        try:
            grad = self.graduation.all()
            fresh = [c for c in self.newchannels.new_since_last_notified() if c.get("from_key") not in grad]
        except Exception:
            return
        if not fresh:
            return
        def what(c):
            return f"{c.get('name') or c.get('talent')} on {'Twitch' if c.get('provider') == 'twitch' else 'YouTube'}"
        if len(fresh) == 1:
            title, text = "New channel: " + what(fresh[0]), "A channel of a talent you follow - you don't follow it yet."
        else:
            title, text = f"{len(fresh)} new channels of talents you follow", ", ".join(what(c) for c in fresh[:4])
        system.notify(title, text, None, f"{system.PROTOCOL}://open/user.followedChannels")

    def _on_new_posts(self, new):
        """New community posts: refresh the Posts feed; notify (members-only ones on their own)."""
        self.emit("posts", len(new or []))
        if not new or not self.settings.get("notify"):
            return
        members = [p for p in new if p.get("members_only")]
        others = [p for p in new if not p.get("members_only")]
        route = f"{system.PROTOCOL}://open/tweets"
        if members and self.settings.get("notify_members_posts", True):
            if len(members) == 1:
                p = members[0]
                system.notify(f"Members-only post: {p.get('channel') or ''}", (p.get("text") or "")[:180], None, route)
            else:
                system.notify(f"{len(members)} members-only posts", ", ".join(sorted({p.get("channel") or "" for p in members}))[:180], None, route)
        if others and self.settings.get("notify_posts", True):
            if len(others) == 1:
                p = others[0]
                system.notify(f"New post: {p.get('channel') or ''}", (p.get("text") or "")[:180], None, route)
            else:
                system.notify(f"{len(others)} new community posts", ", ".join(sorted({p.get("channel") or "" for p in others}))[:180], None, route)

    def _avatar_of(self, key):
        f = next((x for x in self.follows.all() if f"{x['provider']}:{x['id']}" == key), None)
        return (f or {}).get("avatar") or ""

    def _on_spaces(self):
        """A Space went live / ended: refresh the lists; announce the ones that just went live."""
        try:
            live = self.spaces.streams()
        except Exception:
            return
        new = [s for s in live if s["key"] not in self._spaces_live]
        self._spaces_live = {s["key"] for s in live}
        self.emit("monitor", self.ui_state())
        self.emit("spaces", self.spaces.states())
        if new:
            self._on_went_live(new)

    def _on_other_live(self):
        """An account on another platform went live / offline: refresh the lists, announce new ones."""
        try:
            live = self.otherlive.streams()
        except Exception:
            return
        keys = {s["key"] for s in live}
        state = self.otherlive.state
        new = [s for s in live if s["key"] not in self._other_live_keys
               and (state.get(s["key"]) or {}).get("seen_offline")]
        self._other_live_keys = keys
        self.emit("monitor", self.ui_state())
        if new:
            self._on_went_live(new)

    def backup_status(self):
        return {"backup": self.backup.status(), "drive": self.gdrive.status()}

    def new_channel_candidates(self):
        """New channels of followed talents - not of graduated ones."""
        grad = self.graduation.all()
        return [c for c in self.newchannels.candidates() if c.get("from_key") not in grad]

    def active_follows(self):
        """Followed channels that aren't graduated - what the background lookups look at."""
        return self.graduation.active(self.follows.all())

    def _active_x_handles(self):
        grad = self.graduation.all()
        return {k: h for k, h in (self.newchannels.x_handles() or {}).items() if k not in grad}

    def _emit_avatar(self, key):
        src = self.avatars.avatars().get(key)
        if src:
            self.emit("avatars", {key: src})

    def _emit_talents(self):
        """Which followed channels are the same talent - sent when it changed."""
        try:
            groups = self.talents.groups()
        except Exception:
            return
        with self._talents_lock:
            if groups == self._talents_sent:
                return
            self._talents_sent = groups
        self.emit("talents", groups)

    def _emit_talent_logos(self):
        """A new talent logo was found: send the UI only what it doesn't have yet."""
        cur = self.talentlogos.logos()
        with self._logos_lock:
            new = {k: v for k, v in cur.items() if self._logos_sent.get(k) != v.get("src")}
            gone = {k: None for k in list(self._logos_sent) if k not in cur}       # e.g. right-click > Reset logo
            for k in gone:
                del self._logos_sent[k]
            self._logos_sent.update({k: v.get("src") for k, v in new.items()})
        if new or gone:
            self.emit("talent-logos", {**new, **gone})

    def profiles_index(self):
        """{key: True} for channels with a profile (the UI opens their profile page on a click)."""
        keys = (f"{f['provider']}:{f['id']}" for f in self.follows.all())
        return {k: True for k in keys if self.profiles.get(k)}

    def channel_history(self, key, days=60):
        """A channel's past streams (newest first) for its profile page."""
        now = time.time()
        past = [dict(h, status="ended") for h in self.history.range(now - days * 86400, now) if h.get("channel_key") == key]
        return self.flagged(sorted(past, key=lambda h: h.get("started_at") or 0, reverse=True)[:30])

    def talent_page(self, key):
        """Everything for the talent page (docs/plan-step4-talent-page.md), for the whole talent (all linked
        channels): {main, keys, followed, follows, profile (merged), profile_keys, graduated, accounts,
        history (60 days, newest first, max 150), last_streamed}. Live / upcoming streams and posts come
        from what the UI already has."""
        from core.sources import talentpage
        try:
            groups = self.talents.groups()                    # once per request (it may save)
        except Exception:
            groups = {}
        t = talentpage.resolve(groups, str(key or ""))
        keys = t["keys"]
        follows = [f for f in self.follows.all() if f"{f.get('provider')}:{f.get('id')}" in keys]
        follows.sort(key=lambda f: keys.index(f"{f['provider']}:{f['id']}"))
        profile, profile_keys = talentpage.merge_profiles([(k, self.profiles.get(k)) for k in keys])
        try:
            grad = self.graduation.all()
        except Exception:
            grad = {}
        graduated = next((grad[k] for k in keys if k in grad), None)
        try:
            xh = self.newchannels.x_handles() or {}
            found = [c for c in self.newchannels.candidates() if c.get("from_key") in keys]
        except Exception:
            xh, found = {}, []
        now = time.time()
        year = self.history.range(now - 365 * 86400, now)
        history, last = talentpage.history_for(year, keys, now)
        own_ids = {k.split(":", 1)[1] for k in keys}
        followed = {f["id"]: f"{f['provider']}:{f['id']}" for f in self.follows.all() if f.get("provider") == "youtube"}
        partners = talentpage.collab_partners(year, keys, own_ids, followed)
        try:
            outfits = self.outfits.page_for(keys)
        except Exception:
            outfits = None
        return {"main": t["main"], "keys": keys, "followed": bool(follows), "follows": follows, "outfits": outfits,
                "profile": profile, "profile_keys": profile_keys, "graduated": graduated,
                "accounts": {"x": next((xh[k] for k in keys if xh.get(k)), None), "found": found},
                "history": self.flagged(history), "last_streamed": last, "partners": partners}

    def _on_new_outfits(self, news):
        """New outfits found (core/sources/outfits.py): a notification (Settings > Notifications), the UI updates."""
        self.emit("outfits", {"news": self.outfits.news()})
        if not (self.settings.get("notify") and self.settings.get("notify_outfits", True)):
            return
        for n in news[:3]:
            key = n.get("key") or ""
            system.notify(f"New outfit: {n.get('talent') or ''}", n.get("name") or "", None,
                          f"{system.PROTOCOL}://open/talent/{quote(key, safe='')}")
        if len(news) > 3:
            system.notify(f"{len(news)} new outfits", ", ".join(sorted({n.get('talent') or '' for n in news}))[:180], None,
                          f"{system.PROTOCOL}://open/tweets")

    def talent_media(self, key, force=False):
        """Clips & songs tab of the talent page (core/sources/clips.py) for the talent with this key."""
        from core.sources import talentpage
        try:
            groups = self.talents.groups()
        except Exception:
            groups = {}
        t = talentpage.resolve(groups, str(key or ""))
        followed = {f"{f.get('provider')}:{f.get('id')}" for f in self.follows.all()}
        yt = [k.split(":", 1)[1] for k in t["keys"] if k.startswith("youtube:") and k in followed]
        main_yt = t["main"].split(":", 1)[1] if t["main"].startswith("youtube:") else (yt[0] if yt else None)
        ordered = ([main_yt] if main_yt else []) + [x for x in yt if x != main_yt]
        own = [x for x in yt if x != main_yt]                 # their other channels: clips / VODs
        return self.talent_media_src.get(t["main"], ordered, own, force=bool(force))

    def ics_events(self, opts):
        """What a calendar export holds (core/desktop/icsexport.py). opts: {all, oshi, big, dates, days}."""
        from core.monitoring.streamflags import EVENT_LABELS
        days = max(1, min(60, int(opts.get("days") or 14)))
        now = time.time()
        cal = self.calendar(now, now + days * 86400)
        picked = []
        for s in cal.get("streams") or []:
            if s.get("status") != "upcoming" or not s.get("scheduled_at"):
                continue
            fl = s.get("flags") or {}
            big = bool(fl.get("karaoke") or fl.get("events"))
            if opts.get("all") or (opts.get("oshi") and self.oshi_tier(s.get("channel_key"))) or (opts.get("big") and big):
                labels = [EVENT_LABELS.get(e, e) for e in fl.get("events") or []] + (["Karaoke"] if fl.get("karaoke") else [])
                picked.append(dict(s, _labels=labels))
        dates = (cal.get("dates") or []) if opts.get("dates") else []
        return picked, dates

    def talent_dates(self, start, end):
        """[{key, name, kind: birthday|anniversary|debut, date: "YYYY-MM-DD", years}] in [start, end)."""
        import datetime
        profiles = getattr(self, "profiles", None)
        if not profiles:
            return []
        followed = {f"{f['provider']}:{f['id']}": f for f in self.follows.all()}
        blocked = self.monitor.blocked_keys()
        d0 = datetime.date.fromtimestamp(start)
        d1 = datetime.date.fromtimestamp(max(start, end - 1))
        out = []
        for key, p in (profiles.dates() or {}).items():
            if key not in followed or key in blocked:
                continue
            name = p.get("name") or followed[key].get("name") or key
            debut = None
            try:
                if (p.get("debut") or {}).get("date"):
                    debut = datetime.date.fromisoformat(p["debut"]["date"])
            except ValueError:
                pass
            for year in range(d0.year, d1.year + 1):
                b = p.get("birthday") or {}
                if b.get("month") and b.get("day"):
                    try:
                        d = datetime.date(year, int(b["month"]), int(b["day"]))
                    except ValueError:              # 29 Feb in a normal year: 28 Feb
                        d = datetime.date(year, 2, 28)
                    if d0 <= d <= d1:
                        out.append({"key": key, "name": name, "kind": "birthday", "date": d.isoformat()})
                if debut and year >= debut.year:
                    try:
                        d = debut.replace(year=year)
                    except ValueError:
                        d = datetime.date(year, 2, 28)
                    if d0 <= d <= d1:
                        n = year - debut.year
                        out.append({"key": key, "name": name, "kind": "anniversary" if n else "debut",
                                    "date": d.isoformat(), "years": n})
        return sorted(out, key=lambda x: (x["date"], x["name"].lower()))

    def _check_dates(self):
        """Birthday / debut-anniversary notifications: once per talent and day (Settings toggle)."""
        import datetime
        if not self.settings.get("notify") or not self.settings.get("notify_dates", True):
            return
        today = datetime.date.today()
        start = time.mktime(today.timetuple())
        end = time.mktime((today + datetime.timedelta(days=1)).timetuple())     # 23 / 25 h on DST days
        due = [d for d in self.talent_dates(start, end) if f"date:{d['key']}:{d['kind']}:{d['date']}" not in self._notified]
        if not due:
            return
        def line(d):
            if d["kind"] == "birthday":
                return f"{d['name']}'s birthday"
            if d["kind"] == "debut":
                return f"{d['name']} debuts today"
            return f"{d['name']}'s {_ordinal(d['years'])} debut anniversary"
        if len(due) == 1:
            title, text = "Today: " + line(due[0]), "🎂" if due[0]["kind"] == "birthday" else "🎉"
        else:
            title, text = f"{len(due)} talent dates today", ", ".join(line(d) for d in due[:4]) + (" ..." if len(due) > 4 else "")
        icon = None
        try:
            f = next((x for x in self.follows.all() if f"{x['provider']}:{x['id']}" == due[0]["key"]), None)
            icon = system.cache_avatar(f.get("avatar"), due[0]["key"]) if f else None
        except Exception:
            pass
        system.notify(title, text, icon, f"{system.PROTOCOL}://open/calendar")
        self._mark_notified(f"date:{d['key']}:{d['kind']}:{d['date']}" for d in due)

    def oshi_tier(self, channel_key):
        """The star tier (0-3) of the talent a channel belongs to (core/desktop/oshi.py)."""
        if not channel_key:
            return 0
        memo = getattr(self, "_talent_map_memo", None)
        if memo is None or time.time() - memo[0] > 3:      # the grouping is rebuilt on each call: reuse it briefly
            try:
                memo = (time.time(), self.talents.mapping())
            except Exception:
                memo = (time.time(), {})
            self._talent_map_memo = memo
        main = memo[1].get(channel_key, channel_key)
        return max(self.oshi.tier(main), self.oshi.tier(channel_key))

    def _notifiable(self, streams):
        """Followed / not blocked / provider switched on (2+ star oshi come through the provider switches)."""
        blocked = self.monitor.blocked_keys()
        return [s for s in streams if s.get("channel_key") not in blocked
                and (self.oshi_tier(s.get("channel_key")) >= 2 or (
                    not (s["provider"] == "youtube" and not self.settings.get("notify_youtube"))
                    and not (s["provider"] == "twitch" and not self.settings.get("notify_twitch"))))]

    def _on_went_live(self, streams):
        """Streams that went live since the last check. Upcoming streams aren't announced when they're
        scheduled but shortly before they start (_soon_loop). No notification for a stream that's
        been live longer than notify_max_age_days, or that was already announced (also across
        restarts). Several at once - e.g. a collab - get one combined notification."""
        if not self.settings.get("notify"):
            return
        max_age = float(self.settings.get("notify_max_age_days") or 1) * 86400
        now = time.time()
        group = [s for s in self._notifiable(streams) if s.get("status") == "live"
                 and f"live:{s['key']}" not in self._notified
                 and not (s.get("started_at") and now - s["started_at"] > max_age)]
        if not group:
            return
        self._mark_notified(f"live:{s['key']}" for s in group)
        if len(group) == 1:
            self._notify_one(group[0])
        else:
            self._notify_group(group, "user.followedStreams")

    def _soon_loop(self):
        """Upcoming streams: one notification notify_soon_minutes before they start."""
        from core.common import watchdog
        beat = watchdog.register("Upcoming notifications", 600)
        while not self.quitting:
            beat.waiting(30)
            time.sleep(30)
            beat.tick("checking upcoming streams")
            try:
                self._soon_tick()
            except Exception as e:
                self.log("app", "warning", f"Upcoming notifications: {e}")

    def _soon_tick(self, streams=None):
        if not (self.settings.get("notify") and self.settings.get("notify_upcoming")):
            return
        lead = float(self.settings.get("notify_soon_minutes") or 10) * 60
        now = time.time()
        if streams is None:
            streams = self.ui_state().get("streams") or []
        due = [s for s in self._notifiable(streams)
               if s.get("status") == "upcoming" and s.get("scheduled_at")
               and 0 <= s["scheduled_at"] - now <= lead and f"soon:{s['key']}" not in self._notified]
        if not due:
            return
        self._mark_notified(f"soon:{s['key']}" for s in due)
        for s in due:
            self._notify_one(s, soon=max(1, round((s["scheduled_at"] - now) / 60)))

    def _notify_group(self, group, route):
        # karaoke streams get their own notification even when several go live at once
        singing = [x for x in group if self._karaoke(x)["karaoke"] or self._karaoke(x)["events"]]
        for x in singing:
            self._notify_one(x)
        group = [x for x in group if x not in singing]
        if len(group) == 1:
            return self._notify_one(group[0])
        if not group:
            return
        names = [s.get("channel") or s.get("handle") or "?" for s in group]
        shown = ", ".join(names[:5]) + (f" and {len(names) - 5} more" if len(names) > 5 else "")
        title = f"{len(group)} channels went live"
        icon = system.cache_avatar(group[0].get("avatar"), group[0].get("channel_key") or group[0]["key"])
        prio = max((self.oshi_tier(x.get("channel_key")) for x in group), default=0)
        system.notify(title, shown, icon, f"{system.PROTOCOL}://open/{route}", priority=prio)
        for s in group:
            self.emit("notification", s)

    def _karaoke(self, s):
        """Karaoke / big event / unarchived flags, including the Holodex topic if it's known by now."""
        from core.monitoring.streamflags import flags
        topic = (self.holodex.tags().get("videos") or {}).get(s.get("video_id") or "")
        return flags(s.get("title"), topic, s.get("members_only"))

    def _notify_one(self, s, soon=None):
        """soon: minutes until an upcoming stream starts (the "about to go live" notification)."""
        icon = system.cache_avatar(s.get("avatar"), s.get("channel_key") or s["key"])
        tier = self.oshi_tier(s.get("channel_key"))
        prio = tier if s.get("status") == "live" else min(tier, 2)          # tier 3's on-screen alert: going live
        when = f" (in {soon} min)" if soon else ""
        f = self._karaoke(s)
        if f["karaoke"] or f["events"]:
            # big events and karaoke stand out - unarchived ones most of all (no VOD later)
            from core.monitoring.streamflags import EVENT_LABELS
            labels = [EVENT_LABELS[e] for e in f["events"]] + (["Karaoke"] if f["karaoke"] else [])
            kind = " ".join(labels[:2]) + (" stream" if f["events"] and f["events"][0] in ("birthday", "anniversary", "graduation", "debut") else "")
            kind = ("Unarchived " + kind[0].lower() + kind[1:]) if f["unarchived"] else kind
            title = (f"{kind} about to start: {s['channel']}{when}" if s["status"] == "upcoming" else f"{kind}: {s['channel']}")
            system.notify(title, s.get("title") or "", icon, f"{system.PROTOCOL}://launch/{quote(s['key'], safe='')}", priority=prio)
            self.emit("notification", s)
            return
        if s.get("guests"):
            who = ", ".join(s["guests"][:3]) + (" and more" if len(s["guests"]) > 3 else "")
            title = (f"{who}: guest on {s['channel']}'s stream" + (f" - about to start{when}" if s["status"] == "upcoming" else ""))
            system.notify(title, s.get("title") or "", icon, f"{system.PROTOCOL}://launch/{quote(s['key'], safe='')}", priority=prio)
            self.emit("notification", s)
            return
        if s.get("placeholder") == "event":
            title = (f"{s['channel']}: event about to start{when}" if s["status"] == "upcoming" else f"{s['channel']}: event now")
            system.notify(title, s.get("title") or "", icon, f"{system.PROTOCOL}://launch/{quote(s['key'], safe='')}", priority=prio)
            self.emit("notification", s)
            return
        from core.sources import platforms
        where = "" if s["provider"] == "youtube" else f" on {platforms.name(s['provider'])}"
        if s["status"] == "upcoming":
            title = f"{s['channel']} is about to go live{where}{when}" if not s.get("premiere") else f"{s['channel']}: premiere about to start{when}"
        elif s.get("premiere"):
            title = f"{s['channel']}: premiere is live"
        else:
            title = f"{s['channel']} is live{where}"
        system.notify(title, s.get("title") or "", icon, f"{system.PROTOCOL}://launch/{quote(s['key'], safe='')}", priority=prio)
        self.emit("notification", s)

    # ------------------------------------------------- external commands
    def handle_command(self, text):
        """Messages from a second instance / notification click (ytslgui://launch/<key>)."""
        text = (text or "").strip()
        if text == "noop":
            return
        if text.startswith(f"{system.PROTOCOL}://launch/"):
            key = unquote(text.split("/launch/", 1)[1].rstrip("/"))
            self.on_notification_click(key)
        elif text.startswith(f"{system.PROTOCOL}://open/"):
            # grouped notification: show the app on that page
            route = text.split("/open/", 1)[1].strip("/")
            self.show_window()
            if route in ("user.followedStreams", "user.followedUpcoming", "user.followedChannels", "calendar", "tweets"):
                self.emit("goto", route)
            elif route.startswith("talent/"):
                self.emit("goto-talent", unquote(route.split("/", 1)[1]))
        else:
            self.show_window()

    def on_notification_click(self, key):
        s = self.monitor.stream_for(key)
        mode = self.settings.get("notify_click")
        if not s or mode == "window":
            self.show_window()
            return
        if mode == "browser" or self.opens_in_browser(s):
            webbrowser.open(s["url"])
            return
        if not self.ready:
            self.pending_launch.append(s)
            return
        self.launch_stream(s)

    def opens_in_browser(self, s):
        """Events and announced streams (only a link to the announcement) can't be played; Twitch
        follows the Twitch setting."""
        if s.get("placeholder") in ("event", "scheduled-yt-stream") or s.get("provider") == "web":
            return True
        return s.get("provider") == "twitch" and self.settings.get("twitch_click") != "streamlink"

    def launch_stream(self, s, quality=None):
        sess = self.streams.launch(s, quality)
        if self.settings.get("show_modal"):
            self.show_window()
            self.emit("open-session", sess)
        return sess

    # ----------------------------------------------------------- window
    def show_window(self):
        if self.window:
            self.window.show()
            # un-minimize the Windows way (back to maximized if it was): pywebview's restore() would
            # force the normal size even for a maximized window
            try:
                import ctypes
                hwnd = int(self.window.native.Handle.ToInt64())
                if ctypes.windll.user32.IsIconic(hwnd):
                    ctypes.windll.user32.ShowWindowAsync(hwnd, 9)       # SW_RESTORE
            except Exception:
                pass
            try:
                from System import Action
                self.window.native.Invoke(Action(lambda: self.window.native.Activate()))
            except Exception:
                pass

    @property
    def expanded(self):
        """Maximized (a real Windows maximize; the taskbar stays visible)."""
        return bool(self.frame and self.frame.maximized())

    def set_expanded(self, expand):
        if self.frame:
            self.frame.set_maximized(expand)

    def _on_maximized(self, maximized):
        if self.quitting:
            return                  # closing: the window leaves maximized on its way out
        # called on the window's UI thread: report from another thread (emit waits for the UI thread)
        def report():
            w = dict(self.settings.get("window") or {})
            w["maximized"] = maximized
            self.settings.data["window"] = w
            self.emit("window", {"maximized": maximized})
        threading.Thread(target=report, daemon=True).start()

    def toggle_window(self):
        if not self.window:
            return
        try:
            visible = bool(self.window.native.Visible)
        except Exception:
            visible = True
        if visible:
            self.window.hide()
        else:
            self.show_window()

    def restart(self):
        """Quit and start again (e.g. to load updated chat extensions). The new copy is started with
        --wait-for=<this process id>: it waits until this one has exited (otherwise it would just hand
        over to it), then starts normally."""
        args = [sys.executable] if getattr(sys, "frozen", False) else [sys.executable, os.path.abspath(__file__)]
        subprocess.Popen(args + [f"--wait-for={os.getpid()}"], close_fds=True,
                         creationflags=0x08000000)              # no console window
        self.quit()

    def remember_window(self):
        """The window's state as you left it - taken before closing, because the window shrinks / leaves
        maximized while it's torn down and those last resizes must not be saved."""
        if self._window_at_close is None:
            w = dict(self.settings.get("window") or {})
            try:
                w["maximized"] = self.expanded
            except Exception:
                pass
            self._window_at_close = w

    def quit(self):
        self.remember_window()
        self.quitting = True
        self.monitor.stop()
        try:
            self.history.flush()
        except Exception:
            pass
        if self.tray:
            self.tray.stop()
        if self.window:
            self.window.destroy()

    def open_chat(self, stream, docked=None):
        """Popout chat in its own app window (default) or in the web browser.
        The window shares the app's WebView2 profile, so chat is signed in when the app is."""
        if stream.get("provider") == "twitch":
            login = stream.get("handle") or ""
            url = f"https://www.twitch.tv/popout/{login}/chat?popout=&darkpopout"
            key = f"twitch:{login}"
        elif stream.get("video_id"):
            url = youtube.chat_url(stream["video_id"]) + "&dark_theme=1"
            key = f"youtube:{stream['video_id']}"
        else:
            return
        if self.settings.get("chat_mode", "window") == "browser":
            webbrowser.open(url.replace("&dark_theme=1", "").replace("&darkpopout", ""))
            return
        win = self.chat_windows.get(key)
        if win is not None:
            try:
                win.show()
                win.restore()
                return
            except Exception:
                self.chat_windows.pop(key, None)
        # dock it to the left of the stream's player when the stream is playing in one
        want_dock = self.settings.get("chat_docked", True) if docked is None else docked
        sess = self.streams.find(stream.get("key")) if want_dock else None
        if sess is not None and not hasattr(sess, "player_pid"):
            sess = None
        size = self.settings.get("chat_window") or {}
        win = webview.create_window(
            f"Chat - {stream.get('channel') or stream.get('handle') or 'stream'}", url,
            width=int(size.get("width") or 400), height=int(size.get("height") or 700), min_size=(250, 300),
            background_color="#0f0f0f", on_top=bool(self.settings.get("chat_on_top")) and sess is None,
            # docked: start visible but off-screen (a hidden window's browser control never starts
            # drawing when the dock shows it); the dock moves it next to the player
            **({"x": -32000, "y": -32000} if sess is not None else {}))
        self.chat_windows[key] = win

        def closed():
            self.chat_windows.pop(key, None)

        def resized(width, height):
            if sess is None:
                self.settings.data["chat_window"] = {"width": width, "height": height}

        win.events.closed += closed
        win.events.resized += resized
        if sess is not None:
            from core.playback.chatdock import ChatDock
            sid = sess.id

            def close_chat():
                self.chat_windows.pop(key, None)
                try:
                    win.destroy()
                except Exception:
                    pass
            ChatDock(self, win, lambda: self.streams.sessions.get(sid), close_chat).start()

    def open_extension_page(self, url):
        """LiveTL's own pages (Open LiveTL, TL Popout, options) as app windows."""
        size = self.settings.get("chat_window") or {}
        # pywebview treats non-http URLs as local files, so open a blank window and navigate it there
        win = webview.create_window("LiveTL", html="<html><body style='background:#0f0f0f'></body></html>",
                                    width=int(size.get("width") or 420), height=int(size.get("height") or 700),
                                    min_size=(300, 300), background_color="#0f0f0f",
                                    on_top=bool(self.settings.get("chat_on_top")))
        done = {"v": False}

        def loaded():
            if done["v"]:
                return
            done["v"] = True
            from System import Action

            def go():
                # CoreWebView2 may only be touched on the window's UI thread - including reading it
                try:
                    win.native.browser.webview.CoreWebView2.Navigate(url)
                except Exception as e:
                    self.log("extensions", "warning", f"Could not open {url}: {e}")
            try:
                win.native.Invoke(Action(go))
            except Exception as e:
                self.log("extensions", "warning", f"Could not open {url}: {e}")
        win.events.loaded += loaded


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
    system.listen(app.handle_command)
    if arg.startswith(f"{system.PROTOCOL}://"):
        threading.Timer(1.0, lambda: app.handle_command(arg)).start()

    api = Api(app)
    win = app.settings.get("window") or {}
    pos = {}
    if os.environ.get("YTSLGUI_TEST_POS"):          # automated UI tests: place the window off-screen
        x, y = os.environ["YTSLGUI_TEST_POS"].split(",")
        pos = {"x": int(x), "y": int(y), "focus": False}   # and never take focus from the user
    # a version stamp on the page URL so WebView2 never shows a stale cached copy of the UI after an update
    app.window = webview.create_window(
        "Streamlink YouTube GUI", f"{UI_INDEX}?v={int(time.time())}", js_api=api,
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
                webext.sync(app.window, extensions, [LIVETL_DIR, UBOL_DIR], app.log, WEBVIEW_DIR)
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
    app.window.events.closing += on_closing
    app.window.events.resized += on_resized

    def started():
        if app.settings.get("run_at_startup"):
            system.set_autostart(True)              # keep the entry pointing at this exe
        try:
            app.tray = system.Tray(app.toggle_window, app.quit)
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
        app.avatars.start(app.follows.all)
        app.newchannels.start(app.follows.all)
        app.tweets.start()
        app.posts.start()
        app.backup.start()
        app.otherlive.start()
        app.spaces.start()
        try:
            keep = {f"{f['provider']}:{f['id']}" for f in app.follows.all()}
            if keep:                                   # an empty list (couldn't be read?) never deletes copies
                app.avatars.prune(keep)                # unfollowed channels' copies
        except Exception:
            pass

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
                    pass
        threading.Thread(target=account_startup, name="account", daemon=True).start()

    webview.start(started, gui="edgechromium", http_server=True, private_mode=False, storage_path=WEBVIEW_DIR)
    if app._window_at_close:
        app.settings.data["window"] = app._window_at_close
    app.settings.save()
    try:
        from core.desktop import logfiles
        logfiles.save(app.logbuf)                # data/logs, newest 30 / 14 days kept
    except Exception:
        pass
    os._exit(0)


if __name__ == "__main__":
    main()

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

from core import system, twitch, youtube  # noqa: E402
from core.innertube import InnerTube  # noqa: E402
from core.monitor import Monitor  # noqa: E402
from core.player import Progress, find_mpv  # noqa: E402
from core.settings import APP_DIR, DATA_DIR, Follows, Settings  # noqa: E402
from core.streaming import CREATE_NO_WINDOW, QUALITIES, StreamManager  # noqa: E402

VERSION = "1.17.0"            # what changed: ui/CHANGELOG.md (Settings > About)
UI_INDEX = os.path.join(APP_DIR, "ui", "index.html")
LIVESTREAM_MONITOR_FILE = r"livestreams.json"
ACCOUNT_COOKIES = os.path.join(DATA_DIR, "youtube-cookies.txt")
X_COOKIES = os.path.join(DATA_DIR, "x-cookies.txt")          # X sign-in, for X Spaces via yt-dlp
WEBVIEW_DIR = os.path.join(DATA_DIR, "webview")
# extensions: an updated copy in data/extensions (Settings > Updates) wins over the bundled one
from core.components import extension_dir  # noqa: E402
LIVETL_DIR = extension_dir("LiveTL")
UBOL_DIR = extension_dir("uBOLite")
SIGNIN_URL = ("https://accounts.google.com/ServiceLogin?service=youtube&uilel=3&passive=true"
              "&continue=https%3A%2F%2Fwww.youtube.com%2Fsignin%3Faction_handle_signin%3Dtrue"
              "%26app%3Ddesktop%26hl%3Den%26next%3D%252F&hl=en")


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
        from core.holodex import Holodex
        self.holodex = Holodex(self.settings, self.log, self._on_tags)
        self.holodex.on_activity = lambda a: self.emit("holodex-activity", a)
        self.holodex.on_placeholders = self._on_placeholders
        from core.updates import UpdateWatch
        self.updates = UpdateWatch(self.emit, self.log)       # daily component update check
        from core.vtwiki import VTWiki
        # oshi marks; a newly matched wiki page also lets its talent's profile be looked up
        self.vtwiki = VTWiki(self.log, lambda info: (self.emit("wiki", info), self.profiles.poke()))
        self.vtwiki.on_activity = lambda a: self.emit("wiki-activity", a)
        from core.profiles import Profiles
        # talent profiles (official site, else the VTuber wiki): profile page, calendar dates, birthday notifications
        self.profiles = Profiles(self.settings, self.log, lambda: self.emit("profiles", self.profiles_index()), self.vtwiki)
        self.profiles.on_activity = lambda a: self.emit("profiles-activity", a)
        from core.history import History
        self.history = History()      # past streams for the calendar (data/history.json)
        self.monitor = Monitor(self.settings, self.follows, self._on_monitor, self._on_went_live, self.log,
                               history=self.history)
        # Holodex's sweep finds your Holodex channels' streams, so their RSS is only an hourly backup
        self.holodex.on_streams = self.monitor.add_candidates
        self.monitor.covered_fn = self.holodex.covers
        # Holodex placeholders (events, other platforms, announced streams) join the stream list
        self.monitor.extra_fn = lambda: self.holodex.placeholders + self.holodex.guests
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
                    return
            self.emit("x-account", os.path.isfile(X_COOKIES))

        threading.Thread(target=poll, daemon=True).start()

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
    def emit(self, name, data):
        if not self.window or not self.ready:
            return
        try:
            # evaluate_js waits for the window's UI thread: called ON that thread (WinForms / WebView2
            # callbacks) it would wait for itself forever - hand it to another thread instead
            if not self.window.native.InvokeRequired:
                threading.Thread(target=self.emit, args=(name, data), daemon=True).start()
                return
        except Exception:
            pass
        try:
            self.window.evaluate_js(f"window.__evt && window.__evt({json.dumps(name)}, {json.dumps(data, ensure_ascii=False)})")
        except Exception:
            pass

    def log(self, source, level, line):
        entry = {"t": int(time.time()), "source": source, "level": level, "line": line}
        self.logbuf.append(entry)
        self.emit("log", entry)

    # every stream list for the UI goes through here: karaoke / big events / unarchived / members-only
    # are computed once, in core/streamflags.py (the cards only display them)
    # (+ the stream's language from its title, and whether that's unusual for the channel: core/langs.py)
    def flagged(self, items):
        from core.streamflags import tag
        from core.langs import stream_lang
        topics = (self.holodex.tags().get("videos") or {})
        out = []
        for i in items or []:
            if isinstance(i, dict) and i.get("title") is not None:
                i = tag(i, topics.get(i.get("video_id") or ""))
                i["lang"], i["lang_unusual"] = stream_lang(i)
            out.append(i)
        return out

    def ui_state(self, state=None):
        from core.langs import PROFILES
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

    def profiles_index(self):
        """{key: True} for channels with a profile (the UI opens their profile page on a click)."""
        keys = (f"{f['provider']}:{f['id']}" for f in self.follows.all())
        return {k: True for k in keys if self.profiles.get(k)}

    def channel_history(self, key, days=60):
        """A channel's past streams (newest first) for its profile page."""
        now = time.time()
        past = [dict(h, status="ended") for h in self.history.range(now - days * 86400, now) if h.get("channel_key") == key]
        return self.flagged(sorted(past, key=lambda h: h.get("started_at") or 0, reverse=True)[:30])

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

    def _notifiable(self, streams):
        """Followed / not blocked / provider switched on."""
        blocked = self.monitor.blocked_keys()
        return [s for s in streams if s.get("channel_key") not in blocked
                and not (s["provider"] == "youtube" and not self.settings.get("notify_youtube"))
                and not (s["provider"] == "twitch" and not self.settings.get("notify_twitch"))]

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
            self._notify_group(group, "live", "user.followedStreams")

    def _soon_loop(self):
        """Upcoming streams: one notification notify_soon_minutes before they start."""
        while not self.quitting:
            time.sleep(30)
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

    def _notify_group(self, group, status, route):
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
        system.notify(title, shown, icon, f"{system.PROTOCOL}://open/{route}")
        for s in group:
            self.emit("notification", s)

    def _karaoke(self, s):
        """Karaoke / big event / unarchived flags, including the Holodex topic if it's known by now."""
        from core.streamflags import flags
        topic = (self.holodex.tags().get("videos") or {}).get(s.get("video_id") or "")
        return flags(s.get("title"), topic, s.get("members_only"))

    def _notify_one(self, s, soon=None):
        """soon: minutes until an upcoming stream starts (the "about to go live" notification)."""
        icon = system.cache_avatar(s.get("avatar"), s.get("channel_key") or s["key"])
        when = f" (in {soon} min)" if soon else ""
        f = self._karaoke(s)
        if f["karaoke"] or f["events"]:
            # big events and karaoke stand out - unarchived ones most of all (no VOD later)
            from core.streamflags import EVENT_LABELS
            labels = [EVENT_LABELS[e] for e in f["events"]] + (["Karaoke"] if f["karaoke"] else [])
            kind = " ".join(labels[:2]) + (" stream" if f["events"] and f["events"][0] in ("birthday", "anniversary", "graduation", "debut") else "")
            kind = ("Unarchived " + kind[0].lower() + kind[1:]) if f["unarchived"] else kind
            title = (f"{kind} about to start: {s['channel']}{when}" if s["status"] == "upcoming" else f"{kind}: {s['channel']}")
            system.notify(title, s.get("title") or "", icon, f"{system.PROTOCOL}://launch/{quote(s['key'], safe='')}")
            self.emit("notification", s)
            return
        if s.get("guests"):
            who = ", ".join(s["guests"][:3]) + (" and more" if len(s["guests"]) > 3 else "")
            title = (f"{who}: guest on {s['channel']}'s stream" + (f" - about to start{when}" if s["status"] == "upcoming" else ""))
            system.notify(title, s.get("title") or "", icon, f"{system.PROTOCOL}://launch/{quote(s['key'], safe='')}")
            self.emit("notification", s)
            return
        if s.get("placeholder") == "event":
            title = (f"{s['channel']}: event about to start{when}" if s["status"] == "upcoming" else f"{s['channel']}: event now")
            system.notify(title, s.get("title") or "", icon, f"{system.PROTOCOL}://launch/{quote(s['key'], safe='')}")
            self.emit("notification", s)
            return
        from core import platforms
        where = "" if s["provider"] == "youtube" else f" on {platforms.name(s['provider'])}"
        if s["status"] == "upcoming":
            title = f"{s['channel']} is about to go live{where}{when}" if not s.get("premiere") else f"{s['channel']}: premiere about to start{when}"
        elif s.get("premiere"):
            title = f"{s['channel']}: premiere is live"
        else:
            title = f"{s['channel']} is live{where}"
        system.notify(title, s.get("title") or "", icon, f"{system.PROTOCOL}://launch/{quote(s['key'], safe='')}")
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
            if route in ("user.followedStreams", "user.followedUpcoming", "calendar"):
                self.emit("goto", route)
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

    def quit(self):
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
            from core.chatdock import ChatDock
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



class Api:
    """Everything callable from the UI as `pywebview.api.<name>(...)`."""

    def __init__(self, app):
        self._app = app

    # ---- bootstrap
    def init(self):
        a = self._app
        a.ready = True
        for s in a.pending_launch:
            a.launch_stream(s)
        a.pending_launch.clear()
        return {
            "version": VERSION,
            "settings": a.settings.data,
            "follows": a.follows.all(),
            "monitor": a.ui_state(),
            "sessions": a.streams.all(),
            "qualities": QUALITIES,
            "log": list(a.logbuf)[-500:],
            "lsm_file": LIVESTREAM_MONITOR_FILE if os.path.isfile(LIVESTREAM_MONITOR_FILE) else "",
            "account": a.account,
            "signed_in": os.path.isfile(ACCOUNT_COOKIES),
            "x_signed_in": os.path.isfile(X_COOKIES),
            "updates": a.updates.summary(),
            "progress": a.progress.percentages(),
            "mpv": find_mpv(a.settings),
            "tags": a.holodex.tags(),
            "holodex": a.holodex.activity(),
            "wiki": a.vtwiki.info(),
        }

    # ---- account
    def account_login(self):
        self._app.login()
        return True

    def account_logout(self):
        self._app.logout()
        return True


    # ---- frontend pages (InnerTube)
    def browse_streams(self):
        try:
            sections = self._app.innertube.live_hub()
            for sec in sections:
                if isinstance(sec, dict) and "items" in sec:
                    sec["items"] = self._app.flagged(sec["items"])
            return {"ok": True, "sections": sections}
        except Exception as e:
            return {"ok": False, "message": str(e)}

    def browse_games(self):
        try:
            return {"ok": True, "games": self._app.innertube.games()}
        except Exception as e:
            return {"ok": False, "message": str(e)}

    def browse_game(self, game_id, continuation=None):
        try:
            it = self._app.innertube
            if continuation:
                from core.innertube import continuation_token, parse_items
                j = it.browse(continuation=continuation, auth=False)
                return {"ok": True, "items": self._app.flagged([i for i in parse_items(j) if i["status"] == "live"]),
                        "continuation": continuation_token(j)}
            r = it.game_streams(game_id)
            return {"ok": True, **r, "items": self._app.flagged(r.get("items"))}
        except Exception as e:
            return {"ok": False, "message": str(e)}

    def channel_page(self, cid, tab="streams", continuation=None):
        try:
            r = self._app.innertube.channel(cid, tab, continuation)
            return {"ok": True, **r, "items": self._app.flagged(r.get("items"))}
        except Exception as e:
            return {"ok": False, "message": str(e)}


    # ---- settings
    def save_settings(self, values):
        a = self._app
        old_interval = a.settings.get("check_interval")
        old_accent = a.settings.get("accent")
        data = a.settings.update(values)
        if "run_at_startup" in (values or {}):
            if not system.set_autostart(bool(data.get("run_at_startup"))):
                a.log("app", "warning", "Could not change the Windows startup entry")
        if data.get("check_interval") != old_interval or "upcoming_hours" in (values or {}):
            a.monitor.refresh()
        if data.get("accent") != old_accent:
            system.make_icon((100, 65, 165) if data.get("accent") != "red" else (204, 0, 0))
        return data

    def test_streamlink(self, path=None):
        path = path or self._app.settings.get("streamlink_path")
        if not path or not os.path.isfile(path):
            return {"ok": False, "message": "File not found"}
        try:
            r = subprocess.run([path, "--version"], capture_output=True, timeout=30, creationflags=CREATE_NO_WINDOW)
            out = (r.stdout or r.stderr).decode("utf-8", "replace").strip()
            return {"ok": r.returncode == 0, "message": out}
        except Exception as e:
            return {"ok": False, "message": str(e)}

    def browse_file(self, kind="exe", current=""):
        types = {"exe": ("Executable (*.exe)", "All files (*.*)"),
                 "json": ("JSON files (*.json)", "All files (*.*)"),
                 "txt": ("Text files (*.txt)", "All files (*.*)")}.get(kind, ("All files (*.*)",))
        directory = os.path.dirname(current) if current and os.path.isdir(os.path.dirname(current)) else ""
        res = self._app.window.create_file_dialog(webview.FileDialog.OPEN, directory=directory, file_types=types)
        return res[0] if res else ""

    # ---- follows
    def follows(self):
        return self._app.follows.all()

    def add_channel(self, text):
        text = (text or "").strip()
        if not text:
            return {"ok": False, "message": "Enter a channel"}
        try:
            if "twitch.tv" in text.lower() or text.lower().startswith("twitch:"):
                entry = twitch.resolve_channel(text)
            else:
                entry = youtube.resolve_channel(text)
        except Exception as e:
            return {"ok": False, "message": str(e).replace("ERROR: ", "")}
        added = self._app.follows.add_many([entry])
        self._app.monitor.refresh()
        return {"ok": True, "added": added, "entry": entry, "follows": self._app.follows.all()}

    def follow(self, entry):
        self._app.follows.add_many([entry])
        self._app.monitor.refresh()
        if entry.get("provider") and entry.get("id"):
            self._app.profiles.poke(f"{entry['provider']}:{entry['id']}")      # its profile right away
        return self._app.follows.all()

    def unfollow(self, provider, cid):
        self._app.follows.remove(provider, cid)
        return self._app.follows.all()

    def import_livestream_monitor(self, path=""):
        path = path or LIVESTREAM_MONITOR_FILE
        try:
            with open(path, "r", encoding="utf-8-sig") as f:
                data = json.load(f)
        except Exception as e:
            return {"ok": False, "message": f"Could not read {path}: {e}"}
        entries, twitch_ids = [], []
        for x in data.get("LivestreamFileEntries") or []:
            raw = (x.get("LivestreamId") or "").strip().strip("/?").strip()
            prov = (x.get("StreamProvider") or "").lower()
            name = (x.get("DisplayName") or "").strip()
            if prov == "youtube":
                cid = youtube.clean_channel_id(raw)
                if cid:
                    entries.append({"provider": "youtube", "id": cid, "name": name,
                                    "handle": name if name.startswith("@") else ""})
            elif prov.startswith("twitch") and raw.isdigit():
                twitch_ids.append(raw)
                entries.append({"provider": "twitch", "id": raw, "name": name})
        # fill in Twitch logins / avatars (2 requests for ~140 channels)
        try:
            info = {u["id"]: u for u in twitch.users_by_id(twitch_ids)}
            for e in entries:
                u = info.get(e["id"]) if e["provider"] == "twitch" else None
                if u:
                    e.update(name=u["name"], handle=u["login"], avatar=u["avatar"])
        except Exception as e:
            self._app.log("import", "warning", f"Twitch lookup failed: {e}")
        added = self._app.follows.add_many(entries)
        self._app.monitor.refresh()
        yt = sum(1 for e in entries if e["provider"] == "youtube")
        return {"ok": True, "added": added, "total": len(entries), "youtube": yt,
                "twitch": len(entries) - yt, "follows": self._app.follows.all()}

    def import_subscriptions(self):
        try:
            entries = youtube.subscriptions(self._app.cookies_path())
        except Exception as e:
            return {"ok": False, "message": str(e).replace("ERROR: ", "")}
        added = self._app.follows.add_many(entries)
        self._app.monitor.refresh()
        return {"ok": True, "added": added, "total": len(entries), "follows": self._app.follows.all()}

    # ---- monitor / search
    def refresh(self):
        self._app.monitor.refresh()
        return True

    def search(self, query, kind="all", continuation=None):
        """kind: all | streams (live now) | videos | channels  (InnerTube search, one request)"""
        sp = {"streams": "EgJAAQ==", "videos": "EgIQAQ==", "channels": "EgIQAg=="}.get(kind)
        try:
            r = self._app.innertube.search_page(query, sp, continuation)
        except Exception as e:
            return {"items": [], "channels": [], "continuation": None, "error": str(e)}
        items = r["items"]
        if kind == "streams":
            items = [i for i in items if i["status"] == "live"]
        if kind == "channels":
            items = []
        return {"items": self._app.flagged(items), "channels": r["channels"] if kind in ("all", "channels") else [],
                "continuation": r["continuation"], "error": ""}

    # ---- streaming
    def launch(self, stream, quality=None, start_at=None):
        """Live streams through Streamlink; past videos in mpv (core/player.py); events, announced
        streams and Twitch (per setting) open in the browser."""
        a = self._app
        if a.opens_in_browser(stream):
            webbrowser.open(stream["url"])
            return None
        # a quality picked in the right-click menu: start in it, don't ask again
        setup = (lambda sess: setattr(sess, "skip_choose", True)) if quality else None
        return a.streams.launch(stream, quality, start_at, setup=setup)

    def open_livetl_settings(self):
        from core import webext
        eid = webext.extension_id(WEBVIEW_DIR, LIVETL_DIR)
        if not eid:
            return {"ok": False, "message": "LiveTL hasn't been loaded yet. Open a stream chat once, then try again."}
        threading.Thread(target=self._app.open_extension_page, args=(f"chrome-extension://{eid}/options.html",),
                         daemon=True).start()
        return {"ok": True}

    def launch_url(self, text, quality=None):
        """Quick-play: any YouTube / Twitch URL, video id or @handle."""
        t = (text or "").strip()
        if not t:
            return None
        if "twitch.tv" in t:
            login = t.rstrip("/").split("/")[-1]
            s = {"key": f"twitch-url:{login}", "provider": "twitch", "channel": login, "handle": login,
                 "title": "", "url": f"https://www.twitch.tv/{login}"}
            return self._app.streams.launch(s, quality)
        vid = youtube.video_id_from(t)
        if vid:
            url, key, chan = youtube.watch_url(vid), f"youtube:{vid}", vid
        else:
            cid = youtube.clean_channel_id(t)
            handle = t if t.startswith("@") else ""
            if cid:
                url = f"https://www.youtube.com/channel/{cid}/live"
            elif handle:
                url = f"https://www.youtube.com/{handle}/live"
            elif t.startswith("http"):
                url = t
            else:
                url = f"https://www.youtube.com/@{t}/live"
            key, chan = f"youtube-url:{url}", handle or cid or t
        s = {"key": key, "provider": "youtube", "status": "live", "video_id": vid, "channel": chan,
             "title": "", "url": url, "thumbnail": youtube.live_thumb(vid) if vid else ""}
        return self._app.streams.launch(s, quality)

    def close_stream(self, sid):
        return self._app.streams.close(sid)

    def restart_stream(self, sid, from_start=False):
        return self._app.streams.restart(sid, from_start)

    def confirm_stream(self, sid, quality, make_default=False, open_chat=None):
        r = self._app.streams.confirm(sid, quality, make_default, open_chat)
        return {"session": r, "settings": self._app.settings.data}

    def set_quality(self, sid, quality):
        return self._app.streams.set_quality(sid, quality)

    def sessions(self):
        return self._app.streams.all()

    # ---- multi-stream ("collab"): several streams, each in its own player, optionally stuck together
    def collab_launch(self, streams, quality=None, layout=None, sound_keys=None, chat="none", add_to=None,
                      follow_click=False, glued=True):
        """glued: the windows move / resize / minimize together (off: each window on its own).
        sound_keys: the streams that start with sound (any number). follow_click: clicking a
        player window gives it the sound and mutes the others."""
        """streams: list of stream dicts. add_to: an existing collab id or a playing session id to join."""
        from core.collab import CollabGroup
        import uuid as _uuid
        a = self._app
        layout = layout or a.settings.get("collab_layout", "side")
        group = a.collabs.get(add_to) if add_to else None
        existing = []
        if add_to and group is None and add_to in a.streams.sessions:
            existing = [a.streams.sessions[add_to]]          # turn a playing stream into a collab
        gid = group.id if group else _uuid.uuid4().hex[:8]
        # which streams have sound: the ones chosen in the dialog (a new collab with none chosen: the first)
        keys = [x.stream.get("key") for x in existing] + [st.get("key") for st in streams]
        if isinstance(sound_keys, str):
            sound_keys = [sound_keys]
        sound = {k for k in (sound_keys or []) if k in keys}
        if not sound and not group and keys:
            sound = {keys[0]}
        first_sound = next((k for k in keys if k in sound), None)

        def setup(sess):
            sess.collab = gid
            sess.skip_choose = True
            has_sound = sess.stream.get("key") in sound
            sess.muted = not has_sound
            sess.extra_player_args = f"--input-ipc-server={sess.ipc_name}" + ("" if has_sound else " --mute=yes")
            if chat == "separate":
                sess.open_chat, sess.chat_docked = True, False
            elif chat == "docked" and sess.stream.get("key") == first_sound:
                sess.open_chat, sess.chat_docked = True, True
            else:
                sess.open_chat = False

        new_sids = []
        for st in streams:
            if a.streams.find(st.get("key")):
                continue                                     # already playing
            new_sids.append(a.streams.launch(st, quality, setup=setup)["id"])
        for x in existing:
            setup(x)
            x.change_quality(x.quality)                      # restart its player with the collab options
        main_sid = next((x.id for x in existing + [a.streams.sessions[i] for i in new_sids]
                         if x.stream.get("key") == first_sound), None)
        if group:
            for sid in new_sids:
                group.add(sid)
        else:
            group = CollabGroup(a, gid, [x.id for x in existing] + new_sids, layout,
                                main_sid or ([x.id for x in existing] + new_sids or [None])[0], follow_click, glued)
            a.collabs[gid] = group
            group.start()
        a.emit("collab", group.to_dict())
        return group.to_dict()

    def collab_set_mute(self, gid, sid, mute):
        g = self._app.collabs.get(gid)
        if g:
            g.set_mute(sid, mute)
        return True

    def collab_set_volume(self, gid, sid, volume):
        g = self._app.collabs.get(gid)
        if g:
            g.set_volume(sid, volume)
        return True

    def collab_set_follow(self, gid, on):
        g = self._app.collabs.get(gid)
        if g:
            g.set_follow_click(on)
        return True

    def collab_set_glued(self, gid, on):
        g = self._app.collabs.get(gid)
        if g:
            g.set_glued(on)
        return True

    def collab_set_layout(self, gid, layout):
        g = self._app.collabs.get(gid)
        if g:
            g.set_layout(layout)
            self._app.emit("collab", g.to_dict())
        return True

    def collab_close(self, gid):
        g = self._app.collabs.get(gid)
        if g:
            g.close_all()
        return True

    def collabs(self):
        return [g.to_dict() for g in self._app.collabs.values()]

    def open_chat(self, stream):
        self._app.open_chat(stream)
        return True

    def open_url(self, url):
        if url and (url.startswith("https://") or url.startswith("http://")):
            webbrowser.open(url)
        return True

    def copy(self, text):
        subprocess.run(["clip"], input=(text or "").encode("utf-16-le"), creationflags=CREATE_NO_WINDOW)
        return True


    # ---- window controls (frameless window, Twitch GUI title bar)
    def win_minimize(self):
        self._app.window.minimize()

    def win_maximize(self):
        a = self._app
        want = not a.expanded
        a.set_expanded(want)
        return want

    def win_close(self):
        a = self._app
        if a.settings.get("close_to_tray") and a.tray:
            a.window.hide()
            return
        running = [s for s in a.streams.all() if s["state"] in ("preparing", "choosing", "launching", "watching")]
        if running:
            a.emit("confirm-quit", len(running))   # Twitch GUI's quit dialog
        else:
            a.quit()

    # ---- blocked channels (never shown in the lists or notified - e.g. hosts of guest/collab streams)
    def block_channel(self, key, name=""):
        a = self._app
        lst = [b for b in (a.settings.get("blocked_channels") or []) if b.get("key") != key]
        if key:
            lst.append({"key": key, "name": name or key})
        a.settings.data["blocked_channels"] = lst
        a.settings.save()
        a.emit("monitor", a.ui_state())
        return lst

    def unblock_channel(self, key):
        a = self._app
        lst = [b for b in (a.settings.get("blocked_channels") or []) if b.get("key") != key]
        a.settings.data["blocked_channels"] = lst
        a.settings.save()
        a.emit("monitor", a.ui_state())
        return lst

    # ---- updates of the components the app depends on (Settings > Streaming > Updates; only on a click)
    def component_check(self, name):
        from core import components
        from core.player import find_mpv
        s = self._app.settings
        try:
            if name == "ytdlp":
                return self.ytdlp_check()
            if name == "streamlink":
                return self.streamlink_check()
            if name == "deno":
                return components.deno_check()
            if name == "mpv":
                return components.mpv_check(find_mpv(s))
            if name == "livetl":
                return components._ext_check("LiveTL", "LiveTL/LiveTL", "livetl-v")
            if name == "ubol":
                return components._ext_check("uBOLite", "uBlockOrigin/uBOL-home")
        except Exception as e:
            return {"ok": False, "message": str(e)}
        return {"ok": False, "message": "unknown component"}

    def component_update(self, name):
        from core import components
        from core.player import find_mpv
        try:
            if name == "ytdlp":
                r = self.ytdlp_update()
            elif name == "deno":
                r = components.deno_update()
            elif name == "mpv":
                r = components.mpv_update(find_mpv(self._app.settings))
            elif name == "livetl":
                r = components.update_livetl()
            elif name == "ubol":
                r = components.update_ubol()
            else:
                r = {"ok": False, "message": "This one opens its release page instead."}
        except Exception as e:
            r = {"ok": False, "message": f"Update failed: {e}"}
        self._app.log("app", "info" if r.get("ok") else "warning", f"Update {name}: {r.get('message', '')}")
        return r

    def app_restart(self):
        threading.Thread(target=self._app.restart, daemon=True).start()
        return True

    # ---- daily update check: title-bar icon + startup popup (core/updates.py)
    def updates_state(self):
        return self._app.updates.summary()

    def updates_skip(self, name, version):
        return self._app.updates.skip(name, version)

    def updates_later(self):
        return self._app.updates.later()

    def updates_recheck(self, ids=None):
        return self._app.updates.recheck(ids)

    # ---- yt-dlp updates (only on a click: stream error dialog, Settings > Streaming)
    def ytdlp_check(self):
        from core import ytdlp_update
        exe = self._app.settings.get("ytdlp_path")
        if not exe or not os.path.isfile(exe):
            return {"ok": False, "message": "yt-dlp.exe not found - set its path first"}
        return ytdlp_update.check(exe)

    def ytdlp_update(self):
        from core import ytdlp_update
        exe = self._app.settings.get("ytdlp_path")
        if not exe or not os.path.isfile(exe):
            return {"ok": False, "message": "yt-dlp.exe not found - set its path first"}
        r = ytdlp_update.update(exe)
        self._app.log("app", "info" if r.get("ok") else "warning", r.get("message", ""))
        return r

    # ---- Streamlink updates (check on a click; the release page opens - you install it yourself)
    def streamlink_check(self):
        from core import streamlink_update
        exe = self._app.settings.get("streamlink_path")
        if not exe or not os.path.isfile(exe):
            return {"ok": False, "message": "streamlink.exe not found - set its path first"}
        return streamlink_update.check(exe)

    def x_login(self):
        self._app.login_x()
        return True

    def x_logout(self):
        self._app.logout_x()
        return True

    def twemoji(self, names):
        return self._app.vtwiki.twemoji(names)

    # ---- calendar / talent profiles (js/calendar.js)
    def calendar(self, start, end):
        return self._app.calendar(start, end)

    def profile(self, key):
        return self._app.profiles.get(key)

    def profiles_index(self):
        return self._app.profiles_index()

    def channel_history(self, key):
        return self._app.channel_history(key)

    def profiles_activity(self):
        return self._app.profiles.activity()

    def group_logos(self):
        """Your own group / generation logos: image files in data/group-logos named after the group,
        as the card shows it or as Holodex names it (e.g. "Gen 1.png", "holoro.webp").
        -> {lower-case name: data URL}. They replace the bundled logos (ui/img/groups)."""
        import base64
        folder = os.path.join(DATA_DIR, "group-logos")
        os.makedirs(folder, exist_ok=True)
        types = {".png": "image/png", ".webp": "image/webp", ".jpg": "image/jpeg", ".jpeg": "image/jpeg",
                 ".gif": "image/gif", ".svg": "image/svg+xml"}
        out = {}
        for name in sorted(os.listdir(folder)):
            stem, ext = os.path.splitext(name)
            path = os.path.join(folder, name)
            if ext.lower() not in types or not os.path.isfile(path) or os.path.getsize(path) > 4 * 1024 * 1024:
                continue
            try:
                with open(path, "rb") as f:
                    out[stem.strip().lower()] = f"data:{types[ext.lower()]};base64,{base64.b64encode(f.read()).decode()}"
            except OSError:
                pass
        return out

    def test_holodex_key(self, key):
        key = (key or "").strip()
        if not key:
            return {"ok": False, "message": "Enter a key first"}
        try:
            self._app.holodex.test_key(key)
            return {"ok": True, "message": "Key works. Click Apply to start using it."}
        except Exception as e:
            return {"ok": False, "message": str(e)}

    def test_api_key(self, key):
        from core import ytcheck
        key = (key or "").strip()
        if not key:
            return {"ok": False, "message": "Enter a key first"}
        try:
            ytcheck.test_api_key(key)
            return {"ok": True, "message": "Key works. Click Apply to start using it."}
        except Exception as e:
            return {"ok": False, "message": str(e)}

    def test_notification(self):
        system.notify("Streamlink YouTube GUI", "Notifications are working.", system.ICON_PNG,
                      f"{system.PROTOCOL}://show")
        return True

    def win_quit(self, close_streams=False):
        if close_streams:
            self._app.streams.shutdown()
        self._app.quit()

    def win_drag(self, where="caption"):
        a = self._app
        if where != "caption" and a.expanded:
            return                  # no resizing by the edges while maximized (like Windows)
        # Windows does the move itself: snapping, drag-to-top maximize, drag-off restore...
        system.native_drag(a.window, where)


def _wait_for_exit(pid, timeout_ms=60000):
    """Restart: wait until the previous copy of the app (pid) has exited."""
    k32 = ctypes.windll.kernel32
    h = k32.OpenProcess(0x00100000, False, pid)                 # SYNCHRONIZE
    if h:
        k32.WaitForSingleObject(h, timeout_ms)
        k32.CloseHandle(h)


def main():
    wait = next((a for a in sys.argv[1:] if a.startswith("--wait-for=")), None)
    if wait:
        try:
            _wait_for_exit(int(wait.split("=", 1)[1]))
        except ValueError:
            pass
    from core.settings import clean_tmp
    threading.Thread(target=clean_tmp, daemon=True).start()
    args = sys.argv[1:]
    start_hidden = "--minimized" in args            # started with Windows: straight to the tray
    arg = next((a for a in args if not a.startswith("--")), "")
    # second instance? hand over and exit (a startup launch while already running does nothing)
    if system.send_to_running(arg or ("noop" if start_hidden else "show")):
        return

    system.set_app_user_model_id()
    app = App()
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
        min_size=(960, 540), frameless=True, easy_drag=False, background_color="#212121",
        hidden=bool(app.settings.get("start_minimized")) or start_hidden,
        text_select=False, **pos,
    )

    def on_closing():
        if app.quitting:
            return True
        if app.settings.get("close_to_tray") and app.tray:
            app.window.hide()
            return False
        app.quitting = True
        app.monitor.stop()
        if app.tray:
            app.tray.stop()
        return True

    def on_resized(width, height):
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
            from core import webext
            # drop copies installed from another folder (source vs exe) before WebView2 starts
            webext.prune_other_copies(WEBVIEW_DIR, [LIVETL_DIR, UBOL_DIR], app.log)
            webext.enable(app.open_extension_page)
        except Exception:
            extensions = []
            app.log("extensions", "warning", "Browser extensions unavailable: " + traceback.format_exc(limit=1))

    def on_shown():
        if extensions:
            from core import webext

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
            from core.nativeframe import NativeFrame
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
        app.updates.start(api.component_check)
        threading.Thread(target=app._soon_loop, name="notify-soon", daemon=True).start()
        app.holodex.start(app.follows.all, lambda: app.monitor.state()["streams"])
        if app.settings.get("org_frames", True):
            app.vtwiki.start(app.follows.all, lambda: app.monitor.state()["streams"])
        app.profiles.start(app.follows.all, lambda: app.monitor.state()["streams"])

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
    app.settings.save()
    os._exit(0)


if __name__ == "__main__":
    main()

"""App, events: sending updates to the window (emit / _deliver_events) and the handlers the monitor and the
sources call (new streams, channels, posts, Spaces, talents...)."""
import json
import os
import threading
import time
import traceback

from core.desktop import system


class EventsMixin:
    """Window updates + the background handlers."""

    # ------------------------------------------------------------ events
    # these only matter in their latest version: a newer one replaces a queued older one
    _EV_LATEST = {"monitor", "news", "uploads", "monitor-progress", "tags", "talents", "spaces", "backup", "tweets-activity",
                  "posts-activity", "music", "music-library"}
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
        try:
            self._clear_webview_http_cache()
            self.log("app", "info", f"{n} stream(s) ended: cleared their data and the browser cache")
        except Exception as e:
            self.log("app", "warning", f"Could not clear the browser cache: {e}")

    def _clear_webview_http_cache(self):
        """WebView2 can only clear its whole HTTP cache (thumbnails, page files) - not cookies,
        logins, extensions or settings. Pages just re-fetch what they need. Raises if it can't."""
        from System import Action
        from Microsoft.Web.WebView2.Core import CoreWebView2BrowsingDataKinds
        form = self.window.native

        def run():
            core = form.browser.webview.CoreWebView2
            if core is not None:
                core.Profile.ClearBrowsingDataAsync(CoreWebView2BrowsingDataKinds.DiskCache)
        form.BeginInvoke(Action(run))

    WEBVIEW_CAP = 500 * 1024 * 1024     # data/webview bigger than this at startup: clear its HTTP cache

    def _cap_webview_storage(self, folder):
        """After the window has loaded: if WebView2's folder is over WEBVIEW_CAP, clear its HTTP cache
        (the same call as when streams end). Logged only when it ran. Run it on a background thread."""
        size = 0
        for root, _dirs, files in os.walk(folder):
            for f in files:
                try:
                    size += os.path.getsize(os.path.join(root, f))
                except OSError:
                    pass
        if size <= self.WEBVIEW_CAP:
            return False
        try:
            self._clear_webview_http_cache()
            self.log("app", "info", f"Browser storage was {size // (1024 * 1024)} MB (over "
                                    f"{self.WEBVIEW_CAP // (1024 * 1024)} MB): cleared the browser cache")
            return True
        except Exception as e:
            self.log("app", "warning", f"Could not clear the browser cache: {e}")
            return False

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

    def _home_news(self):
        """Home's news: the official site's feed + the official X accounts' posts, newest first, last 7 days."""
        rows = list(self.officialnews.items())
        for t in self.tweets.official_feed():
            text = (t.get("text") or "").strip()
            media = next((m for m in t.get("media") or [] if m.get("type") == "photo" or m.get("poster")), None)
            rows.append({"id": "x:" + str(t["id"]), "source": "x", "title": text.split("\n", 1)[0][:140], "summary": text,
                         "url": t.get("url") or "", "date": t.get("date", 0),
                         "image": (media.get("poster") or media.get("url") or "") if media else "",
                         "official": True, "account": t.get("handle") or ""})
        rows.sort(key=lambda r: r["date"], reverse=True)
        return rows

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

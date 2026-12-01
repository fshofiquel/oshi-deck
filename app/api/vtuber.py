"""VTuber extras: oshi marks, group logos, calendar, talent profiles."""
import os
import threading

from core.desktop.settings import DATA_DIR

# hover card descriptions: video id -> text (this session), and the ones being fetched right now
_DESCRIPTIONS = {}
_DESC_PENDING = set()
_DESC_LOCK = threading.Lock()


class VTuberApi:
    def twemoji(self, names):
        return self._app.vtwiki.twemoji(names)


    # ---- company / branch / group pages (core/sources/orgdir.py)
    def org_page(self, org):
        """{ok, org, company{name,parent,links,logo}, branches[{name,note,links,groups[{name,raw,talents}]}],
        official, alumni, flat, updated, loading, independent}; answers at once, refreshes in the background."""
        return self._app.orgdir.page(org)


    def org_summary(self, org, branch=None, group=None):
        """{text, url} from the VTuber wiki, or None (fetched in the background; an "orgs" event follows)."""
        return self._app.orgdir.summary(org, branch, group)


    def org_paths(self):
        """{org: {holodex group name: {branch, group}}} for the groups of the Holodex tag cache (no network)."""
        return self._app.orgdir.paths()


    # ---- calendar / talent profiles (js/calendar.js)
    def calendar(self, start, end):
        return self._app.calendar(start, end)


    def profile(self, key):
        return self._app.profiles.get(key)


    def profiles_index(self):
        return self._app.profiles_index()


    def oshi(self):
        """{talent main key: 1-3} (core/desktop/oshi.py)."""
        return self._app.oshi.all()


    def set_oshi(self, key, tier):
        tiers = self._app.oshi.set(str(key or ""), tier)
        self._app.emit("oshi", tiers)
        return tiers


    def outfits_news(self):
        """New outfits of the last 30 days (cards in Posts)."""
        return self._app.outfits.news()


    def talent_media(self, key, force=False):
        """Clips & songs for the talent page (shell/talentdata.py talent_media)."""
        return self._app.talent_media(key, force)


    def talent_page(self, key):
        """The talent page's data (shell/talentdata.py talent_page)."""
        return self._app.talent_page(key)


    def channel_history(self, key):
        return self._app.channel_history(key)


    def translate_text(self, text):
        """A post's text in English (Posts page Translate button). -> {ok, text, source} / {ok: False, error}"""
        from core.sources import translate
        try:
            r = translate.translate(text, self._app.settings.get("deepl_key") or "")
        except translate.TranslateError as e:
            return {"ok": False, "error": str(e)}
        except Exception as e:
            return {"ok": False, "error": f"Translation failed: {e}"}
        return {"ok": True, **r}

    def stream_description(self, video_id):
        """The stream's description for the hover card (cached for the session). None = couldn't
        fetch it right now (not cached: asked again on a later hover) or it's being fetched already."""
        with _DESC_LOCK:
            if video_id in _DESCRIPTIONS:
                return _DESCRIPTIONS[video_id]
            if video_id in _DESC_PENDING:
                return None
            _DESC_PENDING.add(video_id)
        try:
            text = self._app.innertube.video_description(video_id)
        except Exception:
            return None
        finally:
            with _DESC_LOCK:
                _DESC_PENDING.discard(video_id)
        with _DESC_LOCK:
            _DESCRIPTIONS[video_id] = text
            while len(_DESCRIPTIONS) > 300:
                _DESCRIPTIONS.pop(next(iter(_DESCRIPTIONS)), None)
        return text

    def avatars(self):
        """Local copies of the followed channels' avatars: {key: data URL}."""
        return self._app.avatars.avatars()

    def talents(self):
        """{main key: [channels]} for talents followed on several channels."""
        g = self._app.talents.groups()
        self._app._talents_sent = g
        return g

    def link_channels(self, a, b):
        self._app.talents.link(a, b)
        self._app._emit_talents()
        return self._app.talents.groups()

    def follow_and_link(self, key, text):
        """The link picker's "Follow and link": follow a channel by its link / @handle, then link it to `key`."""
        r = self.add_channel(text)
        if not r.get("ok"):
            return r
        e = r.get("entry") or {}
        if not e.get("provider") or not e.get("id"):
            return {"ok": False, "message": "Couldn't read that channel."}
        other = f"{e['provider']}:{e['id']}"
        if other == key:
            return {"ok": False, "message": "That's the same channel."}
        if not self._app.talents.link(key, other):
            return {"ok": False, "follows": r.get("follows"),
                    "message": f"Followed {e.get('name') or other}, but couldn't link it (is the first channel still followed?)"}
        self._app._emit_talents()
        r["talents"] = self._app.talents.groups()
        return r

    def unlink_channel(self, key):
        self._app.talents.unlink(key)
        self._app._emit_talents()
        return self._app.talents.groups()

    def new_channels(self):
        """Channels of followed talents you don't follow yet."""
        return self._app.new_channel_candidates()

    def dismiss_new_channel(self, key):
        self._app.newchannels.dismiss(key)
        return self._app.new_channel_candidates()

    def follow_new_channel(self, key):
        """Follow a found channel and link it to its talent right away."""
        cand = next((c for c in self._app.new_channel_candidates() if c.get("key") == key), None)
        if not cand:
            return {"ok": False, "message": "That channel isn't in the list any more."}
        r = self.add_channel(cand["url"])
        if r.get("ok") and r.get("entry"):
            e = r["entry"]
            want_id = (cand.get("channel_id") or "").lower()
            want_h = (cand.get("handle") or "").lstrip("@").lower()
            got_h = (e.get("handle") or "").lstrip("@").lower()
            if (want_id and str(e.get("id", "")).lower() == want_id) or (want_h and got_h == want_h):
                self._app.talents.link(cand["from_key"], f"{e['provider']}:{e['id']}")
                self._app._emit_talents()
            if e.get("provider") not in ("youtube", "twitch") and cand.get("name"):
                # an account on another platform: named after the talent, not its bare id
                from core.sources import platforms
                e["name"] = f"{cand['name']} ({platforms.name(e['provider'])})"
                self._app.follows.update_meta(e["provider"], e["id"], name=e["name"])
                r["follows"] = self._app.follows.all()
        r["new_channels"] = self._app.new_channel_candidates()
        return r

    def tweets(self, since=None):
        """The followed talents' recent own tweets, newest first (core/sources/tweets.py)."""
        return self._app.tweets.feed(since=since)

    def home_news(self):
        """Home's news: the official hololive news + the official X accounts' posts, newest first, last 7 days."""
        self._app.officialnews.refresh_async()           # older than 30 min: read again in the background
        return self._app._home_news()

    def home_uploads(self):
        """New uploads (last 48 h) of the followed YouTube channels, newest first (from the feeds already read)."""
        return self._app.monitor.recent_uploads()

    def posts(self):
        """YouTube community posts of the followed (active) channels, newest first."""
        return self._app.posts.feed()

    def posts_activity(self):
        return self._app.posts.activity()

    def space_states(self):
        """{space id: live | upcoming | ended} of Spaces linked in recent tweets."""
        return self._app.spaces.states()

    def tweets_activity(self):
        return self._app.tweets.activity()

    def graduated(self):
        """{followed key: reason} of graduated talents' channels."""
        return self._app.graduation.all()

    def mark_graduated(self, key, graduated):
        """True = graduated, False = active, None = automatic again."""
        r = self._app.graduation.mark(key, graduated)
        self._app.monitor.refresh()
        return r

    def talent_accounts(self):
        """{"x": {followed key: X handle}, "found": [new-channel candidates]} for the talent cards."""
        grad = self._app.graduation.all()
        return {"x": {k: h for k, h in (self._app.newchannels.x_handles() or {}).items()},
                "found": [c for c in self._app.newchannels.candidates() if c.get("from_key") not in grad]}

    # ---- backups (core/desktop/backup.py) + Google Drive (core/desktop/gdrive.py)
    def backup_status(self):
        return self._app.backup_status()

    def backup_now(self):
        r = self._app.backup.run("manual")
        r["status"] = self._app.backup_status()
        return r

    def drive_sign_in(self):
        """Starts the Google sign-in; the page opens in your browser (the app gets the answer locally)."""
        r = self._app.gdrive.begin_sign_in()
        if r.get("url"):
            import webbrowser
            webbrowser.open(r["url"])
        return r

    def drive_sign_out(self):
        r = self._app.gdrive.sign_out()
        r["status"] = self._app.backup_status()
        return r

    def drive_setup_text(self):
        from core.desktop import gdrive
        return gdrive.SETUP_TEXT

    def export_ics(self, opts):
        """Calendar page > Export: a .ics file of the chosen streams / dates, saved where you pick."""
        import webview
        from core.desktop import icsexport
        streams, dates = self._app.ics_events(opts or {})
        if not streams and not dates:
            return {"ok": False, "message": "Nothing to export for these choices"}
        res = self._app.window.create_file_dialog(webview.FileDialog.SAVE, save_filename="vtuber-streams.ics",
                                                  file_types=("Calendar (*.ics)",))
        path = res if isinstance(res, str) else (res[0] if res else "")
        if not path:
            return {"ok": False, "message": ""}
        if not path.lower().endswith(".ics"):
            path += ".ics"
        try:
            with open(path, "w", encoding="utf-8", newline="") as f:
                f.write(icsexport.build(streams, dates))
        except OSError as e:
            return {"ok": False, "message": f"Couldn't save it: {e}"}
        return {"ok": True, "message": f"Exported {len(streams)} streams" + (f" and {len(dates)} dates" if dates else "")
                + f" - import {os.path.basename(path)} into your calendar app", "path": path}


    def pick_folder(self, current=""):
        import webview
        directory = current if current and os.path.isdir(current) else ""
        res = self._app.window.create_file_dialog(webview.FileDialog.FOLDER, directory=directory)
        return res[0] if res else ""

    def talent_logos(self):
        cur = self._app.talentlogos.logos()
        with self._app._logos_lock:
            self._app._logos_sent.update({k: v.get("src") for k, v in cur.items()})     # later: only new ones
        return cur

    def set_talent_logo(self, key, source):
        """Right-click > Set logo: an image file path or an http(s) link."""
        r = self._app.talentlogos.set_logo(key, source)
        if r.get("ok"):
            self._app._emit_talent_logos()
        return r

    def reset_talent_logo(self, key):
        r = self._app.talentlogos.reset_logo(key)
        self._app._emit_talent_logos()
        return r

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

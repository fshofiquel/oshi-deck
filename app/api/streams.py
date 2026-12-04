"""Playing streams: launch, quick-play, sessions, chat."""
import threading
import webbrowser

from appinfo import LIVETL_DIR, WEBVIEW_DIR
from core.sources import youtube


class StreamsApi:

    # ---- streaming
    def launch(self, stream, quality=None, start_at=None, embed=None):
        """Live streams through Streamlink; past videos in mpv (core/playback/player.py); events, announced
        streams and Twitch (per setting) open in the browser. embed: None = per settings (in-app video page),
        False = the separate player window (the video page's fallback)."""
        a = self._app
        if a.opens_in_browser(stream):
            webbrowser.open(stream["url"])
            return None
        def setup(sess):
            if quality:
                sess.skip_choose = True     # a quality picked in the right-click menu: start in it, don't ask again
            if embed is False:
                sess.open_chat = False      # the mpv window from the watch page (right-click / fallback): the page has the chat
        return a.streams.launch(stream, quality, start_at, setup=setup, embed=embed)


    def open_livetl_settings(self):
        from core.desktop import webext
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


    # ---- the bottom bar's player controls (mpv IPC; False when the session has no pipe / another player)
    def player_pause(self, sid, paused):
        return self._app.streams.player_command(sid, "set_property", "pause", bool(paused))


    def player_volume(self, sid, volume):
        try:
            v = max(0, min(130, int(volume)))
        except (TypeError, ValueError):
            return False
        return self._app.streams.player_command(sid, "set_property", "volume", v)


    def player_mute(self, sid, muted):
        return self._app.streams.player_command(sid, "set_property", "mute", bool(muted))


    def player_seek(self, sid, seconds):
        """Absolute position in seconds (VODs only)."""
        sess = self._app.streams.sessions.get(sid)
        if sess is None or not getattr(sess, "vod", False):
            return False
        try:
            t = max(0.0, float(seconds))
        except (TypeError, ValueError):
            return False
        return self._app.streams.player_command(sid, "seek", t, "absolute")


    def open_chat(self, stream):
        self._app.open_chat(stream)
        return True

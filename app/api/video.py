"""The in-app video page: start the embedded player and place its native panel (core/playback/embed.py), pop it out,
the chat column's iframe URL and the chat extension switch."""
import os

from core.playback.embed import chat_embed_url as _chat_embed_url


class VideoApi:

    def video_open(self, stream, quality=None, start_at=None):
        """Start (or reuse) the embedded session of a stream -> its session dict ("embed" is False when the panel
        couldn't be made: the page then offers the separate window)."""
        a = self._app
        if a.opens_in_browser(stream):
            return None
        setup = (lambda sess: setattr(sess, "skip_choose", True)) if quality else None
        return a.streams.launch(stream, quality, start_at, setup=setup, embed=True)


    def video_rect(self, x, y, w, h, dpr=1.0, visible=True):
        """The page's player box in CSS px (the page's top-left = the window's client top-left)."""
        p = self._app.video_panel
        if not visible:
            p.hide()
            return True
        p.show(x, y, w, h, dpr)
        return True


    def video_fullscreen(self, on):
        """The page's own fullscreen change (Esc on the page): the panel + the overlay's state."""
        return self._app.streams.set_fullscreen(bool(on))


    def video_theater(self, on):
        """The page's theater layout (wide video) changed: the overlay's button follows."""
        self._app.streams.set_theater(bool(on))
        return True


    def video_close(self):
        """Close the embedded session (if any) and hide the panel."""
        a = self._app
        for sid, sess in list(a.streams.sessions.items()):
            if getattr(sess, "embed", False):
                a.streams.close(sid)
        a.video_panel.hide()
        return True


    def video_popout(self, sid=None):
        """Pop out: the in-app video / stream re-opens in the normal mpv window (videos at the same second).
        -> the new session dict, or {"ok": False, "message"}."""
        new = self._app.streams.pop_to_window(sid)
        # the switch finishes later (the page follows the "reopened" / "reopen-failed" player-action events)
        return new or {"ok": False, "message": "Nothing is playing in the app"}


    def video_popin(self, sid):
        """"Play here instead": a separate-window session of this stream -> back into the watch page."""
        streams = self._app.streams
        sess = streams.sessions.get(sid)
        if sess is not None and not streams.can_embed(sess.stream):
            return {"ok": False, "message": "Playing live streams in the app needs mpv as the player (Settings > Player)"}
        new = streams.pop_to_app(sid)
        return new or {"ok": False, "message": "That player isn't running any more"}


    def chat_embed_url(self, stream, host):
        """The watch page's chat iframe URL for a stream (host = the page's location.hostname) or None (no chat)."""
        return _chat_embed_url(stream, host)


    def set_chat_livetl(self, on):
        """Settings chat_livetl + switch the LiveTL / HyperChat extension on / off right away. -> {"ok", "on"} and
        "restart": True when it couldn't be switched while running (the next start applies it)."""
        from appinfo import LIVETL_DIR
        a = self._app
        on = bool(on)
        a.settings.update({"chat_livetl": on})
        if on and not os.path.isdir(LIVETL_DIR):
            return {"ok": True, "on": on, "restart": True}
        done = False
        if getattr(a, "window", None) is not None:
            try:
                from core.desktop import webext
                done = webext.set_enabled(a.window, LIVETL_DIR, on, a.log)
            except Exception as e:
                a.log("extensions", "warning", f"Could not switch LiveTL: {e}")
        return {"ok": True, "on": on} if done else {"ok": True, "on": on, "restart": True}

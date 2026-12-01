"""The in-app video page: start the embedded player and place its native panel (core/playback/embed.py)."""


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

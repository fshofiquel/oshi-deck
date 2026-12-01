"""YouTube Data API calls for the in-app video page (likes, comments) and its Settings > Accounts row (js/ytaccount.js)."""
from core.desktop.googleauth import GoogleAuthError


class YouTubeApi:
    def _yt(self, fn, *args, **extra):
        """Run one YouTube call. -> {"ok": True, ...extra, "message": ""} / {"ok": False, "message": plain text}."""
        try:
            r = fn(*args)
        except GoogleAuthError as e:
            return {"ok": False, "message": str(e)}
        except Exception as e:
            return {"ok": False, "message": f"YouTube call failed: {e}"}
        return {"ok": True, "message": "", **extra, **r} if isinstance(r, dict) else {"ok": True, "message": "", "value": r}

    def yt_account(self):
        """{ok, signed_in, configured, error, setup (the one-time setup note), message}"""
        from core.sources import ytdata
        r = dict(self._app.ytdata.account())
        return {"ok": True, **r, "setup": ytdata.SETUP_NOTE, "message": r.get("error") or ""}

    def yt_sign_in(self):
        """Opens Google's consent page in the browser. {ok, message}; the answer comes as a "ytaccount" event."""
        r = self._app.ytdata.sign_in()
        if r.get("error"):
            return {"ok": False, "message": r["error"]}
        # url: for the "Copy sign-in link" button (a browser with too many Google cookies shows Google's 400 page -
        # the link then works in a private window)
        return {"ok": True, "url": r.get("url") or "", "message": "Sign in to Google in your browser - this updates by itself afterwards"}

    def yt_sign_out(self):
        r = self._app.ytdata.sign_out()
        return {"ok": bool(r.get("ok")), "message": r.get("message", ""), **self._app.ytdata.account()}

    def yt_video(self, video_id):
        """{ok, id, title, description, published, views, likes, comments, channel, channel_id, thumbnail,
        rating ("like"/"none"), message}"""
        return self._yt(self._app.ytdata.video, video_id)

    def yt_rate(self, video_id, rating):
        """rating "like" or "none". {ok, rating, message}"""
        r = self._yt(self._app.ytdata.rate, video_id, rating)
        if r.get("ok"):
            r = {"ok": True, "rating": r.get("value"), "message": ""}
        return r

    def yt_comments(self, video_id, order="relevance", page_token=None):
        """{ok, items: [{id, author, author_avatar, author_channel_id, text, likes, published, reply_count}],
        next (page token or null), message}"""
        return self._yt(self._app.ytdata.comments, video_id, order, page_token)

    def yt_replies(self, comment_id, page_token=None):
        """{ok, items: [same shape, reply_count 0], next, message}"""
        return self._yt(self._app.ytdata.replies, comment_id, page_token)

    def yt_comment(self, video_id, text):
        """Post a comment. {ok, comment: {...}, message}"""
        r = self._yt(self._app.ytdata.comment, video_id, text)
        return {"ok": True, "comment": {k: v for k, v in r.items() if k not in ("ok", "message")}, "message": ""} if r.get("ok") else r

    def yt_reply(self, comment_id, text):
        """Reply to a comment. {ok, comment: {...}, message}"""
        r = self._yt(self._app.ytdata.reply, comment_id, text)
        return {"ok": True, "comment": {k: v for k, v in r.items() if k not in ("ok", "message")}, "message": ""} if r.get("ok") else r

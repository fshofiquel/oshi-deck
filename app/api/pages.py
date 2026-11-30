"""Account sign-in and the in-app YouTube pages (channel pages, search)."""



class PagesApi:

    # ---- account
    def account_login(self):
        self._app.login()
        return True


    def account_logout(self):
        self._app.logout()
        return True


    # ---- frontend pages (InnerTube)
    def channel_page(self, cid, tab="streams", continuation=None):
        try:
            r = self._app.innertube.channel(cid, tab, continuation)
            return {"ok": True, **r, "items": self._app.flagged(r.get("items"))}
        except Exception as e:
            return {"ok": False, "message": str(e)}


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


    def x_login(self):
        self._app.login_x()
        return True


    def like_tweet(self, tweet_id):
        return self._app.like_tweet(tweet_id)


    def open_x_page(self, url):
        return self._app.open_x_page(url)


    def x_logout(self):
        self._app.logout_x()
        return True

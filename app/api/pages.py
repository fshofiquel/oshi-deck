"""Account sign-in and the in-app YouTube pages (browse, games, channel pages, search)."""



class PagesApi:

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
                from core.sources.innertube import continuation_token, parse_items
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

"""YouTube Data API v3 (official): video details, like / un-like, comments and replies, posting comments.

Needs your own Google sign-in (the same OAuth client you set up for the Drive backup; scope youtube.force-ssl) and
the "YouTube Data API v3" switched on in that Google project. Quota is 10,000 units a day: reads cost 1, a like /
a comment / a reply costs 50. Only `requests` + the standard library (the OAuth part is core/desktop/googleauth.py).
"""
import os
import re
import threading
import time
import webbrowser

import requests

from core.desktop.googleauth import GoogleAuth, GoogleAuthError
from core.desktop.settings import DATA_DIR

TOKEN_FILE = os.path.join(DATA_DIR, "youtube-token.json")
SCOPE = "https://www.googleapis.com/auth/youtube.force-ssl"
API = "https://www.googleapis.com/youtube/v3"
VIDEO_TTL = 600            # seconds a video's details are reused
COMMENT_TTL = 120
PAGE_SIZE = 20
REPLY_PAGE_SIZE = 50
MAX_COMMENT = 10000

# Settings > Accounts > YouTube: a constant (docstrings may be left out of the built app).
SETUP_NOTE = ("One extra step (once): in the same Google Cloud project as your Drive backup client, open "
              "APIs & Services > Library, search \"YouTube Data API v3\" and press Enable. Then press Sign in here "
              "and allow the YouTube permission. The Client ID / secret are the ones from Settings > Backups > Google Drive. "
              "(In Google's \"Testing\" mode the sign-in expires after 7 days; press Sign in again.)")

NOT_ENABLED = "Turn on 'YouTube Data API v3' in your Google project (APIs & Services > Library)"
_ID_RX = re.compile(r"^[A-Za-z0-9_.-]{3,80}$")


class YTError(GoogleAuthError):
    """A readable message for the user."""


def _api_error(r):
    """A readable message for a failed YouTube Data API response."""
    try:
        e = (r.json() or {}).get("error") or {}
    except Exception:
        e = {}
    if not isinstance(e, dict):
        e = {"message": str(e)}
    reasons = [str(x.get("reason", "")) for x in e.get("errors", []) if isinstance(x, dict)]
    for d in e.get("details", []) or []:
        if isinstance(d, dict) and d.get("reason"):
            reasons.append(str(d["reason"]))
    rs = " ".join(reasons)
    msg = e.get("message") or ""
    code = r.status_code
    if code == 401:
        return "YouTube sign-in is no longer valid. Sign in again."
    if code == 403:
        if "accessNotConfigured" in rs or "SERVICE_DISABLED" in rs or "has not been used" in msg or "is disabled" in msg:
            return NOT_ENABLED
        if "commentsDisabled" in rs:
            return "Comments are turned off for this video."
        if "quotaExceeded" in rs or "dailyLimitExceeded" in rs or "RATE_LIMIT" in rs:
            return "YouTube's daily limit for this app is used up - try again tomorrow."
        if "rateLimitExceeded" in rs or "userRateLimitExceeded" in rs:
            return "YouTube says too many requests - try again in a few minutes."
        if "insufficientPermissions" in rs or "ACCESS_TOKEN_SCOPE_INSUFFICIENT" in rs:
            return "The YouTube permission is missing. Sign out and sign in again, and allow it."
        return "YouTube refused access (403). Sign in again and allow the YouTube permission." + (f" ({msg})" if msg else "")
    if code == 404:
        if "commentNotFound" in rs:
            return "That comment no longer exists."
        return "YouTube can't find that video (private or removed?)."
    if code == 429:
        return "YouTube says too many requests - try again in a few minutes."
    if code >= 500:
        return f"YouTube had a problem on its side ({code}). Try again later."
    if "commentsDisabled" in rs:
        return "Comments are turned off for this video."
    return f"YouTube error {code}" + (f": {msg}" if msg else "")


def _int(v):
    try:
        return int(v)
    except (TypeError, ValueError):
        return None


def _comment(snippet, cid, replies=0):
    sn = snippet or {}
    ch = sn.get("authorChannelId")
    return {"id": cid, "author": sn.get("authorDisplayName", ""), "author_avatar": sn.get("authorProfileImageUrl", ""),
            "author_channel_id": (ch.get("value", "") if isinstance(ch, dict) else "") or "",
            "text": sn.get("textOriginal") or sn.get("textDisplay") or "", "likes": _int(sn.get("likeCount")) or 0,
            "published": sn.get("publishedAt", ""), "reply_count": replies}


class YouTubeData:
    def __init__(self, settings, log, on_signed_in=None):
        self.settings = settings
        self.log = log
        self.open_url = webbrowser.open
        self._auth = GoogleAuth(settings, log, lambda: TOKEN_FILE, SCOPE, "YouTube", "ytdata", "YouTube",
                                lambda: self.account(), error_cls=YTError, on_signed_in=on_signed_in)
        self._lock = threading.Lock()
        self._cache = {}                 # key -> (expires, value)

    # ---- account
    @property
    def error(self):
        return self._auth.error

    def is_configured(self):
        return self._auth.is_configured()

    def is_signed_in(self):
        return self._auth.is_signed_in()

    def account(self):
        return {"signed_in": self.is_signed_in(), "configured": self.is_configured(), "error": self.error}

    def sign_in(self):
        """Opens Google's consent page in the browser. -> {"url"} or {"error"}; the answer arrives by itself
        (on_signed_in(account) is called when it's done)."""
        r = self._auth.begin_sign_in()
        if r.get("url"):
            try:
                self.open_url(r["url"])
            except Exception:
                pass
        return r

    def sign_out(self):
        r = self._auth.sign_out()
        with self._lock:
            self._cache.clear()
        return r

    # ---- plumbing
    def _cached(self, key):
        with self._lock:
            hit = self._cache.get(key)
            if hit and hit[0] > time.time():
                return hit[1]
            self._cache.pop(key, None)
        return None

    def _store(self, key, value, ttl):
        with self._lock:
            self._cache[key] = (time.time() + ttl, value)
            if len(self._cache) > 300:
                now = time.time()
                for k in [k for k, v in self._cache.items() if v[0] <= now]:
                    del self._cache[k]
        return value

    def _forget(self, *prefixes):
        with self._lock:
            for k in [k for k in self._cache if k[0] in prefixes]:
                del self._cache[k]

    def _require(self):
        if not self.is_configured():
            raise YTError("YouTube isn't set up: enter the Client ID and Client secret first (Settings > Backups > Google Drive).")
        if not self.is_signed_in():
            raise YTError("Sign in with Google to use likes and comments (Settings > Accounts > YouTube).")

    def _call(self, method, path, params=None, body=None):
        """-> parsed JSON ({} for an empty answer). Errors become YTError with a plain message."""
        self._require()
        kw = {"params": params} if params else {}
        if body is not None:
            kw["json"] = body
        try:
            r = self._auth.call(method, f"{API}/{path}", **kw)
        except YTError as e:
            self._auth.warn(str(e))
            raise
        if r.status_code not in (200, 201, 204):
            msg = _api_error(r)
            self._auth.warn(f"{path}: {msg}")
            raise YTError(msg)
        if r.status_code == 204:
            return {}
        try:
            j = r.json()
        except Exception:
            j = {}
        return j if isinstance(j, dict) else {}

    @staticmethod
    def _check_id(v, what="video"):
        v = str(v or "").strip()
        if not _ID_RX.match(v):
            raise YTError(f"That isn't a valid {what} id.")
        return v

    @staticmethod
    def _check_text(text):
        t = str(text or "").strip()
        if not t:
            raise YTError("Write something first.")
        if len(t) > MAX_COMMENT:
            raise YTError(f"That's too long (YouTube allows {MAX_COMMENT} characters).")
        return t

    # ---- video
    def video(self, video_id):
        """-> {id, title, description, published, views, likes, comments, channel, channel_id, thumbnail, rating}
        (rating "like" / "none" when signed in). 10 minutes cached."""
        vid = self._check_id(video_id)
        hit = self._cached(("video", vid))
        if hit is not None:
            return dict(hit)
        j = self._call("GET", "videos", {"part": "snippet,statistics", "id": vid})
        items = j.get("items") or []
        if not items:
            raise YTError("YouTube can't find that video (private or removed?).")
        sn, st = items[0].get("snippet") or {}, items[0].get("statistics") or {}
        thumbs = sn.get("thumbnails") or {}
        thumb = (thumbs.get("high") or thumbs.get("medium") or thumbs.get("default") or {}).get("url", "")
        out = {"id": vid, "title": sn.get("title", ""), "description": sn.get("description", ""),
               "published": sn.get("publishedAt", ""), "views": _int(st.get("viewCount")),
               "likes": _int(st.get("likeCount")), "comments": _int(st.get("commentCount")),
               "channel": sn.get("channelTitle", ""), "channel_id": sn.get("channelId", ""), "thumbnail": thumb,
               "rating": "none"}
        try:                                    # your rating: a failure here mustn't lose the video's details
            g = self._call("GET", "videos/getRating", {"id": vid})
        except YTError:
            g = {}
            self._store(("video", vid), out, 60)    # rating unknown: ask again soon
            return dict(out)
        for it in g.get("items") or []:
            if it.get("videoId") == vid or len(g["items"]) == 1:
                out["rating"] = "like" if it.get("rating") == "like" else "none"
        self._store(("video", vid), out, VIDEO_TTL)
        return dict(out)

    def rate(self, video_id, rating):
        """rating "like" or "none" (removes the like). -> the new rating."""
        vid = self._check_id(video_id)
        if rating not in ("like", "none"):
            raise YTError("Rating must be 'like' or 'none'.")
        self._call("POST", "videos/rate", {"id": vid, "rating": rating})
        self._forget("video")
        return rating

    # ---- comments
    def comments(self, video_id, order="relevance", page_token=None):
        """-> {items: [{id, author, author_avatar, author_channel_id, text, likes, published, reply_count}], next}"""
        vid = self._check_id(video_id)
        order = "time" if order == "time" else "relevance"
        key = ("comments", vid, order, page_token or "")
        hit = self._cached(key)
        if hit is not None:
            return {"items": [dict(i) for i in hit["items"]], "next": hit["next"]}
        p = {"part": "snippet", "videoId": vid, "order": order, "maxResults": PAGE_SIZE, "textFormat": "plainText"}
        if page_token:
            p["pageToken"] = page_token
        j = self._call("GET", "commentThreads", p)
        items = []
        for t in j.get("items") or []:
            sn = t.get("snippet") or {}
            top = sn.get("topLevelComment") or {}
            items.append(_comment(top.get("snippet"), t.get("id", ""), _int(sn.get("totalReplyCount")) or 0))
        out = {"items": items, "next": j.get("nextPageToken") or None}
        self._store(key, out, COMMENT_TTL)
        return {"items": [dict(i) for i in items], "next": out["next"]}

    def replies(self, comment_id, page_token=None):
        """-> {items: [...as comments, reply_count 0], next}"""
        cid = self._check_id(comment_id, "comment")
        key = ("replies", cid, page_token or "")
        hit = self._cached(key)
        if hit is not None:
            return {"items": [dict(i) for i in hit["items"]], "next": hit["next"]}
        p = {"part": "snippet", "parentId": cid, "maxResults": REPLY_PAGE_SIZE, "textFormat": "plainText"}
        if page_token:
            p["pageToken"] = page_token
        j = self._call("GET", "comments", p)
        items = [_comment(c.get("snippet"), c.get("id", "")) for c in j.get("items") or []]
        out = {"items": items, "next": j.get("nextPageToken") or None}
        self._store(key, out, COMMENT_TTL)
        return {"items": [dict(i) for i in items], "next": out["next"]}

    def comment(self, video_id, text):
        """Post a new top-level comment. -> the comment (same shape as in comments())."""
        vid = self._check_id(video_id)
        t = self._check_text(text)
        j = self._call("POST", "commentThreads", {"part": "snippet"},
                       {"snippet": {"videoId": vid, "topLevelComment": {"snippet": {"textOriginal": t}}}})
        self._forget("comments", "video")
        top = ((j.get("snippet") or {}).get("topLevelComment") or {})
        return _comment(top.get("snippet"), j.get("id", ""))

    def reply(self, comment_id, text):
        """Reply to a top-level comment. -> the reply."""
        cid = self._check_id(comment_id, "comment")
        t = self._check_text(text)
        j = self._call("POST", "comments", {"part": "snippet"}, {"snippet": {"parentId": cid, "textOriginal": t}})
        self._forget("comments", "replies")
        return _comment(j.get("snippet"), j.get("id", ""))

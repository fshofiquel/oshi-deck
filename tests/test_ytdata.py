"""Checks the YouTube Data API part (core/sources/ytdata.py, api/video_yt.py) with everything stubbed.

Run:  python tests/test_ytdata.py      (no Google requests; the token file lives in a scratch folder, never data/)
"""
import json
import os
import shutil
import sys
import tempfile
import threading
import time
import urllib.parse
import urllib.request

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "app"))
from core.sources import ytdata  # noqa: E402
from core.desktop import googleauth  # noqa: E402

ok = True


def check(cond, msg):
    global ok
    print(("ok   " if cond else "FAIL ") + msg)
    ok &= bool(cond)


class Resp:
    def __init__(self, status=200, body=None):
        self.status_code = status
        self._b = body if body is not None else {}
        self.text = json.dumps(self._b)

    def json(self):
        return self._b


def err(status, reason="", message="", details=None):
    e = {"message": message, "errors": [{"reason": reason}] if reason else []}
    if details:
        e["details"] = details
    return Resp(status, {"error": e})


class Net:
    """Stand-in for requests.post / requests.request: records calls, answers like a small fake YouTube."""

    def __init__(self):
        self.calls = []
        self.token_n = 0
        self.fail_401 = 0
        self.override = None          # a Response returned for the next API call
        self.rating = "none"

    def post(self, url, data=None, timeout=None, **kw):
        self.calls.append(("POST", url, data))
        if url == googleauth.REVOKE_URL:
            return Resp(200)
        if data.get("grant_type") == "authorization_code":
            return Resp(200, {"access_token": "AT1", "refresh_token": "RT1", "expires_in": 3600})
        self.token_n += 1
        return Resp(200, {"access_token": f"AT-r{self.token_n}", "expires_in": 3600})

    def api_calls(self):
        return [c for c in self.calls if c[1].startswith(ytdata.API)]

    def request(self, method, url, headers=None, params=None, json=None, data=None, timeout=None):
        self.calls.append((method, url, {"headers": headers, "params": params, "json": json}))
        if self.fail_401:
            self.fail_401 -= 1
            return Resp(401, {"error": {"message": "expired"}})
        if self.override is not None:
            r, self.override = self.override, None
            return r
        path = url[len(ytdata.API) + 1:]
        if method == "GET" and path == "videos":
            return Resp(200, {"items": [{"snippet": {"title": "T", "description": "D", "publishedAt": "2026-01-02T03:04:05Z",
                                                     "channelTitle": "Ch", "channelId": "UC1",
                                                     "thumbnails": {"high": {"url": "http://i/h.jpg"}}},
                                         "statistics": {"viewCount": "1234", "likeCount": "56", "commentCount": "7"}}]})
        if method == "GET" and path == "videos/getRating":
            return Resp(200, {"items": [{"videoId": params["id"], "rating": self.rating}]})
        if method == "POST" and path == "videos/rate":
            self.rating = params["rating"]
            return Resp(204)
        if method == "GET" and path == "commentThreads":
            return Resp(200, {"nextPageToken": "NP", "items": [
                {"id": "th1", "snippet": {"totalReplyCount": 3, "topLevelComment": {"snippet": {
                    "authorDisplayName": "Ann", "authorProfileImageUrl": "http://a/p.jpg", "authorChannelId": {"value": "UCann"},
                    "textOriginal": "<b>hi</b> & bye", "textDisplay": "&lt;b&gt;hi", "likeCount": 9, "publishedAt": "2026-02-01T00:00:00Z"}}}}]})
        if method == "GET" and path == "comments":
            return Resp(200, {"items": [{"id": "th1.r1", "snippet": {"authorDisplayName": "Bob", "textOriginal": "re", "likeCount": 1,
                                                                    "publishedAt": "2026-02-02T00:00:00Z"}}]})
        if method == "POST" and path == "commentThreads":
            sn = json["snippet"]["topLevelComment"]["snippet"]
            return Resp(200, {"id": "new1", "snippet": {"topLevelComment": {"snippet": {"authorDisplayName": "Me", "textOriginal": sn["textOriginal"]}}}})
        if method == "POST" and path == "comments":
            return Resp(200, {"id": "rep1", "snippet": {"authorDisplayName": "Me", "textOriginal": json["snippet"]["textOriginal"]}})
        return Resp(500)


scratch = tempfile.mkdtemp(prefix="ytdata-test-")
real_post, real_request = ytdata.requests.post, ytdata.requests.request
try:
    ytdata.TOKEN_FILE = os.path.join(scratch, "youtube-token.json")
    check(os.path.basename(ytdata.TOKEN_FILE) == "youtube-token.json" and ytdata.SCOPE.endswith("/youtube.force-ssl"), "own token file + force-ssl scope")
    net = Net()
    ytdata.requests.post = net.post
    ytdata.requests.request = net.request
    settings = {"gdrive_client_id": "CID", "gdrive_client_secret": "SEC"}
    logs = []
    yt = ytdata.YouTubeData(settings, lambda *a: logs.append(a))
    yt.open_url = lambda u: opened.append(u)
    opened = []

    # --- not configured / not signed in
    none = ytdata.YouTubeData({}, print)
    check(none.account() == {"signed_in": False, "configured": False, "error": ""}, "account: not configured")
    try:
        none.video("abcdefghijk")
        check(False, "not configured raises")
    except ytdata.YTError as e:
        check("Client ID" in str(e), "not configured -> plain message")
    check("error" in none.sign_in(), "sign_in refuses when not configured")
    try:
        yt.comments("abcdefghijk")
        check(False, "not signed in raises")
    except ytdata.YTError as e:
        check("Sign in" in str(e) and not net.calls, "not signed in -> plain message, no request")
    check(yt.account() == {"signed_in": False, "configured": True, "error": ""}, "account: configured, not signed in")

    # --- sign in through the real loopback listener, exchange stubbed
    done = threading.Event()
    got = []
    yt._auth.on_signed_in = lambda st: (got.append(st), done.set())
    r = yt.sign_in()
    q = urllib.parse.parse_qs(urllib.parse.urlparse(r["url"]).query)
    check(opened == [r["url"]], "sign_in opens the consent page in the browser")
    check(q["scope"] == [ytdata.SCOPE] and q["access_type"] == ["offline"] and q["code_challenge_method"] == ["S256"], "consent url: youtube scope, offline, PKCE")
    page = urllib.request.urlopen(q["redirect_uri"][0] + "/?" + urllib.parse.urlencode({"code": "C", "state": q["state"][0]}), timeout=5).read()
    check(b"Signed in" in page and done.wait(10), "browser answer -> signed in callback")
    check(got[0]["signed_in"] and not got[0]["error"], "callback gets the account status")
    tok = json.load(open(ytdata.TOKEN_FILE, encoding="utf-8"))
    check(tok["refresh_token"] == "RT1" and tok["access_token"] == "AT1", "tokens saved in the youtube token file")
    check(not any("RT1" in str(x) or "AT1" in str(x) for x in logs), "no tokens in the log")

    # --- video: request building, mapping, cache
    net.calls.clear()
    v = yt.video("dQw4w9WgXcQ")
    calls = net.api_calls()
    check([c[1][len(ytdata.API) + 1:] for c in calls] == ["videos", "videos/getRating"], "video: videos.list then getRating")
    check(calls[0][2]["params"] == {"part": "snippet,statistics", "id": "dQw4w9WgXcQ"}, "videos.list params")
    check(calls[0][2]["headers"]["Authorization"] == "Bearer AT1", "bearer token sent")
    check((v["title"], v["views"], v["likes"], v["comments"], v["channel"], v["channel_id"], v["rating"]) == ("T", 1234, 56, 7, "Ch", "UC1", "none")
          and v["thumbnail"] == "http://i/h.jpg" and v["published"].startswith("2026-01-02"), "video fields mapped")
    n = len(net.calls)
    yt.video("dQw4w9WgXcQ")
    check(len(net.calls) == n, "video cached (no new request)")
    yt._cache[("video", "dQw4w9WgXcQ")] = (time.time() - 1, v)
    yt.video("dQw4w9WgXcQ")
    check(len(net.calls) > n, "video cache expires")
    try:
        yt.video("bad id!")
        check(False, "bad id refused")
    except ytdata.YTError:
        check(True, "bad video id refused before any request")

    # --- rate
    net.calls.clear()
    check(yt.rate("dQw4w9WgXcQ", "like") == "like", "rate returns the rating")
    c = net.api_calls()[0]
    check(c[0] == "POST" and c[1].endswith("/videos/rate") and c[2]["params"] == {"id": "dQw4w9WgXcQ", "rating": "like"}, "videos.rate params")
    check(yt.video("dQw4w9WgXcQ")["rating"] == "like", "rating change drops the video cache")
    try:
        yt.rate("dQw4w9WgXcQ", "dislike")
        check(False, "dislike refused")
    except ytdata.YTError:
        check(True, "only like / none accepted")

    # --- comments
    net.calls.clear()
    cm = yt.comments("dQw4w9WgXcQ")
    c = net.api_calls()[0]
    check(c[2]["params"] == {"part": "snippet", "videoId": "dQw4w9WgXcQ", "order": "relevance", "maxResults": 20, "textFormat": "plainText"}, "commentThreads.list params")
    it = cm["items"][0]
    check(cm["next"] == "NP" and it == {"id": "th1", "author": "Ann", "author_avatar": "http://a/p.jpg", "author_channel_id": "UCann",
                                        "text": "<b>hi</b> & bye", "likes": 9, "published": "2026-02-01T00:00:00Z", "reply_count": 3},
          "comment mapped (plain textOriginal, no HTML decoding)")
    n = len(net.calls)
    yt.comments("dQw4w9WgXcQ")
    check(len(net.calls) == n, "comments cached")
    yt.comments("dQw4w9WgXcQ", "time", "NP")
    p = net.api_calls()[-1][2]["params"]
    check(p["order"] == "time" and p["pageToken"] == "NP", "order=time and pageToken passed")
    yt.comments("dQw4w9WgXcQ", "weird")
    check(net.api_calls()[-1][2]["params"]["order"] == "relevance" or len(net.calls) == n + 1, "unknown order falls back to relevance")
    cm["items"][0]["text"] = "changed"
    check(yt.comments("dQw4w9WgXcQ")["items"][0]["text"] == "<b>hi</b> & bye", "cache hands out copies")

    rp = yt.replies("th1")
    p = net.api_calls()[-1][2]["params"]
    check(p["parentId"] == "th1" and p["part"] == "snippet" and p["maxResults"] == 50, "comments.list (replies) params")
    check(rp["items"][0]["author"] == "Bob" and rp["items"][0]["reply_count"] == 0 and rp["next"] is None, "reply mapped")

    # --- posting
    net.calls.clear()
    nc = yt.comment("dQw4w9WgXcQ", "  hello  ")
    c = net.api_calls()[0]
    check(c[0] == "POST" and c[2]["params"] == {"part": "snippet"} and
          c[2]["json"] == {"snippet": {"videoId": "dQw4w9WgXcQ", "topLevelComment": {"snippet": {"textOriginal": "hello"}}}}, "commentThreads.insert body")
    check(nc["id"] == "new1" and nc["text"] == "hello" and nc["author"] == "Me", "new comment mapped")
    n = len(net.calls)
    yt.comments("dQw4w9WgXcQ")
    check(len(net.calls) == n + 1, "posting a comment drops the comments cache")
    nr = yt.reply("th1", "thanks")
    c = net.api_calls()[-1]
    check(c[1].endswith("/comments") and c[2]["json"] == {"snippet": {"parentId": "th1", "textOriginal": "thanks"}}, "comments.insert body")
    check(nr["id"] == "rep1" and nr["text"] == "thanks", "new reply mapped")
    for bad in ("", "   ", "x" * 10001):
        try:
            yt.comment("dQw4w9WgXcQ", bad)
            check(False, "bad text refused")
        except ytdata.YTError:
            pass
    check(True, "empty / too long comment refused before any request")

    # --- 401 -> refresh -> retry (once)
    yt._forget("comments")
    t0, n = net.token_n, len(net.api_calls())
    net.fail_401 = 1
    yt.comments("dQw4w9WgXcQ")
    check(net.token_n == t0 + 1 and len(net.api_calls()) == n + 2, "401 -> token refreshed once -> retried")
    check(net.api_calls()[-1][2]["headers"]["Authorization"] == f"Bearer AT-r{net.token_n}", "retry uses the new token")
    yt._forget("comments")
    net.fail_401 = 5
    try:
        yt.comments("dQw4w9WgXcQ")
        check(False, "persistent 401 raises")
    except ytdata.YTError as e:
        check("Sign in again" in str(e), "persistent 401 -> sign in again")
    net.fail_401 = 0

    # --- error mapping
    cases = [
        (err(403, "accessNotConfigured", "YouTube Data API v3 has not been used in project 1"), "Turn on 'YouTube Data API v3'"),
        (err(403, "", "disabled", [{"reason": "SERVICE_DISABLED"}]), "Turn on 'YouTube Data API v3'"),
        (err(403, "commentsDisabled", "x"), "Comments are turned off"),
        (err(403, "quotaExceeded", "x"), "daily limit"),
        (err(403, "rateLimitExceeded", "x"), "too many requests"),
        (err(404, "videoNotFound", "x"), "can't find that video"),
        (err(500, "", "boom"), "problem on its side"),
        (err(400, "", "bad thing"), "bad thing"),
    ]
    for resp, want in cases:
        yt._forget("comments")
        net.override = resp
        try:
            yt.comments("dQw4w9WgXcQ")
            check(False, "error raised for " + want)
        except ytdata.YTError as e:
            check(want in str(e), f"error mapped: {want}")
    check("YouTube Data API v3" in ytdata.SETUP_NOTE and "Library" in ytdata.SETUP_NOTE, "setup note names the API to enable")

    def boom(*a, **k):
        raise ytdata.requests.ConnectionError("down")
    ytdata.requests.request = boom
    yt._forget("comments")
    try:
        yt.comments("dQw4w9WgXcQ")
        check(False, "network down raises")
    except ytdata.YTError as e:
        check("internet" in str(e), "network down -> readable message")
    ytdata.requests.request = net.request

    # --- the API mixin returns {ok, ..., message}, never raises
    from api.video_yt import YouTubeApi  # noqa: E402

    class FakeApp:
        pass
    api = YouTubeApi()
    api._app = FakeApp()
    api._app.ytdata = yt
    r = api.yt_account()
    check(r["ok"] and r["signed_in"] and r["configured"] and "YouTube Data API v3" in r["setup"], "yt_account shape")
    r = api.yt_video("dQw4w9WgXcQ")
    check(r["ok"] and r["title"] == "T" and r["rating"] == "like" and r["message"] == "", "yt_video shape")
    r = api.yt_comments("dQw4w9WgXcQ", "time")
    check(r["ok"] and r["items"][0]["author"] == "Ann" and r["next"] == "NP", "yt_comments shape")
    r = api.yt_rate("dQw4w9WgXcQ", "none")
    check(r == {"ok": True, "rating": "none", "message": ""}, "yt_rate shape")
    r = api.yt_comment("dQw4w9WgXcQ", "yo")
    check(r["ok"] and r["comment"]["id"] == "new1" and "ok" not in r["comment"], "yt_comment shape")
    r = api.yt_reply("th1", "yo")
    check(r["ok"] and r["comment"]["id"] == "rep1", "yt_reply shape")
    r = api.yt_replies("th1")
    check(r["ok"] and r["items"][0]["author"] == "Bob", "yt_replies shape")
    net.override = err(403, "commentsDisabled")
    yt._forget("comments")
    r = api.yt_comments("dQw4w9WgXcQ")
    check(not r["ok"] and "turned off" in r["message"], "api error -> {ok: False, message}")
    check(not api.yt_video("???")["ok"], "api bad id -> not ok")

    # --- sign out
    r = yt.sign_out()
    check(r["ok"] and not os.path.exists(ytdata.TOKEN_FILE) and not yt.is_signed_in(), "sign_out deletes the token file")
    check(any(c[0] == "POST" and c[1] == googleauth.REVOKE_URL for c in net.calls), "token revoked")
    try:
        yt.video("dQw4w9WgXcQ")
        check(False, "after sign-out refused")
    except ytdata.YTError:
        check(True, "calls after sign-out refused (cache cleared too)")
finally:
    ytdata.requests.post, ytdata.requests.request = real_post, real_request
    shutil.rmtree(scratch, ignore_errors=True)

print("\nALL OK" if ok else "\nSOME CHECKS FAILED")
sys.exit(0 if ok else 1)

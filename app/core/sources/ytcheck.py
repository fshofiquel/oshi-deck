"""Lightweight YouTube live checks, modelled on Livestream Monitor.

Discovery:  each channel's public RSS feed (youtube.com/feeds/videos.xml, ~4 KB, made for polling)
            lists its latest uploads, including scheduled/live streams and premieres.
Status:     with a YouTube Data API key (recommended, same approach as Livestream Monitor):
              videos.list, 50 videos per request (1 quota unit each)
            without a key:
              the InnerTube "player" call (~17 KB) per candidate video, plus "updated_metadata"
              (~6 KB) for the viewer count of streams that are live.
No account cookies are ever sent from here.
"""
import re
import threading
from datetime import datetime
from html import unescape

import requests

ORIGIN = "https://www.youtube.com"
CLIENT_VERSION = "2.20251120.01.00"
UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) "
      "Chrome/131.0.0.0 Safari/537.36")
API_VIDEOS = "https://www.googleapis.com/youtube/v3/videos"
API_FIELDS = ("items(id,snippet(channelId,channelTitle,title,liveBroadcastContent),"
              "contentDetails(duration),liveStreamingDetails(actualStartTime,actualEndTime,"
              "scheduledStartTime,concurrentViewers))")

_local = threading.local()
_RE_ENTRY = re.compile(r"<entry>(.*?)</entry>", re.S)
_RE_FIELD = {
    "video_id": re.compile(r"<yt:videoId>([^<]+)</yt:videoId>"),
    "title": re.compile(r"<title>([^<]*)</title>"),
    "published": re.compile(r"<published>([^<]+)</published>"),
}
_RE_FEED_AUTHOR = re.compile(r"<author>\s*<name>([^<]*)</name>")


class ApiKeyError(Exception):
    pass


def _session():
    s = getattr(_local, "s", None)
    if s is None:
        s = requests.Session()
        s.headers.update({"User-Agent": UA, "Accept-Language": "en-US,en;q=0.9", "Accept-Encoding": "gzip, deflate"})
        s.cookies.set("CONSENT", "YES+1", domain=".youtube.com")
        s.cookies.set("SOCS", "CAI", domain=".youtube.com")
        _local.s = s
    return s


def _iso(s):
    if not s:
        return None
    try:
        return int(datetime.fromisoformat(s.replace("Z", "+00:00")).timestamp())
    except ValueError:
        return None


# ------------------------------------------------------------------ discovery
def rss(channel_id):
    """-> (channel_name, [{video_id, title, published}])  newest first, ~15 entries"""
    r = _session().get(f"{ORIGIN}/feeds/videos.xml", params={"channel_id": channel_id}, timeout=15)
    if r.status_code == 404:
        return None, []
    r.raise_for_status()
    x = r.text
    m = _RE_FEED_AUTHOR.search(x)
    entries = []
    for e in _RE_ENTRY.findall(x):
        d = {k: (rx.search(e).group(1) if rx.search(e) else "") for k, rx in _RE_FIELD.items()}
        if d["video_id"]:
            entries.append({"video_id": d["video_id"], "title": unescape(d["title"]),
                            "published": _iso(d["published"])})
    return (unescape(m.group(1)) if m else None), entries


# ---------------------------------------------------------- status (API key)
def _duration_seconds(iso):
    m = re.fullmatch(r"P(?:(\d+)D)?(?:T(?:(\d+)H)?(?:(\d+)M)?(?:(\d+)S)?)?", iso or "")
    if not m:
        return 0
    d, h, mi, s = (int(x or 0) for x in m.groups())
    return d * 86400 + h * 3600 + mi * 60 + s


def api_status(video_ids, key, on_chunk=None):
    """Official YouTube Data API. -> {video_id: status dict}; 1 quota unit per 50 videos.
    on_chunk(n): called after each request with the number of videos it covered (progress)."""
    out = {}
    ids = list(dict.fromkeys(video_ids))
    for n in range(0, len(ids), 50):
        chunk = ids[n:n + 50]
        r = _session().get(API_VIDEOS, params={"part": "snippet,contentDetails,liveStreamingDetails",
                                               "fields": API_FIELDS, "id": ",".join(chunk), "key": key},
                           timeout=20)
        if r.status_code in (400, 403):
            try:
                reason = r.json()["error"]["errors"][0].get("reason", "")
                msg = r.json()["error"].get("message", "")
            except Exception:
                reason, msg = "", r.text[:200]
            raise ApiKeyError(f"YouTube API: {reason or r.status_code} {msg}".strip())
        r.raise_for_status()
        if on_chunk:
            on_chunk(len(chunk))
        for it in r.json().get("items", []):
            sn = it.get("snippet") or {}
            ls = it.get("liveStreamingDetails") or {}
            lbc = sn.get("liveBroadcastContent")
            status = "live" if lbc == "live" else "upcoming" if lbc == "upcoming" else "none"
            out[it["id"]] = {
                "status": status,
                "title": sn.get("title") or "",
                "channel": sn.get("channelTitle") or "",
                "channel_id": sn.get("channelId") or "",
                "viewers": int(ls["concurrentViewers"]) if ls.get("concurrentViewers") else None,
                "started_at": _iso(ls.get("actualStartTime")),
                "scheduled_at": _iso(ls.get("scheduledStartTime")),
                # premieres are uploaded videos: they have a real duration, live streams have P0D
                "premiere": bool(ls) and _duration_seconds((it.get("contentDetails") or {}).get("duration")) > 0,
                "is_broadcast": bool(ls),
            }
        for vid in chunk:
            out.setdefault(vid, {"status": "none", "gone": True})
    return out


def test_api_key(key):
    api_status(["jNQXAC9IVRw"], key)   # "Me at the zoo"
    return True


# ------------------------------------------------------------ status (no key)
def _innertube(endpoint, video_id):
    r = _session().post(f"{ORIGIN}/youtubei/v1/{endpoint}?prettyPrint=false",
                        json={"context": {"client": {"clientName": "WEB", "clientVersion": CLIENT_VERSION,
                                                     "hl": "en", "gl": "US"}}, "videoId": video_id},
                        headers={"X-YouTube-Client-Name": "1", "X-YouTube-Client-Version": CLIENT_VERSION,
                                 "Origin": ORIGIN}, timeout=15)
    r.raise_for_status()
    return r.json()


def player_status(video_id):
    p = _innertube("player", video_id)
    vd = p.get("videoDetails") or {}
    ps = (p.get("playabilityStatus") or {}).get("status")
    mf = (p.get("microformat") or {}).get("playerMicroformatRenderer") or {}
    lbd = mf.get("liveBroadcastDetails") or {}
    if not vd or (ps in ("LOGIN_REQUIRED", "UNPLAYABLE", "ERROR") and not vd.get("isLive") and not vd.get("isUpcoming")
                  and not lbd.get("isLiveNow")):
        # bot check ("Sign in to confirm you're not a bot"), members-only, removed...: inconclusive
        return {"status": "none", "unknown": True, "blocked": ps in ("LOGIN_REQUIRED", "UNPLAYABLE")}
    status = "live" if (vd.get("isLive") or lbd.get("isLiveNow")) else "upcoming" if vd.get("isUpcoming") else "none"
    sched = None
    try:
        sched = int(p["playabilityStatus"]["liveStreamability"]["liveStreamabilityRenderer"]
                    ["offlineSlate"]["liveStreamOfflineSlateRenderer"]["scheduledStartTime"])
    except (KeyError, TypeError, ValueError):
        sched = _iso(lbd.get("startTimestamp")) if status == "upcoming" else None
    return {
        "status": status,
        "title": vd.get("title") or "",
        "channel": vd.get("author") or "",
        "channel_id": vd.get("channelId") or "",
        "viewers": None,
        "started_at": _iso(lbd.get("startTimestamp")) if status == "live" else None,
        "scheduled_at": sched if status == "upcoming" else None,
        "premiere": status != "none" and int(vd.get("lengthSeconds") or 0) > 0,
        "is_broadcast": bool(lbd) or status != "none",
    }


def viewership(video_id):
    """Small call (~6 KB) that keeps working when the player call is bot-checked.
    -> ("live" | "upcoming" | "none" | None, viewers)"""
    j = _innertube("updated_metadata", video_id)
    for a in j.get("actions") or []:
        vc = (((a.get("updateViewershipAction") or {}).get("viewCount") or {})
              .get("videoViewCountRenderer") or {})
        text = (vc.get("viewCount") or {}).get("simpleText") or "".join(
            r.get("text", "") for r in (vc.get("viewCount") or {}).get("runs") or [])
        m = re.search(r"([\d,]+)", text or "")
        n = int(m.group(1).replace(",", "")) if m else None
        low = (text or "").lower()
        if vc.get("isLive") or "watching" in low:
            return "live", n
        if "waiting" in low:
            return "upcoming", None
        return "none", None
    return None, None


def live_viewers(video_id):
    return viewership(video_id)[1]



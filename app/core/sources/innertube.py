"""Minimal YouTube InnerTube (youtube.com's own web API) client.

Used for the frontend pages: Browse (Live hub, Gaming), channel pages, and - when signed in -
Home, Subscriptions and History (including watch progress). Signed-in requests use the standard
SAPISIDHASH authorization derived from the account cookies.
"""
import hashlib
import http.cookiejar
import os
import re
import threading
import time

import requests

ORIGIN = "https://www.youtube.com"
CLIENT_VERSION = "2.20251120.01.00"
UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) "
      "Chrome/131.0.0.0 Safari/537.36")

LIVE_HUB = "UC4R8DWoMoI7CAwX8_LjQHig"
GAMING_HUB = "UCOpNcN46UbXVtpKMrmU4Abg"
TAB_PARAMS = {
    "videos": "EgZ2aWRlb3PyBgQKAjoA",
    "streams": "EgdzdHJlYW1z8gYECgJ6AA==",
    "live": "EgRsaXZl",
}

_RE_DURATION = re.compile(r"^\d{1,2}(:\d{2}){1,2}$")


# ----------------------------------------------------------------- helpers
def _text(o):
    if not o:
        return ""
    if isinstance(o, str):
        return o
    if "simpleText" in o:
        return o["simpleText"]
    if "runs" in o:
        return "".join(r.get("text", "") for r in o["runs"])
    if "content" in o:
        return o["content"]
    return ""


def _find_all(o, key, out=None, limit=10000):
    if out is None:
        out = []
    if len(out) >= limit:
        return out
    if isinstance(o, dict):
        for k, v in o.items():
            if k == key:
                out.append(v)
            _find_all(v, key, out, limit)
    elif isinstance(o, list):
        for v in o:
            _find_all(v, key, out, limit)
    return out


def _first(o, key):
    r = _find_all(o, key, limit=1)
    return r[0] if r else None


def _fix(u):
    return ("https:" + u) if u and u.startswith("//") else (u or "")


def _best_thumb(thumbs):
    if not thumbs:
        return ""
    t = sorted(thumbs, key=lambda x: x.get("width") or 0)
    pick = next((x for x in t if (x.get("width") or 0) >= 320), t[-1])
    return _fix(pick.get("url"))


def parse_count(text):
    """'2,270,541 watching' -> 2270541, '2.2M watching' -> 2200000, '423K' -> 423000"""
    if not text:
        return None
    m = re.search(r"([\d.,]+)\s*([KMB]?)", text.replace(" ", " "))
    if not m:
        return None
    num = m.group(1).replace(",", "")
    try:
        val = float(num)
    except ValueError:
        return None
    val *= {"K": 1e3, "M": 1e6, "B": 1e9}.get(m.group(2), 1)
    return int(val)


def _channel_from(o):
    """First UC... browse endpoint inside o -> (channel_id, handle_url)"""
    for be in _find_all(o, "browseEndpoint"):
        bid = be.get("browseId") or ""
        if bid.startswith("UC"):
            return bid, be.get("canonicalBaseUrl") or ""
    return "", ""


# ------------------------------------------------------------------ parsers
def parse_video_renderer(v):
    vid = v.get("videoId")
    if not vid:
        return None
    overlays = v.get("thumbnailOverlays") or []
    styles = [o.get("thumbnailOverlayTimeStatusRenderer", {}).get("style") for o in overlays]
    badges = " ".join(_text(b.get("metadataBadgeRenderer", {}).get("label")) for b in v.get("badges") or [])
    upcoming = v.get("upcomingEventData")
    if upcoming:
        status = "upcoming"
    elif "LIVE" in styles or "LIVE" in badges.upper() or "watching" in _text(v.get("viewCountText")):
        status = "live"
    else:
        status = "video"
    progress = None
    for o in overlays:
        r = o.get("thumbnailOverlayResumePlaybackRenderer")
        if r:
            progress = r.get("percentDurationWatched")
    owner = v.get("ownerText") or v.get("longBylineText") or v.get("shortBylineText") or {}
    cid, handle = _channel_from(owner)
    avatar = _first(v.get("channelThumbnailSupportedRenderers") or v.get("channelThumbnail") or {}, "thumbnails")
    duration = _text(v.get("lengthText"))
    if not duration:
        for o in overlays:
            t = o.get("thumbnailOverlayTimeStatusRenderer")
            if t and t.get("style") == "DEFAULT":
                duration = _text(t.get("text"))
    vc = _text(v.get("viewCountText"))
    return {
        "type": "video", "video_id": vid, "status": status,
        "title": _text(v.get("title")), "channel": _text(owner), "channel_id": cid,
        "handle": handle.lstrip("/") if handle.startswith("/@") else "",
        "avatar": _best_thumb(avatar) if avatar else "",
        "thumbnail": f"https://i.ytimg.com/vi/{vid}/{'mqdefault_live' if status == 'live' else 'mqdefault'}.jpg",
        "viewers": parse_count(vc) if status == "live" else None,
        "views_text": vc, "published_text": _text(v.get("publishedTimeText")),
        "duration_text": duration, "progress": progress,
        "scheduled_at": int(upcoming["startTime"]) if upcoming and upcoming.get("startTime") else None,
        "description": _text(v.get("descriptionSnippet")),
        "members_only": "Members only" in badges,
    }


def parse_lockup(lk):
    if lk.get("contentType") not in (None, "LOCKUP_CONTENT_TYPE_VIDEO"):
        return None
    vid = lk.get("contentId")
    if not vid:
        return None
    meta = lk.get("metadata", {}).get("lockupMetadataViewModel", {})
    title = _text(meta.get("title"))
    badge_texts = [b.get("text") or "" for b in _find_all(lk.get("contentImage", {}), "thumbnailBadgeViewModel")]
    badge_styles = [b.get("badgeStyle") or "" for b in _find_all(lk.get("contentImage", {}), "thumbnailBadgeViewModel")]
    joined = " ".join(badge_texts).upper()
    if "LIVE" in joined or any("LIVE" in s for s in badge_styles):
        status = "live"
    elif "UPCOMING" in joined or "PREMIERE" in joined:
        status = "upcoming"
    else:
        status = "video"
    duration = next((t for t in badge_texts if _RE_DURATION.match(t or "")), "")
    rows = []
    for row in _find_all(meta.get("metadata", {}), "metadataRows")[:1]:
        for r in row:
            rows.append([p.get("text", {}).get("content", "") if isinstance(p.get("text"), dict) else _text(p.get("text"))
                         for p in r.get("metadataParts") or []])
    flat = [p for r in rows for p in r if p]
    channel = ""
    cid, handle = _channel_from(meta)
    if cid and rows and len(rows) > 1 and rows[0]:
        channel = rows[0][0]
    views = next((p for p in flat if "view" in p.lower() or "watching" in p.lower()), "")
    published = next((p for p in flat if "ago" in p.lower() or "streamed" in p.lower() or "scheduled" in p.lower()
                      or "premieres" in p.lower()), "")
    progress = None
    pb = _first(lk.get("contentImage", {}), "thumbnailOverlayProgressBarViewModel")
    if pb:
        progress = pb.get("startPercent")
    avatar = ""
    img = _first(meta.get("image", {}), "sources")
    if img:
        avatar = _best_thumb(img)
    members = any("member" in (t or "").lower() for t in badge_texts) or any("Members only" in p for p in flat)
    return {
        "type": "video", "video_id": vid, "status": status, "title": title,
        "channel": channel, "channel_id": cid, "handle": handle.lstrip("/") if handle.startswith("/@") else "",
        "avatar": avatar,
        "thumbnail": f"https://i.ytimg.com/vi/{vid}/{'mqdefault_live' if status == 'live' else 'mqdefault'}.jpg",
        "viewers": parse_count(views) if status == "live" else None,
        "views_text": views, "published_text": published, "duration_text": duration,
        "progress": progress, "scheduled_at": None, "description": "", "members_only": members,
    }


def parse_game(g):
    d = g.get("game", {}).get("gameDetailsRenderer") or g.get("gameDetailsRenderer") or {}
    be = (d.get("endpoint") or {}).get("browseEndpoint") or {}
    if not be.get("browseId"):
        return None
    return {
        "type": "game", "id": be["browseId"], "title": _text(d.get("title")),
        "box_art": _best_thumb((d.get("boxArt") or {}).get("thumbnails")),
        "viewers": parse_count(_text(d.get("liveViewersText"))), "viewers_text": _text(d.get("liveViewersText")),
    }


def parse_channel_renderer(c):
    cid = c.get("channelId")
    if not cid:
        return None
    return {"type": "channel", "provider": "youtube", "id": cid, "name": _text(c.get("title")),
            "avatar": _best_thumb((c.get("thumbnail") or {}).get("thumbnails")),
            "handle": _text(c.get("subscriberCountText")) if _text(c.get("subscriberCountText")).startswith("@") else "",
            "description": _text(c.get("descriptionSnippet"))}


def parse_items(root):
    """All video items in document order (dedup by id)."""
    out, seen = [], set()

    def add(item):
        if item and item.get("video_id") not in seen:
            seen.add(item["video_id"])
            out.append(item)

    def walk(o):
        if isinstance(o, dict):
            for k, v in o.items():
                if k in ("videoRenderer", "gridVideoRenderer", "compactVideoRenderer"):
                    add(parse_video_renderer(v))
                elif k == "lockupViewModel":
                    add(parse_lockup(v))
                elif k in ("reelShelfRenderer", "shortsLockupViewModel", "richShelfRenderer") and o is not root:
                    if k == "richShelfRenderer":
                        walk(v)
                    # Shorts shelves: skipped
                else:
                    walk(v)
        elif isinstance(o, list):
            for v in o:
                walk(v)
    walk(root)
    return out


def continuation_token(root):
    for c in _find_all(root, "continuationCommand"):
        if c.get("token"):
            return c["token"]
    for c in _find_all(root, "nextContinuationData"):
        if c.get("continuation"):
            return c["continuation"]
    return None


# ------------------------------------------------------------------- client
class InnerTube:
    def __init__(self, cookies_getter=lambda: ""):
        self._cookies_getter = cookies_getter
        self._local = threading.local()
        self._jar_mtime = None
        self._jar = None
        self._jar_lock = threading.Lock()

    def _session(self):
        s = getattr(self._local, "s", None)
        if s is None:
            s = requests.Session()
            s.headers.update({"User-Agent": UA, "Accept-Language": "en-US,en;q=0.9",
                              "Origin": ORIGIN, "X-Origin": ORIGIN, "Referer": ORIGIN + "/",
                              "X-YouTube-Client-Name": "1", "X-YouTube-Client-Version": CLIENT_VERSION})
            self._local.s = s
        return s

    def _cookies(self):
        path = self._cookies_getter()
        if not path or not os.path.isfile(path):
            return None
        with self._jar_lock:
            mt = os.path.getmtime(path)
            if self._jar is None or self._jar_mtime != (path, mt):
                jar = http.cookiejar.MozillaCookieJar()
                try:
                    jar.load(path, ignore_discard=True, ignore_expires=True)
                except Exception:
                    return None
                self._jar, self._jar_mtime = jar, (path, mt)
            return self._jar

    def signed_in_cookies(self):
        jar = self._cookies()
        if not jar:
            return None
        names = {c.name for c in jar if c.domain.endswith("youtube.com")}
        return jar if ("SAPISID" in names or "__Secure-3PAPISID" in names) else None

    def _auth_headers(self, jar):
        sapisid = None
        for c in jar:
            if c.domain.endswith("youtube.com") and c.name in ("SAPISID", "__Secure-3PAPISID"):
                sapisid = c.value
                if c.name == "SAPISID":
                    break
        if not sapisid:
            return {}
        ts = str(int(time.time()))
        h = hashlib.sha1(f"{ts} {sapisid} {ORIGIN}".encode()).hexdigest()
        return {"Authorization": f"SAPISIDHASH {ts}_{h}", "X-Goog-AuthUser": "0"}

    def call(self, endpoint, body, auth=True):
        jar = self.signed_in_cookies() if auth else None
        headers = self._auth_headers(jar) if jar else {}
        # utcOffsetMinutes: YouTube formats "Scheduled for ..." times in this timezone (default: US Pacific)
        offset = -(time.altzone if time.localtime().tm_isdst > 0 else time.timezone) // 60
        payload = {"context": {"client": {"clientName": "WEB", "clientVersion": CLIENT_VERSION,
                                          "hl": "en", "gl": "US", "utcOffsetMinutes": offset}}}
        payload.update(body)
        r = self._session().post(f"{ORIGIN}/youtubei/v1/{endpoint}?prettyPrint=false", json=payload,
                                 headers=headers, cookies=jar, timeout=20)
        r.raise_for_status()
        return r.json()

    def browse(self, browse_id=None, params=None, continuation=None, auth=True):
        body = {"continuation": continuation} if continuation else {"browseId": browse_id}
        if params and not continuation:
            body["params"] = params
        return self.call("browse", body, auth=auth)

    # ------------------------------------------------------------- pages
    def account(self):
        """-> {name, handle, avatar} or None when not signed in"""
        if not self.signed_in_cookies():
            return None
        j = self.call("account/account_menu", {})
        h = _first(j, "activeAccountHeaderRenderer")
        if not h:
            return None
        return {"name": _text(h.get("accountName")), "handle": _text(h.get("channelHandle")),
                "avatar": _best_thumb((h.get("accountPhoto") or {}).get("thumbnails"))}

    def live_hub(self):
        j = self.browse(LIVE_HUB, auth=False)
        sections = []
        for sh in _find_all(j, "richShelfRenderer"):
            items = parse_items({"x": sh.get("contents")})
            if items:
                sections.append({"title": _text(sh.get("title")), "items": items})
        return sections

    def games(self):
        j = self.browse(GAMING_HUB, auth=False)
        out, seen = [], set()
        for g in _find_all(j, "gameCardRenderer"):
            p = parse_game(g)
            if p and p["id"] not in seen:
                seen.add(p["id"])
                out.append(p)
        out.sort(key=lambda g: -(g["viewers"] or 0))
        return out

    def game_streams(self, game_id):
        j = self.browse(game_id, TAB_PARAMS["live"], auth=False)
        title = _text(_first(j, "title")) if isinstance(_first(j, "title"), dict) else ""
        hdr = _first(j, "pageHeaderViewModel") or _first(j, "interactiveTabbedHeaderRenderer") or {}
        title = _text(hdr.get("title")) or title
        if isinstance(hdr.get("title"), dict) and "dynamicTextViewModel" in hdr.get("title", {}):
            title = _text(hdr["title"]["dynamicTextViewModel"].get("text"))
        items = [i for i in parse_items(j) if i["status"] == "live"]
        return {"title": title, "items": items, "continuation": continuation_token(j)}

    def channel(self, cid, tab="streams", continuation=None):
        j = self.browse(cid, TAB_PARAMS.get(tab), continuation=continuation)
        info = {}
        if not continuation:
            hdr = _first(j, "pageHeaderViewModel") or {}
            md = (j.get("metadata") or {}).get("channelMetadataRenderer") or {}
            rows = []
            for parts in _find_all(hdr.get("metadata", {}), "metadataParts"):
                for p in parts if isinstance(parts, list) else [parts]:
                    rows.append(_text(p.get("text")) if isinstance(p, dict) else "")
            avatar = _first(hdr.get("image", {}), "sources")
            banner = _first(hdr.get("banner", {}), "sources")
            info = {
                "id": md.get("externalId") or cid, "name": md.get("title") or _text(_first(hdr, "title")),
                "description": md.get("description") or "", "avatar": _best_thumb(avatar) if avatar else _best_thumb((md.get("avatar") or {}).get("thumbnails")),
                "banner": _best_thumb(banner) if banner else "",
                "handle": next((r for r in rows if r.startswith("@")), ""),
                "subscribers": next((r for r in rows if "subscriber" in r), ""),
                "videos_count": next((r for r in rows if "video" in r), ""),
            }
        items = parse_items(j)
        for i in items:
            i["channel"] = i["channel"] or info.get("name", "")
            i["channel_id"] = i["channel_id"] or cid
            i["avatar"] = i["avatar"] or info.get("avatar", "")
        return {"info": info, "items": items, "continuation": continuation_token(j)}

    def video_description(self, video_id):
        """The full description of a video / stream (the hover card shows its first lines)."""
        j = self.call("player", {"videoId": video_id}, auth=False)
        return ((j or {}).get("videoDetails") or {}).get("shortDescription") or ""

    def search_page(self, query, sp=None, continuation=None):
        body = {"continuation": continuation} if continuation else {"query": query}
        if sp and not continuation:
            body["params"] = sp
        j = self.call("search", body)
        channels = [x for x in (parse_channel_renderer(c) for c in _find_all(j, "channelRenderer")) if x]
        return {"items": parse_items(j), "channels": channels, "continuation": continuation_token(j)}

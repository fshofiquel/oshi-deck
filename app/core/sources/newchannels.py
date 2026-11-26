"""New channels of followed talents: a YouTuber who added a Twitch channel (or the other way round)
that you don't follow yet - plus the talent's X (Twitter) handle for a later tweet feed.

Per talent (= VTuber wiki page that vtwiki.py matched to a followed channel) the links come from
* the wiki infobox fields `channel` and `social_media` (section 0 of the page, 1 request), and
* the official-site links of the talent's profile (profiles.json "links"; read live, no request).
Links are normalised to "youtube:@handle" / "youtube:UC..." / "twitch:login" ("x:handle" is only kept
as the X handle). A link that matches none of your follows is a candidate - unless you dismissed it.

data/newchannels.json:
    {"talents": {page: {"fetched": t, "links": ["youtube:@x", ...], "x": handle|None}},
     "dismissed": ["youtube:@foo", ...], "notified": [keys already announced]}
One talent is checked every ~8 s; each is re-checked weekly (also after misses / no links).
"""
import os
import re
import time
from urllib.parse import unquote

import requests

from core.common.job import LookupJob
from core.desktop.settings import DATA_DIR
from core.sources.vtwiki import API as WIKI_API, _field, _strip_markup

CACHE_FILE = os.path.join(DATA_DIR, "newchannels.json")
TTL = 7 * 86400
SPACING = 8.0

_URL = re.compile(r"(?:https?://)?(?:[\w-]+\.)*(?:youtube\.com|youtu\.be|twitch\.tv|x\.com|twitter\.com|kick\.com|twitcasting\.tv|bilibili\.com|nicovideo\.jp|openrec\.tv|showroom-live\.com|sooplive\.co\.kr|sooplive\.com|afreecatv\.com)/[^\s\]\[|<>()\"'{}]*",
                  re.I)
_YT_ID = re.compile(r"UC[\w-]{20,24}$")
_TW_RESERVED = {"videos", "directory", "downloads", "jobs", "turbo", "settings", "p", "store", "about",
                "login", "signup", "user", "popout", "embed", "clips", "friends", "subscriptions"}
_X_RESERVED = {"intent", "share", "i", "home", "hashtag", "search", "explore", "settings", "login",
               "tos", "privacy", "messages", "notifications", "compose", "status"}
# the other streaming platforms: accounts only, no pages of the site itself
_KICK_RESERVED = {"categories", "category", "browse", "video", "videos", "clips", "clip", "search", "dashboard",
                  "following", "terms-of-service", "privacy-policy", "community-guidelines", "about", "settings",
                  "login", "signup", "support", "api", "kick", "emotes", "home", "subscriptions", "stream"}
_TC_RESERVED = {"search", "tag", "hashtag", "index.php", "about", "login", "signup", "ranking", "rankings",
                "explore", "privacy", "terms", "support", "movie", "tos", "app", "rss", "notice", "category",
                "livecategory", "livesearch", "cast", "faq"}
_SOOP_RESERVED = {"directory", "live", "search", "about", "main", "login", "signup", "station", "player", "vod",
                  "my", "category", "ranking", "event", "notice", "help", "app"}
_SHOWROOM_RESERVED = {"r", "room", "onlive", "event", "timetable", "search", "ranking", "follow", "premium_live",
                      "login", "about", "terms", "help", "campaign", "academy", "lounge", "notice", "payment",
                      "user", "s", "organizer_event", "genre", "api", "idol", "official", "sns", "profile",
                      "gift", "avatar", "program", "news", "app", "support"}
_OTHER_PIDS = ("twitcasting", "bilibili", "kick", "soop", "openrec", "showroom", "niconico")
# company / group channels that talent pages link to - never "a talent's own channel"
# company X accounts that pages list next to the talent's own
_ORG_X = {"hololivetv", "hololive_en", "hololive_id", "holostarstv", "holostars_en", "nijisanji_app", "nijisanji_en",
          "nijisanjien", "vshojo", "phaseconnect", "idolcorp_", "prism_project_", "dotlive_official", "voms_project"}
_ORG_HANDLES = {"hololive", "hololiveen", "hololiveindonesia", "hololivejp", "hololive_en", "holostars",
                "nijisanji", "nijisanjien", "nijisanjiofficial", "vshojo", "kamitsubaki", "kamitsubakistudio",
                "holoen", "hololivecreators"}


def normalise(url):
    """A link -> (provider, kind, value) or None. provider youtube (kind "id" | "handle"), twitch
    ("login") or x ("handle"); handles / logins are lower-case without "@". Custom URLs (/c/, /user/),
    videos, playlists and other sites give None."""
    if not isinstance(url, str):
        return None
    u = unquote(url.strip())
    m = re.match(r"(?:https?:)?(?://)?((?:[\w-]+\.)+[a-z]{2,})(/[^?#]*)?", u, re.I)
    if not m:
        return None
    host, path = m.group(1).lower(), m.group(2) or ""
    host = re.sub(r"^(?:www|m|mobile|music|gaming|web)\.", "", host)
    parts = [p for p in path.split("/") if p]
    if not parts:
        return None
    first = parts[0]
    if host == "youtube.com":
        if first.startswith("@") and len(first) > 1:
            return ("youtube", "handle", first[1:].lower())
        if first == "channel" and len(parts) > 1 and _YT_ID.match(parts[1]):
            return ("youtube", "id", parts[1])
        return None
    if host == "twitch.tv":
        if re.fullmatch(r"\w{2,25}", first) and first.lower() not in _TW_RESERVED:
            return ("twitch", "login", first.lower())
        return None
    if host in ("x.com", "twitter.com"):
        if re.fullmatch(r"\w{1,15}", first) and first.lower() not in _X_RESERVED:
            return ("x", "handle", first.lower())
        return None
    return _normalise_other(host, parts)


def _normalise_other(host, parts):
    """Accounts on the other streaming platforms: (platform id, "account", id); bilibili keeps
    "uid" / "room"; niconico ids are "user/<n>" or "ch/<name>". A single broadcast / site page -> None."""
    first = parts[0]
    low = first.lower()
    if host == "kick.com":
        if re.fullmatch(r"[\w-]{1,25}", first) and low not in _KICK_RESERVED:
            return ("kick", "account", low)
    elif host == "twitcasting.tv":
        if re.fullmatch(r"(?:c:)?[\w.-]{2,40}", first, re.I) and low not in _TC_RESERVED:
            return ("twitcasting", "account", low)
    elif host in ("space.bilibili.com", "live.bilibili.com"):
        if first.isdigit():
            return ("bilibili", "uid" if host.startswith("space") else "room", first)
    elif host == "nicovideo.jp":
        if low == "user" and len(parts) > 1 and parts[1].isdigit():
            return ("niconico", "account", f"user/{parts[1]}")
    elif host == "ch.nicovideo.jp":
        if re.fullmatch(r"[\w-]{2,40}", first) and low not in ("video", "article", "live", "search", "portal",
                                                               "ch", "blomaga", "about", "channel"):
            return ("niconico", "account", f"ch/{low}")
    elif host == "openrec.tv":
        if low == "user" and len(parts) > 1 and re.fullmatch(r"[\w.-]{2,40}", parts[1]):
            return ("openrec", "account", parts[1].lower())
    elif host == "showroom-live.com":
        key = parts[1] if low == "r" and len(parts) > 1 else first
        if re.fullmatch(r"[\w-]{2,60}", key) and (low == "r" or low not in _SHOWROOM_RESERVED):
            return ("showroom", "account", key)
    elif re.fullmatch(r"(?:(?:ch|play|bj)\.)?(?:sooplive\.(?:co\.kr|com)|afreecatv\.com)", host):
        if re.fullmatch(r"[a-z0-9_]{3,20}", low) and low not in _SOOP_RESERVED:
            return ("soop", "account", low)
    return None


def link_key(link):
    """(provider, kind, value) -> "youtube:@handle" | "youtube:UC.." | "twitch:login" | "x:handle"."""
    p, k, v = link
    if p == "bilibili":
        return f"{p}:{k}:{v}"
    return f"{p}:@{v}" if p == "youtube" and k == "handle" else f"{p}:{v}"


def key_link(key):
    """The reverse of link_key."""
    p, _, v = (key or "").partition(":")
    if p == "youtube":
        return (p, "handle", v[1:].lower()) if v.startswith("@") else (p, "id", v)
    if p == "bilibili":
        k, _, n = v.partition(":")
        return (p, k if k in ("uid", "room") else "room", n or k)
    if p == "showroom":
        return (p, "account", v)
    if p in _OTHER_PIDS:
        return (p, "account", v.lower())
    return (p, "login" if p == "twitch" else "handle", v.lower())


def _clean(text):
    text = re.sub(r"<ref[^>]*/>|<ref[^>]*>.*?</ref>", " ", text or "", flags=re.S)
    return re.sub(r"\{\{.*?\}\}", " ", text, flags=re.S)


def parse_links(text):
    """Every YouTube / Twitch / X link in wikitext (or plain URLs), normalised, in order, no repeats:
    [(provider, kind, value)]. Refs and templates (sources, not the talent's own links) are skipped."""
    out = []
    for m in _URL.finditer(_clean(text)):
        n = normalise(m.group(0).rstrip(".,;"))
        if n and n not in out:
            out.append(n)
    return out


def matches(link, follows):
    """Is this (provider, kind, value) link one of the followed channels?"""
    p, k, v = link
    for f in follows or []:
        if f.get("provider") != p:
            continue
        fid, fh = str(f.get("id") or ""), (f.get("handle") or "").lstrip("@").lower()
        if p == "youtube":
            if (k == "id" and fid == v) or (k == "handle" and fh == v):
                return True
        elif p == "twitch" and (fh == v or fid.lower() == v or (not fh and (f.get("name") or "").lower() == v)):
            return True
        elif p in _OTHER_PIDS:
            want = v.lower()
            have = {fid.lower(), fh}
            if p == "bilibili":                    # a follow's id may be "room:123" / "uid:123" or just 123
                have = {h.split(":", 1)[1] if h.startswith(("room:", "uid:")) else h for h in have
                        if not h.startswith(("room:", "uid:")) or h.startswith(k + ":")}
            if want in have:
                return True
    return False


def _is_org(link):
    return link[0] == "youtube" and link[1] == "handle" and link[2] in _ORG_HANDLES


def _url(link):
    p, k, v = link
    if p == "youtube":
        return f"https://www.youtube.com/@{v}" if k == "handle" else f"https://www.youtube.com/channel/{v}"
    if p == "twitch":
        return f"https://www.twitch.tv/{v}"
    if p in _OTHER_PIDS:
        return account_url(p, f"{k}:{v}" if p == "bilibili" else v)
    return f"https://x.com/{v}"


def account_url(pid, value):
    """Canonical account page of a platform account ("" for an unknown platform). value is the id as
    normalise() gives it; bilibili: "room:<n>" / "uid:<n>" (a bare number = a live room); niconico:
    "user/<n>" / "ch/<name>"."""
    v = str(value or "").strip()
    if not v:
        return ""
    if pid == "kick":
        return f"https://kick.com/{v}"
    if pid == "twitcasting":
        return f"https://twitcasting.tv/{v}"
    if pid == "bilibili":
        k, _, n = v.partition(":")
        if not n:
            k, n = "room", k
        return f"https://space.bilibili.com/{n}" if k == "uid" else f"https://live.bilibili.com/{n}"
    if pid == "niconico":
        return f"https://ch.nicovideo.jp/{v[3:]}" if v.startswith("ch/") else f"https://www.nicovideo.jp/{v}"
    if pid == "openrec":
        return f"https://www.openrec.tv/user/{v}"
    if pid == "showroom":
        return f"https://www.showroom-live.com/r/{v}"
    if pid == "soop":
        return f"https://play.sooplive.co.kr/{v}"
    return ""


def retirement(value):
    """The wiki's retirement_date, or None: only a value with a year that isn't in the future counts
    ("N/A", "TBD", "Active", a planned date... don't)."""
    text = _strip_markup(value or "").strip(" -")
    years = [int(y) for y in re.findall(r"(?<!\d)(19\d\d|20\d\d)(?!\d)", text)]
    if not years or min(years) > int(time.strftime("%Y")):
        return None
    return text[:40]


def _x_of(links):
    """The talent's own X account: the first X link that isn't a company account."""
    return next((l[2] for l in links if l[0] == "x" and l[2] not in _ORG_HANDLES and l[2] not in _ORG_X), None)


class NewChannels(LookupJob):
    name = "New channels"
    SPACING = SPACING
    IDLE_WAIT = 120
    CLEAR_ACTION = True

    def __init__(self, vtwiki, profiles=None, on_update=None, cache_file=None, follows_fn=None):
        super().__init__(cache_file or CACHE_FILE, root=None,
                         default=lambda: {"talents": {}, "dismissed": [], "notified": []})
        self.vtwiki, self.profiles, self.on_update = vtwiki, profiles, on_update
        self._follows_fn = follows_fn or (lambda: [])
        self._s = requests.Session()
        self._s.headers["User-Agent"] = "StreamlinkYouTubeGUI/1.0 (personal desktop app; talent channel lookup)"

    # ------------------------------------------------------------------ api
    def start(self, follows_fn=None):
        if follows_fn:
            self._follows_fn = follows_fn
        self._start_thread()

    def _follows(self):
        try:
            return [f for f in self._follows_fn() or [] if f.get("provider") and f.get("id")]
        except Exception:
            return []

    @staticmethod
    def _cache_of(obj):
        c = getattr(obj, "cache", None)
        if not isinstance(c, dict):
            return {}
        lock = getattr(obj, "_lock", None)
        if lock is None:
            return dict(c)
        with lock:
            return dict(c)

    def _talents(self, follows):
        """{wiki page: [followed keys]} (YouTube channels first)."""
        have = {f"{f['provider']}:{f['id']}" for f in follows}
        pages = {}
        for k, v in self._cache_of(self.vtwiki).items():
            if k in have and isinstance(v, dict) and v.get("page"):
                pages.setdefault(v["page"], []).append(k)
        for ks in pages.values():
            ks.sort(key=lambda k: (not k.startswith("youtube:"), k))
        return pages

    def _profile_links(self, keys):
        prof = self._cache_of(self.profiles) if self.profiles is not None else {}
        urls = []
        for k in keys:
            for l in (prof.get(k) or {}).get("links") or []:
                if isinstance(l, dict) and l.get("url"):
                    urls.append(l["url"])
        return [n for n in map(normalise, urls) if n]

    def _talent_links(self, page, keys):
        """The stored wiki links + the profile links (read live) -> [(provider, kind, value)]."""
        with self._lock:
            stored = list((self.cache["talents"].get(page) or {}).get("links") or [])
        out = []
        for l in [key_link(s) for s in stored] + self._profile_links(keys):
            if l not in out:
                out.append(l)
        return out

    def candidates(self):
        follows = self._follows()
        names = {f"{f['provider']}:{f['id']}": f.get("name") for f in follows}
        with self._lock:
            dismissed = {d.lower() for d in self.cache["dismissed"]}
        out, seen = [], set()
        for page, keys in self._talents(follows).items():
            for l in self._talent_links(page, keys):
                key = link_key(l)
                if l[0] == "x" or _is_org(l) or key.lower() in dismissed \
                        or key in seen or matches(l, follows):
                    continue
                seen.add(key)
                out.append({"talent": page, "name": names.get(keys[0]) or page, "from_key": keys[0],
                            "provider": l[0], "url": _url(l), "key": key,
                            "handle": f"@{l[2]}" if l[1] == "handle" else (l[2] if l[0] in _OTHER_PIDS else None),
                            "channel_id": l[2] if l[1] == "id" else None})
                if l[0] == "bilibili":
                    out[-1]["kind"] = l[1]
        return out

    def dismiss(self, key):
        key = (key or "").strip()
        if not key:
            return False
        with self._lock:
            if key.lower() not in [d.lower() for d in self.cache["dismissed"]]:
                self.cache["dismissed"].append(key)
        self._save()
        return True

    def x_handles(self):
        """{followed key: X handle} for every followed channel of a talent whose X account is known."""
        follows = self._follows()
        out = {}
        for page, keys in self._talents(follows).items():
            x = _x_of(self._talent_links(page, keys))
            with self._lock:
                x = (self.cache["talents"].get(page) or {}).get("x") or x
            if x:
                for k in keys:
                    out[k] = x
        return out

    def new_since_last_notified(self):
        """Candidates not announced yet; they're marked as announced."""
        cands = self.candidates()
        with self._lock:
            done = set(self.cache["notified"])
            fresh = [c for c in cands if c["key"] not in done]
            self.cache["notified"].extend(c["key"] for c in fresh)
        if fresh:
            self._save()
        return fresh

    def activity(self):
        pages = self._talents(self._follows())
        with self._lock:
            done = sum(1 for p in pages if p in self.cache["talents"])
        return {"total": len(pages), "done": done, "action": self.action, "busy": done < len(pages),
                "error": self.error, "spacing": SPACING}

    # ----------------------------------------------------------------- loop
    def _next(self):
        now = time.time()
        with self._lock:
            known = dict(self.cache["talents"])
        talents = self._talents(self._follows())
        # read before graduation / other platforms were recorded: read again first
        for page, keys in talents.items():
            k = known.get(page)
            if k is not None and ("graduated" not in k or "others" not in k):
                return page, (page, keys), page
        for page, keys in talents.items():
            if now - (known.get(page) or {}).get("fetched", 0) > TTL:
                return page, (page, keys), page
        return None

    def _fetch(self, page, keys):
        """Read the page's infobox; raises on a network error (retried later)."""
        wt = self._wikitext(page)
        links = parse_links(_field(wt, "channel")) + parse_links(_field(wt, "social_media"))
        links += [l for l in self._profile_links(keys) if l not in links]
        return {"fetched": time.time(), "x": _x_of(links), "graduated": retirement(_field(wt, "retirement_date")),
                "others": True, "links": [link_key(l) for l in links if l[0] != "x"]}

    def _wikitext(self, title):
        r = self._s.get(WIKI_API, params={"action": "query", "prop": "revisions", "titles": title,
                                          "rvprop": "content", "rvslots": "main", "rvsection": 0,
                                          "redirects": 1, "format": "json", "formatversion": 2}, timeout=20)
        r.raise_for_status()
        p = (r.json().get("query", {}).get("pages") or [{}])[0]
        try:
            return p["revisions"][0]["slots"]["main"]["content"]
        except (KeyError, IndexError):
            return ""            # page gone: stored as "no links" (checked again next week)

    def _store(self, key, entry):
        with self._lock:
            self.cache["talents"][key] = entry
        self._save()

    def _stored(self, key, entry):
        if self.on_update and any(c["talent"] == key for c in self.candidates()):
            try:
                self.on_update()
            except Exception:
                pass

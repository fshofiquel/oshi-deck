"""Community posts of followed YouTube channels (the channel's "Community" tab), read through InnerTube.

One channel per lookup, every ~2 s (6 s for a while after YouTube says "too many requests"); each channel is re-read every ~2 h. The request is signed in (the app's
YouTube session) when there is one, so members-only posts show up; if that fails with an auth error the same
lookup is repeated signed out.

The first read of a channel is its baseline: its posts are stored but not reported. Later reads report the posts
not seen before through on_update(list of posts).

data/posts.json:
    {"channels": {cid: {"fetched": t, "error": str, "seen_first": t}},
     "posts": {id: {"id","key","channel","date","text","url","images","poll","video","members_only"}}}
"date" is approximated from the relative time text ("3 days ago") the first time a post is seen and never moved
afterwards. Posts older than 21 days are dropped, at most ~4000 are kept.

Shapes seen in the (public, signed-out) community tab response:
    backstagePostThreadRenderer.post.backstagePostRenderer:
        postId, authorText.runs, contentText.runs, publishedTimeText.runs[0].text ("10 days ago",
        "2 years ago (edited)"), backstageAttachment, ["sponsorsOnlyBadge" on members-only posts]
    backstageAttachment is one of
        backstageImageRenderer.image.thumbnails[{url,width,height}]          one image
        postMultiImageRenderer.images[].backstageImageRenderer...            several images
        videoRenderer {videoId, title.runs, thumbnail...}                    a video
        pollRenderer {choices[{text.runs, voteRatioIfNotSelected, numVotes?}], totalVotes{simpleText}}
                                                                              (poll: not seen in public data)
    older posts: a continuationItemRenderer ... continuationCommand.token (not followed: the first page is enough)
"""
import os
import re
import time

from core.common.job import LookupJob
from core.desktop.settings import DATA_DIR
from core.sources.innertube import _find_all, _first, _text

CACHE_FILE = os.path.join(DATA_DIR, "posts.json")
COMMUNITY_PARAMS = "Egljb21tdW5pdHnyBgQKAkoA"       # base64(b"\x12\tcommunity\xf2\x06\x04\n\x02J\x00")
TTL = 2 * 3600                  # a channel is read again after this
RETRY = 900                     # ... after a failed read (others go first)
KEEP_DAYS = 21
MAX_POSTS = 4000
SEEN_KEEP = 300                 # post ids remembered per channel (so a capped / pruned post never looks new)
STALE = 3 * 86400               # a channel not read for this long gets a fresh baseline read

_UNITS = {"second": 1, "minute": 60, "hour": 3600, "day": 86400, "week": 7 * 86400,
          "month": 30 * 86400, "year": 365 * 86400}
_RE_AGO = re.compile(r"\b(\d+|an?) (second|minute|hour|day|week|month|year)s? ago", re.I)


# ------------------------------------------------------------------ pure helpers
def date_known(text):
    """Does the relative time text say how old the post is? ("Streamed ..." etc. doesn't)"""
    return bool(_RE_AGO.search(text or ""))


def approx_date(text, now=None):
    """'3 hours ago' / '1 year ago (edited)' -> epoch seconds. Unknown text ('Streamed', 'Premiered', '')
    -> now."""
    now = int(time.time() if now is None else now)
    m = _RE_AGO.search(text or "")
    if not m:
        return now
    n = 1 if m.group(1).lower() in ("a", "an") else int(m.group(1))
    return now - n * _UNITS[m.group(2).lower()]


def _largest(thumbs):
    best = max((t for t in thumbs or [] if isinstance(t, dict) and t.get("url")),
               key=lambda t: t.get("width") or 0, default=None)
    if not best:
        return ""
    u = best["url"]
    return "https:" + u if u.startswith("//") else u


def _percent(choice):
    """A poll choice -> whole percent, or None when the poll doesn't show results."""
    t = _text(choice.get("votePercentage"))
    m = re.search(r"(\d+(?:\.\d+)?)\s*%", t)
    if m:
        return int(round(float(m.group(1))))
    for k in ("voteRatioIfNotSelected", "voteRatioIfSelected"):
        v = choice.get(k)
        if isinstance(v, (int, float)) and not isinstance(v, bool):
            return int(round(v * 100))
    return None


def _poll(r):
    choices = [{"text": _text(c.get("text")), "percent": _percent(c)}
               for c in r.get("choices") or [] if isinstance(c, dict)]
    if not choices:
        return None
    total = _text(r.get("totalVotes")) or None
    return {"choices": choices, "total": total}


def _attachment(att):
    """backstageAttachment -> (images, poll, video)"""
    images, poll, video = [], None, None
    if not isinstance(att, dict):
        return images, poll, video
    one = att.get("backstageImageRenderer")
    if one:
        u = _largest((one.get("image") or {}).get("thumbnails"))
        if u:
            images.append(u)
    multi = att.get("postMultiImageRenderer")
    if multi:
        for im in multi.get("images") or []:
            u = _largest(((im.get("backstageImageRenderer") or {}).get("image") or {}).get("thumbnails"))
            if u:
                images.append(u)
    if att.get("pollRenderer"):
        poll = _poll(att["pollRenderer"])
    v = att.get("videoRenderer")
    if isinstance(v, dict) and v.get("videoId"):
        video = {"id": v["videoId"], "title": _text(v.get("title"))}
    return images, poll, video


def parse_posts(j, cid, now=None):
    """A community-tab browse response -> [post dicts], page order (newest first), de-duplicated."""
    now = int(time.time() if now is None else now)
    out, seen = [], set()
    for p in _find_all(j, "backstagePostRenderer"):
        pid = p.get("postId") if isinstance(p, dict) else None
        if not pid or pid in seen:
            continue
        seen.add(pid)
        images, poll, video = _attachment(p.get("backstageAttachment"))
        out.append({"id": pid, "key": f"youtube:{cid}", "channel": _text(p.get("authorText")),
                    "date": approx_date(_text(p.get("publishedTimeText")), now),
                    "date_known": date_known(_text(p.get("publishedTimeText"))),
                    "text": _text(p.get("contentText")),
                    "url": f"https://www.youtube.com/post/{pid}",
                    "images": images, "poll": poll, "video": video,
                    "members_only": "sponsorsOnlyBadge" in p})
    return out


def continuation_of(j):
    """The token for older posts, or None (the job only reads the first page)."""
    c = _first(j, "continuationCommand")
    return (c or {}).get("token")


def _channel_id(f):
    """A follow as passed by the app -> a YouTube channel id, or ''."""
    if isinstance(f, dict):
        f = f.get("id") or f.get("channel_id") or f.get("key") or ""
    if not isinstance(f, str):
        return ""
    if f.startswith("youtube:"):
        f = f[len("youtube:"):]
    return f if f.startswith("UC") else ""


def _status(error):
    r = getattr(error, "response", None)
    return getattr(r, "status_code", 0) or 0


# ------------------------------------------------------------------ the job
class Posts(LookupJob):
    name = "Community posts"
    # 2.8.2: a read takes ~0.2 s - the pause was the round (215 channels x 6 s = 22 min); now 2 s (~11 min a round,
    # rounds still every TTL). After a 429 from YouTube: the old 6 s for SLOW_FOR.
    FAST_SPACING = 2.0
    SLOW_SPACING = 6.0
    SLOW_FOR = 6 * 3600
    IDLE_WAIT = 300
    FAIL_WAIT = 60
    CLEAR_ACTION = True

    def __init__(self, log, on_update, innertube, follows_fn, cache_file=None):
        super().__init__(cache_file or CACHE_FILE, root=None, default=lambda: {"channels": {}, "posts": {}})
        self.log, self.on_update, self._it, self._follows_fn = log, on_update, innertube, follows_fn
        self._started = False
        self._new = []
        self._slow_until = 0.0

    @property
    def SPACING(self):
        return self.SLOW_SPACING if time.time() < self._slow_until else self.FAST_SPACING

    # ------------------------------------------------------------------ api
    def start(self):
        if not self._started:
            self._started = True
            self._start_thread()

    def _channels(self):
        try:
            raw = self._follows_fn() or []
        except Exception:
            return []
        out = []
        for f in raw:
            cid = _channel_id(f)
            if cid and cid not in out:
                out.append(cid)
        return out

    def feed(self, limit=300):
        """Newest-first posts of the currently followed channels."""
        keys = {f"youtube:{c}" for c in self._channels()}
        with self._lock:
            posts = [p for p in self.cache["posts"].values() if p.get("key") in keys]
        posts.sort(key=lambda p: (p.get("date", 0), p.get("id", "")), reverse=True)
        return posts[:limit]

    def activity(self):
        chans = self._channels()
        now = time.time()
        with self._lock:
            ch = self.cache["channels"]
            done = sum(1 for c in chans if now - (ch.get(c) or {}).get("fetched", 0) <= TTL)
            keys = {f"youtube:{c}" for c in chans}
            found = sum(1 for p in self.cache["posts"].values() if p.get("key") in keys)
        return {"busy": done < len(chans) or bool(self.action), "done": done, "total": len(chans),
                "found": found, "action": self.action, "error": self.error,
                "signed_in": getattr(self, "_last_signed", None)}

    # ----------------------------------------------------------------- loop
    def _next(self):
        chans = self._channels()
        now = time.time()
        with self._lock:
            ch = {c: dict(self.cache["channels"].get(c) or {}) for c in chans}
        due = [(e.get("fetched", 0), c) for c, e in ch.items() if now - e.get("fetched", 0) > TTL]
        if not due:
            return None
        cid = min(due)[1]               # never read first, then the longest ago
        return cid, (cid,), cid

    def _browse(self, cid):
        """-> (browse json, signed_in). The signed-in session (members-only posts) unless it failed
        lately; a session that fails with 401/403 is left alone for an hour."""
        use_auth = time.time() >= getattr(self, "_auth_off_until", 0) and self._signed_in()
        if use_auth:
            try:
                return self._it.browse(cid, COMMUNITY_PARAMS, auth=True), True
            except Exception as e:
                if _status(e) not in (401, 403):
                    raise
                self._auth_off_until = time.time() + 3600    # the session didn't work: public posts for a while
        return self._it.browse(cid, COMMUNITY_PARAMS, auth=False), False

    def _signed_in(self):
        try:
            return bool(self._it.signed_in_cookies())
        except Exception:
            return False

    def _fetch(self, cid):
        now = time.time()
        with self._lock:
            old = dict(self.cache["channels"].get(cid) or {})
        first = old.get("seen_first") or 0
        # not read for a long time (unfollowed or graduated meanwhile): start over with a baseline
        if first and now - (old.get("fetched") or 0) > STALE:
            first = 0
        seen = list(old.get("seen") or []) if first else []
        try:
            j, signed = self._browse(cid)
        except Exception as e:
            if _status(e) in (400, 404):        # no community tab / unknown channel: nothing to read
                return {"fetched": now, "error": f"HTTP {_status(e)}", "seen_first": first or now, "seen": seen,
                        "_posts": [], "_baseline": not first}
            raise
        self._last_signed = signed
        return {"fetched": now, "error": "", "seen_first": first or now, "seen": seen, "signed_in": signed,
                "_posts": parse_posts(j, cid, now), "_baseline": not first}

    def _store(self, cid, entry):
        now = time.time()
        cut = now - KEEP_DAYS * 86400
        posts = entry.pop("_posts", [])
        baseline = entry.pop("_baseline", False)
        new = []
        seen = set(entry.get("seen") or [])
        with self._lock:
            store = self.cache["posts"]
            for p in posts:
                old = store.get(p["id"])
                if old is not None:
                    store[p["id"]] = dict(p, date=old.get("date", p["date"]))     # first estimate stays
                elif p["date"] >= cut:
                    store[p["id"]] = p
                    # new = never seen on this channel (the channel's own list, not the capped store),
                    # not a baseline read, and a post whose age YouTube actually says
                    if not baseline and p["id"] not in seen and p.get("date_known", True):
                        new.append(p)
                seen.add(p["id"])
            entry["seen"] = list(seen)[-SEEN_KEEP:]
            self.cache["channels"][cid] = entry
            self._new = new
            self._prune_locked()
        self._save()

    def _prune_locked(self):
        cut = time.time() - KEEP_DAYS * 86400
        ps = self.cache["posts"]
        for i in [i for i, p in ps.items() if not isinstance(p, dict) or p.get("date", 0) < cut]:
            del ps[i]
        if len(ps) > MAX_POSTS:
            for i in sorted(ps, key=lambda i: ps[i].get("date", 0))[:len(ps) - MAX_POSTS]:
                del ps[i]

    def prune(self):
        with self._lock:
            self._prune_locked()
        self._save()

    def _stored(self, cid, entry):
        new, self._new = self._new, []
        if new and self.on_update:
            try:
                self.on_update(new)
            except Exception:
                pass

    def _failed(self, label, error):
        try:
            self.log("posts", "warning", f"Community posts of {label}: {error}")
        except Exception:
            pass
        with self._lock:
            c = self.cache["channels"].setdefault(label, {})
            c["error"] = str(error)[:200]
            c["fetched"] = time.time() - TTL + RETRY      # the other channels go first
        self._save()

    def _fail_wait(self, error):
        if _status(error) == 429:
            if time.time() >= self._slow_until and self.log:
                self.log("posts", "warning", f"YouTube limited the requests: reading community posts slower ({self.SLOW_SPACING:.0f} s per channel) for the next {self.SLOW_FOR // 3600} h")
            self._slow_until = time.time() + self.SLOW_FOR
            return 600
        return self.FAIL_WAIT

"""Recent tweets of followed talents, read with gallery-dl (as a library, metadata only - no media is downloaded).

Needs the user's signed-in X cookies (Netscape cookies.txt, data/x-cookies.txt) and settings["tweets_enabled"].
One account per lookup, every ~5 s (25 s for a while after X says "too many requests"); each account is re-read every ~3 h. gallery-dl is asked for the
account's ~20 newest posts ("post-range"), never retweets, quotes included (merged into the quoting tweet),
replies only to the account itself unless settings["tweets_replies"].

data/tweets.json:
    {"accounts": {handle: {"fetched": t, "miss": bool, "error": str}},
     "tweets": {id: {"id","handle","key","name","date","text","url","media","quote","reply_to","is_reply",
                     "lang","counts","conv","reply_id","note"}}}
media: [{"type": photo|video|gif, "url" (images: name=orig; videos: the mp4), "w", "h", "alt",
         "poster" (videos), "duration" (videos)}] - tweets saved before 1.27 have plain small image URLs.
Tweets older than 14 days are dropped, at most ~5000 are kept.

Errors: a rate limit (HTTP 429 / "Rate limit exceeded") or an auth problem raises -> FAIL_WAIT (15 min).
A locked / suspended / unknown account is a miss: tried again after a day.
"""
import os
import re
import threading
import time

from core.common.job import LookupJob
from core.desktop.settings import DATA_DIR

CACHE_FILE = os.path.join(DATA_DIR, "tweets.json")
COOKIES_FILE = os.path.join(DATA_DIR, "x-cookies.txt")
TTL = 3 * 3600                  # an account is read again after this
MISS_TTL = 86400                # ... after a miss (locked / suspended / unknown)
RETRY = 1800                    # ... after another failure (network, odd error)
KEEP_DAYS = 14
OFFICIAL_PREFIX = "official:"       # the "followed key" of an official account (settings official_x)
MAX_TWEETS = 5000
POSTS = 20                      # newest posts asked for per account
BACKFILL = 100                  # ... when those 20 don't reach the tweets we already have (a gap): read further back
LIMIT_MSG = "X limited the requests - pausing"
AUTH_MSG = "X didn't accept the cookies (sign in again and re-export them)"

_GDL_LOCK = threading.Lock()    # gallery-dl's config is global: one run at a time


class RateLimited(Exception):
    pass


class AuthFailed(Exception):
    pass


class AccountGone(Exception):
    """Locked / suspended / not found."""


# ------------------------------------------------------------------ pure helpers
def _epoch(kwdict):
    """Tweet date -> epoch seconds (the id's snowflake time when the date is missing / invalid)."""
    d = kwdict.get("date")
    try:
        if hasattr(d, "timestamp"):
            if getattr(d, "tzinfo", None) is None:
                from datetime import timezone
                d = d.replace(tzinfo=timezone.utc)
            return int(d.timestamp())
        if isinstance(d, (int, float)) and d > 0:
            return int(d)
    except Exception:
        pass
    try:
        return ((int(kwdict.get("tweet_id")) >> 22) + 1288834974657) // 1000
    except (TypeError, ValueError):
        return 0


def _int(v):
    try:
        return int(v)
    except (TypeError, ValueError):
        return None


def media_item(url, kw):
    """One gallery-dl file (url + its metadata) -> a media dict, or None. Previews are handled by the caller."""
    kind = (kw or {}).get("type")
    if not isinstance(url, str) or not url.startswith("http"):
        return None
    base = {"w": _int(kw.get("width")) or None, "h": _int(kw.get("height")) or None,
            "alt": kw.get("description") or ""}
    if kind == "photo":
        return dict(base, type="photo", url=url)
    if kind in ("video", "animated_gif"):
        d = kw.get("duration")
        return dict(base, type="gif" if kind == "animated_gif" else "video", url=url, poster=None,
                    duration=round(d) if isinstance(d, (int, float)) and d else None)
    return None


def _small(url):
    """pbs.twimg.com image URL -> a small version (name=small)."""
    if isinstance(url, str) and "pbs.twimg.com" in url:
        return re.sub(r"([?&]name=)\w+", r"\1small", url) if "name=" in url else url
    return url


def tweet_from_kwdict(kwdict, key, media=None):
    """gallery-dl's twitter metadata -> a tweet dict, or None (retweet / unusable).
    `media`: image URLs of the post. A tweet that gallery-dl emitted only because it is quoted by another
    tweet (quote_id set) is returned with "quote_of" = the quoting tweet's id (the caller merges and drops it)."""
    if not isinstance(kwdict, dict) or kwdict.get("retweet_id"):
        return None
    try:
        tid = int(kwdict.get("tweet_id"))
    except (TypeError, ValueError):
        return None
    author = kwdict.get("author") if isinstance(kwdict.get("author"), dict) else {}
    handle = author.get("name") or ""
    if not handle:
        return None
    reply = int(kwdict.get("reply_id") or 0) > 0
    quoted_id = int(kwdict.get("quoted_id") or 0)
    t = {"id": str(tid), "handle": handle.lower(), "key": key, "name": author.get("nick") or handle,
         "date": _epoch(kwdict), "text": kwdict.get("content") or "",
         "url": f"https://x.com/{handle}/status/{tid}",
         "media": [m for m in (media or []) if isinstance(m, dict)],
         "quote": {"handle": "", "text": ""} if quoted_id else None,
         "reply_to": (kwdict.get("reply_to") or "").lower() or None if reply else None,
         "is_reply": reply,
         "lang": kwdict.get("lang") or "",          # X's guess at the tweet's language (Translate button)
         "counts": {"likes": _int(kwdict.get("favorite_count")), "reposts": _int(kwdict.get("retweet_count")),
                    "replies": _int(kwdict.get("reply_count")), "quotes": _int(kwdict.get("quote_count")),
                    "views": _int(kwdict.get("view_count"))},
         "conv": str(kwdict.get("conversation_id") or "") or None,     # the thread it belongs to
         "reply_id": str(kwdict.get("reply_id") or "") or None,
         "note": kwdict.get("birdwatch") or None}                    # community note
    if kwdict.get("quote_id"):
        t["quote_of"] = str(int(kwdict["quote_id"]))
    return t


def merge_quotes(tweets):
    """[tweet dicts as from tweet_from_kwdict] -> the real tweets, quoted ones folded into the quoting tweet."""
    by_id = {t["id"]: t for t in tweets}
    out = []
    for t in tweets:
        host = t.pop("quote_of", None)
        if host:
            h = by_id.get(host)
            if h is not None and h.get("quote") is not None:
                h["quote"] = {"handle": t["handle"], "name": t.get("name") or "", "text": t["text"],
                              "media": t.get("media") or [], "url": t.get("url") or ""}
            continue
        out.append(t)
    return out


# ------------------------------------------------------------------ gallery-dl
def run_gallery_dl(handle, cookies, replies=False, posts=POSTS):
    """The newest posts of one account -> [(kwdict, [media dicts])]. Raises RateLimited / AuthFailed /
    AccountGone, or another Exception. One run at a time (gallery-dl's config is global)."""
    from gallery_dl import config, exception
    from gallery_dl.extractor.message import Message
    from gallery_dl.job import DataJob
    opts = {"cookies": cookies, "cookies-update": False,    # never rewrite the user's cookie file
            "retweets": False, "quoted": True, "text-tweets": True, "previews": True,
            "replies": True if replies else "self", "ratelimit": "abort",
            "post-range": f"1-{posts}", "limit": max(40, posts * 2), "pinned": False}
    path, none = ("extractor", "twitter"), object()
    with _GDL_LOCK:
        old = {k: config.get(path, k, none) for k in opts}
        try:
            for k, v in opts.items():
                config.set(path, k, v)
            job = DataJob(f"https://x.com/{handle}/tweets", file=None)
            job.run()
        finally:
            for k, v in old.items():
                if v is none:
                    config.unset(path, k)
                else:
                    config.set(path, k, v)
    exc = job.exception
    if exc is not None:
        msg = str(exc)
        low = msg.lower()
        if getattr(exc, "status", 0) == 429 or "rate limit" in low:
            raise RateLimited(msg)
        if isinstance(exc, exception.NotFoundError) or re.search(
                r"suspended|not found|doesn't exist|protected|(?:account|user)\S* (?:is )?unavailable|locked", low):
            raise AccountGone(msg)
        if isinstance(exc, exception.AuthorizationError) or getattr(exc, "status", 0) in (401, 403):
            raise AuthFailed(msg)
        raise exc
    return parse_job_data(job.data, Message)


def parse_job_data(data, Message):
    """gallery-dl DataJob messages -> [(tweet kwdict, [media dicts])]."""
    out, cur = [], None
    for msg in data:
        if msg[0] == Message.Directory:
            cur = (msg[-1], [])
            out.append(cur)
        elif msg[0] == Message.Url and cur is not None:
            kw = msg[-1]
            if not isinstance(kw, dict) or kw.get("_ytdl_index") is not None:
                continue
            if kw.get("type") == "preview":
                # a video's poster comes right after the video
                vid = next((m for m in reversed(cur[1]) if m["type"] in ("video", "gif") and not m.get("poster")), None)
                if vid is not None:
                    vid["poster"] = msg[1]
                continue
            m = media_item(msg[1], kw)
            if m:
                cur[1].append(m)
    return out


# ------------------------------------------------------------------ the job
class Tweets(LookupJob):
    name = "Tweets"
    WATCHDOG_LIMIT = 1200        # one account's read (+ filling a gap) may take a few minutes
    # 2.8.2: a read takes ~1 s, the pause was the whole round (174 accounts x 26 s = 72 min). Now 5 s (a round in
    # ~18 min, rounds still every TTL); after X says "too many requests" the old 25 s for SLOW_FOR.
    FAST_SPACING = 5.0
    SLOW_SPACING = 25.0
    SLOW_FOR = 6 * 3600
    IDLE_WAIT = 300
    FAIL_WAIT = 900
    CLEAR_ACTION = True

    def __init__(self, settings, log, on_update, handles_fn, cookies_path, cache_file=None):
        super().__init__(cache_file or CACHE_FILE, root=None, default=lambda: {"accounts": {}, "tweets": {}})
        self.settings, self.log, self.on_update = settings, log, on_update
        self._handles_fn, self._cookies = handles_fn, cookies_path
        self._started = False
        self._new = 0
        self._slow_until = 0.0

    @property
    def SPACING(self):
        return self.SLOW_SPACING if time.time() < self._slow_until else self.FAST_SPACING

    # ------------------------------------------------------------------ api
    def start(self):
        if not self._started:
            self._started = True
            self._start_thread()

    def enabled(self):
        if getattr(self, "_auth_failed", False):
            return False                # the X sign-in stopped working: wait for a new sign-in (poke)
        try:
            return self.settings.get("tweets_enabled") is True and os.path.isfile(self._cookies)
        except Exception:
            return False

    def poke(self):
        self._auth_failed = False       # new sign-in / settings changed: try again
        super().poke()

    def _fail_wait(self, error):
        # only X pushing back (rate limit / sign-in) gets the long pause; other errors move on
        if str(error) == LIMIT_MSG:
            if time.time() >= self._slow_until:
                self.log("tweets", "warning", f"X limited the requests: reading slower ({self.SLOW_SPACING:.0f} s per account) for the next {self.SLOW_FOR // 3600} h")
            self._slow_until = time.time() + self.SLOW_FOR
        return self.FAIL_WAIT if str(error) in (LIMIT_MSG, AUTH_MSG) else self.SPACING

    def official_handles(self):
        """The official accounts of settings["official_x"] (lower case), for Home's news."""
        try:
            raw = self.settings.get("official_x")
        except Exception:
            return []
        if not isinstance(raw, list):
            return []
        hs = (h.strip().lstrip("@").lower() for h in raw if isinstance(h, str))
        return list(dict.fromkeys(h for h in hs if re.fullmatch(r"[a-z0-9_]{1,15}", h)))      # X's own handle rules

    def _handles(self, official=True):
        """{handle (lower case): [followed keys]}; the official accounts (official=True) have the key "official:<handle>"."""
        try:
            raw = self._handles_fn() or {}
        except Exception:
            return {}
        out = {}
        for k, h in raw.items():
            h = (h or "").lstrip("@").lower()
            if h:
                out.setdefault(h, []).append(k)
        if official:
            for h in self.official_handles():
                out.setdefault(h, []).append(OFFICIAL_PREFIX + h)
        for ks in out.values():
            ks.sort()
        return out

    def official_feed(self, days=7, limit=100):
        """Newest-first tweets of the official accounts (Home's news), marked official - never in feed()."""
        cut = time.time() - days * 86400
        handles = set(self.official_handles())
        with self._lock:
            tweets = list(self.cache["tweets"].values())
        out = [dict(t, official=True) for t in tweets       # their own posts only - replies aren't news
               if t.get("handle") in handles and t.get("date", 0) >= cut and not t.get("is_reply")]
        out.sort(key=lambda t: (t["date"], t["id"]), reverse=True)
        return out[:limit]

    def feed(self, since=None, limit=300):
        """Newest-first tweets of the currently followed talents (their followed keys re-mapped live)."""
        handles = self._handles(official=False)          # the official accounts aren't on the Posts page
        with self._lock:
            tweets = list(self.cache["tweets"].values())
        out = []
        for t in tweets:
            ks = handles.get(t.get("handle"))
            if not ks or (since is not None and t.get("date", 0) <= since):
                continue
            out.append(dict(t, key=ks[0], keys=ks))
        out.sort(key=lambda t: (t["date"], t["id"]), reverse=True)
        return out[:limit]

    def activity(self):
        handles = self._handles(official=False)
        now = time.time()
        with self._lock:
            acc = self.cache["accounts"]
            done = sum(1 for h in handles if now - (acc.get(h) or {}).get("fetched", 0) <= TTL)
            found = sum(1 for t in self.cache["tweets"].values() if t.get("handle") in handles)
        return {"enabled": self.enabled(), "busy": self.enabled() and (done < len(handles) or bool(self.action)),
                "done": done, "total": len(handles), "found": found, "action": self.action, "error": self.error}

    # ----------------------------------------------------------------- loop
    def _next(self):
        if not self.enabled():
            return None
        handles = self._handles()
        now = time.time()
        with self._lock:
            acc = dict(self.cache["accounts"])
        due = []
        for h, ks in handles.items():
            a = acc.get(h) or {}
            if now - a.get("fetched", 0) > (MISS_TTL if a.get("miss") else TTL):
                due.append((a.get("fetched", 0), h))
        if not due:
            return None
        h = min(due)[1]                 # never read first, then the longest ago
        return h, (h, handles[h]), f"@{h}"

    def _fetch(self, handle, keys):
        now = time.time()
        try:
            rows = run_gallery_dl(handle, self._cookies, self.settings.get("tweets_replies") is True)
        except RateLimited:
            raise Exception(LIMIT_MSG)
        except AuthFailed:
            self._auth_failed = True    # no more requests with these cookies until you sign in again
            raise Exception(AUTH_MSG)
        except AccountGone as e:
            return {"fetched": now, "miss": True, "error": str(e)[:200], "_tweets": []}
        tweets = self._parse(rows, handle, keys)
        if self._gap(handle, tweets):
            # more were posted since the last read than the 20 newest cover (e.g. the app was closed
            # overnight): read further back once, so the feed has no hole
            try:
                more = self._parse(run_gallery_dl(handle, self._cookies, self.settings.get("tweets_replies") is True,
                                                  posts=BACKFILL), handle, keys)
                if len(more) > len(tweets):
                    self.log("tweets", "info", f"@{handle}: {len(more) - len(tweets)} older tweets filled in (a gap since the last read)")
                    tweets = more
            except (RateLimited, AuthFailed, AccountGone):
                pass                    # keep the 20 we have; the gap is filled at the next read if it can be
        return {"fetched": now, "miss": False, "error": "", "_tweets": tweets}

    @staticmethod
    def _parse(rows, handle, keys):
        tweets = merge_quotes([t for t in (tweet_from_kwdict(kw, keys[0], media) for kw, media in rows) if t])
        return [t for t in tweets if (t["handle"] or "").lower() == handle.lower()]

    def _gap(self, handle, tweets):
        """True when the newest posts don't reach the ones we already have: none of them known, all newer
        than our newest - so some were missed in between. Never for an account read for the first time."""
        if len(tweets) < POSTS // 2:
            return False                # a short page is the whole recent history
        h = handle.lower()
        with self._lock:
            if not (self.cache["accounts"].get(handle) or {}).get("fetched"):
                return False
            mine = [t for t in self.cache["tweets"].values() if isinstance(t, dict) and (t.get("handle") or "").lower() == h]
        if not mine:
            return False
        known = {t["id"] for t in mine}
        if any(t["id"] in known for t in tweets):
            return False
        newest_known = max(t.get("date", 0) for t in mine)
        return min(t.get("date", 0) for t in tweets) > newest_known

    def _store(self, handle, entry):
        cut = time.time() - KEEP_DAYS * 86400
        tweets = [t for t in entry.pop("_tweets", []) if t.get("date", 0) >= cut]
        with self._lock:
            old = set(self.cache["tweets"])
            for t in tweets:
                self.cache["tweets"][t["id"]] = t
            self.cache["accounts"][handle] = entry
            self._new = sum(1 for t in tweets if t["id"] not in old)
            self._prune_locked()
        self._save()

    def _prune_locked(self):
        cut = time.time() - KEEP_DAYS * 86400
        tw = self.cache["tweets"]
        for i in [i for i, t in tw.items() if not isinstance(t, dict) or t.get("date", 0) < cut]:
            del tw[i]
        if len(tw) > MAX_TWEETS:
            for i in sorted(tw, key=lambda i: tw[i].get("date", 0))[:len(tw) - MAX_TWEETS]:
                del tw[i]

    def prune(self):
        with self._lock:
            self._prune_locked()
        self._save()

    def _stored(self, handle, entry):
        new, self._new = self._new, 0
        if new and self.on_update:
            try:
                self.on_update(new)
            except Exception:
                pass

    def _failed(self, label, error):
        h = label.lstrip("@")
        rate_or_auth = str(error) in (LIMIT_MSG, AUTH_MSG)
        try:
            self.log("tweets", "warning", f"Tweets of {label}: {error}")
        except Exception:
            pass
        with self._lock:
            a = self.cache["accounts"].setdefault(h, {})
            a["error"] = str(error)[:200]
            if not rate_or_auth:        # an odd error: let the other accounts go first (retry in RETRY s)
                a["fetched"] = time.time() - (MISS_TTL if a.get("miss") else TTL) + RETRY
        self._save()

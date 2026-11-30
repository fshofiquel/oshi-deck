"""Checks Home's data (docs/plan-home.md): the official news feed (core/sources/officialnews.py), the official X
accounts in the tweet job (marked official, never on the Posts list) and the recent uploads of the monitor.
No network: a fake HTTP layer, stubbed RSS feeds, scratch cache files under data/tmp.

Run:  python tests/test_home_data.py
"""
import datetime
import os
import shutil
import sys
import tempfile
import time
from email.utils import format_datetime

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "app"))
from core.sources import officialnews as on  # noqa: E402
from core.sources import tweets as tw  # noqa: E402
from core.sources import ytcheck  # noqa: E402
from core.monitoring import monitor as mon  # noqa: E402

ok = True


def check(cond, msg):
    global ok
    print(("ok   " if cond else "FAIL ") + msg)
    ok &= bool(cond)


UTC = datetime.timezone.utc


def rfc(ts):
    return format_datetime(datetime.datetime.fromtimestamp(ts, UTC))


def feed(items):
    rows = ""
    for title, link, ts, desc, body in items:
        rows += (f"<item><title>{title}</title><link>{link}</link><guid>{link}</guid><pubDate>{rfc(ts)}</pubDate>"
                 f"<description><![CDATA[{desc}]]></description><content:encoded><![CDATA[{body}]]></content:encoded></item>")
    return ('<?xml version="1.0"?><rss version="2.0" xmlns:content="http://purl.org/rss/1.0/modules/content/">'
            f"<channel><title>news</title>{rows}</channel></rss>").encode("utf-8")


class Resp:
    def __init__(self, status=200, content=b"", headers=None):
        self.status_code, self.content, self.headers = status, content, headers or {}

    def raise_for_status(self):
        if self.status_code >= 400:
            raise RuntimeError(f"HTTP {self.status_code}")


NOW = time.time()
LONG = "Word " * 100
XML = feed([
    ("New &amp; shiny goods", "https://hololivepro.com/news/1/", NOW - 3600, f"<p>Hello <b>world</b></p> {LONG}",
     '<p>x</p><img class="a" src="https://hololivepro.com/img/1.jpg" width="1">'),
    ("Older", "https://hololivepro.com/news/2/", NOW - 86400 * 3, "<p>short</p>", "<p>no picture</p>"),
    ("Ancient", "https://hololivepro.com/news/3/", NOW - 86400 * 40, "old", ""),
])

# --- parsing
items = on.parse_feed(XML)
check([i["url"] for i in items] == ["https://hololivepro.com/news/1/", "https://hololivepro.com/news/2/",
                                    "https://hololivepro.com/news/3/"], "items newest first")
a = items[0]
check(a["title"] == "New & shiny goods" and a["source"] == "hololive" and a["official"] is True
      and abs(a["date"] - int(NOW - 3600)) <= 1, "title (unescaped) / source / official / pubDate")
check(a["image"] == "https://hololivepro.com/img/1.jpg" and items[1]["image"] == "", "first <img> of content:encoded, else empty")
check(a["summary"].startswith("Hello world Word") and "<" not in a["summary"] and len(a["summary"]) <= 205, "summary stripped of HTML, ~200 chars")
check(on.strip_html("") == "" and on.strip_html("<p>a</p>") == "a", "strip_html edge cases")
for bad in (b"", b"<html><body>nope", b"<rss><channel><item><title>x</title></item></channel></rss>"):
    try:
        got = on.parse_feed(bad)
    except ValueError:
        got = "error"
    check(got in ("error", []), f"broken feed does not crash ({bad[:20]!r})")

# --- the job
tmp_root = os.path.join(HERE, "..", "data", "tmp")
os.makedirs(tmp_root, exist_ok=True)
tmp = tempfile.mkdtemp(dir=tmp_root)
try:
    cache = os.path.join(tmp, "officialnews.json")
    calls, logs, news = [], [], []
    state = {"resp": Resp(200, XML, {"ETag": '"v1"', "Last-Modified": "Mon, 01 Jan 2026 00:00:00 GMT"})}

    def fake_get(url, headers):
        calls.append((url, dict(headers)))
        r = state["resp"]
        if isinstance(r, Exception):
            raise r
        return r

    job = on.OfficialNews(lambda *a: logs.append(a), news.append, cache_file=cache, http_get=fake_get)
    check(job.stale(), "stale before the first read")
    check(job.refresh() == 2 and news == [2], "first read: 2 new items (the 40-day-old one isn't kept), on_new(2)")
    check(calls[0][0] == on.FEED_URL and calls[0][1] == {}, "official feed URL, no conditional headers the first time")
    rows = job.items()
    check(len(rows) == 2 and rows[0]["id"] == "https://hololivepro.com/news/1/", "items() newest first, last 7 days")
    check(not job.stale(), "fresh right after a read")
    job.refresh_async()
    time.sleep(0.2)
    check(len(calls) == 1, "no new request while fresh")

    job.cache["fetched"] = 0
    state["resp"] = Resp(304)
    check(job.refresh() == 0 and calls[-1][1].get("If-None-Match") == '"v1"'
          and calls[-1][1].get("If-Modified-Since") == "Mon, 01 Jan 2026 00:00:00 GMT", "304: conditional headers sent, nothing new")
    check(len(job.items()) == 2 and not job.stale(), "304 keeps the cache and counts as a read")

    job.cache["fetched"] = 0
    state["resp"] = Resp(200, b"<html>garbage", {})
    check(job.refresh() == 0 and logs and len(job.items()) == 2, "a broken feed is logged, the cache stays")
    job.cache["fetched"] = 0
    state["resp"] = RuntimeError("offline")
    check(job.refresh() == 0 and "offline" in job.error and len(job.items()) == 2, "a network error is never fatal")

    # one more item later: only that one is new
    job.cache["fetched"] = 0
    state["resp"] = Resp(200, feed([("Fresh", "https://hololivepro.com/news/4/", NOW - 60, "d", "")]), {})
    check(job.refresh() == 1 and news[-1] == 1 and len(job.items()) == 3, "a new item arrives -> on_new(1)")

    # the cache keeps 30 days
    job.cache["items"]["https://hololivepro.com/news/9/"] = {"id": "https://hololivepro.com/news/9/", "date": int(NOW - 31 * 86400)}
    job.cache["items"]["https://hololivepro.com/news/8/"] = {"id": "https://hololivepro.com/news/8/", "date": int(NOW - 20 * 86400),
                                                              "source": "hololive", "title": "t", "summary": "", "url": "u", "image": "", "official": True}
    job.cache["fetched"] = 0
    state["resp"] = Resp(304)
    job.refresh()
    ids = set(job.cache["items"])
    check("https://hololivepro.com/news/9/" not in ids and "https://hololivepro.com/news/8/" in ids, "cache drops items older than 30 days, keeps 20-day-old ones")
    check(all(i["id"] != "https://hololivepro.com/news/8/" for i in job.items(days=7)), "items() only the last 7 days")
    check(len(on.OfficialNews(lambda *a: None, None, cache_file=cache, http_get=fake_get).cache["items"]) == len(ids), "saved to disk and reloaded")

    # --- official X accounts in the tweet job
    UTC_ = datetime.timezone.utc

    def kw(tid, handle, content, ts):
        return {"tweet_id": tid, "retweet_id": 0, "quote_id": 0, "quoted_id": 0, "reply_id": 0,
                "date": datetime.datetime.fromtimestamp(ts, UTC_), "author": {"name": handle, "nick": handle},
                "content": content, "count": 0}

    settings = {"tweets_enabled": True, "official_x": ["hololivetv", "@Hololive_En"]}
    tcache, cookies = os.path.join(tmp, "tweets.json"), os.path.join(tmp, "x-cookies.txt")
    open(cookies, "w").write("# Netscape\n")
    tjob = tw.Tweets(settings, lambda *a: None, lambda n: None, lambda: {"youtube:UC1": "pekora"}, cookies, cache_file=tcache)
    check(sorted(tjob.official_handles()) == ["hololive_en", "hololivetv"], "official_x handles normalised")
    check(sorted(tjob._handles()) == ["hololive_en", "hololivetv", "pekora"], "official accounts fetched alongside followed ones")
    check(sorted(tjob._handles(official=False)) == ["pekora"], "...but not part of the followed set")

    tw.run_gallery_dl = lambda *a, **k: [(kw({"pekora": 1, "hololivetv": 2, "hololive_en": 3}[a[0].lower()], a[0], f"Line one of {a[0]}\nline two", int(NOW - 600)), [])]
    for _ in range(3):
        job_ = tjob._next()
        if not job_:
            break
        key, args, label = job_
        entry = tjob._fetch(*args)
        tjob._store(key, entry)
    check(tjob._next() is None, "all three accounts read")
    posts = tjob.feed()
    check([t["handle"] for t in posts] == ["pekora"], "official accounts' tweets are NOT on the Posts list (feed)")
    off = tjob.official_feed()
    check(sorted(t["handle"] for t in off) == ["hololive_en", "hololivetv"] and all(t["official"] is True for t in off),
          "official_feed(): the official tweets, marked official")
    check(tjob.activity()["total"] == 1, "progress counts only the followed accounts")
    check(all(t.get("official") is None for t in posts), "followed tweets aren't marked official")

    # --- the event / API shape (shell/events.py _home_news) built on a stand-in app
    from shell.events import EventsMixin

    class App(EventsMixin):
        officialnews, tweets = job, tjob
    rows = App()._home_news()
    check(rows == sorted(rows, key=lambda r: r["date"], reverse=True), "home_news newest first")
    x = [r for r in rows if r["source"] == "x"]
    check(len(x) == 2 and all(set(r) >= {"id", "source", "title", "summary", "url", "date", "image", "official", "account"}
                              and r["official"] is True for r in x), "X items carry the contract keys")
    xi = next(r for r in x if r["account"] == "hololivetv")
    check(xi["title"] == "Line one of hololivetv" and xi["summary"].endswith("line two") and xi["url"].endswith("/status/2")
          and xi["image"] == "", "X item: title = first line, summary = text, url = tweet url")
    hl = [r for r in rows if r["source"] == "hololive"]
    check(hl and all(set(r) >= {"id", "source", "title", "summary", "url", "date", "image", "official"} for r in hl), "hololive items carry the contract keys")

    # --- recent uploads (monitor): fake feeds, no network
    class Follows:
        def update_meta(self, *a, **k):
            pass

        def all(self):
            return []

    class Log:
        def __call__(self, *a):
            pass
    m = mon.Monitor({}, Follows(), lambda s: None, lambda s: None, Log())
    feeds = {"UCa": ("Alpha", [{"video_id": "v_new", "title": "New video", "published": int(NOW - 3600)},
                               {"video_id": "v_live", "title": "Stream", "published": int(NOW - 7200)},
                               {"video_id": "v_up", "title": "Soon", "published": int(NOW - 7300)},
                               {"video_id": "v_old", "title": "Last week", "published": int(NOW - 86400 * 4)},
                               {"video_id": "v_pend", "title": "Unchecked", "published": int(NOW - 600)}]),
             "UCb": ("Beta", [{"video_id": "v_b", "title": "Beta video", "published": int(NOW - 40 * 3600)}])}
    ytcheck.rss = lambda cid: feeds[cid]
    m._start_step = lambda *a, **k: None
    m._tick = lambda *a, **k: None
    m._discover([{"id": "UCa", "name": "Alpha"}, {"id": "UCb", "name": "Beta"}], False, [], {})
    m._cands.pop("v_new", None)
    m._cands.pop("v_b", None)
    m.streams = {"youtube:v_live": {"status": "live"}, "youtube:v_up": {"status": "upcoming"}}
    m._cands.pop("v_live", None)
    m._cands.pop("v_up", None)
    up = m.recent_uploads()
    check([u["video_id"] for u in up] == ["v_new", "v_b"], "uploads: last 48 h, newest first, live / upcoming / pending / older left out")
    u = up[0]
    check(u == {"key": "youtube:UCa", "video_id": "v_new", "title": "New video", "date": int(NOW - 3600),
                "thumbnail": "https://i.ytimg.com/vi/v_new/mqdefault.jpg", "url": "https://www.youtube.com/watch?v=v_new",
                "channel": "Alpha"}, "upload item has the contract keys")
    fired = []
    m.on_uploads = lambda: fired.append(1)
    m._notify_uploads()
    m._notify_uploads()
    check(fired == [1], "event fires once, and again only when the set changes")
    m.streams["youtube:v_b"] = {"status": "upcoming"}
    m._notify_uploads()
    check(fired == [1, 1] and [u["video_id"] for u in m.recent_uploads()] == ["v_new"], "a video that turns out to be a stream drops out + event")
finally:
    shutil.rmtree(tmp, ignore_errors=True)

print("\nALL OK" if ok else "\nFAILED")
sys.exit(0 if ok else 1)

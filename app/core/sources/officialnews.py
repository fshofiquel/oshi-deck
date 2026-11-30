"""hololive production's official news (https://hololivepro.com/news_en/feed/, the site's own public RSS 2.0 feed).

One request every 30 minutes at most (If-Modified-Since / ETag, 15 s timeout), read in the background; home_news()
may poke it when the cache is older than that. Only the standard XML parser is used, defensively (a broken feed is
logged and ignored). Items: title, link, pubDate, description, content:encoded (its first <img> = the picture).

data/officialnews.json: {"items": {id: {"id","source","title","summary","url","date","image","official"}},
                         "etag": str, "modified": str, "fetched": t}
Items older than 30 days are dropped. on_new(n) when new items arrived.
"""
import os
import re
import threading
import time
import xml.etree.ElementTree as ET
from email.utils import parsedate_to_datetime
from html import unescape

import requests

from core.common.job import BackgroundJob

_FETCHING = threading.Lock()            # one request at a time (see refresh)
MAX_BYTES = 5 * 1024 * 1024             # an RSS feed of the last news items is a few hundred KB
from core.desktop.settings import DATA_DIR

CACHE_FILE = os.path.join(DATA_DIR, "officialnews.json")
FEED_URL = "https://hololivepro.com/news_en/feed/"
UA = "OshiDeck/2.x (personal desktop app; official news)"
INTERVAL = 30 * 60
KEEP_DAYS = 30
SUMMARY_CHARS = 200
TIMEOUT = 15
_CONTENT = "{http://purl.org/rss/1.0/modules/content/}encoded"
_IMG = re.compile(r"<img\b[^>]*?\bsrc\s*=\s*[\"']([^\"']+)[\"']", re.I)


def strip_html(text, limit=SUMMARY_CHARS):
    t = re.sub(r"<(script|style)\b.*?</\1>", " ", text or "", flags=re.I | re.S)
    t = re.sub(r"<[^>]+>", " ", t)
    t = re.sub(r"\s+", " ", unescape(t)).strip()
    t = re.sub(r"\s*(\[…\]|\[\.\.\.\]|Read more.*)$", "", t).strip()
    if len(t) > limit:
        t = t[:limit].rsplit(" ", 1)[0].rstrip(" ,.;:-") + "…"
    return t


def parse_feed(xml_text):
    """RSS 2.0 text -> [item dict], newest first. Raises ValueError when it isn't a readable feed."""
    try:
        root = ET.fromstring(xml_text if isinstance(xml_text, bytes) else (xml_text or "").encode("utf-8"))
    except ET.ParseError as e:
        raise ValueError(f"not a readable feed ({e})")
    out = []
    for it in root.iter("item"):
        def txt(tag):
            el = it.find(tag)
            return (el.text or "").strip() if el is not None and el.text else ""
        title, link = unescape(txt("title")), txt("link")
        if not title or not link.startswith("http"):
            continue
        try:
            date = int(parsedate_to_datetime(txt("pubDate")).timestamp())
        except (TypeError, ValueError, IndexError):
            continue
        body = txt(_CONTENT)
        m = _IMG.search(body) or _IMG.search(txt("description"))
        image = unescape(m.group(1)) if m else ""
        out.append({"id": txt("guid") or link, "source": "hololive", "title": title,
                    "summary": strip_html(txt("description") or body), "url": link, "date": date,
                    "image": image if image.startswith("http") else "", "official": True})
    out.sort(key=lambda i: i["date"], reverse=True)
    return out


class OfficialNews(BackgroundJob):
    name = "Official news"

    def __init__(self, log, on_new, cache_file=None, http_get=None):
        super().__init__(cache_file or CACHE_FILE, root=None,
                         default=lambda: {"items": {}, "etag": "", "modified": "", "fetched": 0})
        self.log, self.on_new = log, on_new
        self._get = http_get or self._http_get
        self._started = False
        self._s = None

    def start(self):
        if not self._started:
            self._started = True
            self._start_thread()

    def _http_get(self, url, headers):
        if self._s is None:
            self._s = requests.Session()
            self._s.headers["User-Agent"] = UA
        return self._s.get(url, headers=headers, timeout=TIMEOUT)

    def items(self, days=7):
        cut = time.time() - days * 86400
        with self._lock:
            rows = [dict(i) for i in self.cache["items"].values() if i.get("date", 0) >= cut]
        rows.sort(key=lambda i: i["date"], reverse=True)
        return rows

    def stale(self):
        with self._lock:
            return time.time() - self.cache.get("fetched", 0) >= INTERVAL

    def refresh(self):
        """One conditional request. -> number of new items. Never raises (failures are logged). One at a time:
        the background loop and an on-demand refresh at start-up can't send two requests at once."""
        if not _FETCHING.acquire(blocking=False):
            return 0
        try:
            return self._refresh()
        finally:
            _FETCHING.release()

    def _refresh(self):
        with self._lock:
            hdr = {}
            if self.cache.get("etag"):
                hdr["If-None-Match"] = self.cache["etag"]
            if self.cache.get("modified"):
                hdr["If-Modified-Since"] = self.cache["modified"]
        now = time.time()
        try:
            r = self._get(FEED_URL, hdr)
            if r.status_code == 304:
                items = None
            else:
                r.raise_for_status()
                if len(r.content) > MAX_BYTES:
                    raise ValueError(f"feed too large ({len(r.content) // 1024} KB)")
                items = parse_feed(r.content)
            self.error = ""
        except Exception as e:
            self.error = f"{self.name}: {e}"
            try:
                self.log("news", "warning", f"Official news: {e}")
            except Exception:
                pass
            with self._lock:
                self.cache["fetched"] = now          # don't hammer a failing site: next try in INTERVAL
            self._save()
            return 0
        new = 0
        cut = now - KEEP_DAYS * 86400
        with self._lock:
            if items is not None:
                for i in items:
                    if i["date"] >= cut and i["id"] not in self.cache["items"]:
                        new += 1
                    if i["date"] >= cut:
                        self.cache["items"][i["id"]] = i
                hd = getattr(r, "headers", None) or {}
                self.cache["etag"] = hd.get("ETag", "") or ""
                self.cache["modified"] = hd.get("Last-Modified", "") or ""
            for k in [k for k, v in self.cache["items"].items() if v.get("date", 0) < cut]:
                del self.cache["items"][k]
            self.cache["fetched"] = now
        self._save()
        if new and self.on_new:
            try:
                self.on_new(new)
            except Exception:
                pass
        return new

    def refresh_async(self):
        """Read it in the background now if the cache is older than 30 minutes."""
        if self.stale() and not getattr(self, "_busy", False):
            self._busy = True

            def run():
                try:
                    self.refresh()
                finally:
                    self._busy = False
            threading.Thread(target=run, name="news-refresh", daemon=True).start()

    def _loop(self):
        while True:
            self._tick("reading the feed")
            if self.stale():
                self.refresh()
            with self._lock:
                wait = max(60.0, INTERVAL - (time.time() - self.cache.get("fetched", 0)))
            self._sleep(wait)

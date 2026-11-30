"""Talents' outfits for the talent page (About > Outfits), checked daily for new ones.

Sources (the wikis' normal public API, like vtwiki.py / talentlogos.py):
1. Hololive Fan Wiki (https://hololive.wiki): the page's "Image Gallery" tab "Costumes" (or "Outfits") -
   each outfit's full-body art with its caption ("Fourth full body (by Yuuki Hagure)") and 3D-model shots.
   Accepted only when the page names the followed YouTube channel (like talentlogos.py).
2. Otherwise the Virtual YouTuber wiki page vtwiki.py matched: the infobox's image gallery (model versions,
   e.g. Dokibird "Main" / "Original").
Image URLs come from action=query&prop=imageinfo (a thumbnail 360 px wide + the original).

data/outfits.json: {"pages": {wiki page: {"fetched", "source", "page_url", "outfits": [{file, name, artist,
model3d, url, thumb, first_seen}], "miss"}}, "news": [{page, key, talent, file, name, artist, thumb, url, time}]}
Re-read daily (one talent every ~6 s); a file that wasn't there before (not on the first read) is new:
on_new([news]) -> notification, "New" badge, a card in Posts. News older than 30 days are dropped.
"""
import os
import re
import time

import requests

from core.common.job import LookupJob
from core.desktop.settings import DATA_DIR

CACHE_FILE = os.path.join(DATA_DIR, "outfits.json")
HOLO_API = "https://hololive.wiki/w/api.php"
FANDOM_API = "https://virtualyoutuber.fandom.com/api.php"
UA = "StreamlinkYouTubeGUI/1.0 (personal desktop app; talent outfits)"
HIT_TTL = 86400               # daily
MISS_TTL = 7 * 86400
NEWS_DAYS = 30
THUMB_W = 360


# ------------------------------------------------------------------ parsing (pure)
def clean_caption(text):
    """Wiki caption markup -> (name, artist). "[[Nonstop Story]] Full Illustration<br />(by [https://x Narumi])"."""
    t = text or ""
    t = re.sub(r"\[\[(?:[^|\]]*\|)?([^\]]*)\]\]", r"\1", t)                 # [[page|label]] -> label
    t = re.sub(r"\[https?://\S+\s+([^\]]*)\]", r"\1", t)                    # [url label] -> label
    t = re.sub(r"\[https?://\S+\]", "", t)
    t = re.sub(r"'{2,}", "", t)
    parts = [p.strip() for p in re.split(r"<br\s*/?>", t, flags=re.I) if p.strip()]
    t = " ".join(parts)
    t = re.sub(r"<[^>]+>", "", t).strip()
    artist = ""
    m = re.search(r"\(?\bby\s+([^()]+?)\)?\s*$", t, re.I)
    if m:
        artist = m.group(1).strip()
        t = t[:m.start()].strip(" -(")
    return t.strip(), artist


def gallery_entries(block):
    """Lines of a <gallery> block -> [(file name, caption)]."""
    out = []
    for line in (block or "").splitlines():
        line = line.strip()
        if not line or line.startswith("<"):
            continue
        name, _, cap = line.partition("|")
        name = re.sub(r"^(?:File|Image)\s*:\s*", "", name.strip(), flags=re.I).strip()
        if re.search(r"\.(png|jpe?g|webp|gif)$", name, re.I):
            out.append((name, cap.strip()))
    return out


def holo_costumes(wikitext):
    """The "Costumes" / "Outfits" tab of a Hololive Fan Wiki page -> [(file, caption)] (or [])."""
    m = re.search(r"(?:Costumes?|Outfits?)\s*=\s*<gallery[^>]*>([\s\S]*?)</gallery>", wikitext or "", re.I)
    return gallery_entries(m.group(1)) if m else []


def fandom_versions(wikitext):
    """The infobox image gallery of a Virtual YouTuber wiki page (model versions) -> [(file, caption)]."""
    m = re.search(r"\|\s*image1\s*=\s*<gallery[^>]*>([\s\S]*?)</gallery>", wikitext or "", re.I)
    return gallery_entries(m.group(1)) if m else []


def to_outfits(entries):
    """[(file, caption)] -> outfit dicts (3D-model shots marked, so the UI can fold them)."""
    out = []
    for f, cap in entries:
        name, artist = clean_caption(cap)
        out.append({"file": f, "name": name or os.path.splitext(f)[0], "artist": artist,
                    "model3d": bool(re.search(r"\b3D\b", cap + " " + f, re.I))})
    return out


# ------------------------------------------------------------------ the job
class Outfits(LookupJob):
    name = "Outfits"
    SPACING = 6.0
    IDLE_WAIT = 600
    FAIL_WAIT = 300
    CLEAR_ACTION = True

    def __init__(self, log, on_new, vtwiki, follows_fn=None, cache_file=None):
        super().__init__(cache_file or CACHE_FILE, root=None, default=lambda: {"pages": {}, "news": []})
        self.log, self.on_new, self.vtwiki = log, on_new, vtwiki
        self._follows_fn = follows_fn or (lambda: [])
        self._s = requests.Session()
        self._s.headers["User-Agent"] = UA            # the wikis ask automated clients for a descriptive UA
        self._started = False
        self._news = []

    def start(self):
        if not self._started:
            self._started = True
            self._start_thread()

    # -- which pages: vtwiki's match per followed channel; one entry per page (a talent's channels share it)
    def _pages_of_follows(self):
        vt = self.vtwiki
        cache = getattr(vt, "cache", None) if vt is not None else None
        if not isinstance(cache, dict):
            return {}
        lock = getattr(vt, "_lock", None)
        if lock is not None:
            with lock:
                cache = dict(cache)
        try:
            follows = [f for f in self._follows_fn() or [] if f.get("provider") and f.get("id")]
        except Exception:
            follows = []
        out = {}
        for f in follows:
            k = f"{f['provider']}:{f['id']}"
            v = cache.get(k)
            if isinstance(v, dict) and v.get("page"):
                out.setdefault(v["page"], {"keys": [], "name": f.get("name") or v["page"]})["keys"].append(k)
        return out

    def page_for(self, keys):
        """The cached outfits of the talent with these channel keys (the talent page), or None."""
        pages = self._pages_of_follows()
        page = next((p for p, v in pages.items() if set(v["keys"]) & set(keys)), None)
        if not page:
            return None
        with self._lock:
            e = (self.cache.get("pages") or {}).get(page)
            return dict(e, page=page) if isinstance(e, dict) and not e.get("miss") else None

    def news(self, days=NEWS_DAYS):
        cut = time.time() - days * 86400
        with self._lock:
            return [dict(n) for n in self.cache.get("news") or [] if n.get("time", 0) >= cut]

    def _next(self):
        pages = self._pages_of_follows()
        now = time.time()
        with self._lock:
            known = dict(self.cache.get("pages") or {})
        order = sorted(pages, key=lambda p: (p in known, (known.get(p) or {}).get("fetched") or 0))
        for p in order:
            e = known.get(p)
            if not isinstance(e, dict) or now - (e.get("fetched") or 0) > (MISS_TTL if e.get("miss") else HIT_TTL):
                return p, (p, pages[p]["keys"], pages[p]["name"]), pages[p]["name"]
        return None

    def _api(self, api, **params):
        r = self._s.get(api, params={**params, "format": "json", "formatversion": 2}, timeout=20)
        r.raise_for_status()
        return r.json()

    def _wikitext(self, api, page, section=None):
        params = {"action": "parse", "page": page, "prop": "wikitext", "redirects": 1}
        if section is not None:
            params["section"] = section
        d = self._api(api, **params)
        if "error" in d:
            if (d["error"] or {}).get("code") in ("missingtitle", "invalidtitle"):
                return None
            raise RuntimeError(f"wiki: {(d['error'] or {}).get('info') or d['error']}")
        p = d.get("parse") or {}
        return p.get("wikitext") or "", p.get("title") or page

    def _images(self, api, files):
        """{file: (url, thumb)} for the files (50 per request)."""
        out = {}
        for i in range(0, len(files), 50):
            d = self._api(api, action="query", titles="|".join("File:" + f for f in files[i:i + 50]),
                          prop="imageinfo", iiprop="url", iiurlwidth=THUMB_W)
            for pg in (d.get("query") or {}).get("pages") or []:
                info = (pg.get("imageinfo") or [{}])[0]
                name = (pg.get("title") or "").split(":", 1)[-1]
                if info.get("url"):
                    out[name.replace("_", " ")] = (info["url"], info.get("thumburl") or info["url"])
        return out

    def _fetch(self, page, keys, name):
        now = time.time()
        yt_ids = [k.split(":", 1)[1] for k in keys if k.startswith("youtube:")]
        entries, source, api, title = [], None, None, page
        if yt_ids:
            w = self._wikitext(HOLO_API, page)
            if w and any(cid in w[0] for cid in yt_ids):       # this page is really about this channel
                entries, source, api, title = holo_costumes(w[0]), "Hololive Fan Wiki", HOLO_API, w[1]
        if not entries:
            w = self._wikitext(FANDOM_API, page, section=0)
            if w:
                entries, source, api, title = fandom_versions(w[0]), "Virtual YouTuber wiki", FANDOM_API, w[1]
        if not entries:
            return {"fetched": now, "miss": True}
        outfits = to_outfits(entries)
        imgs = self._images(api, [o["file"] for o in outfits])
        for o in outfits:
            url, thumb = imgs.get(o["file"].replace("_", " "), (None, None))
            o["url"], o["thumb"] = url, thumb
        outfits = [o for o in outfits if o.get("url")]
        base = "https://hololive.wiki/wiki/" if api == HOLO_API else "https://virtualyoutuber.fandom.com/wiki/"
        return {"fetched": now, "source": source, "page_url": base + title.replace(" ", "_"), "outfits": outfits,
                "_keys": keys, "_name": name}

    def _store(self, page, entry):
        keys, talent = entry.pop("_keys", []), entry.pop("_name", page)
        now = time.time()
        with self._lock:
            pages = self.cache.setdefault("pages", {})
            old = pages.get(page)
            seen = {o["file"]: o for o in (old or {}).get("outfits") or []} if isinstance(old, dict) else {}
            first_read = not isinstance(old, dict) or old.get("miss") or not old.get("outfits")
            news = []
            for o in entry.get("outfits") or []:
                o["first_seen"] = (seen.get(o["file"]) or {}).get("first_seen") or now
                if not first_read and o["file"] not in seen and not o.get("model3d"):
                    news.append({"page": page, "key": keys[0] if keys else "", "talent": talent, "file": o["file"],
                                 "name": o["name"], "artist": o["artist"], "thumb": o["thumb"], "url": o["url"], "time": now})
            pages[page] = entry
            cut = now - NEWS_DAYS * 86400
            self.cache["news"] = [n for n in (self.cache.get("news") or []) if n.get("time", 0) >= cut] + news
            self._news = news
        self._save()

    def _stored(self, page, entry):
        news, self._news = self._news, []
        if news and self.on_new:
            try:
                self.on_new(news)
            except Exception:
                pass

    def _failed(self, label, error):
        try:
            self.log("outfits", "warning", f"Outfits of {label}: {error}")
        except Exception:
            pass

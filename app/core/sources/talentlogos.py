"""Talent name logos (the stylised channel logo, e.g. Usada Pekora's "兎田ぺこら") from the Hololive
Fan Wiki (https://hololive.wiki). Cached in data/talentlogos.json, images in data/logos.

Only YouTube follows that vtwiki.py already matched to a VTuber Fandom wiki page are looked up: the
Hololive Fan Wiki titles its talent pages the same way ("Usada Pekora"). For each of them, slowly
in the background (one channel every ~4 s, 3 small requests each):

1. action=parse of the page (wikitext + image list). The page is only accepted when its infobox
   `YouTube = {{Verified|<channel id>|...}}` is the followed channel itself - never someone
   else's logo.
2. the page's own logo choice `{{TOC Logo|Logo=X.png}}` -> "File:Channel Logo - X.png"; without
   one, the first image named "Channel_Logo_-_...". Its URL comes from action=query&prop=imageinfo.
3. the image itself: trimmed of transparent borders, scaled to at most 160 px high, saved as PNG.
   "light" = the logo is mostly dark, so the UI should put a light backing behind it.

Hits are refreshed after 60 days, misses retried after 14 days.
"""
import base64
import io
import os
import re
import time
from urllib.parse import quote

import requests

from core.common.job import LookupJob
from core.desktop.settings import DATA_DIR
from core.sources.vtwiki import LOGO_DIR

API = "https://hololive.wiki/w/api.php"
CACHE_FILE = os.path.join(DATA_DIR, "talentlogos.json")
UA = "StreamlinkYouTubeGUI/1.0 (personal desktop app; talent name logos)"
HIT_TTL = 60 * 86400
MISS_TTL = 14 * 86400
MAX_H = 160                  # px; never upscaled
MAX_W = 800                  # px; only very wide logos hit this
MAX_BYTES = 15 * 1024 * 1024
MAX_DATA_URL = 400_000       # bytes of PNG handed to the UI as a data: URL
DARK = 0.35                  # mean luminance below this -> "light" (needs a light backing)
MIMES = ("image/png", "image/jpeg", "image/webp")
LOGO_PREFIX = "Channel Logo - "


# ------------------------------------------------------------- parsing
def _norm(title):
    """File title as the API writes it: spaces, no "File:" prefix, first letter upper-case."""
    t = re.sub(r"[_\s]+", " ", (title or "").strip())
    t = re.sub(r"^(?:File|Image)\s*:\s*", "", t, flags=re.I).strip()
    return t[:1].upper() + t[1:]


def channel_ids(wikitext):
    """The YouTube channel ids in the infobox's `YouTube =` field ({{Verified|UC...|...}})."""
    out = []
    for m in re.finditer(r"^\|[ \t]*YouTube[ \t]*=[ \t]*(.*)$", wikitext or "", re.M):
        out += re.findall(r"\{\{\s*Verified\s*\|\s*(UC[\w-]{22})\s*[|}]", m.group(1))
    return out


def parse_page(wikitext, images, channel_id):
    """A Hololive Fan Wiki talent page -> "File:Channel Logo - ....png", or None when the page's
    YouTube channel isn't `channel_id` (strict) or it has no channel logo."""
    if not channel_id or channel_id not in channel_ids(wikitext):
        return None
    m = re.search(r"\{\{\s*TOC[ _]Logo\s*\|(?:[^{}]*?\|)?\s*Logo\s*=\s*([^|}\n]+)", wikitext or "", re.I)
    if m:
        name = _norm(m.group(1))
        if name:
            if not name.lower().startswith(LOGO_PREFIX.lower()):
                name = LOGO_PREFIX + name
            return "File:" + name
    for img in images or []:
        if re.sub(r"\s", "_", img or "").startswith("Channel_Logo_-_"):
            return "File:" + _norm(img)
    return None


# -------------------------------------------------------------- images
def light_flag(img):
    """True when the logo's visible pixels (alpha > 128) are mostly dark (mean luminance < 0.35)."""
    from PIL import ImageStat
    img = img.convert("RGBA")
    mask = img.getchannel("A").point(lambda v: 255 if v > 128 else 0)
    if mask.getbbox() is None:
        return False
    lum = img.convert("RGB").convert("L")
    return ImageStat.Stat(lum, mask).mean[0] / 255.0 < DARK


def process_image(data):
    """Image bytes -> (PNG bytes, light). Trims transparent borders, scales to at most MAX_H px
    high (keeps the aspect, never upscales). Raises ValueError for anything that isn't a usable
    image."""
    from PIL import Image
    if not data or len(data) > MAX_BYTES:
        raise ValueError("no image data" if not data else "image too large")
    try:
        img = Image.open(io.BytesIO(data))
        if img.format not in ("PNG", "JPEG", "MPO", "WEBP"):
            raise ValueError(f"unsupported image format {img.format}")
        img.load()
        img = img.convert("RGBA")
    except ValueError:
        raise
    except Exception as e:                       # PIL's UnidentifiedImageError, DecompressionBomb...
        raise ValueError(f"not a usable image ({e})") from e
    box = img.getchannel("A").point(lambda v: 255 if v > 8 else 0).getbbox()
    if box is None:
        raise ValueError("image is fully transparent")
    img = img.crop(box)
    w, h = img.size
    scale = min(1.0, MAX_H / h, MAX_W / w)
    if scale < 1.0:
        img = img.resize((max(1, round(w * scale)), max(1, round(h * scale))), Image.LANCZOS)
    light = light_flag(img)
    out = io.BytesIO()
    img.save(out, "PNG", optimize=True)
    return out.getvalue(), light


def file_name(key):
    return "talent_" + re.sub(r"[^A-Za-z0-9_-]", "_", key) + ".png"


# ---------------------------------------------------------------- class
class TalentLogos(LookupJob):
    name = "Talent logos"
    SPACING = 4.0
    IDLE_WAIT = 300
    FAIL_WAIT = 60
    CLEAR_ACTION = True

    def __init__(self, log, on_update, vtwiki):
        super().__init__(CACHE_FILE)        # {"channels": {"provider:id": entry}}
        self.log = log                      # fn(source, level, msg)
        self.on_update = on_update          # fn() after a new logo was saved
        self.vtwiki = vtwiki
        self._s = requests.Session()
        # the wiki asks automated clients for a descriptive User-Agent (no personal details sent)
        self._s.headers["User-Agent"] = UA
        self._follows_fn = lambda: []
        self._started = False
        self._data = {}                     # file name -> data: URL (or None)

    # ------------------------------------------------------------- api
    def start(self, follows_fn):
        """Background lookups, one channel every ~4 s: YouTube follows vtwiki matched to a page.
        Never-looked-up first (newest follows first), then the oldest entries that are due."""
        self._follows_fn = follows_fn
        if not self._started:
            self._started = True
            self._start_thread()

    def logos(self):
        """{"provider:id": {"src": data: URL, "light": bool}} for hits whose file exists."""
        with self._lock:
            hits = {k: (v["file"], bool(v.get("light"))) for k, v in self.cache.items()
                    if isinstance(v, dict) and not v.get("miss") and v.get("file")}
        out = {}
        for k, (name, light) in hits.items():
            src = self._data_url(name)
            if src:
                out[k] = {"src": src, "light": light}
        return out

    def activity(self):
        cands = self._candidates()
        with self._lock:
            done = sum(1 for k in cands if k in self.cache)
            found = sum(1 for k in cands if (self.cache.get(k) or {}).get("file"))
        return {"busy": done < len(cands) or bool(self.action), "done": done, "total": len(cands),
                "found": found, "action": self.action, "error": self.error}

    # ------------------------------------------------------- internals
    def _data_url(self, name):
        if name not in self._data:
            try:
                with open(os.path.join(LOGO_DIR, name), "rb") as fh:
                    data = fh.read()
                self._data[name] = ("data:image/png;base64," + base64.b64encode(data).decode()
                                    if 0 < len(data) < MAX_DATA_URL else None)
            except OSError:
                return None                 # not cached: the file may appear later
        return self._data[name]

    def _pages(self):
        """{"provider:id": wiki page title} from vtwiki's cache."""
        vt = self.vtwiki
        cache = getattr(vt, "cache", None) if vt is not None else None
        if not isinstance(cache, dict):
            return {}
        lock = getattr(vt, "_lock", None)
        if lock is not None:
            with lock:
                cache = dict(cache)
        else:
            cache = dict(cache)
        return {k: v["page"] for k, v in cache.items() if isinstance(v, dict) and v.get("page")}

    def _candidates(self):
        pages = self._pages()
        try:
            follows = [f for f in (self._follows_fn() or []) if f.get("provider") == "youtube" and f.get("id")]
        except Exception:
            follows = []
        return {f"youtube:{f['id']}": (f, pages[f"youtube:{f['id']}"])
                for f in follows if f"youtube:{f['id']}" in pages}

    def _due(self):
        cands = self._candidates()
        if not cands:
            return None
        now = time.time()
        with self._lock:
            cache = dict(self.cache)

        def due(k):
            c = cache.get(k)
            if not isinstance(c, dict):
                return True
            return now - (c.get("fetched") or 0) > (MISS_TTL if c.get("miss") else HIT_TTL)

        order = (sorted((k for k in cands if k not in cache), key=lambda k: -(cands[k][0].get("added") or 0))
                 + sorted((k for k in cands if k in cache), key=lambda k: (cache.get(k) or {}).get("fetched") or 0))
        for k in order:
            if due(k):
                return k, cands[k][0], cands[k][1]
        return None

    # ------------------------------------------------- loop (core/common/job.py)
    def _next(self):
        job = self._due()
        if job is None:
            return None
        key, follow, page = job
        return key, (follow["id"], page), page

    def _fetch(self, channel_id, page):
        return self.lookup(channel_id, page)

    def _failed(self, label, error):
        try:
            self.log("talentlogos", "warning", f"Talent logo of {label}: {error}")
        except Exception:
            pass

    def _store(self, key, entry):
        png = entry.pop("_png", None)
        if png is not None:
            os.makedirs(LOGO_DIR, exist_ok=True)
            path = os.path.join(LOGO_DIR, entry["file"])
            with open(path + ".tmp", "wb") as fh:
                fh.write(png)
            os.replace(path + ".tmp", path)
            self._data.pop(entry["file"], None)
        with self._lock:
            self.cache[key] = entry
        self._save()

    def _stored(self, key, entry):
        if not entry.get("miss"):
            self.on_update()

    # ----------------------------------------------------------- lookup
    def _api(self, **params):
        r = self._s.get(API, params={**params, "format": "json", "formatversion": 2}, timeout=20)
        r.raise_for_status()
        return r.json()

    def lookup(self, channel_id, page):
        """Entry for this channel (a hit carries the PNG as "_png" until _store writes it);
        raises on network trouble (retried later)."""
        now = time.time()

        def miss(title=None):
            return {"fetched": now, "page": title, "file": None, "light": False, "source": None, "miss": True}

        d = self._api(action="parse", page=page, prop="wikitext|images", redirects=1)
        if "error" in d:
            if (d["error"] or {}).get("code") in ("missingtitle", "invalidtitle"):
                return miss()
            raise RuntimeError(f"wiki: {(d['error'] or {}).get('info') or d['error']}")
        p = d.get("parse") or {}
        title = p.get("title") or page
        logo = parse_page(p.get("wikitext") or "", p.get("images") or [], channel_id)
        if not logo:
            return miss(title)
        q = self._api(action="query", prop="imageinfo", iiprop="url|mime|size", titles=logo)
        pg = ((q.get("query") or {}).get("pages") or [{}])[0]
        info = (pg.get("imageinfo") or [None])[0]
        if pg.get("missing") or not info or not info.get("url"):
            return miss(title)
        if info.get("mime") not in MIMES or (info.get("size") or 0) > MAX_BYTES:
            return miss(title)
        r = self._s.get(info["url"], timeout=30, stream=True)
        try:
            if r.status_code in (403, 404, 410):
                return miss(title)
            r.raise_for_status()
            if int(r.headers.get("Content-Length") or 0) > MAX_BYTES:
                return miss(title)
            data = b""
            for chunk in r.iter_content(65536):
                data += chunk
                if len(data) > MAX_BYTES:
                    return miss(title)
        finally:
            r.close()
        try:
            png, light = process_image(data)
        except ValueError as e:
            try:
                self.log("talentlogos", "info", f"Talent logo {logo}: {e}")
            except Exception:
                pass
            return miss(title)
        source = info.get("descriptionurl") or "https://hololive.wiki/wiki/" + quote(logo.replace(" ", "_"))
        return {"fetched": now, "page": title, "file": file_name(f"youtube:{channel_id}"), "light": light,
                "source": source, "miss": False, "_png": png}

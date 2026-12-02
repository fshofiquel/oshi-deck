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

Without a Hololive Fan Wiki logo (other companies, indies, Twitch), the VTuber Fandom wiki page
vtwiki.py matched (and its "/Gallery" tab) is searched for the talent's OWN name logo - a file named
just "<talent name> Logo" (own_logo(): agency / unit / show logos, fan logos and thumbnails don't
count). That page was already confirmed to be this channel's by vtwiki.

Your own logos win over both: an image in data/talent-logos named after the channel ("<name>.png",
"@handle.png", "<channel id>.png") or set with right-click > Set logo (saved as "<provider>_<id>.png").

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
from core.common.store import write_bytes
from core.desktop.settings import DATA_DIR
from core.sources.vtwiki import API as FANDOM_API, LOGO_DIR

USER_DIR = os.path.join(DATA_DIR, "talent-logos")     # your own logos (drop-in / right-click > Set logo)
USER_EXTS = (".png", ".jpg", ".jpeg", ".webp")
# besides the talent's name and "logo", a file name may only contain these words to count as their own
# name logo ("Projekt-Melody-Logo.png", "Logo pikamee.png" - not "Kizuna AI - Nobangumi Logo.png")
_OWN_LOGO_WORDS = {"official", "new", "transparent", "text", "wordmark", "name", "channel", "ch", "white", "black",
                   "color", "colour", "clean", "full", "main", "the", "v2", "1", "2", "01", "02"}

API = "https://hololive.wiki/w/api.php"
CACHE_FILE = os.path.join(DATA_DIR, "talentlogos.json")
UA = "OshiDeck/2.0 (personal desktop app; talent name logos)"
HIT_TTL = 60 * 86400
PARSER = 2                   # 2.8.3: misses recorded by an older parser are looked up again right away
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
    """The YouTube channel ids in the infobox's `YouTube =` field: any template whose first value is the id -
    {{Verified|UC...|...}} and (2.8.3) {{Official Artist Channel|UC...|...}}, which the wiki uses for talents with
    YouTube's artist badge (Tokino Sora, Mori Calliope... - their logos were all missed before)."""
    out = []
    for m in re.finditer(r"^\|[ \t]*YouTube[ \t]*=[ \t]*(.*)$", wikitext or "", re.M):
        out += re.findall(r"\{\{[^{}|]+\|\s*(UC[\w-]{22})\s*[|}]", m.group(1))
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


_NAME_FILLER = {"the", "and", "channel", "official", "vtuber"}      # not a name: never the "first / last name"


def own_logo(filename, page):
    """Is this wiki file the talent's own name logo? (see _OWN_LOGO_WORDS)"""
    words = re.findall(r"[a-z0-9]+", os.path.splitext(_norm(filename))[0].lower())
    name = {w for w in re.findall(r"[a-z0-9]+", (page or "").lower()) if len(w) >= 3}
    parts = [w for w in re.findall(r"[a-z0-9]+", (page or "").lower()) if len(w) >= 3 and w not in _NAME_FILLER]
    # their first or last name must be in it (one shared generic word isn't enough)
    if "logo" not in words or not parts or not {parts[0], parts[-1]} & set(words):
        return False
    return all(w in _OWN_LOGO_WORDS for w in words if w != "logo" and w not in name)


def user_file_stem(key):
    """"youtube:UC..." -> "youtube_UC..." (the file right-click > Set logo writes)."""
    return re.sub(r"[^A-Za-z0-9_-]", "_", key.replace(":", "_", 1))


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
        self._fs = requests.Session()       # the VTuber Fandom wiki (fallback)
        self._fs.headers["User-Agent"] = UA
        self._user = {}                     # own logo path -> (mtime, size, data URL, light)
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
        out.update(self._user_logos())
        return out

    # ---------------------------------------------------------- own logos
    def _user_logos(self):
        """{"provider:id": {"src", "light", "own": True}} from data/talent-logos."""
        try:
            # the same name as .png and .jpg: the .png wins (sorted so the .png comes last)
            names = sorted((n for n in os.listdir(USER_DIR) if n.lower().endswith(USER_EXTS)),
                           key=lambda n: (os.path.splitext(n)[0].lower(), n.lower().endswith(".png")))
            files = {os.path.splitext(n)[0].strip().lower(): os.path.join(USER_DIR, n) for n in names}
        except OSError:
            return {}
        if not files:
            return {}
        try:
            follows = list(self._follows_fn() or [])
        except Exception:
            follows = []
        out = {}
        for f in follows:
            if not f.get("provider") or not f.get("id"):
                continue
            key = f"{f['provider']}:{f['id']}"
            handle = (f.get("handle") or "").strip().lower()
            for stem in (user_file_stem(key).lower(), str(f["id"]).lower(), handle, handle.lstrip("@"),
                         (f.get("name") or "").strip().lower()):
                if stem and stem in files:
                    logo = self._user_logo(files[stem])
                    if logo:
                        # "set" = right-click > Set logo (Reset can remove it); "file" = a drop-in named after them
                        out[key] = dict(logo, own="set" if stem == user_file_stem(key).lower() else "file")
                    break
        return out

    def _user_logo(self, path):
        try:
            st = os.stat(path)
        except OSError:
            return None
        c = self._user.get(path)
        if not c or c[:2] != (st.st_mtime, st.st_size):
            try:
                with open(path, "rb") as fh:
                    png, light = process_image(fh.read(MAX_BYTES + 1))
                src = "data:image/png;base64," + base64.b64encode(png).decode() if len(png) < MAX_DATA_URL else None
            except (OSError, ValueError) as e:
                src, light = None, False
                try:
                    self.log("talentlogos", "warning", f"Own logo {os.path.basename(path)}: {e}")
                except Exception:
                    pass
            c = self._user[path] = (st.st_mtime, st.st_size, src, light)
        return {"src": c[2], "light": c[3], "own": True} if c[2] else None

    def set_logo(self, key, source):
        """Your own logo for a channel, from an image file or an http(s) link.
        -> {"ok": bool, "message": str}"""
        source = (source or "").strip().strip('"')
        if source.startswith(("\\\\", "//")):
            return {"ok": False, "message": "Network paths aren't supported - copy the image to this PC first."}
        try:
            if re.match(r"https?://", source, re.I):
                data = self._download(self._fs, source)
                if data is None:
                    return {"ok": False, "message": "Couldn't download that image (not found or too large)."}
            elif source and os.path.isfile(source):
                with open(source, "rb") as fh:
                    data = fh.read(MAX_BYTES + 1)
            else:
                return {"ok": False, "message": "Choose an image file or paste an image link (http/https)."}
            png, _ = process_image(data)
        except ValueError as e:
            return {"ok": False, "message": f"That isn't a usable image ({e})."}
        except OSError as e:                    # also requests' errors (RequestException is an OSError)
            return {"ok": False, "message": f"Couldn't read the image: {e}"}
        os.makedirs(USER_DIR, exist_ok=True)
        path = os.path.join(USER_DIR, user_file_stem(key) + ".png")
        write_bytes(path, png)
        self._user.pop(path, None)
        return {"ok": True, "message": "Logo set"}

    def reset_logo(self, key):
        """Remove the logo set with Set logo. -> {"ok", "message"} (a drop-in file named after the
        channel's name / handle stays - it's yours to delete)."""
        path = os.path.join(USER_DIR, user_file_stem(key) + ".png")
        try:
            os.remove(path)
        except FileNotFoundError:
            pass
        except OSError as e:
            return {"ok": False, "message": f"Couldn't remove it: {e}"}
        self._user.pop(path, None)
        still = self._user_logos().get(key)
        return {"ok": True, "message": "A file in data\\talent-logos named after this channel still sets its logo."
                if still else "Logo reset"}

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
            follows = [f for f in (self._follows_fn() or []) if f.get("provider") in ("youtube", "twitch") and f.get("id")]
        except Exception:
            follows = []
        return {f"{f['provider']}:{f['id']}": (f, pages[f"{f['provider']}:{f['id']}"])
                for f in follows if f"{f['provider']}:{f['id']}" in pages}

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
            if c.get("miss") and (c.get("v") or 1) < PARSER:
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
        key, _, page = job
        return key, (key, page), page

    def _fetch(self, key, page):
        provider, cid = key.split(":", 1)
        entry = self.lookup(cid, page) if provider == "youtube" else None
        if entry is None or entry.get("miss"):
            entry = self.lookup_fandom(key, page, entry)
        return entry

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
            write_bytes(path, png)
            self._data.pop(entry["file"], None)
        with self._lock:
            self.cache[key] = entry
        self._save()

    def _stored(self, key, entry):
        if not entry.get("miss"):
            self.on_update()

    # ----------------------------------------------------------- lookup
    @staticmethod
    def _download(session, url, deadline=60):
        """Image bytes, or None when it's gone / too large / takes longer than `deadline` seconds in all;
        raises on network trouble."""
        end = time.time() + deadline
        r = session.get(url, timeout=30, stream=True)
        try:
            if r.status_code in (403, 404, 410):
                return None
            r.raise_for_status()
            if int(r.headers.get("Content-Length") or 0) > MAX_BYTES:
                return None
            parts, size = [], 0
            for chunk in r.iter_content(65536):
                parts.append(chunk)
                size += len(chunk)
                if size > MAX_BYTES or time.time() > end:
                    return None
            return b"".join(parts)
        finally:
            r.close()

    def lookup_fandom(self, key, page, prev=None):
        """The talent's own name logo from their VTuber Fandom wiki page or its Gallery tab
        (own_logo()); `prev` = the Hololive Fan Wiki miss, kept when nothing is found here."""
        now = time.time()
        none = prev or {"fetched": now, "page": None, "file": None, "light": False, "source": None, "miss": True, "v": PARSER}
        r = self._fs.get(FANDOM_API, params={"action": "query", "format": "json", "prop": "images", "imlimit": "max",
                                             "titles": f"{page}|{page}/Gallery"}, timeout=20)
        r.raise_for_status()
        pages = ((r.json().get("query") or {}).get("pages") or {})
        files = [i.get("title", "") for p in (pages.values() if isinstance(pages, dict) else pages)
                 for i in (p.get("images") or [])]
        cands = sorted({f for f in files if own_logo(f, page)}, key=len)
        if not cands:
            return none
        r = self._fs.get(FANDOM_API, params={"action": "query", "format": "json", "prop": "imageinfo",
                                             "iiprop": "url|mime|size", "titles": cands[0]}, timeout=20)
        r.raise_for_status()
        pages = (r.json().get("query") or {}).get("pages") or {}
        pg = next(iter(pages.values() if isinstance(pages, dict) else pages), {})
        info = (pg.get("imageinfo") or [None])[0]
        if not info or not info.get("url") or info.get("mime") not in MIMES or (info.get("size") or 0) > MAX_BYTES:
            return none
        data = self._download(self._fs, info["url"])
        if data is None:
            return none
        try:
            png, light = process_image(data)
        except ValueError:
            return none
        return {"fetched": now, "page": page, "file": file_name(key), "light": light,
                "source": info.get("descriptionurl") or "https://virtualyoutuber.fandom.com/wiki/File:" + quote(_norm(cands[0]).replace(" ", "_")),
                "miss": False, "v": PARSER, "_png": png}

    def _api(self, **params):
        r = self._s.get(API, params={**params, "format": "json", "formatversion": 2}, timeout=20)
        r.raise_for_status()
        return r.json()

    def lookup(self, channel_id, page):
        """Entry for this channel (a hit carries the PNG as "_png" until _store writes it);
        raises on network trouble (retried later)."""
        now = time.time()

        def miss(title=None):
            return {"fetched": now, "page": title, "file": None, "light": False, "source": None, "miss": True, "v": PARSER}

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
        data = self._download(self._s, info["url"])
        if data is None:
            return miss(title)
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
                "source": source, "miss": False, "v": PARSER, "_png": png}

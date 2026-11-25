"""Oshi marks, own logos and affiliations from the Virtual YouTuber Fandom wiki
(https://virtualyoutuber.fandom.com).

For each followed channel the wiki is searched by name, and a page is only accepted when its
infobox `channel` field links to that exact channel (YouTube @handle / channel id, or Twitch
login) - so a talent never gets someone else's mark. From the page:

* `emoji`        -> the oshi mark (e.g. Koseki Bijou: 🗿)
* `affiliation`  -> the company (lets Twitch-only follows get their company's logo too)
* a file named "<talent> ... Logo" on the page -> the talent's own logo (used for indies)

Channels without a matching page (non-VTubers) get nothing here; the UI uses their profile
picture. Each channel is looked up once (cached 30 days, misses 7 days), slowly, in the
background; logos are downloaded once into data/logos.
"""
import json
import os
import re
import threading
import time

import requests

from .settings import DATA_DIR

API = "https://virtualyoutuber.fandom.com/api.php"
CACHE_FILE = os.path.join(DATA_DIR, "vtwiki.json")
LOGO_DIR = os.path.join(DATA_DIR, "logos")
HIT_TTL = 30 * 86400
MISS_TTL = 7 * 86400
TWEMOJI_DIR = os.path.join(DATA_DIR, "twemoji")
TWEMOJI_URL = "https://cdn.jsdelivr.net/gh/jdecked/twemoji@17.0.3/assets/svg"
SPACING = 2.0                    # seconds between lookups (a lookup is 2-4 small requests)

# wiki affiliation text -> Holodex org name (the names orgs.js has logos for)
AFFILIATIONS = [
    (r"hololive|holostars", "Hololive"),
    (r"nijisanji", "Nijisanji"),
    (r"kamitsubaki", "KAMITSUBAKI"),
    (r"\.live\b|dot ?live", ".LIVE"),
    (r"voms", "VOMS"),
    (r"re:?act", "ReAcT"),
    (r"kizuna ?ai inc", "Kizuna Ai Inc."),
    (r"first stage production", "FIRST STAGE PRODUCTION"),
]


def _clean_name(name):
    n = re.sub(r"[【\[\(（].*?[】\]\)）]", " ", name or "")
    n = re.sub(r"\b(ch\.?|channel|onair|official)\b", " ", n, flags=re.I)
    n = re.split(r"\s[/|]\s|／", n)[0]
    return re.sub(r"\s+", " ", n).strip(" .-_")


def _field(wikitext, name):
    # [ \t]* - not \s*: an empty field must not take the next line as its value
    m = re.search(r"^\|[ \t]*" + name + r"[ \t]*=[ \t]*(.*)$", wikitext, re.M)
    return m.group(1).strip() if m else ""


def _strip_markup(v):
    v = re.sub(r"<ref[^>]*/>|<ref[^>]*>.*?</ref>", "", v)
    v = re.sub(r"\{\{[^}]*\}\}", "", v)
    v = re.sub(r"\[\[(?:[^|\]]*\|)?([^\]]*)\]\]", r"\1", v)
    v = re.sub(r"<[^>]+>", " ", v)
    return re.sub(r"\s+", " ", v).strip()


def _links_to(channel_field, follow):
    """Does the infobox channel field link to this exact channel?"""
    f = channel_field.lower()
    if follow["provider"] == "youtube":
        handle = (follow.get("handle") or "").lstrip("@").lower()
        if handle and re.search(r"youtube\.com/@" + re.escape(handle) + r"(?![\w.-])", f):
            return True
        return follow["id"].lower() in f
    login = (follow.get("handle") or follow.get("login") or follow.get("name") or "").lower()
    return bool(login) and re.search(r"twitch\.tv/" + re.escape(login) + r"(?![\w])", f) is not None


class VTWiki:
    def __init__(self, log, on_update):
        self.log = log
        self.on_update = on_update           # fn(info) when something new was learned
        self.on_activity = None
        self._lock = threading.Lock()
        self.cache = {}
        try:
            with open(CACHE_FILE, "r", encoding="utf-8") as f:
                self.cache = json.load(f).get("channels") or {}
        except (OSError, ValueError):
            pass
        self._s = requests.Session()
        # Fandom asks automated clients for a descriptive User-Agent (no personal details sent)
        self._s.headers["User-Agent"] = "StreamlinkYouTubeGUI/1.0 (personal desktop app; oshi-mark lookup)"
        self.action = ""
        self.error = ""

    # ------------------------------------------------------------------ api
    def start(self, follows_fn, live_fn):
        self._follows_fn, self._live_fn = follows_fn, live_fn
        os.makedirs(LOGO_DIR, exist_ok=True)
        threading.Thread(target=self._loop, name="vtwiki", daemon=True).start()

    def info(self):
        """{"provider:id": {emoji, org, page, logo (data: URL)}} for channels with a wiki page."""
        with self._lock:
            out = {k: {x: v[x] for x in ("emoji", "org", "page", "logo") if v.get(x)}
                   for k, v in self.cache.items() if v.get("page")}
        for v in out.values():
            if v.get("logo"):
                v["logo"] = self._logo_data(v["logo"])
                if not v["logo"]:
                    del v["logo"]
        return out

    _logo_cache = {}

    @classmethod
    def _logo_data(cls, name):
        """Logos live in data/logos (not part of the UI folder): hand them over as data: URLs."""
        if name not in cls._logo_cache:
            import base64
            mime = {".png": "image/png", ".webp": "image/webp", ".svg": "image/svg+xml", ".jpg": "image/jpeg"}
            try:
                with open(os.path.join(LOGO_DIR, name), "rb") as fh:
                    data = fh.read()
                ext = os.path.splitext(name)[1].lower()
                cls._logo_cache[name] = (f"data:{mime[ext]};base64," + base64.b64encode(data).decode()
                                         if len(data) < 400_000 and ext in mime else None)
            except OSError:
                cls._logo_cache[name] = None
        return cls._logo_cache[name]

    def activity(self):
        try:
            follows = self._follows_fn()
        except Exception:
            follows = []
        with self._lock:
            done = sum(1 for f in follows if f"{f['provider']}:{f['id']}" in self.cache)
            found = sum(1 for f in follows if self.cache.get(f"{f['provider']}:{f['id']}", {}).get("page"))
        return {"total": len(follows), "done": done, "found": found, "action": self.action,
                "busy": done < len(follows), "error": self.error, "spacing": SPACING}

    # -------------------------------------------------------------- twemoji
    def twemoji(self, names):
        """Twemoji images (the emoji set Twitter/X uses) for oshi marks: {name: data URL}.
        Downloaded once each from a pinned release of jdecked/twemoji (the maintained continuation
        of Twitter's Twemoji, graphics CC-BY 4.0) and kept in data/twemoji."""
        import base64
        os.makedirs(TWEMOJI_DIR, exist_ok=True)
        out = {}
        for n in list(dict.fromkeys(names or []))[:200]:
            if not re.fullmatch(r"[0-9a-f]{2,6}(-[0-9a-f]{2,6}){0,9}", n or ""):
                continue
            path = os.path.join(TWEMOJI_DIR, n + ".svg")
            data = None
            if os.path.isfile(path):
                with open(path, "rb") as fh:
                    data = fh.read()
            else:
                try:
                    r = self._s.get(f"{TWEMOJI_URL}/{n}.svg", timeout=15)
                    if r.ok and r.content.lstrip().startswith(b"<svg") and b"<script" not in r.content.lower():
                        data = r.content
                        with open(path, "wb") as fh:
                            fh.write(data)
                except requests.RequestException:
                    pass
            if data:
                out[n] = "data:image/svg+xml;base64," + base64.b64encode(data).decode()
        return out

    # ----------------------------------------------------------------- loop
    def _save(self):
        with self._lock:
            data = json.dumps({"channels": self.cache}, ensure_ascii=False)
        tmp = CACHE_FILE + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            f.write(data)
        os.replace(tmp, CACHE_FILE)

    def _emit_activity(self):
        if self.on_activity:
            try:
                self.on_activity(self.activity())
            except Exception:
                pass

    def _due(self):
        now = time.time()
        try:
            live = {(x.get("provider"), x.get("channel_id")) for x in self._live_fn()}
        except Exception:
            live = set()
        follows = sorted(self._follows_fn(), key=lambda f: (f["provider"], f["id"]) not in live)
        with self._lock:
            for f in follows:
                c = self.cache.get(f"{f['provider']}:{f['id']}")
                if c is None or now - c.get("fetched", 0) > (HIT_TTL if c.get("page") else MISS_TTL):
                    return f
        return None

    def _loop(self):
        while True:
            f = self._due()
            if f is None:
                if self.action:
                    self.action = ""
                    self._emit_activity()
                time.sleep(60)
                continue
            self.action = f"Looking up {f.get('name') or f['id']}"
            self._emit_activity()
            try:
                entry = self.lookup(f)
                self.error = ""
            except Exception as e:
                self.error = f"VTuber wiki: {e}"
                entry = None
            if entry is not None:
                with self._lock:
                    self.cache[f"{f['provider']}:{f['id']}"] = entry
                self._save()
                if entry.get("page"):
                    try:
                        self.on_update(self.info())
                    except Exception:
                        pass
            self._emit_activity()
            time.sleep(SPACING if entry is not None else 60)

    # --------------------------------------------------------------- lookup
    def _get(self, **params):
        params.update(format="json", formatversion=2)
        r = self._s.get(API, params=params, timeout=20)
        r.raise_for_status()
        return r.json()

    def lookup(self, follow):
        """Find the page that links to this channel; None on a network error (retry later)."""
        now = time.time()
        names = []
        for n in (_clean_name(follow.get("name")), (follow.get("handle") or "").lstrip("@")):
            if n and n.lower() not in [x.lower() for x in names]:
                names.append(n)
        tried = set()
        for q in names:
            hits = self._get(action="query", list="search", srsearch=q, srlimit=4).get("query", {}).get("search", [])
            for h in hits:
                title = h["title"]
                if title in tried:
                    continue
                tried.add(title)
                page = self._get(action="query", prop="revisions", titles=title, rvprop="content",
                                 rvslots="main", rvsection=0, redirects=1)
                p = (page.get("query", {}).get("pages") or [{}])[0]
                try:
                    wt = p["revisions"][0]["slots"]["main"]["content"]
                except (KeyError, IndexError):
                    continue
                if not _links_to(_field(wt, "channel"), follow):
                    continue
                return self._entry(p.get("title") or title, wt, now)
        return {"fetched": now}

    def _entry(self, title, wikitext, now):
        emoji = _strip_markup(_field(wikitext, "emoji"))
        # keep only the emoji characters (some pages add words or several marks)
        emoji = "".join(ch for ch in emoji if ord(ch) > 0x2000 or ch in "‍️")[:12]
        aff = _strip_markup(_field(wikitext, "affiliation")).lower()
        org = next((o for pat, o in AFFILIATIONS if re.search(pat, aff)), None)
        if org is None and re.search(r"independent", aff):
            org = "Independents"
        entry = {"fetched": now, "page": title, "emoji": emoji, "org": org}
        logo = self._find_logo(title)
        if logo:
            entry["logo"] = logo
        return entry

    def _find_logo(self, title):
        """The talent's own logo: a file on their page named '<name> ... Logo'."""
        r = self._get(action="query", prop="images", titles=title, imlimit=200)
        files = [i["title"] for p in r.get("query", {}).get("pages", []) for i in p.get("images", [])]
        first = title.split(" ")[0].lower()
        cands = [f for f in files if re.search(r"\blogo\b", f, re.I) and first in f.lower()
                 and not re.search(r"hololive|nijisanji|holostars|vshojo|phase|idol|group|unit|collab", f, re.I)]
        if not cands:
            return None
        # prefer the plainest name ("X Logo.png" over "X 3D Logo Animation.gif")
        cands.sort(key=len)
        info = self._get(action="query", titles=cands[0], prop="imageinfo", iiprop="url|mime|size")
        ii = ((info.get("query", {}).get("pages") or [{}])[0].get("imageinfo") or [{}])[0]
        if ii.get("mime") not in ("image/png", "image/webp", "image/svg+xml", "image/jpeg") or not ii.get("url"):
            return None
        ext = {"image/png": ".png", "image/webp": ".webp", "image/svg+xml": ".svg", "image/jpeg": ".jpg"}[ii["mime"]]
        name = re.sub(r"[^\w.-]+", "_", title) + ext
        data = self._s.get(ii["url"], timeout=30).content
        if not data or b"<script" in data[:4096].lower():
            return None
        with open(os.path.join(LOGO_DIR, name), "wb") as fh:
            fh.write(data)
        return name

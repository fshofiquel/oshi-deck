"""Talent profiles for followed VTubers: the official talent page first, the Virtual YouTuber
Fandom wiki as fallback. Cached in data/profiles.json.

Only YouTube / Twitch follows that vtwiki.py already matched to a wiki page get a profile - the
wiki page is how the official page is found (its infobox `official_website`), and everyone else
has nothing to read. For each of them, slowly in the background (one channel every ~6 s):

1. the wiki page's infobox (1 request): birthday, debut, fan name, height, illustrator, fan mark...
2. the official talent page, if `official_website` points at a site there's a parser for
   (hololive.hololivepro.com, holostars.hololivepro.com; the /en/ page). It's only accepted when
   one of its SNS links points at the followed channel itself (YouTube @handle / channel id,
   Twitch login) - so a talent never gets someone else's profile.

Official values win; the wiki only fills what the official page lacks (e.g. the fan mark).
Profiles are refreshed after 30 days; misses (nothing found) are retried after 7 days.
"""
import calendar
import html as htmlmod
import json
import os
import re
import threading
import time
from datetime import date

import requests

from .settings import DATA_DIR
from .vtwiki import API as WIKI_API, _links_to, _strip_markup

CACHE_FILE = os.path.join(DATA_DIR, "profiles.json")
HIT_TTL = 30 * 86400
MISS_TTL = 7 * 86400
PARTIAL_TTL = 86400          # the official site failed (network): try it again tomorrow
SPACING = 6.0                # seconds between lookups (1-3 small requests each)
IDLE = 300                   # nothing to do: look again after this (vtwiki may have matched more)
OFFICIAL_HOSTS = ("hololive.hololivepro.com", "holostars.hololivepro.com")
BROWSER_UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) "
              "Chrome/131.0.0.0 Safari/537.36")
WIKI_UA = "StreamlinkYouTubeGUI/1.0 (personal desktop app; talent profiles)"


def _field(wikitext, name):
    """An infobox field's value (vtwiki's _field, but an empty field stays empty instead of
    running into the next line)."""
    m = re.search(r"^\|[ \t]*" + name + r"[ \t]*=[ \t]*(.*)$", wikitext or "", re.M)
    return m.group(1).strip() if m else ""


# ---------------------------------------------------------------- dates
_MONTHS = {}
for _i in range(1, 13):
    _MONTHS[calendar.month_name[_i].lower()] = _i
    _MONTHS[calendar.month_abbr[_i].lower()] = _i
_MONTHS["sept"] = 9
_MON = r"(" + "|".join(sorted(_MONTHS, key=len, reverse=True)) + r")\.?"
_ORD = r"(?:st|nd|rd|th)?"


def parse_date(text):
    """A date as written on the official sites / the wiki -> {"year": int|None, "month", "day"};
    None when it can't be read for sure (never guessed).
    Handles "January 12", "July 17, 2019", "8 May", "12th January", "2026/09/25", "2019-07-17",
    "4/18" (month/day, as the official sites write it), "1月12日", "2019年7月17日"."""
    if not text:
        return None
    s = htmlmod.unescape(str(text)).strip().lower()
    s = re.sub(r"\s+", " ", s)
    pats = [
        (r"(\d{4})[-/.](\d{1,2})[-/.](\d{1,2})(?![\d])", ("y", "m", "d")),
        (r"(?:(\d{4})\s*年\s*)?(\d{1,2})\s*月\s*(\d{1,2})\s*日", ("y", "m", "d")),
        (r"\b" + _MON + r" (\d{1,2})" + _ORD + r"(?![\d])(?:,? (\d{4}))?", ("M", "d", "y")),
        (r"\b(\d{1,2})" + _ORD + r" (?:of )?" + _MON + r"(?![a-z])(?:,? (\d{4}))?", ("d", "M", "y")),
        (r"^(\d{1,2})/(\d{1,2})$", ("m", "d")),
    ]
    for pat, order in pats:
        m = re.search(pat, s)
        if not m:
            continue
        v = {"y": None}
        for key, g in zip(order, m.groups()):
            if key == "M":
                v["m"] = _MONTHS.get(g.rstrip("."))
            elif g is not None:
                v[key] = int(g)
        if not v.get("m") or not v.get("d"):
            return None
        try:
            date(v["y"] or 2000, v["m"], v["d"])      # 2000: a leap year, so Feb 29 is fine
        except ValueError:
            return None
        if v["y"] is not None and not 1900 <= v["y"] <= 2100:
            return None
        return {"year": v["y"], "month": v["m"], "day": v["d"]}
    return None


def _pick_debut(text):
    """The YouTube debut out of "YouTube: 2026/09/25<br>Twitch: 2027/01/02"; else the first date."""
    parts = [p.strip() for p in re.split(r"<br\s*/?>|\n|;", text or "", flags=re.I) if p.strip()]
    yt = [p for p in parts if re.match(r"\s*youtube\b", p, re.I)]
    for p in yt + parts:
        d = parse_date(re.sub(r"^[\w .-]{2,20}:\s*", "", p))
        if d and d["year"]:
            return d
    return None


def _birthday(text, src):
    d = parse_date(text)
    return {"month": d["month"], "day": d["day"], "src": src} if d else None


def _debut(text, src):
    d = _pick_debut(text)
    return {"date": f"{d['year']:04d}-{d['month']:02d}-{d['day']:02d}", "src": src} if d else None


# -------------------------------------------------------- official pages
def _html_text(fragment):
    """HTML -> plain text; <br> become newlines, entities decoded, blank lines squeezed."""
    f = re.sub(r"<(script|style|video|audio|iframe)\b.*?</\1>", "", fragment or "", flags=re.S | re.I)
    f = re.sub(r"\s+", " ", f)                   # source line breaks are just spaces in HTML
    f = re.sub(r"<br\s*/?>", "\n", f, flags=re.I)
    f = re.sub(r"</p>\s*<p[^>]*>", "\n\n", f, flags=re.I)
    f = htmlmod.unescape(re.sub(r"<[^>]+>", "", f)).replace("\xa0", " ")
    lines = [re.sub(r"[ \t\r\f\v]+", " ", ln).strip() for ln in f.split("\n")]
    out = "\n".join(lines).strip()
    return re.sub(r"\n{3,}", "\n\n", out)


def _attr(tag, name):
    m = re.search(r"\b" + name + r"\s*=\s*(\"[^\"]*\"|'[^']*')", tag, re.I)
    return htmlmod.unescape(m.group(1)[1:-1]).strip() if m else None


def _clean_url(u):
    return re.sub(r"[?&]sub_confirmation=1$", "", (u or "").strip())


def _section(h, start_pat, end_pats):
    m = re.search(start_pat, h)
    if not m:
        return ""
    end = len(h)
    for p in end_pats:
        e = re.compile(p).search(h, m.end())
        if e:
            end = min(end, e.start())
    return h[m.start():end]


def _links(block):
    out = []
    for ul in re.findall(r"<ul[^>]*class=\"[^\"]*\b(?:t_sns|sns_list)\b[^\"]*\"[^>]*>(.*?)</ul>", block, re.S):
        for a, inner in re.findall(r"(<a\b[^>]*>)(.*?)</a>", ul, re.S):
            url = _clean_url(_attr(a, "href"))
            if not url.startswith("http"):
                continue
            label = _html_text(inner)
            if not label:
                img = re.search(r"<img\b[^>]*>", inner)
                label = (_attr(img.group(0), "alt") if img else None) or ""
            if url not in [x["url"] for x in out]:
                out.append({"label": label or url, "url": url})
    return out


def _channel_matches(links, follow):
    if not follow:
        return False
    for ln in links:
        u = ln["url"].lower()
        if ("youtube.com" in u) != (follow.get("provider") == "youtube"):
            continue
        if follow.get("provider") == "twitch" and "twitch.tv" not in u:
            continue
        if _links_to(u, follow):
            return True
    return False


def parse_official(html, follow):
    """An official hololive / holostars talent page -> profile parts, or None when the page isn't
    a talent page or none of its SNS links point at this followed channel."""
    if not html or "talent_top" not in html:
        return None
    top = _section(html, r"<div class=\"talent_top\"", [r"<!--talent top-->", r"class=\"talent_program",
                                                        r"class=\"talent_data"])
    links = _links(top)
    if not _channel_matches(links, follow):
        return None
    out = {"name": None, "name_native": None, "catch": None, "intro": None, "image": None,
           "birthday": None, "debut": None, "fields": [], "hashtags": [], "links": links}
    m = re.search(r"<h1[^>]*>(.*?)</h1>", top, re.S)
    if m:
        h1 = m.group(1)
        sp = re.search(r"<span[^>]*>(.*?)</span>", h1, re.S)
        out["name_native"] = _html_text(sp.group(1)) if sp else None
        name = _html_text(re.sub(r"<span[^>]*>.*?</span>", "", h1, flags=re.S))
        out["name"] = re.sub(r"^\s*\[[^\]]*\]\s*", "", name) or None        # "[Affiliate] Kishido Temma"
        out["name_native"] = out["name_native"] or None
    m = re.search(r"<p class=\"catch\"[^>]*>(.*?)</p>", top, re.S)
    out["catch"] = (_html_text(m.group(1)) or None) if m else None
    m = re.search(r"<p class=\"txt\"[^>]*>(.*?)</p>", top, re.S)
    out["intro"] = (_html_text(m.group(1)) or None) if m else None
    # the full-body art: the first (or "active") image in the figure of the left column
    left = _section(top, r"class=\"talent_left\"", [r"class=\"right_box"])
    fig = re.search(r"<figure[^>]*>(.*?)</figure>", left, re.S)
    if fig:
        imgs = re.findall(r"<img\b[^>]*>", fig.group(1))
        act = [i for i in imgs if re.search(r"class=\"[^\"]*\bactive\b", i)]
        for img in act + imgs:
            src = _attr(img, "src")
            if src and src.startswith("http"):
                out["image"] = src
                break
    # the DATA / PROFILE table
    data = _section(html, r"<div class=\"talent_data", [r"<!--talent date-->"])
    for dt, dd in re.findall(r"<dt[^>]*>(.*?)</dt>\s*<dd[^>]*>(.*?)</dd>", data, re.S):
        label = _html_text(dt).rstrip(":： ").strip()
        value = _html_text(dd)
        if not label or not value:
            continue
        low = label.lower()
        if low in ("birthday", "誕生日") and out["birthday"] is None:
            out["birthday"] = _birthday(value, "official")
            if out["birthday"]:
                continue
        if low.startswith("debut") or low in ("初配信日", "デビュー日"):
            if out["debut"] is None:
                out["debut"] = _debut(value, "official")
                if out["debut"]:
                    continue
        if low in ("hashtags", "hashtag", "ハッシュタグ"):
            tags = _hashtags(value)
            if tags:
                out["hashtags"] = tags
                continue
        a = re.search(r"<a\b[^>]*>", dd)
        url = _attr(a.group(0), "href") if a else None
        out["fields"].append({"label": label, "value": value,
                              "url": url if url and url.startswith("http") else None, "src": "official"})
    return out


def _hashtags(value):
    """ "Stream Tag: #ぺこらいぶ\nFan Art: #ぺこらーと" -> [{"label", "tag"}]"""
    out = []
    for line in value.split("\n"):
        label, _, rest = line.rpartition(":") if re.search(r":\s*#", line) else ("", "", line)
        for tag in re.findall(r"[#＃][^\s#＃,、/]+", rest):
            out.append({"label": label.strip(), "tag": "#" + tag[1:]})
    return out


# ------------------------------------------------------------------ wiki
_WIKI_FIELDS = [   # infobox field -> label as the official pages write it
    ("fan_name", "Fan Name"),
    ("height", "Height"),
    ("character_designer", "Illustrator"),
    ("emoji", "Fan Mark"),
    ("nick_name", "Nicknames"),
]


def _wiki_lines(raw):
    """Infobox value -> plain text lines (one per <br>), with the first external link's URL."""
    raw = re.sub(r"<ref[^>]*/>|<ref[^>]*>.*?</ref>", "", raw or "", flags=re.S)
    raw = re.sub(r"\{\{\s*Height\s*\|\s*cm\s*=\s*([\d.]+)[^}]*\}\}", r"\1 cm", raw, flags=re.I)
    raw = re.sub(r"'{2,}", "", raw)
    url = None
    m = re.search(r"\[(https?://[^\s\]]+)(?:\s+[^\]]*)?\]", raw)
    if m:
        url = m.group(1)
    raw = re.sub(r"\[(https?://[^\s\]]+)\s+([^\]]*)\]", r"\2", raw)
    raw = re.sub(r"\[(https?://[^\s\]]+)\]", r"\1", raw)
    lines = []
    for part in re.split(r"<br\s*/?>|\n", raw, flags=re.I):
        t = htmlmod.unescape(_strip_markup(part))
        t = re.sub(r"\(\s*\)", "", t).strip()
        if t:
            lines.append(t)
    return lines, url


def _wiki_links(raw):
    raw = re.sub(r"<ref[^>]*/>|<ref[^>]*>.*?</ref>", "", raw or "", flags=re.S)
    out = []
    for part in re.split(r"<br\s*/?>", raw, flags=re.I):
        for url, label in re.findall(r"\[(https?://[^\s\]]+)\s+([^\]]*)\]", part):
            after = _strip_markup(part.split("]", 1)[1]) if "]" in part else ""
            label = _strip_markup(label) + (" " + after if after.startswith("(") else "")
            out.append({"label": label.strip() or url, "url": url})
    return out


def parse_wiki(wikitext):
    """A wiki page's infobox (section 0 wikitext) -> profile parts (same keys as parse_official,
    plus "official": the official_website URL or None)."""
    wt = wikitext or ""
    out = {"name": None, "name_native": None, "catch": None, "intro": None, "image": None,
           "birthday": None, "debut": None, "fields": [], "hashtags": [], "links": [], "official": None}
    out["name"] = _strip_markup(_field(wt, "title1")) or None
    out["name_native"] = _strip_markup(_field(wt, "original_name")) or None
    out["birthday"] = _birthday(_strip_markup(_field(wt, "birthday")), "wiki")
    deb = re.sub(r"<ref[^>]*/>|<ref[^>]*>.*?</ref>", "", _field(wt, "debut_date"), flags=re.S)
    out["debut"] = _debut(deb, "wiki")
    for name, label in _WIKI_FIELDS:
        lines, url = _wiki_lines(_field(wt, name))
        if not lines:
            continue
        if name == "height":
            lines = lines[:1]
        if name == "emoji":
            # only the emoji characters (as vtwiki does)
            e = "".join(ch for ch in " ".join(lines) if ord(ch) > 0x2000 or ch in "‍️")[:12]
            lines = [e] if e else []
            url = None
        if lines:
            out["fields"].append({"label": label, "value": "\n".join(lines[:6]), "url": url, "src": "wiki"})
    m = re.search(r"\[?(https?://[^\s\]|]+)", _field(wt, "official_website"))
    out["official"] = m.group(1) if m else None
    out["links"] = _wiki_links(_field(wt, "channel")) + _wiki_links(_field(wt, "social_media"))
    return out


# ----------------------------------------------------------------- merge
_ALIASES = {"referred to as": "nicknames", "nickname": "nicknames", "character designer": "illustrator",
            "fan mark": "fan mark", "oshi mark": "fan mark", "fan name": "fan name"}


def _label_key(label):
    k = re.sub(r"\s+", " ", (label or "").lower().rstrip(":： ")).strip()
    return _ALIASES.get(k, k)


def merge(official, wiki, official_url=None, wiki_page=None, now=None):
    """Official values win; the wiki fills only what the official page lacks."""
    o, w = official or {}, wiki or {}
    entry = {"fetched": now if now is not None else time.time(),
             "official": official_url if official else None, "wiki": wiki_page}
    for k in ("name", "name_native", "catch", "intro", "image", "birthday", "debut"):
        entry[k] = o.get(k) or w.get(k) or None
    fields = list(o.get("fields") or [])
    have = {_label_key(f["label"]) for f in fields}
    for f in w.get("fields") or []:
        if _label_key(f["label"]) not in have:
            fields.append(f)
            have.add(_label_key(f["label"]))
    entry["fields"] = fields
    entry["hashtags"] = list(o.get("hashtags") or w.get("hashtags") or [])
    entry["links"] = list(o.get("links") or w.get("links") or [])
    return entry


def official_candidates(url):
    """The official URL to try (the /en/ page first) - or [] for sites without a parser."""
    m = re.match(r"https?://([^/]+)(/.*)?$", (url or "").strip())
    if not m or m.group(1).lower() not in OFFICIAL_HOSTS:
        return []
    host, path = m.group(1).lower(), m.group(2) or "/"
    if not re.match(r"/(?:en/)?talents?/[\w%.-]+/?$", path):
        return []
    en = path if path.startswith("/en/") else "/en" + path
    return list(dict.fromkeys([f"https://{host}{en}", f"https://{host}{path}"]))


# ------------------------------------------------------------------ class
class Profiles:
    def __init__(self, settings, log, on_update, vtwiki):
        self.settings = settings
        self.log = log                      # fn(source, level, msg)
        self.on_update = on_update          # fn() after new data was saved
        self.on_activity = None             # optional fn(activity dict) for the progress panel
        self.vtwiki = vtwiki
        self._lock = threading.Lock()
        self.cache = {}
        try:
            with open(CACHE_FILE, "r", encoding="utf-8") as f:
                self.cache = json.load(f).get("channels") or {}
        except (OSError, ValueError, AttributeError):
            self.cache = {}
        self._s = requests.Session()
        self._s.headers["User-Agent"] = WIKI_UA
        self._wake = threading.Event()
        self._poked = []
        self._follows_fn = lambda: []
        self._live_fn = None
        self.action = ""
        self.error = ""
        self._thread = None

    # ------------------------------------------------------------- api
    def start(self, follows_fn, live_fn=None):
        """Background lookups: one channel every ~6 s. Only YouTube/Twitch follows that vtwiki
        matched to a wiki page are looked up (others have nothing to read). Order: poked keys,
        live channels, never-looked-up (newest follows first), then entries older than 30 days
        (misses after 7 days)."""
        self._follows_fn, self._live_fn = follows_fn, live_fn
        if self._thread is None:
            self._thread = threading.Thread(target=self._loop, name="profiles", daemon=True)
            self._thread.start()

    def poke(self, key=None):
        """Look this "provider:id" up soon (new follow), or just wake the loop. A key vtwiki
        hasn't matched yet stays queued until it has."""
        if key:
            with self._lock:
                if key in self._poked:
                    self._poked.remove(key)
                self._poked.insert(0, key)
                del self._poked[50:]
                c = self.cache.get(key)
                if c is not None:
                    c["fetched"] = 0          # due now
        self._wake.set()

    def get(self, key):
        with self._lock:
            c = self.cache.get(key)
            return json.loads(json.dumps(c)) if c and not c.get("miss") else None

    def dates(self):
        """{key: {"name", "birthday", "debut"}} for the calendar / notifications."""
        with self._lock:
            return {k: {"name": v.get("name"), "birthday": v.get("birthday"), "debut": v.get("debut")}
                    for k, v in self.cache.items()
                    if not v.get("miss") and (v.get("birthday") or v.get("debut"))}

    def activity(self):
        cands = self._candidates()
        with self._lock:
            done = sum(1 for k in cands if k in self.cache)
            found = sum(1 for k in cands if (self.cache.get(k) or {}).get("official"))
        return {"busy": done < len(cands) or bool(self.action), "done": done, "total": len(cands),
                "found": found, "spacing": SPACING, "action": self.action, "error": self.error}

    # ------------------------------------------------------- internals
    def _pages(self):
        """{"provider:id": wiki page title} from vtwiki's cache (or its file)."""
        vt = self.vtwiki
        cache = None
        if vt is not None and isinstance(getattr(vt, "cache", None), dict):
            lock = getattr(vt, "_lock", None)
            if lock is not None:
                with lock:
                    cache = dict(vt.cache)
            else:
                cache = dict(vt.cache)
        if cache is None:
            try:
                from .vtwiki import CACHE_FILE as VT_FILE
                with open(VT_FILE, "r", encoding="utf-8") as f:
                    cache = json.load(f).get("channels") or {}
            except (OSError, ValueError, AttributeError):
                cache = {}
        return {k: v["page"] for k, v in cache.items() if isinstance(v, dict) and v.get("page")}

    def _follows(self):
        try:
            return [f for f in (self._follows_fn() or []) if f.get("provider") in ("youtube", "twitch")]
        except Exception:
            return []

    def _candidates(self):
        pages = self._pages()
        return {f"{f['provider']}:{f['id']}": (f, pages[f"{f['provider']}:{f['id']}"])
                for f in self._follows() if f"{f['provider']}:{f['id']}" in pages}

    def _due(self):
        cands = self._candidates()
        if not cands:
            return None
        now = time.time()
        try:
            live = {f"{x.get('provider')}:{x.get('channel_id')}" for x in (self._live_fn() or [])} \
                if self._live_fn else set()
        except Exception:
            live = set()
        with self._lock:
            poked = list(self._poked)
            cache = dict(self.cache)

        def due(k):
            c = cache.get(k)
            if c is None or c.get("wiki") != cands[k][1]:
                return True
            ttl = MISS_TTL if c.get("miss") else PARTIAL_TTL if c.get("partial") else HIT_TTL
            return now - c.get("fetched", 0) > ttl

        order = ([k for k in poked if k in cands]
                 + [k for k in cands if k in live]
                 + sorted((k for k in cands if k not in cache), key=lambda k: -(cands[k][0].get("added") or 0))
                 + sorted(cands, key=lambda k: (cache.get(k) or {}).get("fetched", 0)))
        for k in order:
            if due(k):
                return k, cands[k][0], cands[k][1]
        return None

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

    def _store(self, key, entry):
        with self._lock:
            self.cache[key] = entry
            if key in self._poked:
                self._poked.remove(key)
        self._save()

    def _loop(self):
        while True:
            try:
                job = self._due()
            except Exception as e:
                job = None
                self.error = str(e)
            if job is None:
                if self.action:
                    self.action = ""
                    self._emit_activity()
                self._wake.wait(IDLE)
                self._wake.clear()
                continue
            key, follow, page = job
            self.action = f"Looking up {page}"
            self._emit_activity()
            try:
                entry = self.lookup(follow, page)
                self.error = ""
            except Exception as e:
                self.error = f"Profiles: {e}"
                try:
                    self.log("profiles", "warning", f"Profile of {page}: {e}")
                except Exception:
                    pass
                entry = None
            if entry is not None:
                try:
                    self._store(key, entry)
                    if not entry.get("miss"):
                        self.on_update()
                except Exception as e:
                    self.error = f"Profiles: {e}"
            self.action = ""
            self._emit_activity()
            time.sleep(SPACING if entry is not None else 60)

    # ----------------------------------------------------------- lookup
    def _wikitext(self, page):
        r = self._s.get(WIKI_API, params={"action": "query", "prop": "revisions", "titles": page,
                                          "rvprop": "content", "rvslots": "main", "rvsection": 0,
                                          "redirects": 1, "format": "json", "formatversion": 2},
                        timeout=20)
        r.raise_for_status()
        p = (r.json().get("query", {}).get("pages") or [{}])[0]
        try:
            return p["revisions"][0]["slots"]["main"]["content"]
        except (KeyError, IndexError, TypeError):
            return None

    def _official_html(self, url):
        """The page's HTML; None if it doesn't exist; raises on network trouble."""
        r = self._s.get(url, headers={"User-Agent": BROWSER_UA, "Accept-Language": "en"}, timeout=20)
        if r.status_code in (404, 410):
            return None
        r.raise_for_status()
        r.encoding = "utf-8"
        return r.text

    def lookup(self, follow, page):
        """Profile entry for this follow; raises on a wiki network error (retried later)."""
        now = time.time()
        wt = self._wikitext(page)
        if not wt:
            return {"fetched": now, "wiki": page, "miss": True}
        wiki = parse_wiki(wt)
        official, off_url, partial = None, None, False
        for url in official_candidates(wiki.get("official")):
            try:
                h = self._official_html(url)
            except requests.RequestException as e:
                partial = True
                try:
                    self.log("profiles", "info", f"Official page {url}: {e}")
                except Exception:
                    pass
                break
            official = parse_official(h, follow) if h else None
            if official:
                off_url = url
                break
        entry = merge(official, wiki, off_url, page, now)
        if partial and not official:
            entry["partial"] = True
        if not (entry.get("name") or entry.get("fields") or entry.get("birthday") or entry.get("debut")):
            return {"fetched": now, "wiki": page, "miss": True}
        if not entry.get("name"):
            entry["name"] = follow.get("name") or page
        return entry

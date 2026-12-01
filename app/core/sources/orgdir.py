"""Company / branch / group directory for the org pages: every talent of a Holodex org, sorted into
branches and groups, plus a short summary from the Virtual YouTuber Fandom wiki.

* Talents: GET /channels?org=<org>&type=vtuber (official Holodex API, the app's key), 50 per page, one page
  every 1-2 s, at most 20 pages. Cached in data/orgs.json for 7 days; refreshed in a background thread only
  when a page asks for the org and the cache is missing / old (the old data is served meanwhile).
  Holodex has no group filter on /channels (docs.holodex.net), so "Independents" is never paged: its groups
  are built only from channels the app already knows (the Holodex tag cache).
* Branch / group: not a Holodex field; derived from the group name (build_tree / classify below).
* Summary: the wiki's page lead (company) or the matching section / page (branch / group); cached 30 days
  (misses 7 days), fetched in the background on request.
"""
import html
import os
import re
import threading
import time
from urllib.parse import quote

import requests

from core.common.store import read_json, write_json
from core.desktop.settings import DATA_DIR

CACHE_FILE = os.path.join(DATA_DIR, "orgs.json")
HOLODEX = "https://holodex.net/api/v2/channels"
WIKI_API = "https://virtualyoutuber.fandom.com/api.php"
WIKI_URL = "https://virtualyoutuber.fandom.com/wiki/"
ORG_TTL = 7 * 86400
SUMMARY_TTL = 30 * 86400
SUMMARY_MISS_TTL = 7 * 86400
RETRY_AFTER = 3600                 # after a failed fetch, leave it alone for a while
PAGE_SIZE = 50                     # Holodex's maximum for /channels
MAX_PAGES = 20
PAGE_SPACING = 1.5                 # seconds between pages
INDEPENDENTS = "Independents"
INDIE_ORGS = (INDEPENDENTS, "Twitch Independents")   # Holodex's indie "orgs": groups only, never paged

# ---- company info ----------------------------------------------------------------------------------
def _l(kind, url):
    return {"kind": kind, "url": url}


COMPANIES = {
    "Hololive": {"name": "hololive production", "parent": "COVER Corp.", "logo": "hololive.svg",
                 "links": [_l("website", "https://hololivepro.com/en/"), _l("x", "https://x.com/hololivetv"),
                           _l("youtube", "https://www.youtube.com/@hololive")]},
    "Nijisanji": {"name": "NIJISANJI", "parent": "ANYCOLOR Inc.", "logo": "nijisanji.svg",
                  "links": [_l("website", "https://www.nijisanji.jp/en"), _l("x", "https://x.com/nijisanji_app")]},
    "KAMITSUBAKI": {"name": "KAMITSUBAKI", "logo": "kamitsubaki.svg", "links": [_l("website", "https://kamitsubaki.jp/")]},
    ".LIVE": {"name": ".LIVE", "logo": "dotlive.png"},
    "VOMS": {"name": "VOMS", "logo": "voms.png"},
    "Phase Connect": {"name": "Phase Connect"},
    "FIRST STAGE PRODUCTION": {"name": "FIRST STAGE PRODUCTION", "logo": "fsp.png"},
    "ReAcT": {"name": "ReAcT", "logo": "react.svg"},
    "Kizuna Ai Inc.": {"name": "Kizuna Ai Inc.", "logo": "kizunaai.png", "links": [_l("website", "https://kizunaai.com/")]},
}
WIKI_TITLES = {"Hololive": "Hololive", "Nijisanji": "NIJISANJI"}

# ---- hololive structure: as of 2026-12 - update when COVER changes its structure --------------------
# Holodex still uses the old group names; the app maps them to the official units, in the official order.
HOLO_BRANCHES = [
    ("hololive", "Since September 2026 one branch: the former Japanese, Indonesian, English and DEV_IS branches were merged.",
     [_l("website", "https://hololive.hololivepro.com/en/")]),
    ("HOLOSTARS", "Individual activities since April 2026.", [_l("website", "https://holostars.hololivepro.com/en/")]),
    ("HOLOSTARS English", "A separate project.", [_l("x", "https://x.com/holostars_EN")]),
]
# (regex on the Holodex group name, branch, unit); the list order is the unit order inside a branch
HOLO_UNITS = [
    (r"^holostars english.*tempus", "HOLOSTARS English", "TEMPUS"),
    (r"^holostars english.*armis", "HOLOSTARS English", "ARMIS"),
    (r"^holostars 1st", "HOLOSTARS", "1st Gen"),
    (r"^holostars 2nd|suntempo", "HOLOSTARS", "SunTempo"),
    (r"^holostars 3rd|trinero", "HOLOSTARS", "TriNero"),
    (r"^holostars uproar", "HOLOSTARS", "UPROAR!!"),
    (r"^0th", "hololive", "Gen 0"),
    (r"^1st gen", "hololive", "Gen 1"),
    (r"^2nd gen", "hololive", "Gen 2"),
    (r"gamers", "hololive", "GAMERS"),
    (r"^3rd gen", "hololive", "Gen 3"),
    (r"^4th gen", "hololive", "Gen 4"),
    (r"^5th gen", "hololive", "Gen 5"),
    (r"^6th gen|holox", "hololive", "holoX"),
    (r"area ?15", "hololive", "AREA15"),
    (r"holoro|^indonesia 2nd", "hololive", "holoro"),
    (r"holoh3ro|^indonesia 3rd", "hololive", "holoh3ro"),
    (r"myth", "hololive", "Myth"),
    (r"hope", "hololive", "Project: HOPE"),
    (r"council", "hololive", "Council"),
    (r"promise", "hololive", "Promise"),
    (r"advent", "hololive", "Advent"),
    (r"justice", "hololive", "Justice"),
    (r"reglos+", "hololive", "ReGLOSS"),
    (r"flow ?glow", "hololive", "FLOW GLOW"),
    (r"asobi", "hololive", "ASOBI★MAWARI-TAI!"),
]
_HOLO_RX = [(re.compile(p, re.I), b, u) for p, b, u in HOLO_UNITS]
_HOLO_BRANCH_NAMES = [b[0] for b in HOLO_BRANCHES]

# generic branch prefixes of other orgs: (regex, short code, rank)
PREFIXES = [(re.compile(r"^(en|english)\b[\s\-:–]*", re.I), "EN", 1),
            (re.compile(r"^(id|indonesia|indonesian)\b[\s\-:–]*", re.I), "ID", 2),
            (re.compile(r"^(kr|korea|korean)\b[\s\-:–]*", re.I), "KR", 3),
            (re.compile(r"^(jp|japan|japanese)\b[\s\-:–]*", re.I), "JP", 4)]
OFFICIAL_GROUPS = {"", "official", "misc", "other", "none"}


def _norm(s):
    return re.sub(r"\s+", " ", str(s or "")).strip()


def group_name(ch):
    """The clean group name of a Holodex channel: its `group`, else the suborg without its 2 sort characters."""
    g = _norm(ch.get("group"))
    if g:
        return g
    return _norm((ch.get("suborg") or "").strip()[2:])


def company_name(org):
    return (COMPANIES.get(org) or {}).get("name") or org


def classify(org, raw):
    """One Holodex group name -> {"kind": "group"|"official"|"alumni", "branch", "unit", "rank", "order"}.
    rank = branch order, order = unit order inside the branch."""
    g = _norm(raw)
    if g.lower() in OFFICIAL_GROUPS:
        return {"kind": "official", "branch": None, "unit": None, "rank": 0, "order": 0}
    if re.match(r"ex-", g, re.I):
        return {"kind": "alumni", "branch": None, "unit": g, "rank": 0, "order": 0}
    if org == "Hololive":
        for i, (rx, b, u) in enumerate(_HOLO_RX):
            if rx.search(g):
                return {"kind": "group", "branch": b, "unit": u, "rank": _HOLO_BRANCH_NAMES.index(b), "order": i}
        if re.match(r"holostars english", g, re.I):
            return {"kind": "group", "branch": "HOLOSTARS English", "unit": re.sub(r"^holostars english[\s\-:]*", "", g, flags=re.I) or g,
                    "rank": 2, "order": 999}
        if re.match(r"holostars", g, re.I):
            return {"kind": "group", "branch": "HOLOSTARS", "unit": g, "rank": 1, "order": 999}
        return {"kind": "group", "branch": "hololive", "unit": g, "rank": 0, "order": 999}   # a new unit: after the known ones
    disp = company_name(org)
    for rx, code, rank in PREFIXES:
        m = rx.match(g)
        if m and g[m.end():].strip():
            return {"kind": "group", "branch": f"{disp} {code}", "unit": g[m.end():].strip(), "rank": rank, "order": 0}
    return {"kind": "group", "branch": disp, "unit": g, "rank": 0, "order": 0}


def _talent(ch):
    subs = ch.get("subscriber_count")
    try:
        subs = int(subs) if subs not in (None, "") else None
    except (TypeError, ValueError):
        subs = None
    return {"id": ch.get("id") or "", "name": ch.get("name") or "", "english_name": ch.get("english_name") or "",
            "photo": ch.get("photo") or "", "group_raw": group_name(ch), "subscribers": subs,
            "inactive": bool(ch.get("inactive")), "twitter": ch.get("twitter") or ""}


def _tkey(t):
    return (t["english_name"] or t["name"]).lower()


def build_tree(org, channels):
    """Holodex channels of one org -> {"branches": [...], "official": [T], "alumni": [T], "flat": bool}."""
    official, alumni = [], []
    branches = {}                       # name -> {"rank", "groups": {unit -> {...}}}
    for ch in channels:
        if not isinstance(ch, dict) or not ch.get("id"):
            continue
        t = _talent(ch)
        c = classify(org, t["group_raw"])
        if t["inactive"] or c["kind"] == "alumni":
            alumni.append(t)
        elif c["kind"] == "official":
            official.append(t)
        else:
            b = branches.setdefault(c["branch"], {"rank": c["rank"], "groups": {}})
            raw_sort = (ch.get("suborg") or "").strip()
            sortkey = raw_sort[:2] if len(raw_sort) > 2 else "~~"
            g = b["groups"].setdefault(c["unit"], {"name": c["unit"], "raw": [], "talents": [],
                                                   "_k": (c["order"], sortkey, c["unit"].lower())})
            g["_k"] = min(g["_k"], (c["order"], sortkey, c["unit"].lower()))
            if t["group_raw"] not in g["raw"]:
                g["raw"].append(t["group_raw"])
            g["talents"].append(t)
    out = []
    holo = org == "Hololive"
    notes = {n: (note, links) for n, note, links in HOLO_BRANCHES}
    for name, b in sorted(branches.items(), key=lambda kv: (kv[1]["rank"], kv[0].lower())):
        groups = sorted(b["groups"].values(), key=lambda g: g["_k"])
        for g in groups:
            g.pop("_k")
            g["raw"].sort()
            g["talents"].sort(key=_tkey)
        note, links = notes.get(name, ("", [])) if holo else ("", [])
        out.append({"name": name, "note": note, "links": [dict(x) for x in links], "groups": groups})
    official.sort(key=_tkey)
    alumni.sort(key=_tkey)
    return {"branches": out, "official": official, "alumni": alumni, "flat": len(out) <= 1}


def paths_from_tags(tags):
    """{org: {holodex group name: {"branch": name|None, "group": name}}} from the Holodex tag cache (no network)."""
    by_org = {}
    for t in ((tags or {}).get("channels") or {}).values():
        org, g = t.get("org"), _norm(t.get("suborg"))
        if org and g and classify(org, g)["kind"] == "group":
            by_org.setdefault(org, set()).add(g)
    out = {}
    for org, names in by_org.items():
        cl = {g: classify(org, g) for g in names}
        flat = len({c["branch"] for c in cl.values()}) <= 1 and org != "Hololive"
        out[org] = {g: {"branch": None if flat else c["branch"], "group": c["unit"]} for g, c in cl.items()}
    return out


# ---- wiki text -------------------------------------------------------------------------------------------
def first_paragraph(page_html, limit=400):
    """The first real paragraph of a wiki page's HTML as plain text (None when there is none)."""
    h = re.sub(r"(?is)<(aside|table|style|script|sup|figure)\b.*?</\1>", "", page_html or "")
    for m in re.finditer(r"(?is)<p\b[^>]*>(.*?)</p>", h):
        t = html.unescape(re.sub(r"<[^>]+>", "", m.group(1)))
        t = re.sub(r"\[\d+\]|\[citation needed\]", "", t)
        t = re.sub(r"\s+", " ", t).strip()
        if len(t) >= 40:
            if len(t) > limit:
                cut = t[:limit]
                end = max(cut.rfind(". "), cut.rfind("! "), cut.rfind("? "))
                t = cut[:end + 1] if end > limit // 2 else cut.rstrip(" ,;:") + "…"
            return t
    return None


# ---- the job ---------------------------------------------------------------------------------------------
class OrgDir:
    def __init__(self, settings, log, emit, tags_fn, follows_fn=None, path=None, session=None, spawn=None, sleep=time.sleep):
        self.settings, self.log, self.emit = settings, log, emit
        self.tags_fn = tags_fn                    # Holodex.tags
        self.follows_fn = follows_fn or (lambda: [])
        self.path = path or CACHE_FILE
        self._lock = threading.Lock()
        self._save_lock = threading.Lock()
        data = read_json(self.path, None)
        data = data if isinstance(data, dict) else {}
        self.cache = {"orgs": data.get("orgs") if isinstance(data.get("orgs"), dict) else {},
                      "summaries": data.get("summaries") if isinstance(data.get("summaries"), dict) else {}}
        self._pending, self._failed = set(), {}
        self._spawn = spawn or (lambda fn: threading.Thread(target=fn, name="orgdir", daemon=True).start())
        self._sleep = sleep
        self._s = session or requests.Session()
        self._s.headers["User-Agent"] = "OshiDeck/2.0 (personal desktop app; org directory)"

    # ----------------------------------------------------------------- file
    def _save(self):
        with self._lock:
            snap = {"orgs": dict(self.cache["orgs"]), "summaries": dict(self.cache["summaries"])}
        with self._save_lock:
            try:
                write_json(self.path, snap)
            except OSError as e:
                self.log(f"orgs.json could not be saved: {e}")

    def _emit(self, org):
        try:
            self.emit("orgs", {"org": org})
        except Exception:
            pass

    def _begin(self, key):
        """Claim a fetch for `key` unless it runs already or failed recently. -> True when the caller runs it."""
        with self._lock:
            if key in self._pending or time.time() - self._failed.get(key, 0) < RETRY_AFTER:
                return False
            self._pending.add(key)
            return True

    def _end(self, key, failed):
        with self._lock:
            self._pending.discard(key)
            if failed:
                self._failed[key] = time.time()
            else:
                self._failed.pop(key, None)

    # --------------------------------------------------------------- talents
    def _known(self, org):
        """Channels of this org the app already knows (Holodex tag cache + your follows for names / photos)."""
        try:
            tags = (self.tags_fn() or {}).get("channels") or {}
        except Exception:
            tags = {}
        try:
            fol = {f.get("id"): f for f in self.follows_fn() if f.get("provider") == "youtube"}
        except Exception:
            fol = {}
        out = []
        for cid, t in tags.items():
            if t.get("org") != org:
                continue
            f = fol.get(cid) or {}
            out.append({"id": cid, "name": f.get("name") or cid, "english_name": "",
                        "photo": f.get("avatar") or f.get("photo") or "", "org": org,
                        "suborg": t.get("sort") or "", "group": t.get("suborg") or "", "inactive": False})
        return out

    def _key(self):
        return (self.settings.get("holodex_key") or "").strip()

    def page(self, org):
        org = _norm(org)
        if not org:
            return {"ok": False, "error": "no org"}
        indie = org in INDIE_ORGS
        with self._lock:
            entry = self.cache["orgs"].get(org)
        entry = entry if isinstance(entry, dict) else {}          # a damaged cache entry counts as none
        channels = entry.get("channels") if isinstance(entry.get("channels"), list) else []
        updated = entry.get("fetched") if isinstance(entry.get("fetched"), (int, float)) else 0
        known = self._known(org)
        if not indie and (not updated or time.time() - updated > ORG_TTL) and self._key():
            self._refresh(org)
        if indie or not channels:
            channels = known if indie else (channels or known)
        tree = build_tree(org, channels)
        co = COMPANIES.get(org) or {}
        company = ({"name": org, "parent": None, "links": [], "logo": None} if indie else
                   {"name": co.get("name") or org, "parent": co.get("parent"),
                    "links": [dict(x) for x in co.get("links") or []], "logo": co.get("logo")})
        with self._lock:
            loading = "org:" + org in self._pending
        return {"ok": True, "org": org, "company": company, **tree, "updated": updated, "loading": loading,
                "independent": indie, "no_key": not self._key()}

    def _refresh(self, org):
        if not self._begin("org:" + org):
            return
        try:
            self._spawn(lambda: self._refresh_run(org))
        except Exception:
            self._end("org:" + org, True)                         # no thread: not stuck as "pending" forever

    def _refresh_run(self, org):
        failed = True
        try:
            chans = self._fetch_org(org)
            with self._lock:
                self.cache["orgs"][org] = {"fetched": time.time(), "channels": chans}
            self._save()
            failed = False
        except Exception as e:
            self.log(f"org directory ({org}): {e}")
        finally:
            self._end("org:" + org, failed)
        self._emit(org)

    def _fetch_org(self, org):
        out, seen = [], set()
        for page in range(MAX_PAGES):
            r = self._s.get(HOLODEX, params={"org": org, "type": "vtuber", "limit": PAGE_SIZE, "offset": page * PAGE_SIZE},
                            headers={"X-APIKEY": self._key()}, timeout=20)
            if r.status_code in (401, 403):
                raise PermissionError("Holodex rejected the API key")
            r.raise_for_status()
            rows = r.json()
            rows = rows if isinstance(rows, list) else []
            for c in rows:
                if isinstance(c, dict) and c.get("id") and c["id"] not in seen:
                    seen.add(c["id"])
                    out.append({"id": c["id"], "name": c.get("name") or "", "english_name": c.get("english_name") or "",
                                "photo": c.get("photo") or "", "org": c.get("org") or org, "suborg": c.get("suborg") or "",
                                "group": c.get("group") or "", "inactive": bool(c.get("inactive")),
                                "twitter": c.get("twitter") or "", "subscriber_count": c.get("subscriber_count")})
            if len(rows) < PAGE_SIZE:
                break
            if page == MAX_PAGES - 1:
                self.log(f"org directory ({org}): stopped after {MAX_PAGES} pages - the list may be incomplete")
                break
            self._sleep(PAGE_SPACING)
        return out

    def paths(self):
        try:
            return paths_from_tags(self.tags_fn())
        except Exception:
            return {}

    # --------------------------------------------------------------- summary
    @staticmethod
    def _skey(org, branch, group):
        return "|".join((org or "", branch or "", group or ""))

    def summary(self, org, branch=None, group=None):
        org = _norm(org)
        key = self._skey(org, branch, group)
        with self._lock:
            e = self.cache["summaries"].get(key)
        if not isinstance(e, dict) or not isinstance(e.get("fetched"), (int, float)):
            e = None                                              # a damaged cache entry counts as none
        now = time.time()
        if e is None or now - e["fetched"] > (SUMMARY_TTL if e.get("text") else SUMMARY_MISS_TTL):
            if self._begin("sum:" + key):
                try:
                    self._spawn(lambda: self._summary_run(org, branch, group, key))
                except Exception:
                    self._end("sum:" + key, True)
        return {"text": e["text"], "url": e.get("url") or ""} if e and e.get("text") else None

    def _summary_run(self, org, branch, group, key):
        failed = True
        try:
            res = self._fetch_summary(org, branch, group)
            with self._lock:
                old = self.cache["summaries"].get(key)
                if not res and isinstance(old, dict) and old.get("text"):
                    res = {"text": old["text"], "url": old.get("url", "")}   # nothing found this time: keep the old one
                self.cache["summaries"][key] = {"fetched": time.time(), "text": (res or {}).get("text", ""),
                                                "url": (res or {}).get("url", "")}
            self._save()
            failed = False
        except Exception as e:
            self.log(f"org summary ({key}): {e}")
        finally:
            self._end("sum:" + key, failed)
        self._emit(org)

    def _wiki(self, **params):
        params.update(format="json", formatversion=2)
        r = self._s.get(WIKI_API, params=params, timeout=20)
        r.raise_for_status()
        return r.json()

    def _lead(self, title):
        d = self._wiki(action="parse", page=title, prop="text", section=0, redirects=1)
        p = d.get("parse") or {}
        text = first_paragraph(p.get("text"))
        return {"text": text, "url": WIKI_URL + quote((p.get("title") or title).replace(" ", "_"))} if text else None

    def _section(self, title, wanted):
        d = self._wiki(action="parse", page=title, prop="sections", redirects=1)
        p = d.get("parse") or {}
        w = wanted.lower().strip()
        word = re.compile(r"(?<![\w])" + re.escape(w) + r"(?![\w])")
        secs = []
        for s in p.get("sections") or []:
            line = re.sub(r"<[^>]+>", "", html.unescape(s.get("line") or "")).lower().strip()
            secs.append((line, s))
        # an exact heading first, then a whole-word match ("Gen 1" never matches "Gen 10")
        hits = [s for line, s in secs if line == w] + [s for line, s in secs if line != w and word.search(line)]
        for s in hits:
            body = self._wiki(action="parse", page=title, prop="text", section=s.get("index"), redirects=1)
            text = first_paragraph((body.get("parse") or {}).get("text"))
            if text:
                t = (p.get("title") or title).replace(" ", "_")
                return {"text": text, "url": WIKI_URL + quote(t) + "#" + quote(s.get("anchor") or "")}
        return None

    def _fetch_summary(self, org, branch, group):
        title = WIKI_TITLES.get(org, org) if org not in INDIE_ORGS else None
        if branch and not group and title and branch.lower() in (org.lower(), title.lower()):
            branch = None              # e.g. the "hololive" branch of Hololive: the company page's lead fits best
        target = group or branch
        if not target:
            return self._lead(title) if title else None
        if title:
            for w in dict.fromkeys(x for x in (group, branch) if x):
                r = self._section(title, w)
                if r:
                    return r
        if title:
            return None                # a company's units ("Myth", "Justice"...) are too generic for a page of their own
        for w in dict.fromkeys(x for x in (group, branch) if x):       # independents: a page named like the group
            r = self._lead(w)
            if r:
                return r
        return None

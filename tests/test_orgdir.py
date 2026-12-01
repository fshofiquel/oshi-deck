"""Checks the company / branch / group directory (core/sources/orgdir.py).

Run:  python tests/test_orgdir.py      (no network, no real data: fake sessions, a scratch folder)
"""
import json
import os
import shutil
import sys
import tempfile
import time

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "app"))
from core.sources import orgdir  # noqa: E402

ok = True


def check(cond, msg):
    global ok
    print(("ok   " if cond else "FAIL ") + msg)
    ok &= bool(cond)


_n = [0]


def ch(group, name=None, inactive=False, org="Hololive", prefix="aa"):
    _n[0] += 1
    return {"id": f"UC{_n[0]}", "name": name or f"Talent{_n[0]}", "english_name": "", "photo": "p", "org": org,
            "suborg": prefix + group if group else "", "group": group, "inactive": inactive, "twitter": "tw",
            "subscriber_count": "1234"}


# ---- hololive mapping
OLD = ["0th Generation", "1st Generation", "2nd Generation", "GAMERS", "3rd Generation (Fantasy)",
       "4th Generation (holoForce)", "5th Generation (holoFive)", "6th Generation -holoX-",
       "Indonesia 1st Gen (AREA 15)", "Indonesia 2nd Gen (holoro)", "Indonesia 3rd Gen (holoh3ro)",
       "English -Myth-", "English -Project: HOPE-", "English -Council-", "English -Promise-", "English -Advent-",
       "English -Justice-", "DEV_IS ReGLOSS", "DEV_IS FLOW GLOW", "ASOBI★MAWARI-TAI!"]
UNITS = ["Gen 0", "Gen 1", "Gen 2", "GAMERS", "Gen 3", "Gen 4", "Gen 5", "holoX", "AREA15", "holoro", "holoh3ro", "Myth",
         "Project: HOPE", "Council", "Promise", "Advent", "Justice", "ReGLOSS", "FLOW GLOW", "ASOBI★MAWARI-TAI!"]
chans = [ch(g) for g in reversed(OLD)]
chans += [ch("HOLOSTARS 1st Gen"), ch("HOLOSTARS 2nd Gen (SunTempo)"), ch("HOLOSTARS 3rd Gen (TriNero)"),
          ch("HOLOSTARS UPROAR!!"), ch("HOLOSTARS English -TEMPUS- HQ"), ch("HOLOSTARS English -TEMPUS- Vanguard"),
          ch("HOLOSTARS English -ARMIS-"), ch("Official"), ch(""), ch("Brand New Unit"),
          ch("1st Generation", "Gone", inactive=True)]
t = orgdir.build_tree("Hololive", chans)
names = [b["name"] for b in t["branches"]]
check(names == ["hololive", "HOLOSTARS", "HOLOSTARS English"], f"three hololive branches in order: {names}")
b0 = t["branches"][0]
check([g["name"] for g in b0["groups"][:20]] == UNITS, "every old name -> official unit, official order")
check(b0["groups"][-1]["name"] == "Brand New Unit", "unknown Hololive group: under hololive, after the known ones")
check("Since September 2026" in b0["note"] and b0["links"], "hololive branch note + link")
check([g["name"] for g in t["branches"][1]["groups"]] == ["1st Gen", "SunTempo", "TriNero", "UPROAR!!"], "HOLOSTARS units")
check("April 2026" in t["branches"][1]["note"], "HOLOSTARS note")
he = t["branches"][2]
check([g["name"] for g in he["groups"]] == ["TEMPUS", "ARMIS"], "HOLOSTARS English: TEMPUS, ARMIS")
check(len(he["groups"][0]["talents"]) == 2 and len(he["groups"][0]["raw"]) == 2, "TEMPUS HQ + Vanguard merged, raw kept")
check(he["note"] == "A separate project." and he["links"][0]["kind"] == "x", "HOLOSTARS English note + X link")
check(len(t["official"]) == 2, "Official / empty group -> official list")
check([a["name"] for a in t["alumni"]] == ["Gone"] and t["flat"] is False, "inactive -> alumni; 3 branches not flat")
check(all(a["id"] != t["alumni"][0]["id"] for g in b0["groups"] for a in g["talents"]), "alumni not in groups")
tt = b0["groups"][0]["talents"][0]
check(tt["subscribers"] == 1234 and tt["twitter"] == "tw" and tt["group_raw"] == "0th Generation", f"talent shape {tt}")

# ---- generic orgs
nj = [ch("LazuLight", org="Nijisanji", prefix="ab"), ch("EN Obsydia", org="Nijisanji", prefix="ac"),
      ch("English Gen 2", org="Nijisanji", prefix="ad"), ch("ID Gen 1", org="Nijisanji", prefix="ae"),
      ch("KR Gen 1", org="Nijisanji", prefix="af"), ch("Ex-KR Arashi Unagi", org="Nijisanji", prefix="ag"),
      ch("Misc", org="Nijisanji")]
t = orgdir.build_tree("Nijisanji", nj)
check([b["name"] for b in t["branches"]] == ["NIJISANJI", "NIJISANJI EN", "NIJISANJI ID", "NIJISANJI KR"],
      f"generic prefixes -> branches: {[b['name'] for b in t['branches']]}")
check([g["name"] for g in t["branches"][1]["groups"]] == ["Obsydia", "Gen 2"], "prefix stripped, generation order")
check(len(t["alumni"]) == 1 and len(t["official"]) == 1 and not t["flat"], "Ex- -> alumni, Misc -> official")
t = orgdir.build_tree("VOMS", [ch("Alpha", org="VOMS"), ch("Beta", org="VOMS")])
check(t["flat"] and len(t["branches"]) == 1 and t["branches"][0]["name"] == "VOMS", "one branch only -> flat")
check(orgdir.build_tree("X", [])["flat"], "empty org is flat")

# ---- org_paths
tags = {"channels": {"a": {"org": "Hololive", "suborg": "English -Myth-"}, "b": {"org": "Hololive", "suborg": "HOLOSTARS 1st Gen"},
                     "c": {"org": "VOMS", "suborg": "Alpha"}, "d": {"org": "Nijisanji", "suborg": "EN Obsydia"},
                     "e": {"org": "Nijisanji", "suborg": "LazuLight"}, "f": {"org": "Hololive", "suborg": "Official"}}}
p = orgdir.paths_from_tags(tags)
check(p["Hololive"] == {"English -Myth-": {"branch": "hololive", "group": "Myth"},
                        "HOLOSTARS 1st Gen": {"branch": "HOLOSTARS", "group": "1st Gen"}}, f"paths hololive {p['Hololive']}")
check(p["VOMS"]["Alpha"] == {"branch": None, "group": "Alpha"}, "paths: flat org has no branch")
check(p["Nijisanji"]["EN Obsydia"]["branch"] == "NIJISANJI EN", "paths: prefixed branch")

# ---- summary HTML
page = ('<aside>x</aside><p class="a">Short.</p><p>Hololive Production is a <a href="/x">virtual</a> talent agency'
        '<sup>[1]</sup> run by COVER &amp; friends. It has many talents.</p>')
check(orgdir.first_paragraph(page) == "Hololive Production is a virtual talent agency run by COVER & friends. It has many talents.",
      "summary: HTML -> plain first paragraph")
long = "<p>" + "Sentence number one is here. " * 30 + "</p>"
r = orgdir.first_paragraph(long)
check(len(r) <= 400 and r.endswith("."), "summary: cut at a sentence, max 400")
check(orgdir.first_paragraph("<p>tiny</p>") is None, "no real paragraph -> None")


# ---- the job (fake sessions, scratch folder)
class Resp:
    def __init__(self, data, status=200):
        self._d, self.status_code = data, status

    def json(self):
        return self._d

    def raise_for_status(self):
        if self.status_code >= 400:
            raise RuntimeError(self.status_code)


class Session:
    def __init__(self, n_pages_total):
        self.headers = {}
        self.calls = []
        self.total = n_pages_total      # channels on the fake Holodex

    def get(self, url, params=None, headers=None, timeout=None):
        self.calls.append((url, dict(params or {}), dict(headers or {})))
        if url == orgdir.HOLODEX:
            off, lim = params["offset"], params["limit"]
            rows = [{"id": f"UCx{i}", "name": f"N{i}", "group": "Alpha", "suborg": "aaAlpha", "photo": "p"}
                    for i in range(off, min(off + lim, self.total))]
            return Resp(rows)
        if params.get("prop") == "sections":
            return Resp({"parse": {"title": params["page"], "sections": [
                {"line": "<span>Myth</span>", "index": "3", "anchor": "Myth"}, {"line": "Other", "index": "4", "anchor": "O"}]}})
        if params.get("prop") == "text":
            if params["page"] == "Missing":
                return Resp({"error": {"code": "missingtitle"}})
            return Resp({"parse": {"title": params["page"], "text": "<p>" + f"About {params['page']} section {params.get('section')} " + "x" * 40 + "</p>"}})
        return Resp({})


class Settings:
    def __init__(self, key):
        self.key = key

    def get(self, k, d=None):
        return self.key if k == "holodex_key" else d


scratch = tempfile.mkdtemp(prefix="orgdir-test-")
try:
    path = os.path.join(scratch, "orgs.json")
    events, queue, logs = [], [], []
    sess = Session(120)
    od = orgdir.OrgDir(Settings("fake-key"), logs.append, lambda n, d: events.append((n, d)), lambda: tags,
                       follows_fn=lambda: [], path=path, session=sess, spawn=queue.append, sleep=lambda s: None)
    r = od.page("Hololive")
    check(r["ok"] and r["loading"] and len(queue) == 1 and not sess.calls, "no cache: answers at once, refresh queued, no fetch yet")
    check(len(r["branches"]) >= 1, "while loading: the channels the app already knows are used")
    od.page("Hololive")
    check(len(queue) == 1, "a refresh already queued is not queued twice")
    queue.pop(0)()
    check(len(sess.calls) == 3 and sess.calls[0][2].get("X-APIKEY") == "fake-key", "120 channels = 3 pages, key sent")
    check(sess.calls[0][1] == {"org": "Hololive", "type": "vtuber", "limit": 50, "offset": 0}, "request params")
    check(events == [("orgs", {"org": "Hololive"})], "event 'orgs' emitted after the refresh")
    r = od.page("Hololive")
    check(not r["loading"] and r["updated"] > 0 and len(queue) == 0, "fresh cache: no new fetch")
    saved = json.load(open(path, encoding="utf-8"))
    check(len(saved["orgs"]["Hololive"]["channels"]) == 120, "cache written to orgs.json")
    # old cache: served while refreshing
    od.cache["orgs"]["Hololive"]["fetched"] = time.time() - 8 * 86400
    r = od.page("Hololive")
    n_ch = sum(len(g["talents"]) for b in r["branches"] for g in b["groups"]) + len(r["official"]) + len(r["alumni"])
    check(len(queue) == 1 and r["loading"] and n_ch == 120, "old cache: old data served, background refresh queued")
    sess.total = 50
    del sess.calls[:]
    queue.pop(0)()
    check(len(sess.calls) == 2, f"50 channels: a full page, then an empty one, stops ({len(sess.calls)})")
    # paging limit
    sess2 = Session(10 ** 6)
    od2 = orgdir.OrgDir(Settings("k"), logs.append, lambda n, d: None, lambda: tags, path=os.path.join(scratch, "o2.json"),
                        session=sess2, spawn=lambda fn: fn(), sleep=lambda s: None)
    od2.page("Nijisanji")
    check(len(sess2.calls) == orgdir.MAX_PAGES, f"never more than {orgdir.MAX_PAGES} pages ({len(sess2.calls)})")
    # no key: no network
    sess3 = Session(10)
    od3 = orgdir.OrgDir(Settings(""), logs.append, lambda n, d: None, lambda: tags, path=os.path.join(scratch, "o3.json"),
                        session=sess3, spawn=lambda fn: fn(), sleep=lambda s: None)
    r = od3.page("Hololive")
    check(not sess3.calls and r["no_key"] and not r["loading"], "no API key: nothing fetched")
    # failure: no retry loop
    class Bad(Session):
        def get(self, *a, **k):
            self.calls.append(1)
            return Resp([], 500)
    sb = Bad(0)
    od4 = orgdir.OrgDir(Settings("k"), logs.append, lambda n, d: None, lambda: tags, path=os.path.join(scratch, "o4.json"),
                        session=sb, spawn=lambda fn: fn(), sleep=lambda s: None)
    od4.page("VOMS")
    od4.page("VOMS")
    check(len(sb.calls) == 1, "failed fetch is not retried right away")
    # Independents: never fetched, only known channels
    sess5 = Session(10 ** 6)
    tg = {"channels": {"i1": {"org": "Independents", "suborg": "Requiem", "sort": "ZZRequiem"},
                       "i2": {"org": "Independents", "suborg": "Requiem", "sort": "ZZRequiem"},
                       "h1": {"org": "Hololive", "suborg": "GAMERS"}}}
    od5 = orgdir.OrgDir(Settings("k"), logs.append, lambda n, d: None, lambda: tg, follows_fn=lambda: [
        {"provider": "youtube", "id": "i1", "name": "Indie One"}], path=os.path.join(scratch, "o5.json"),
        session=sess5, spawn=lambda fn: fn(), sleep=lambda s: None)
    r = od5.page("Independents")
    check(not sess5.calls and r["independent"] and r["flat"], "Independents: no Holodex paging, flat")
    g = r["branches"][0]["groups"]
    check(len(g) == 1 and g[0]["name"] == "Requiem" and len(g[0]["talents"]) == 2, "indie group from known channels")
    check(any(x["name"] == "Indie One" for x in g[0]["talents"]), "names from your follows")
    check(od5.paths()["Independents"]["Requiem"] == {"branch": None, "group": "Requiem"}, "org_paths via the job")
    tg["channels"]["t1"] = {"org": "Twitch Independents", "suborg": "Mythic Talent", "sort": "ZZMythic Talent"}
    r = od5.page("Twitch Independents")
    check(not sess5.calls and r["independent"] and r["company"]["name"] == "Twitch Independents",
          "Twitch Independents: indie too (never paged)")

    # summaries
    sess6 = Session(0)
    q6, ev6 = [], []
    od6 = orgdir.OrgDir(Settings("k"), logs.append, lambda n, d: ev6.append(d), lambda: tags,
                        path=os.path.join(scratch, "o6.json"), session=sess6, spawn=q6.append, sleep=lambda s: None)
    check(od6.summary("Hololive") is None and len(q6) == 1, "summary: miss -> None, background fetch queued")
    od6.summary("Hololive")
    check(len(q6) == 1, "summary: not queued twice")
    q6.pop(0)()
    s = od6.summary("Hololive")
    check(s and s["text"].startswith("About Hololive") and s["url"].endswith("/wiki/Hololive") and not q6, f"summary cached: {s}")
    check(ev6 == [{"org": "Hololive"}], "summary arrival emits 'orgs'")
    od6.summary("Hololive", "hololive", "Myth")
    q6.pop(0)()
    s = od6.summary("Hololive", "hololive", "Myth")
    check(s and "section 3" in s["text"] and s["url"].endswith("#Myth"), f"unit summary from the matching section: {s}")
    od6.summary("Independents", None, "Missing")
    q6.pop(0)()
    check(od6.summary("Independents", None, "Missing") is None and not q6, "miss cached (no refetch for 7 days)")
    od6.cache["summaries"]["Hololive||"]["fetched"] = time.time() - 31 * 86400
    r = od6.summary("Hololive")
    check(r is not None and len(q6) == 1, "old summary: still served, refetch queued")
    # review fixes (2.8.0)
    q6.pop(0)()                                                    # the refetch above: found again
    od6._fetch_summary = lambda *a: None                           # the wiki has nothing this time
    od6.cache["summaries"]["Hololive||"]["fetched"] = time.time() - 31 * 86400
    od6.summary("Hololive"); q6.pop(0)()
    check(od6.summary("Hololive") is not None, "a refetch that finds nothing keeps the old summary")
    del od6._fetch_summary
    class Secs(Session):
        def get(self, url, params=None, headers=None, timeout=None):
            if params.get("prop") == "sections":
                self.calls.append(params)
                return Resp({"parse": {"title": "Hololive", "sections": [
                    {"line": "Gen 10 things", "index": "2", "anchor": "G10"}, {"line": "Gen 1", "index": "5", "anchor": "G1"}]}})
            return Session.get(self, url, params, headers, timeout)
    od7 = orgdir.OrgDir(Settings("k"), logs.append, lambda n, d: None, lambda: tags, path=os.path.join(scratch, "o7.json"),
                        session=Secs(0), spawn=lambda fn: fn(), sleep=lambda s: None)
    od7.summary("Hololive", "hololive", "Gen 1")
    s = od7.summary("Hololive", "hololive", "Gen 1")
    check(s and s["url"].endswith("#G1"), f"'Gen 1' matches its own heading, not 'Gen 10': {s}")
    od7.summary("Hololive", "hololive", "Justice")
    check(od7.summary("Hololive", "hololive", "Justice") is None, "a unit without a section: no generic page named 'Justice'")
    od7.summary("Hololive", "hololive")
    s = od7.summary("Hololive", "hololive")
    check(s and "section 0" in s["text"], f"the 'hololive' branch of Hololive: the company page's lead: {s}")
    # a damaged cache file: page() / summary() still answer
    bad = os.path.join(scratch, "o8.json")
    with open(bad, "w", encoding="utf-8") as f:
        json.dump({"orgs": {"VOMS": ["junk"]}, "summaries": {"VOMS||": "junk", "X||": {"fetched": "yesterday"}}}, f)
    od8 = orgdir.OrgDir(Settings(""), logs.append, lambda n, d: None, lambda: tags, path=bad,
                        session=Session(0), spawn=lambda fn: None, sleep=lambda s: None)
    check(od8.page("VOMS")["ok"] and od8.summary("VOMS") is None and od8.summary("X") is None, "damaged cache entries: no error")
    # duplicates across pages are dropped
    class Dup(Session):
        def get(self, url, params=None, headers=None, timeout=None):
            self.calls.append(params)
            return Resp([{"id": "UCsame", "name": "A"}] * 50 if params["offset"] == 0 else [{"id": "UCsame", "name": "A"}])
    od9 = orgdir.OrgDir(Settings("k"), logs.append, lambda n, d: None, lambda: tags, path=os.path.join(scratch, "o9.json"),
                        session=Dup(0), spawn=lambda fn: fn(), sleep=lambda s: None)
    check(len(od9._fetch_org("VOMS")) == 1, "a channel listed twice is kept once")
finally:
    shutil.rmtree(scratch, ignore_errors=True)

print("ALL OK" if ok else "SOME FAILED")
sys.exit(0 if ok else 1)

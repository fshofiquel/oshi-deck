"""Checks the talent profiles (core/sources/profiles.py): official hololive / holostars pages, the wiki
infobox fallback, date parsing, merging and the cache.

Run:  python tests/test_profiles.py      (no extra packages, no network)

Fixtures (tests/fixtures): trimmed real pages fetched 2026-11-25 - hololive.hololivepro.com
(Hyakuto Kyoko, Usada Pekora), holostars.hololivepro.com (Kishido Temma), and the wiki infoboxes
of Hyakuto Kyoko and Usada Pekora. The cache test uses a scratch folder under data/tmp, never the
real data/profiles.json.
"""
import json
import os
import shutil
import sys
import tempfile

sys.stdout.reconfigure(encoding="utf-8")
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "app"))
from core.sources import profiles  # noqa: E402
from core.sources.profiles import merge, official_candidates, parse_date, parse_official, parse_wiki  # noqa: E402

FIX = os.path.join(HERE, "fixtures")
failures = 0


def check(name, got, want):
    global failures
    ok = got == want
    failures += not ok
    print(("  ok    " if ok else "  FAIL  ") + name + ("" if ok else f"\n        got:  {got!r}\n        want: {want!r}"))


def fixture(name):
    with open(os.path.join(FIX, name), encoding="utf-8") as f:
        return f.read()


def field(p, label):
    return next((f for f in p["fields"] if f["label"] == label), None)


KYOKO = {"provider": "youtube", "id": "UCSjQDxud2HkAO2DVD3lwxmw", "name": "Kyoko Ch. 百灯キョーコ",
         "handle": "@HyakutoKyoko"}
PEKORA = {"provider": "youtube", "id": "UC1DCedRgGHBdm81E1llLhOQ", "name": "Pekora Ch. 兎田ぺこら",
          "handle": "@usadapekora"}
TEMMA = {"provider": "youtube", "id": "UCGNI4MENvnsymYjKiZwv9eg", "name": "Temma Ch. 岸堂天真",
         "handle": "@kishidotemma"}


def test_dates():
    print("date parser")
    table = [
        ("January 12", (None, 1, 12)), ("May 8", (None, 5, 8)), ("July 17, 2019", (2019, 7, 17)),
        ("September 25, 2026", (2026, 9, 25)), ("8 May", (None, 5, 8)), ("12th January", (None, 1, 12)),
        ("12 January 2020", (2020, 1, 12)), ("Jan. 3rd", (None, 1, 3)), ("Sept 9", (None, 9, 9)),
        ("2026/09/25", (2026, 9, 25)), ("YouTube: 2026/09/25", (2026, 9, 25)), ("2019-07-17", (2019, 7, 17)),
        ("2019-07-17T12:00:00Z", (2019, 7, 17)), ("4/18", (None, 4, 18)), ("2019/12/14", (2019, 12, 14)),
        ("1月12日", (None, 1, 12)), ("2019年7月17日", (2019, 7, 17)), ("February 29", (None, 2, 29)),
        ("", None), (None, None), ("Unknown", None), ("February 30", None), ("13/40", None),
        ("2019/13/01", None), ("sometime in May", None), ("2019", None), ("May", None),
    ]
    for text, want in table:
        d = parse_date(text)
        check(f"parse_date({text!r})", (d["year"], d["month"], d["day"]) if d else None, want)
    deb = profiles._debut("YouTube: 2026/09/25<br>Twitch: 2027/01/02", "wiki")
    check("debut: YouTube one of several", deb, {"date": "2026-09-25", "src": "wiki"})
    deb = profiles._debut("Twitch: 2020/01/02<br />YouTube: 2021/03/04", "wiki")
    check("debut: YouTube even when listed second", deb, {"date": "2021-03-04", "src": "wiki"})
    check("debut without a year -> None", profiles._debut("May 8", "official"), None)


def test_official():
    print("official pages")
    p = parse_official(fixture("hololive_kyoko.html"), KYOKO)
    check("kyoko accepted", p is not None, True)
    check("kyoko name", (p["name"], p["name_native"]), ("Hyakuto Kyoko", "百灯キョーコ"))
    check("kyoko catch", p["catch"], "“Something wrong? Why the long face? Can I turn that frown upside down?!”")
    check("kyoko intro lines", p["intro"].split("\n")[:2],
          ["A fiery hero cop who charges through the city clutching a megaphone.",
           "The resident strong-type member of ASOBI★MAWARI-TAI!"])
    check("kyoko intro has no tags", "<" in p["intro"], False)
    check("kyoko image", p["image"],
          "https://hololive.hololivepro.com/wp-content/uploads/2023/09/Hyakuto-Kyoko_pr-img_01.webp")
    check("kyoko birthday", p["birthday"], {"month": 5, "day": 8, "src": "official"})
    check("kyoko debut", p["debut"], {"date": "2026-09-25", "src": "official"})
    check("kyoko hashtags", p["hashtags"], [{"label": "Stream Tag", "tag": "#キョーコ見回り中"},
                                            {"label": "Art Tag", "tag": "#キョーコの押収品"}])
    check("kyoko fields", [(f["label"], f["value"]) for f in p["fields"]],
          [("Height", "162 cm"), ("Unit", "ASOBI★MAWARI-TAI!"), ("Illustrator", "Matsuo Shogo"),
           ("Fan Name", "Hyakuto 1st Division"), ("Fan Mark", "👮📢")])
    check("kyoko illustrator url", field(p, "Illustrator")["url"], "https://x.com/shogo_matsuo")
    check("kyoko links", p["links"], [
        {"label": "YouTube", "url": "https://www.youtube.com/@HyakutoKyoko"},
        {"label": "X", "url": "https://x.com/hyakuto_kyoko"},
        {"label": "ASOBI★MAWARI-TAI!", "url": "https://hololive.hololivepro.com/en/special/22761/"}])

    p = parse_official(fixture("hololive_pekora.html"), PEKORA)
    check("pekora accepted (by channel id)", p is not None, True)
    check("pekora name", (p["name"], p["name_native"]), ("Usada Pekora", "兎田ぺこら"))
    check("pekora intro (video dropped)", p["intro"],
          "A lonely rabbit-eared girl who loves carrots. She loves them so much that she always brings a few anywhere she goes.")
    check("pekora image = active full-body", p["image"],
          "https://hololive.hololivepro.com/wp-content/uploads/2020/06/Usada-Pekora_pr-img_01.webp")
    check("pekora birthday", p["birthday"], {"month": 1, "day": 12, "src": "official"})
    check("pekora debut", p["debut"], {"date": "2019-07-17", "src": "official"})
    check("pekora hashtags", p["hashtags"], [{"label": "Stream Tag", "tag": "#ぺこらいぶ"},
                                             {"label": "Fan Art", "tag": "#ぺこらーと"}])
    check("pekora labels", [f["label"] for f in p["fields"]],
          ["Height", "Age", "Unit", "Illustrator", "Dream", "Fan Name", "Catchphrases", "Regular Streams",
           "Likes", "Referred to as"])
    check("pekora height trimmed", field(p, "Height")["value"], "153 cm")
    cp = field(p, "Catchphrases")["value"]
    check("entities decoded", ("– Pekora’s birthplace" in cp, "“Peko”" in cp, "&#" in cp), (True, True, False))
    check("multi-line value keeps newlines", cp.split("\n")[:2], ["Pekoland", "– Pekora’s birthplace"])
    check("no birthday/debut/hashtag duplicates in fields",
          [f for f in p["fields"] if f["label"] in ("Birthday", "Debut Stream", "Hashtags")], [])
    check("pekora links", [x["label"] for x in p["links"]],
          ["YouTube", "X", "Twitch", "MMD", "Human Rabbitality Project"])
    check("pekora youtube link cleaned", p["links"][0]["url"],
          "https://www.youtube.com/channel/UC1DCedRgGHBdm81E1llLhOQ")
    twitch = {"provider": "twitch", "id": "999", "handle": "usadapekora_hololive", "name": "usadapekora_hololive"}
    check("pekora page accepted for her twitch follow", parse_official(fixture("hololive_pekora.html"), twitch) is not None, True)

    p = parse_official(fixture("holostars_temma.html"), TEMMA)
    check("holostars accepted (sns_list)", p is not None, True)
    check("holostars name without [Affiliate]", (p["name"], p["name_native"]), ("Kishido Temma", "岸堂天真"))
    check("holostars empty catch -> None", p["catch"], None)
    check("holostars intro paragraphs", p["intro"].count("\n\n"), 2)
    check("holostars image", p["image"],
          "https://holostars.hololivepro.com/wp-content/uploads/2021/12/Kishido-Temma_pr-img_01.webp")
    check("holostars dates", (p["birthday"], p["debut"]),
          ({"month": 4, "day": 18, "src": "official"}, {"date": "2019-12-14", "src": "official"}))
    check("holostars hashtags", [h["tag"] for h in p["hashtags"]], ["#天真修行中", "#騎士絵画", "#騎士抜き動画"])
    check("holostars links (img alt labels)", [x["label"] for x in p["links"]], ["X", "YouTube", "MMD"])

    print("channel match")
    wrong = dict(KYOKO, handle="@SomeoneElse", id="UCxxxxxxxxxxxxxxxxxxxxxx")
    check("wrong handle -> rejected", parse_official(fixture("hololive_kyoko.html"), wrong), None)
    prefix = dict(KYOKO, handle="@HyakutoKyo", id="UCxxxxxxxxxxxxxxxxxxxxxx")
    check("handle prefix -> rejected", parse_official(fixture("hololive_kyoko.html"), prefix), None)
    check("other talent's page -> rejected", parse_official(fixture("hololive_pekora.html"), KYOKO), None)
    check("case-insensitive handle", parse_official(fixture("hololive_kyoko.html"),
                                                    dict(KYOKO, handle="@hyakutokyoko")) is not None, True)
    check("not a talent page", parse_official("<html><body>Not found</body></html>", KYOKO), None)

    print("official URLs")
    check("en page preferred", official_candidates("https://hololive.hololivepro.com/talents/usada-pekora/"),
          ["https://hololive.hololivepro.com/en/talents/usada-pekora/",
           "https://hololive.hololivepro.com/talents/usada-pekora/"])
    check("already en", official_candidates("https://hololive.hololivepro.com/en/talents/hyakuto-kyoko/"),
          ["https://hololive.hololivepro.com/en/talents/hyakuto-kyoko/"])
    check("holostars /talent/", official_candidates("https://holostars.hololivepro.com/en/talent/kishido-temma/"),
          ["https://holostars.hololivepro.com/en/talent/kishido-temma/"])
    check("unknown host skipped", official_candidates("https://www.nijisanji.jp/talents/l/kanae"), [])
    check("non-talent path skipped", official_candidates("https://hololive.hololivepro.com/en/news/1/"), [])


def test_wiki():
    print("wiki infobox")
    w = parse_wiki(fixture("wiki_kyoko.txt"))
    check("name", (w["name"], w["name_native"]), ("Hyakuto Kyoko", "百灯キョーコ"))
    check("birthday '8 May'", w["birthday"], {"month": 5, "day": 8, "src": "wiki"})
    check("debut 'YouTube: 2026/09/25'", w["debut"], {"date": "2026-09-25", "src": "wiki"})
    check("official_website", w["official"], "https://hololive.hololivepro.com/en/talents/hyakuto-kyoko/")
    check("fields", [(f["label"], f["value"]) for f in w["fields"]],
          [("Fan Name", "Hyakuto Ikka"), ("Height", "162 cm (5'4\")"),
           ("Illustrator", "Illustration: Shogo Matsuo\nLive2D: Ilie Tou"), ("Fan Mark", "👮📢")])
    check("illustrator url", field(w, "Illustrator")["url"], "https://x.com/shogo_matsuo")
    check("all wiki src", {f["src"] for f in w["fields"]}, {"wiki"})
    check("links", w["links"], [{"label": "YouTube", "url": "https://www.youtube.com/@HyakutoKyoko"},
                                {"label": "Twitter", "url": "https://x.com/hyakuto_kyoko"}])
    w = parse_wiki(fixture("wiki_pekora.txt"))
    check("pekora birthday '12 January'", w["birthday"], {"month": 1, "day": 12, "src": "wiki"})
    check("pekora height template", field(w, "Height")["value"], "153 cm not including the ears")
    check("pekora fan mark", field(w, "Fan Mark")["value"], "👯")
    check("pekora no ref/template leftovers", any("{{" in f["value"] or "<ref" in f["value"] for f in w["fields"]), False)
    check("pekora secondary twitter label", [x["label"] for x in w["links"]],
          ["YouTube", "Twitch", "Twitter", "Twitter (secondary)", "bilibili"])
    w = parse_wiki("{{Character\n|birthday = ?\n|debut_date = TBA\n}}")
    check("unparseable -> None", (w["birthday"], w["debut"]), (None, None))


def test_merge():
    print("merge")
    off = parse_official(fixture("hololive_pekora.html"), PEKORA)
    wiki = parse_wiki(fixture("wiki_pekora.txt"))
    e = merge(off, wiki, "https://hololive.hololivepro.com/en/talents/usada-pekora/", "Usada Pekora", now=1)
    check("official url / wiki page", (e["official"], e["wiki"], e["fetched"]),
          ("https://hololive.hololivepro.com/en/talents/usada-pekora/", "Usada Pekora", 1))
    check("official fan name wins", field(e, "Fan Name"), {"label": "Fan Name", "value": "Nousagi Doumei",
                                                         "url": None, "src": "official"})
    check("wiki fills fan mark", field(e, "Fan Mark"), {"label": "Fan Mark", "value": "👯", "url": None, "src": "wiki"})
    check("no duplicate labels (Referred to as ~ Nicknames)",
          [f["label"] for f in e["fields"] if f["src"] == "wiki"], ["Fan Mark"])
    check("official birthday wins", e["birthday"]["src"], "official")
    check("official links win", e["links"][0]["url"], "https://www.youtube.com/channel/UC1DCedRgGHBdm81E1llLhOQ")
    check("output keys", sorted(e), sorted(["fetched", "official", "wiki", "name", "name_native", "catch", "intro",
                                            "image", "birthday", "debut", "fields", "hashtags", "links"]))
    e = merge(None, wiki, "https://ignored", "Usada Pekora", now=1)
    check("wiki only", (e["official"], e["birthday"]["src"], e["name"], e["image"], e["intro"]),
          (None, "wiki", "Usada Pekora", None, None))
    off = parse_official(fixture("hololive_kyoko.html"), KYOKO)
    e = merge(off, parse_wiki(fixture("wiki_kyoko.txt")), "u", "Hyakuto Kyoko", now=1)
    check("kyoko: official fan mark kept, nothing from wiki", [f["src"] for f in e["fields"]], ["official"] * 5)


class _VT:
    def __init__(self, cache):
        import threading
        self.cache, self._lock = cache, threading.Lock()


class _Resp:
    def __init__(self, status, text="", js=None):
        self.status_code, self.text, self._js, self.encoding = status, text, js, None

    def raise_for_status(self):
        if self.status_code >= 400:
            import requests
            raise requests.HTTPError(str(self.status_code))

    def json(self):
        return self._js


def test_class():
    print("Profiles class (scratch cache, stubbed network)")
    base = os.path.join(HERE, "..", "data", "tmp")
    os.makedirs(base, exist_ok=True)
    scratch = tempfile.mkdtemp(prefix="test_profiles_", dir=base)
    real = profiles.CACHE_FILE
    profiles.CACHE_FILE = os.path.join(scratch, "profiles.json")
    try:
        follows = [KYOKO, PEKORA, dict(TEMMA), {"provider": "twitch", "id": "5", "name": "nobody"},
                   {"provider": "kick", "id": "x", "name": "kick"}]
        vt = _VT({"youtube:" + KYOKO["id"]: {"page": "Hyakuto Kyoko"},
                  "youtube:" + PEKORA["id"]: {"page": "Usada Pekora"},
                  "youtube:" + TEMMA["id"]: {"fetched": 1}})            # a vtwiki miss: no page
        updates, logs = [], []
        p = profiles.Profiles({}, lambda *a: logs.append(a), lambda: updates.append(1), vt)
        p._follows_fn = lambda: follows
        calls = []

        def fake_get(url, params=None, headers=None, timeout=None):
            calls.append(url if not params else params.get("titles"))
            if params:
                name = {"Hyakuto Kyoko": "wiki_kyoko.txt", "Usada Pekora": "wiki_pekora.txt"}[params["titles"]]
                return _Resp(200, js={"query": {"pages": [{"revisions": [{"slots": {"main": {"content": fixture(name)}}}]}]}})
            check("browser UA for the official site", "Mozilla" in (headers or {}).get("User-Agent", ""), True)
            if "pekora" in url:
                import requests
                raise requests.ConnectionError("offline")
            return _Resp(200, text=fixture("hololive_kyoko.html"))
        p._s.get = fake_get
        a = p.activity()
        check("activity before", (a["done"], a["total"], a["found"], a["busy"]), (0, 2, 0, True))
        job = p._due()
        check("only channels with a wiki page are due", job[0] in ("youtube:" + KYOKO["id"], "youtube:" + PEKORA["id"]), True)
        for _ in range(2):
            key, f, page = p._due()
            p._store(key, p.lookup(f, page))
        check("nothing due afterwards", p._due(), None)
        k = p.get("youtube:" + KYOKO["id"])
        check("kyoko from the official page", (k["official"], k["catch"] is not None),
              ("https://hololive.hololivepro.com/en/talents/hyakuto-kyoko/", True))
        pk = p.get("youtube:" + PEKORA["id"])
        check("pekora: official offline -> wiki only, retried soon",
              (pk["official"], pk["birthday"], pk.get("partial")), (None, {"month": 1, "day": 12, "src": "wiki"}, True))
        check("get unknown", p.get("youtube:nope"), None)
        d = p.dates()
        check("dates", d["youtube:" + KYOKO["id"]], {"name": "Hyakuto Kyoko", "birthday": {"month": 5, "day": 8, "src": "official"},
                                                     "debut": {"date": "2026-09-25", "src": "official"}})
        a = p.activity()
        check("activity after", (a["done"], a["total"], a["found"], a["busy"], a["spacing"]), (2, 2, 1, False, profiles.SPACING))
        check("cache file written", os.path.isfile(profiles.CACHE_FILE) and not os.path.exists(profiles.CACHE_FILE + ".tmp"), True)
        p2 = profiles.Profiles({}, lambda *a: None, lambda: None, vt)
        check("cache reloads", p2.get("youtube:" + KYOKO["id"]), k)
        with open(profiles.CACHE_FILE, encoding="utf-8") as fh:
            check("file layout", sorted(json.load(fh)["channels"]), sorted(["youtube:" + KYOKO["id"], "youtube:" + PEKORA["id"]]))
        p.poke("youtube:" + KYOKO["id"])
        p2._follows_fn = p._follows_fn = lambda: follows
        check("poke makes a key due first", p._due()[0], "youtube:" + KYOKO["id"])
        vt.cache["youtube:" + KYOKO["id"]] = {"page": "Hyakuto Kyoko (renamed)"}
        p._poked.clear()
        p.cache["youtube:" + KYOKO["id"]]["fetched"] = 9e12
        check("wiki page changed -> due again", p._due()[0], "youtube:" + KYOKO["id"])
        check("wrong-channel page rejected in lookup", parse_official(fixture("hololive_kyoko.html"), PEKORA), None)
        # a broken cache file never crashes the constructor
        with open(profiles.CACHE_FILE, "w", encoding="utf-8") as fh:
            fh.write("{broken")
        check("broken cache -> empty", profiles.Profiles({}, None, None, vt).cache, {})
    finally:
        profiles.CACHE_FILE = real
        shutil.rmtree(scratch, ignore_errors=True)


def main():
    test_dates()
    test_official()
    test_wiki()
    test_merge()
    test_class()
    print("\nALL OK" if not failures else f"\n{failures} FAILED")
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())

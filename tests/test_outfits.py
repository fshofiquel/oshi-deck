"""Checks talents' outfits (core/sources/outfits.py): wiki parsing (Hololive Fan Wiki "Costumes" tab, Virtual
YouTuber wiki infobox gallery, captions), the first read announces nothing, a new outfit later is news (3D-model
shots aren't), a Hololive Fan Wiki page that doesn't name the followed channel isn't used, page_for / news.
The wikis are stubbed; scratch cache file only.

Run:  python tests/test_outfits.py
"""
import os
import shutil
import sys
import tempfile
import time

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "app"))
from core.sources import outfits as of  # noqa: E402

ok = True


def check(cond, msg):
    global ok
    print(("ok   " if cond else "FAIL ") + msg)
    ok &= bool(cond)


HOLO = """{{Verified|UCpeko|Pekora Ch.}}
=== Image Gallery ===
<tabber>Costumes =
<gallery widths="160" spacing="small" columns="1">
File:Usada Pekora - Full Illustration 01.png|Main full body<br />(by [https://twitter.com/yuukihagure Yuuki Hagure])
File:Usada Pekora - 3D Model 01-1.jpg|Main 3D Model
File:Usada Pekora - Nonstop Story Full Illustration.png|[[Nonstop Story]] Full Illustration<br />(by [https://twitter.com/naru Narumi-Nanami])
</gallery>
|-|
Artworks =
<gallery>
File:Not An Outfit.jpg|fan art
</gallery></tabber>"""
o = of.to_outfits(of.holo_costumes(HOLO))
check([x["name"] for x in o] == ["Main full body", "Main 3D Model", "Nonstop Story Full Illustration"], f"Costumes tab only ({[x['name'] for x in o]})")
check(o[0]["artist"] == "Yuuki Hagure" and o[2]["artist"] == "Narumi-Nanami", "artist taken from the caption, links cleaned")
check([x["model3d"] for x in o] == [False, True, False], "3D-model shots marked")
fv = of.to_outfits(of.fandom_versions("|image1 = <gallery>\nDokibird_Third_Model_Portrait.jpg|Main\nDokibird Portrait.jpg|Original\n</gallery>\n|caption1 ="))
check([(x["file"], x["name"]) for x in fv] == [("Dokibird_Third_Model_Portrait.jpg", "Main"), ("Dokibird Portrait.jpg", "Original")],
      "Virtual YouTuber wiki infobox versions")
check(of.holo_costumes("no gallery here") == [] and of.fandom_versions("|image1 = Pekora.png") == [], "nothing to find: empty")
check(of.clean_caption("'''Bold''' [[A|B]] text") == ("Bold B text", ""), "markup cleaned")


class VT:
    def __init__(self):
        import threading
        self._lock = threading.Lock()
        self.cache = {"youtube:UCpeko": {"page": "Usada Pekora"}, "twitch:1": {"page": "Usada Pekora"}, "youtube:UCdoki": {"page": "Dokibird"}}


scratch = tempfile.mkdtemp(prefix="outfits-test-")
try:
    news_got = []
    follows = [{"provider": "youtube", "id": "UCpeko", "name": "Pekora"}, {"provider": "twitch", "id": "1", "name": "Pekora TW"},
               {"provider": "youtube", "id": "UCdoki", "name": "Dokibird"}]
    job = of.Outfits(lambda *a: None, news_got.extend, VT(), follows_fn=lambda: follows, cache_file=os.path.join(scratch, "outfits.json"))
    pages = {"holo": HOLO, "fandom_doki": "|image1 = <gallery>\nDoki A.jpg|Main\n</gallery>"}
    calls = []

    def fake_api(api, **p):
        calls.append((api, p.get("action"), p.get("page") or p.get("titles")))
        if p["action"] == "parse":
            if api == of.HOLO_API:
                if p["page"] == "Usada Pekora":
                    return {"parse": {"title": "Usada Pekora", "wikitext": pages["holo"]}}
                return {"parse": {"title": p["page"], "wikitext": "{{Verified|UCsomeoneelse}} Costumes = <gallery>\nX.png|x\n</gallery>"}}
            return {"parse": {"title": p["page"], "wikitext": pages["fandom_doki"]}}
        files = p["titles"].split("|")
        return {"query": {"pages": [{"title": f, "imageinfo": [{"url": "https://img/" + f[5:], "thumburl": "https://thumb/" + f[5:]}]} for f in files]}}
    job._api = fake_api

    nxt = job._next()
    check(nxt and nxt[0] in ("Usada Pekora", "Dokibird"), "a followed talent's page is due")
    e = job._fetch("Usada Pekora", ["youtube:UCpeko", "twitch:1"], "Pekora")
    check(e["source"] == "Hololive Fan Wiki" and len(e["outfits"]) == 3 and e["outfits"][0]["thumb"].startswith("https://thumb/"), "Hololive Fan Wiki read, thumbnails")
    job._store("Usada Pekora", e); job._stored("Usada Pekora", e)
    check(news_got == [], "first read: nothing announced as new")
    pages["holo"] = HOLO.replace("</gallery>\n|-|", "File:Usada Pekora - Full Illustration 05.png|Fifth full body<br />(by Yuuki Hagure)\nFile:Usada Pekora - 3D Model 05.png|Fifth 3D Model\n</gallery>\n|-|", 1)
    e = job._fetch("Usada Pekora", ["youtube:UCpeko", "twitch:1"], "Pekora")
    job._store("Usada Pekora", e); job._stored("Usada Pekora", e)
    check([n["name"] for n in news_got] == ["Fifth full body"] and news_got[0]["key"] == "youtube:UCpeko" and news_got[0]["thumb"],
          "a new outfit later is news (the new 3D shot isn't)")
    pf = job.page_for(["twitch:1"])
    first = {x["file"]: x["first_seen"] for x in pf["outfits"]}
    check(pf and pf["page"] == "Usada Pekora" and len(pf["outfits"]) == 5 and len(set(first.values())) >= 1, "page_for: any of the talent's keys")
    check(len(job.news()) == 1, "news kept for the Posts feed")
    # a Hololive Fan Wiki page that's about someone else: not used -> Virtual YouTuber wiki
    e = job._fetch("Dokibird", ["youtube:UCdoki"], "Dokibird")
    check(e["source"] == "Virtual YouTuber wiki" and [x["name"] for x in e["outfits"]] == ["Main"], "page not naming the channel: Virtual YouTuber wiki used")
    pages["fandom_doki"] = "nothing"
    e = job._fetch("Dokibird", ["youtube:UCdoki"], "Dokibird")
    check(e.get("miss"), "no outfits anywhere: a miss (tried again in a week)")
    job.cache["news"] = [{"time": time.time() - 40 * 86400, "name": "old"}] + job.cache["news"]
    check([n["name"] for n in job.news()] == ["Fifth full body"], "news older than 30 days left out")
finally:
    shutil.rmtree(scratch, ignore_errors=True)

print("ALL OK" if ok else "SOME FAILED")
sys.exit(0 if ok else 1)

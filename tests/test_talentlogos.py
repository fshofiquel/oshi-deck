"""Checks the talent name logos (core/sources/talentlogos.py): picking the logo file from a Hololive
Fan Wiki page (with the strict channel check), image processing, and the cache.

Run:  python tests/test_talentlogos.py      (needs Pillow, no network)

The wikitext snippets are trimmed from the real pages (hololive.wiki, fetched 2026-11-25). The
class test uses a scratch folder under data/tmp (cache file and logo folder patched), never the
real data/talentlogos.json or data/logos.
"""
import io
import json
import os
import shutil
import sys
import tempfile

sys.stdout.reconfigure(encoding="utf-8")
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "app"))
from PIL import Image, ImageDraw  # noqa: E402

from core.sources import talentlogos  # noqa: E402
from core.sources.talentlogos import light_flag, parse_page, process_image  # noqa: E402

failures = 0
PEKORA_ID = "UC1DCedRgGHBdm81E1llLhOQ"
MIKO_ID = "UC-hM6YJuNYVAmUWxeIr9FeA"


def check(name, got, want):
    global failures
    ok = got == want
    failures += not ok
    print(("  ok    " if ok else "  FAIL  ") + name + ("" if ok else f"\n        got:  {got!r}\n        want: {want!r}"))


PEKORA_WT = """{{Infobox VTuber
|Image=<tabber>
Main  = [[File:Usada Pekora - Portrait 01.png|290x290px]]<br />'''Illustrator:''' [https://twitter.com/yuuki_tatsuya Yuuki Tatsuya]
</tabber>
|YouTube={{Verified|UC1DCedRgGHBdm81E1llLhOQ|Pekora Ch. 兎田ぺこら|Mode=YouTube}}
|Twitter={{Twitter|usadapekora|兎田ぺこら🎉🍑}}
}}
{{TOC Logo|Logo=Usada Pekora 01.png}}
'''Usada Pekora''' (兎田ぺこら) is a female Japanese Virtual YouTuber associated with [[hololive]]."""
PEKORA_IMAGES = ["Usada_Pekora_-_Portrait_01.png", "Channel_Logo_-_Usada_Pekora_01.png", "Logo_-_hololive_(Textless).png"]

MIKO_WT = """{{SHORTDESC:Number One Elite Mikochi Nye~!}}
{{Infobox VTuber
| Image                =
| YouTube              = {{Verified|UC-hM6YJuNYVAmUWxeIr9FeA|Miko Ch. さくらみこ|Mode=YouTube}}
| Twitch               =
}}
{{TOC Logo|Logo=Sakura Miko 03.png}}
== Songs ==
| Original by   = {{YouTube|UCOl0Rfe3Erum2cP74y7Eayw|GYARI|Mode=Channel}}"""
MIKO_IMAGES = ["Channel_Logo_-_Sakura_Miko_01.png", "Channel_Logo_-_Sakura_Miko_02.png",
               "Channel_Logo_-_Sakura_Miko_03.png", "Logo_-_Miko_no_Tsutome!.png", "Logo_-_YouTube_(Textless).png"]


def test_parse():
    print("parse_page")
    check("pekora: TOC Logo 01", parse_page(PEKORA_WT, PEKORA_IMAGES, PEKORA_ID), "File:Channel Logo - Usada Pekora 01.png")
    check("miko: TOC Logo 03 wins over the image list", parse_page(MIKO_WT, MIKO_IMAGES, MIKO_ID),
          "File:Channel Logo - Sakura Miko 03.png")
    check("other channel's page -> None", parse_page(MIKO_WT, MIKO_IMAGES, PEKORA_ID), None)
    check("song credit's channel id doesn't count", parse_page(MIKO_WT, MIKO_IMAGES, "UCOl0Rfe3Erum2cP74y7Eayw"), None)
    no_toc = MIKO_WT.replace("{{TOC Logo|Logo=Sakura Miko 03.png}}", "")
    check("no TOC Logo -> first Channel_Logo_ image", parse_page(no_toc, ["Logo_-_Miko_Radio.png"] + MIKO_IMAGES, MIKO_ID),
          "File:Channel Logo - Sakura Miko 01.png")
    check("no logo at all -> None", parse_page(no_toc, ["Logo_-_Miko_Radio.png"], MIKO_ID), None)
    check("no infobox channel -> None", parse_page("{{TOC Logo|Logo=X.png}}", [], MIKO_ID), None)
    check("empty channel id -> None", parse_page(MIKO_WT, MIKO_IMAGES, ""), None)


def _png(img, fmt="PNG"):
    b = io.BytesIO()
    img.save(b, fmt)
    return b.getvalue()


def _logo(size, color, box):
    img = Image.new("RGBA", size, (0, 0, 0, 0))
    ImageDraw.Draw(img).rectangle(box, fill=color)
    return img


def test_images():
    print("process_image / light_flag")
    out, light = process_image(_png(_logo((300, 200), (255, 255, 255, 255), (50, 40, 149, 79))))
    im = Image.open(io.BytesIO(out))
    check("trims transparent borders", im.size, (100, 40))
    check("output is PNG / RGBA", (im.format, im.mode), ("PNG", "RGBA"))
    check("white logo -> light False", light, False)
    out, light = process_image(_png(_logo((2000, 1000), (20, 20, 20, 255), (0, 0, 1999, 999))))
    check("2000x1000 scaled to 160 high", Image.open(io.BytesIO(out)).size, (320, 160))
    check("black logo -> light True", light, True)
    out, _ = process_image(_png(_logo((90, 30), (255, 0, 0, 255), (0, 0, 89, 29))))
    check("small logo kept (no upscale)", Image.open(io.BytesIO(out)).size, (90, 30))
    out, light = process_image(_png(Image.new("RGB", (400, 400), (255, 200, 0)), "JPEG"))
    check("JPEG accepted, scaled", (Image.open(io.BytesIO(out)).size, light), ((160, 160), False))
    # dark text with a few bright pixels and a faint (alpha <= 128) white glow: still dark
    img = _logo((200, 100), (255, 255, 255, 60), (0, 0, 199, 99))
    ImageDraw.Draw(img).rectangle((10, 10, 189, 89), fill=(30, 10, 40, 255))
    check("faint glow ignored by light flag", light_flag(img), True)
    for name, data in (("not an image", b"<html>hello</html>"), ("empty", b""),
                       ("fully transparent", _png(Image.new("RGBA", (50, 50), (0, 0, 0, 0)))),
                       ("GIF rejected", _png(Image.new("RGB", (20, 20)), "GIF"))):
        try:
            process_image(data)
            check(name + " -> ValueError", "no error", "ValueError")
        except ValueError:
            check(name + " -> ValueError", "ValueError", "ValueError")
    big = talentlogos.MAX_BYTES
    talentlogos.MAX_BYTES = 100
    try:
        process_image(_png(_logo((300, 300), (1, 2, 3, 255), (0, 0, 299, 299))))
        check("over the size limit -> ValueError", "no error", "ValueError")
    except ValueError:
        check("over the size limit -> ValueError", "ValueError", "ValueError")
    finally:
        talentlogos.MAX_BYTES = big


class _Resp:
    def __init__(self, status=200, js=None, content=b"", headers=None):
        self.status_code, self._js, self.content, self.headers = status, js, content, headers or {}

    def json(self):
        return self._js

    def raise_for_status(self):
        if self.status_code >= 400:
            import requests
            raise requests.HTTPError(str(self.status_code))

    def iter_content(self, n):
        for i in range(0, len(self.content), n):
            yield self.content[i:i + n]

    def close(self):
        pass


class _VT:
    def __init__(self, cache):
        import threading
        self.cache, self._lock = cache, threading.Lock()


def test_own_logo():
    print("own_logo (VTuber Fandom wiki file names, real ones from 2026-11-25)")
    cases = [("Projekt-Melody-Logo.png", "Projekt Melody", True), ("Logo pikamee.png", "Amano Pikamee", True),
             ("File:Dokibird Logo.png", "Dokibird", True), ("Kizuna AI - Nobangumi Logo.png", "Kizuna Ai", False),
             ("Liliana Vampaia Rogue persona logo by Pat.png", "Liliana Vampaia", False),
             ("Dokibird Dokilond VRChat Thumbnail with Logo.png", "Dokibird", False),
             ("VShojo Logo - New.svg", "Kson", False), ("PRISM Project - Logo.png", "Rikudou Yura", False),
             ("Hololive Myth Official Logo by X.jpg", "Mori Calliope", False), ("Kson Official Logo.png", "Kson", True),
             ("Usada Pekora 3D Model.png", "Usada Pekora", False),
             ("Pekora Logo.png", "Usada Pekora", True), ("The Logo.png", "The Wildcard Club", False),
             ("Club Logo.png", "The Wildcard Club", True)]
    for f, page, want in cases:
        check(f"{f} ({page})", talentlogos.own_logo(f, page), want)


def test_user_logos():
    print("your own logos (data/talent-logos, scratch folder)")
    base = os.path.join(HERE, "..", "data", "tmp")
    os.makedirs(base, exist_ok=True)
    scratch = tempfile.mkdtemp(prefix="test_userlogos_", dir=base)
    real = talentlogos.CACHE_FILE, talentlogos.USER_DIR
    talentlogos.CACHE_FILE = os.path.join(scratch, "talentlogos.json")
    talentlogos.USER_DIR = os.path.join(scratch, "talent-logos")
    try:
        follows = [{"provider": "youtube", "id": "UCaaaaaaaaaaaaaaaaaaaaaa", "name": "Nimi Nightmare", "handle": "@niminightmare"},
                   {"provider": "twitch", "id": "77", "name": "Nachoneko", "handle": "nachoneko"},
                   {"provider": "youtube", "id": "UCbbbbbbbbbbbbbbbbbbbbbb", "name": "Kson"}]
        t = talentlogos.TalentLogos(lambda *a: None, lambda: None, _VT({}))
        t._follows_fn = lambda: follows
        check("no folder: nothing", t.logos(), {})
        os.makedirs(talentlogos.USER_DIR)
        with open(os.path.join(talentlogos.USER_DIR, "@NimiNightmare.png"), "wb") as fh:
            fh.write(_png(_logo((400, 200), (20, 20, 20, 255), (10, 10, 389, 189))))
        with open(os.path.join(talentlogos.USER_DIR, "nachoneko.webp"), "wb") as fh:
            img = _logo((300, 100), (250, 250, 250, 255), (0, 0, 299, 99))
            buf = io.BytesIO(); img.save(buf, "WEBP"); fh.write(buf.getvalue())
        with open(os.path.join(talentlogos.USER_DIR, "notes.txt"), "w") as fh:
            fh.write("not an image")
        lg = t.logos()
        check("drop-in by @handle and by name", sorted(lg), ["twitch:77", "youtube:UCaaaaaaaaaaaaaaaaaaaaaa"])
        check("dark own logo -> light backing", lg["youtube:UCaaaaaaaaaaaaaaaaaaaaaa"]["light"], True)
        check("drop-in logos are marked 'file'", lg["twitch:77"].get("own"), "file")
        src = os.path.join(scratch, "picked.png")
        with open(src, "wb") as fh:
            fh.write(_png(_logo((900, 300), (200, 40, 40, 255), (50, 50, 849, 249))))
        r = t.set_logo("youtube:UCbbbbbbbbbbbbbbbbbbbbbb", src)
        check("Set logo from a file", r["ok"], True)
        saved = os.path.join(talentlogos.USER_DIR, "youtube_UCbbbbbbbbbbbbbbbbbbbbbb.png")
        check("saved as <provider>_<id>.png, trimmed + scaled", Image.open(saved).size, (640, 160))
        check("it shows up, marked 'set' (Reset can remove it)", t.logos().get("youtube:UCbbbbbbbbbbbbbbbbbbbbbb", {}).get("own"), "set")
        check("a network path is refused", t.set_logo("youtube:UCbbbbbbbbbbbbbbbbbbbbbb", r"\\server\share\x.png")["ok"], False)
        check("a text file is refused", t.set_logo("youtube:UCbbbbbbbbbbbbbbbbbbbbbb",
                                                   os.path.join(talentlogos.USER_DIR, "notes.txt"))["ok"], False)
        check("nothing / a non-link is refused", t.set_logo("youtube:UCbbbbbbbbbbbbbbbbbbbbbb", "ftp://x")["ok"], False)
        r = t.reset_logo("youtube:UCbbbbbbbbbbbbbbbbbbbbbb")
        check("Reset logo removes it", (r["ok"], os.path.exists(saved), "youtube:UCbbbbbbbbbbbbbbbbbbbbbb" in t.logos()),
              (True, False, False))
        r = t.reset_logo("youtube:UCaaaaaaaaaaaaaaaaaaaaaa")
        check("Reset with a drop-in file by name: says so, file stays",
              (r["ok"], "still" in r["message"], "youtube:UCaaaaaaaaaaaaaaaaaaaaaa" in t.logos()), (True, True, True))
        # Kson (Set logo removed above): drop-ins "kson.jpg" + "Kson.png" -> the .png wins
        with open(os.path.join(talentlogos.USER_DIR, "kson.jpg"), "wb") as fh:
            fh.write(_png(_logo((300, 100), (10, 200, 10, 255), (0, 0, 299, 99)).convert("RGB"), "JPEG"))
        with open(os.path.join(talentlogos.USER_DIR, "Kson.png"), "wb") as fh:
            fh.write(_png(_logo((300, 100), (200, 10, 10, 255), (0, 0, 299, 99))))
        k = t.logos().get("youtube:UCbbbbbbbbbbbbbbbbbbbbbb") or {}
        used = [path for path in t._user if os.path.basename(path).lower().startswith("kson")]
        check("same name .png and .jpg: the .png is used, marked 'file'", (k.get("own"), [os.path.basename(x) for x in used]),
              ("file", ["Kson.png"]))
    finally:
        talentlogos.CACHE_FILE, talentlogos.USER_DIR = real
        shutil.rmtree(scratch, ignore_errors=True)


def test_class():
    print("TalentLogos class (scratch folder, stubbed network)")
    base = os.path.join(HERE, "..", "data", "tmp")
    os.makedirs(base, exist_ok=True)
    scratch = tempfile.mkdtemp(prefix="test_talentlogos_", dir=base)
    real = talentlogos.CACHE_FILE, talentlogos.LOGO_DIR, talentlogos.USER_DIR
    talentlogos.CACHE_FILE = os.path.join(scratch, "talentlogos.json")
    talentlogos.LOGO_DIR = os.path.join(scratch, "logos")
    talentlogos.USER_DIR = os.path.join(scratch, "talent-logos")
    try:
        follows = [{"provider": "youtube", "id": PEKORA_ID, "name": "Pekora", "added": 2},
                   {"provider": "youtube", "id": MIKO_ID, "name": "Miko", "added": 1},
                   {"provider": "youtube", "id": "UCnopagenopagenopagenop", "name": "no page"},
                   {"provider": "twitch", "id": "5", "name": "twitch"}]
        vt = _VT({"youtube:" + PEKORA_ID: {"page": "Usada Pekora"},
                  "youtube:" + MIKO_ID: {"page": "Sakura Miko"},
                  "twitch:5": {"page": "Someone"},
                  "youtube:UCnopagenopagenopagenop": {"fetched": 1}})
        updates, logs = [], []
        t = talentlogos.TalentLogos(lambda *a: logs.append(a), lambda: updates.append(1), vt)
        check("descriptive User-Agent", t._s.headers["User-Agent"].startswith("OshiDeck/"), True)
        t._follows_fn = lambda: follows
        logo_png = _png(_logo((1200, 500), (240, 80, 120, 255), (100, 100, 1099, 399)))
        calls = []

        def fake_get(url, params=None, timeout=None, stream=False):
            calls.append(params.get("action") if params else url)
            if params and params["action"] == "parse":
                # Miko's page "lists" Pekora's channel: must be rejected
                wt = PEKORA_WT if params["page"] == "Usada Pekora" else MIKO_WT.replace(MIKO_ID, PEKORA_ID)
                return _Resp(js={"parse": {"title": params["page"], "wikitext": wt, "images": PEKORA_IMAGES}})
            if params and params["action"] == "query":
                check("imageinfo asks for the logo file", params["titles"], "File:Channel Logo - Usada Pekora 01.png")
                return _Resp(js={"query": {"pages": [{"title": params["titles"], "imageinfo": [{
                    "url": "https://static.example/Channel_Logo_-_Usada_Pekora_01.png", "mime": "image/png",
                    "size": len(logo_png), "descriptionurl": "https://hololive.wiki/wiki/File:Channel_Logo_-_Usada_Pekora_01.png"}]}]}})
            return _Resp(content=logo_png, headers={"Content-Length": str(len(logo_png))})
        t._s.get = fake_get
        fcalls = []

        def fake_fandom(url, params=None, timeout=None, stream=False):
            # the VTuber Fandom wiki: only "Someone" (the Twitch follow) has an own logo
            fcalls.append(params.get("prop") if params else url)
            if params and params.get("prop") == "images":
                imgs = ([{"title": "File:Someone Logo.png"}, {"title": "File:VShojo Logo - New.svg"}]
                        if params["titles"].startswith("Someone|") else [{"title": "File:Hololive Myth Official Logo.png"}])
                return _Resp(js={"query": {"pages": {"1": {"title": params["titles"].split("|")[0], "images": imgs}}}})
            if params and params.get("prop") == "imageinfo":
                check("Fandom: the own logo is asked for", params["titles"], "File:Someone Logo.png")
                return _Resp(js={"query": {"pages": {"2": {"imageinfo": [{"url": "https://static.example/Someone_Logo.png",
                                                                         "mime": "image/png", "size": len(logo_png)}]}}}})
            return _Resp(content=logo_png, headers={"Content-Length": str(len(logo_png))})
        t._fs.get = fake_fandom
        a = t.activity()
        check("activity before", (a["done"], a["total"], a["found"], a["busy"]), (0, 3, 0, True))
        check("newest follow first", t._next()[0], "youtube:" + PEKORA_ID)
        for _ in range(3):
            key, args, label = t._next()
            entry = t._fetch(*args)
            t._store(key, entry)
            t._stored(key, entry)
        check("nothing due afterwards", t._next(), None)
        check("3 requests for a hit, 1 for a miss", calls, ["parse", "query",
              "https://static.example/Channel_Logo_-_Usada_Pekora_01.png", "parse"])
        hit = t.cache["youtube:" + PEKORA_ID]
        check("hit entry", {k: v for k, v in hit.items() if k != "fetched"},
              {"page": "Usada Pekora", "file": "talent_youtube_" + PEKORA_ID + ".png", "light": False,
               "source": "https://hololive.wiki/wiki/File:Channel_Logo_-_Usada_Pekora_01.png", "miss": False,
               "v": talentlogos.PARSER})
        path = os.path.join(talentlogos.LOGO_DIR, hit["file"])
        check("logo file written (trimmed, 160 high)", Image.open(path).size, (533, 160))
        check("no .tmp left", os.path.exists(path + ".tmp"), False)
        miss = t.cache["youtube:" + MIKO_ID]
        check("miss entry (wrong channel)", {k: v for k, v in miss.items() if k != "fetched"},
              {"page": "Sakura Miko", "file": None, "light": False, "source": None, "miss": True, "v": talentlogos.PARSER})
        check("on_update only for the hits", updates, [1, 1])
        # 2.8.3: the wiki's {{Official Artist Channel|UC...}} (talents with YouTube's artist badge) counts like Verified
        oac = "| YouTube = <span>{{Official Artist Channel|UCp6993wxpyDPHUpavwDFqgg|Sora}}</span>"
        check("Official Artist Channel template accepted", talentlogos.channel_ids(oac), ["UCp6993wxpyDPHUpavwDFqgg"])
        sora_page = oac + "\n{{TOC Logo|Logo=Sora 01.png}}"
        check("... still strict: another channel is not", talentlogos.parse_page(sora_page, [], "UC" + "x" * 22), None)
        check("... and gives its logo", talentlogos.parse_page(sora_page, [], "UCp6993wxpyDPHUpavwDFqgg"), "File:Channel Logo - Sora 01.png")
        check("a fresh miss is not due", t._due(), None)
        old = dict(t.cache["youtube:" + MIKO_ID])
        old.pop("v", None)
        t.cache["youtube:" + MIKO_ID] = old
        check("a fresh miss from the old parser is looked up again", t._due() is not None, True)
        t.cache["youtube:" + MIKO_ID] = dict(old, v=talentlogos.PARSER)
        check("Fandom asked for Miko (no own logo) and the Twitch follow", fcalls,
              ["images", "images", "imageinfo", "https://static.example/Someone_Logo.png"])
        tw = t.cache["twitch:5"]
        check("Twitch follow: Fandom hit", (tw["miss"], tw["file"], tw["source"]),
              (False, "talent_twitch_5.png", "https://virtualyoutuber.fandom.com/wiki/File:Someone_Logo.png"))
        lg = t.logos()
        check("logos(): only the hits", sorted(lg), sorted(["youtube:" + PEKORA_ID, "twitch:5"]))
        v = lg["youtube:" + PEKORA_ID]
        check("logos(): data URL + light", (v["src"].startswith("data:image/png;base64,"), v["light"]), (True, False))
        a = t.activity()
        check("activity after", (a["done"], a["total"], a["found"], a["busy"]), (3, 3, 2, False))
        with open(talentlogos.CACHE_FILE, encoding="utf-8") as fh:
            check("file layout", sorted(json.load(fh)["channels"]), sorted(["youtube:" + PEKORA_ID, "youtube:" + MIKO_ID, "twitch:5"]))
        t2 = talentlogos.TalentLogos(None, None, vt)
        check("cache reloads", t2.cache["youtube:" + PEKORA_ID], hit)
        t.cache["youtube:" + MIKO_ID]["fetched"] -= talentlogos.MISS_TTL + 10
        check("old miss due again", t._next()[0], "youtube:" + MIKO_ID)
        t.cache["youtube:" + MIKO_ID]["fetched"] += talentlogos.MISS_TTL + 10
        t.cache["youtube:" + PEKORA_ID]["fetched"] -= talentlogos.MISS_TTL + 10
        check("hit not due after 14 days", t._next(), None)
        os.remove(path)
        t3 = talentlogos.TalentLogos(None, None, vt)
        check("logos(): missing file skipped", "youtube:" + PEKORA_ID in t3.logos(), False)

        # a missing page, a non-image download
        def missing(url, params=None, timeout=None, stream=False):
            return _Resp(js={"error": {"code": "missingtitle", "info": "The page you specified doesn't exist."}})
        t._s.get = missing
        e = t.lookup(PEKORA_ID, "Nobody Here")
        check("missing page -> miss", (e["miss"], e["page"]), (True, None))

        def html(url, params=None, timeout=None, stream=False):
            r = fake_get(url, params, timeout, stream)
            if not params:
                r.content = b"<html>blocked</html>"
            return r
        t._s.get = html
        e = t.lookup(PEKORA_ID, "Usada Pekora")
        check("non-image download -> miss", (e["miss"], "_png" in e), (True, False))

        def offline(url, params=None, timeout=None, stream=False):
            import requests
            raise requests.ConnectionError("offline")
        t._s.get = offline
        try:
            t.lookup(PEKORA_ID, "Usada Pekora")
            check("network error raises (retried later)", "no error", "raised")
        except Exception:
            check("network error raises (retried later)", "raised", "raised")
        with open(talentlogos.CACHE_FILE, "w", encoding="utf-8") as fh:
            fh.write("{broken")
        check("broken cache -> empty", talentlogos.TalentLogos(None, None, vt).cache, {})
    finally:
        talentlogos.CACHE_FILE, talentlogos.LOGO_DIR, talentlogos.USER_DIR = real
        shutil.rmtree(scratch, ignore_errors=True)


def main():
    test_parse()
    test_images()
    test_own_logo()
    test_user_logos()
    test_class()
    print("\nALL OK" if not failures else f"\n{failures} FAILED")
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())

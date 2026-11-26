"""Checks the local avatar copies (core/sources/avatars.py): image processing, the cache, which
channels are due, 404 / 429 handling, prune.

Run:  python tests/test_avatars.py      (needs Pillow, no network)

Uses a scratch folder under data/tmp (cache file and avatar folder patched), never the real
data/avatars.json or data/cache/avatars.
"""
import base64
import io
import json
import os
import shutil
import sys
import tempfile

sys.stdout.reconfigure(encoding="utf-8")
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "app"))
from PIL import Image  # noqa: E402

from core.sources import avatars  # noqa: E402

failures = 0


def check(name, got, want):
    global failures
    ok = got == want
    failures += not ok
    print(("  ok    " if ok else "  FAIL  ") + name + ("" if ok else f"\n        got:  {got!r}\n        want: {want!r}"))


def _img(img, fmt="PNG"):
    b = io.BytesIO()
    img.save(b, fmt)
    return b.getvalue()


class _Resp:
    def __init__(self, status=200, content=b"", headers=None):
        self.status_code, self.content, self.headers = status, content, headers or {}

    def raise_for_status(self):
        if self.status_code >= 400:
            import requests
            raise requests.HTTPError(str(self.status_code))

    def iter_content(self, n):
        for i in range(0, len(self.content), n):
            yield self.content[i:i + n]

    def close(self):
        pass


def run_one(a):
    """One loop round without the sleeping: _next, _fetch, _store, _stored."""
    job = a._next()
    if job is None:
        return None
    key, args, _ = job
    entry = a._fetch(*args)
    a._store(key, entry)
    a._stored(key, entry)
    return key


def test_images():
    print("process_image")
    src = Image.new("RGBA", (300, 200), (0, 0, 0, 0))
    for x in range(100, 200):                    # opaque red 100x100 in the middle, rest transparent
        for y in range(50, 150):
            src.putpixel((x, y), (255, 0, 0, 255))
    out = avatars.process_image(_img(src))
    im = Image.open(io.BytesIO(out))
    check("88x88 JPEG", (im.format, im.size, im.mode), ("JPEG", (88, 88), "RGB"))
    check("centre-cropped square (the red block fills it)", im.getpixel((44, 44))[0] > 200, True)
    corner = Image.new("RGBA", (100, 100), (0, 0, 0, 0))
    im = Image.open(io.BytesIO(avatars.process_image(_img(corner))))
    r, g, b = im.getpixel((10, 10))
    check("transparent flattened on dark grey", max(abs(r - 51), abs(g - 51), abs(b - 51)) < 6, True)
    for name, data in (("not an image", b"<html>hi</html>"), ("empty", b"")):
        try:
            avatars.process_image(data)
            check(name + " -> ValueError", "no error", "ValueError")
        except ValueError:
            check(name + " -> ValueError", "ValueError", "ValueError")
    check("sanitised file name", avatars.file_name("youtube:UC-a_b/../x"), "youtube_UC-a_b____x.jpg")


def test_class():
    print("Avatars class (scratch folder, stubbed network)")
    base = os.path.join(HERE, "..", "data", "tmp")
    os.makedirs(base, exist_ok=True)
    scratch = tempfile.mkdtemp(prefix="test_avatars_", dir=base)
    real = avatars.CACHE_FILE, avatars.DIR
    avatars.CACHE_FILE = os.path.join(scratch, "avatars.json")
    avatars.DIR = os.path.join(scratch, "cache", "avatars")
    try:
        follows = [{"provider": "youtube", "id": "UCa", "avatar": "https://yt3.example/a=s88", "added": 1},
                   {"provider": "youtube", "id": "UCb", "avatar": "https://yt3.example/b=s88", "added": 3},
                   {"provider": "twitch", "id": "7", "avatar": "https://jtv.example/7.png", "added": 2},
                   {"provider": "youtube", "id": "UCnone", "added": 4}]          # no avatar: not a candidate
        updates, logs = [], []
        a = avatars.Avatars(lambda *x: logs.append(x), updates.append)
        a._follows_fn = lambda: follows
        check("browser-like User-Agent", a._s.headers["User-Agent"].startswith("Mozilla/5.0"), True)
        png = _img(Image.new("RGBA", (400, 300), (10, 120, 200, 128)))
        status = {}
        calls = []

        def fake_get(url, timeout=None, stream=False, **kw):
            calls.append(url)
            return _Resp(status.get(url, 200), png)
        a._s.get = fake_get
        st = a.activity()
        check("activity before", (st["done"], st["total"], st["found"], st["busy"]), (0, 3, 0, True))
        check("newest never-fetched first", a._next()[0], "youtube:UCb")
        status["https://jtv.example/7.png"] = 404
        for _ in range(3):
            run_one(a)
        check("nothing due afterwards", a._next(), None)
        check("one request each, newest first", calls, ["https://yt3.example/b=s88", "https://jtv.example/7.png",
                                                        "https://yt3.example/a=s88"])
        path = os.path.join(avatars.DIR, "youtube_UCb.jpg")
        with Image.open(path) as im:
            check("stored as 88x88 JPEG <provider>_<id>.jpg", (im.format, im.size), ("JPEG", (88, 88)))
        check("no .tmp left", os.path.exists(path + ".tmp"), False)
        check("404 -> miss entry, no file", {k: v for k, v in a.cache["twitch:7"].items() if k != "fetched"},
              {"url": "https://jtv.example/7.png", "file": None, "miss": True})
        check("on_update(key) only for hits", updates, ["youtube:UCb", "youtube:UCa"])
        av = a.avatars()
        check("avatars(): hits only", sorted(av), ["youtube:UCa", "youtube:UCb"])
        src = av["youtube:UCb"]
        with open(path, "rb") as fh:
            raw = fh.read()
        check("data: URL decodes to the JPEG file", base64.b64decode(src.split(",", 1)[1]) == raw
              and src.startswith("data:image/jpeg;base64,"), True)
        st = a.activity()
        check("activity after", (st["done"], st["total"], st["found"], st["busy"]), (3, 3, 2, False))
        with open(avatars.CACHE_FILE, encoding="utf-8") as fh:
            check("file layout", sorted(json.load(fh)["channels"]), ["twitch:7", "youtube:UCa", "youtube:UCb"])
        check("cache reloads", avatars.Avatars(None, None).cache["youtube:UCb"], a.cache["youtube:UCb"])

        # the channel changed its picture -> due again; a fresh follow comes before it
        follows[0] = dict(follows[0], avatar="https://yt3.example/a2=s88")
        follows.append({"provider": "youtube", "id": "UCnew", "avatar": "https://yt3.example/new", "added": 9})
        check("never-fetched before changed url", a._next()[0], "youtube:UCnew")
        run_one(a)
        check("URL change -> due again", a._next()[:2], ("youtube:UCa", ("youtube:UCa", "https://yt3.example/a2=s88")))
        run_one(a)
        check("entry holds the new URL", a.cache["youtube:UCa"]["url"], "https://yt3.example/a2=s88")
        check("then nothing", a._next(), None)

        # misses retried after 7 days
        a.cache["twitch:7"]["fetched"] -= avatars.MISS_TTL + 10
        check("old miss due again", a._next()[0], "twitch:7")
        status["https://jtv.example/7.png"] = 200
        run_one(a)
        check("miss became a hit", (a.cache["twitch:7"]["miss"], "twitch:7" in a.avatars()), (False, True))

        # 429 / 5xx raise (the loop backs off), nothing stored
        follows.append({"provider": "youtube", "id": "UCrate", "avatar": "https://yt3.example/rate", "added": 10})
        for code in (429, 503):
            status["https://yt3.example/rate"] = code
            try:
                run_one(a)
                check(f"HTTP {code} raises", "no error", "raised")
            except Exception:
                check(f"HTTP {code} raises", "raised", "raised")
        check("failed lookup stores nothing", "youtube:UCrate" in a.cache, False)
        status["https://yt3.example/rate"] = 200
        # a 200 that isn't an image -> miss
        a._s.get = lambda url, timeout=None, stream=False, **kw: _Resp(200, b"<html>blocked</html>")
        run_one(a)
        check("non-image -> miss", a.cache["youtube:UCrate"]["miss"], True)
        a._s.get = fake_get

        # a hit turning into a miss removes the old file
        follows[1] = dict(follows[1], avatar="https://yt3.example/b2")
        status["https://yt3.example/b2"] = 410
        run_one(a)
        check("410 on a changed picture: miss, old file dropped", (a.cache["youtube:UCb"]["miss"], os.path.exists(path)),
              (True, False))

        # prune
        keep = {"youtube:UCa", "twitch:7"}
        n = a.prune(keep)
        check("prune removed the others", (n, sorted(a.cache)), (3, ["twitch:7", "youtube:UCa"]))
        check("prune keeps files of kept keys", sorted(os.listdir(avatars.DIR)), ["twitch_7.jpg", "youtube_UCa.jpg"])
        a.prune(set())
        check("prune of everything empties the folder", os.listdir(avatars.DIR), [])
        with open(avatars.CACHE_FILE, encoding="utf-8") as fh:
            check("prune saved", json.load(fh)["channels"], {})

        # a hit whose file vanished is skipped by avatars()
        run_one(a)
        os.remove(os.path.join(avatars.DIR, os.listdir(avatars.DIR)[0]))
        check("missing file skipped", avatars.Avatars(None, None).avatars(), {})

        with open(avatars.CACHE_FILE, "w", encoding="utf-8") as fh:
            fh.write("{broken")
        check("broken cache -> empty", avatars.Avatars(None, None).cache, {})
    finally:
        avatars.CACHE_FILE, avatars.DIR = real
        shutil.rmtree(scratch, ignore_errors=True)


def main():
    test_images()
    test_class()
    print("\nALL OK" if not failures else f"\n{failures} FAILED")
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())

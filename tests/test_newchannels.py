"""Checks new-channel detection (core/sources/newchannels.py).

Run:  python tests/test_newchannels.py      (no network; the cache lives in a scratch folder)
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
from core.sources import newchannels as nc  # noqa: E402
from core.sources.vtwiki import _field  # noqa: E402

ok = True


def check(cond, msg):
    global ok
    print(("ok   " if cond else "FAIL ") + msg)
    ok &= bool(cond)


UC = "UC1opHUrw8rvnsadT-iGp7Cg"
# --- normalise
check(nc.normalise("https://www.youtube.com/@HyakutoKyoko") == ("youtube", "handle", "hyakutokyoko"), "yt handle")
check(nc.normalise("https://m.youtube.com/@Foo/") == ("youtube", "handle", "foo"), "m. + trailing slash")
check(nc.normalise("youtube.com/@Foo/videos?x=1#a") == ("youtube", "handle", "foo"), "no scheme, query, tab")
check(nc.normalise(f"https://www.youtube.com/channel/{UC}?sub=1") == ("youtube", "id", UC), "yt channel id")
check(nc.normalise("https://www.youtube.com/c/FooBar") is None, "/c/ custom url -> None")
check(nc.normalise("https://www.youtube.com/watch?v=abc") is None, "video -> None")
check(nc.normalise("https://www.twitch.tv/UsadaPekora_Hololive/") == ("twitch", "login", "usadapekora_hololive"), "twitch")
check(nc.normalise("https://www.twitch.tv/videos/123") is None, "twitch videos -> None")
check(nc.normalise("https://twitter.com/usadapekora") == ("x", "handle", "usadapekora"), "twitter")
check(nc.normalise("https://x.com/Foo?s=20") == ("x", "handle", "foo"), "x.com")
check(nc.normalise("https://x.com/intent/tweet") is None, "x intent -> None")
check(nc.normalise("https://space.bilibili.com/1") is None and nc.normalise(None) is None, "other / junk")

# --- parse_links on the real fixtures and made-up snippets
with open(os.path.join(HERE, "fixtures", "wiki_pekora.txt"), encoding="utf-8") as fh:
    pekora = fh.read()
ch = nc.parse_links(_field(pekora, "channel"))
check(ch == [("youtube", "handle", "usadapekora"), ("twitch", "login", "usadapekora_hololive")], f"pekora channel field {ch}")
so = nc.parse_links(_field(pekora, "social_media"))
check(so == [("x", "handle", "usadapekora"), ("x", "handle", "uraakapeko")], f"pekora social_media {so}")
with open(os.path.join(HERE, "fixtures", "wiki_kyoko.txt"), encoding="utf-8") as fh:
    kyoko = fh.read()
check(nc.parse_links(_field(kyoko, "channel")) == [("youtube", "handle", "hyakutokyoko")], "kyoko channel")
multi = (f"[https://www.youtube.com/@Main YouTube]<br>[https://www.youtube.com/channel/{UC} Sub]"
         "<ref>{{Link|url=https://www.twitch.tv/ignored}}</ref><br>[https://www.twitch.tv/MainTV Twitch]"
         "<ref name=a>https://x.com/refonly</ref><br>[https://www.youtube.com/@Main again]")
check(nc.parse_links(multi) == [("youtube", "handle", "main"), ("youtube", "id", UC), ("twitch", "login", "maintv")],
      "several links, refs skipped, no repeats")
check(nc.parse_links("") == [] and nc.parse_links(None) == [], "empty")
check(nc.key_link(nc.link_key(("youtube", "handle", "x"))) == ("youtube", "handle", "x")
      and nc.key_link(nc.link_key(("youtube", "id", UC))) == ("youtube", "id", UC)
      and nc.key_link("twitch:abc") == ("twitch", "login", "abc"), "link_key round trip")

# --- matches
F = [{"provider": "youtube", "id": UC, "handle": "@Main", "name": "Main"},
     {"provider": "twitch", "id": "557359020", "handle": "maintv", "name": "MainTV"}]
check(nc.matches(("youtube", "id", UC), F), "match yt by id")
check(nc.matches(("youtube", "handle", "main"), F), "match yt by handle (case, @)")
check(nc.matches(("youtube", "handle", "other"), F) is False, "no match other handle")
check(nc.matches(("twitch", "login", "maintv"), F), "match twitch by login")
check(nc.matches(("twitch", "login", "other"), F) is False, "no match twitch")
check(nc.matches(("youtube", "handle", "maintv"), F) is False, "providers are not mixed up")
check(nc.matches(("youtube", "handle", "nohandle"), [{"provider": "youtube", "id": "x", "handle": None}]) is False,
      "follow without handle")

# --- job with a scratch folder and stubs
tmp_root = os.path.join(HERE, "..", "data", "tmp")
os.makedirs(tmp_root, exist_ok=True)
tmp = tempfile.mkdtemp(dir=tmp_root)


class Stub:
    def __init__(self, cache):
        self.cache = cache


try:
    follows = [{"provider": "youtube", "id": UC, "handle": "@Main", "name": "Main Ch"},
               {"provider": "youtube", "id": "UCsolo", "handle": "@solo", "name": "Solo"}]
    wiki = Stub({f"youtube:{UC}": {"page": "Main Talent"}, "youtube:UCsolo": {"page": "Solo Talent"},
                 "twitch:gone": {"page": "Gone"}})
    prof = Stub({"youtube:UCsolo": {"links": [{"label": "X", "url": "https://twitter.com/Solo_X"},
                                              {"label": "Twitch", "url": "https://www.twitch.tv/solotv"}]}})
    path = os.path.join(tmp, "newchannels.json")
    updates = []
    job = nc.NewChannels(wiki, prof, on_update=lambda: updates.append(1), cache_file=path, follows_fn=lambda: follows)
    check(job.candidates() == [] or [c["key"] for c in job.candidates()] == ["twitch:solotv"],
          "before any fetch only profile links count")
    pages = {"Main Talent": ("|channel = [https://www.youtube.com/@Main YouTube]<br>[https://www.twitch.tv/MainTV Twitch]<br>"
                             "[https://www.youtube.com/@hololive Hololive]<br>[https://www.youtube.com/@MainSub Sub]\n"
                             "|social_media = [https://twitter.com/MainX Twitter]\n")}
    job._wikitext = lambda t: pages.get(t, "")
    page, args, label = job._next()
    entry = job._fetch(*args)
    check(entry["links"][:2] == ["youtube:@main", "twitch:maintv"] and entry["x"] == "mainx", f"_fetch entry {entry}")
    job._store(page, entry)
    job._stored(page, entry)
    check(len(updates) == 1, "on_update after new candidates")
    c = {x["key"]: x for x in job.candidates()}
    check(set(c) == {"twitch:maintv", "youtube:@mainsub", "twitch:solotv"}, f"candidates {sorted(c)}")
    check(c["twitch:maintv"]["url"] == "https://www.twitch.tv/maintv" and c["twitch:maintv"]["from_key"] == f"youtube:{UC}"
          and c["twitch:maintv"]["name"] == "Main Ch" and c["twitch:maintv"]["handle"] is None, "candidate fields")
    check(c["youtube:@mainsub"]["handle"] == "@mainsub" and c["youtube:@mainsub"]["channel_id"] is None, "yt candidate")
    check("youtube:@hololive" not in c, "org channel skipped")
    # follow the twitch channel -> no longer a candidate
    follows.append({"provider": "twitch", "id": "123", "handle": "maintv", "name": "MainTV"})
    check("twitch:maintv" not in {x["key"] for x in job.candidates()}, "followed -> not a candidate")
    # dismiss
    job.dismiss("youtube:@MainSub")
    check("youtube:@mainsub" not in {x["key"] for x in job.candidates()}, "dismissed (case-insensitive)")
    # x handles
    xh = job.x_handles()
    check(xh == {f"youtube:{UC}": "mainx", "youtube:UCsolo": "solo_x"}, f"x_handles {xh}")
    # notified
    first = job.new_since_last_notified()
    check([x["key"] for x in first] == ["twitch:solotv"], "first notification")
    check(job.new_since_last_notified() == [], "second: already notified")
    # cache round trip
    job2 = nc.NewChannels(wiki, prof, cache_file=path, follows_fn=lambda: follows)
    check(job2.cache["dismissed"] == ["youtube:@MainSub"] and job2.cache["notified"] == ["twitch:solotv"]
          and "Main Talent" in job2.cache["talents"], "cache saved and loaded")
    check(job2.new_since_last_notified() == [], "notified survives restart")
    # due logic
    nxt = job2._next()
    check(nxt and nxt[0] == "Solo Talent", "next due: the talent never fetched")
    job2.cache["talents"]["Solo Talent"] = {"fetched": time.time(), "links": [], "x": None}
    check(job2._next()[0] == "Solo Talent", "an entry from before 1.22 (no 'graduated' field) is read again first")
    for t in job2.cache["talents"].values():
        t.setdefault("graduated", None)
    check(job2._next() is None, "nothing due within a week")
    job2.cache["talents"]["Main Talent"]["fetched"] = time.time() - 8 * 86400
    check(job2._next()[0] == "Main Talent", "weekly re-check")
    check(job2.activity()["total"] == 2, "activity")
    # broken file
    with open(path, "w", encoding="utf-8") as fh:
        fh.write("{not json")
    job3 = nc.NewChannels(wiki, prof, cache_file=path, follows_fn=lambda: follows)
    check(job3.cache == {"talents": {}, "dismissed": [], "notified": []}, "broken file -> empty cache")
    with open(path, "w", encoding="utf-8") as fh:
        fh.write('{"talents": [], "dismissed": "x"}')
    job4 = nc.NewChannels(wiki, prof, cache_file=path, follows_fn=lambda: follows)
    check(job4.cache["talents"] == {} and job4.cache["dismissed"] == [], "wrong types -> defaults")
    # network error -> raises (the loop turns it into a retry)
    job._wikitext = lambda t: (_ for _ in ()).throw(OSError("down"))
    try:
        job._fetch("Main Talent", [f"youtube:{UC}"])
        check(False, "fetch error propagates")
    except OSError:
        check(True, "fetch error propagates")
finally:
    shutil.rmtree(tmp, ignore_errors=True)

print("\nALL OK" if ok else "\nFAILURES")
sys.exit(0 if ok else 1)

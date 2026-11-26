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
check(nc.normalise(None) is None and nc.normalise("not a url") is None and nc.normalise("https://example.com/foo") is None,
      "junk")

# --- the other streaming platforms: url -> (platform, kind, value)
OTHERS = [
    ("https://kick.com/XQC", ("kick", "account", "xqc")),
    ("https://www.kick.com/xqc/videos", ("kick", "account", "xqc")),
    ("https://kick.com/categories/games", None), ("https://kick.com/", None), ("https://kick.com/video/abc", None),
    ("https://twitcasting.tv/Nishikawa", ("twitcasting", "account", "nishikawa")),
    ("https://twitcasting.tv/c:foo_bar/movie/123", ("twitcasting", "account", "c:foo_bar")),
    ("https://twitcasting.tv/search?word=x", None), ("https://twitcasting.tv/", None),
    ("https://space.bilibili.com/12345/video", ("bilibili", "uid", "12345")),
    ("https://live.bilibili.com/21452505?x=1", ("bilibili", "room", "21452505")),
    ("https://www.bilibili.com/video/BV1xx", None), ("https://space.bilibili.com/abc", None),
    ("https://www.nicovideo.jp/user/1234567", ("niconico", "account", "user/1234567")),
    ("https://ch.nicovideo.jp/Foo-Ch", ("niconico", "account", "ch/foo-ch")),
    ("https://live.nicovideo.jp/watch/lv123456789", None), ("https://www.nicovideo.jp/watch/sm9", None),
    ("https://www.openrec.tv/user/Foo_1", ("openrec", "account", "foo_1")),
    ("https://www.openrec.tv/live/abc", None), ("https://www.openrec.tv/user", None),
    ("https://www.showroom-live.com/r/Some_Room", ("showroom", "account", "Some_Room")),
    ("https://www.showroom-live.com/Other-Room", ("showroom", "account", "Other-Room")),
    ("https://www.showroom-live.com/onlive", None), ("https://www.showroom-live.com/", None),
    ("https://sooplive.co.kr/streamer1", ("soop", "account", "streamer1")),
    ("https://ch.sooplive.co.kr/Streamer1", ("soop", "account", "streamer1")),
    ("https://play.sooplive.co.kr/streamer1/12345", ("soop", "account", "streamer1")),
    ("https://www.afreecatv.com/abc123", ("soop", "account", "abc123")),
    ("https://bj.afreecatv.com/abc123", ("soop", "account", "abc123")),
    ("https://vod.sooplive.co.kr/player/123", None), ("https://www.sooplive.co.kr/directory", None),
]
for u, want in OTHERS:
    check(nc.normalise(u) == want, f"normalise {u} -> {want}")
check(nc.normalise("https://x.com/i/spaces/1") is None, "X spaces are not accounts")
for l in [("kick", "account", "xqc"), ("bilibili", "uid", "1"), ("bilibili", "room", "2"), ("showroom", "account", "Ab_c"),
          ("niconico", "account", "user/5"), ("soop", "account", "abc")]:
    check(nc.key_link(nc.link_key(l)) == l, f"link_key round trip {l}")
check(nc.link_key(("bilibili", "room", "2")) == "bilibili:room:2" and nc.link_key(("kick", "account", "x")) == "kick:x", "keys")
check(nc.account_url("kick", "xqc") == "https://kick.com/xqc"
      and nc.account_url("bilibili", "uid:5") == "https://space.bilibili.com/5"
      and nc.account_url("bilibili", "7") == "https://live.bilibili.com/7"
      and nc.account_url("niconico", "ch/foo") == "https://ch.nicovideo.jp/foo"
      and nc.account_url("soop", "abc") == "https://play.sooplive.co.kr/abc"
      and nc.account_url("nope", "x") == "", "account_url")
for u, want in OTHERS:
    if want:
        check(nc.normalise(nc.account_url(want[0], f"{want[1]}:{want[2]}" if want[0] == "bilibili" else want[2])) == want,
              f"account_url re-parses {want}")
check(nc.parse_links("[https://kick.com/Foo Kick] https://twitcasting.tv/c:bar, [https://live.nicovideo.jp/watch/lv1 x]")
      == [("kick", "account", "foo"), ("twitcasting", "account", "c:bar")], "parse_links finds platform accounts")

# --- parse_links on the real fixtures and made-up snippets
with open(os.path.join(HERE, "fixtures", "wiki_pekora.txt"), encoding="utf-8") as fh:
    pekora = fh.read()
ch = nc.parse_links(_field(pekora, "channel"))
check(ch == [("youtube", "handle", "usadapekora"), ("twitch", "login", "usadapekora_hololive")], f"pekora channel field {ch}")
so = nc.parse_links(_field(pekora, "social_media"))
check(so == [("x", "handle", "usadapekora"), ("x", "handle", "uraakapeko"),
              ("bilibili", "uid", "443305053")], f"pekora social_media {so}")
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
FO = [{"provider": "kick", "id": "XQC", "handle": "xqc", "name": "x"}, {"provider": "bilibili", "id": "room:77", "name": "b"},
      {"provider": "soop", "id": "abc", "name": "s"}, {"provider": "bilibili", "id": "uid:9", "name": "b2"}]
check(nc.matches(("kick", "account", "xqc"), FO) and nc.matches(("soop", "account", "abc"), FO), "platform match by id / handle")
check(nc.matches(("bilibili", "room", "77"), FO) and nc.matches(("bilibili", "uid", "9"), FO), "bilibili match by kind")
check(not nc.matches(("bilibili", "uid", "77"), FO) and not nc.matches(("kick", "account", "abc"), FO), "no cross match")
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
    check(job2._next()[0] == "Solo Talent", "an entry without 'others' is read again too")
    for t in job2.cache["talents"].values():
        t.setdefault("graduated", None)
        t.setdefault("others", True)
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
    # other platforms: stored links become candidates; a follow hides them
    pf = [{"provider": "youtube", "id": UC, "handle": "@Main", "name": "Main Ch"}]
    job5 = nc.NewChannels(Stub({f"youtube:{UC}": {"page": "P"}}), None, cache_file=os.path.join(tmp, "n5.json"),
                          follows_fn=lambda: pf)
    job5._wikitext = lambda t: ("|channel = [https://www.youtube.com/@Main YT]\n|social_media = https://kick.com/MainKick "
                                "https://twitcasting.tv/c:mainc https://space.bilibili.com/55 https://x.com/mx\n")
    e2 = job5._fetch("P", [f"youtube:{UC}"])
    check({"kick:mainkick", "twitcasting:c:mainc", "bilibili:uid:55"} <= set(e2["links"]) and e2["others"]
          and e2["x"] == "mx" and "x:mx" not in e2["links"], f"_fetch keeps platforms {e2['links']}")
    job5._store("P", e2)
    c = {x["key"]: x for x in job5.candidates()}
    check(set(c) == {"kick:mainkick", "twitcasting:c:mainc", "bilibili:uid:55"}, f"platform candidates {sorted(c)}")
    check(c["kick:mainkick"]["provider"] == "kick" and c["kick:mainkick"]["url"] == "https://kick.com/mainkick"
          and c["kick:mainkick"]["handle"] == "mainkick" and c["twitcasting:c:mainc"]["url"] == "https://twitcasting.tv/c:mainc"
          and c["bilibili:uid:55"]["url"] == "https://space.bilibili.com/55" and c["bilibili:uid:55"]["kind"] == "uid",
          "platform candidate fields")
    pf.append({"provider": "kick", "id": "MainKick", "name": "k"})
    check("kick:mainkick" not in {x["key"] for x in job5.candidates()}, "followed platform account is no candidate")
finally:
    shutil.rmtree(tmp, ignore_errors=True)

print("\nALL OK" if ok else "\nFAILURES")
sys.exit(0 if ok else 1)

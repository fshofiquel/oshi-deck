"""Checks the talent page's data (core/sources/talentpage.py, main.py App.talent_page): any linked key resolves
to the same talent; an unlinked / unknown key is its own; profiles merged field by field; history read once,
filtered to the talent's keys, capped, newest first; "last streamed"; graduated; not followed any more.
Stand-in parts only - no real data.

Run:  python tests/test_talentpage.py
"""
import os
import sys
import time

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "app"))
import main  # noqa: E402
from core.sources import talentpage  # noqa: E402

ok = True


def check(cond, msg):
    global ok
    print(("ok   " if cond else "FAIL ") + msg)
    ok &= bool(cond)


groups = {"youtube:UCmain": ["youtube:UCmain", "twitch:111", "youtube:UCvods"]}
check(talentpage.resolve(groups, "twitch:111") == {"main": "youtube:UCmain", "keys": ["youtube:UCmain", "twitch:111", "youtube:UCvods"]},
      "an alias key resolves to the talent (main first)")
check(talentpage.resolve(groups, "youtube:UCmain")["keys"] == groups["youtube:UCmain"], "the main key resolves to itself")
check(talentpage.resolve(groups, "kick:solo") == {"main": "kick:solo", "keys": ["kick:solo"]}, "an unlinked key is its own talent")
check(talentpage.resolve({}, "youtube:X") == {"main": "youtube:X", "keys": ["youtube:X"]}, "no groups at all: still works")

p_main = {"name": "Pekora", "image": None, "birthday": None, "fields": [{"label": "Fan name", "value": "Nousagi"}],
          "hashtags": [{"tag": "#ぺこらいぶ"}], "links": [{"url": "https://x.com/usadapekora"}]}
p_alt = {"name": "Pekora EN?", "image": "https://img/art.png", "birthday": {"month": 1, "day": 12},
         "fields": [{"label": "fan NAME", "value": "dup"}, {"label": "Height", "value": "153 cm"}],
         "hashtags": [{"tag": "#ぺこらいぶ"}, {"tag": "#ぺこらーと"}], "links": [{"url": "https://x.com/usadapekora/"}, {"url": "https://youtube.com/@x"}]}
m, have = talentpage.merge_profiles([("youtube:UCmain", p_main), ("twitch:111", None), ("youtube:UCvods", p_alt)])
check(have == ["youtube:UCmain", "youtube:UCvods"] and m["name"] == "Pekora", "main channel's profile first; who had one")
check(m["image"] == "https://img/art.png" and m["birthday"] == {"month": 1, "day": 12}, "missing facts filled from another channel")
check([f["label"] for f in m["fields"]] == ["Fan name", "Height"], "fields merged without duplicates (by label)")
check(len(m["hashtags"]) == 2 and len(m["links"]) == 2, "hashtags / links merged without duplicates")
check(p_main["fields"] == [{"label": "Fan name", "value": "Nousagi"}], "the inputs aren't changed")
check(talentpage.merge_profiles([("a", None)]) == (None, []), "no profile anywhere: None")

now = 1_800_000_000
entries = [{"channel_key": "twitch:111", "started_at": now - 86400 * 3, "ended_at": now - 86400 * 3 + 7200, "title": "t1"},
           {"channel_key": "youtube:UCmain", "started_at": now - 3600, "ended_at": now - 600, "title": "t2"},
           {"channel_key": "youtube:OTHER", "started_at": now - 100, "ended_at": now - 50, "title": "not hers"},
           {"channel_key": "youtube:UCvods", "started_at": now - 86400 * 200, "ended_at": now - 86400 * 200 + 3600, "title": "old"}]
hist, last = talentpage.history_for(entries, groups["youtube:UCmain"], now)
check([h["title"] for h in hist] == ["t2", "t1"] and all(h["status"] == "ended" for h in hist), "history: the talent's streams, newest first, 60 days")
check(last == now - 600, "last streamed = the latest end")
many = [{"channel_key": "kick:solo", "started_at": now - i * 60, "ended_at": now - i * 60 + 30} for i in range(400)]
check(len(talentpage.history_for(many, ["kick:solo"], now, cap=150)[0]) == 150, "capped at 150")
check(talentpage.history_for(entries, ["nobody"], now) == ([], None), "no streams: empty, no last streamed")


# collab partners from the history's "collab" (who was in each stream)
ents = [{"channel_key": "youtube:UCmain", "collab": [["UCmarine", "Marine", "m.png"], ["UCmain", "self", ""]]},
        {"channel_key": "twitch:111", "collab": [["UCmarine", "Marine", ""], ["UCmiko", "Miko", "k.png"]]},
        {"channel_key": "youtube:OTHER", "collab": [["UCx", "not hers", ""]]},
        {"channel_key": "youtube:UCvods", "collab": "broken"}]
ps = talentpage.collab_partners(ents, groups["youtube:UCmain"], {"UCmain", "111", "UCvods"}, {"UCmarine": "youtube:UCmarine"})
check([(p["name"], p["count"], p["key"]) for p in ps] == [("Marine", 2, "youtube:UCmarine"), ("Miko", 1, None)] and ps[0]["photo"] == "m.png",
      "collab partners: counted, most first, own channels / others' streams left out, followed ones linked")

# the history records who was in a stream (asked before its lock; a failing lookup doesn't lose the stream)
import shutil, tempfile  # noqa: E401,E402
from core.monitoring.history import History  # noqa: E402
tmp = tempfile.mkdtemp(prefix="tp-hist-")
try:
    h = History(path=os.path.join(tmp, "history.json"))
    h.enrich = lambda s: {"collab": [["UCmarine", "Marine", ""]]}
    h.seen_live({"key": "youtube:v1", "video_id": "v1", "provider": "youtube", "channel_key": "youtube:UCmain", "started_at": time.time() - 60})
    e = list(h.entries.values())[0]
    check(e.get("collab") == [["UCmarine", "Marine", ""]], "history keeps who was in the stream")
    h.enrich = lambda s: 1 / 0
    h.seen_live({"key": "youtube:v2", "video_id": "v2", "provider": "youtube", "channel_key": "youtube:UCmain", "started_at": time.time() - 60})
    check(len(h.entries) == 2, "a failing collab lookup doesn't lose the stream")
finally:
    shutil.rmtree(tmp, ignore_errors=True)


# App.talent_page with stand-in parts
class Stub:
    talent_page = main.App.talent_page

    def flagged(self, items):
        return items


class Obj:
    def __init__(self, **kw):
        self.__dict__.update(kw)


calls = {"groups": 0, "range": 0}
app = Stub()
app.talents = Obj(groups=lambda: (calls.__setitem__("groups", calls["groups"] + 1), groups)[1])
app.follows = Obj(all=lambda: [{"provider": "youtube", "id": "UCvods", "name": "VODs"}, {"provider": "twitch", "id": "111", "name": "tw"},
                               {"provider": "youtube", "id": "UCmain", "name": "Main"}, {"provider": "youtube", "id": "UCother"}])
app.profiles = Obj(get=lambda k: {"youtube:UCmain": p_main, "youtube:UCvods": p_alt}.get(k))
app.graduation = Obj(all=lambda: {"youtube:UCvods": "Graduated (2025-01-01)"})
app.newchannels = Obj(x_handles=lambda: {"twitch:111": "usadapekora"},
                      candidates=lambda: [{"from_key": "youtube:UCmain", "provider": "kick", "id": "peko"}, {"from_key": "youtube:UCother"}])
app.history = Obj(range=lambda a, b: (calls.__setitem__("range", calls["range"] + 1), [dict(e, started_at=e["started_at"] - now + time.time(),
                  ended_at=e["ended_at"] - now + time.time()) for e in entries])[1])
r = app.talent_page("twitch:111")
check(r["main"] == "youtube:UCmain" and r["followed"] and [f["id"] for f in r["follows"]] == ["UCmain", "111", "UCvods"],
      "talent_page: resolved from an alias; follows in the talent's order")
check(r["profile"]["birthday"] == {"month": 1, "day": 12} and r["profile_keys"] == ["youtube:UCmain", "youtube:UCvods"], "merged profile")
check(r["graduated"] == "Graduated (2025-01-01)" and r["accounts"]["x"] == "usadapekora" and len(r["accounts"]["found"]) == 1,
      "graduated, X handle, accounts found for this talent only")
check([h["title"] for h in r["history"]] == ["t2", "t1"] and r["last_streamed"] and r["partners"] == [], "history + last streamed (no collabs recorded: no partners)")
check(calls == {"groups": 1, "range": 1}, f"talents and history read once per page ({calls})")
r2 = app.talent_page("youtube:GONE")
check(r2["main"] == "youtube:GONE" and not r2["followed"] and r2["profile"] is None and r2["history"] == [],
      "a key that's not followed any more: an empty page, no crash")

print("ALL OK" if ok else "SOME FAILED")
sys.exit(0 if ok else 1)

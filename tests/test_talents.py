"""Checks the talent list (core/sources/talents.py): which followed channels are the same talent.

Run:  python tests/test_talents.py      (no network; the file lives in a scratch folder)
"""
import json
import os
import shutil
import sys
import tempfile

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "app"))
from core.sources import talents  # noqa: E402

ok = True


def check(cond, msg):
    global ok
    print(("ok   " if cond else "FAIL ") + msg)
    ok &= bool(cond)


MIKO_YT, MIKO_TW = "youtube:UC-hM6YJuNYVAmUWxeIr9FeA", "twitch:557359020"
CHOCO, CHOCO_SUB = "youtube:UC1suqwovbL1kzsoaZgFZLKg", "youtube:UCp3tgHXw_HI0QMk1K8qh3gQ"
AME_YT, AME_TW, AME_BOT = "youtube:UCyl1z3jo3XHR1riLFKG5UAg", "twitch:1", "twitch:2"
SOLO = "twitch:99"
pages = {MIKO_YT: "Sakura Miko", MIKO_TW: "Sakura Miko", CHOCO: "Yuzuki Choco", CHOCO_SUB: "Yuzuki Choco",
         AME_YT: "Watson Amelia", AME_TW: "Watson Amelia", AME_BOT: "Watson Amelia", SOLO: "Someone Else"}
info = {CHOCO: {"name": "Choco Ch. 癒月ちょこ", "added": 5}, CHOCO_SUB: {"name": "Choco subCh. 癒月ちょこ", "added": 1}}
keys = list(pages)

g = talents.build(keys, pages, info=info)
check(set(g) == {MIKO_YT, CHOCO, AME_YT}, f"3 talents, YouTube main channels: {sorted(g)}")
check(g[MIKO_YT] == [MIKO_YT, MIKO_TW], "Miko: YouTube + Twitch, main first")
check(g[CHOCO][0] == CHOCO, "Choco: the main channel wins over the (earlier followed) sub channel")
check(len(g[AME_YT]) == 3, "Amelia: YouTube + 2 Twitch channels")
check(SOLO not in {k for ks in g.values() for k in ks}, "a channel alone on its page isn't a talent group")
check(talents.build(keys, pages, unlinked=[MIKO_TW]).get(MIKO_YT) is None, "unlinked channel is never auto-linked")
g2 = talents.build(keys, pages, links=[[SOLO, MIKO_YT]], unlinked=[SOLO])
check(SOLO in g2[MIKO_YT], "your own link wins (even for a channel on another page)")
check(talents.build(keys + ["twitch:ghost"], {**pages, "twitch:ghost": None}).keys() == g.keys(), "no page: no auto link")
check(talents.build([MIKO_TW], pages) == {}, "only followed channels count")

scratch = tempfile.mkdtemp(prefix="talents-test-")
try:
    path = os.path.join(scratch, "talents.json")

    class VT:
        cache = {k: {"page": p} for k, p in pages.items()}
    follows = [{"provider": k.split(":")[0], "id": k.split(":", 1)[1], "name": (info.get(k) or {}).get("name", k)} for k in keys]
    t = talents.Talents(VT(), lambda: follows, path=path)
    m = t.mapping()
    check(m.get(MIKO_TW) == MIKO_YT and m.get(MIKO_YT) == MIKO_YT, "mapping: Twitch -> its YouTube main channel")
    saved = json.load(open(path, encoding="utf-8"))
    check(saved["talents"].get(MIKO_YT) == [MIKO_YT, MIKO_TW], "the current talents are written to the file (readable)")
    t.unlink(MIKO_TW)
    check(MIKO_TW not in t.mapping(), "Unlink splits it off")
    t2 = talents.Talents(VT(), lambda: follows, path=path)
    check(MIKO_TW not in t2.mapping() and t2.unlinked == [MIKO_TW], "Unlink is remembered after a restart")
    t2.link(MIKO_TW, MIKO_YT)
    check(t2.mapping().get(MIKO_TW) == MIKO_YT and MIKO_TW not in t2.unlinked, "Link puts it back (and clears the unlink)")
    t2.link(SOLO, CHOCO)
    check(t2.mapping().get(SOLO) == CHOCO, "Link with any followed channel")
    check(t2.link(SOLO, "youtube:notfollowed") is False and all("youtube:notfollowed" not in p for p in t2.links),
          "a channel that isn't followed can't be linked")
    # a mis-click link (SOLO <-> GONE), then GONE unfollowed: linking SOLO properly drops the stale pair
    t2.links.append([SOLO, "youtube:gone"])
    t2.link(SOLO, MIKO_YT)
    check([SOLO, "youtube:gone"] not in t2.links and [SOLO, MIKO_YT] in t2.links and [SOLO, CHOCO] in t2.links,
          "linking drops its old links to unfollowed channels (keeps the followed ones)")
    empty =talents.Talents(VT(), lambda: [], path=path)
    before = open(path, encoding="utf-8").read()
    empty._last = {"x": ["a", "b"]}
    check(empty.groups() == {"x": ["a", "b"]} and open(path, encoding="utf-8").read() == before,
          "no follows (not loaded): keeps the last result, file untouched")
    with open(path, "w", encoding="utf-8") as fh:
        fh.write("{broken")
    t3 = talents.Talents(VT(), lambda: follows, path=path)
    check(t3.links == [] and t3.mapping().get(MIKO_TW) == MIKO_YT, "broken file: starts over from the wiki links")
finally:
    shutil.rmtree(scratch, ignore_errors=True)

print("ALL OK" if ok else "SOME FAILED")
sys.exit(0 if ok else 1)

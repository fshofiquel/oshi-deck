"""Checks graduated-talent detection (core/sources/graduation.py).

Run:  python tests/test_graduation.py      (no network; your marks go to a scratch file)
"""
import os
import shutil
import sys
import tempfile

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "app"))
from core.sources import graduation  # noqa: E402

ok = True


def check(cond, msg):
    global ok
    print(("ok   " if cond else "FAIL ") + msg)
    ok &= bool(cond)


class Job:                     # stands in for vtwiki / newchannels / holodex (a .cache dict)
    def __init__(self, cache):
        self.cache = cache


class Talents:
    def __init__(self, groups):
        self.g = groups

    def mapping(self):
        return {k: m for m, ks in self.g.items() for k in ks}


COCO_YT, COCO_TW = "youtube:UCcoco", "twitch:coco"
AQUA = "youtube:UCaqua"
PEKO = "youtube:UCpeko"
follows = [{"provider": k.split(":")[0], "id": k.split(":", 1)[1]} for k in (COCO_YT, COCO_TW, AQUA, PEKO)]
vtwiki = Job({COCO_YT: {"page": "Kiryu Coco"}, COCO_TW: {"page": "Kiryu Coco"}, AQUA: {"page": "Minato Aqua"},
              PEKO: {"page": "Usada Pekora"}})
newch = Job({"talents": {"Kiryu Coco": {"graduated": "2021/07/01"}, "Usada Pekora": {"graduated": None}}})
holodex = Job({"channels": {"UCaqua": {"tracked": True, "inactive": True}, "UCpeko": {"tracked": True, "inactive": False}}})
talents = Talents({COCO_YT: [COCO_YT, COCO_TW]})

scratch = tempfile.mkdtemp(prefix="grad-test-")
try:
    g = graduation.Graduation(lambda: follows, talents, vtwiki, newch, holodex, path=os.path.join(scratch, "graduated.json"))
    from core.sources import newchannels
    check(newchannels.retirement("N/A") is None and newchannels.retirement("TBD") is None and newchannels.retirement("-") is None,
          "retirement: placeholder text isn't a date")
    check(newchannels.retirement("July 1, 2021") == "July 1, 2021", "retirement: a past date counts")
    check(newchannels.retirement("Scheduled 2099/12/31") is None, "retirement: a future date doesn't")
    newch.cache["talents"]["Usada Pekora"]["graduated"] = "2020/01/01"
    check(PEKO not in graduation.Graduation(lambda: follows, talents, vtwiki, newch, holodex, path=os.path.join(scratch, "z.json")).all(),
          "a channel Holodex sees active isn't graduated by the wiki date")
    newch.cache["talents"]["Usada Pekora"]["graduated"] = None
    # a Holodex entry from before the "inactive" field existed must NOT count as "active" (it hid Coco & co.)
    old_hd = Job({"channels": {"UCcoco": {"tracked": True}}})
    gx = graduation.Graduation(lambda: follows, talents, vtwiki, newch, old_hd, path=os.path.join(scratch, "w.json"))
    check(gx.all().get(COCO_YT) == "Graduated (2021/07/01)", "an old Holodex entry (no 'inactive' yet) doesn't hide the wiki date")
    a = g.all()
    check(a.get(COCO_YT) == "Graduated (2021/07/01)", f"wiki retirement date: {a.get(COCO_YT)}")
    check(COCO_TW in a, "the talent's other channel (Twitch) counts too")
    check(a.get(AQUA) == "Inactive on Holodex", "Holodex inactive flag")
    check(PEKO not in a, "an active talent isn't graduated")
    check([f["id"] for f in g.active(follows)] == ["UCpeko"], "active(): only the non-graduated follows are checked")
    g.mark(AQUA, False)
    check(AQUA not in g.all(), "Mark as active wins over Holodex")
    g.mark(PEKO, True)
    check(g.all().get(PEKO) == "Marked as graduated by you", "Mark as graduated")
    g2 = graduation.Graduation(lambda: follows, talents, vtwiki, newch, holodex, path=os.path.join(scratch, "graduated.json"))
    check(AQUA not in g2.all() and PEKO in g2.all(), "your marks are kept after a restart")
    g2.mark(COCO_TW, False)
    check(COCO_YT not in g2.all() and COCO_TW not in g2.all(), "marking one channel of a talent active covers the talent")
    g2.mark(AQUA, None)
    check(AQUA in g2.all(), "back to automatic")
    check(graduation.Graduation(lambda: [], talents, vtwiki, newch, holodex, path=os.path.join(scratch, "x.json")).all() == {},
          "no follows: nothing")
    check(graduation.Graduation(lambda: follows, None, None, None, None, path=os.path.join(scratch, "y.json")).all() == {},
          "no data sources yet: nothing graduated")
finally:
    shutil.rmtree(scratch, ignore_errors=True)

print("ALL OK" if ok else "SOME FAILED")
sys.exit(0 if ok else 1)

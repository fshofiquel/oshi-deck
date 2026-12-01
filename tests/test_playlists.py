"""Checks playlists + liked songs (core/desktop/playlists.py): create / rename / delete / add / remove / reorder,
the liked list, odd input, and that everything survives a restart. Temp folder only.

Run:  python tests/test_playlists.py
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
from core.desktop.playlists import Playlists  # noqa: E402

ok = True


def check(cond, msg):
    global ok
    print(("ok   " if cond else "FAIL ") + msg)
    ok &= bool(cond)


tmp = tempfile.mkdtemp(prefix="playlists-test-")
try:
    path = os.path.join(tmp, "playlists.json")
    p = Playlists(path, clock=lambda: 1234)
    check(p.all() == {"playlists": [], "liked": []}, "empty to start with")
    a = p.save({"name": "  Karaoke  ", "songs": ["v1:10", "v2:20"]})
    check(a["name"] == "Karaoke" and a["songs"] == ["v1:10", "v2:20"] and a["created"] == 1234 and a["id"],
          "create (no id): trimmed name, songs, created, new id")
    b = p.create("", ["v3:5"])
    check(b["name"] == "New playlist" and b["id"] != a["id"], "empty name -> New playlist; ids differ")
    check(p.rename(a["id"], "Sing along")["name"] == "Sing along", "rename")
    check(p.rename("nope", "x") is None, "rename of an unknown playlist: None")
    check(p.save({"id": a["id"], "songs": ["v1:10"]})["name"] == "Sing along", "save with an id but no name keeps the name")
    p.add(a["id"], ["v9:1", "v1:10", "v8:2", 5, None, ""])
    check(p.get(a["id"])["songs"] == ["v1:10", "v9:1", "v8:2"], "add: appends, skips duplicates and non-ids")
    p.remove(a["id"], "v9:1")
    check(p.get(a["id"])["songs"] == ["v1:10", "v8:2"], "remove")
    p.reorder(a["id"], ["v8:2", "zzz:0", "v1:10"])
    check(p.get(a["id"])["songs"] == ["v8:2", "v1:10"], "reorder (unknown ids ignored)")
    p.reorder(a["id"], ["v1:10"])
    check(p.get(a["id"])["songs"] == ["v1:10", "v8:2"], "reorder: songs not listed keep their place after the listed ones")
    check(p.add("nope", ["x:1"]) is None and p.remove("nope", "x:1") is None and p.reorder("nope", []) is None,
          "unknown playlist: None, no crash")

    check(p.set_liked("v1:10", True) == ["v1:10"] and p.set_liked("v2:20", True) == ["v2:20", "v1:10"], "like: newest first")
    check(p.set_liked("v2:20", True) == ["v2:20", "v1:10"], "liking twice changes nothing")
    check(p.set_liked("v1:10", False) == ["v2:20"] and p.set_liked("zzz", False) == ["v2:20"], "unlike")

    p2 = Playlists(path)
    check(p2.all() == p.all() and len(p2.all()["playlists"]) == 2, "everything is there after a restart")
    check(p2.delete(b["id"]) is True and p2.delete(b["id"]) is False, "delete (second time: False)")
    check([x["id"] for x in Playlists(path).all()["playlists"]] == [a["id"]], "the delete was saved")

    # damaged / odd files
    for text in ("not json", "[]", json.dumps({"playlists": [5, {"name": "no id"}, {"id": "k", "name": "ok", "songs": "x"}],
                                               "liked": "bad"})):
        with open(path, "w", encoding="utf-8") as f:
            f.write(text)
        q = Playlists(path).all()
        check(isinstance(q["playlists"], list) and q["liked"] == [], f"odd file {text[:20]!r} -> usable, nothing crashes")
    check(q["playlists"] == [{"id": "k", "name": "ok", "songs": [], "created": 0}], "...only the valid playlist kept, cleaned")
finally:
    shutil.rmtree(tmp, ignore_errors=True)

print("\nALL OK" if ok else "\nFAILED")
sys.exit(0 if ok else 1)

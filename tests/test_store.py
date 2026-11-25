"""Checks the shared building blocks (core/common): JSON files (store.py) and background jobs (job.py).

Run:  python tests/test_store.py      (no network; everything happens in a scratch folder)
"""
import json
import os
import shutil
import sys
import tempfile
import threading
import time

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "app"))
from core.common import job, store  # noqa: E402

ok = True


def check(cond, msg):
    global ok
    print(("ok   " if cond else "FAIL ") + msg)
    ok &= bool(cond)


scratch = tempfile.mkdtemp(prefix="store-test-")
try:
    p = os.path.join(scratch, "a.json")
    check(store.read_json(p, {"x": 1}) == {"x": 1}, "missing file -> default")
    store.write_json(p, {"k": "ü"})
    check(store.read_json(p) == {"k": "ü"} and not os.path.exists(p + ".tmp"), "atomic write, no .tmp left")
    store.write_json(p, [1, 2], compact=True)
    check(open(p, encoding="utf-8").read() == "[1,2]", "compact write")

    bad = os.path.join(scratch, "bad.json")
    with open(bad, "w", encoding="utf-8") as f:
        f.write("{broken")
    check(store.read_json(bad, []) == [] and not [x for x in os.listdir(scratch) if "unreadable" in x],
          "damaged file -> default, no copy unless asked")
    check(store.read_json(bad, [], keep_bad=True) == [] and [x for x in os.listdir(scratch) if x.startswith("bad-unreadable-")],
          "keep_bad=True keeps a copy of the damaged file")
    try:
        store.read_json(bad, strict=True)
        check(False, "strict=True raises Unreadable")
    except store.Unreadable:
        check(True, "strict=True raises Unreadable")

    # JsonFile: throttled saves with a fake clock
    now = [1000.0]
    data = {"n": 0}
    jf = store.JsonFile(os.path.join(scratch, "t.json"), lambda: dict(data), save_every=60, clock=lambda: now[0])
    jf.save_soon()
    check(store.read_json(jf.path) == {"n": 0}, "first save_soon writes")
    data["n"] = 1
    now[0] += 10
    jf.save_soon()
    check(store.read_json(jf.path) == {"n": 0}, "within save_every: not written yet")
    jf.flush()
    check(store.read_json(jf.path) == {"n": 1}, "flush writes the pending change")
    data["n"] = 2
    now[0] += 61
    jf.save_soon()
    check(store.read_json(jf.path) == {"n": 2}, "after save_every: written")

    # BackgroundJob cache layouts
    cf = os.path.join(scratch, "c.json")
    store.write_json(cf, {"channels": {"youtube:A": {"x": 1}}})
    b = job.BackgroundJob(cf)
    check(b.cache == {"youtube:A": {"x": 1}}, "root='channels': entries under the root key")
    b.cache["youtube:B"] = {"y": 2}
    b._save()
    check(store.read_json(cf) == {"channels": {"youtube:A": {"x": 1}, "youtube:B": {"y": 2}}}, "saved under the root key")
    store.write_json(cf, {"channels": {"C": 1}, "videos": "not a dict", "other": 5})
    h = job.BackgroundJob(cf, root=None, default=lambda: {"channels": {}, "videos": {}})
    check(h.cache == {"channels": {"C": 1}, "videos": {}}, "root=None: known keys of the right type only")
    with open(cf, "w", encoding="utf-8") as f:
        f.write("[1, 2")
    check(job.BackgroundJob(cf).cache == {}, "damaged cache file -> empty cache")

    # LookupJob: one real run of the loop (fast waits), then idle
    class J(job.LookupJob):
        name = "test"
        SPACING, IDLE_WAIT, FAIL_WAIT = 0.01, 0.05, 0.01

        def __init__(self, path):
            super().__init__(path)
            self.todo = [("k1", ("a",), "first"), ("k2", ("boom",), "second"), ("k3", ("c",), "third")]
            self.stored, self.failed, self.acts = [], [], []
            self.on_activity = lambda a: self.acts.append(a["action"])

        def _next(self):
            return self.todo.pop(0) if self.todo else None

        def _fetch(self, x):
            if x == "boom":
                raise RuntimeError("network down")
            return {"v": x}

        def _stored(self, key, entry):
            self.stored.append(key)

        def _failed(self, label, error):
            self.failed.append((label, str(error)))

    jp = os.path.join(scratch, "j.json")
    j = J(jp)
    j._start_thread()
    deadline = time.time() + 5
    while time.time() < deadline and (j.todo or len(j.stored) < 2):
        time.sleep(0.01)
    time.sleep(0.05)
    check(j.stored == ["k1", "k3"], f"entries stored in order, failed one skipped: {j.stored}")
    check(j.failed == [("second", "network down")], "a failed lookup reaches _failed")
    check(store.read_json(jp) == {"channels": {"k1": {"v": "a"}, "k3": {"v": "c"}}}, "the cache file has both entries")
    check("Looking up first" in j.acts and j.action == "", "activity reported, cleared afterwards")
    check(j.error == "", "error cleared after the next good lookup")
    j.poke()
    check(any(t.name == "test" for t in threading.enumerate()), "thread runs under the job's name")
finally:
    shutil.rmtree(scratch, ignore_errors=True)

print("ALL OK" if ok else "SOME FAILED")
sys.exit(0 if ok else 1)

"""Checks the watchdog (core/common/watchdog.py): planned waits aren't "stuck", a job that stops ticking is,
the stack dump shows where it's stuck, one report per incident (+ "running again"), old dumps pruned, and a
real LookupJob hanging inside a lookup is caught. Scratch folder only; short limits instead of minutes.

Run:  python tests/test_watchdog.py      (~3 s)
"""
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
from core.common import watchdog  # noqa: E402
from core.common.job import LookupJob  # noqa: E402

ok = True


def check(cond, msg):
    global ok
    print(("ok   " if cond else "FAIL ") + msg)
    ok &= bool(cond)


scratch = tempfile.mkdtemp(prefix="watchdog-test-")
try:
    now = time.time()
    b = watchdog.Beat("Demo", limit=60)
    b.waiting(600)
    check(b.state(now + 500)[0] == "waiting", "a planned 10-minute wait isn't stuck")
    check(b.state(now + 600 + watchdog.WAIT_GRACE + 61)[0] == "stuck", "...but a wait that never ends is")
    b.tick("looking up X")
    check(b.state(now + 30)[0] == "working" and b.state(now + 61)[0] == "stuck", "working, then stuck after its limit")

    # a real thread stuck on a lock (like the 1.24 deadlock)
    lock = threading.Lock()
    lock.acquire()
    beat = watchdog.register("Locked job", limit=0.2)

    def stuck_on_lock():
        beat.tick("waiting for the cache lock")
        with lock:
            pass
    t = threading.Thread(target=stuck_on_lock, name="locked-job", daemon=True)
    t.start()
    time.sleep(0.4)
    logs, logged = os.path.join(scratch, "logs"), []
    wd = watchdog.Watchdog(lambda *a: logged.append(a), logs)
    found = wd.check()
    dumps = [n for n in os.listdir(logs)] if os.path.isdir(logs) else []
    text = open(os.path.join(logs, dumps[0]), encoding="utf-8").read() if dumps else ""
    check(found == ["Locked job"] and len(dumps) == 1, f"stuck job found, one dump file ({found}, {dumps})")
    check("stuck_on_lock" in text and "locked-job" in text and "waiting for the cache lock" in text,
          "the dump shows the stuck thread's stack and what it was doing")
    check(logged and "seems stuck" in logged[-1][2] and dumps[0] in logged[-1][2], "the Log line says so and names the file")
    check(wd.check() == [] and len(os.listdir(logs)) == 1, "the same incident isn't reported twice")
    lock.release()
    t.join(1)
    beat.waiting(60)
    wd.check()
    check("running again" in logged[-1][2], "recovery is noted")
    st = {s["name"]: s for s in watchdog.status()}
    check(st["Locked job"]["state"] == "waiting", "status() for the Health view")

    # old dumps: newest 10 kept, other files left alone
    for i in range(14):
        open(os.path.join(logs, f"hang-2020-01-{i + 1:02d}-000000-x.txt"), "w").write("x")
    open(os.path.join(logs, "log-2026-01-01-000000.txt"), "w").write("keep")
    wd._prune()
    names = os.listdir(logs)
    check(sum(n.startswith("hang-") for n in names) == watchdog.KEEP_DUMPS and "log-2026-01-01-000000.txt" in names,
          "only the newest 10 dumps kept; other logs untouched")

    # a real LookupJob that hangs inside _fetch
    gate = threading.Event()

    class Hangs(LookupJob):
        name = "Hanging lookups"
        WATCHDOG_LIMIT = 0.2
        SPACING = IDLE_WAIT = FAIL_WAIT = 0.05

        def _next(self):
            return ("k", (), "Something")

        def _fetch(self):
            gate.wait(5)
            return {}
    j = Hangs(os.path.join(scratch, "cache.json"))
    j._start_thread()
    time.sleep(0.5)
    st = {s["name"]: s for s in watchdog.status()}
    check(st["Hanging lookups"]["state"] == "stuck" and "Looking up Something" in st["Hanging lookups"]["doing"],
          "a LookupJob stuck inside a lookup is caught, with what it was looking up")
    gate.set()
    time.sleep(0.3)
    check({s["name"]: s for s in watchdog.status()}["Hanging lookups"]["state"] != "stuck", "and it's fine again once the lookup returns")
    off = Hangs(os.path.join(scratch, "cache2.json"))
    check(off.beat is None, "a job that was never started has no heartbeat (can't look stuck)")
finally:
    shutil.rmtree(scratch, ignore_errors=True)

print("ALL OK" if ok else "SOME FAILED")
sys.exit(0 if ok else 1)

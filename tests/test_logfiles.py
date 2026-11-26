"""Checks the log saved on close (core/desktop/logfiles.py) and the 1.25.2 deadlock fix (Holodex asked the
monitor for streams while holding its lock; graduation then waited for that same lock forever).

Run:  python tests/test_logfiles.py      (scratch folders only; no network)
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
from core.desktop import logfiles  # noqa: E402
from core.sources import graduation, holodex  # noqa: E402

ok = True


def check(cond, msg):
    global ok
    print(("ok   " if cond else "FAIL ") + msg)
    ok &= bool(cond)


scratch = tempfile.mkdtemp(prefix="logfiles-test-")
try:
    logs = os.path.join(scratch, "logs")
    now = time.time()
    p = logfiles.save([{"t": now, "source": "monitor", "level": "info", "line": "Checked 3 channels"}], logs, now)
    check(p and "Checked 3 channels" in open(p, encoding="utf-8").read(), "log written on close")
    check(logfiles.save([], logs) is None, "an empty log writes nothing")
    # 35 older logs + someone else's file: newest 30 kept, nothing older than 14 days, other files untouched
    for i in range(35):
        t = now - 3600 * (i + 1)
        q = os.path.join(logs, time.strftime("log-%Y-%m-%d-%H%M%S.txt", time.localtime(t)))
        open(q, "w").write("x")
        os.utime(q, (t, t))
    old = os.path.join(logs, "log-2020-01-01-000000.txt")
    open(old, "w").write("x")
    os.utime(old, (now - 40 * 86400,) * 2)
    mine = os.path.join(logs, "my-notes.txt")
    open(mine, "w").write("keep")
    logfiles.prune(logs, now)
    left = [n for n in os.listdir(logs) if logfiles.NAME_RE.match(n)]
    check(len(left) == logfiles.KEEP and os.path.basename(p) in left, f"newest {logfiles.KEEP} kept ({len(left)})")
    check(not os.path.exists(old) and os.path.exists(mine), "old ones gone, other files untouched")

    # the deadlock: Holodex must not hold its lock while asking for follows / live streams
    real = holodex.CACHE_FILE
    holodex.CACHE_FILE = os.path.join(scratch, "holodex.json")
    try:
        h = holodex.Holodex({}, lambda *a: None, None)
    finally:
        holodex.CACHE_FILE = real
    seen = []

    def probe():
        got = h._lock.acquire(timeout=1)          # graduation reads Holodex's cache under this lock
        if got:
            h._lock.release()
        seen.append(got)
        return []
    h._follows_fn, h._live_fn = probe, probe
    t = threading.Thread(target=lambda: h._channel_step(), daemon=True)
    t.start()
    t.join(5)
    check(not t.is_alive() and seen and all(seen), "Holodex asks for follows / live streams without holding its lock")

    # what's still to look up (the counter and the loop use the same rule)
    nl = holodex.Holodex._needs_lookup
    check(nl(None, now) and nl({"tracked": True, "fetched": now}, now), "never looked up / from before 1.22: due")
    check(not nl({"tracked": True, "inactive": False, "fetched": now}, now), "up to date: not due")
    check(not nl({"tracked": True, "fetched": now, "ok": False}, now)
          and nl({"tracked": True, "fetched": now - holodex.RETRY_AFTER - 1, "ok": False}, now),
          "a failed lookup waits a few hours, even one from before 1.22")
    # a lookup that raises (network) isn't retried every few seconds
    h._follows_fn = lambda: [{"provider": "youtube", "id": "UCx", "name": "X"}]
    h._live_fn = lambda: [{"provider": "youtube", "channel_id": "UCx"}]

    def boom(*a, **k):
        raise OSError("network down")
    h._get = boom
    try:
        h._channel_step()
    except OSError:
        pass
    e = h.cache["channels"].get("UCx") or {}
    check(e.get("ok") is False and not nl(e, time.time()), "network error: that channel waits, not retried at once")

    # graduation never waits long for another job's lock
    class Busy:
        def __init__(self):
            self._lock = threading.Lock()
            self.cache = {"a": 1}
    b = Busy()
    b._lock.acquire()
    t0 = time.time()
    r = graduation.Graduation._copy(b) if hasattr(graduation, "Graduation") else None
    check(r == {} and time.time() - t0 < 3, "a held lock: graduation gives up after 2 s instead of hanging")
    b._lock.release()
finally:
    shutil.rmtree(scratch, ignore_errors=True)

print("ALL OK" if ok else "SOME FAILED")
sys.exit(0 if ok else 1)

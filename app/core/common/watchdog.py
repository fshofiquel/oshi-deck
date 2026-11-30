"""Watchdog: notices a background job that stopped making progress and records where it's stuck.

Each job keeps a Beat: tick() when it moves on (picks the next lookup, starts a fetch...), waiting(s) before
it sleeps on purpose. A job counts as stuck when it isn't in a planned wait and hasn't ticked for longer
than its limit - e.g. hanging on a lock (the 1.24 deadlock) or inside a call that never returns.

On a stuck job: one stack dump of all threads to data/logs/hang-<time>-<job>.txt (newest 10 kept) and a
Log line; once it moves again, a "running again" line. The checker only reads plain numbers - it never
takes a job's lock or waits for the window, so it can't get stuck itself.
"""
import os
import re
import sys
import threading
import time
import traceback

WAIT_GRACE = 90                  # a planned wait may overrun this much (the fixed pause after a lookup...)
CHECK_EVERY = 30
KEEP_DUMPS = 10

_beats = {}
_beats_lock = threading.Lock()   # only guards the registry dict (never held while a job works)


class Beat:
    def __init__(self, name, limit):
        self.name, self.limit = name, float(limit)
        self.at = time.time()
        self.wait_until = 0.0
        self.doing = ""

    def tick(self, doing=""):
        self.at, self.wait_until, self.doing = time.time(), 0.0, doing

    def waiting(self, seconds):
        now = time.time()
        self.at, self.doing = now, ""
        self.wait_until = now + (float(seconds) if seconds is not None else 10 ** 9)

    def state(self, now=None):
        """-> ("waiting" | "working" | "stuck", seconds since the last progress)"""
        now = now or time.time()
        if self.wait_until and now <= self.wait_until + WAIT_GRACE:
            return "waiting", now - self.at
        since = now - max(self.at, self.wait_until)
        return ("stuck" if since > self.limit else "working"), since


def register(name, limit=600):
    """The Beat of a job (one per name; a new job of the same name replaces the old one)."""
    b = Beat(name, limit)
    with _beats_lock:
        _beats[name] = b
    return b


def beats():
    with _beats_lock:
        return list(_beats.values())


def stack_dump():
    """Every thread's current stack, as text (works in the frozen exe too)."""
    names = {t.ident: t.name for t in threading.enumerate()}
    out = []
    for ident, frame in sys._current_frames().items():
        out.append(f"--- thread {names.get(ident, '?')} ({ident})")
        out.append("".join(traceback.format_stack(frame)).rstrip())
    return "\n".join(out)


def status(now=None):
    """[{name, state, since, doing}] for the Health view."""
    now = now or time.time()
    out = []
    for b in beats():
        st, since = b.state(now)
        out.append({"name": b.name, "state": st, "since": int(since), "doing": b.doing})
    return sorted(out, key=lambda x: (x["state"] != "stuck", x["name"].lower()))


class Watchdog:
    def __init__(self, log, logs_dir):
        self.log, self.logs_dir = log, logs_dir
        self._reported = set()

    def start(self):
        threading.Thread(target=self._run, name="watchdog", daemon=True).start()

    def _run(self):
        while True:
            time.sleep(CHECK_EVERY)
            try:
                self.check()
            except Exception:
                pass

    def check(self, now=None):
        """One look at every job -> the names that were newly found stuck (each gets a dump file)."""
        now = now or time.time()
        found = []
        for b in beats():
            st, since = b.state(now)
            if st == "stuck" and b.name not in self._reported:
                self._reported.add(b.name)
                path = self._dump(b, since, now)
                found.append(b.name)
                where = f" - details saved to {path}" if path else ""
                self.log("app", "warning", f"{b.name} seems stuck: no progress for {int(since // 60)} min"
                                           f"{' (' + b.doing + ')' if b.doing else ''}{where}")
            elif st != "stuck" and b.name in self._reported:
                self._reported.discard(b.name)
                self.log("app", "info", f"{b.name} is running again")
        return found

    def _dump(self, beat, since, now):
        try:
            os.makedirs(self.logs_dir, exist_ok=True)
            safe = re.sub(r"[^A-Za-z0-9]+", "-", beat.name).strip("-").lower() or "job"
            path = os.path.join(self.logs_dir, time.strftime("hang-%Y-%m-%d-%H%M%S", time.localtime(now)) + f"-{safe}.txt")
            jobs = "\n".join(f"  {s['name']}: {s['state']} for {s['since']} s{' - ' + s['doing'] if s['doing'] else ''}" for s in status(now))
            with open(path, "w", encoding="utf-8") as f:
                f.write(f"{beat.name} made no progress for {int(since)} s (limit {int(beat.limit)} s)"
                        f"{' while: ' + beat.doing if beat.doing else ''}\n\nAll jobs:\n{jobs}\n\nThreads:\n{stack_dump()}\n")
            self._prune()
            return path
        except OSError:
            return ""

    def _prune(self):
        try:
            dumps = sorted((n for n in os.listdir(self.logs_dir) if n.startswith("hang-") and n.endswith(".txt")), reverse=True)
        except OSError:
            return
        for n in dumps[KEEP_DUMPS:]:
            try:
                os.remove(os.path.join(self.logs_dir, n))
            except OSError:
                pass

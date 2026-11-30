"""Checks the window events (main.py App.emit): never blocks the caller, survives a window that drops a
script (pywebview's evaluate_js then never returns), keeps only the newest progress/state updates.

Run:  python tests/test_emit.py      (a fake window; nothing real is opened or written)
"""
import collections
import os
import sys
import threading
import time

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "app"))
import main  # noqa: E402

ok = True


def check(cond, msg):
    global ok
    print(("ok   " if cond else "FAIL ") + msg)
    ok &= bool(cond)


class Window:
    def __init__(self):
        self.got, self.hang_first, self.release = [], True, threading.Event()

    def evaluate_js(self, js):
        if self.hang_first:
            self.hang_first = False
            self.release.wait()          # "dropped by WebView2": doesn't return
            return
        self.got.append(js)


class Stub:
    _EV_LATEST = main.App._EV_LATEST
    EV_TIMEOUT = 0.5
    emit = main.App.emit
    _deliver_events = main.App._deliver_events

    def __init__(self):
        self.window, self.ready, self.quitting = Window(), True, False
        self._evq, self._evq_cv, self._ev_thread, self._ev_stuck = collections.deque(), threading.Condition(), None, 0
        self.logbuf = []


a = Stub()
t = time.time()
a.emit("log", {"line": "first"})                 # this one hangs in the window
for i in range(50):
    a.emit("monitor-progress", {"i": i})
a.emit("monitor", {"streams": []})
a.emit("log", {"line": "after"})
check(time.time() - t < 0.2, "emit never waits for the window")
deadline = time.time() + 5
while time.time() < deadline and not any('"after"' in j for j in a.window.got):
    time.sleep(0.05)
got = a.window.got
check(any('"after"' in j for j in got), "a dropped script doesn't stop later events")
prog = [j for j in got if "monitor-progress" in j]
check(len(prog) == 1 and '"i": 49' in prog[0], f"only the newest progress update is sent ({len(prog)})")
check(any('"monitor"' in j for j in got), "the state update arrives")
check(a._ev_stuck == 1 and a.logbuf and "skipped" in a.logbuf[0]["line"], "the dropped one is logged once")
a.ready = False
a.emit("log", {"line": "closed"})
check(not a._evq, "nothing queued before the window is ready")
a.quitting = True
a.window.release.set()

# a dropped update that finishes late must not mark the NEXT update as delivered (audit A3)
class SlowWindow:
    def __init__(self):
        self.n, self.gate2 = 0, threading.Event()

    def evaluate_js(self, js):
        self.n += 1
        if self.n == 1:
            time.sleep(0.8)          # longer than EV_TIMEOUT (0.5): given up on, then it returns
        elif self.n == 2:
            self.gate2.wait(3)       # this one really hangs


b2 = Stub()
b2.window = SlowWindow()
b2.emit("log", {"line": "1"})
b2.emit("log", {"line": "2"})
deadline = time.time() + 3
while time.time() < deadline and b2._ev_stuck < 2:
    time.sleep(0.05)
check(b2._ev_stuck == 2, f"a late finisher doesn't count as the next update's delivery ({b2._ev_stuck} stuck)")
b2.quitting = True
b2.window.gate2.set()

print("ALL OK" if ok else "SOME FAILED")
sys.exit(0 if ok else 1)

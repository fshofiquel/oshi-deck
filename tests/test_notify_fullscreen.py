"""Checks notifications vs full screen (core/desktop/system.py notify): held while something is full screen
and shown after (several as one summary), dropped with "skip", shown with "show". Nothing real is shown:
the toast and the full-screen check are stubbed; the waiting loop's sleep is shortened.

Run:  python tests/test_notify_fullscreen.py
"""
import os
import sys
import time

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "app"))
from core.desktop import system  # noqa: E402

ok = True


def check(cond, msg):
    global ok
    print(("ok   " if cond else "FAIL ") + msg)
    ok &= bool(cond)


shown, state = [], {"fs": False, "mode": "hold"}
system._show = lambda title, msg, icon=None, launch=None, priority=0: shown.append(title)
system.fullscreen_busy = lambda: state["fs"]
system._fullscreen_mode = lambda: state["mode"]
real_sleep = time.sleep
system.time.sleep = lambda s: real_sleep(0.05)       # the release loop checks every "5 s"


def wait(cond, t=3):
    end = time.time() + t
    while time.time() < end and not cond():
        real_sleep(0.02)
    return cond()


system.notify("A is live", "x")
check(shown == ["A is live"], "not full screen: shown right away")

shown.clear()
state["fs"] = True
system.notify("B is live", "x")
system.notify("C is live", "x")
real_sleep(0.3)
check(shown == [], "full screen: held")
state["fs"] = False
check(wait(lambda: len(shown) == 1) and "2 notifications" in shown[0], f"after full screen: one summary ({shown})")

shown.clear()
state["fs"] = True
system.notify("D is live", "x")
state["fs"] = False
check(wait(lambda: shown == ["D is live"]), "one held: shown as it was")

shown.clear()
state.update(fs=True, mode="skip")
system.notify("E is live", "x")
state["fs"] = False
real_sleep(0.3)
check(shown == [], "skip: dropped")

state.update(fs=True, mode="show")
system.notify("F is live", "x")
check(shown == ["F is live"], "show anyway: shown in full screen")

print("ALL OK" if ok else "SOME FAILED")
system.time.sleep = real_sleep
sys.exit(0 if ok else 1)

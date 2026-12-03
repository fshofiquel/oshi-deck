"""Checks core/desktop/taskbar.py with FAKES: no COM object, no subclassed window, no icons drawn.
Button specs per state, WM_COMMAND parsing, icon shapes, add-once / update-on-change, "TaskbarButtonCreated" re-adds,
clicks go to a thread (the window procedure never waits), COM failures logged once and never raised.

Run:  python tests/test_taskbar.py      (~1 s)
"""
import os
import sys
import threading

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "app"))
from core.desktop import taskbar as tb  # noqa: E402

ok = True


def check(cond, msg):
    global ok
    print(("ok   " if cond else "FAIL ") + msg)
    ok &= bool(cond)


# ---- pure helpers
hidden = tb.button_specs(None)
check(len(hidden) == 3 and all(f == tb.THBF_HIDDEN for *_, f in hidden), "nothing plays: all three hidden")
vod = tb.button_specs({"sid": "a", "paused": False, "vod": True})
check([(b, k, f) for b, k, _t, f in vod] == [(tb.BTN_BACK, "back", 0), (tb.BTN_PLAY, "pause", 0), (tb.BTN_FORWARD, "forward", 0)],
      f"VOD playing: back / pause / forward enabled: {vod}")
paused = tb.button_specs({"sid": "a", "paused": True, "vod": True})
check(paused[1][1:3] == ("play", "Play"), "paused: the middle button shows Play")
live = tb.button_specs({"sid": "a", "paused": False, "vod": False})
check(live[0][3] == tb.THBF_DISABLED and live[2][3] == tb.THBF_DISABLED and live[1][3] == 0, "live: back / forward disabled")
check(tb.command_action((tb.THBN_CLICKED << 16) | tb.BTN_PLAY) == "playpause", "THBN_CLICKED + play id -> playpause")
check(tb.command_action((tb.THBN_CLICKED << 16) | tb.BTN_BACK) == "back"
      and tb.command_action((tb.THBN_CLICKED << 16) | tb.BTN_FORWARD) == "forward", "back / forward ids")
check(tb.command_action(tb.BTN_PLAY) is None, "a menu / accelerator WM_COMMAND (HIWORD 0/1) isn't ours")
check(tb.command_action((tb.THBN_CLICKED << 16) | 0x1234) is None and tb.command_action("x") is None, "unknown id / garbage -> None")
for kind in ("play", "pause", "back", "forward"):
    polys = tb.icon_polygons(kind, 20)
    check(polys and all(0 <= x <= 20 and 0 <= y <= 20 for poly in polys for x, y in poly), f"icon '{kind}' fits its square")
check(tb.icon_polygons("nope", 16) == [], "unknown icon -> no shape")
check(tb.ctypes.sizeof(tb.THUMBBUTTON) == (552 if tb.ctypes.sizeof(tb.ctypes.c_void_p) == 8 else 540), "THUMBBUTTON has the SDK's size")


# ---- the Taskbar class with a fake COM object / comctl32
class FakeCom:
    def __init__(self):
        self.calls, self.add_hr, self.raise_on = [], 0, None

    def add(self, hwnd, buttons):
        if self.raise_on == "add":
            raise OSError("no COM")
        self.calls.append(("add", hwnd, buttons))
        return self.add_hr

    def update(self, hwnd, buttons):
        self.calls.append(("update", hwnd, buttons))
        return 0


class FakeComctl:
    def __init__(self):
        self.subclassed, self.passed = [], []

    def SetWindowSubclass(self, hwnd, proc, uid, ref):
        self.subclassed.append(uid)
        return 1

    def DefSubclassProc(self, hwnd, msg, wp, lp):
        self.passed.append(msg)
        return 7


logs, actions, fired = [], [], threading.Event()
com, cc = FakeCom(), FakeComctl()
com.add_hr = 0x80004005                       # E_FAIL: the taskbar button doesn't exist yet
t = tb.Taskbar(1234, lambda a: (actions.append((a, threading.current_thread().name)), fired.set()),
               lambda *a: logs.append(a), invoke=lambda fn: fn(), com=com, make_icon=lambda k: {"play": 1, "pause": 2,
               "back": 3, "forward": 4}[k], comctl=cc)
check(t.install() is True and cc.subclassed == [tb.SUBCLASS_ID], "install: the window is subclassed with our own id")
check(com.calls and com.calls[0][0] == "add" and not t._added and not logs, "an early add that fails (no button yet): quiet, not added")
com.add_hr = 0
com.calls.clear()
t._wndproc(1234, t._created_msg, 0, 0, 0, 0)
check(t._added and com.calls[0][0] == "add" and [b[3] for b in com.calls[0][2]] == [tb.THBF_HIDDEN] * 3,
      f"TaskbarButtonCreated -> buttons added (hidden: nothing plays): {com.calls}")
check(cc.passed == [t._created_msg], "...and the message still goes on to the original procedure")
com.calls.clear()
t.update({"sid": "a", "paused": False, "vod": True})
check(com.calls and com.calls[0][0] == "update" and [b[1] for b in com.calls[0][2]] == [3, 2, 4], f"playing -> update (back, pause, forward icons): {com.calls}")
com.calls.clear()
t.update({"sid": "a", "paused": False, "vod": True})
check(com.calls == [], "same state again: no COM call")
t.update({"sid": "a", "paused": True, "vod": True})
check(com.calls and com.calls[-1][2][1][1] == 1 and com.calls[-1][2][1][2] == "Play", "paused -> the play icon + tooltip")
cc.passed.clear()
r = t._wndproc(1234, tb.WM_COMMAND, (tb.THBN_CLICKED << 16) | tb.BTN_PLAY, 0, 0, 0)
check(r == 0 and fired.wait(2) and actions[0][0] == "playpause" and actions[0][1] == "taskbar-click" and not cc.passed,
      f"a click -> on_action on its own thread, handled (not passed on): {actions}")
r = t._wndproc(1234, tb.WM_COMMAND, 5, 0, 0, 0)
check(r == 7 and cc.passed == [tb.WM_COMMAND], "another WM_COMMAND goes on to the original procedure")
r = t._wndproc(1234, 0x000F, 0, 0, 0, 0)
check(r == 7, "other messages go on too")
# explorer restarted: added again with the current state
com.calls.clear()
t._wndproc(1234, t._created_msg, 0, 0, 0, 0)
check(com.calls and com.calls[0][0] == "add" and com.calls[0][2][1][2] == "Play", "a new taskbar button -> added again with the current state")

# failures: logged once, never raised
logs.clear()
com2 = FakeCom()
com2.raise_on = "add"
t2 = tb.Taskbar(1, lambda a: None, lambda *a: logs.append(a), com=com2, make_icon=lambda k: 0, comctl=FakeComctl())
t2.install()
t2.update({"sid": "a", "paused": False, "vod": True})
t2.update({"sid": "a", "paused": True, "vod": True})
check(len(logs) == 1 and "unavailable" in logs[0][2], f"COM failing: one log line, no exception: {logs}")
logs.clear()
t3 = tb.Taskbar(1, lambda a: 1 / 0, lambda *a: logs.append(a), com=FakeCom(), make_icon=lambda k: 0, comctl=FakeComctl())
t3._fire("playpause")
check(len(logs) == 1, "an action that raises is logged, not raised")


class BadComctl(FakeComctl):
    def SetWindowSubclass(self, *a):
        raise OSError("nope")


logs.clear()
t4 = tb.Taskbar(1, lambda a: None, lambda *a: logs.append(a), com=FakeCom(), make_icon=lambda k: 0, comctl=BadComctl())
check(t4.install() is False and len(logs) == 1, "subclassing fails -> install False + one log line")
t5 = tb.Taskbar(1, lambda a: None, None, com=FakeCom(), make_icon=lambda k: 1 / 0, comctl=FakeComctl())
t5.install()
check(t5._added and t5._icons["back"] == 0, "an icon that can't be made -> no icon, the buttons still work")

print("ALL OK" if ok else "SOME FAILED")
sys.exit(0 if ok else 1)

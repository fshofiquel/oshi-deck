"""Checks oshi tiers (core/desktop/oshi.py) and what they change: the store (set / remove / clamp / kept after a
restart), notifications - 2+ stars come through the provider switches (main.py _notifiable), 3 stars aren't
held in full screen and stay on screen (core/desktop/system.py). Scratch files; toasts and full screen stubbed.

Run:  python tests/test_oshi.py
"""
import os
import shutil
import sys
import tempfile

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "app"))
import main  # noqa: E402
from core.desktop import oshi as oshimod, system  # noqa: E402

ok = True


def check(cond, msg):
    global ok
    print(("ok   " if cond else "FAIL ") + msg)
    ok &= bool(cond)


scratch = tempfile.mkdtemp(prefix="oshi-test-")
try:
    path = os.path.join(scratch, "oshi.json")
    o = oshimod.Oshi(path)
    check(o.all() == {} and o.tier("youtube:A") == 0, "starts empty")
    o.set("youtube:A", 3); o.set("youtube:B", 1); o.set("youtube:C", 9)
    check(o.all() == {"youtube:A": 3, "youtube:B": 1, "youtube:C": 3}, "set, clamped to 1-3")
    o.set("youtube:B", 0)
    check(oshimod.Oshi(path).all() == {"youtube:A": 3, "youtube:C": 3}, "removed with 0; kept after a restart")

    # _notifiable: 2+ stars come through "notify about YouTube" being off
    class Stub:
        _notifiable = main.App._notifiable
        oshi_tier = main.App.oshi_tier
        _main_key = main.App._main_key
    app = Stub()
    app.settings = {"notify_youtube": False, "notify_twitch": True}
    app.monitor = type("M", (), {"blocked_keys": lambda self: set()})()
    app.talents = type("T", (), {"mapping": lambda self: {"youtube:Avods": "youtube:A"}})()
    app.oshi = oshimod.Oshi(path)
    app.oshi.set("youtube:A", 2)
    streams = [{"provider": "youtube", "channel_key": "youtube:A"}, {"provider": "youtube", "channel_key": "youtube:Avods"},
               {"provider": "youtube", "channel_key": "youtube:Z"}, {"provider": "twitch", "channel_key": "twitch:Q"}]
    keys = [s["channel_key"] for s in app._notifiable(streams)]
    check(keys == ["youtube:A", "youtube:Avods", "twitch:Q"], f"2-star oshi (and their other channels) come through the YouTube switch ({keys})")

    # system.notify(priority): 3 isn't held in full screen; 2 is
    shown = []
    system._show = lambda title, msg, icon=None, launch=None, priority=0: shown.append((title, priority))
    system.fullscreen_busy = lambda: True
    system._fullscreen_mode = lambda: "hold"
    system.notify("Oshi live", "x", priority=3)
    system.notify("2-star live", "x", priority=2)
    check(shown == [("Oshi live", 3)] and len(system._held) == 1 and system._held[0][4] == 2,
          "3 stars break through the full-screen hold; 2 stars wait (and keep their tier)")
finally:
    shutil.rmtree(scratch, ignore_errors=True)

print("ALL OK" if ok else "SOME FAILED")
sys.exit(0 if ok else 1)

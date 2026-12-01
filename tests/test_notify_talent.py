"""Checks one notification per talent (shell/notify.py _by_talent): a talent going live on YouTube + Twitch at
once (or on two linked channels) gives ONE notification naming both platforms; different talents together
still get the combined "N channels went live" one. Nothing real is shown or saved: the toast, the avatar cache
and the notified list are stubbed (no data/ files are touched).

Run:  python tests/test_notify_talent.py
"""
import os
import sys

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "app"))
from core.desktop import system  # noqa: E402
from shell.notify import NotifyMixin  # noqa: E402

ok = True


def check(cond, msg):
    global ok
    print(("ok   " if cond else "FAIL ") + msg)
    ok &= bool(cond)


shown = []
system.notify = lambda title, msg, icon=None, launch=None, priority=0: shown.append((title, launch))
system.cache_avatar = lambda url, key: None


class Obj:
    def __init__(self, **kw):
        self.__dict__.update(kw)


class FakeApp(NotifyMixin):
    def __init__(self, mapping):
        self.settings = Obj(get=lambda k: {"notify": True, "notify_youtube": True, "notify_twitch": True,
                                           "notify_upcoming": True, "notify_soon_minutes": 10}.get(k))
        self.monitor = Obj(blocked_keys=lambda: set())
        self.oshi = Obj(tier=lambda k: 0)
        self.talents = Obj(mapping=lambda: mapping)
        self.holodex = Obj(tags=lambda: {})
        self._notified = {}
        self.emitted = []

    def _mark_notified(self, keys):          # in memory only - never data/notified.json
        for k in keys:
            self._notified[k] = 1

    def emit(self, name, data):
        self.emitted.append((name, data))

    def log(self, *a):
        pass


def st(key, ck, provider, channel, status="live", **kw):
    return dict(key=key, channel_key=ck, provider=provider, channel=channel, status=status, title="t", **kw)


MAP = {"twitch:111": "youtube:UCkanata", "youtube:UCkanata2": "youtube:UCkanata"}

# a simulcast: YouTube + Twitch of the same talent -> one notification naming both, launching the YouTube one
a = FakeApp(MAP)
a._on_went_live([st("tw1", "twitch:111", "twitch", "amanekanata_hololive"), st("yt1", "youtube:UCkanata", "youtube", "Kanata")])
check(len(shown) == 1, f"simulcast: one notification ({shown})")
check(shown and shown[0][0] == "Kanata is live on YouTube and Twitch", f"simulcast: names both platforms ({shown[:1]})")
check(shown and shown[0][1].endswith("/launch/yt1"), "simulcast: opens the YouTube stream")
check(sorted(d["key"] for _, d in a.emitted) == ["tw1", "yt1"] and all("_also" not in d for _, d in a.emitted),
      "simulcast: the window hears about both streams (clean copies)")
check({"live:tw1", "live:yt1"} <= set(a._notified), "simulcast: both marked as notified")

# two YouTube channels of the same talent -> one, no platform suffix
shown.clear()
FakeApp(MAP)._on_went_live([st("y1", "youtube:UCkanata", "youtube", "Kanata"), st("y2", "youtube:UCkanata2", "youtube", "Kanata Sub")])
check(shown == [("Kanata is live", shown[0][1])] if shown else False, f"two linked YouTube channels: one plain notification ({shown})")

# two different talents + one of them simulcasting -> the group notification counts talents (2), not streams (3)
shown.clear()
FakeApp(MAP)._on_went_live([st("tw1", "twitch:111", "twitch", "amanekanata_hololive"), st("yt1", "youtube:UCkanata", "youtube", "Kanata"),
                           st("yt9", "youtube:UCother", "youtube", "Other")])
check(len(shown) == 1 and shown[0][0] == "2 channels went live", f"two talents: one group notification for 2 ({shown})")

# an unlinked Twitch-only channel still says where it is
shown.clear()
FakeApp({})._on_went_live([st("tw5", "twitch:555", "twitch", "solo")])
check(shown and shown[0][0] == "solo is live on Twitch", f"unlinked Twitch: '... on Twitch' ({shown})")

# not a simulcast: two streams on the same platform of one talent stay two (the group notification)
shown.clear()
FakeApp(MAP)._on_went_live([st("y1", "youtube:UCkanata", "youtube", "Kanata"), st("y3", "youtube:UCkanata", "youtube", "Kanata")])
check(len(shown) == 1 and shown[0][0] == "2 channels went live", f"two streams on the SAME channel: not merged ({shown})")

# a karaoke on Twitch + a plain YouTube stream of the same talent: the karaoke keeps its own notification
shown.clear()
k = FakeApp(MAP)
k._karaoke = lambda s: {"karaoke": s["key"] == "twk", "events": [], "unarchived": False}
k._on_went_live([st("ytp", "youtube:UCkanata", "youtube", "Kanata"), st("twk", "twitch:111", "twitch", "amanekanata_hololive")])
check(len(shown) == 2 and any(t.startswith("Karaoke") for t, _ in shown), f"karaoke isn't folded under a plain stream ({shown})")

# starting soon: same talent upcoming on both -> one "about to go live" notification
import time  # noqa: E402
shown.clear()
soon = time.time() + 300
FakeApp(MAP)._soon_tick([st("u1", "youtube:UCkanata", "youtube", "Kanata", status="upcoming", scheduled_at=soon),
                         st("u2", "twitch:111", "twitch", "amanekanata_hololive", status="upcoming", scheduled_at=soon)])
check(len(shown) == 1 and shown[0][0].startswith("Kanata is about to go live on YouTube and Twitch"), f"upcoming simulcast: one ({shown})")

print("ALL OK" if ok else "SOME FAILED")
sys.exit(0 if ok else 1)

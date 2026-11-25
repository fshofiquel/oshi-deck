"""Checks the stream history (core/monitoring/history.py) and the monitor's calendar parts (core/monitoring/monitor.py:
the far-ahead schedule, calendar_streams(), the history hooks).

Run:  python tests/test_history.py      (no network, no threads, simulated clock; never touches
data/history.json - the file path is pointed at a scratch folder before anything is created)
"""
import json
import os
import shutil
import sys
import tempfile
import types

sys.stdout.reconfigure(encoding="utf-8")
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "app"))
from core.monitoring import history, monitor  # noqa: E402
from core.sources import twitch, ytcheck  # noqa: E402

REAL = os.path.abspath(history.HISTORY_FILE)
SCRATCH = tempfile.mkdtemp(prefix="history-test-")
history.HISTORY_FILE = os.path.join(SCRATCH, "history.json")
assert os.path.abspath(history.HISTORY_FILE) != REAL

CLOCK = [1_800_000_000.0]


def clock():
    return CLOCK[0]


FAILED = []


def check(cond, msg):
    print(("ok   " if cond else "FAIL ") + msg)
    if not cond:
        FAILED.append(msg)


def yt(vid, cid="UCa", title="stream", **kw):
    return dict({"key": f"youtube:{vid}", "provider": "youtube", "status": "live", "video_id": vid,
                 "channel_key": f"youtube:{cid}", "channel_id": cid, "channel": "Ch A", "title": title}, **kw)


# no network anywhere: every request function fails loudly if it's ever called
def _no_net(*a, **k):
    raise AssertionError("network call in a test")


for mod, names in ((ytcheck, ("rss", "player_status", "viewership", "live_viewers", "api_status")),
                   (twitch, ("users_by_id",))):
    for n in names:
        setattr(mod, n, _no_net)

try:
    # ------------------------------------------------------------ History
    h = history.History(clock=clock)
    check(h.path == history.HISTORY_FILE and h.entries == {}, "missing file: starts empty")
    h.seen_live(yt("v1", title="first", started_at=CLOCK[0] - 600, members_only=True, events=["birthday"]))
    check(os.path.exists(h.path), "first change saved at once (nothing saved before)")
    CLOCK[0] += 30
    h.seen_live(yt("v1", title="renamed"))
    e = h.entries["youtube:v1"]
    check(e["title"] == "renamed" and e["started_at"] == CLOCK[0] - 630 and e["last_seen"] == CLOCK[0],
          "seen_live updates title / last_seen, keeps started_at")
    check(e["members_only"] and e["events"] == ["birthday"], "flags kept")
    with open(h.path, encoding="utf-8") as f:
        on_disk = json.load(f)["entries"]["youtube:v1"]["title"]
    check(on_disk == "first", "save throttled (second change within 60 s not written yet)")
    CLOCK[0] += 61
    h.seen_live(yt("v2", started_at=None))
    with open(h.path, encoding="utf-8") as f:
        on_disk = json.load(f)["entries"]
    check(on_disk["youtube:v1"]["title"] == "renamed" and "youtube:v2" in on_disk, "saved again after 60 s")
    check(h.entries["youtube:v2"]["started_at"] == CLOCK[0], "no start time: first seen")
    check(not os.path.exists(h.path + ".tmp"), "atomic save leaves no tmp file")

    h.ended("youtube:v1", CLOCK[0] + 30)
    check(h.entries["youtube:v1"]["ended_at"] == CLOCK[0] + 30, "ended at the given time")
    h.ended("youtube:v1", CLOCK[0] + 999)
    check(h.entries["youtube:v1"]["ended_at"] == CLOCK[0] + 30, "ended twice: first end kept")
    h.ended("youtube:v2", CLOCK[0] + 5 * 3600)
    check(h.entries["youtube:v2"]["ended_at"] == h.entries["youtube:v2"]["last_seen"],
          "end noticed hours later (app closed): ended when last seen")
    h.ended("youtube:unknown", CLOCK[0])
    check("youtube:unknown" not in h.entries, "ended() of an unknown key does nothing")

    # Twitch keys name the channel: each broadcast is its own entry
    tw = {"key": "twitch:9", "provider": "twitch", "channel_key": "twitch:9", "channel": "T", "title": "a"}
    h.seen_live(dict(tw, started_at=CLOCK[0] - 100))
    h.seen_live(dict(tw, started_at=CLOCK[0] + 50, title="b"))
    tws = sorted((e for e in h.entries.values() if e["key"] == "twitch:9"), key=lambda e: e["started_at"])
    check(len(tws) == 2 and tws[0].get("ended_at") and not tws[1].get("ended_at"),
          "Twitch: new broadcast = new entry, the previous one ended")
    check(h.open_keys() == ["twitch:9"], "open_keys")

    t = CLOCK[0]
    got = [e["key"] for e in h.range(t - 3600, t + 3600)]
    check("youtube:v1" in got and "youtube:v2" in got and "twitch:9" in got, "range finds overlapping entries")
    check([e for e in h.range(t + 7200, t + 9000) if e["key"].startswith("youtube")] == [],
          "range excludes entries that ended before the window")
    check(h.range(0, 10) == [], "range excludes entries starting after the window")
    h.flush()
    h2 = history.History(clock=clock)
    check(len(h2.entries) == len(h.entries) and h2.open_keys() == ["twitch:9"], "reload: same entries")

    # prune: by age and by count
    CLOCK[0] += 400 * 86400
    h2.seen_live(yt("new"))
    removed = h2.prune(365)
    check(removed == 4 and list(h2.entries) == ["youtube:new"], "prune drops entries older than a year")
    for i in range(10):
        h2.seen_live(yt(f"c{i}", started_at=CLOCK[0] + i))
    h2.prune(365, max_entries=5)
    check(len(h2.entries) == 5 and "youtube:c9" in h2.entries and "youtube:new" not in h2.entries,
          "prune caps the number of entries (oldest go)")

    # corrupt file: kept as a copy, start empty
    with open(history.HISTORY_FILE, "w", encoding="utf-8") as f:
        f.write("{not json")
    h3 = history.History(clock=clock)
    copies = [n for n in os.listdir(SCRATCH) if n.startswith("history-unreadable-")]
    check(h3.entries == {} and len(copies) == 1, "corrupt file: start empty, copy kept")
    with open(os.path.join(SCRATCH, copies[0]), encoding="utf-8") as f:
        check(f.read() == "{not json", "copy has the original content")
    with open(history.HISTORY_FILE, "w", encoding="utf-8") as f:
        json.dump([1, 2], f)
    CLOCK[0] += 1
    history.History(clock=clock)
    check(len([n for n in os.listdir(SCRATCH) if n.startswith("history-unreadable-")]) == 2,
          "wrong format counts as unreadable too")

    # ------------------------------------------------------------ Monitor
    os.remove(history.HISTORY_FILE)
    monitor.time = types.SimpleNamespace(time=clock)      # simulated clock for the monitor
    monitor._online = lambda: True
    H = history.History(clock=clock)

    class Settings(dict):
        def get(self, k, d=None):
            return dict.get(self, k, d)

    class Follows:
        def all(self):
            return [{"provider": "youtube", "id": "UCa", "name": "Ch A", "handle": "@a", "avatar": "x.png"}]

        def update_meta(self, *a, **k):
            pass

    logs, updates, went = [], [], []
    m = monitor.Monitor(Settings(youtube_api_key="KEY", upcoming_hours=24), Follows(),
                        updates.append, went.extend, lambda *a: logs.append(a), history=H)
    check(monitor.Monitor(Settings(), Follows(), print, print, print).history is None, "history is off by default")
    api = {}
    ytcheck.api_status = lambda vids, key, on_chunk=None: {v: dict(api[v]) for v in vids if v in api}
    placeholders = []
    m.extra_fn = lambda: list(placeholders)

    def run():
        m._last_discovery = m._last_sweep = CLOCK[0]      # no feed / tab requests
        m._check()

    T0 = CLOCK[0]
    m._cands = {"far1": "UCa"}
    api["far1"] = {"status": "upcoming", "scheduled_at": T0 + 5 * 86400, "title": "far stream", "channel_id": "UCa"}
    run()
    check("youtube:far1" in m.schedule and "youtube:far1" not in m.streams, "far upcoming -> schedule, not streams")
    check(all(s["key"] != "youtube:far1" for s in updates[-1]["streams"]), "far upcoming not in state()")
    cal = {s["key"]: s for s in m.calendar_streams()}
    check(cal.get("youtube:far1", {}).get("far") is True, "calendar_streams: far entry flagged")
    check("karaoke" in m.schedule["youtube:far1"], "schedule entries get the title flags")

    api["far1"]["scheduled_at"] = T0 + 40 * 86400
    run()
    check("youtube:far1" not in m.schedule, "beyond 31 days: not kept")
    api["far1"]["scheduled_at"] = T0 + 5 * 86400
    m._last_asked["far1"] = 0                             # (a far one is otherwise asked every 12 h)
    run()
    check("youtube:far1" in m.schedule, "back within 31 days")

    # not due for a status lookup: carried in the schedule, then into the Upcoming window by time alone
    m._last_asked["far1"] = CLOCK[0]
    CLOCK[0] += 3600
    run()
    check("youtube:far1" in m.schedule and "youtube:far1" not in m.streams, "not due: carried in the schedule")
    CLOCK[0] = T0 + 5 * 86400 - 20 * 3600                 # 20 h before the start
    m._last_asked["far1"] = CLOCK[0]
    run()
    check("youtube:far1" in m.streams and "youtube:far1" not in m.schedule,
          "time comes into the Upcoming window -> moved to streams")
    cal = {s["key"]: s for s in m.calendar_streams()}
    check(cal["youtube:far1"]["far"] is False, "calendar_streams: upcoming within window not far")

    # rescheduled far again by a lookup -> back to schedule
    api["far1"]["scheduled_at"] = CLOCK[0] + 3 * 86400
    m._last_asked["far1"] = 0
    run()
    check("youtube:far1" in m.schedule and "youtube:far1" not in m.streams, "rescheduled far ahead -> schedule")

    # live: history; placeholder live too
    api["far1"] = {"status": "live", "started_at": CLOCK[0] - 60, "title": "now live", "channel_id": "UCa",
                   "viewers": 10}
    placeholders.append({"key": "holodex:p1", "provider": "event", "status": "live", "channel_key": "youtube:UCa",
                         "channel": "Ch A", "title": "3D live", "url": "https://example.org/e"})
    m._last_asked["far1"] = 0
    run()
    check("youtube:far1" in m.streams and not m.schedule, "went live -> streams, out of schedule")
    check(H.entries.get("youtube:far1", {}).get("title") == "now live" and not H.entries["youtube:far1"].get("ended_at"),
          "live -> history.seen_live")
    check("holodex:p1" in H.entries, "Holodex live extra recorded")
    check(any(s["key"] == "holodex:p1" for s in m.calendar_streams()), "calendar_streams includes Holodex extras")

    CLOCK[0] += 120
    live_seen = H.entries["youtube:far1"]["last_seen"]
    api["far1"] = {"status": "none"}
    placeholders.clear()
    run()
    check(H.entries["youtube:far1"].get("ended_at") == CLOCK[0], "gone -> history.ended (at the check time)")
    check(H.entries["holodex:p1"].get("ended_at") == CLOCK[0], "Holodex extra gone -> ended")
    check(live_seen < CLOCK[0], "last_seen before the end")

    # restart: an entry left open by the last run ends when it was last seen
    H.seen_live(yt("orphan"))
    seen = CLOCK[0]
    H.flush()
    CLOCK[0] += 3 * 3600
    H2 = history.History(clock=clock)
    m2 = monitor.Monitor(Settings(youtube_api_key="KEY"), Follows(), lambda s: None, lambda s: None,
                         lambda *a: None, history=H2)
    m2._last_discovery = m2._last_sweep = CLOCK[0]
    m2._check()
    check(H2.entries["youtube:orphan"].get("ended_at") == seen, "left open by the last run -> ended when last seen")
    check(not [x for x in logs if x[1] == "error"], "no monitor errors logged")
finally:
    shutil.rmtree(SCRATCH, ignore_errors=True)

print("\n" + ("all ok" if not FAILED else f"{len(FAILED)} FAILED"))
sys.exit(1 if FAILED else 0)

"""Checks the calendar export (core/desktop/icsexport.py, main.py App.ics_events): a valid .ics (CRLF, folded
lines <= 75 octets also with Japanese, escaping), stable UIDs, all-day dates (incl. a year boundary), and the
choices (all / oshi / big events / dates - unticked dates stay out). Stand-in data only.

Run:  python tests/test_ics.py
"""
import os
import sys
import time

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "app"))
import main  # noqa: E402
from core.desktop import icsexport  # noqa: E402

ok = True


def check(cond, msg):
    global ok
    print(("ok   " if cond else "FAIL ") + msg)
    ok &= bool(cond)


t0 = 1_800_000_000
streams = [{"key": "youtube:v1", "channel": "兎田ぺこら", "title": "【歌枠】" + "とっても長いタイトル" * 6 + ", with; commas\nand a line",
            "scheduled_at": t0, "url": "https://www.youtube.com/watch?v=v1", "_labels": ["Karaoke"]},
           {"key": "youtube:nodate", "channel": "X", "title": "no time"}]
dates = [{"key": "youtube:A", "name": "Pekora", "kind": "birthday", "date": "2026-12-31"},
         {"key": "youtube:B", "name": "Kronii", "kind": "anniversary", "date": "2027-01-15", "years": 3}]
ics = icsexport.build(streams, dates)
lines = ics.split("\r\n")
check(ics.startswith("BEGIN:VCALENDAR\r\n") and ics.endswith("END:VCALENDAR\r\n") and "\n" not in ics.replace("\r\n", ""), "CRLF lines, calendar wrapper")
check(all(len(l.encode("utf-8")) <= 75 for l in lines), "every line at most 75 octets (Japanese folded right)")
unfolded = ics.replace("\r\n ", "")
check("SUMMARY:[Karaoke] 兎田ぺこら: 【歌枠】" in unfolded and "\\, with\\; commas\\nand a line" in unfolded, "summary with labels; commas / semicolons / newlines escaped")
check(unfolded.count("BEGIN:VEVENT") == 3, "a stream without a start time is left out")
check("UID:youtube:v1@streamlink-youtube-gui" in unfolded and icsexport.build(streams, []).count("UID:youtube:v1@") == 1, "stable UID per stream")
check(f"DTSTART:{time.strftime('%Y%m%dT%H%M%SZ', time.gmtime(t0))}" in unfolded and
      f"DTEND:{time.strftime('%Y%m%dT%H%M%SZ', time.gmtime(t0 + 7200))}" in unfolded, "start in UTC, 2 h when the length isn't known")
check("DTSTART;VALUE=DATE:20261231" in unfolded and "DTEND;VALUE=DATE:20270101" in unfolded, "all-day birthday across the year boundary")
check("SUMMARY:Kronii: 3 year anniversary" in unfolded, "anniversary label")


class Stub:
    ics_events = main.App.ics_events
    calendar = lambda self, a, b: {"streams": [
        {"key": "s1", "status": "upcoming", "scheduled_at": t0, "channel_key": "youtube:OSHI", "flags": {}},
        {"key": "s2", "status": "upcoming", "scheduled_at": t0, "channel_key": "youtube:X", "flags": {"karaoke": True, "events": []}},
        {"key": "s3", "status": "upcoming", "scheduled_at": t0, "channel_key": "youtube:Y", "flags": {}},
        {"key": "s4", "status": "live", "scheduled_at": t0, "channel_key": "youtube:OSHI", "flags": {}}],
        "dates": [{"key": "d1", "date": "2026-12-01", "kind": "birthday"}]}
    oshi_tier = lambda self, k: 2 if k == "youtube:OSHI" else 0


app = Stub()
keys = lambda o: [s["key"] for s in app.ics_events(o)[0]]
check(keys({"oshi": True}) == ["s1"], "oshi only: their upcoming streams (not live ones)")
check(keys({"big": True}) == ["s2"] and app.ics_events({"big": True})[0][0]["_labels"] == ["Karaoke"], "big events / karaoke, labelled")
check(keys({"all": True}) == ["s1", "s2", "s3"], "all followed")
check(app.ics_events({"oshi": True})[1] == [] and len(app.ics_events({"dates": True})[1]) == 1, "dates only when ticked")

print("ALL OK" if ok else "SOME FAILED")
sys.exit(0 if ok else 1)

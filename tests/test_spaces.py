"""Checks X Spaces detection (core/sources/spaces.py): Space links in tweets, yt-dlp's answer, live streams.

Run:  python tests/test_spaces.py      (no network: yt-dlp is stubbed; scratch folder only)
"""
import json
import os
import shutil
import sys
import tempfile
import time

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "app"))
from core.sources import spaces  # noqa: E402

ok = True


def check(cond, msg):
    global ok
    print(("ok   " if cond else "FAIL ") + msg)
    ok &= bool(cond)


check(spaces.space_ids("Space now! https://x.com/i/spaces/1ZkJzbdvLgRJv and twitter.com/i/spaces/1ABCdefGHI") ==
      ["1ZkJzbdvLgRJv", "1ABCdefGHI"], "Space links found (x.com + twitter.com)")
check(spaces.space_ids("no space here https://x.com/someone/status/1") == [], "other links ignored")
check(spaces.parse_ytdlp(json.dumps({"live_status": "is_live", "title": "Chill talk"})) == {"state": "live", "title": "Chill talk"}, "yt-dlp: live")
check(spaces.parse_ytdlp(json.dumps({"live_status": "is_upcoming"}))["state"] == "upcoming", "yt-dlp: scheduled")
check(spaces.parse_ytdlp(json.dumps({"live_status": "was_live"}))["state"] == "ended", "yt-dlp: over")
check(spaces.parse_ytdlp("garbage")["state"] == "unknown", "yt-dlp: garbage -> unknown")


class Tweets:
    def __init__(self, feed, on=True):
        self._feed, self.on = feed, on

    def enabled(self):
        return self.on

    def feed(self, since=None, limit=300):
        return self._feed


class Settings(dict):
    def get(self, k, d=None):
        return super().get(k, d)


scratch = tempfile.mkdtemp(prefix="spaces-test-")
real_tmp = spaces.TMP_DIR
spaces.TMP_DIR = scratch
try:
    cookies = os.path.join(scratch, "x-cookies.txt")
    open(cookies, "w").write("# cookies")
    now = time.time()
    feed = [{"key": "youtube:UCa", "name": "Talent A", "handle": "talenta", "date": now - 600,
             "text": "Space! https://x.com/i/spaces/1LIVEone"},
            {"key": "youtube:UCb", "name": "Talent B", "handle": "talentb", "date": now - 30 * 3600,
             "text": "old https://x.com/i/spaces/1OLDone"}]
    calls, answers = [], {"1LIVEone": {"live_status": "is_live", "title": "Morning chat"}}
    updates = []
    s = spaces.Spaces(Settings(ytdlp_path="yt-dlp"), lambda *a: None, lambda: updates.append(1), Tweets(feed), cookies,
                      avatar_fn=lambda k: "av-" + k)

    def fake_run(url):
        sid = url.rsplit("/", 1)[1]
        calls.append(sid)
        return json.dumps(answers.get(sid, {"live_status": "was_live"})), ""
    s._run_ytdlp = fake_run
    check(list(s._candidates()) == ["1LIVEone"], "only Spaces tweeted in the last 24 h are checked")
    job = s._next()
    check(job and job[0] == "1LIVEone", "the recent Space is due")
    e = s._fetch("1LIVEone"); s._store("1LIVEone", e); s._stored("1LIVEone", e)
    st = s.streams()
    check(len(st) == 1 and st[0]["status"] == "live" and st[0]["provider"] == "x" and st[0]["url"].endswith("/1LIVEone")
          and st[0]["channel"] == "Talent A" and st[0]["avatar"] == "av-youtube:UCa", "a live Space becomes a stream")
    check(updates == [1], "going live is reported")
    check(s._next() is None, "checked just now: not due again yet")
    s.cache["spaces"]["1LIVEone"]["checked"] -= spaces.LIVE_RECHECK + 1
    answers["1LIVEone"] = {"live_status": "was_live"}
    e = s._fetch("1LIVEone"); s._store("1LIVEone", e); s._stored("1LIVEone", e)
    check(s.streams() == [] and updates == [1, 1], "ended: gone from the streams, reported")
    s.cache["spaces"]["1LIVEone"]["checked"] -= 10 ** 6
    check(s._next() is None, "an ended Space isn't checked again")
    check(open(cookies).read() == "# cookies", "the X cookie file itself is never handed to yt-dlp")
    # a live Space that ends without a replay: yt-dlp prints nothing -> ended after 2 failed checks
    s.cache["spaces"]["1LIVEone"] = {"state": "live", "checked": 0, "since": now}
    s._run_ytdlp = lambda url: ("", "ERROR: no such space")
    e = s._fetch("1LIVEone"); s._store("1LIVEone", e)
    check(s.streams() and s.cache["spaces"]["1LIVEone"]["fails"] == 1, "one failed check: still live")
    s.cache["spaces"]["1LIVEone"]["checked"] = 0
    e = s._fetch("1LIVEone"); s._store("1LIVEone", e)
    check(s.streams() == [], "stops answering: ended, gone from the streams")
    # a first check that fails is retried later, a few times
    s.cache["spaces"] = {}
    e = s._fetch("1LIVEone"); s._store("1LIVEone", e)
    check(e["state"] == "unknown" and s._next() is None, "failed first check: not retried right away")
    s.cache["spaces"]["1LIVEone"]["checked"] -= spaces.RETRY + 1
    check(s._next() is not None, "... but again after a few minutes")
    s.cache["spaces"]["1LIVEone"]["fails"] = spaces.MAX_FAILS
    check(s._next() is None, "... and given up after a few failures")
    off = spaces.Spaces(Settings(), lambda *a: None, None, Tweets(feed, on=False), cookies)
    check(off._next() is None and off.streams() == [], "tweet feed off: nothing checked, nothing shown")
finally:
    spaces.TMP_DIR = real_tmp
    shutil.rmtree(scratch, ignore_errors=True)

print("ALL OK" if ok else "SOME FAILED")
sys.exit(0 if ok else 1)

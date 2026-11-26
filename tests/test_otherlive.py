"""Checks the live check of other platforms (core/sources/otherlive.py).

Run:  python tests/test_otherlive.py      (no network, no streamlink: subprocess is stubbed; state in a scratch folder)
"""
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "app"))
from core.sources import otherlive as ol  # noqa: E402

ok = True


def check(cond, msg):
    global ok
    print(("ok   " if cond else "FAIL ") + msg)
    ok &= bool(cond)


LIVE = json.dumps({"plugin": "kick", "metadata": {"id": "1", "author": "xqc", "category": "Games", "title": " Hello "},
                   "streams": {"160p": {"type": "hls", "url": "u"}, "best": {"type": "hls", "url": "u"}}})
OFF = json.dumps({"error": "No playable streams found on this URL: https://kick.com/x"})

# --- parse_streamlink_json
live, md = ol.parse_streamlink_json(LIVE)
check(live is True and md == {"title": "Hello", "author": "xqc", "category": "Games"}, f"live {md}")
check(ol.parse_streamlink_json(OFF) == (False, {}), "offline")
check(ol.parse_streamlink_json('{"streams": {}}') == (False, {}) and ol.parse_streamlink_json("{}") == (False, {}), "empty streams")
check(ol.parse_streamlink_json('{"plugin": "x", "metadata": {"title": 5}, "streams": {"a": {}}}') == (True, {}), "odd metadata ignored")
live, md = ol.parse_streamlink_json('{"error": "No plugin can handle URL: https://openrec.tv/user/x"}')
check(live is None and md["unsupported"] and "No plugin" in md["error"], "no plugin -> unsupported")
live, md = ol.parse_streamlink_json('{"error": "Unable to open URL: https://x (404 Client Error)"}')
check(live is None and "404" in md["error"] and "unsupported" not in md, "other error -> can't tell")
check(ol.parse_streamlink_json('{"error": "The channel is currently offline"}')[0] is False, "plugin says offline")
for junk in ["", "garbage", "[1]", None, "null", "{"]:
    live, md = ol.parse_streamlink_json(junk)
    check(live is None and md.get("error"), f"garbage {junk!r}")

# --- unsupported
check(ol.unsupported("niconico", "user/1") and ol.unsupported("openrec", "x") and ol.unsupported("bilibili", "uid:5")
      and not ol.unsupported("bilibili", "room:5") and not ol.unsupported("kick", "x") and not ol.unsupported("soop", "x"),
      "unsupported accounts")

tmp_root = os.path.join(HERE, "..", "data", "tmp")
os.makedirs(tmp_root, exist_ok=True)
tmp = tempfile.mkdtemp(dir=tmp_root)
try:
    follows = [{"provider": "kick", "id": "xqc", "handle": "xqc", "name": "XQC", "avatar": "a.png"},
               {"provider": "twitcasting", "id": "c:foo", "name": "Foo"},
               {"provider": "niconico", "id": "user/1", "name": "Nico"},
               {"provider": "bilibili", "id": "uid:9", "name": "BU"},
               {"provider": "bilibili", "id": "room:77", "name": "BR"},
               {"provider": "youtube", "id": "UC1", "name": "YT"}, {"provider": "twitch", "id": "1", "name": "TW"},
               {"provider": "x", "id": "h", "name": "X"}, {"provider": "kick", "id": "", "name": "noid"}]
    path = os.path.join(tmp, "otherlive.json")
    updates, calls, outputs = [], [], {}

    def fake_run(cmd, **kw):
        calls.append((cmd, kw))
        out = outputs[cmd[-1]]
        if isinstance(out, Exception):
            raise out
        return subprocess.CompletedProcess(cmd, 0, stdout=out.encode("utf-8"), stderr=b"")

    real_run = subprocess.run
    subprocess.run = fake_run
    try:
        job = ol.OtherLive({"streamlink_path": "SL.exe"}, on_update=lambda: updates.append(1), follows_fn=lambda: follows,
                           cache_file=path)
        check(ol.PIDS and "youtube" not in ol.PIDS and "twitch" not in ol.PIDS and "x" not in ol.PIDS, "PIDS")
        check([f["id"] for f in job._follows()] == ["xqc", "c:foo", "user/1", "uid:9", "room:77"], "followed platform accounts only")
        check(job.SPACING == 15 and job.IDLE_WAIT == 120 and job.FAIL_WAIT == 60 and job.name == "Other platforms", "constants")
        check(job.streams() == [], "no streams before a check")

        # due ordering: never checked first, unsupported skipped
        order = []
        outputs.update({"https://kick.com/xqc": LIVE, "https://twitcasting.tv/c:foo": OFF,
                        "https://live.bilibili.com/77": OFF})
        for _ in range(3):
            key, args, label = job._next()
            order.append(key)
            e = job._fetch(*args)
            job._store(key, e)
            job._stored(key, e)
        check(order == ["kick:xqc", "twitcasting:c:foo", "bilibili:room:77"], f"order {order}")
        check(job._next() is None, "nothing due right after; niconico / bilibili uid never")
        cmd, kw = calls[0]
        check(cmd[0] == "SL.exe" and cmd[-1] == "https://kick.com/xqc" and "--json" in cmd and cmd[cmd.index("--retry-streams") + 1] == "0"
              and kw["timeout"] == ol.TIMEOUT and kw["creationflags"] == ol.CREATE_NO_WINDOW, "command line")
        check(job.state["kick:xqc"]["live"] and job.state["kick:xqc"]["title"] == "Hello"
              and job.state["twitcasting:c:foo"]["live"] is False, "states")
        check(len(updates) == 1, "on_update when it went live (not for offline-at-first)")

        # streams() shape
        ss = job.streams()
        s = ss[0]
        check(len(ss) == 1 and s["key"] == "kick:xqc" and s["provider"] == "kick" and s["channel_key"] == "kick:xqc"
              and s["channel"] == "XQC" and s["handle"] == "xqc" and s["title"] == "Hello" and s["status"] == "live"
              and s["url"] == "https://kick.com/xqc" and s["avatar"] == "a.png" and s["viewers"] is None
              and s["thumbnail"] == "" and abs(s["started_at"] - time.time()) < 5, f"stream shape {s}")

        # recheck intervals: live 120 s, offline 300 s
        now = time.time()
        job.state["kick:xqc"]["checked"] = now - 130
        job.state["twitcasting:c:foo"]["checked"] = now - 130
        job.state["bilibili:room:77"]["checked"] = now - 130
        check(job._next()[0] == "kick:xqc", "live account due after 2 min, offline not yet")
        job.state["twitcasting:c:foo"]["checked"] = now - 500
        check(job._next()[0] == "twitcasting:c:foo", "most overdue first")

        # since stays while live; goes offline -> on_update, since removed
        since0 = job.state["kick:xqc"]["since"]
        e = job._fetch(follows[0])
        job._store("kick:xqc", e)
        job._stored("kick:xqc", e)
        check(e["since"] == since0 and len(updates) == 1, "still live: same since, no update")
        outputs["https://kick.com/xqc"] = OFF
        e = job._fetch(follows[0])
        job._store("kick:xqc", e)
        job._stored("kick:xqc", e)
        check(e["live"] is False and len(updates) == 2 and job.streams() == [], "went offline: update, no stream")
        with open(path, encoding="utf-8") as fh:
            saved = json.load(fh)
        check("kick:xqc" not in saved["since"], "since cleared when offline")

        # errors keep the state; garbage / timeout
        outputs["https://kick.com/xqc"] = LIVE
        e = job._fetch(follows[0])
        job._store("kick:xqc", e)
        job._stored("kick:xqc", e)
        check(len(updates) == 3 and job.state["kick:xqc"]["live"], "live again")
        for bad in ("garbage", subprocess.TimeoutExpired("x", 40)):
            outputs["https://kick.com/xqc"] = bad
            e = job._fetch(follows[0])
            job._store("kick:xqc", e)
            job._stored("kick:xqc", e)
            check(e["live"] is True and e["error"] and len(updates) == 3, f"error keeps the live state ({e['error']})")
        check(len(job.streams()) == 1, "still listed after an error")
        outputs["https://kick.com/xqc"] = OFF
        outputs["https://twitcasting.tv/c:foo"] = FileNotFoundError("no streamlink")
        try:
            job._fetch(follows[1])
            check(False, "missing streamlink raises")
        except FileNotFoundError:
            check(True, "missing streamlink raises (loop waits FAIL_WAIT)")

        # state file: since survives a restart (only when seen recently)
        outputs["https://kick.com/xqc"] = LIVE
        e = job._fetch(follows[0])
        job._store("kick:xqc", e)
        since1 = e["since"]
        job2 = ol.OtherLive({}, follows_fn=lambda: follows, cache_file=path)
        e2 = job2._fetch(follows[0])
        check(e2["since"] == since1 and job2.streams() == [], "since read back after restart")
        job2.cache["seen"]["kick:xqc"] = time.time() - 2 * ol.SEEN_MAX
        e3 = job2._fetch(follows[0])
        check(e3["since"] > since1 - 1 and e3["since"] >= time.time() - 5 or e3["since"] != since1, "stale since is not reused")
        check(job2._exe() == "streamlink", "default executable")
        with open(path, "w", encoding="utf-8") as fh:
            fh.write("{broken")
        job3 = ol.OtherLive({}, cache_file=path)
        check(job3.cache == {"since": {}, "seen": {}}, "broken file -> empty")

        st = job.status()
        check(st["niconico:user/1"]["unsupported"] and not st["kick:xqc"]["unsupported"], "status shows unsupported")
        a = job.activity()
        check(a["total"] == 3 and a["done"] == 3 and not a["busy"], f"activity {a}")
    finally:
        subprocess.run = real_run
finally:
    shutil.rmtree(tmp, ignore_errors=True)

print("\nALL OK" if ok else "\nFAILURES")
sys.exit(0 if ok else 1)

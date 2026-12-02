"""Checks the tweet feed (core/sources/tweets.py).

Run:  python tests/test_tweets.py      (no network, no gallery-dl run; the cache lives in a scratch folder)
"""
import datetime
import os
import shutil
import sys
import tempfile
import time

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "app"))
from core.sources import tweets as tw  # noqa: E402

ok = True


def check(cond, msg):
    global ok
    print(("ok   " if cond else "FAIL ") + msg)
    ok &= bool(cond)


UTC = datetime.timezone.utc


def kw(tid, handle="pekora", content="hello", **extra):
    d = {"tweet_id": tid, "retweet_id": 0, "quote_id": 0, "quoted_id": 0, "reply_id": 0,
         "date": datetime.datetime(2026, 11, 20, 12, 0, tzinfo=UTC),
         "author": {"name": handle, "nick": handle.title()}, "content": content, "count": 0}
    d.update(extra)
    return d


EPOCH = int(datetime.datetime(2026, 11, 20, 12, 0, tzinfo=UTC).timestamp())

# --- tweet_from_kwdict
t = tw.tweet_from_kwdict(kw(100, "Pekora"), "youtube:UC1")
check(t and t["id"] == "100" and t["handle"] == "pekora" and t["key"] == "youtube:UC1" and t["date"] == EPOCH
      and t["url"] == "https://x.com/Pekora/status/100" and t["text"] == "hello" and t["media"] == []
      and t["quote"] is None and t["reply_to"] is None and t["is_reply"] is False, "original tweet")
check(tw.tweet_from_kwdict(kw(101, retweet_id=55), "k") is None, "retweet -> None")
check(tw.tweet_from_kwdict({"junk": 1}, "k") is None and tw.tweet_from_kwdict(None, "k") is None, "junk -> None")
check(tw.tweet_from_kwdict(kw(102, content="just words"), "k")["text"] == "just words", "text-only tweet")
t = tw.tweet_from_kwdict(kw(103), "k", [{"type": "photo", "url": "https://pbs.twimg.com/media/A?format=jpg&name=orig"}])
check(t["media"] == [{"type": "photo", "url": "https://pbs.twimg.com/media/A?format=jpg&name=orig"}], "media kept as dicts")

# gallery-dl messages: photo, a video + its poster, a GIF + poster; ytdl fallbacks skipped
class M:
    Directory, Url = 2, 3
img = "https://pbs.twimg.com/media/P?format=jpg&name=orig"
data = [(M.Directory, dict(kw(200), favorite_count=5, view_count=900, conversation_id=190, reply_id=190)),
        (M.Url, img, {"type": "photo", "width": 1200, "height": 675, "description": "a cat"}),
        (M.Url, "https://video.twimg.com/v.mp4", {"type": "video", "width": 1280, "height": 720, "duration": 31.6}),
        (M.Url, "https://pbs.twimg.com/ext_tw_video_thumb/1/pu/img/v.jpg?name=orig", {"type": "preview"}),
        (M.Url, "https://video.twimg.com/g.mp4", {"type": "animated_gif", "width": 400, "height": 300}),
        (M.Url, "https://pbs.twimg.com/tweet_video_thumb/g.jpg?name=orig", {"type": "preview"}),
        (M.Url, "ytdl:https://x.com/i/web/status/200", {"type": "video", "_ytdl_index": 0})]
(kw200, media), = tw.parse_job_data(data, M)
check([m["type"] for m in media] == ["photo", "video", "gif"], f"photo, video, gif ({[m['type'] for m in media]})")
check(media[0]["w"] == 1200 and media[0]["alt"] == "a cat", "image size + alt text kept")
check(media[1]["url"].endswith("v.mp4") and media[1]["poster"].endswith("v.jpg?name=orig") and media[1]["duration"] == 32,
      "video: mp4 + its poster + length")
check(media[2]["poster"].endswith("g.jpg?name=orig"), "GIF gets its own poster")
t2 = tw.tweet_from_kwdict(kw200, "k", media)
check(t2["counts"]["likes"] == 5 and t2["counts"]["views"] == 900 and t2["conv"] == "190" and t2["reply_id"] == "190",
      "counts + thread ids kept")
q = tw.tweet_from_kwdict(kw(104, quoted_id=200), "k")
emb = tw.tweet_from_kwdict(kw(200, "other", content="original words", quote_id=104), "k")
check(q["quote"] == {"handle": "", "text": ""} and emb["quote_of"] == "104", "quote + embedded quoted tweet")
merged = tw.merge_quotes([emb, q])
check(len(merged) == 1 and merged[0]["id"] == "104" and (merged[0]["quote"]["handle"], merged[0]["quote"]["text"]) == ("other", "original words") and merged[0]["quote"]["media"] == []
      and "quote_of" not in merged[0], "quoted tweet folded into the quoting one")
r = tw.tweet_from_kwdict(kw(105, reply_id=99, reply_to="Pekora"), "k")
check(r["is_reply"] and r["reply_to"] == "pekora", "reply to self")
r = tw.tweet_from_kwdict(kw(106, reply_id=98, reply_to="Someone"), "k")
check(r["is_reply"] and r["reply_to"] == "someone", "reply to other")
check(tw.tweet_from_kwdict(kw(107, date=None), "k")["date"] == ((107 >> 22) + 1288834974657) // 1000, "date fallback")

# --- the job (scratch folder, stubbed gallery-dl)
tmp_root = os.path.join(HERE, "..", "data", "tmp")
os.makedirs(tmp_root, exist_ok=True)
tmp = tempfile.mkdtemp(dir=tmp_root)
try:
    cache, cookies = os.path.join(tmp, "tweets.json"), os.path.join(tmp, "x-cookies.txt")
    settings = {"tweets_enabled": True}
    updates, logs = [], []
    handles = {"youtube:UC1": "Pekora", "twitch:pekora": "pekora", "youtube:UC2": "@Marine"}
    ALL = dict(handles)

    def make():
        return tw.Tweets(settings, lambda *a: logs.append(a), updates.append, lambda: handles, cookies, cache_file=cache)

    job = make()
    check(job._next() is None, "disabled without a cookies file")
    open(cookies, "w").write("# Netscape\n")
    settings["tweets_enabled"] = False
    check(job._next() is None and job.activity()["enabled"] is False, "disabled when the setting is off")
    settings["tweets_enabled"] = True
    check(job.activity()["enabled"] and job.activity()["total"] == 2, "enabled; 2 distinct handles")

    now = time.time()
    calls = []

    def fake(handle, ck, replies=False):
        calls.append((handle, ck, replies))
        d = kw(1000 + len(calls), handle, "new post", date=datetime.datetime.fromtimestamp(now, UTC))
        old = kw(5, handle, "ancient", date=datetime.datetime.fromtimestamp(now - 20 * 86400, UTC))
        return [(d, [{"type": "photo", "url": "https://pbs.twimg.com/media/Z?format=png&name=orig"}]), (old, [])]

    tw.run_gallery_dl = fake
    n = job._next()
    check(n and n[0] in ("pekora", "marine")
          and n[1][1] == (["twitch:pekora", "youtube:UC1"] if n[0] == "pekora" else ["youtube:UC2"]),
          "next: one handle, its keys")
    entry = job._fetch(*n[1])
    job._store(n[0], entry)
    job._stored(n[0], entry)
    check(calls[0][1] == cookies and calls[0][2] is False, "cookies path passed; replies off by default")
    check(updates == [1], "on_update(new_count); the 20-day-old tweet is not stored")
    f = job.feed()
    check(len(f) == 1 and f[0]["text"] == "new post" and f[0]["keys"], "feed newest first")
    n2 = job._next()
    check(n2 and n2[0] != n[0], "the other account is next (this one was just read)")
    job._store(n2[0], job._fetch(*n2[1]))
    check(len(job.feed()) == 2 and job._next() is None, "both read -> nothing due")
    check(job.feed(since=f[0]["date"] - 1) != [] and job.feed(since=f[0]["date"]) == [], "feed(since)")
    check(len(job.feed(limit=1)) == 1, "feed(limit)")
    handles.clear()
    check(job.feed() == [], "unfollowed talents drop out of the feed")
    handles.update(ALL)
    settings["tweets_replies"] = True
    job._fetch("pekora", ["youtube:UC1"])
    check(calls[-1][2] is True, "tweets_replies -> replies True")

    # rate limit
    def limited(handle, ck, replies=False):
        raise tw.RateLimited("Rate limit exceeded")
    tw.run_gallery_dl = limited
    try:
        job._fetch("pekora", ["youtube:UC1"])
        check(False, "rate limit raises")
    except Exception as e:
        check(str(e) == tw.LIMIT_MSG, "rate limit raises with the activity message")
        job._failed("@pekora", e)
        check(job.cache["accounts"]["pekora"]["error"] == tw.LIMIT_MSG, "error remembered")
    check(job.FAIL_WAIT == 900 and job.SPACING == 5 and job.IDLE_WAIT == 300, "timings (2.8.2: 5 s between accounts)")
    check(job._fail_wait(Exception(tw.LIMIT_MSG)) == 900 and job.SPACING == 25, "after a rate limit: the long pause, then the old 25 s pace")
    job._slow_until = time.time() - 1
    check(job.SPACING == 5, "... and back to 5 s after SLOW_FOR")
    check(job._fail_wait(Exception("odd error")) == 5, "other errors: just the normal pace")

    # locked / suspended
    def gone(handle, ck, replies=False):
        raise tw.AccountGone("suspended")
    tw.run_gallery_dl = gone
    job._store("marine", job._fetch("marine", ["youtube:UC2"]))
    check(job.cache["accounts"]["marine"]["miss"] is True, "suspended account -> miss entry")
    job.cache["accounts"]["marine"]["fetched"] = time.time() - 2 * 86400
    job.cache["accounts"]["pekora"]["fetched"] = time.time()
    nx = job._next()
    check(nx and nx[0] == "marine", "miss retried after a day")

    # prune
    base = next(iter(job.cache["tweets"].values()))
    with job._lock:
        job.cache["tweets"].clear()
        job.cache["tweets"]["1"] = dict(base, id="1", date=time.time() - 15 * 86400)
        job.cache["tweets"]["2"] = dict(base, id="2", date=time.time())
    job.prune()
    check("1" not in job.cache["tweets"] and "2" in job.cache["tweets"], "tweets older than 14 days pruned")
    tw.MAX_TWEETS = 3
    with job._lock:
        for i in range(10):
            job.cache["tweets"][f"x{i}"] = dict(base, id=f"x{i}", date=time.time() - i)
    job.prune()
    check(len(job.cache["tweets"]) == 3, "capped")

    # save / load, broken file
    job._save()
    again = make()
    check(set(again.cache["tweets"]) == set(job.cache["tweets"]) and "marine" in again.cache["accounts"],
          "cache save/load")
    with open(cache, "w", encoding="utf-8") as fh:
        fh.write("{ not json")
    check(make().cache == {"accounts": {}, "tweets": {}}, "broken file -> empty cache")
    with open(cache, "w", encoding="utf-8") as fh:
        fh.write('{"accounts": [], "tweets": 5}')
    check(make().cache == {"accounts": {}, "tweets": {}}, "wrong shapes -> empty cache")
finally:
    shutil.rmtree(tmp, ignore_errors=True)

# --- gap fill: more posted since the last read than the 20 newest cover -> read further back once
tmp2 = tempfile.mkdtemp(dir=os.path.join(HERE, "..", "data", "tmp"))
real_run = tw.run_gallery_dl
try:
    now = time.time()
    cache2, cookies2 = os.path.join(tmp2, "tweets.json"), os.path.join(tmp2, "x-cookies.txt")
    open(cookies2, "w").write("# Netscape")
    g = tw.Tweets({"tweets_enabled": True}, lambda *a: None, lambda n: None, lambda: {"youtube:UC1": "pekora"}, cookies2, cache_file=cache2)
    at = lambda s: datetime.datetime.fromtimestamp(s, UTC)
    old = [{"id": str(10 + i), "handle": "pekora", "key": "youtube:UC1", "date": now - 86400 - i * 60, "text": "old"} for i in range(5)]
    g.cache["tweets"] = {t["id"]: t for t in old}
    g.cache["accounts"]["pekora"] = {"fetched": now - 86400, "miss": False, "error": ""}
    sizes = []

    def fake(handle, ck, replies=False, posts=tw.POSTS):
        sizes.append(posts)
        n = 20 if posts == tw.POSTS else 45                     # 45 new ones since yesterday
        return [(kw(1000 + i, "pekora", "new", date=at(now - i * 600)), []) for i in range(n)]
    tw.run_gallery_dl = fake
    e = g._fetch("pekora", ["youtube:UC1"])
    check(sizes == [tw.POSTS, tw.BACKFILL] and len(e["_tweets"]) == 45, f"gap since the last read: read further back ({sizes}, {len(e['_tweets'])})")
    sizes.clear()
    g.cache["tweets"]["1019"] = {"id": "1019", "handle": "pekora", "date": now - 19 * 600}     # overlap with the 20
    g._fetch("pekora", ["youtube:UC1"])
    check(sizes == [tw.POSTS], "the 20 newest reach what we have: no extra read")
    sizes.clear()
    g.cache["accounts"] = {}
    g._fetch("pekora", ["youtube:UC1"])
    check(sizes == [tw.POSTS], "an account read for the first time: no back-fill")
finally:
    tw.run_gallery_dl = real_run
    shutil.rmtree(tmp2, ignore_errors=True)

print("ALL OK" if ok else "SOME FAILED")
sys.exit(0 if ok else 1)

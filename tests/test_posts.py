"""Checks the community posts job (core/sources/posts.py).

Run:  python tests/test_posts.py      (no network; the cache lives in a scratch folder under data/tmp)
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
from core.sources import posts as ps  # noqa: E402

ok = True


def check(cond, msg):
    global ok
    print(("ok   " if cond else "FAIL ") + msg)
    ok &= bool(cond)


NOW = 1_800_000_000
with open(os.path.join(HERE, "fixtures", "community_posts.json"), encoding="utf-8") as f:
    FIX = json.load(f)
CID = "UCL_qhgtOy0dy1Agp8vkySQg"
# for the job tests: "3 weeks ago" is right at the 21-day retention edge, use 2 weeks
FIX2 = json.loads(json.dumps(FIX).replace("3 weeks ago", "2 weeks ago"))

# --- approx_date
for text, delta in [("5 minutes ago", 300), ("1 minute ago", 60), ("3 hours ago", 3 * 3600), ("2 days ago", 2 * 86400),
                    ("1 week ago", 7 * 86400), ("2 months ago", 60 * 86400), ("1 year ago (edited)", 365 * 86400),
                    ("2 years ago (edited)", 2 * 365 * 86400), ("an hour ago", 3600), ("30 seconds ago", 30),
                    ("Streamed", 0), ("Premiered 3 days", 0), ("", 0), (None, 0), ("garbage ago", 0)]:
    check(ps.approx_date(text, NOW) == NOW - delta, f"approx_date({text!r}) = now-{delta}")

# --- parse_posts on the fixture (real shapes)
P = ps.parse_posts(FIX, CID, NOW)
check(len(P) == 3, "3 posts parsed")
by = {p["id"]: p for p in P}
v = by["UgkxmIl0l7Kx9KtVXGtc5RALNkJAXVqNWBLf"]
check(v["video"] == {"id": "TZro-823L38", "title": "Winds of Change | Shattered Legends | Episode 1"}, "video id + title")
check(v["images"] == [] and v["poll"] is None and not v["members_only"], "video post: no images / poll / members")
check(v["date"] == NOW - 10 * 86400, "date from '10 days ago'")
check(v["key"] == f"youtube:{CID}" and v["channel"].startswith("Mori Calliope"), "key + channel name")
check(v["url"] == "https://www.youtube.com/post/UgkxmIl0l7Kx9KtVXGtc5RALNkJAXVqNWBLf", "post url")
check(v["text"].startswith("!! SHATTERED LEGENDS TTRPG !!"), "text from runs")
one = by["Ugkx5evyQtAM3cVAEHvJUy3PzKZ1U8V4CRs-"]
check(len(one["images"]) == 1 and one["images"][0].startswith("https://yt3.ggpht.com/") and "s1080" in one["images"][0],
      "single image: largest thumbnail")
multi = by["Ugkx7GmZeMJYMhRjPJlAnkUn0qIzzXdEc0uj"]
check(len(multi["images"]) >= 2 and all(u.startswith("https://") for u in multi["images"]), "multi-image post")
check(multi["text"].startswith("Did you hear, kfp"), "multi-image text")
check(ps.continuation_of(FIX) == "TOKEN", "continuation token found")
check(ps.parse_posts({}, CID, NOW) == [] and ps.parse_posts(None, CID, NOW) == [], "empty / odd input")

# --- poll + members-only (hand-built from the documented renderer shape)
POLL = {"postId": "PollX", "authorText": {"runs": [{"text": "T"}]}, "contentText": {"runs": [{"text": "vote!"}]},
        "publishedTimeText": {"runs": [{"text": "1 hour ago"}]}, "sponsorsOnlyBadge": {"x": 1},
        "backstageAttachment": {"pollRenderer": {"choices": [
            {"text": {"runs": [{"text": "A"}]}, "voteRatioIfNotSelected": 0.25},
            {"text": {"runs": [{"text": "B"}]}, "votePercentage": {"simpleText": "75%"}},
            {"text": {"runs": [{"text": "C"}]}}],
            "totalVotes": {"simpleText": "1,234 votes"}}}}
p = ps.parse_posts({"a": {"post": {"backstagePostRenderer": POLL}}}, CID, NOW)[0]
check(p["members_only"] is True, "members-only flag from sponsorsOnlyBadge")
check([c["text"] for c in p["poll"]["choices"]] == ["A", "B", "C"], "poll choices")
check([c["percent"] for c in p["poll"]["choices"]] == [25, 75, None], "poll percents (ratio / text / none)")
check(p["poll"]["total"] == "1,234 votes", "poll total")

# --- the job, in a scratch folder, stubbed innertube
base = os.path.join(HERE, "..", "data", "tmp")
os.makedirs(base, exist_ok=True)
tmp = tempfile.mkdtemp(prefix="posts_", dir=base)
CACHE = os.path.join(tmp, "posts.json")


class HTTPErr(Exception):
    def __init__(self, status):
        super().__init__(f"HTTP {status}")
        self.response = type("R", (), {"status_code": status})()


class FakeIT:
    def __init__(self):
        self.calls, self.response, self.fail = [], FIX2, None

    def signed_in_cookies(self):
        return getattr(self, "signed", True)        # the app's YouTube sign-in exists

    def browse(self, cid, params, continuation=None, auth=True):
        self.calls.append((cid, params, auth))
        f = self.fail
        if callable(f):
            f = f(auth)
        if f:
            raise f
        return self.response


def page(*posts):
    return {"x": [{"backstagePostRenderer": p} for p in posts]}


def raw(pid, when="1 hour ago", text="hi"):
    return {"postId": pid, "authorText": {"runs": [{"text": "T"}]}, "contentText": {"runs": [{"text": text}]},
            "publishedTimeText": {"runs": [{"text": when}]}}


def read(job, cid):
    """One lookup, the way LookupJob._loop does it."""
    entry = job._fetch(cid)
    job._store(cid, entry)
    job._stored(cid, entry)
    return entry


try:
    it, reported, logs = FakeIT(), [], []
    follows = [f"youtube:{CID}", "twitch:foo", {"id": "UCabc"}]
    job = ps.Posts(lambda *a: logs.append(a), reported.append, it, lambda: follows, cache_file=CACHE)
    check(job._channels() == [CID, "UCabc"], "follows: youtube ids only")
    nxt = job._next()
    check(nxt is not None and nxt[0] in (CID, "UCabc"), "never-read channel is due")

    # baseline
    read(job, CID)
    check(it.calls[-1] == (CID, ps.COMMUNITY_PARAMS, True), "browse called with community params, auth=True")
    check(len(job.cache["posts"]) == 3 and reported == [], "baseline: posts stored, nothing reported")
    check(job.cache["channels"][CID]["seen_first"] > 0, "seen_first set")
    check(len(job.feed()) == 3 and job.feed()[0]["date"] >= job.feed()[-1]["date"], "feed newest first")
    check(len(job.feed(limit=2)) == 2, "feed limit")

    # later read: one new post, date of old ones kept
    old_date = job.cache["posts"]["Ugkx5evyQtAM3cVAEHvJUy3PzKZ1U8V4CRs-"]["date"]
    time.sleep(1.1)
    it.response = {"y": [FIX2], "z": page(raw("NEW1"))}
    read(job, CID)
    check(len(reported) == 1 and [p["id"] for p in reported[0]] == ["NEW1"], "new post reported once")
    check(job.cache["posts"]["Ugkx5evyQtAM3cVAEHvJUy3PzKZ1U8V4CRs-"]["date"] == old_date, "date kept from first sight")
    read(job, CID)
    check(len(reported) == 1, "same page again: nothing new")

    # a new post older than 21 days is not stored / reported
    it.response = page(raw("OLD1", "2 months ago"))
    read(job, CID)
    check("OLD1" not in job.cache["posts"] and len(reported) == 1, "too old: ignored")

    # unfollowed channel's posts leave the feed
    follows[:] = ["twitch:foo"]
    check(job.feed() == [], "feed only has followed channels")
    follows[:] = [f"youtube:{CID}"]

    # saved file reloads
    job2 = ps.Posts(None, None, it, lambda: follows, cache_file=CACHE)
    check(set(job2.cache["posts"]) == set(job.cache["posts"]) and CID in job2.cache["channels"], "cache save / load")
    check(job2._next() is None, "freshly read channel not due")

    # second channel: baseline separate
    follows[:] = [f"youtube:{CID}", "UCabc"]
    it.response = page(raw("U1"))
    read(job, "UCabc")
    check(len(reported) == 1 and "U1" in job.cache["posts"], "other channel baselines on its own")

    # due after TTL
    job.cache["channels"][CID]["fetched"] = time.time() - ps.TTL - 10
    check(job._next()[0] == CID, "due again after TTL")

    # auth fallback
    it.calls.clear()
    it.response = page(raw("F1"))
    it.fail = lambda auth: HTTPErr(403) if auth else None
    e = job._fetch(CID)
    check([c[2] for c in it.calls] == [True, False] and e["_posts"], "403 signed in -> retried signed out")

    # failures
    it.fail = HTTPErr(429)
    try:
        job._fetch(CID)
        check(False, "429 raises")
    except Exception as ex:
        check(job._fail_wait(ex) == 600, "429 -> long wait")
        job._failed(CID, ex)
        check("429" in job.cache["channels"][CID]["error"], "error recorded")
        nxt = job._next()
        check(nxt is None or nxt[0] != CID, "failed channel goes to the back of the queue")
    check(job._fail_wait(Exception("x")) == ps.Posts.FAIL_WAIT == 60, "other errors -> FAIL_WAIT")
    it.fail = HTTPErr(404)
    e = job._fetch(CID)
    check(e["error"] == "HTTP 404" and e["_posts"] == [], "404: no community tab = empty read")
    check(any(logs) and logs[0][1] == "warning", "failure logged")

    # prune: age + cap
    job.cache["posts"]["ANCIENT"] = {"id": "ANCIENT", "key": f"youtube:{CID}", "date": time.time() - 30 * 86400}
    job.prune()
    check("ANCIENT" not in job.cache["posts"], "prune drops posts older than 21 days")
    saved, ps.MAX_POSTS = ps.MAX_POSTS, 2
    job.prune()
    ps.MAX_POSTS = saved
    check(len(job.cache["posts"]) == 2, "prune caps the count (oldest go first)")

    # activity
    a = job.activity()
    check(a["total"] == 2 and "found" in a and "action" in a and "error" in a, "activity shape")

    # broken cache file
    with open(CACHE, "w", encoding="utf-8") as f:
        f.write("{not json")
    job3 = ps.Posts(None, None, it, lambda: follows, cache_file=CACHE)
    check(job3.cache == {"channels": {}, "posts": {}}, "broken cache file -> empty")
    with open(CACHE, "w", encoding="utf-8") as f:
        f.write('{"channels": [], "posts": 5}')
    job4 = ps.Posts(None, None, it, lambda: follows, cache_file=CACHE)
    check(job4.cache == {"channels": {}, "posts": {}}, "wrong-typed cache -> empty")
    # pacing (2.8.2): 2 s between channels; a 429 from YouTube -> 10 min pause, then the old 6 s for a while
    jp = ps.Posts(None, None, it, lambda: follows, cache_file=CACHE)
    class _R: status_code = 429
    class _E(Exception): response = _R()
    check(jp.SPACING == 2, "posts: 2 s between channels")
    check(jp._fail_wait(_E()) == 600 and jp.SPACING == 6, "posts: after a 429 the long pause, then 6 s")
    check(jp._fail_wait(Exception('x')) == jp.FAIL_WAIT, "posts: other errors keep the normal failure wait")
finally:
    shutil.rmtree(tmp, ignore_errors=True)

print("ALL OK" if ok else "SOME FAILED")
sys.exit(0 if ok else 1)

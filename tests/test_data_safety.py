"""Checks the data-file safety of 1.46.0 (docs/plan-step7.md C14 + C15): one writer per file in
store.py, the notified list under threads, the unfollowed-since record, the daily cache prune, and
the removal of an updated extension's old copy after two good starts.

Run:  python tests/test_data_safety.py      (no network; everything happens in a scratch folder -
the module paths are pointed there before anything is created; the real data folder is never written)
"""
import json
import os
import shutil
import sys
import tempfile
import threading

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "app"))
from core.common import job, store  # noqa: E402
from core.desktop import settings  # noqa: E402

SCRATCH = tempfile.mkdtemp(prefix="data-safety-test-")
REAL = os.path.abspath(settings.FOLLOWS_FILE)
settings.FOLLOWS_FILE = os.path.join(SCRATCH, "follows.json")
settings.BACKUP_DIR = os.path.join(SCRATCH, "backups")
assert os.path.abspath(settings.FOLLOWS_FILE) != REAL

from core.desktop import prune, webext  # noqa: E402
from core.monitoring import langs  # noqa: E402
from shell import notify  # noqa: E402

notify.DATA_DIR = SCRATCH
ok = True
logs = []


def log(source, level, line):
    logs.append((source, level, line))


def check(cond, msg):
    global ok
    print(("ok   " if cond else "FAIL ") + msg)
    ok &= bool(cond)


def read(path):
    with open(path, encoding="utf-8") as f:
        return json.load(f)


def raw(path):
    with open(path, "rb") as f:
        return f.read()


try:
    # ------------------------------------------------ C14: store.write_text / write_json / write_bytes
    p = os.path.join(SCRATCH, "many.json")
    errors = []

    def writer(n):
        for i in range(40):
            try:
                store.write_json(p, {"thread": n, "i": i, "pad": "x" * (n * 50)})
                for _ in range(20):                      # read it back (the file may be mid-swap)
                    try:
                        d = read(p)
                        break
                    except PermissionError:
                        continue
                else:
                    raise RuntimeError("couldn't read it back")
                if not isinstance(d, dict) or "thread" not in d:
                    errors.append(f"not valid: {d!r}")
            except Exception as e:
                errors.append(repr(e))
    ts = [threading.Thread(target=writer, args=(n,)) for n in range(16)]
    [t.start() for t in ts]
    [t.join() for t in ts]
    check(not errors, f"16 threads x 40 writes to one file: no error, valid JSON each time {errors[:2]}")
    check(not os.path.exists(p + ".tmp"), "no leftover .tmp after the concurrent writes")

    b = os.path.join(SCRATCH, "img.png")
    store.write_bytes(b, b"\x89PNG\r\n\x00\xff")
    check(raw(b) == b"\x89PNG\r\n\x00\xff" and not os.path.exists(b + ".tmp"), "write_bytes: exact bytes, no .tmp")
    t = os.path.join(SCRATCH, "cookies.txt")
    store.write_text(t, "a\tb\nc\n", newline="\n")
    check(raw(t) == b"a\tb\nc\n", "write_text newline='\\n' keeps LF line ends")

    bad = os.path.join(SCRATCH, "is-a-folder")
    os.makedirs(bad)
    store.REPLACE_WAIT, wait = 0.01, store.REPLACE_WAIT
    try:
        store.write_bytes(bad, b"x")
        raised = False
    except OSError:
        raised = True
    store.REPLACE_WAIT = wait
    check(raised and not os.path.exists(bad + ".tmp"), "a failed swap raises and removes the .tmp")

    # ---------------------------------------------------------------- C14: notified.json under threads
    class N(notify.NotifyMixin):
        def __init__(self):
            self._notified = {}

        def log(self, *a):
            log(*a)
    n = N()
    errors = []

    def marker(tag):
        try:
            for i in range(150):
                n._mark_notified(f"{tag}:{i}:{j}" for j in range(3))
        except Exception as e:
            errors.append(repr(e))
    ts = [threading.Thread(target=marker, args=(f"t{k}",)) for k in range(8)]
    [t.start() for t in ts]
    [t.join() for t in ts]
    nf = os.path.join(SCRATCH, "notified.json")
    check(not errors, f"8 threads marking notified: no 'dictionary changed size' error {errors[:1]}")
    n._mark_notified(["last"])
    check(len(read(nf)) == 8 * 150 * 3 + 1, "notified.json has every key")

    # ------------------------------------------------------------- C15: unfollowed record via Follows
    now = [1_800_000_000]
    clock = lambda: now[0]  # noqa: E731
    uf_path = os.path.join(SCRATCH, "unfollowed.json")
    uf = prune.Unfollowed(uf_path, log, clock=clock)
    follows = settings.Follows()
    follows.unfollowed = uf
    yt = lambda c: {"provider": "youtube", "id": c, "name": c}  # noqa: E731
    follows.add_many([yt("A"), yt("X"), yt("L"), yt("W"), yt("R"), yt("U"), {"provider": "twitch", "id": "T"}])
    check(uf.all() == {}, "following writes no note")
    for c in ("X", "L", "W", "U"):
        follows.remove("youtube", c)
    check(set(read(uf_path)) == {"youtube:X", "youtube:L", "youtube:W", "youtube:U"}, "unfollow -> noted in unfollowed.json")
    follows.add_many([yt("U")])
    check("youtube:U" not in read(uf_path), "following again clears the note")
    follows.remove("youtube", "U")
    now[0] += 20 * 86400
    follows.remove("youtube", "R")                       # unfollowed 20 days later: still in its grace
    check(read(uf_path)["youtube:R"] == now[0], "the note keeps the unfollow date")

    # --------------------------------------------------------------------- C15: the prune itself
    def make(name, data):
        path = os.path.join(SCRATCH, name)
        store.write_json(path, data)
        return path
    entry = {"x": 1}
    keys = ["youtube:A", "youtube:X", "youtube:L", "youtube:W", "youtube:R", "youtube:U", "youtube:N", "twitch:T"]
    prof = job.BackgroundJob(make("profiles.json", {"channels": {k: dict(entry) for k in keys}}))
    wiki_data = {k: dict(entry) for k in keys}
    wiki_data["twitch:T"]["page"] = wiki_data["youtube:W"]["page"] = "Talent_W"
    wiki = job.BackgroundJob(make("vtwiki.json", {"channels": wiki_data}))
    logos_path = make("talentlogos.json", {"channels": {"youtube:N": dict(entry)}})   # nothing to prune
    logos_before = raw(logos_path)
    logos = job.BackgroundJob(logos_path)
    lg = langs.Profiles(make("langs.json", {k: {"main": "ja"} for k in keys}))
    hd = {"A": {"tracked": True}, "X": {"tracked": True}, "U": {"tracked": False}, "N": {"tracked": True}}
    holo = job.BackgroundJob(make("holodex.json", {"channels": hd, "videos": {"v1": "t"}}), root=None,
                             default=lambda: {"channels": {}, "videos": {}})
    songs = job.BackgroundJob(make("songs.json", {"channels": {k: {"videos": []} for k in keys}}))
    outfits_path = make("outfits.json", {"Page_X": ["a"]})
    outfits_before = raw(outfits_path)
    follows_before = raw(settings.FOLLOWS_FILE)

    class Talents:
        links = [["youtube:A", "youtube:L"]]

        def pages(self):
            return {k: v["page"] for k, v in wiki.cache.items() if v.get("page")}

    class App:
        profiles, vtwiki, talentlogos, holodex, songs = prof, wiki, logos, holo, songs
    langs.PROFILES, real_langs = lg, langs.PROFILES
    try:
        files = prune.owners(App)
    finally:
        langs.PROFILES = real_langs

    def run():
        return prune.run(uf, follows.all, Talents(), files, log, grace_days=30)

    now[0] += 9 * 86400                                  # X / L / W / U: 29 days ago
    check(run() == {} and not [f for f in os.listdir(SCRATCH) if "before-prune" in f],
          "29 days after the unfollow: nothing pruned, no copy made")
    now[0] += 2 * 86400                                  # 31 days ago; R only 11
    prof_before = raw(os.path.join(SCRATCH, "profiles.json"))
    done = run()
    check(done.get("profiles.json") == 2 and done.get("vtwiki.json") == 2 and done.get("langs.json") == 2,
          f"31 days: X and U pruned from profiles / vtwiki / langs {done}")
    pf = read(os.path.join(SCRATCH, "profiles.json"))["channels"]
    check(set(pf) == set(keys) - {"youtube:X", "youtube:U"} and set(prof.cache) == set(pf),
          "file and the owner's copy in memory agree")
    check(done.get("songs.json") == 2 and "youtube:X" not in read(os.path.join(SCRATCH, "songs.json"))["channels"],
          "songs.json is pruned too")
    check("youtube:L" in pf and "youtube:W" in pf, "linked accounts of a still-followed talent kept (link + wiki page)")
    check("youtube:R" in pf, "unfollowed 11 days ago: kept (grace period)")
    check("youtube:N" in pf and "youtube:N" in read(os.path.join(SCRATCH, "langs.json")), "never-followed entries untouched")
    check(raw(os.path.join(SCRATCH, "profiles.before-prune.json")) == prof_before, "profiles.before-prune.json = the file as it was")
    hf = read(os.path.join(SCRATCH, "holodex.json"))
    check(set(hf["channels"]) == {"A", "U", "N"} and hf["videos"] == {"v1": "t"} and set(holo.cache["channels"]) == {"A", "U", "N"},
          "holodex: tracked X removed; untracked U, never-followed N, videos untouched")
    check(raw(logos_path) == logos_before and not os.path.exists(os.path.join(SCRATCH, "talentlogos.before-prune.json")),
          "a file with nothing to prune is not rewritten and gets no copy")
    check(raw(outfits_path) == outfits_before and raw(settings.FOLLOWS_FILE) == follows_before,
          "outfits.json and follows.json untouched")
    check(set(uf.all()) == {"youtube:L", "youtube:W", "youtube:R"}, "pruned notes removed; kept ones stay noted")
    check(sum(1 for s, lv, line in logs if "Cache clean-up: removed" in line) == 5, "one log line per changed file")
    prof._save()                                          # the owner's next save doesn't bring them back
    check("youtube:X" not in read(os.path.join(SCRATCH, "profiles.json"))["channels"], "next save doesn't resurrect pruned entries")

    # ------------------------------------------------ C15: old extension copy after two good starts
    ext = os.path.join(SCRATCH, "extensions", "uBOLite")
    os.makedirs(ext)
    os.makedirs(ext + ".backup")
    store.write_json(os.path.join(ext, "manifest.json"), {"version": "2.0"})
    rec = os.path.join(SCRATCH, "extensions-loaded.json")
    webext.loaded_fine(ext, rec, log)
    webext.loaded_fine(ext, rec, log)                     # same start: counted once
    check(os.path.isdir(ext + ".backup") and read(rec)["uBOLite"]["starts"] == 1, "first good start: .backup kept")
    webext._ok_seen.clear()                               # the next start
    store.write_json(os.path.join(ext, "manifest.json"), {"version": "2.1"})
    webext.loaded_fine(ext, rec, log)
    check(os.path.isdir(ext + ".backup") and read(rec)["uBOLite"]["starts"] == 1, "a new version starts counting again")
    webext._ok_seen.clear()
    t0 = read(rec)["uBOLite"]["since"]
    webext.loaded_fine(ext, rec, log, now=t0 + 86400)
    check(os.path.isdir(ext + ".backup") and read(rec)["uBOLite"]["starts"] == 2, "two starts but only a day: .backup kept")
    webext._ok_seen.clear()
    webext.loaded_fine(ext, rec, log, now=t0 + 8 * 86400)
    check(not os.path.exists(ext + ".backup") and os.path.isdir(ext), "two+ starts and a week with that version: .backup removed")
    store.write_json(rec, {"uBOLite": {"version": "2.1", "starts": "x", "since": True}})
    webext._ok_seen.clear()
    webext.loaded_fine(ext, rec, log)                     # a damaged record: counted from scratch, no crash
    check(read(rec)["uBOLite"]["starts"] == 1, "damaged record file: starts again, no error")
finally:
    shutil.rmtree(SCRATCH, ignore_errors=True)

print("ALL OK" if ok else "SOME CHECKS FAILED")
sys.exit(0 if ok else 1)

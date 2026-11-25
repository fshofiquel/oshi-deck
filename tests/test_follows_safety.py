"""Checks the follows.json safety nets (core/desktop/settings.py): daily backups + the size guard.

Run:  python tests/test_follows_safety.py      (no network; never touches data/follows.json -
the module's file paths are pointed at a scratch folder before anything is created)
"""
import json
import os
import shutil
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "app"))
from core.desktop import settings  # noqa: E402

REAL = os.path.abspath(settings.FOLLOWS_FILE)
SCRATCH = tempfile.mkdtemp(prefix="follows-test-")
settings.FOLLOWS_FILE = os.path.join(SCRATCH, "follows.json")
settings.BACKUP_DIR = os.path.join(SCRATCH, "backups")
assert os.path.abspath(settings.FOLLOWS_FILE) != REAL


def entries(n, prefix="c"):
    return [{"provider": "youtube", "id": f"{prefix}{i}", "name": f"{prefix}{i}"} for i in range(n)]


def write(n):
    with open(settings.FOLLOWS_FILE, "w", encoding="utf-8") as f:
        json.dump(entries(n), f)


def count(path):
    with open(path, encoding="utf-8") as f:
        return len(json.load(f))


def backups():
    return sorted(os.listdir(settings.BACKUP_DIR)) if os.path.isdir(settings.BACKUP_DIR) else []


def check(cond, msg):
    print(("ok   " if cond else "FAIL ") + msg)
    if not cond:
        raise SystemExit(1)


try:
    # backups: one per day, kept to BACKUP_KEEP, other files in the folder left alone
    write(300)
    os.makedirs(settings.BACKUP_DIR)
    open(os.path.join(settings.BACKUP_DIR, "follows-broken-20261124-220135.json"), "w").close()
    for d in range(1, 21):
        settings.backup_follows(today=f"202611{d:02d}")
    dated = [b for b in backups() if b[8:16].isdigit() and len(b) == 21]
    check(len(dated) == settings.BACKUP_KEEP, f"keeps {settings.BACKUP_KEEP} dated backups (got {len(dated)})")
    check(dated[0] == "follows-20261107.json" and dated[-1] == "follows-20261120.json", "drops the oldest ones")
    check("follows-broken-20261124-220135.json" in backups(), "leaves other files in backups/ alone")
    check(settings.backup_follows(today="20261120") is None, "second backup on the same day is skipped")

    # backup skipped when the list is much smaller than the newest backup
    write(3)
    check(settings.backup_follows(today="20261121") is None, "no backup of a tiny list over a big one")
    write(299)
    check(settings.backup_follows(today="20261121") is not None, "normal-size list is backed up")
    write(3)
    check(settings.backup_follows(today="20261122") is None, "trimmed list held back for a few days")
    check(settings.backup_follows(today="20261125") is not None, "...then backed up (the trim was meant)")

    # size guard
    shutil.rmtree(settings.BACKUP_DIR)
    write(300)
    f = settings.Follows()
    check(len(f.all()) == 300 and len(backups()) == 1, "loads the list and backs it up at start")
    check(f.remove("youtube", "c0") and count(settings.FOLLOWS_FILE) == 299, "removing one channel saves")
    f.add_many(entries(1, "new"))
    check(count(settings.FOLLOWS_FILE) == 300, "adding one channel saves")

    os.replace(settings.FOLLOWS_FILE, settings.FOLLOWS_FILE + ".hidden")   # unreadable at start
    f2 = settings.Follows()
    os.replace(settings.FOLLOWS_FILE + ".hidden", settings.FOLLOWS_FILE)
    check(len(f2.all()) == 0, "simulated failed load starts empty")
    f2.add_many(entries(1, "X"))
    check(count(settings.FOLLOWS_FILE) == 300, "guard: 1 channel does not overwrite 300")

    # damaged file: a copy is kept in backups, then saving works again
    with open(settings.FOLLOWS_FILE, "w", encoding="utf-8") as fh:
        fh.write('[{"provider": "youtube", "id": "c1"')
    f4 = settings.Follows()
    kept = [b for b in backups() if b.startswith("follows-unreadable-")]
    check(len(kept) == 1 and len(f4.all()) == 0, "damaged file is copied to backups")
    f4.add_many(entries(1, "fresh"))
    check(count(settings.FOLLOWS_FILE) == 1, "after that the new list is saved")

    # file that can't be opened (locked): nothing is ever written over it
    write(300)
    real_open = open

    def locked(path, *a, **k):
        if os.path.abspath(path) == os.path.abspath(settings.FOLLOWS_FILE):
            raise PermissionError(13, "locked")
        return real_open(path, *a, **k)
    settings.open = locked
    f5 = settings.Follows()
    del settings.open
    f5.add_many(entries(200, "y"))
    check(count(settings.FOLLOWS_FILE) == 300 and settings.Follows().all()[0]["id"] == "c0",
          "locked at start: later changes are not saved over it")

    small = os.path.join(SCRATCH, "small.json")
    settings.FOLLOWS_FILE = small
    with open(small, "w", encoding="utf-8") as fh:
        json.dump(entries(5), fh)
    f3 = settings.Follows()
    for i in range(5):
        f3.remove("youtube", f"c{i}")
    check(count(small) == 0, "short lists can still be emptied")
    print("all passed")
finally:
    shutil.rmtree(SCRATCH, ignore_errors=True)

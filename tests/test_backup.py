"""Checks the backups (core/desktop/backup.py): what goes into the zip, keys optional, pruning, schedule.

Run:  python tests/test_backup.py      (no network; a scratch data folder and backup folder)
"""
import json
import os
import shutil
import sys
import tempfile
import time
import zipfile

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "app"))
from core.desktop import backup  # noqa: E402

ok = True


def check(cond, msg):
    global ok
    print(("ok   " if cond else "FAIL ") + msg)
    ok &= bool(cond)


class Settings(dict):
    def get(self, k, d=None):
        return super().get(k, d)


scratch = tempfile.mkdtemp(prefix="backup-test-")
try:
    data = os.path.join(scratch, "data")
    out = os.path.join(scratch, "drive")
    os.makedirs(os.path.join(data, "talent-logos"))
    os.makedirs(out)
    json.dump([{"provider": "youtube", "id": "UCa"}], open(os.path.join(data, "follows.json"), "w"))
    json.dump({"youtube_api_key": "SECRET", "holodex_key": "HK", "quality": "best"}, open(os.path.join(data, "settings.json"), "w"))
    json.dump({"links": []}, open(os.path.join(data, "talents.json"), "w"))
    open(os.path.join(data, "talent-logos", "Kson.png"), "wb").write(b"png")
    open(os.path.join(data, "x-cookies.txt"), "w").write("session")             # never in a backup
    open(os.path.join(data, "holodex.json"), "w").write("{}")                   # a cache: not needed

    s = Settings(backup_dir=out, backup_keys=True)
    uploaded = []
    b = backup.Backup(s, lambda *a: None, data_dir=data)
    b.after_backup = lambda path: (uploaded.append(os.path.basename(path)), {"ok": True, "message": "uploaded"})[1]
    r = b.run("test")
    check(r["ok"] and r["file"].startswith(backup.PREFIX) and "uploaded" in r["message"], f"backup written + handed on: {r['message']}")
    z = zipfile.ZipFile(os.path.join(out, r["file"]))
    names = set(z.namelist())
    check({"follows.json", "settings.json", "talents.json", "talent-logos/Kson.png", "README.txt"} <= names, f"contents: {sorted(names)}")
    check("x-cookies.txt" not in names and "holodex.json" not in names, "no sign-in cookies, no caches")
    check(json.loads(z.read("settings.json"))["youtube_api_key"] == "" and "keys.enc" not in names,
          "keys on but no backup password: keys left out (never readable in a backup)")
    check("versions.json" in names, "data versions recorded in the backup")
    z.close()
    # with a backup password: keys only in keys.enc, encrypted
    from core.desktop import secretbox
    b.set_password("pw-test")
    check(b.has_password() and b.status()["password_set"], "backup password kept (Windows-protected)")
    time.sleep(1.1)
    os.remove(os.path.join(out, r["file"]))
    r_enc = b.run("test")
    with zipfile.ZipFile(os.path.join(out, r_enc["file"])) as ze:
        enc_names = set(ze.namelist())
        plain = json.loads(ze.read("settings.json"))
        blob = ze.read("keys.enc") if "keys.enc" in enc_names else b""
    check("keys.enc" in enc_names and plain["youtube_api_key"] == "" and b"SECRET" not in blob, "keys stored only encrypted")
    check(json.loads(secretbox.decrypt(blob, "pw-test"))["youtube_api_key"] == "SECRET", "...and readable with the password")
    os.remove(os.path.join(out, r_enc["file"]))
    b.set_password("")
    check(not b.has_password(), "password removed")
    check(uploaded and uploaded[0] == r["file"], "the after-backup hook (Drive upload) got the zip")

    s["backup_keys"] = False
    time.sleep(1.1)
    r2 = b.run("test")
    with zipfile.ZipFile(os.path.join(out, r2["file"])) as z:
        st = json.loads(z.read("settings.json"))
    check(st["youtube_api_key"] == "" and st["holodex_key"] == "" and st["quality"] == "best", "keys left out when backup_keys is off")

    # pruning: only our own old zips
    old = os.path.join(out, backup.PREFIX + "2020-01-01-0000.zip")
    other = os.path.join(out, "my-own-file.zip")
    for p in (old, other):
        open(p, "wb").write(b"x")
        os.utime(p, (time.time() - 40 * 86400,) * 2)
    b.run("test")
    check(not os.path.exists(old) and os.path.exists(other), "old backups pruned, other files in the folder untouched")

    # schedule
    now = time.time()
    b.last["time"] = now
    check(b.due(now) is None, "just backed up: nothing due")
    check(b.due(now + backup.DAILY + 1) == "daily", "a day later: daily backup due")
    os.utime(os.path.join(data, "follows.json"), (now + 10, now + 10))
    check(b.due(now + 60) is None, "changed a minute ago: wait a bit (several changes -> one backup)")
    check(b.due(now + 10 + backup.AFTER_CHANGE + 1) == "after a change", "a few minutes after a change: due")

    # no folder set: data/backups/full
    s2 = Settings(backup_dir="")
    b2 = backup.Backup(s2, lambda *a: None, data_dir=data)
    check(b2.folder() == os.path.join(data, "backups", "full") and os.path.isdir(b2.folder()), "default folder data/backups/full")
    check(b2.run("test")["ok"], "backup to the default folder")
    s3 = Settings(backup_dir=os.path.join(scratch, "missing"))
    check(not backup.Backup(s3, lambda *a: None, data_dir=data).run("test")["ok"], "a missing folder is refused, nothing written")
finally:
    shutil.rmtree(scratch, ignore_errors=True)

print("ALL OK" if ok else "SOME FAILED")
sys.exit(0 if ok else 1)

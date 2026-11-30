"""Checks Restore from backup (core/desktop/restore.py) and data versions (core/common/migrate.py) on a
scratch data folder - never the real one: checking a backup (path tricks, damaged / wrong files, size),
encrypted keys + wrong password, the settings merge (keys / paths), staging doesn't touch data, apply at
"startup" with a safety copy, logos merged, caches set aside, a failure half-way rolled back, a crash
mid-apply undone at the next start, Undo, data versions, the lock against a second copy.

Run:  python tests/test_restore.py      (~3 s - scrypt is slow on purpose)
"""
import io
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
from core.common import migrate  # noqa: E402
from core.desktop import restore, secretbox  # noqa: E402

ok = True


def check(cond, msg):
    global ok
    print(("ok   " if cond else "FAIL ") + msg)
    ok &= bool(cond)


def jread(p):
    with open(p, encoding="utf-8") as f:
        return json.load(f)


def jwrite(p, d):
    os.makedirs(os.path.dirname(p), exist_ok=True)
    with open(p, "w", encoding="utf-8") as f:
        json.dump(d, f)


def make_zip(path, files, extra=None):
    with zipfile.ZipFile(path, "w") as z:
        for n, d in files.items():
            z.writestr(n, d if isinstance(d, (bytes, str)) else json.dumps(d))
        for n, d in (extra or {}).items():
            z.writestr(n, d)
    return path


scratch = tempfile.mkdtemp(prefix="restore-test-")
try:
    data = os.path.join(scratch, "data")
    # the "current" data on this PC
    jwrite(os.path.join(data, "follows.json"), [{"provider": "youtube", "id": "UCnow"}])
    jwrite(os.path.join(data, "talents.json"), {"links": [], "unlinked": [], "talents": {}})
    jwrite(os.path.join(data, "settings.json"), {"theme": "grey", "youtube_api_key": "NOWKEY", "deepl_key": "",
                                                 "streamlink_path": "C:\\now\\streamlink.exe", "quality": "720p"})
    jwrite(os.path.join(data, "history.json"), {"version": 1, "entries": {"a": {}}})
    jwrite(os.path.join(data, "otherlive.json"), {"state": {"kick:x": {}}})
    os.makedirs(os.path.join(data, "talent-logos"))
    open(os.path.join(data, "talent-logos", "mine-since.png"), "wb").write(b"new logo")
    open(os.path.join(data, "talent-logos", "same.png"), "wb").write(b"current same")

    # a backup (from "another PC"), keys encrypted with a password
    keys = secretbox.encrypt(json.dumps({"youtube_api_key": "OLDKEY", "deepl_key": "D:fx"}).encode(), "pw1")
    bak = make_zip(os.path.join(scratch, "StreamlinkYouTubeGUI-backup-2026-01-01-0000.zip"), {
        "follows.json": [{"provider": "youtube", "id": "UCa"}, {"provider": "twitch", "id": "1"}],
        "talents.json": {"links": [["youtube:UCa", "twitch:1"]], "unlinked": [], "talents": {}},
        "graduated.json": {"marks": {}},
        "settings.json": {"theme": "black", "youtube_api_key": "", "deepl_key": "", "streamlink_path": "D:\\other\\streamlink.exe",
                          "quality": "best", "new_option": 5},
        "history.json": {"version": 1, "entries": {"b": {}, "c": {}}},
        "versions.json": {"follows.json": 1, "settings.json": 1},
        "README.txt": "x", "keys.enc": keys,
    }, extra={"talent-logos/same.png": b"backup same", "talent-logos/old.png": b"backup old",
              "../evil.txt": "x", "C:/windows/evil.dll": "x", "talent-logos/run.exe": "x", "something-else.json": "{}"})

    info = restore.inspect(bak)
    g = {x["id"]: x for x in info["groups"]}
    check(info["ok"] and g["follows"]["summary"] == "2 followed channels, 1 talent links" and g["logos"]["summary"] == "2 logos",
          f"inspect: groups + counts ({g['follows']['summary']}, {g['logos']['summary']})")
    check(set(info["ignored"]) >= {"../evil.txt", "C:/windows/evil.dll", "talent-logos/run.exe", "something-else.json"},
          "path tricks, programs and unknown files ignored")
    check(info["keys_encrypted"] and not info["has_keys"], "encrypted keys found; no plain keys in its settings")
    bad = make_zip(os.path.join(scratch, "bad.zip"), {"follows.json": "{not json", "talents.json": [1, 2]})
    bi = restore.inspect(bad)
    check(not bi["ok"] and len(bi["bad"]) == 2, f"damaged / wrong-shape files aren't offered ({bi['bad']})")
    check(not restore.inspect(os.path.join(scratch, "nope.zip"))["ok"], "a missing / non-zip file is refused")

    # staging touches nothing in data/
    before = jread(os.path.join(data, "follows.json"))
    r = restore.stage(bak, data, ["follows", "settings", "history", "logos"], restore_keys=True, password="wrong")
    check(not r["ok"] and "password" in r["error"] and not os.path.exists(os.path.join(data, restore.PENDING)),
          "wrong password: refused before anything is staged")
    r = restore.stage(bak, data, ["follows", "settings", "history", "logos"], restore_keys=True, password="pw1")
    check(r["ok"] and jread(os.path.join(data, "follows.json")) == before and restore.pending(data)["state"] == "staged",
          "staged: data/ untouched until the next start")

    # apply at the next start
    res = restore.apply_pending(data)
    check(res and res["ok"], f"applied: {res}")
    check([f["id"] for f in jread(os.path.join(data, "follows.json"))] == ["UCa", "1"], "follows restored")
    st = jread(os.path.join(data, "settings.json"))
    check(st["theme"] == "black" and st["quality"] == "best" and st["new_option"] == 5, "settings from the backup")
    check(st["streamlink_path"] == "C:\\now\\streamlink.exe", "this PC's paths kept")
    check(st["youtube_api_key"] == "OLDKEY" and st["deepl_key"] == "D:fx", "keys restored (ticked + password) from the encrypted part")
    logos = os.path.join(data, "talent-logos")
    check(open(os.path.join(logos, "mine-since.png"), "rb").read() == b"new logo" and open(os.path.join(logos, "old.png"), "rb").read() == b"backup old"
          and open(os.path.join(logos, "same.png"), "rb").read() == b"backup same", "logos merged: own newer logo kept, backup's added")
    check(not os.path.exists(os.path.join(data, "otherlive.json")), "caches tied to follows set aside")
    last = restore.last_restore(data)
    safety = last["safety"]
    check(os.path.isfile(os.path.join(safety, "follows.json")) and os.path.isfile(os.path.join(safety, "otherlive.json"))
          and open(os.path.join(safety, "talent-logos", "same.png"), "rb").read() == b"current same", "safety copy has everything that changed")
    check(not os.path.exists(os.path.join(data, restore.PENDING)) and migrate.read_versions(data).get("follows.json") == 1,
          "pending removed, versions recorded")

    # keys NOT ticked: current keys stay; blank never replaces
    jwrite(os.path.join(data, "settings.json"), {"youtube_api_key": "NOWKEY", "theme": "grey"})
    restore.stage(bak, data, ["settings"], restore_keys=False)
    restore.apply_pending(data)
    st = jread(os.path.join(data, "settings.json"))
    check(st["youtube_api_key"] == "NOWKEY" and st["theme"] == "black", "keys not ticked: this PC's keys stay")
    restore.stage(bak, data, ["settings"], restore_paths=True)
    restore.apply_pending(data)
    check(jread(os.path.join(data, "settings.json"))["streamlink_path"] == "D:\\other\\streamlink.exe", "paths restored when ticked")

    # Undo: back to what it was before the last restore
    jwrite(os.path.join(data, "settings.json"), {"marker": "before"})
    restore.stage(bak, data, ["settings"])
    restore.apply_pending(data)
    check(jread(os.path.join(data, "settings.json")).get("marker") == "before", "merge keeps unrelated current settings")
    jwrite(os.path.join(data, "settings.json"), {"marker": "before2"})
    restore.stage(bak, data, ["settings", "follows"])
    restore.apply_pending(data)
    u = restore.stage_undo(data)
    res = restore.apply_pending(data)
    check(u["ok"] and res["ok"] and jread(os.path.join(data, "settings.json")) == {"marker": "before2"}
          and [f["id"] for f in jread(os.path.join(data, "follows.json"))] == ["UCa", "1"],
          f"Undo puts back exactly what was there ({u}, {res}, {jread(os.path.join(data, 'settings.json'))})")
    check(not restore.stage_undo(data)["ok"], "an undo can't be undone again")

    # a failure half-way: everything rolled back, the restore parked as failed
    jwrite(os.path.join(data, "follows.json"), [{"provider": "youtube", "id": "UCkeep"}])
    jwrite(os.path.join(data, "settings.json"), {"keep": True})
    restore.stage(bak, data, ["follows", "settings"])
    real = restore._replace
    calls = {"n": 0}

    def flaky(src, dst, tries=5):
        calls["n"] += 1
        if calls["n"] == 3:
            raise PermissionError("locked by antivirus")
        real(src, dst, tries=1)
    restore._replace = flaky
    res = restore.apply_pending(data)
    restore._replace = real
    check(not res["ok"] and "nothing was changed" in res["message"], f"failure half-way reported: {res['message'][:70]}")
    check([f["id"] for f in jread(os.path.join(data, "follows.json"))] == ["UCkeep"] and jread(os.path.join(data, "settings.json")) == {"keep": True},
          "...and everything rolled back")
    check(restore.pending(data)["state"] == "failed" and restore.apply_pending(data)["ok"] is False, "parked as failed (not retried every start)")
    check(restore.retry(data)["ok"] and restore.apply_pending(data)["ok"], "Try again works")

    # a crash mid-apply (the app died): undone at the next start, then applied
    jwrite(os.path.join(data, "follows.json"), [{"provider": "youtube", "id": "UCcrash"}])
    restore.stage(bak, data, ["follows"])
    m = restore.pending(data)
    safety = os.path.join(data, "backups", "before-restore-crash")
    os.makedirs(safety, exist_ok=True)
    shutil.copy2(os.path.join(data, "follows.json"), os.path.join(safety, "follows.json"))
    jwrite(os.path.join(data, "follows.json"), [{"half": "written"}])      # what the crash left
    m.update(state="applying", safety=safety, journal=[{"target": "follows.json", "existed": True}])
    jwrite(os.path.join(data, restore.PENDING, "restore.json"), m)
    res = restore.apply_pending(data)
    check(res["ok"] and [f["id"] for f in jread(os.path.join(data, "follows.json"))] == ["UCa", "1"], "crash mid-apply: rolled back, then applied")

    # a second copy of the app while one applies (a live process holds the lock)
    import subprocess
    restore.stage(bak, data, ["follows"])
    other = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(30)"])
    open(os.path.join(data, restore.PENDING, ".lock"), "w").write(str(other.pid))
    res = restore.apply_pending(data)
    check(not res["ok"] and "another copy" in res["message"] and restore.pending(data)["state"] == "staged", "the lock keeps a second (live) copy out")
    other.kill(); other.wait()
    res = restore.apply_pending(data)
    check(res["ok"], "a lock left by a copy that's gone (crash) doesn't block the restore")

    # it had finished, but the app stopped before tidying up: tidied, NOT rolled back
    jwrite(os.path.join(data, "follows.json"), [{"provider": "youtube", "id": "UCdone"}])
    restore.stage(bak, data, ["follows"])
    m = restore.pending(data)
    m.update(state="done", message="Restored", safety=os.path.join(data, "backups", "x"), last={"time": 1, "kind": "restore", "source": "s", "safety": "", "changes": [], "undone": False})
    jwrite(os.path.join(data, restore.PENDING, "restore.json"), m)
    res = restore.apply_pending(data)
    check(res["ok"] and [f["id"] for f in jread(os.path.join(data, "follows.json"))] == ["UCdone"] and restore.pending(data) is None,
          "finished but not tidied: tidied up, nothing rolled back")

    # a rollback that can't put a file back says so (and isn't retried over the half state)
    restore.stage(bak, data, ["follows", "settings"])
    real = restore._replace
    calls = {"n": 0}

    def breaks(src, dst, tries=5):
        calls["n"] += 1
        if calls["n"] >= 3:
            raise PermissionError("locked")
        real(src, dst, tries=1)
    restore._replace = breaks
    res = restore.apply_pending(data)
    restore._replace = real
    check(not res["ok"] and "couldn't be put back" in res["message"] and restore.pending(data)["state"] == "rollback-failed",
          "a failed rollback is reported honestly and parked")
    restore.cancel(data)

    # a failed attempt removes its own (unneeded) safety folder
    n_before = len([d for d in os.listdir(os.path.join(data, "backups")) if d.startswith("before-restore-")])
    restore.stage(bak, data, ["follows"])
    restore._replace = lambda *a, **k: (_ for _ in ()).throw(PermissionError("locked"))
    res = restore.apply_pending(data)
    restore._replace = real
    n_after = len([d for d in os.listdir(os.path.join(data, "backups")) if d.startswith("before-restore-")])
    check(not res["ok"] and n_after == n_before and restore.pending(data).get("keys") == {}, "failed attempt: no leftover safety folder, no keys kept")
    restore.cancel(data)

    # crafted backups
    evil = json.loads(secretbox.encrypt(b"{}", "pw"))
    evil["n"] = 2 ** 30
    try:
        secretbox.decrypt(json.dumps(evil).encode(), "pw")
        check(False, "huge scrypt parameters refused")
    except secretbox.WrongPassword:
        check(False, "huge scrypt parameters refused")
    except ValueError:
        check(True, "huge scrypt parameters refused (no memory blow-up)")
    notdict = make_zip(os.path.join(scratch, "nd.zip"), {"settings.json": {"theme": "x"}, "keys.enc": secretbox.encrypt(b"[1,2]", "pw")})
    r = restore.stage(notdict, data, ["settings"], restore_keys=True, password="pw")
    check(not r["ok"] and "damaged" in r["error"], "keys that aren't an object are refused")
    check(restore.pending(data) is None, "cancel drops an unapplied restore")
    check(restore.apply_pending(data) is None, "nothing pending: nothing happens")

    # data versions
    d2 = os.path.join(scratch, "d2")
    jwrite(os.path.join(d2, "talents.json"), {"links": []})
    jwrite(os.path.join(d2, "versions.json"), {"talents.json": 1})
    steps = {"talents.json": [(2, lambda d: dict(d, upgraded=d.get("upgraded", 0) + 1))]}
    msgs = migrate.run(d2, migrations=steps, current={"talents.json": 2})
    check(jread(os.path.join(d2, "talents.json"))["upgraded"] == 1 and migrate.read_versions(d2)["talents.json"] == 2 and msgs,
          "upgrade runs once, version recorded")
    migrate.run(d2, migrations=steps, current={"talents.json": 2})
    check(jread(os.path.join(d2, "talents.json"))["upgraded"] == 1, "...and not again")
    check(os.listdir(os.path.join(d2, "backups", "before-upgrade")), "a copy was kept before upgrading")
    jwrite(os.path.join(d2, "talents.json"), {"links": []})
    jwrite(os.path.join(d2, "versions.json"), {"talents.json": 1})
    msgs = migrate.run(d2, migrations={"talents.json": [(2, lambda d: 1 / 0)]}, current={"talents.json": 2})
    check(jread(os.path.join(d2, "talents.json")) == {"links": []} and migrate.read_versions(d2)["talents.json"] == 1 and "left as it was" in msgs[0],
          "a failing upgrade leaves the file as it was")
    # the real startup order in main.py: old copy gone -> single instance -> restore -> upgrades -> App()
    import ast
    src = open(os.path.join(HERE, "..", "app", "main.py"), encoding="utf-8").read()
    fn = next(f for f in ast.walk(ast.parse(src)) if isinstance(f, ast.FunctionDef) and f.name == "main")
    order = {}
    for node in ast.walk(fn):
        if isinstance(node, ast.Call):
            name = ast.unparse(node.func)
            for key in ("_wait_for_exit", "system.send_to_running", "restore.apply_pending", "migrate.run", "App", "Settings", "Follows"):
                if name == key and key not in order:
                    order[key] = node.lineno
    seq = ["_wait_for_exit", "system.send_to_running", "restore.apply_pending", "migrate.run", "App"]
    check(all(k in order for k in seq) and [order[k] for k in seq] == sorted(order[k] for k in seq)
          and "Settings" not in order and "Follows" not in order,
          f"main(): wait -> single instance -> restore -> upgrades -> App(), nothing loads data before ({order})")
    rsrc = open(os.path.join(HERE, "..", "app", "core", "desktop", "restore.py"), encoding="utf-8").read()
    calls = {ast.unparse(c.func) for c in ast.walk(ast.parse(rsrc)) if isinstance(c, ast.Call)}
    check(not calls & {"Settings", "Follows"}, "the restore module never constructs Settings / Follows (they write)")
finally:
    shutil.rmtree(scratch, ignore_errors=True)

print("ALL OK" if ok else "SOME FAILED")
sys.exit(0 if ok else 1)

"""Restore from backup (docs/plan-step3-restore.md). Three steps:

inspect(zip)  - check a backup and say what's in it (no writes).
stage(...)    - while the app runs: copy the chosen parts into data/restore-pending/ with restore.json.
                data/ itself isn't touched (the running app would overwrite it anyway).
apply_pending(data_dir) - at the next start, in main(), after the old app has exited and before anything
                loads data: safety copy of everything about to change (data/backups/before-restore-<time>/),
                then each change written next to its target and swapped in, every step recorded in
                restore.json ("applying") so a crash mid-way is rolled back at the next start. Any failure
                rolls everything back and keeps the pending restore. Success: data/restore-last.json
                (for the "Restored ... Undo" banner).
stage_undo(data_dir) - the same, from the last safety copy.

This module only imports DATA_DIR-free helpers: it never constructs Settings() / Follows() (they write).
"""
import io
import json
import os
import re
import shutil
import time
import zipfile

PENDING = "restore-pending"
LAST = "restore-last.json"
GROUPS = [   # id, label, files, folders
    ("follows", "Follows & talents", ["follows.json", "talents.json", "graduated.json", "newchannels.json", "oshi.json"], []),
    ("settings", "Settings", ["settings.json"], []),
    ("history", "Watch history & progress", ["history.json", "progress.json"], []),
    ("notified", "Notification memory", ["notified.json"], []),
    ("logos", "Your own logos", [], ["talent-logos", "group-logos"]),
]
FILES = {f for g in GROUPS for f in g[2]}
FOLDERS = {d for g in GROUPS for d in g[3]}
IMAGE_EXT = (".png", ".jpg", ".jpeg", ".webp", ".gif", ".svg")
LIST_FILES = {"follows.json"}                     # a list; every other data file is an object
# caches tied to the follow list: set aside (into the safety copy) when follows are restored - re-fetched
STALE_CACHES = ["otherlive.json", "avatars.json", "talentlogos.json", "profiles.json", "posts.json", "tweets.json"]
PATH_KEYS = ("streamlink_path", "player_path", "ytdlp_path", "cookies_path", "backup_dir", "window", "chat_dock",
             "chat_window", "video_window", "run_at_startup", "start_minimized")
SECRET_KEYS = ("youtube_api_key", "holodex_key", "deepl_key", "gdrive_client_id", "gdrive_client_secret")
MAX_FILE = 50 * 1024 * 1024
MAX_TOTAL = 200 * 1024 * 1024
KEEP_SAFETY = 5
LOCK_STALE = 600


class RestoreError(Exception):
    pass


# ------------------------------------------------------------------------------------------- inspect
def _clean_name(name):
    """A zip entry name if it's safe and one of ours: "follows.json" / "talent-logos/x.png"; else None."""
    n = name.replace("\\", "/")
    if not n or n.startswith("/") or ":" in n or any(p in ("..", "") for p in n.split("/")):
        return None
    parts = n.split("/")
    if len(parts) == 1 and n in FILES | {"versions.json", "keys.enc", "README.txt"}:
        return n
    if len(parts) == 2 and parts[0] in FOLDERS and parts[1].lower().endswith(IMAGE_EXT):
        return n
    return None


def _shape_ok(name, data):
    return isinstance(data, list) if name in LIST_FILES else isinstance(data, dict)


def inspect(zip_path):
    """-> {"ok", "error", "date", "groups": [{id, label, files, summary, available}], "has_keys" (plain keys
    in settings.json), "keys_encrypted" (keys.enc), "versions", "ignored": [names], "bad": [names]}"""
    out = {"ok": False, "error": "", "date": None, "groups": [], "has_keys": False, "keys_encrypted": False,
           "versions": {}, "ignored": [], "bad": []}
    try:
        zf = zipfile.ZipFile(zip_path)
    except (OSError, zipfile.BadZipFile) as e:
        out["error"] = f"Not a readable backup ({e.__class__.__name__})"
        return out
    with zf:
        good, total, dates = {}, 0, []
        for info in zf.infolist():
            if info.is_dir():
                continue
            name = _clean_name(info.filename)
            if not name:
                out["ignored"].append(info.filename)
                continue
            if info.file_size > MAX_FILE:
                out["bad"].append(f"{name} (too big)")
                continue
            total += info.file_size
            if total > MAX_TOTAL:
                out["error"] = "This backup is too big to be one of the app's backups"
                return out
            good[name] = info
            dates.append(time.mktime(info.date_time + (0, 0, -1)))
        parsed = {}
        for name in [n for n in good if n.endswith(".json")]:
            try:
                data = json.loads(zf.read(good[name]).decode("utf-8"))
            except (ValueError, UnicodeDecodeError):
                out["bad"].append(f"{name} (damaged)")
                continue
            if name == "versions.json":
                out["versions"] = {k: int(v) for k, v in data.items() if isinstance(v, int)} if isinstance(data, dict) else {}
                continue
            if not _shape_ok(name, data):
                out["bad"].append(f"{name} (not the expected content)")
                continue
            parsed[name] = data
        out["keys_encrypted"] = "keys.enc" in good
        st = parsed.get("settings.json") or {}
        out["has_keys"] = any(str(st.get(k) or "").strip() for k in SECRET_KEYS)
        for gid, label, files, folders in GROUPS:
            have = [f for f in files if f in parsed]
            logos = [n for n in good if n.split("/")[0] in folders]
            summary = _summary(gid, parsed, logos)
            out["groups"].append({"id": gid, "label": label, "files": have + logos, "summary": summary,
                                  "available": bool(have or logos)})
        out["date"] = max(dates) if dates else None
        out["ok"] = any(g["available"] for g in out["groups"])
        if not out["ok"] and not out["error"]:
            out["error"] = "Nothing in this file can be restored"
    return out


def _summary(gid, parsed, logos):
    if gid == "follows":
        f = parsed.get("follows.json")
        t = parsed.get("talents.json") or {}
        links = t.get("links") if isinstance(t, dict) else None
        bits = []
        if isinstance(f, list):
            bits.append(f"{len(f)} followed channels")
        if isinstance(links, list):
            bits.append(f"{len(links)} talent links")
        return ", ".join(bits)
    if gid == "history":
        h = parsed.get("history.json") or {}
        n = len(h.get("entries") or {}) if isinstance(h, dict) else 0
        return f"{n} past streams" if n else ""
    if gid == "logos":
        return f"{len(logos)} logos" if logos else ""
    return ""


# --------------------------------------------------------------------------------------------- stage
def _free_space_ok(path, need):
    try:
        return shutil.disk_usage(path).free > need + 50 * 1024 * 1024
    except OSError:
        return True


def _write_json(path, data):
    with open(path + ".tmp", "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=1)
    os.replace(path + ".tmp", path)


def stage(zip_path, data_dir, groups, restore_paths=False, restore_keys=False, password="", source=""):
    """Copy the chosen groups of a backup into data/restore-pending/ (applied at the next start).
    -> {"ok", "error"}. A wrong / missing password for keys is an error before anything is staged."""
    info = inspect(zip_path)
    if not info["ok"]:
        return {"ok": False, "error": info["error"]}
    chosen = [g for g in info["groups"] if g["id"] in groups and g["available"]]
    if not chosen:
        return {"ok": False, "error": "Choose something to restore"}
    keys = {}
    with zipfile.ZipFile(zip_path) as zf:
        names = {(_clean_name(i.filename) or ""): i for i in zf.infolist()}
        if restore_keys and any(g["id"] == "settings" for g in chosen):
            if "keys.enc" in names:
                from core.desktop import secretbox
                try:
                    keys = json.loads(secretbox.decrypt(zf.read(names["keys.enc"]), password).decode("utf-8"))
                    if not isinstance(keys, dict):
                        return {"ok": False, "error": "The encrypted keys in this backup are damaged"}
                except secretbox.WrongPassword:
                    return {"ok": False, "error": "Wrong backup password - the keys can't be read"}
                except ValueError as e:
                    return {"ok": False, "error": str(e)}
        need = sum(names[n].file_size for g in chosen for n in g["files"] if n in names) * 3
        if not _free_space_ok(data_dir, need):
            return {"ok": False, "error": "Not enough free disk space for a safe restore"}
        pend = os.path.join(data_dir, PENDING)
        shutil.rmtree(pend, ignore_errors=True)          # a newer choice replaces an earlier, unapplied one
        os.makedirs(pend)
        ops = []
        for g in chosen:
            for n in g["files"]:
                src = os.path.join(pend, "files", *n.split("/"))
                os.makedirs(os.path.dirname(src), exist_ok=True)
                with open(src, "wb") as f:
                    f.write(zf.read(names[n]))
                if n == "settings.json":
                    ops.append({"op": "settings", "target": n, "source": "files/settings.json"})
                else:
                    ops.append({"op": "write", "target": n, "source": "files/" + n})
        if any(g["id"] == "follows" for g in chosen):
            ops += [{"op": "aside", "target": c} for c in STALE_CACHES]
    manifest = {"state": "staged", "kind": "restore", "created": time.time(), "source": source or os.path.basename(zip_path),
                "backup_date": info["date"], "groups": [g["id"] for g in chosen], "ops": ops,
                "restore_paths": bool(restore_paths), "restore_keys": bool(restore_keys), "keys": keys,
                "versions": {n: int(info["versions"].get(n, 1)) for g in chosen for n in g["files"] if n in FILES},
                "journal": [], "error": ""}
    _write_json(os.path.join(pend, "restore.json"), manifest)
    return {"ok": True, "error": ""}


def last_restore(data_dir):
    try:
        with open(os.path.join(data_dir, LAST), encoding="utf-8") as f:
            d = json.load(f)
        return d if isinstance(d, dict) else None
    except (OSError, ValueError):
        return None


def pending(data_dir):
    try:
        with open(os.path.join(data_dir, PENDING, "restore.json"), encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return None


def retry(data_dir):
    """A failed restore (parked with its error): try it again at the next start."""
    p = os.path.join(data_dir, PENDING, "restore.json")
    m = pending(data_dir)
    if not m or m.get("state") != "failed":
        return {"ok": False, "error": "There's no failed restore to try again"}
    m.update(state="staged", error="")
    _write_json(p, m)
    return {"ok": True, "error": ""}


def cancel(data_dir):
    """Drop a restore that wasn't applied (staged or failed) - nothing in data/ was changed by it."""
    m = pending(data_dir)
    if m and m.get("state") == "applying":
        return {"ok": False, "error": "A restore is being applied"}
    shutil.rmtree(os.path.join(data_dir, PENDING), ignore_errors=True)
    return {"ok": True, "error": ""}


def stage_undo(data_dir):
    """Undo the last restore: puts back the safety copy taken before it (applied at the next start)."""
    last = last_restore(data_dir)
    if not last or last.get("undone") or not os.path.isdir(last.get("safety") or ""):
        return {"ok": False, "error": "There's no restore to undo"}
    safety = last["safety"]
    ops = []
    for e in last.get("changes") or []:
        t = e["target"]
        if e.get("existed"):
            ops.append({"op": "write", "target": t, "source": os.path.join(safety, *t.split("/")), "abs": True})
        else:
            ops.append({"op": "delete", "target": t})
    pend = os.path.join(data_dir, PENDING)
    shutil.rmtree(pend, ignore_errors=True)
    os.makedirs(pend)
    _write_json(os.path.join(pend, "restore.json"), {
        "state": "staged", "kind": "undo", "created": time.time(), "source": "the copy from before the last restore",
        "backup_date": last.get("time"), "groups": last.get("groups") or [], "ops": ops, "restore_paths": True,
        "restore_keys": True, "keys": {}, "versions": last.get("old_versions") or {}, "journal": [], "error": ""})
    return {"ok": True, "error": ""}


# --------------------------------------------------------------------------------------------- apply
def _replace(src, dst, tries=5):
    """os.replace with a few retries (antivirus / the indexer may hold a file for a moment)."""
    for i in range(tries):
        try:
            os.replace(src, dst)
            return
        except PermissionError:
            if i == tries - 1:
                raise
            time.sleep(0.4 * (i + 1))


def _merged_settings(data_dir, backup_path, m):
    try:
        with open(os.path.join(data_dir, "settings.json"), encoding="utf-8") as f:
            cur = json.load(f)
    except (OSError, ValueError):
        cur = {}
    with open(backup_path, encoding="utf-8") as f:
        bak = json.load(f)
    out = dict(cur if isinstance(cur, dict) else {})
    for k, v in (bak if isinstance(bak, dict) else {}).items():
        if k in PATH_KEYS and not m.get("restore_paths"):
            continue
        if k in SECRET_KEYS:
            if m.get("restore_keys") and str(v or "").strip():
                out[k] = v
            continue
        out[k] = v
    if m.get("restore_keys"):
        for k, v in (m.get("keys") or {}).items():
            if k in SECRET_KEYS and str(v or "").strip():
                out[k] = v
    return out


def _rollback(data_dir, m):
    """Put back everything the journal says was changed (newest first). -> [what couldn't be put back]"""
    failed = []
    for e in reversed(m.get("journal") or []):
        target = os.path.join(data_dir, *e["target"].split("/"))
        try:
            if e.get("existed"):
                tmp = target + ".rollback"
                shutil.copy2(os.path.join(m["safety"], *e["target"].split("/")), tmp)
                _replace(tmp, target)
            elif os.path.exists(target):
                os.remove(target)
        except OSError as err:
            if not _unchanged(target, m["safety"], e):     # e.g. the swap itself had failed: nothing to put back
                failed.append(f"{e['target']} ({err.__class__.__name__})")
    if not failed:
        m["journal"] = []
    return failed


def _unchanged(target, safety, e):
    """Is the file as it was before the restore (same bytes as its safety copy / still missing)?"""
    try:
        if not e.get("existed"):
            return not os.path.exists(target)
        with open(target, "rb") as a, open(os.path.join(safety, *e["target"].split("/")), "rb") as b:
            return a.read() == b.read()
    except OSError:
        return False


def _prune_safety(data_dir, keep_path):
    base = os.path.join(data_dir, "backups")
    try:
        dirs = sorted(d for d in os.listdir(base) if d.startswith("before-restore-"))
    except OSError:
        return
    for d in dirs[:-KEEP_SAFETY]:
        p = os.path.join(base, d)
        if os.path.normcase(os.path.abspath(p)) != os.path.normcase(os.path.abspath(keep_path or "")):
            shutil.rmtree(p, ignore_errors=True)


def _pid_alive(pid):
    try:
        import ctypes
        h = ctypes.windll.kernel32.OpenProcess(0x00100000, False, int(pid))      # SYNCHRONIZE
        if not h:
            return False
        try:
            return ctypes.windll.kernel32.WaitForSingleObject(h, 0) == 0x102     # WAIT_TIMEOUT = still running
        finally:
            ctypes.windll.kernel32.CloseHandle(h)
    except Exception:
        return False


def _lock_held(lock):
    """Another copy of the app (a live process) is applying right now."""
    try:
        with open(lock, encoding="utf-8") as f:
            pid = int((f.read() or "0").strip() or 0)
    except (OSError, ValueError):
        return False
    return pid != os.getpid() and pid > 0 and _pid_alive(pid)


def _finish(data_dir, m, man_path, pend):
    """The last steps of a successful apply (also re-run at the next start if the app stopped in between)."""
    try:
        _write_json(os.path.join(data_dir, LAST), m["last"])
    except OSError:
        pass
    shutil.rmtree(pend, ignore_errors=True)
    _prune_safety(data_dir, m.get("safety"))


def apply_pending(data_dir, log=None):
    """Called by main() before anything loads data. -> None (nothing pending) or {"ok", "message", "kind"}.
    Never raises (main() also guards it)."""
    pend = os.path.join(data_dir, PENDING)
    man_path = os.path.join(pend, "restore.json")
    m = pending(data_dir)
    if m is None:
        return None
    if not isinstance(m, dict):
        return {"ok": False, "kind": "restore", "message": "The waiting restore is damaged - it was not applied"}
    lock = os.path.join(pend, ".lock")
    if _lock_held(lock):
        return {"ok": False, "kind": m.get("kind"), "message": "A restore is being applied by another copy of the app"}
    try:
        with open(lock, "w", encoding="utf-8") as f:
            f.write(str(os.getpid()))
    except OSError as e:
        return {"ok": False, "kind": m.get("kind"), "message": f"Couldn't start the restore ({e})"}
    try:
        return _apply(data_dir, m, man_path, pend)
    except Exception as e:                         # anything unexpected: never stop the app from starting
        return {"ok": False, "kind": m.get("kind"), "message": f"The restore couldn't be applied ({e.__class__.__name__}: {e})"}
    finally:
        try:
            os.remove(lock)
        except OSError:
            pass


def _apply(data_dir, m, man_path, pend):
    kind = m.get("kind")
    if m.get("state") == "done":                     # it had finished; the app stopped before tidying up
        _finish(data_dir, m, man_path, pend)
        return {"ok": True, "kind": kind, "message": m.get("message") or "Restored"}
    if m.get("state") == "applying":                 # the app stopped mid-way last time: undo that first
        failed = _rollback(data_dir, m)
        if failed:
            m.update(state="rollback-failed", error="Couldn't put back: " + ", ".join(failed))
            _write_json(man_path, m)
            return {"ok": False, "kind": kind, "message": f"An interrupted restore couldn't be fully undone ({', '.join(failed)}). "
                                                          f"Your previous files are in {m.get('safety')}"}
        m["state"] = "staged"
        _write_json(man_path, m)
    if m.get("state") != "staged":
        return {"ok": False, "kind": kind, "message": m.get("error") or "The restore couldn't be applied"}

    stamp, n = time.strftime("before-restore-%Y%m%d-%H%M%S"), 0
    while True:                                      # a folder of its own, always new
        safety = os.path.join(data_dir, "backups", stamp + (f"-{n}" if n else ""))
        try:
            os.makedirs(safety)
            break
        except FileExistsError:
            n += 1
    m.update(state="applying", safety=safety, journal=[])
    _write_json(man_path, m)
    from core.common import migrate
    old_versions = migrate.read_versions(data_dir)
    versions = dict(old_versions)
    versions.update(m.get("versions") or {})
    ops = list(m["ops"]) + [{"op": "versions"}]      # the versions record is part of the restore (and its Undo)
    try:
        for op in ops:
            rel = "versions.json" if op["op"] == "versions" else op["target"]
            target = os.path.join(data_dir, *rel.split("/"))
            existed = os.path.exists(target)
            if existed:                              # the safety copy, before anything changes
                keep = os.path.join(safety, *rel.split("/"))
                os.makedirs(os.path.dirname(keep), exist_ok=True)
                shutil.copy2(target, keep)
            m["journal"].append({"target": rel, "existed": existed})
            _write_json(man_path, m)                 # recorded before the change: a crash can be undone
            if op["op"] in ("delete", "aside"):
                if existed:
                    os.remove(target)
                continue
            os.makedirs(os.path.dirname(target), exist_ok=True)
            tmp = target + ".restore-tmp"
            if op["op"] == "versions":
                with open(tmp, "w", encoding="utf-8") as f:
                    json.dump(versions, f, indent=1)
            elif op["op"] == "settings":
                src = os.path.join(pend, *op["source"].split("/"))
                with open(tmp, "w", encoding="utf-8") as f:
                    json.dump(_merged_settings(data_dir, src, m), f, ensure_ascii=False, indent=2)
            else:
                src = op["source"] if op.get("abs") else os.path.join(pend, *op["source"].split("/"))
                shutil.copy2(src, tmp)
            _replace(tmp, target)
    except Exception as e:
        failed = _rollback(data_dir, m)
        m["keys"] = {}                               # decrypted keys don't stay on disk in a parked restore
        if failed:
            m.update(state="rollback-failed", error="Couldn't put back: " + ", ".join(failed))
            _write_json(man_path, m)
            return {"ok": False, "kind": kind, "message": f"The restore failed ({e}) and some files couldn't be put back "
                                                          f"({', '.join(failed)}). Your previous files are in {safety}"}
        m.update(state="failed", error=f"{e.__class__.__name__}: {e}" + (" - the keys need choosing the backup again" if m.get("restore_keys") else ""))
        _write_json(man_path, m)
        shutil.rmtree(safety, ignore_errors=True)    # nothing was changed: this attempt's copy isn't needed
        return {"ok": False, "kind": kind, "message": f"The restore couldn't be applied, nothing was changed ({e})"}
    what = "Undid the last restore" if kind == "undo" else f"Restored from {m.get('source')}"
    m.update(state="done", keys={}, message=what, last={
        "time": time.time(), "kind": kind, "source": m.get("source"), "backup_date": m.get("backup_date"),
        "groups": m.get("groups"), "safety": safety, "changes": list(m["journal"]), "old_versions": old_versions,
        "undone": kind == "undo", "seen": False})
    _write_json(man_path, m)                         # done: from here on a stop only skips the tidy-up
    _finish(data_dir, m, man_path, pend)
    return {"ok": True, "kind": kind, "message": what}

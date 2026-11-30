"""Data versions: upgrades a data file's format once, at startup, with a copy kept first.

data/versions.json (separate from the files, which keep their shape): {"follows.json": 1, ...}.
A known file not listed is today's format = version 1 (when this was added, nothing needed upgrading).
MIGRATIONS[file] = [(to_version, fn(data) -> data), ...] in order; each step must be safe to run twice.

run(data_dir) - called by main() after a pending restore was applied and before anything loads data:
for each file older than CURRENT: copy to data/backups/before-upgrade/<file>.v<old> (newest 3 per file),
upgrade step by step, write .tmp + swap, then record the version. A failing upgrade leaves the file as it
was (the app starts anyway and the message is returned for the Log).
"""
import json
import os
import shutil
import time

KNOWN = ["follows.json", "talents.json", "graduated.json", "newchannels.json", "oshi.json", "settings.json", "history.json",
         "progress.json", "notified.json"]
CURRENT = {f: 1 for f in KNOWN}
MIGRATIONS = {}                # e.g. "talents.json": [(2, upgrade_talents_v2)]
KEEP_COPIES = 3


def versions_path(data_dir):
    return os.path.join(data_dir, "versions.json")


def read_versions(data_dir):
    try:
        with open(versions_path(data_dir), encoding="utf-8") as f:
            v = json.load(f)
        return {k: int(n) for k, n in v.items()} if isinstance(v, dict) else {}
    except (OSError, ValueError, TypeError):
        return {}


def write_versions(data_dir, versions):
    p = versions_path(data_dir)
    with open(p + ".tmp", "w", encoding="utf-8") as f:
        json.dump(versions, f, indent=1)
    os.replace(p + ".tmp", p)


def _keep_copy(data_dir, name, ver):
    folder = os.path.join(data_dir, "backups", "before-upgrade")
    os.makedirs(folder, exist_ok=True)
    shutil.copy2(os.path.join(data_dir, name), os.path.join(folder, f"{name}.v{ver}.{int(time.time())}"))
    mine = sorted(n for n in os.listdir(folder) if n.startswith(name + ".v"))
    for n in mine[:-KEEP_COPIES]:
        try:
            os.remove(os.path.join(folder, n))
        except OSError:
            pass


def run(data_dir, migrations=None, current=None):
    """-> [messages] (upgrades done / failed). Never raises."""
    migrations = MIGRATIONS if migrations is None else migrations
    current = CURRENT if current is None else current
    msgs = []
    try:
        versions = read_versions(data_dir)
    except Exception:
        versions = {}
    changed = False
    for name, target in current.items():
        path = os.path.join(data_dir, name)
        if not os.path.isfile(path):
            continue
        have = versions.get(name, 1)
        if have >= target:
            if name not in versions:
                versions[name] = have
                changed = True
            continue
        try:
            with open(path, encoding="utf-8") as f:
                data = json.load(f)
            _keep_copy(data_dir, name, have)
            for to, fn in migrations.get(name, []):
                if to > have:
                    data = fn(data)
                    have = to
            with open(path + ".tmp", "w", encoding="utf-8") as f:
                json.dump(data, f, ensure_ascii=False, indent=1)
            os.replace(path + ".tmp", path)          # the file first...
            versions[name] = have                    # ...then its version (a crash in between: runs again)
            changed = True
            write_versions(data_dir, versions)
            msgs.append(f"Upgraded {name} to format version {have}")
        except Exception as e:
            msgs.append(f"Couldn't upgrade {name} ({e}) - it was left as it was")
    if changed:
        try:
            write_versions(data_dir, versions)
        except OSError as e:
            msgs.append(f"Couldn't record the data versions ({e})")
    return msgs

"""The app's log, saved when it closes: data/logs/log-<date>-<time>.txt. Only the newest KEEP files and
nothing older than KEEP_DAYS are kept, so they don't pile up."""
import os
import re
import time

from core.desktop.settings import DATA_DIR

LOG_DIR = os.path.join(DATA_DIR, "logs")
KEEP = 30
KEEP_DAYS = 14
NAME_RE = re.compile(r"^log-\d{4}-\d{2}-\d{2}-\d{6}\.txt$")


def save(entries, folder=None, now=None):
    """Write the log entries ({t, source, level, line}) to a new file; prune old ones. -> path or None"""
    folder = folder or LOG_DIR
    now = now or time.time()
    entries = list(entries or [])
    if not entries:
        return None
    try:
        os.makedirs(folder, exist_ok=True)
        path = os.path.join(folder, time.strftime("log-%Y-%m-%d-%H%M%S.txt", time.localtime(now)))
        with open(path, "w", encoding="utf-8") as f:
            for e in entries:
                t = time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(e.get("t") or now))
                f.write(f"{t}  {e.get('level', ''):<7} {e.get('source', ''):<10} {e.get('line', '')}\n")
    except OSError:
        return None
    prune(folder, now)
    return path


def prune(folder=None, now=None):
    """Only our own log files: beyond the newest KEEP, or older than KEEP_DAYS, are deleted."""
    folder = folder or LOG_DIR
    now = now or time.time()
    try:
        names = sorted((n for n in os.listdir(folder) if NAME_RE.match(n)), reverse=True)   # newest first
    except OSError:
        return
    for i, n in enumerate(names):
        p = os.path.join(folder, n)
        try:
            if i >= KEEP or now - os.path.getmtime(p) > KEEP_DAYS * 86400:
                os.remove(p)
        except OSError:
            pass

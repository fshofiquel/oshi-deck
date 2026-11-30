"""JSON files in the data folder: one way to read and write them.

* read_json(path, default)          -> the file's content, or `default` when it's missing / damaged.
                                       keep_bad=True first copies a damaged file to
                                       "<name>-unreadable-<time>.json" next to it (nothing is lost).
* write_json(path, data)            -> atomic: written to "<path>.tmp", then swapped in (os.replace),
                                       so a crash never leaves half a file. One writer per file at a time;
                                       the swap is retried a few times on PermissionError; errors are raised.
* write_text(path, text) / write_bytes(path, data) -> the same for text / binary data.
* JsonFile(path, save_every=0)      -> the same for an object that saves often: save_soon() writes at
                                       most every `save_every` seconds, flush() writes what's pending.
"""
import json
import os
import shutil
import threading
import time


class Unreadable(Exception):
    """The file exists but couldn't be read or parsed (read_json(..., strict=True))."""


def read_json(path, default=None, keep_bad=False, strict=False):
    try:
        with open(path, "r", encoding="utf-8") as f:
            return json.load(f)
    except FileNotFoundError:
        return default
    except (OSError, ValueError) as e:
        if keep_bad and isinstance(e, ValueError):
            keep_copy(path)
        if strict:
            raise Unreadable(str(e)) from e
        return default


def keep_copy(path, tag="unreadable"):
    """Copy a (damaged) file aside as <name>-<tag>-<YYYYmmdd-HHMMSS><ext>. Returns the copy's path or None."""
    base, ext = os.path.splitext(path)
    dst = f"{base}-{tag}-{time.strftime('%Y%m%d-%H%M%S')}{ext or '.json'}"
    try:
        shutil.copy2(path, dst)
        return dst
    except OSError:
        return None


def copy_before(path, tag):
    """Copy a file as it is now to <name>.<tag><ext> next to it (one copy, replaced by the next).
    -> the copy's path; OSError when it couldn't be copied (then don't change the file)."""
    base, ext = os.path.splitext(path)
    dst = f"{base}.{tag}{ext or '.json'}"
    shutil.copy2(path, dst)
    return dst


def write_json(path, data, compact=False, indent=None, ensure_ascii=False):
    """Atomic write. compact=True: no spaces (big files); indent=2 for files people may open."""
    write_text(path, json.dumps(data, ensure_ascii=ensure_ascii, indent=indent,
                                separators=(",", ":") if compact else None))


def write_text(path, text, newline=None):
    """Atomic write of text that's already serialised (e.g. under the caller's lock).
    newline as in open(): None = the system's line ends (as before), "
" = always LF."""
    _write(path, text, {"mode": "w", "encoding": "utf-8", "newline": newline})


def write_bytes(path, data):
    """Atomic write of binary data (images, the backup password file...)."""
    _write(path, data, {"mode": "wb"})


# One lock per file: two writers of the same file wait for each other (they share "<file>.tmp").
_locks = {}
_locks_guard = threading.Lock()
REPLACE_TRIES = 5          # antivirus / the Windows indexer may hold the file for a moment
REPLACE_WAIT = 0.1


def _lock_for(path):
    key = os.path.normcase(os.path.abspath(path))
    with _locks_guard:
        lock = _locks.get(key)
        if lock is None:
            lock = _locks[key] = threading.Lock()
        return lock


def _write(path, data, how):
    """Write to "<path>.tmp", then swap it in. Errors are raised; the temp file is removed if it fails."""
    tmp = path + ".tmp"
    with _lock_for(path):
        try:
            with open(tmp, **how) as f:
                f.write(data)
            for i in range(REPLACE_TRIES):
                try:
                    os.replace(tmp, path)
                    break
                except PermissionError:
                    if i == REPLACE_TRIES - 1:
                        raise
                    time.sleep(REPLACE_WAIT)
        except BaseException:
            try:
                os.remove(tmp)
            except OSError:
                pass
            raise


class JsonFile:
    """A JSON file that an object saves now and then. `snapshot` is a function returning the data to
    write (or its JSON text) (called under the caller's own lock if it needs one); errors are swallowed and returned."""

    def __init__(self, path, snapshot, save_every=0, compact=False, clock=time.time):
        self.path = path
        self._snapshot = snapshot
        self._every = save_every
        self._compact = compact
        self._clock = clock
        self._lock = threading.Lock()
        self._last = 0.0
        self._pending = False

    def save(self):
        """Write now. -> None, or the OSError that stopped it."""
        with self._lock:
            self._pending = False
            self._last = self._clock()
            try:
                data = self._snapshot()
                if isinstance(data, str):            # already serialised (e.g. under the owner's lock)
                    write_text(self.path, data)
                else:
                    write_json(self.path, data, compact=self._compact)
            except OSError as e:
                self._pending = True
                return e
        return None

    def save_soon(self):
        """Write if the last write is `save_every` seconds ago, else remember it for later / flush()."""
        if self._clock() - self._last >= self._every:
            return self.save()
        self._pending = True
        return None

    def flush(self):
        if self._pending:
            return self.save()
        return None

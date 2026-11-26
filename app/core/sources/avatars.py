"""Local copies of the followed channels' avatars. Cached in data/avatars.json, images in data/cache/avatars.

The UI used to load every avatar straight from yt3.googleusercontent.com / static-cdn.jtvnw.net; with ~180
channels at once Google answers some with HTTP 429 and the list shows placeholders. This job downloads each
follow's avatar once, slowly (one image every ~0.7 s), shrinks it to 88x88 and keeps it as a small JPEG;
avatars() hands the UI data: URLs.

A channel is looked up again when its avatar URL changed (new picture), or - after a miss (403/404/410 or an
unusable image) - after 7 days. A 429 / 5xx / network error raises, so the job backs off (FAIL_WAIT).
"""
import base64
import io
import os
import re
import time

import requests

from core.common.job import LookupJob
from core.desktop.settings import DATA_DIR

CACHE_FILE = os.path.join(DATA_DIR, "avatars.json")
DIR = os.path.join(DATA_DIR, "cache", "avatars")
UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) "
      "Chrome/124.0 Safari/537.36")
MISS_TTL = 7 * 86400
SIZE = 88                    # px, square
QUALITY = 85
MAX_BYTES = 2 * 1024 * 1024
DEADLINE = 30                # seconds for one download
BACKDROP = (0x33, 0x33, 0x33)      # transparent areas are flattened on this


def file_name(key):
    return re.sub(r"[^A-Za-z0-9_-]", "_", key.replace(":", "_", 1)) + ".jpg"


def process_image(data):
    """Image bytes -> 88x88 JPEG bytes (alpha flattened on dark grey, centre-cropped square).
    Raises ValueError for anything that isn't a usable image."""
    from PIL import Image
    if not data or len(data) > MAX_BYTES:
        raise ValueError("no image data" if not data else "image too large")
    try:
        img = Image.open(io.BytesIO(data))
        if img.format not in ("PNG", "JPEG", "MPO", "WEBP", "GIF"):
            raise ValueError(f"unsupported image format {img.format}")
        img.load()
        img = img.convert("RGBA")
    except ValueError:
        raise
    except Exception as e:                       # PIL's UnidentifiedImageError, DecompressionBomb...
        raise ValueError(f"not a usable image ({e})") from e
    back = Image.new("RGBA", img.size, BACKDROP + (255,))
    img = Image.alpha_composite(back, img).convert("RGB")
    w, h = img.size
    s = min(w, h)
    left, top = (w - s) // 2, (h - s) // 2
    img = img.crop((left, top, left + s, top + s)).resize((SIZE, SIZE), Image.LANCZOS)
    out = io.BytesIO()
    img.save(out, "JPEG", quality=QUALITY, optimize=True)
    return out.getvalue()


class Avatars(LookupJob):
    name = "Avatars"
    SPACING = 0.7
    IDLE_WAIT = 300
    FAIL_WAIT = 30
    CLEAR_ACTION = True

    def __init__(self, log, on_update):
        super().__init__(CACHE_FILE)        # {"channels": {"provider:id": entry}}
        self.log = log                      # fn(source, level, msg)
        self.on_update = on_update          # fn(key) after a new avatar was saved
        self._s = requests.Session()
        self._s.headers["User-Agent"] = UA
        self._follows_fn = lambda: []
        self._started = False
        self._data = {}                     # file name -> (mtime, size, data: URL)

    # ------------------------------------------------------------- api
    def start(self, follows_fn):
        """Background downloads, one avatar at a time. Never-fetched first (newest follows first)."""
        self._follows_fn = follows_fn
        if not self._started:
            self._started = True
            self._start_thread()

    def avatars(self):
        """{"provider:id": data:image/jpeg;base64,...} for hits whose file exists."""
        with self._lock:
            hits = {k: v["file"] for k, v in self.cache.items()
                    if isinstance(v, dict) and not v.get("miss") and v.get("file")}
        out = {}
        for k, name in hits.items():
            src = self._data_url(name)
            if src:
                out[k] = src
        return out

    def prune(self, follow_keys):
        """Delete the files and entries of channels not in `follow_keys` (unfollowed)."""
        keep = set(follow_keys)
        with self._lock:
            gone = {k: v for k, v in self.cache.items() if k not in keep}
            for k in gone:
                del self.cache[k]
        for v in gone.values():
            name = v.get("file") if isinstance(v, dict) else None
            if name:
                self._data.pop(name, None)
                try:
                    os.remove(os.path.join(DIR, os.path.basename(name)))
                except OSError:
                    pass
        if gone:
            self._save()
        return len(gone)

    def activity(self):
        cands, _ = self._candidates()
        with self._lock:
            done = sum(1 for k, u in cands.items() if (self.cache.get(k) or {}).get("url") == u)
            found = sum(1 for k in cands if (self.cache.get(k) or {}).get("file"))
        return {"busy": done < len(cands) or bool(self.action), "done": done, "total": len(cands),
                "found": found, "action": self.action, "error": self.error}

    # ------------------------------------------------------- internals
    def _data_url(self, name):
        path = os.path.join(DIR, os.path.basename(name))
        try:
            st = os.stat(path)
        except OSError:
            return None                     # not there (yet)
        c = self._data.get(name)
        if not c or c[:2] != (st.st_mtime, st.st_size):
            try:
                with open(path, "rb") as fh:
                    data = fh.read()
            except OSError:
                return None
            src = "data:image/jpeg;base64," + base64.b64encode(data).decode() if data else None
            c = self._data[name] = (st.st_mtime, st.st_size, src)
        return c[2]

    def _candidates(self):
        """({"provider:id": avatar URL}, {"provider:id": added}) of the follows that have an avatar."""
        try:
            follows = list(self._follows_fn() or [])
        except Exception:
            return {}, {}
        out = {}
        for f in follows:
            url = f.get("avatar")
            if f.get("provider") and f.get("id") and isinstance(url, str) and url.startswith(("http://", "https://")):
                out[f"{f['provider']}:{f['id']}"] = (url, f.get("added") or 0)
        return {k: v[0] for k, v in out.items()}, {k: v[1] for k, v in out.items()}

    def _due(self):
        cands, added = self._candidates()
        if not cands:
            return None
        now = time.time()
        with self._lock:
            cache = dict(self.cache)
        fresh, changed, old = [], [], []
        for k, url in cands.items():
            c = cache.get(k)
            if not isinstance(c, dict):
                fresh.append(k)
            elif c.get("url") != url:
                changed.append(k)
            elif c.get("miss") and now - (c.get("fetched") or 0) > MISS_TTL:
                old.append(k)
        fresh.sort(key=lambda k: -added[k])
        changed.sort(key=lambda k: (cache[k].get("fetched") or 0))
        old.sort(key=lambda k: (cache[k].get("fetched") or 0))
        for k in fresh + changed + old:
            return k, cands[k]
        return None

    # ------------------------------------------------- loop (core/common/job.py)
    def _next(self):
        job = self._due()
        if job is None:
            return None
        key, url = job
        return key, (key, url), key

    def _download(self, url):
        """Image bytes, or None when it's gone (403/404/410) / too large / too slow; raises on 429, 5xx
        and network trouble (retried after FAIL_WAIT)."""
        end = time.time() + DEADLINE
        r = self._s.get(url, timeout=20, stream=True)
        try:
            if r.status_code in (403, 404, 410):
                return None
            r.raise_for_status()
            if int(r.headers.get("Content-Length") or 0) > MAX_BYTES:
                return None
            parts, size = [], 0
            for chunk in r.iter_content(65536):
                parts.append(chunk)
                size += len(chunk)
                if size > MAX_BYTES or time.time() > end:
                    return None
            return b"".join(parts)
        finally:
            r.close()

    def _fetch(self, key, url):
        now = time.time()
        miss = {"fetched": now, "url": url, "file": None, "miss": True}
        data = self._download(url)
        if data is None:
            return miss
        try:
            jpg = process_image(data)
        except ValueError as e:
            try:
                self.log("avatars", "info", f"Avatar of {key}: {e}")
            except Exception:
                pass
            return miss
        return {"fetched": now, "url": url, "file": file_name(key), "miss": False, "_jpg": jpg}

    def _failed(self, label, error):
        try:
            self.log("avatars", "warning", f"Avatar of {label}: {error}")
        except Exception:
            pass

    def _store(self, key, entry):
        jpg = entry.pop("_jpg", None)
        if jpg is not None:
            os.makedirs(DIR, exist_ok=True)
            path = os.path.join(DIR, entry["file"])
            with open(path + ".tmp", "wb") as fh:
                fh.write(jpg)
            os.replace(path + ".tmp", path)
            self._data.pop(entry["file"], None)
        with self._lock:
            old = self.cache.get(key)
            self.cache[key] = entry
        if entry.get("miss") and isinstance(old, dict) and old.get("file"):
            try:                            # the picture is gone now: drop the stale copy
                os.remove(os.path.join(DIR, os.path.basename(old["file"])))
            except OSError:
                pass
            self._data.pop(old["file"], None)
        self._save()

    def _stored(self, key, entry):
        if not entry.get("miss"):
            self.on_update(key)

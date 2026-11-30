"""Daily update check of the components the app relies on (yt-dlp, Streamlink, deno, mpv, LiveTL,
uBlock Origin Lite) - the title-bar icon and the startup popup.

* Checks once a day (6 small GitHub requests), in the background, 20 s after the app starts.
* Results, skipped versions ("Skip this version") and "Later" (ask again tomorrow) are kept in
  data/updates.json.
* Optional updates (deno: it already meets yt-dlp's minimum) show in the icon's list only, never
  in the popup.
"""
import json
import os
import threading
import time

from core.common.store import read_json, write_text
from core.desktop.settings import DATA_DIR

STATE_FILE = os.path.join(DATA_DIR, "updates.json")
DAY = 24 * 3600
COMPONENTS = [("ytdlp", "yt-dlp"), ("streamlink", "Streamlink"), ("deno", "deno"), ("mpv", "mpv"),
              ("livetl", "LiveTL"), ("ubol", "uBlock Origin Lite")]
KEEP = ("current", "latest", "outdated", "note", "can_update", "page", "meets_minimum")


class UpdateWatch:
    def __init__(self, emit, log):
        self.emit = emit
        self.log = log
        self.check_fn = None                      # fn(name) -> check result (Api.component_check)
        self._lock = threading.Lock()
        self.state = {"checked_at": 0, "results": {}, "skipped": {}, "snoozed_until": 0}
        saved = read_json(STATE_FILE, {})
        if isinstance(saved, dict):
            self.state.update(saved)

    # ------------------------------------------------------------------ api
    def start(self, check_fn):
        self.check_fn = check_fn
        threading.Thread(target=self._loop, name="updates", daemon=True).start()

    def summary(self):
        """For the UI: every component with its result; "attention" = outdated, not skipped,
        not optional; "popup" = show the startup popup now."""
        with self._lock:
            res, skipped = dict(self.state["results"]), dict(self.state["skipped"])
            snoozed = self.state.get("snoozed_until", 0)
        items = []
        for cid, label in COMPONENTS:
            r = res.get(cid) or {}
            optional = cid == "deno" and r.get("meets_minimum", True)
            skip = bool(r.get("latest")) and skipped.get(cid) == r.get("latest")
            items.append(dict(r, id=cid, label=label, optional=optional, skipped=skip,
                              pending=bool(r.get("outdated")) and not skip))
        important = [i for i in items if i["pending"] and not i["optional"]]
        return {"checked_at": self.state.get("checked_at", 0), "items": items,
                "count": sum(1 for i in items if i["pending"]),
                "popup": bool(important) and time.time() >= snoozed}

    def skip(self, cid, version):
        with self._lock:
            self.state["skipped"][cid] = version
        self._save()
        return self.summary()

    def later(self):
        # ask again tomorrow (the next day's first start)
        tomorrow = time.mktime(time.localtime(time.time() + DAY)[:3] + (0, 0, 0, 0, 0, -1))
        with self._lock:
            self.state["snoozed_until"] = tomorrow
        self._save()
        return self.summary()

    def recheck(self, ids=None):
        """Check now (all, or the given components - e.g. right after updating them)."""
        ok = False
        for cid, _ in COMPONENTS:
            if ids and cid not in ids:
                continue
            ok |= self._check_one(cid)
        if not ids and ok:                   # nothing worked (offline / GitHub down): try again next hour
            with self._lock:
                self.state["checked_at"] = time.time()
        self._save()
        s = self.summary()
        self.emit("updates", s)
        return s

    # ----------------------------------------------------------------- loop
    def _check_one(self, cid):
        try:
            r = self.check_fn(cid) or {}
        except Exception as e:
            r = {"ok": False, "message": str(e)}
        if r.get("ok"):
            with self._lock:
                self.state["results"][cid] = {k: r[k] for k in KEEP if k in r}
        return bool(r.get("ok"))

    def _loop(self):
        from core.common import watchdog
        beat = watchdog.register("Update checks", 1800)
        beat.waiting(20)
        time.sleep(20)                            # let the app start first
        if self.state.get("results"):
            self.emit("updates", self.summary())  # today's results right away
        while True:
            if time.time() - self.state.get("checked_at", 0) >= DAY:
                try:
                    self.recheck()
                    n = self.summary()["count"]
                    self.log("app", "info", f"Update check: {n} update(s) available" if n else "Update check: everything is up to date")
                except Exception as e:
                    self.log("app", "warning", f"Update check failed: {e}")
            beat.waiting(3600)
            time.sleep(3600)
            beat.tick("update check")

    def _save(self):
        with self._lock:
            data = json.dumps(self.state, ensure_ascii=False)
        write_text(STATE_FILE, data)

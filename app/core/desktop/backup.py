"""Backups of what you built up by hand, into a folder you pick (e.g. a Google Drive / OneDrive folder
that their desktop app syncs): one zip per backup, daily and a few minutes after you change your follows.

In the zip: followed channels, talent links, graduated marks, the new-channel list (dismissed / announced),
settings (API keys optional: setting backup_keys), stream history, video progress, your own talent / group
logos. NOT in it: caches the app downloads again by itself, and your sign-in sessions (cookies).

Settings: backup_dir ("" = data/backups/full), backup_keys (True = settings.json as is, False = without
the API keys). After each backup, after_backup(path) is called (main.py: the Google Drive upload).
"""
import json
import os
import re
import threading
import time
import zipfile

from core.desktop.settings import DATA_DIR

FILES = ["follows.json", "talents.json", "graduated.json", "newchannels.json", "settings.json",
         "history.json", "progress.json", "notified.json"]
FOLDERS = ["talent-logos", "group-logos"]
CHANGE_WATCH = ["follows.json", "talents.json", "graduated.json"]     # a change here -> a backup soon
KEY_FIELDS = ("youtube_api_key", "holodex_key", "gdrive_client_secret", "deepl_key")
PREFIX = "StreamlinkYouTubeGUI-backup-"
KEEP_DAYS = 30
DAILY = 86400
AFTER_CHANGE = 5 * 60          # wait this long after the last change (several changes -> one backup)


class Backup:
    def __init__(self, settings, log, on_update=None, data_dir=None):
        self.settings = settings
        self.log = log
        self.on_update = on_update
        self.data_dir = data_dir or DATA_DIR
        self._lock = threading.Lock()
        self.last = {"time": 0, "file": "", "error": ""}
        self.after_backup = None       # fn(zip path) after each backup (Google Drive upload)
        self._load_last()

    # ------------------------------------------------------------------ state
    def _state_file(self):
        return os.path.join(self.data_dir, "backup-state.json")

    def _load_last(self):
        try:
            with open(self._state_file(), encoding="utf-8") as f:
                d = json.load(f)
            if isinstance(d, dict):
                self.last.update({k: d[k] for k in ("time", "file", "error") if k in d})
        except (OSError, ValueError):
            pass

    def _save_last(self):
        try:
            with open(self._state_file() + ".tmp", "w", encoding="utf-8") as f:
                json.dump(self.last, f)
            os.replace(self._state_file() + ".tmp", self._state_file())
        except OSError:
            pass

    def folder(self):
        """Your backup folder, else data/backups/full (created when needed)."""
        custom = (self.settings.get("backup_dir") or "").strip()
        if custom:
            return custom
        d = os.path.join(self.data_dir, "backups", "full")
        try:
            os.makedirs(d, exist_ok=True)
        except OSError:
            pass
        return d

    def status(self):
        return dict(self.last, folder=self.folder())

    # ------------------------------------------------------------------ backup
    def run(self, reason="manual"):
        """Write one backup zip now. -> {"ok", "message", "file"}"""
        target = self.folder()
        if not target:
            return {"ok": False, "message": "Pick a backup folder first."}
        if not os.path.isdir(target):
            return {"ok": False, "message": f"The backup folder isn't there: {target}"}
        with self._lock:
            now = time.time()
            name = PREFIX + time.strftime("%Y-%m-%d-%H%M", time.localtime(now)) + ".zip"
            path = os.path.join(target, name)
            try:
                with zipfile.ZipFile(path + ".tmp", "w", zipfile.ZIP_DEFLATED) as z:
                    for fn in FILES:
                        src = os.path.join(self.data_dir, fn)
                        if not os.path.isfile(src):
                            continue
                        if fn == "settings.json" and not self.settings.get("backup_keys", True):
                            z.writestr(fn, self._settings_without_keys(src))
                        else:
                            z.write(src, fn)
                    for folder in FOLDERS:
                        base = os.path.join(self.data_dir, folder)
                        if os.path.isdir(base):
                            for n in os.listdir(base):
                                p = os.path.join(base, n)
                                if os.path.isfile(p):
                                    z.write(p, f"{folder}/{n}")
                    z.writestr("README.txt", "Backup of Streamlink YouTube GUI (" + time.strftime("%Y-%m-%d %H:%M", time.localtime(now))
                               + ", " + reason + ").\nTo restore: close the app, copy these files into its data folder.\n")
                os.replace(path + ".tmp", path)
            except OSError as e:
                try:
                    os.remove(path + ".tmp")
                except OSError:
                    pass
                self.last.update(error=str(e))
                self._save_last()
                return {"ok": False, "message": f"Backup failed: {e}"}
            self.last = {"time": now, "file": name, "error": ""}
            self._save_last()
            self._prune(target, now)
        extra = ""
        if self.after_backup:
            try:
                r = self.after_backup(path) or {}
                if r.get("message"):
                    extra = " - " + r["message"]
            except Exception as e:
                extra = f" - upload failed: {e}"
        if self.on_update:
            try:
                self.on_update(self.status())
            except Exception:
                pass
        return {"ok": True, "message": f"Backed up to {name}{extra}", "file": name, "path": path}

    def _settings_without_keys(self, src):
        try:
            with open(src, encoding="utf-8") as f:
                d = json.load(f)
        except (OSError, ValueError):
            return "{}"
        for k in KEY_FIELDS:
            if k in d:
                d[k] = ""
        return json.dumps(d, ensure_ascii=False, indent=2)

    def _prune(self, target, now):
        """Only our own zips, older than KEEP_DAYS - nothing else in the folder is touched."""
        rx = re.compile(re.escape(PREFIX) + r"\d{4}-\d{2}-\d{2}-\d{4}\.zip$")
        for n in os.listdir(target):
            p = os.path.join(target, n)
            try:
                if rx.match(n) and now - os.path.getmtime(p) > KEEP_DAYS * 86400:
                    os.remove(p)
            except OSError:
                pass

    # -------------------------------------------------------------- schedule
    def due(self, now=None):
        """Why a backup is due now, or None: daily, or a few minutes after you changed your follows."""
        if not self.folder():
            return None
        now = now or time.time()
        last = self.last.get("time") or 0
        if now - last >= DAILY:
            return "daily"
        changed = 0
        for fn in CHANGE_WATCH:
            try:
                changed = max(changed, os.path.getmtime(os.path.join(self.data_dir, fn)))
            except OSError:
                pass
        if changed > last and now - changed >= AFTER_CHANGE:
            return "after a change"
        return None

    def start(self):
        from core.common import watchdog
        beat = watchdog.register("Backups", 1800)          # a backup with a Drive upload may take a while

        def loop():
            while True:
                beat.waiting(60)
                time.sleep(60)
                beat.tick("backup check")
                try:
                    reason = self.due()
                    if reason:
                        r = self.run(reason)
                        if not r.get("ok"):
                            self.log("backup", "warning", r.get("message", "Backup failed"))
                except Exception as e:
                    try:
                        self.log("backup", "warning", f"Backup: {e}")
                    except Exception:
                        pass
        threading.Thread(target=loop, name="backup", daemon=True).start()

"""Settings and the 'test' buttons next to them."""
import os
import threading
import subprocess

from core.desktop import system
from core.playback.streaming import CREATE_NO_WINDOW


# kept up to date by the app itself (window spots it remembers): the page's copy is old, saving it must not put them back
APP_OWNED = ("mini_strip_pos", "popout_window")


class SettingsApi:

    # ---- settings
    def save_settings(self, values):
        a = self._app
        values = {k: v for k, v in (values or {}).items() if k not in APP_OWNED}
        old_interval = a.settings.get("check_interval")
        old_accent = a.settings.get("accent")
        data = a.settings.update(values)
        if "run_at_startup" in (values or {}):
            if not system.set_autostart(bool(data.get("run_at_startup"))):
                a.log("app", "warning", "Could not change the Windows startup entry")
        if data.get("check_interval") != old_interval or "upcoming_hours" in (values or {}):
            a.monitor.refresh()
        if any(k in (values or {}) for k in ("tweets_enabled", "tweets_replies")):
            a.tweets.poke()                            # start / stop the tweet feed right away
        if data.get("accent") != old_accent:
            system.make_icon((100, 65, 165) if data.get("accent") != "red" else (204, 0, 0))
        return data


    def test_streamlink(self, path=None):
        path = path or self._app.settings.get("streamlink_path")
        if not path or not os.path.isfile(path):
            return {"ok": False, "message": "File not found"}
        try:
            r = subprocess.run([path, "--version"], capture_output=True, timeout=30, creationflags=CREATE_NO_WINDOW)
            out = (r.stdout or r.stderr).decode("utf-8", "replace").strip()
            return {"ok": r.returncode == 0, "message": out}
        except Exception as e:
            return {"ok": False, "message": str(e)}


    def test_holodex_key(self, key):
        key = (key or "").strip()
        if not key:
            return {"ok": False, "message": "Enter a key first"}
        try:
            self._app.holodex.test_key(key)
            return {"ok": True, "message": "Key works. Click Apply to start using it."}
        except Exception as e:
            return {"ok": False, "message": str(e)}


    def test_api_key(self, key):
        from core.sources import ytcheck
        key = (key or "").strip()
        if not key:
            return {"ok": False, "message": "Enter a key first"}
        try:
            ytcheck.test_api_key(key)
            return {"ok": True, "message": "Key works. Click Apply to start using it."}
        except Exception as e:
            return {"ok": False, "message": str(e)}


    # ---- restore from backup (core/desktop/restore.py; docs/plan-step3-restore.md)
    def restore_sources(self):
        """The backups in your backup folder (newest first) + whether Google Drive can be listed."""
        from core.desktop.backup import PREFIXES
        folder = self._app.backup.folder()
        items = []
        try:
            for n in os.listdir(folder):
                p = os.path.join(folder, n)
                if n.startswith(PREFIXES) and n.endswith(".zip") and os.path.isfile(p):
                    items.append({"path": p, "name": n, "time": os.path.getmtime(p), "size": os.path.getsize(p)})
        except OSError:
            pass
        items.sort(key=lambda x: x["time"], reverse=True)
        g = self._app.gdrive
        return {"folder": folder, "local": items, "drive": bool(g.is_configured() and g.is_signed_in())}


    def restore_drive_list(self):
        from core.desktop.gdrive import GDriveError
        try:
            return {"ok": True, "items": self._app.gdrive.list_backups()}
        except GDriveError as e:
            return {"ok": False, "error": str(e), "items": []}


    def restore_pick_file(self):
        import webview
        res = self._app.window.create_file_dialog(webview.FileDialog.OPEN, file_types=("Backups (*.zip)",))
        return res[0] if res else ""


    def restore_inspect(self, path="", drive_id="", name=""):
        """Check a backup (a path, or a Drive file downloaded first) -> what's in it (core/desktop/restore.inspect)."""
        from core.desktop import restore
        from core.desktop.settings import TMP_DIR
        if drive_id:
            from core.desktop.gdrive import GDriveError
            dest = os.path.join(TMP_DIR, "restore-download.zip")
            try:
                self._app.gdrive.download(drive_id, dest)
            except GDriveError as e:
                return {"ok": False, "error": str(e)}
            path = dest
        if not path or not os.path.isfile(path):
            return {"ok": False, "error": "File not found"}
        info = restore.inspect(path)
        self._app._restore_inspected = path if info.get("ok") else None
        info["path"], info["name"] = path, name or os.path.basename(path)
        return info


    def restore_stage(self, path, groups, restore_paths=False, restore_keys=False, password="", name=""):
        """Stage the chosen parts and restart (they're applied at the start, before anything loads)."""
        from core.desktop import restore
        from core.desktop.settings import DATA_DIR
        if not path or path != getattr(self._app, "_restore_inspected", None):
            return {"ok": False, "error": "Choose the backup again"}
        r = restore.stage(path, DATA_DIR, list(groups or []), restore_paths=bool(restore_paths),
                          restore_keys=bool(restore_keys), password=password or "", source=name or os.path.basename(path))
        if r.get("ok"):
            self._app.log("backup", "info", f"Restore of {name or os.path.basename(path)} chosen - applied at the restart")
            threading.Timer(1.0, self._app.restart).start()
        return r


    def restore_status(self):
        """For the Backups section: the last restore (Undo), a parked failed one, what happened at this start."""
        from core.desktop import restore
        from core.desktop.settings import DATA_DIR
        p = restore.pending(DATA_DIR) or {}
        last = restore.last_restore(DATA_DIR) or {}
        return {"result": getattr(self._app, "restore_result", None),
                "pending": {"state": p.get("state"), "error": p.get("error"), "source": p.get("source")} if p else None,
                "last": {"time": last.get("time"), "source": last.get("source"), "backup_date": last.get("backup_date"),
                         "kind": last.get("kind"), "undo": bool(last) and not last.get("undone")} if last else None}


    def restore_undo(self):
        from core.desktop import restore
        from core.desktop.settings import DATA_DIR
        r = restore.stage_undo(DATA_DIR)
        if r.get("ok"):
            threading.Timer(1.0, self._app.restart).start()
        return r


    def restore_retry(self):
        from core.desktop import restore
        from core.desktop.settings import DATA_DIR
        r = restore.retry(DATA_DIR)
        if r.get("ok"):
            threading.Timer(1.0, self._app.restart).start()
        return r


    def restore_cancel(self):
        from core.desktop import restore
        from core.desktop.settings import DATA_DIR
        return restore.cancel(DATA_DIR)


    def set_backup_password(self, password):
        try:
            self._app.backup.set_password(password or "")
        except OSError as e:
            return {"ok": False, "error": str(e)}
        return {"ok": True, "status": self._app.backup_status()}


    def health(self):
        """Settings > General > Health: each background job's state (core/common/watchdog.py)."""
        from core.common import watchdog
        return watchdog.status()


    def open_logs_folder(self):
        from core.desktop.logfiles import LOG_DIR
        os.makedirs(LOG_DIR, exist_ok=True)
        os.startfile(LOG_DIR)
        return True


    def test_deepl_key(self, key):
        from core.sources import translate
        try:
            u = translate.usage(key)
        except translate.TranslateError as e:
            return {"ok": False, "message": str(e)}
        left = f" - {u['used']:,} of {u['limit']:,} characters used this month" if u["limit"] else ""
        return {"ok": True, "message": f"Key works{left}. Click Apply to start using it."}


    def check_youtube_cookies(self, path=None):
        """Settings > Accounts & keys > cookies.txt > Check: the file, then YouTube itself (which account)."""
        import time
        from core.desktop import cookiecheck
        from core.sources.innertube import InnerTube
        path = (path or self._app.settings.get("cookies_path") or "").strip()
        st = cookiecheck.file_status(path)
        if not st["ok"]:
            return {"ok": False, "message": st["message"]}
        try:
            acc = InnerTube(lambda: path).account()
        except Exception as e:
            return {"ok": False, "message": f"Couldn't ask YouTube right now ({e.__class__.__name__}) - try again."}
        if not acc:
            return {"ok": False, "message": "YouTube says these cookies aren't signed in any more (signed out or rotated). " + cookiecheck.EXPORT_TIP}
        until = f" Cookies valid until {time.strftime('%Y-%m-%d', time.localtime(st['expires']))}." if st["expires"] else ""
        who = acc.get("name") or "your account"
        if acc.get("handle"):
            who += f" ({acc['handle']})"
        # the app uses the same file when you aren't signed in inside it: refresh the account badge
        if not self._app.account:
            import threading
            threading.Thread(target=self._app.load_account, daemon=True).start()
        return {"ok": True, "message": f"Works - signed in to YouTube as {who}.{until}"}


    def test_notification(self):
        system.notify("Oshi Deck", "Notifications are working.", system.ICON_PNG,
                      f"{system.PROTOCOL}://show")
        return True

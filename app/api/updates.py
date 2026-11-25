"""Updates of the tools the app uses (yt-dlp, Streamlink, mpv, extensions) and of the app."""
import os
import threading


class UpdatesApi:

    # ---- updates of the components the app depends on (Settings > Streaming > Updates; only on a click)
    def component_check(self, name):
        from core.desktop import components
        from core.playback.player import find_mpv
        s = self._app.settings
        try:
            if name == "ytdlp":
                return self.ytdlp_check()
            if name == "streamlink":
                return self.streamlink_check()
            if name == "deno":
                return components.deno_check()
            if name == "mpv":
                return components.mpv_check(find_mpv(s))
            if name == "livetl":
                return components._ext_check("LiveTL", "LiveTL/LiveTL", "livetl-v")
            if name == "ubol":
                return components._ext_check("uBOLite", "uBlockOrigin/uBOL-home")
        except Exception as e:
            return {"ok": False, "message": str(e)}
        return {"ok": False, "message": "unknown component"}


    def component_update(self, name):
        from core.desktop import components
        from core.playback.player import find_mpv
        try:
            if name == "ytdlp":
                r = self.ytdlp_update()
            elif name == "deno":
                r = components.deno_update()
            elif name == "mpv":
                r = components.mpv_update(find_mpv(self._app.settings))
            elif name == "livetl":
                r = components.update_livetl()
            elif name == "ubol":
                r = components.update_ubol()
            else:
                r = {"ok": False, "message": "This one opens its release page instead."}
        except Exception as e:
            r = {"ok": False, "message": f"Update failed: {e}"}
        self._app.log("app", "info" if r.get("ok") else "warning", f"Update {name}: {r.get('message', '')}")
        return r


    def app_restart(self):
        threading.Thread(target=self._app.restart, daemon=True).start()
        return True


    # ---- daily update check: title-bar icon + startup popup (core/desktop/updates.py)
    def updates_state(self):
        return self._app.updates.summary()


    def updates_skip(self, name, version):
        return self._app.updates.skip(name, version)


    def updates_later(self):
        return self._app.updates.later()


    def updates_recheck(self, ids=None):
        return self._app.updates.recheck(ids)


    # ---- yt-dlp updates (only on a click: stream error dialog, Settings > Streaming)
    def ytdlp_check(self):
        from core.desktop import ytdlp_update
        exe = self._app.settings.get("ytdlp_path")
        if not exe or not os.path.isfile(exe):
            return {"ok": False, "message": "yt-dlp.exe not found - set its path first"}
        return ytdlp_update.check(exe)


    def ytdlp_update(self):
        from core.desktop import ytdlp_update
        exe = self._app.settings.get("ytdlp_path")
        if not exe or not os.path.isfile(exe):
            return {"ok": False, "message": "yt-dlp.exe not found - set its path first"}
        r = ytdlp_update.update(exe)
        self._app.log("app", "info" if r.get("ok") else "warning", r.get("message", ""))
        return r


    # ---- Streamlink updates (check on a click; the release page opens - you install it yourself)
    def streamlink_check(self):
        from core.desktop import streamlink_update
        exe = self._app.settings.get("streamlink_path")
        if not exe or not os.path.isfile(exe):
            return {"ok": False, "message": "streamlink.exe not found - set its path first"}
        return streamlink_update.check(exe)

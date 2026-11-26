"""The app window (frameless title bar) and small desktop helpers."""
import os
import subprocess
import webbrowser

import webview

from core.desktop import system
from core.playback.streaming import CREATE_NO_WINDOW


class WindowApi:

    # ---- window controls (frameless window, Twitch GUI title bar)
    def win_minimize(self):
        self._app.window.minimize()


    def win_maximize(self):
        a = self._app
        want = not a.expanded
        a.set_expanded(want)
        return want


    def win_close(self):
        a = self._app
        if a.settings.get("close_to_tray") and a.tray:
            a.window.hide()
            return
        running = [s for s in a.streams.all() if s["state"] in ("preparing", "choosing", "launching", "watching")]
        if running:
            a.emit("confirm-quit", len(running))   # Twitch GUI's quit dialog
        else:
            a.quit()


    def win_quit(self, close_streams=False):
        if close_streams:
            self._app.streams.shutdown()
        self._app.quit()


    def win_drag(self, where="caption"):
        a = self._app
        if where != "caption" and a.expanded:
            return                  # no resizing by the edges while maximized (like Windows)
        # Windows does the move itself: snapping, drag-to-top maximize, drag-off restore...
        system.native_drag(a.window, where)


    def open_url(self, url):
        if url and (url.startswith("https://") or url.startswith("http://")):
            webbrowser.open(url)
        return True


    def copy(self, text):
        subprocess.run(["clip"], input=(text or "").encode("utf-16-le"), creationflags=CREATE_NO_WINDOW)
        return True


    def browse_file(self, kind="exe", current=""):
        types = {"exe": ("Executable (*.exe)", "All files (*.*)"),
                 "json": ("JSON files (*.json)", "All files (*.*)"),
                 "txt": ("Text files (*.txt)", "All files (*.*)"),
                 "image": ("Images (*.png;*.jpg;*.jpeg;*.webp)", "All files (*.*)")}.get(kind, ("All files (*.*)",))
        directory = os.path.dirname(current) if current and os.path.isdir(os.path.dirname(current)) else ""
        res = self._app.window.create_file_dialog(webview.FileDialog.OPEN, directory=directory, file_types=types)
        return res[0] if res else ""

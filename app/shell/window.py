"""App, window: commands from a second copy / notifications, launching streams, showing / hiding / restarting
the window, quitting, the chat window and extension pages."""
import os
import subprocess
import sys
import threading
import webbrowser
from urllib.parse import unquote

import webview

from core.desktop import system
from core.sources import youtube


class WindowMixin:
    """Window handling, launching, chat."""

    # ------------------------------------------------- external commands
    def handle_command(self, text):
        """Messages from a second instance / notification click (oshideck://launch/<key>; the old ytslgui:// too)."""
        text = (text or "").strip()
        for name in system.PROTOCOLS:                # old notifications in the Action Center still say ytslgui://
            if text.startswith(name + "://"):
                text = f"{system.PROTOCOL}://" + text[len(name) + 3:]
                break
        if text == "noop":
            return
        if text.startswith(f"{system.PROTOCOL}://launch/"):
            key = unquote(text.split("/launch/", 1)[1].rstrip("/"))
            self.on_notification_click(key)
        elif text.startswith(f"{system.PROTOCOL}://open/"):
            # grouped notification: show the app on that page
            route = text.split("/open/", 1)[1].strip("/")
            self.show_window()
            if route in ("user.followedStreams", "user.followedUpcoming", "user.followedChannels", "calendar", "tweets"):
                self.emit("goto", route)
            elif route.startswith("talent/"):
                self.emit("goto-talent", unquote(route.split("/", 1)[1]))
        else:
            self.show_window()

    def on_notification_click(self, key):
        s = self.monitor.stream_for(key)
        mode = self.settings.get("notify_click")
        if not s or mode == "window":
            self.show_window()
            return
        if mode == "browser" or self.opens_in_browser(s):
            webbrowser.open(s["url"])
            return
        if not self.ready:
            self.pending_launch.append(s)
            return
        self.launch_stream(s)

    def opens_in_browser(self, s):
        """Events and announced streams (only a link to the announcement) can't be played; Twitch
        follows the Twitch setting."""
        if s.get("placeholder") in ("event", "scheduled-yt-stream") or s.get("provider") == "web":
            return True
        return s.get("provider") == "twitch" and self.settings.get("twitch_click") != "streamlink"

    def launch_stream(self, s, quality=None):
        sess = self.streams.launch(s, quality)
        # a notification / tray click: a stream that plays in the app needs the window up on its watch page (2.9.0 -
        # else you'd hear it with the window hidden in the tray); the page goes there on "open-session"
        if (sess or {}).get("embed") or self.settings.get("show_modal"):
            self.show_window()
            self.emit("open-session", sess)
        return sess

    # ----------------------------------------------------------- window
    def show_window(self):
        if self.window:
            self.window.show()
            # un-minimize the Windows way (back to maximized if it was): pywebview's restore() would
            # force the normal size even for a maximized window
            try:
                import ctypes
                hwnd = int(self.window.native.Handle.ToInt64())
                if ctypes.windll.user32.IsIconic(hwnd):
                    ctypes.windll.user32.ShowWindowAsync(hwnd, 9)       # SW_RESTORE
            except Exception:
                pass
            try:
                from System import Action
                self.window.native.Invoke(Action(lambda: self.window.native.Activate()))
            except Exception:
                pass

    @property
    def expanded(self):
        """Maximized (a real Windows maximize; the taskbar stays visible)."""
        return bool(self.frame and self.frame.maximized())

    def set_expanded(self, expand):
        if self.frame:
            self.frame.set_maximized(expand)

    def _on_maximized(self, maximized):
        if self.quitting:
            return                  # closing: the window leaves maximized on its way out
        # called on the window's UI thread: report from another thread (emit waits for the UI thread)
        def report():
            w = dict(self.settings.get("window") or {})
            w["maximized"] = maximized
            self.settings.data["window"] = w
            self.emit("window", {"maximized": maximized})
        threading.Thread(target=report, daemon=True).start()

    def set_mini_strip(self, on):
        """The tray menu's "Mini player strip": save it and tell the page (its Settings / draft copy follows)."""
        on = bool(on)
        self.settings.update({"mini_strip": on})
        if getattr(self, "tray", None) is not None:
            self.tray.refresh()
        threading.Thread(target=lambda: self.emit("setting", {"key": "mini_strip", "value": on}), daemon=True).start()
        if getattr(self, "strip", None) is not None and self.window:
            try:
                from System import Action
                self.window.native.BeginInvoke(Action(lambda: self.strip._safe(self.strip.refresh)))
            except Exception:
                pass

    def toggle_window(self):
        if not self.window:
            return
        try:
            visible = bool(self.window.native.Visible)
        except Exception:
            visible = True
        if visible:
            self.window.hide()
        else:
            self.show_window()

    def restart(self):
        """Quit and start again (e.g. to load updated chat extensions). The new copy is started with
        --wait-for=<this process id>: it waits until this one has exited (otherwise it would just hand
        over to it), then starts normally."""
        args = [sys.executable] if getattr(sys, "frozen", False) else [sys.executable, os.path.abspath(__file__)]
        subprocess.Popen(args + [f"--wait-for={os.getpid()}"], close_fds=True,
                         creationflags=0x08000000)              # no console window
        self.quit()

    def remember_window(self):
        """The window's state as you left it - taken before closing, because the window shrinks / leaves
        maximized while it's torn down and those last resizes must not be saved."""
        if self._window_at_close is None:
            w = dict(self.settings.get("window") or {})
            try:
                w["maximized"] = self.expanded
            except Exception:
                pass
            self._window_at_close = w

    def quit(self):
        self.remember_window()
        self.quitting = True
        self.monitor.stop()
        self.songs.stop()
        self.music.shutdown()                    # the hidden music mpv
        try:
            self.history.flush()
        except Exception as e:
            self.log("app", "warning", f"History save at close failed: {e}")
        if self.tray:
            self.tray.stop()
        if self.window:
            self.window.destroy()

    def open_chat(self, stream, docked=None):
        """Popout chat in its own app window (default) or in the web browser.
        The window shares the app's WebView2 profile, so chat is signed in when the app is."""
        if stream.get("provider") == "twitch":
            login = stream.get("handle") or ""
            url = f"https://www.twitch.tv/popout/{login}/chat?popout=&darkpopout"
            key = f"twitch:{login}"
        elif stream.get("video_id"):
            url = youtube.chat_url(stream["video_id"]) + "&dark_theme=1"
            key = f"youtube:{stream['video_id']}"
        else:
            return
        if self.settings.get("chat_mode", "window") == "browser":
            webbrowser.open(url.replace("&dark_theme=1", "").replace("&darkpopout", ""))
            return
        win = self.chat_windows.get(key)
        if win is not None:
            try:
                win.show()
                win.restore()
                return
            except Exception:
                self.chat_windows.pop(key, None)
        # dock it to the left of the stream's player when the stream is playing in one
        want_dock = self.settings.get("chat_docked", True) if docked is None else docked
        sess = self.streams.find(stream.get("key")) if want_dock else None
        # only a player in its own window can have the chat docked: an in-app (embedded) mpv has no window of its own,
        # so the dock waited for one that never came - the chat flashed up, sat off-screen and closed (2.8.5 fix)
        if sess is not None and (not hasattr(sess, "player_pid") or getattr(sess, "embed", False)):
            sess = None
        size = self.settings.get("chat_window") or {}
        win = webview.create_window(
            f"Chat - {stream.get('channel') or stream.get('handle') or 'stream'}", url,
            width=int(size.get("width") or 400), height=int(size.get("height") or 700), min_size=(250, 300),
            background_color="#0f0f0f", on_top=bool(self.settings.get("chat_on_top")) and sess is None,
            # docked: start visible but off-screen (a hidden window's browser control never starts
            # drawing when the dock shows it); the dock moves it next to the player
            **({"x": -32000, "y": -32000} if sess is not None else {}))
        self.chat_windows[key] = win

        def closed():
            self.chat_windows.pop(key, None)

        def resized(width, height):
            if sess is None:
                self.settings.data["chat_window"] = {"width": width, "height": height}

        win.events.closed += closed
        win.events.resized += resized
        if sess is not None:
            from core.playback.chatdock import ChatDock
            sid = sess.id

            def close_chat():
                self.chat_windows.pop(key, None)
                try:
                    win.destroy()
                except Exception:
                    pass
            ChatDock(self, win, lambda: self.streams.sessions.get(sid), close_chat).start()

    def open_extension_page(self, url):
        """LiveTL's own pages (Open LiveTL, TL Popout, options) as app windows."""
        size = self.settings.get("chat_window") or {}
        # pywebview treats non-http URLs as local files, so open a blank window and navigate it there
        win = webview.create_window("LiveTL", html="<html><body style='background:#0f0f0f'></body></html>",
                                    width=int(size.get("width") or 420), height=int(size.get("height") or 700),
                                    min_size=(300, 300), background_color="#0f0f0f",
                                    on_top=bool(self.settings.get("chat_on_top")))
        done = {"v": False}

        def loaded():
            if done["v"]:
                return
            done["v"] = True
            from System import Action

            def go():
                # CoreWebView2 may only be touched on the window's UI thread - including reading it
                try:
                    win.native.browser.webview.CoreWebView2.Navigate(url)
                except Exception as e:
                    self.log("extensions", "warning", f"Could not open {url}: {e}")
            try:
                win.native.Invoke(Action(go))
            except Exception as e:
                self.log("extensions", "warning", f"Could not open {url}: {e}")
        win.events.loaded += loaded

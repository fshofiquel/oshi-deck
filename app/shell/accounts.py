"""App, accounts: the YouTube sign-in (cookies for yt-dlp / Streamlink) and the X sign-in (Spaces, the Posts
feed, Like in the background)."""
import os
import re
import threading
import time
from email.utils import parsedate_to_datetime

import webview

from appinfo import ACCOUNT_COOKIES, SIGNIN_URL, X_COOKIES


def write_netscape_cookies(cookies, path):
    """pywebview cookie list (SimpleCookie objects) -> Netscape cookies.txt for yt-dlp / requests."""
    lines = ["# Netscape HTTP Cookie File", "# Exported by Streamlink YouTube GUI from its signed-in session", ""]
    n = 0
    for c in cookies:
        for name, m in c.items():
            domain = m["domain"] or ".youtube.com"
            try:
                exp = int(parsedate_to_datetime(m["expires"]).timestamp()) if m["expires"] else 0
            except (TypeError, ValueError, OverflowError):
                exp = 0
            if exp < 0 or exp > 4102444800:
                exp = 0
            lines.append("\t".join([domain, "TRUE" if domain.startswith(".") else "FALSE", m["path"] or "/",
                                    "TRUE" if m["secure"] else "FALSE", str(exp), name, m.value]))
            n += 1
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8", newline="\n") as f:
        f.write("\n".join(lines) + "\n")
    os.replace(tmp, path)
    return n


class AccountsMixin:
    """YouTube + X sign-in, cookies, likes."""

    # ------------------------------------------------------------ account
    def cookies_path(self):
        """Signed-in account session first, otherwise the manually set cookies.txt."""
        if self.settings.get("cookies_source", "account") != "file" and os.path.isfile(ACCOUNT_COOKIES):
            return ACCOUNT_COOKIES
        return self.settings.get("cookies_path") or ""

    def load_account(self):
        try:
            self.account = self.innertube.account()
            if self.account:
                # which way it's signed in: the app's own sign-in, or the cookies.txt you set
                self.account["via"] = "app" if self.cookies_path() == ACCOUNT_COOKIES else "cookies"
        except Exception as e:
            self.log("account", "warning", f"Could not read account info: {e}")
            self.account = None
        self.emit("account", self.account)
        return self.account

    def login(self):
        """Google sign-in inside the app. The session lives in the app's WebView2 profile
        (data/webview) and is exported to data/youtube-cookies.txt for yt-dlp and the API."""
        win = webview.create_window("Sign in to YouTube", SIGNIN_URL, width=520, height=720,
                                    min_size=(400, 500), background_color="#FFFFFF")
        state = {"closed": False}
        win.events.closed += lambda: state.update(closed=True)

        def poll():
            deadline = time.time() + 30 * 60
            while not state["closed"] and time.time() < deadline:
                time.sleep(1.5)
                try:
                    url = win.get_current_url() or ""
                except Exception:
                    continue
                if not url.startswith("https://www.youtube.com"):
                    continue
                try:
                    cookies = win.get_cookies()
                except Exception:
                    continue
                names = {n for c in cookies for n in c.keys()}
                if "SAPISID" in names or "__Secure-3PAPISID" in names:
                    time.sleep(2)
                    n = write_netscape_cookies(win.get_cookies(), ACCOUNT_COOKIES)
                    self.log("account", "info", f"Signed in, exported {n} cookies")
                    try:
                        win.destroy()
                    except Exception:
                        pass
                    self.load_account()
                    return
            self.emit("account-login-failed", "Sign-in window closed before signing in.")

        threading.Thread(target=poll, daemon=True).start()

    def login_x(self):
        """X sign-in inside the app, for X Spaces (yt-dlp needs a logged-in session). Only the x.com
        cookies are exported, to data/x-cookies.txt."""
        win = webview.create_window("Sign in to X", "https://x.com/i/flow/login", width=520, height=720,
                                    min_size=(400, 500), background_color="#000000")
        state = {"closed": False}
        win.events.closed += lambda: state.update(closed=True)

        def poll():
            deadline = time.time() + 30 * 60
            while not state["closed"] and time.time() < deadline:
                time.sleep(1.5)
                try:
                    url = win.get_current_url() or ""
                    if not re.match(r"https://(www\.)?x\.com/", url):
                        continue
                    cookies = win.get_cookies()
                except Exception:
                    continue
                names = {n for c in cookies for n in c.keys()}
                if "auth_token" in names and "ct0" in names:
                    time.sleep(1)
                    keep = [c for c in win.get_cookies()
                            if all((m["domain"] or "").lstrip(".").endswith(("x.com", "twitter.com")) for m in c.values())]
                    n = write_netscape_cookies(keep, X_COOKIES)
                    self.log("account", "info", f"Signed in to X, exported {n} cookies")
                    try:
                        win.destroy()
                    except Exception:
                        pass
                    self.emit("x-account", True)
                    self.tweets.poke()                 # the tweet feed can start now (if switched on)
                    return
            self.emit("x-account", os.path.isfile(X_COOKIES))

        threading.Thread(target=poll, daemon=True).start()

    # clicks X's own Like page (the official like intent) in a hidden window: X's confirm button, else a
    # button labelled Like, else the post's own like button; "already" when it's liked already
    _LIKE_JS = r"""(() => {
        const q = s => document.querySelector(s);
        if (q('[data-testid="unlike"]')) return "already";
        let b = q('[data-testid="confirmationSheetConfirm"]');
        if (!b) b = [...document.querySelectorAll('[role="button"], button')].find(x =>
            /^(like|liken|gef\u00e4llt mir|\u3044\u3044\u306d|\uc88b\uc544\uc694|me gusta|j[\u2019']aime|suka|curtir|mi piace)$/i.test((x.innerText || "").trim()));
        if (!b) b = q('[data-testid="like"]');
        if (b) { b.click(); return "clicked"; }
        if (/\/login|\/flow\//.test(location.pathname)) return "login";
        return "wait";
    })()"""
    _LIKE_DONE_JS = r"""(() => !!document.querySelector('[data-testid="unlike"]') || !/\/intent\//.test(location.pathname)
        || !document.querySelector('[data-testid="confirmationSheetConfirm"]'))()"""

    def _like_auto(self, tweet_id):
        """Like a tweet in the background: X's own Like page in a hidden window (signed in through the app's
        X sign-in), its Like button clicked for you. When that can't be done (X wants a sign-in, the page
        looks different) the window is shown so you can finish it. Reports "tweet-like" {tid, state}."""
        tid = str(tweet_id or "")
        if not tid.isdigit():
            return False
        threading.Thread(target=self._like_one, args=(tid,), daemon=True).start()
        return True

    @staticmethod
    def _eval_js(win, js, timeout=5):
        """evaluate_js with a time limit (pywebview's waits forever when WebView2 drops the script)."""
        out, done = {}, threading.Event()

        def run():
            try:
                out["v"] = win.evaluate_js(js)
            except Exception:
                pass
            finally:
                done.set()
        threading.Thread(target=run, daemon=True).start()
        return out.get("v") if done.wait(timeout) else None

    def _like_one(self, tid):
        with self._like_lock:                       # one at a time
            state = "failed"
            win = None
            try:
                win = webview.create_window("Like on X", f"https://x.com/intent/like?tweet_id={tid}", width=480, height=560,
                                            min_size=(380, 420), background_color="#000000", hidden=True)
                deadline = time.time() + 15
                seen = "wait"
                while time.time() < deadline:
                    time.sleep(1)
                    try:
                        seen = self._eval_js(win, self._LIKE_JS) or "wait"
                    except Exception:
                        continue
                    if seen in ("already", "login"):
                        break
                    if seen == "clicked":
                        for _ in range(6):
                            time.sleep(0.5)
                            try:
                                if self._eval_js(win, self._LIKE_DONE_JS):
                                    break
                            except Exception:
                                pass
                        break
                if seen in ("clicked", "already"):
                    state = "done" if seen == "clicked" else "already"
                    win.destroy()
                    win = None
                else:
                    # couldn't do it by itself: show X's page so you can (sign in / click Like)
                    state = "login" if seen == "login" else "manual"
                    try:
                        url = win.get_current_url()
                    except Exception:
                        url = ""
                    self.log("tweets", "warning", f"Like: couldn't click X's Like button by itself ({seen}, {url}) - showing the window")
                    win.show()
                    win = None
            except Exception as e:
                self.log("tweets", "warning", f"Like failed: {e}")
                if win is not None:
                    try:
                        win.destroy()
                    except Exception:
                        pass
            self.emit("tweet-like", {"tid": tid, "state": state})

    def like_tweet(self, tweet_id):
        """X's own Like page for a tweet (its official web intent) in a small app window - signed in through
        the app's X sign-in, so it's one click on Like. Closes by itself once X moves on from the intent page.
        With settings["x_auto_like"] (opt-in) the Like button there is clicked for you, out of sight."""
        tid = str(tweet_id or "")
        if not tid.isdigit():
            return False
        if self.settings.get("x_auto_like") is True:
            return self._like_auto(tid)
        url = f"https://x.com/intent/like?tweet_id={tid}"
        win = getattr(self, "_like_win", None)
        if win is not None:
            try:
                win.load_url(url)               # one like window: reuse it
                win.show()
                return True
            except Exception:
                self._like_win = None
        win = webview.create_window("Like on X", url, width=480, height=560, min_size=(380, 420),
                                    background_color="#000000", on_top=True)
        self._like_win = win
        state = {"closed": False}

        def closed():
            state["closed"] = True
            if getattr(self, "_like_win", None) is win:
                self._like_win = None
        win.events.closed += closed

        def poll():
            # after the like X leaves /intent/ (to the post or home): that's our cue to close
            seen_intent = False
            deadline = time.time() + 15 * 60
            while not state["closed"] and time.time() < deadline:
                time.sleep(1)
                try:
                    cur = win.get_current_url() or ""
                except Exception:
                    continue
                if "/intent/" in cur:
                    seen_intent = True
                elif seen_intent and re.match(r"https://(www\.)?(x|twitter)\.com/", cur) and "/login" not in cur and "/flow/" not in cur:
                    try:
                        win.destroy()
                    except Exception:
                        pass
                    return
        threading.Thread(target=poll, daemon=True).start()
        return True

    def open_x_page(self, url):
        """A tweet on x.com (its replies) in an app window, signed in through the app's X sign-in: normal
        browsing, nothing read by the app. One window, reused."""
        url = str(url or "")
        if not re.match(r"https://(www\.)?(x|twitter)\.com/[A-Za-z0-9_]+/status/\d+", url):
            return False
        win = getattr(self, "_x_win", None)
        if win is not None:
            try:
                win.load_url(url)
                win.show()
                return True
            except Exception:
                self._x_win = None
        win = webview.create_window("X", url, width=600, height=860, min_size=(420, 500), background_color="#000000")
        self._x_win = win

        def closed():
            if getattr(self, "_x_win", None) is win:
                self._x_win = None
        win.events.closed += closed
        return True

    def logout_x(self):
        # only the exported file: the X session in the app's browser profile is left alone
        try:
            os.remove(X_COOKIES)
        except OSError:
            pass
        self.emit("x-account", False)

    def refresh_cookies(self):
        """Re-export the session (Google rotates some cookies) through a hidden window."""
        if not os.path.isfile(ACCOUNT_COOKIES):
            return
        done = threading.Event()
        win = webview.create_window("yt-refresh", "https://www.youtube.com/feed/library", hidden=True,
                                    width=400, height=300)

        def loaded():
            try:
                time.sleep(2)
                cookies = win.get_cookies()
                names = {n for c in cookies for n in c.keys()}
                if "SAPISID" in names or "__Secure-3PAPISID" in names:
                    write_netscape_cookies(cookies, ACCOUNT_COOKIES)
                    self.log("account", "info", "Refreshed YouTube session cookies")
                else:
                    self.log("account", "warning", "YouTube session has expired - sign in again")
            finally:
                done.set()
                try:
                    win.destroy()
                except Exception:
                    pass
        win.events.loaded += loaded
        done.wait(60)

    def logout(self):
        win = webview.create_window("yt-logout", "https://www.youtube.com/", hidden=True, width=400, height=300)

        def loaded():
            try:
                win.clear_cookies()
            finally:
                try:
                    win.destroy()
                except Exception:
                    pass
        win.events.loaded += loaded
        try:
            os.remove(ACCOUNT_COOKIES)
        except OSError:
            pass
        self.account = None
        self.emit("account", None)

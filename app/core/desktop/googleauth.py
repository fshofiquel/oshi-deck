"""Google OAuth for a desktop app, shared by the Drive backup (gdrive.py) and the YouTube Data API (ytdata.py).

Loopback-redirect sign-in with PKCE (the browser is sent back to http://127.0.0.1:<port>), token exchange,
refresh, and the token file (via core.common.store). Only `requests` + the standard library.
One GoogleAuth per service: it differs only by scope, token file and the wording of its messages.
"""
import base64
import hashlib
import http.server
import os
import secrets
import threading
import time
import urllib.parse

import requests

from core.common.store import read_json, write_json

AUTH_URL = "https://accounts.google.com/o/oauth2/v2/auth"
TOKEN_URL = "https://oauth2.googleapis.com/token"
REVOKE_URL = "https://oauth2.googleapis.com/revoke"
SIGN_IN_TIMEOUT = 300
HTTP_TIMEOUT = 60

SIGNED_IN_PAGE = (b"<!doctype html><meta charset=utf-8><title>Signed in</title>"
                  b"<body style='font-family:sans-serif;text-align:center;margin-top:20vh'>"
                  b"<h2>Signed in - you can close this window</h2>")
FAILED_PAGE = (b"<!doctype html><meta charset=utf-8><title>Sign-in failed</title>"
               b"<body style='font-family:sans-serif;text-align:center;margin-top:20vh'>"
               b"<h2>Sign-in did not work - you can close this window and try again in the app</h2>")


class GoogleAuthError(Exception):
    """A readable message for the user."""


# ------------------------------------------------------------------ pure helpers
def _b64url(raw):
    return base64.urlsafe_b64encode(raw).rstrip(b"=").decode("ascii")


def pkce_pair():
    """-> (code_verifier, code_challenge) with method S256."""
    verifier = _b64url(secrets.token_bytes(64))                 # 86 chars, within the allowed 43..128
    return verifier, _b64url(hashlib.sha256(verifier.encode("ascii")).digest())


def consent_url(client_id, redirect_uri, state, code_challenge, scope):
    q = {"client_id": client_id, "redirect_uri": redirect_uri, "response_type": "code", "scope": scope,
         "access_type": "offline", "prompt": "consent", "state": state,
         "code_challenge": code_challenge, "code_challenge_method": "S256"}
    return AUTH_URL + "?" + urllib.parse.urlencode(q)


def parse_redirect(path, expected_state, permission="Drive"):
    """The path the browser was sent to (e.g. "/?code=..&state=.."). -> (code, error); both None = not the answer
    (e.g. /favicon.ico), keep waiting."""
    qs = urllib.parse.parse_qs(urllib.parse.urlparse(path).query)
    one = lambda k: (qs.get(k) or [""])[0]
    if not qs or not (one("code") or one("error")):
        return None, None
    if not secrets.compare_digest(one("state").encode(), (expected_state or "").encode()):
        return None, "The sign-in answer didn't match this request (wrong state). Try again."
    if one("error"):
        err = one("error")
        if err == "access_denied":
            return None, f"Access was denied in the browser. Sign in again and allow the {permission} permission."
        return None, f"Google refused the sign-in ({err})."
    return one("code"), None


def make_handler(permission="Drive"):
    class Handler(http.server.BaseHTTPRequestHandler):
        def do_GET(self):
            code, err = parse_redirect(self.path, self.server.state, permission)
            if code is None and err is None:
                self.send_response(404)
                self.end_headers()
                return
            if self.server.result is None:
                self.server.result = (code, err)
            page = SIGNED_IN_PAGE if code else FAILED_PAGE
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(page)))
            self.end_headers()
            self.wfile.write(page)

        def log_message(self, *a):
            pass
    return Handler


# ------------------------------------------------------------------ the service-independent part
class GoogleAuth:
    """token_file: a path, or a function returning the path (looked up at each use).
    label: how messages name the service ("Google Drive", "YouTube"); permission: the word in "allow the X permission";
    status_fn: what on_signed_in receives; error_cls: the exception raised (a GoogleAuthError subclass)."""

    def __init__(self, settings, log, token_file, scope, label, logname, permission, status_fn,
                 error_cls=GoogleAuthError, on_signed_in=None):
        self.settings = settings
        self.log = log
        self._token_file = token_file
        self.scope = scope
        self.label = label
        self.logname = logname
        self.permission = permission
        self.status_fn = status_fn
        self.error_cls = error_cls
        self.on_signed_in = on_signed_in
        self.error = ""
        self._lock = threading.RLock()
        self._server = None
        self._cancel = threading.Event()

    # ---- token file
    @property
    def token_file(self):
        return self._token_file() if callable(self._token_file) else self._token_file

    def load(self):
        d = read_json(self.token_file, {})
        return d if isinstance(d, dict) else {}

    def save(self, **changes):
        with self._lock:
            d = self.load()
            d.update(changes)
            write_json(self.token_file, d, indent=2)
            return d

    def client(self):
        return ((self.settings.get("gdrive_client_id") or "").strip(),
                (self.settings.get("gdrive_client_secret") or "").strip())

    def is_configured(self):
        cid, sec = self.client()
        return bool(cid and sec)

    def is_signed_in(self):
        return bool(self.load().get("refresh_token"))

    def warn(self, msg):
        try:
            self.log(self.logname, "warning", msg)
        except Exception:
            pass

    # ---- sign in
    def begin_sign_in(self, on_signed_in=None):
        """Start the loopback server. -> {"url"} to open in a browser / window, or {"error"}.
        Finishes in a background thread (then on_signed_in(status) is called, ok or not)."""
        if not self.is_configured():
            return {"error": "Enter the Client ID and Client secret first (see the setup steps)."}
        cid, sec = self.client()
        self.cancel_sign_in()
        try:
            handler = make_handler(self.permission)
            server = http.server.HTTPServer(("127.0.0.1", 0), handler)
        except OSError as e:
            return {"error": f"Couldn't start the local sign-in listener: {e}"}
        server.result = None
        server.timeout = 1
        redirect = f"http://127.0.0.1:{server.server_address[1]}"
        verifier, challenge = pkce_pair()
        state = secrets.token_urlsafe(24)
        server.state = state
        self._server = server
        self._cancel = cancel = threading.Event()
        self.error = ""
        cb = on_signed_in or self.on_signed_in

        def run():
            code = err = None
            deadline = time.time() + SIGN_IN_TIMEOUT
            try:
                while time.time() < deadline and not cancel.is_set() and server.result is None:
                    server.handle_request()
                if server.result is not None:
                    code, err = server.result
                elif not cancel.is_set():
                    err = "Sign-in timed out (5 minutes). Try again."
            finally:
                try:
                    server.server_close()
                except OSError:
                    pass
            if cancel.is_set():
                return
            if code:
                try:
                    self.exchange(code, verifier, redirect)
                except GoogleAuthError as e:
                    err = str(e)
            self.error = err or ""
            if err:
                self.warn(f"{self.label} sign-in: " + err)
            if cb:
                try:
                    cb(self.status_fn())
                except Exception:
                    pass

        threading.Thread(target=run, name=self.logname + "-signin", daemon=True).start()
        return {"url": consent_url(cid, redirect, state, challenge, self.scope)}

    def cancel_sign_in(self):
        self._cancel.set()

    def token_request(self, data):
        try:
            r = requests.post(TOKEN_URL, data=data, timeout=HTTP_TIMEOUT)
        except requests.RequestException:
            raise self.error_cls("Couldn't reach Google (no internet?).")
        try:
            body = r.json()
        except Exception:
            body = {}
        if r.status_code != 200 or not isinstance(body, dict) or not body.get("access_token"):
            err = body.get("error", "") if isinstance(body, dict) else ""
            if err == "invalid_grant":
                raise self.error_cls(f"The {self.label} sign-in expired or was revoked. Sign in again.")
            if err in ("invalid_client", "unauthorized_client"):
                raise self.error_cls("Google rejected the Client ID / secret. Check them in Settings.")
            raise self.error_cls(f"Google sign-in failed ({err or r.status_code}).")
        return body

    def exchange(self, code, verifier, redirect):
        cid, sec = self.client()
        b = self.token_request({"grant_type": "authorization_code", "code": code, "code_verifier": verifier,
                                "client_id": cid, "client_secret": sec, "redirect_uri": redirect})
        if not b.get("refresh_token"):
            raise self.error_cls("Google didn't return a long-lived sign-in. Sign in again.")
        self.save(refresh_token=b["refresh_token"], access_token=b["access_token"],
                  expires_at=time.time() + int(b.get("expires_in", 3600)))

    def access(self, force=False):
        with self._lock:
            d = self.load()
            rt = d.get("refresh_token")
            if not rt:
                raise self.error_cls(f"Not signed in to {self.label}.")
            if not force and d.get("access_token") and d.get("expires_at", 0) - 60 > time.time():
                return d["access_token"]
            cid, sec = self.client()
            b = self.token_request({"grant_type": "refresh_token", "refresh_token": rt,
                                    "client_id": cid, "client_secret": sec})
            self.save(access_token=b["access_token"], expires_at=time.time() + int(b.get("expires_in", 3600)),
                      **({"refresh_token": b["refresh_token"]} if b.get("refresh_token") else {}))
            return b["access_token"]

    def sign_out(self):
        self.cancel_sign_in()                   # a sign-in still waiting mustn't write a token after this
        d = self.load()
        tok = d.get("refresh_token") or d.get("access_token")
        if tok:
            try:
                requests.post(REVOKE_URL, data={"token": tok}, timeout=15)
            except Exception:
                pass
        try:
            os.remove(self.token_file)
        except FileNotFoundError:
            pass
        except OSError as e:
            return {"ok": False, "message": f"Couldn't remove the sign-in: {e}"}
        self.error = ""
        return {"ok": True, "message": f"Signed out of {self.label}."}

    # ---- authorised calls
    def call(self, method, url, **kw):
        """Authorised request; a 401 refreshes the token once and retries. -> Response (any status but 401)."""
        kw.setdefault("timeout", HTTP_TIMEOUT)
        extra = kw.pop("headers", None) or {}
        for attempt in (0, 1):
            tok = self.access(force=attempt == 1)
            headers = dict(extra)
            headers["Authorization"] = "Bearer " + tok
            try:
                r = requests.request(method, url, headers=headers, **kw)
            except requests.RequestException:
                raise self.error_cls(f"Couldn't reach {self.label} (no internet?).")
            if r.status_code != 401:
                return r
        raise self.error_cls(f"{self.label} sign-in is no longer valid. Sign in again.")

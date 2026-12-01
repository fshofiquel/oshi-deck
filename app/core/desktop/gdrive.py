"""Upload the backup zips to your own Google Drive (Drive API v3, only `requests` + the standard library).

The app only gets the narrow scope "drive.file": it can see and change ONLY files it created itself
(its backup folder and the zips in it), nothing else in your Drive.

The one-time setup steps are SETUP_TEXT below (also shown in Settings > Backups).
"""
import base64
import hashlib
import http.server
import json
import os
import re
import secrets
import threading
import time
import urllib.parse
from datetime import datetime, timezone

import requests

from core.common.store import read_json, write_json
from core.desktop.settings import DATA_DIR


# Settings > Backups > Google Drive > "How to set it up". A constant, not the module docstring: docstrings may
# be left out of the built app (the guide showed only "...").
SETUP_TEXT = """SETUP (once; Google asks you to create your own "OAuth client", because the app has no shared keys)
  Labels in Google Cloud Console change now and then; if one below isn't where I say, look for the
  closest one - the steps stay the same.
  1. Open https://console.cloud.google.com/ and sign in with the Google account whose Drive should hold the backups.
  2. Top bar, project picker -> "New project" -> any name (e.g. "Streamlink backups") -> Create. Make sure it is selected.
  3. Menu -> "APIs & Services" -> "Library" -> search "Google Drive API" -> open it -> "Enable".
  4. Menu -> "APIs & Services" -> "OAuth consent screen" (newer consoles call this area "Google Auth Platform").
     Click "Get started" if shown, then: App name (anything), User support email (yours), Audience / user type "External",
     contact email (yours), accept the policy, Create.
  5. In that area open "Audience" (older consoles: the "Test users" section) -> "Add users" -> add your own Google
     address -> Save. Leave the app in "Testing" mode; no Google review is needed.
     (In Testing mode Google makes the sign-in expire after 7 days; then just press Sign in again.
     "Publish app" removes that limit but may show an "unverified app" warning, which is fine for your own use.)
  6. "Clients" (older consoles: "Credentials" -> "+ Create credentials" -> "OAuth client ID") -> "Create client" ->
     Application type: "Desktop app" -> any name -> Create.
  7. Copy the "Client ID" and the "Client secret" (the dialog shows them; or open the client later) into
     this app's Settings (Google Drive backup), press "Sign in", and choose your account in the browser.
     Google warns "Google hasn't verified this app": click "Continue" (it's your own app), and tick the Drive
     permission checkbox if shown.

Settings used: gdrive_client_id, gdrive_client_secret.
Files: data/gdrive-token.json (refresh token, access token, folder id, last upload - keep it private)."""


TOKEN_FILE = os.path.join(DATA_DIR, "gdrive-token.json")
AUTH_URL = "https://accounts.google.com/o/oauth2/v2/auth"
TOKEN_URL = "https://oauth2.googleapis.com/token"
REVOKE_URL = "https://oauth2.googleapis.com/revoke"
API = "https://www.googleapis.com/drive/v3"
UPLOAD_API = "https://www.googleapis.com/upload/drive/v3"
SCOPE = "https://www.googleapis.com/auth/drive.file"
FOLDER_NAME = "Oshi Deck backups"                  # only the name of a newly created folder
OLD_FOLDER_NAME = "Streamlink YouTube GUI backups"  # before 2.0: still used when it exists
FOLDER_MIME = "application/vnd.google-apps.folder"
from core.desktop.backup import BACKUP_RX       # both name prefixes (old backups stay usable)  # noqa: E402
KEEP_DAYS = 30
SIGN_IN_TIMEOUT = 300
HTTP_TIMEOUT = 60
UPLOAD_TIMEOUT = 600

SIGNED_IN_PAGE = (b"<!doctype html><meta charset=utf-8><title>Signed in</title>"
                  b"<body style='font-family:sans-serif;text-align:center;margin-top:20vh'>"
                  b"<h2>Signed in - you can close this window</h2>")
FAILED_PAGE = (b"<!doctype html><meta charset=utf-8><title>Sign-in failed</title>"
               b"<body style='font-family:sans-serif;text-align:center;margin-top:20vh'>"
               b"<h2>Sign-in did not work - you can close this window and try again in the app</h2>")


class GDriveError(Exception):
    """A readable message for the user."""


# ------------------------------------------------------------------ pure helpers
def _b64url(raw):
    return base64.urlsafe_b64encode(raw).rstrip(b"=").decode("ascii")


def pkce_pair():
    """-> (code_verifier, code_challenge) with method S256."""
    verifier = _b64url(secrets.token_bytes(64))                 # 86 chars, within the allowed 43..128
    return verifier, _b64url(hashlib.sha256(verifier.encode("ascii")).digest())


def consent_url(client_id, redirect_uri, state, code_challenge):
    q = {"client_id": client_id, "redirect_uri": redirect_uri, "response_type": "code", "scope": SCOPE,
         "access_type": "offline", "prompt": "consent", "state": state,
         "code_challenge": code_challenge, "code_challenge_method": "S256"}
    return AUTH_URL + "?" + urllib.parse.urlencode(q)


def parse_redirect(path, expected_state):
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
            return None, "Access was denied in the browser. Sign in again and allow the Drive permission."
        return None, f"Google refused the sign-in ({err})."
    return one("code"), None


def _parse_time(s):
    try:
        d = datetime.fromisoformat(s.replace("Z", "+00:00"))
        if d.tzinfo is None:
            d = d.replace(tzinfo=timezone.utc)
        return d.timestamp()
    except (ValueError, AttributeError):
        return None


def _multipart(meta, data, mime="application/zip"):
    boundary = "sl" + secrets.token_hex(12)
    head = (f"--{boundary}\r\nContent-Type: application/json; charset=UTF-8\r\n\r\n"
            + json.dumps(meta) + f"\r\n--{boundary}\r\nContent-Type: {mime}\r\n\r\n").encode("utf-8")
    return head + data + f"\r\n--{boundary}--".encode("ascii"), f"multipart/related; boundary={boundary}"


def _api_error(r):
    """A readable message for a failed Drive response."""
    try:
        e = (r.json() or {}).get("error") or {}
    except Exception:
        e = {}
    if not isinstance(e, dict):
        e = {"message": str(e)}
    reasons = " ".join(str(x.get("reason", "")) for x in e.get("errors", []) if isinstance(x, dict))
    msg = e.get("message") or ""
    code = r.status_code
    if code == 401:
        return "Google Drive sign-in is no longer valid. Sign in again."
    if code == 403:
        if "storageQuotaExceeded" in reasons or "quota" in msg.lower() and "storage" in msg.lower():
            return "Your Google Drive is full - free some space and try again."
        if "accessNotConfigured" in reasons or "has not been used" in msg or "is disabled" in msg:
            return "The Google Drive API isn't enabled for your Google Cloud project (see the setup steps)."
        if "rateLimit" in reasons or "userRateLimit" in reasons:
            return "Google Drive says too many requests - try again in a few minutes."
        return "Google Drive refused access (403). Sign in again and allow the Drive permission." + (f" ({msg})" if msg else "")
    if code == 429:
        return "Google Drive says too many requests - try again in a few minutes."
    if code >= 500:
        return f"Google Drive had a problem on its side ({code}). Try again later."
    return f"Google Drive error {code}" + (f": {msg}" if msg else "")


# ------------------------------------------------------------------ the service
class GDrive:
    def __init__(self, settings, log, on_signed_in=None):
        self.settings = settings
        self.log = log
        self.on_signed_in = on_signed_in
        self.error = ""
        self._lock = threading.RLock()
        self._server = None
        self._cancel = threading.Event()

    # ---- token file
    def _load(self):
        d = read_json(TOKEN_FILE, {})
        return d if isinstance(d, dict) else {}

    def _save(self, **changes):
        with self._lock:
            d = self._load()
            d.update(changes)
            write_json(TOKEN_FILE, d, indent=2)
            return d

    def _client(self):
        return ((self.settings.get("gdrive_client_id") or "").strip(),
                (self.settings.get("gdrive_client_secret") or "").strip())

    def is_configured(self):
        cid, sec = self._client()
        return bool(cid and sec)

    def is_signed_in(self):
        return bool(self._load().get("refresh_token"))

    def status(self):
        d = self._load()
        return {"configured": self.is_configured(), "signed_in": bool(d.get("refresh_token")),
                "folder_id": d.get("folder_id", ""),
                "folder_name": d.get("folder_name") or (OLD_FOLDER_NAME if d.get("folder_id") else FOLDER_NAME),
                "last_upload": d.get("last_upload", 0), "error": self.error}

    def _warn(self, msg):
        try:
            self.log("gdrive", "warning", msg)
        except Exception:
            pass

    # ---- sign in
    def begin_sign_in(self, on_signed_in=None):
        """Start the loopback server. -> {"url"} to open in a browser / window, or {"error"}.
        Finishes in a background thread (then on_signed_in(status) is called, ok or not)."""
        if not self.is_configured():
            return {"error": "Enter the Client ID and Client secret first (see the setup steps)."}
        cid, sec = self._client()
        self.cancel_sign_in()
        try:
            handler = _make_handler()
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
                    self._exchange(code, verifier, redirect)
                except GDriveError as e:
                    err = str(e)
            self.error = err or ""
            if err:
                self._warn("Google Drive sign-in: " + err)
            if cb:
                try:
                    cb(self.status())
                except Exception:
                    pass

        threading.Thread(target=run, name="gdrive-signin", daemon=True).start()
        return {"url": consent_url(cid, redirect, state, challenge)}

    def cancel_sign_in(self):
        self._cancel.set()

    def _token_request(self, data):
        try:
            r = requests.post(TOKEN_URL, data=data, timeout=HTTP_TIMEOUT)
        except requests.RequestException:
            raise GDriveError("Couldn't reach Google (no internet?).")
        try:
            body = r.json()
        except Exception:
            body = {}
        if r.status_code != 200 or not isinstance(body, dict) or not body.get("access_token"):
            err = body.get("error", "") if isinstance(body, dict) else ""
            if err == "invalid_grant":
                raise GDriveError("The Google Drive sign-in expired or was revoked. Sign in again.")
            if err in ("invalid_client", "unauthorized_client"):
                raise GDriveError("Google rejected the Client ID / secret. Check them in Settings.")
            raise GDriveError(f"Google sign-in failed ({err or r.status_code}).")
        return body

    def _exchange(self, code, verifier, redirect):
        cid, sec = self._client()
        b = self._token_request({"grant_type": "authorization_code", "code": code, "code_verifier": verifier,
                                 "client_id": cid, "client_secret": sec, "redirect_uri": redirect})
        if not b.get("refresh_token"):
            raise GDriveError("Google didn't return a long-lived sign-in. Sign in again.")
        self._save(refresh_token=b["refresh_token"], access_token=b["access_token"],
                   expires_at=time.time() + int(b.get("expires_in", 3600)))

    def _access(self, force=False):
        with self._lock:
            d = self._load()
            rt = d.get("refresh_token")
            if not rt:
                raise GDriveError("Not signed in to Google Drive.")
            if not force and d.get("access_token") and d.get("expires_at", 0) - 60 > time.time():
                return d["access_token"]
            cid, sec = self._client()
            b = self._token_request({"grant_type": "refresh_token", "refresh_token": rt,
                                     "client_id": cid, "client_secret": sec})
            self._save(access_token=b["access_token"], expires_at=time.time() + int(b.get("expires_in", 3600)),
                       **({"refresh_token": b["refresh_token"]} if b.get("refresh_token") else {}))
            return b["access_token"]

    def sign_out(self):
        d = self._load()
        tok = d.get("refresh_token") or d.get("access_token")
        if tok:
            try:
                requests.post(REVOKE_URL, data={"token": tok}, timeout=15)
            except Exception:
                pass
        try:
            os.remove(TOKEN_FILE)
        except FileNotFoundError:
            pass
        except OSError as e:
            return {"ok": False, "message": f"Couldn't remove the sign-in: {e}"}
        self.error = ""
        return {"ok": True, "message": "Signed out of Google Drive."}

    # ---- Drive calls
    def _call(self, method, url, **kw):
        """Authorised request; a 401 refreshes the token once and retries. -> Response (any status but 401)."""
        kw.setdefault("timeout", HTTP_TIMEOUT)
        extra = kw.pop("headers", None) or {}
        for attempt in (0, 1):
            tok = self._access(force=attempt == 1)
            headers = dict(extra)
            headers["Authorization"] = "Bearer " + tok
            try:
                r = requests.request(method, url, headers=headers, **kw)
            except requests.RequestException:
                raise GDriveError("Couldn't reach Google Drive (no internet?).")
            if r.status_code != 401:
                return r
        raise GDriveError("Google Drive sign-in is no longer valid. Sign in again.")

    def _ensure_folder(self):
        fid = self._load().get("folder_id")
        if fid:
            r = self._call("GET", f"{API}/files/{fid}", params={"fields": "id,trashed"})
            if r.status_code == 200 and not (r.json() or {}).get("trashed"):
                return fid
            if r.status_code not in (200, 404):
                raise GDriveError(_api_error(r))
        # no stored folder (or it's gone): the app's own folder by its old name, then the new one, before making one
        for name in (OLD_FOLDER_NAME, FOLDER_NAME):
            fid = self._find_folder(name)
            if fid:
                self._save(folder_id=fid, folder_name=name)
                return fid
        r = self._call("POST", f"{API}/files", params={"fields": "id"},
                       json={"name": FOLDER_NAME, "mimeType": FOLDER_MIME})
        if r.status_code != 200:
            raise GDriveError(_api_error(r))
        fid = r.json()["id"]
        self._save(folder_id=fid, folder_name=FOLDER_NAME)
        return fid

    def _find_folder(self, name):
        """The id of a folder with this name that the app made (drive.file only sees those), or None."""
        q = f"name='{name}' and mimeType='{FOLDER_MIME}' and trashed=false"
        r = self._call("GET", f"{API}/files", params={"q": q, "fields": "files(id,name)", "pageSize": 10})
        if r.status_code != 200:
            raise GDriveError(_api_error(r))
        files = [f for f in (r.json() or {}).get("files") or [] if f.get("id") and f.get("name") == name]
        return files[0]["id"] if files else None

    def upload(self, path):
        """Upload one backup zip, then prune old ones. Never raises. -> {"ok", "message"}"""
        try:
            return self._upload(path)
        except GDriveError as e:
            self.error = str(e)
            self._warn("Google Drive upload: " + str(e))
            return {"ok": False, "message": str(e)}
        except Exception as e:
            self.error = f"Google Drive upload failed: {e}"
            self._warn(self.error)
            return {"ok": False, "message": self.error}

    def _upload(self, path):
        if not self.is_configured():
            raise GDriveError("Google Drive isn't set up (Client ID / secret missing).")
        if not self.is_signed_in():
            raise GDriveError("Not signed in to Google Drive.")
        try:
            with open(path, "rb") as f:
                data = f.read()
        except OSError as e:
            raise GDriveError(f"Couldn't read the backup file: {e}")
        name = os.path.basename(path)
        for attempt in (0, 1):
            folder = self._ensure_folder()
            body, ctype = _multipart({"name": name, "parents": [folder]}, data)
            r = self._call("POST", f"{UPLOAD_API}/files", params={"uploadType": "multipart", "fields": "id,name"},
                           data=body, headers={"Content-Type": ctype}, timeout=UPLOAD_TIMEOUT)
            if r.status_code == 404 and attempt == 0:          # folder gone: make a new one
                self._save(folder_id="")
                continue
            break
        if r.status_code != 200:
            raise GDriveError(_api_error(r))
        self._save(last_upload=time.time())
        self.error = ""
        removed = 0
        try:
            removed = self._prune(folder)
        except GDriveError as e:
            self._warn("Google Drive cleanup: " + str(e))
        msg = f"Uploaded {name} to Google Drive"
        if removed:
            msg += f" (removed {removed} old backup{'s' if removed != 1 else ''})"
        return {"ok": True, "message": msg}

    def list_backups(self):
        """Our backup zips in the app's Drive folder, newest first: [{id, name, time, size}]."""
        folder = self._ensure_folder()
        out, token = [], None
        while True:
            params = {"q": f"'{folder}' in parents and trashed=false", "fields": "nextPageToken,files(id,name,createdTime,size)",
                      "pageSize": 200, "orderBy": "createdTime desc"}
            if token:
                params["pageToken"] = token
            r = self._call("GET", f"{API}/files", params=params)
            if r.status_code != 200:
                raise GDriveError(_api_error(r))
            j = r.json() or {}
            for f in j.get("files", []):
                if BACKUP_RX.match(f.get("name", "")):
                    out.append({"id": f["id"], "name": f["name"], "time": _parse_time(f.get("createdTime", "")),
                                "size": int(f.get("size") or 0)})
            token = j.get("nextPageToken")
            if not token:
                return out

    def download(self, file_id, dest, max_bytes=300 * 1024 * 1024):
        """One backup zip -> dest (streamed, size-capped; dest.part renamed when complete)."""
        if not re.match(r"^[A-Za-z0-9_-]{10,}$", str(file_id or "")):
            raise GDriveError("Not a Drive file id")
        r = self._call("GET", f"{API}/files/{file_id}", params={"alt": "media"}, stream=True, timeout=UPLOAD_TIMEOUT)
        if r.status_code != 200:
            raise GDriveError(_api_error(r))
        got = 0
        with open(dest + ".part", "wb") as f:
            for chunk in r.iter_content(1 << 16):
                got += len(chunk)
                if got > max_bytes:
                    f.close()
                    os.remove(dest + ".part")
                    raise GDriveError("That file is too big to be one of the app's backups")
                f.write(chunk)
        os.replace(dest + ".part", dest)
        return dest

    def _prune(self, folder, now=None):
        """Delete our own backup zips in the folder older than KEEP_DAYS. -> how many."""
        now = now or time.time()
        removed = 0
        token = None
        while True:
            params = {"q": f"'{folder}' in parents and trashed=false", "fields": "nextPageToken,files(id,name,createdTime)",
                      "pageSize": 200}
            if token:
                params["pageToken"] = token
            r = self._call("GET", f"{API}/files", params=params)
            if r.status_code != 200:
                raise GDriveError(_api_error(r))
            j = r.json() or {}
            for f in j.get("files", []):
                t = _parse_time(f.get("createdTime", ""))
                if BACKUP_RX.match(f.get("name", "")) and t is not None and now - t > KEEP_DAYS * 86400:
                    d = self._call("DELETE", f"{API}/files/{f['id']}")
                    if d.status_code in (200, 204):
                        removed += 1
            token = j.get("nextPageToken")
            if not token:
                return removed


def _make_handler():
    class Handler(http.server.BaseHTTPRequestHandler):
        def do_GET(self):
            code, err = parse_redirect(self.path, self.server.state)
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

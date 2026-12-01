"""Upload the backup zips to your own Google Drive (Drive API v3, only `requests` + the standard library).

The app only gets the narrow scope "drive.file": it can see and change ONLY files it created itself
(its backup folder and the zips in it), nothing else in your Drive.

The one-time setup steps are SETUP_TEXT below (also shown in Settings > Backups).
"""
import json
import os
import re
import secrets
import time
from datetime import datetime, timezone

import requests

from core.desktop import googleauth
from core.desktop.googleauth import (AUTH_URL, FAILED_PAGE, REVOKE_URL, SIGN_IN_TIMEOUT, SIGNED_IN_PAGE,  # noqa: F401
                                      TOKEN_URL, GoogleAuth, GoogleAuthError, pkce_pair)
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
API = "https://www.googleapis.com/drive/v3"
UPLOAD_API = "https://www.googleapis.com/upload/drive/v3"
SCOPE = "https://www.googleapis.com/auth/drive.file"
FOLDER_NAME = "Oshi Deck backups"                  # only the name of a newly created folder
OLD_FOLDER_NAME = "Streamlink YouTube GUI backups"  # before 2.0: still used when it exists
FOLDER_MIME = "application/vnd.google-apps.folder"
from core.desktop.backup import BACKUP_RX       # both name prefixes (old backups stay usable)  # noqa: E402
KEEP_DAYS = 30
HTTP_TIMEOUT = 60
UPLOAD_TIMEOUT = 600

class GDriveError(GoogleAuthError):
    """A readable message for the user."""


# ------------------------------------------------------------------ pure helpers
def consent_url(client_id, redirect_uri, state, code_challenge):
    return googleauth.consent_url(client_id, redirect_uri, state, code_challenge, SCOPE)


def parse_redirect(path, expected_state):
    return googleauth.parse_redirect(path, expected_state, "Drive")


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
    """The Google OAuth part (sign-in, token file, refresh, authorised calls) is core/desktop/googleauth.py."""

    def __init__(self, settings, log, on_signed_in=None):
        self.settings = settings
        self.log = log
        self.on_signed_in = on_signed_in
        self._auth = GoogleAuth(settings, log, lambda: TOKEN_FILE, SCOPE, "Google Drive", "gdrive", "Drive",
                                lambda: self.status(), error_cls=GDriveError, on_signed_in=on_signed_in)
        self._lock = self._auth._lock

    @property
    def error(self):
        return self._auth.error

    @error.setter
    def error(self, v):
        self._auth.error = v

    # ---- token file / sign-in (delegated)
    def _load(self):
        return self._auth.load()

    def _save(self, **changes):
        return self._auth.save(**changes)

    def _client(self):
        return self._auth.client()

    def is_configured(self):
        return self._auth.is_configured()

    def is_signed_in(self):
        return self._auth.is_signed_in()

    def status(self):
        d = self._load()
        return {"configured": self.is_configured(), "signed_in": bool(d.get("refresh_token")),
                "folder_id": d.get("folder_id", ""),
                "folder_name": d.get("folder_name") or (OLD_FOLDER_NAME if d.get("folder_id") else FOLDER_NAME),
                "last_upload": d.get("last_upload", 0), "error": self.error}

    def _warn(self, msg):
        self._auth.warn(msg)

    def begin_sign_in(self, on_signed_in=None):
        """-> {"url"} to open in a browser, or {"error"}; finishes in a background thread (see GoogleAuth)."""
        return self._auth.begin_sign_in(on_signed_in)

    def cancel_sign_in(self):
        self._auth.cancel_sign_in()

    def _token_request(self, data):
        return self._auth.token_request(data)

    def _exchange(self, code, verifier, redirect):
        return self._auth.exchange(code, verifier, redirect)

    def _access(self, force=False):
        return self._auth.access(force)

    def sign_out(self):
        return self._auth.sign_out()

    # ---- Drive calls
    def _call(self, method, url, **kw):
        """Authorised request; a 401 refreshes the token once and retries. -> Response (any status but 401)."""
        return self._auth.call(method, url, **kw)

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

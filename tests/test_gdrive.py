"""Checks the Google Drive backup upload (core/desktop/gdrive.py) with everything stubbed.

Run:  python tests/test_gdrive.py      (no Google requests, no credentials; token file in a scratch folder)
"""
import hashlib
import json
import os
import shutil
import sys
import tempfile
import threading
import time
import urllib.parse
import urllib.request

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "app"))
from core.desktop import gdrive  # noqa: E402

ok = True


def check(cond, msg):
    global ok
    print(("ok   " if cond else "FAIL ") + msg)
    ok &= bool(cond)


class Resp:
    def __init__(self, status=200, body=None):
        self.status_code = status
        self._b = body if body is not None else {}
        self.text = json.dumps(self._b)

    def json(self):
        return self._b


class Net:
    """Stand-in for requests.post / requests.request: records calls, answers from a small fake Drive."""

    def __init__(self):
        self.calls = []
        self.files = {}          # id -> {name, parents, createdTime}
        self.n = 0
        self.fail_next_401 = 0
        self.token_n = 0

    def post(self, url, data=None, timeout=None, **kw):
        self.calls.append(("POST", url, data))
        if url == gdrive.REVOKE_URL:
            return Resp(200)
        if data.get("grant_type") == "authorization_code":
            return Resp(200, {"access_token": "AT1", "refresh_token": "RT1", "expires_in": 3600})
        self.token_n += 1
        return Resp(200, {"access_token": f"AT-r{self.token_n}", "expires_in": 3600})

    def request(self, method, url, headers=None, params=None, json=None, data=None, timeout=None):
        self.calls.append((method, url, {"headers": headers, "params": params, "json": json, "data": data}))
        if self.fail_next_401:
            self.fail_next_401 -= 1
            return Resp(401, {"error": {"message": "expired"}})
        if method == "POST" and url.endswith("/upload/drive/v3/files"):
            head = data.split(b"\r\n\r\n", 2)[1].split(b"\r\n--")[0]
            meta = __import__("json").loads(head.decode("utf-8"))
            self.n += 1
            fid = f"f{self.n}"
            self.files[fid] = {"id": fid, "name": meta["name"], "parents": meta["parents"],
                               "createdTime": time.strftime("%Y-%m-%dT%H:%M:%S.000Z", time.gmtime())}
            return Resp(200, {"id": fid, "name": meta["name"]})
        if method == "POST" and url.endswith("/drive/v3/files"):
            self.n += 1
            fid = f"d{self.n}"
            self.files[fid] = {"id": fid, "name": json["name"], "parents": [], "folder": True}
            return Resp(200, {"id": fid})
        if method == "GET" and url.endswith("/drive/v3/files"):
            folder = params["q"].split("'")[1]
            return Resp(200, {"files": [f for f in self.files.values() if folder in f.get("parents", [])]})
        if method == "GET":
            fid = url.rsplit("/", 1)[1]
            return Resp(200, {"id": fid}) if fid in self.files else Resp(404, {"error": {"message": "nf"}})
        if method == "DELETE":
            self.files.pop(url.rsplit("/", 1)[1], None)
            return Resp(204)
        return Resp(500)


scratch = tempfile.mkdtemp(prefix="gdrive-test-")
real_post, real_request = gdrive.requests.post, gdrive.requests.request
try:
    gdrive.TOKEN_FILE = os.path.join(scratch, "gdrive-token.json")
    net = Net()
    gdrive.requests.post = net.post
    gdrive.requests.request = net.request

    # --- pure helpers
    v, c = gdrive.pkce_pair()
    check(43 <= len(v) <= 128, f"pkce verifier length {len(v)}")
    exp = __import__("base64").urlsafe_b64encode(hashlib.sha256(v.encode()).digest()).rstrip(b"=").decode()
    check(c == exp, "pkce challenge is S256 of the verifier")
    check(gdrive.pkce_pair()[0] != v, "pkce verifiers differ")

    u = gdrive.consent_url("CID", "http://127.0.0.1:5555", "ST", c)
    q = urllib.parse.parse_qs(urllib.parse.urlparse(u).query)
    check(u.startswith("https://accounts.google.com/o/oauth2/v2/auth?"), "consent url host")
    check(q["scope"] == ["https://www.googleapis.com/auth/drive.file"], "only the drive.file scope")
    check(q["access_type"] == ["offline"] and q["prompt"] == ["consent"] and q["response_type"] == ["code"], "offline + consent + code")
    check(q["code_challenge"] == [c] and q["code_challenge_method"] == ["S256"], "PKCE params in the url")
    check(q["state"] == ["ST"] and q["redirect_uri"] == ["http://127.0.0.1:5555"] and q["client_id"] == ["CID"], "state / redirect / client id")

    check(gdrive.parse_redirect("/?code=abc&state=ST", "ST") == ("abc", None), "parse_redirect: code")
    code, err = gdrive.parse_redirect("/?code=abc&state=XX", "ST")
    check(code is None and err and "state" in err, "parse_redirect: wrong state refused")
    code, err = gdrive.parse_redirect("/?error=access_denied&state=ST", "ST")
    check(code is None and err and "denied" in err, "parse_redirect: access_denied")
    check(gdrive.parse_redirect("/favicon.ico", "ST") == (None, None), "parse_redirect: unrelated path ignored")

    # --- sign in via the real loopback listener (local only), exchange stubbed
    settings = {"gdrive_client_id": "CID", "gdrive_client_secret": "SEC"}
    logs = []
    g = gdrive.GDrive(settings, lambda *a: logs.append(a))
    check(g.is_configured() and not g.is_signed_in(), "configured, not signed in")
    check(not gdrive.GDrive({}, print).is_configured(), "not configured without client id/secret")
    check("error" in gdrive.GDrive({}, print).begin_sign_in(), "begin_sign_in refuses when not configured")
    done = threading.Event()
    got = []
    r = g.begin_sign_in(on_signed_in=lambda st: (got.append(st), done.set()))
    q = urllib.parse.parse_qs(urllib.parse.urlparse(r["url"]).query)
    redirect, state = q["redirect_uri"][0], q["state"][0]
    check(redirect.startswith("http://127.0.0.1:"), "redirect is loopback")
    try:
        urllib.request.urlopen(redirect + "/favicon.ico", timeout=5)
    except Exception:
        pass
    page = urllib.request.urlopen(redirect + "/?" + urllib.parse.urlencode({"code": "THECODE", "state": state}), timeout=5).read()
    check(b"Signed in" in page, "browser gets the signed-in page")
    check(done.wait(10), "on_signed_in called")
    ex = [c for c in net.calls if c[0] == "POST" and c[1] == gdrive.TOKEN_URL and c[2].get("grant_type") == "authorization_code"]
    check(ex and ex[0][2]["code"] == "THECODE" and ex[0][2]["code_verifier"] and ex[0][2]["redirect_uri"] == redirect, "code exchanged with verifier + redirect")
    tok = json.load(open(gdrive.TOKEN_FILE, encoding="utf-8"))
    check(tok["refresh_token"] == "RT1" and tok["access_token"] == "AT1" and tok["expires_at"] > time.time(), "token file saved")
    check(g.is_signed_in() and got[0]["signed_in"] and not got[0]["error"], "status signed in")
    check(not any("RT1" in str(x) or "AT1" in str(x) for x in logs), "no tokens in the log")

    # wrong state -> no exchange, error reported
    done.clear()
    got.clear()
    n_before = len(net.calls)
    r = g.begin_sign_in(on_signed_in=lambda st: (got.append(st), done.set()))
    q = urllib.parse.parse_qs(urllib.parse.urlparse(r["url"]).query)
    urllib.request.urlopen(q["redirect_uri"][0] + "/?code=X&state=bad", timeout=5).read()
    check(done.wait(10) and got[0]["error"] and len(net.calls) == n_before, "bad state: error, no token exchange")

    # --- refresh when expired
    tok = json.load(open(gdrive.TOKEN_FILE, encoding="utf-8"))
    tok["expires_at"] = time.time() - 10
    json.dump(tok, open(gdrive.TOKEN_FILE, "w", encoding="utf-8"))
    check(g._access() == "AT-r1", "expired token refreshed")
    check(json.load(open(gdrive.TOKEN_FILE, encoding="utf-8"))["refresh_token"] == "RT1", "refresh token kept")
    check(g._access() == "AT-r1" and net.token_n == 1, "fresh token reused")

    # --- upload: folder create, multipart, prune
    zip_new = os.path.join(scratch, "OshiDeck-backup-2026-11-25-1200.zip")
    open(zip_new, "wb").write(b"PK-fake-zip")
    old = time.strftime("%Y-%m-%dT%H:%M:%S.000Z", time.gmtime(time.time() - 40 * 86400))
    net.files["old1"] = {"id": "old1", "name": "StreamlinkYouTubeGUI-backup-2026-01-01-0900.zip", "parents": ["d1"], "createdTime": old}
    net.files["old2"] = {"id": "old2", "name": "notes-from-user.zip", "parents": ["d1"], "createdTime": old}
    net.files["rec"] = {"id": "rec", "name": "StreamlinkYouTubeGUI-backup-2026-11-20-0900.zip", "parents": ["d1"],
                        "createdTime": time.strftime("%Y-%m-%dT%H:%M:%S.000Z", time.gmtime(time.time() - 5 * 86400))}
    res = g.upload(zip_new)
    check(res["ok"], "upload ok: " + res["message"])
    folders = [f for f in net.files.values() if f.get("folder")]
    check(len(folders) == 1 and folders[0]["name"] == "Oshi Deck backups", "folder created once (new name)")
    check(json.load(open(gdrive.TOKEN_FILE, encoding="utf-8"))["folder_id"] == folders[0]["id"], "folder id remembered")
    up = [c for c in net.calls if c[1].endswith("/upload/drive/v3/files")][-1]
    check(up[2]["params"]["uploadType"] == "multipart" and b"PK-fake-zip" in up[2]["data"]
          and b'"parents": ["d1"]' in up[2]["data"] and up[2]["headers"]["Authorization"].startswith("Bearer "), "multipart body, parent, bearer")
    check("old1" not in net.files, "old backup pruned")
    check("old2" in net.files and "rec" in net.files, "other names and recent backups kept")
    check(os.path.basename(zip_new) in [f["name"] for f in net.files.values()], "new zip is in Drive")
    n_folders = len(folders)
    check(g.upload(zip_new)["ok"] and len([f for f in net.files.values() if f.get("folder")]) == n_folders, "second upload reuses the folder")
    check(g.status()["last_upload"] > 0 and g.status()["folder_id"] == "d1", "status shows last upload + folder")

    # folder deleted in Drive -> re-created
    del net.files["d1"]
    check(g.upload(zip_new)["ok"] and g.status()["folder_id"] != "d1", "missing folder re-created")

    # --- 401 -> refresh -> retry
    t0 = net.token_n
    net.fail_next_401 = 1
    check(g.upload(zip_new)["ok"] and net.token_n == t0 + 1, "401 -> token refreshed once -> retry ok")
    net.fail_next_401 = 5
    res = g.upload(zip_new)
    check(not res["ok"] and "Sign in again" in res["message"], "persistent 401 -> sign in again message")
    net.fail_next_401 = 0

    # --- error mapping, never raises
    bad = {"error": {"message": "full", "errors": [{"reason": "storageQuotaExceeded"}]}}
    check("full" in gdrive._api_error(Resp(403, bad)), "quota message")
    check("enabled" in gdrive._api_error(Resp(403, {"error": {"errors": [{"reason": "accessNotConfigured"}]}})), "API not enabled message")

    def boom(*a, **k):
        raise gdrive.requests.ConnectionError("down")
    gdrive.requests.request = boom
    res = g.upload(zip_new)
    check(not res["ok"] and "internet" in res["message"], "network down -> readable message")
    check(not g.upload(os.path.join(scratch, "missing.zip"))["ok"], "missing file -> not ok, no raise")
    gdrive.requests.request = net.request

    # --- sign out
    res = g.sign_out()
    check(res["ok"] and not os.path.exists(gdrive.TOKEN_FILE) and not g.is_signed_in(), "sign_out deletes the token file")
    check(not g.upload(zip_new)["ok"], "upload after sign-out refused")
finally:
    gdrive.requests.post, gdrive.requests.request = real_post, real_request
    shutil.rmtree(scratch, ignore_errors=True)

# Settings > Backups "How to set it up": a real constant (the built app may drop docstrings - it showed "...")
from api.vtuber import VTuberApi  # noqa: E402
guide = VTuberApi.drive_setup_text(None)
check(guide.startswith("SETUP") and "Client ID" in guide and "Desktop app" in guide and len(guide) > 1000,
      "the Drive setup guide comes from SETUP_TEXT, full text")

print("\nALL OK" if ok else "\nSOME CHECKS FAILED")
sys.exit(0 if ok else 1)

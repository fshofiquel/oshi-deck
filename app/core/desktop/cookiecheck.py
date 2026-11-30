"""Is a cookies.txt still a usable YouTube sign-in? (Settings > Accounts & keys > cookies.txt > Check)

file_status(path) looks at the file only (no network): readable Netscape format, YouTube sign-in cookies
present, not expired. The API then asks YouTube which account it is (innertube.account()).
"""
import http.cookiejar
import os
import time

SIGNIN = ("SAPISID", "__Secure-3PAPISID")                 # what makes requests count as signed in
SESSION = ("SAPISID", "__Secure-3PAPISID", "__Secure-3PSID", "SID", "LOGIN_INFO")
EXPORT_TIP = ("Export it again from a private / incognito window: sign in to youtube.com there, export "
              "the cookies, then close that window - a session you keep using in a normal window gets "
              "rotated by YouTube and the exported copy stops working.")


def file_status(path, now=None):
    """-> {"ok": bool, "message", "expires": epoch or None, "jar": MozillaCookieJar or None}"""
    now = now or time.time()
    if not path:
        return {"ok": False, "message": "No cookies.txt set.", "expires": None, "jar": None}
    if not os.path.isfile(path):
        return {"ok": False, "message": f"File not found: {path}", "expires": None, "jar": None}
    jar = http.cookiejar.MozillaCookieJar()
    try:
        jar.load(path, ignore_discard=True, ignore_expires=True)
    except Exception:
        return {"ok": False, "message": "Not a cookies.txt in Netscape format (export it with a cookies.txt browser extension).",
                "expires": None, "jar": None}
    yt = [c for c in jar if (c.domain or "").lstrip(".").endswith("youtube.com")]
    if not yt:
        return {"ok": False, "message": "No youtube.com cookies in this file. " + EXPORT_TIP, "expires": None, "jar": None}
    if not any(c.name in SIGNIN for c in yt):
        return {"ok": False, "message": "These YouTube cookies aren't signed in (no SAPISID). " + EXPORT_TIP,
                "expires": None, "jar": None}
    exp = [c.expires for c in yt if c.name in SESSION and c.expires]
    first = min(exp) if exp else None
    if first and first < now:
        return {"ok": False, "message": "The sign-in cookies expired on " + time.strftime("%Y-%m-%d", time.localtime(first)) + ". " + EXPORT_TIP,
                "expires": first, "jar": jar}
    return {"ok": True, "message": "Looks valid", "expires": first, "jar": jar}

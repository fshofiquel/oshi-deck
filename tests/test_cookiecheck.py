"""Checks the cookies.txt check (core/desktop/cookiecheck.py): missing file, wrong format, no YouTube
cookies, not signed in, expired, valid. Made-up cookie files in a scratch folder only.

Run:  python tests/test_cookiecheck.py
"""
import os
import shutil
import sys
import tempfile
import time

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "app"))
from core.desktop import cookiecheck  # noqa: E402

ok = True


def check(cond, msg):
    global ok
    print(("ok   " if cond else "FAIL ") + msg)
    ok &= bool(cond)


def cookie_file(folder, name, rows):
    p = os.path.join(folder, name)
    with open(p, "w", encoding="utf-8") as f:
        f.write("# Netscape HTTP Cookie File\n")
        for domain, cname, exp in rows:
            f.write(f"{domain}\tTRUE\t/\tTRUE\t{exp}\t{cname}\tvalue\n")
    return p


scratch = tempfile.mkdtemp(prefix="cookiecheck-test-")
try:
    now = time.time()
    later, past = int(now + 86400 * 300), int(now - 86400)
    check(not cookiecheck.file_status("")["ok"], "no path: not ok")
    check("not found" in cookiecheck.file_status(os.path.join(scratch, "nope.txt"))["message"], "missing file reported")
    junk = os.path.join(scratch, "junk.txt")
    open(junk, "w").write("this is not a cookie file")
    check("Netscape" in cookiecheck.file_status(junk)["message"], "wrong format reported")
    other = cookie_file(scratch, "other.txt", [(".example.com", "SID", later)])
    check("No youtube.com cookies" in cookiecheck.file_status(other)["message"], "no YouTube cookies reported")
    anon = cookie_file(scratch, "anon.txt", [(".youtube.com", "VISITOR_INFO1_LIVE", later)])
    check("aren't signed in" in cookiecheck.file_status(anon)["message"], "signed-out YouTube cookies reported")
    old = cookie_file(scratch, "old.txt", [(".youtube.com", "SAPISID", past), (".youtube.com", "LOGIN_INFO", later)])
    st = cookiecheck.file_status(old, now)
    check(not st["ok"] and "expired" in st["message"], "expired sign-in reported")
    good = cookie_file(scratch, "good.txt", [(".youtube.com", "SAPISID", later), (".youtube.com", "__Secure-3PSID", later - 100)])
    st = cookiecheck.file_status(good, now)
    check(st["ok"] and st["expires"] == later - 100 and st["jar"] is not None, "valid file: ok, earliest expiry reported")
    check("private" in cookiecheck.EXPORT_TIP, "the export tip explains the private-window way")
finally:
    shutil.rmtree(scratch, ignore_errors=True)

print("ALL OK" if ok else "SOME FAILED")
sys.exit(0 if ok else 1)

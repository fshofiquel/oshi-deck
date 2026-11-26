"""Checks the post translation (core/sources/translate.py): parsing Google's answer, caching, errors.

Run:  python tests/test_translate.py      (no network: the HTTP session is stubbed)
"""
import os
import sys

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "app"))
from core.sources import translate  # noqa: E402

ok = True


def check(cond, msg):
    global ok
    print(("ok   " if cond else "FAIL ") + msg)
    ok &= bool(cond)


answer = [[["Hello. ", "こんにちは。", None, None, 10], ["We will stream!", "配信します！", None, None, 3]], None, "ja"]
check(translate.parse(answer) == ("Hello. We will stream!", "ja"), "segments joined, source language read")
for bad in (None, {}, [], [None]):
    try:
        translate.parse(bad)
        check(False, f"bad answer {bad!r} rejected")
    except translate.TranslateError:
        check(True, f"bad answer {bad!r} rejected")


class Resp:
    def __init__(self, code, data=None):
        self.status_code, self._data = code, data
        self.ok = code == 200

    def json(self):
        return self._data


class Session:
    def __init__(self):
        self.calls, self.next = [], Resp(200, answer)

    def post(self, url, params=None, data=None, timeout=None):
        self.calls.append(data["q"])
        return self.next


s = Session()
real = translate._session
translate._session = s
try:
    r = translate.translate("こんにちは。配信します！")
    check(r == {"text": "Hello. We will stream!", "source": "ja"} and len(s.calls) == 1, "translated")
    translate.translate("こんにちは。配信します！")
    check(len(s.calls) == 1, "the same text again: from the cache, no request")
    s.next = Resp(429)
    try:
        translate.translate("別の文")
        check(False, "rate limit reported")
    except translate.TranslateError as e:
        check("limiting" in str(e), "rate limit reported")
    try:
        translate.translate("   ")
        check(False, "empty text refused")
    except translate.TranslateError:
        check(len(s.calls) == 2, "empty text refused without a request")
    s.next = Resp(200, answer)
    translate.translate("x" * 9000)
    check(len(s.calls[-1]) == translate.MAX_CHARS, "long posts: only the first 5000 characters are sent")
finally:
    translate._session = real

print("ALL OK" if ok else "SOME FAILED")
sys.exit(0 if ok else 1)

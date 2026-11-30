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
    def __init__(self, code, data=None, text=""):
        self.status_code, self._data, self.text = code, data, text
        self.ok = code == 200

    def json(self):
        return self._data


class Session:
    """gtx answers with .gtx, the extension endpoint with .ext."""
    def __init__(self):
        self.calls, self.gtx, self.ext = [], Resp(200, answer), Resp(200, [["Hello (ext)", "ja"]])

    def post(self, url, params=None, data=None, timeout=None):
        self.calls.append(("gtx", data["q"]))
        return self.gtx

    def get(self, url, params=None, timeout=None):
        self.calls.append(("ext", params["q"]))
        return self.ext


s = Session()
real = translate._session
translate._session = s
try:
    r = translate.translate("こんにちは。配信します！")
    check(r == {"text": "Hello. We will stream!", "source": "ja", "by": "Google Translate"} and len(s.calls) == 1,
          "translated, and says by which translator")
    translate.translate("こんにちは。配信します！")
    check(len(s.calls) == 1, "the same text again: from the cache, no request")
    s.gtx = Resp(429, text="<html><title>Sorry...</title>")
    r = translate.translate("別の文")
    check(r["text"] == "Hello (ext)" and [c[0] for c in s.calls[1:]] == ["gtx", "ext"], "main endpoint limited: the second one translates")
    n = len(s.calls)
    translate.translate("三つ目")
    check([c[0] for c in s.calls[n:]] == ["ext"], "the limited one rests (not asked again for a while)")
    s.ext = Resp(429)
    try:
        translate.translate("四つ目")
        check(False, "both limited: reported")
    except translate.TranslateError as e:
        check("limiting" in str(e), "both limited: reported")
    translate._REST_UNTIL.clear()
    s.gtx, s.ext = Resp(200, answer), Resp(200, [["x", "ja"]])
    try:
        translate.translate("   ")
        check(False, "empty text refused")
    except translate.TranslateError:
        check(True, "empty text refused without a request")
    translate.translate("x" * 9000)
    check(len(s.calls[-1][1]) == translate.MAX_CHARS, "long posts: only the first 5000 characters are sent")
    check(translate.parse_ext(["just text"]) == ("just text", "") and all(len(c) <= translate.CHUNK for c in translate._chunks(("a" + chr(10)) * 2000)),
          "extension answer shapes; long text sent in pieces")
finally:
    translate._session = real

print("ALL OK" if ok else "SOME FAILED")
sys.exit(0 if ok else 1)

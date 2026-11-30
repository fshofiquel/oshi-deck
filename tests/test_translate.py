"""Checks the post translation (core/sources/translate.py): DeepL's official API with your key - endpoint by
key type, parsing, caching, error messages; no key = no request.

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


answer = {"translations": [{"detected_source_language": "JA", "text": "Good morning~ I slept well"}]}
check(translate.parse(answer) == ("Good morning~ I slept well", "ja"), "DeepL answer read (language lower case)")
for bad in (None, {}, {"translations": []}, {"translations": [{"text": ""}]}):
    try:
        translate.parse(bad)
        check(False, f"bad answer {bad!r} rejected")
    except translate.TranslateError:
        check(True, f"bad answer {bad!r} rejected")
check(translate.endpoint("abc:fx").startswith("https://api-free.deepl.com/")
      and translate.endpoint("abc").startswith("https://api.deepl.com/"), "free keys -> api-free, paid -> api")


class Resp:
    def __init__(self, code, data=None):
        self.status_code, self._data = code, data
        self.ok = code == 200

    def json(self):
        return self._data


class Session:
    def __init__(self):
        self.calls, self.next = [], Resp(200, answer)

    def post(self, url, json=None, headers=None, timeout=None):
        self.calls.append((url, json, headers))
        return self.next


s = Session()
real = translate._session
translate._session = s
try:
    try:
        translate.translate("おはよう", "")
        check(False, "no key: refused")
    except translate.TranslateError:
        check(s.calls == [], "no key: refused, nothing sent")
    r = translate.translate("おはよお～～よく寝た", "k:fx")
    url, body, headers = s.calls[0]
    check(r == {"text": "Good morning~ I slept well", "source": "ja", "by": "DeepL"}, "translated, says DeepL")
    check(url == "https://api-free.deepl.com/v2/translate" and body == {"text": ["おはよお～～よく寝た"], "target_lang": "EN-US"}
          and headers == {"Authorization": "DeepL-Auth-Key k:fx"}, "the documented request: endpoint, body, auth header")
    translate.translate("おはよお～～よく寝た", "k:fx")
    check(len(s.calls) == 1, "the same text again: from the cache")
    for code, word in ((403, "key"), (456, "quota"), (429, "busy"), (500, "500")):
        s.next = Resp(code)
        try:
            translate.translate(f"text {code}", "k:fx")
            check(False, f"HTTP {code} reported")
        except translate.TranslateError as e:
            check(word in str(e), f"HTTP {code}: {e}")
    s.next = Resp(200, answer)
    translate.translate("x" * 9000, "k:fx")
    check(len(s.calls[-1][1]["text"][0]) == translate.MAX_CHARS, "long posts: only the first 5000 characters are sent")
    # testing a key: /v2/usage, nothing spent
    class USession:
        def __init__(self, resp):
            self.resp, self.url = resp, None

        def get(self, url, headers=None, timeout=None):
            self.url = url
            return self.resp
    us = USession(Resp(200, {"character_count": 12345, "character_limit": 500000}))
    translate._session = us
    check(translate.usage("k:fx") == {"used": 12345, "limit": 500000} and us.url == "https://api-free.deepl.com/v2/usage",
          "key test: usage endpoint, counts read")
    us.resp = Resp(403)
    try:
        translate.usage("bad:fx")
        check(False, "bad key reported")
    except translate.TranslateError as e:
        check("accept" in str(e), "bad key reported")
finally:
    translate._session = real

print("ALL OK" if ok else "SOME FAILED")
sys.exit(0 if ok else 1)

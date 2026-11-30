"""Translations of posts (tweets / YouTube community posts) into English, for the Translate button on the
Posts page. Google Translate's free web endpoints, no account or key: the one translate.google.com widgets
use ("gtx") and the one Chrome's translate extension uses ("dict-chrome-ex") - each has its own limits, so
when one says "too many requests" it rests for a while and the other is used. When both refuse, the UI
offers translate.google.com in the browser. Only the text you ask to translate is sent. Results are cached
for the session."""
import threading
import time

import requests

MAX_CHARS = 5000                 # longer posts: the start is translated
CHUNK = 1500                     # the extension endpoint takes the text in the URL: sent in pieces
REST = 30 * 60                   # a provider that said "too many requests" is left alone this long
_CACHE = {}
_LOCK = threading.Lock()
_REST_UNTIL = {}                 # provider -> time it may be asked again
_session = requests.Session()
_session.headers["User-Agent"] = "Mozilla/5.0"


class TranslateError(Exception):
    pass


class _Limited(Exception):
    pass


def parse(data):
    """The gtx endpoint's answer -> (translated text, detected source language code)."""
    if not isinstance(data, list) or not data or not isinstance(data[0], list):
        raise TranslateError("Unexpected answer from Google Translate")
    text = "".join(seg[0] for seg in data[0] if isinstance(seg, list) and seg and isinstance(seg[0], str))
    src = data[2] if len(data) > 2 and isinstance(data[2], str) else ""
    if not text:
        raise TranslateError("Google Translate returned nothing")
    return text, src


def parse_ext(data):
    """The extension endpoint's answer ([["text", "ja"]] or ["text"]) -> (text, source language code)."""
    if isinstance(data, list) and data:
        first = data[0]
        if isinstance(first, list) and first and isinstance(first[0], str):
            return first[0], (first[1] if len(first) > 1 and isinstance(first[1], str) else "")
        if isinstance(first, str):
            return first, ""
    raise TranslateError("Unexpected answer from Google Translate")


def _chunks(text, size=CHUNK):
    """Split at line breaks (else hard) into pieces of at most size characters."""
    out, cur = [], ""
    for line in text.splitlines(keepends=True):
        while len(line) > size:
            if cur:
                out.append(cur)
                cur = ""
            out.append(line[:size])
            line = line[size:]
        if len(cur) + len(line) > size:
            out.append(cur)
            cur = ""
        cur += line
    if cur:
        out.append(cur)
    return out


def _check(r):
    if r.status_code == 429 or (r.status_code in (403, 503) and "sorry" in (r.text or "")[:400].lower()):
        raise _Limited()
    if not r.ok:
        raise TranslateError(f"Google Translate answered {r.status_code}")
    try:
        return r.json()
    except ValueError as e:
        raise TranslateError("Unexpected answer from Google Translate") from e


def _gtx(text, target):
    r = _session.post("https://translate.googleapis.com/translate_a/single",
                      params={"client": "gtx", "sl": "auto", "tl": target, "dt": "t"}, data={"q": text}, timeout=15)
    return parse(_check(r))


def _ext(text, target):
    parts, src = [], ""
    for piece in _chunks(text):
        r = _session.get("https://clients5.google.com/translate_a/t",
                         params={"client": "dict-chrome-ex", "sl": "auto", "tl": target, "q": piece}, timeout=15)
        t, s = parse_ext(_check(r))
        parts.append(t)
        src = src or s
    return "".join(parts) if len(parts) == 1 else "\n".join(p.strip("\n") for p in parts), src


# (id, function, the name shown under a translation) - both are Google's own engine, same quality
PROVIDERS = [("gtx", _gtx, "Google Translate"), ("ext", _ext, "Google Translate")]


def translate(text, target="en"):
    """-> {"text": translation, "source": language code, "by": translator name}. Raises TranslateError."""
    text = (text or "").strip()[:MAX_CHARS]
    if not text:
        raise TranslateError("Nothing to translate")
    key = (target, text)
    with _LOCK:
        if key in _CACHE:
            return dict(_CACHE[key])
    now, limited, last_err = time.time(), False, None
    for name, fn, label in PROVIDERS:
        if _REST_UNTIL.get(name, 0) > now:
            limited = True
            continue
        try:
            out, src = fn(text, target)
        except _Limited:
            _REST_UNTIL[name] = now + REST          # rest this one, try the next
            limited = True
            continue
        except requests.RequestException as e:
            last_err = TranslateError(f"Couldn't reach Google Translate ({e.__class__.__name__})")
            continue
        except TranslateError as e:
            last_err = e
            continue
        res = {"text": out, "source": src, "by": label}
        with _LOCK:
            _CACHE[key] = res
            while len(_CACHE) > 500:
                _CACHE.pop(next(iter(_CACHE)), None)
        return dict(res)
    if limited and last_err is None:
        raise TranslateError("Google Translate is limiting requests right now - try again in a while")
    raise last_err or TranslateError("Translation failed")

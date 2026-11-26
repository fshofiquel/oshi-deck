"""Translations of posts (tweets / YouTube community posts) into English, for the Translate button on the
Posts page. Uses Google Translate's free web endpoint (the one the translate.google.com widgets use): no
account or key, but unofficial - when it refuses, the UI offers translate.google.com in the browser.
Only the text you ask to translate is sent. Results are cached for the session."""
import threading

import requests

URL = "https://translate.googleapis.com/translate_a/single"
MAX_CHARS = 5000                 # what the endpoint takes in one go (longer posts: the start is translated)
_CACHE = {}
_LOCK = threading.Lock()
_session = requests.Session()
_session.headers["User-Agent"] = "Mozilla/5.0"


class TranslateError(Exception):
    pass


def parse(data):
    """The endpoint's answer -> (translated text, detected source language code)."""
    if not isinstance(data, list) or not data or not isinstance(data[0], list):
        raise TranslateError("Unexpected answer from Google Translate")
    text = "".join(seg[0] for seg in data[0] if isinstance(seg, list) and seg and isinstance(seg[0], str))
    src = data[2] if len(data) > 2 and isinstance(data[2], str) else ""
    if not text:
        raise TranslateError("Google Translate returned nothing")
    return text, src


def translate(text, target="en"):
    """-> {"text": translation, "source": language code}. Raises TranslateError."""
    text = (text or "").strip()[:MAX_CHARS]
    if not text:
        raise TranslateError("Nothing to translate")
    key = (target, text)
    with _LOCK:
        if key in _CACHE:
            return dict(_CACHE[key])
    try:
        r = _session.post(URL, params={"client": "gtx", "sl": "auto", "tl": target, "dt": "t"},
                          data={"q": text}, timeout=15)
    except requests.RequestException as e:
        raise TranslateError(f"Couldn't reach Google Translate ({e.__class__.__name__})") from e
    if r.status_code == 429:
        raise TranslateError("Google Translate is limiting requests right now - try again in a while")
    if not r.ok:
        raise TranslateError(f"Google Translate answered {r.status_code}")
    try:
        out, src = parse(r.json())
    except ValueError as e:
        raise TranslateError("Unexpected answer from Google Translate") from e
    res = {"text": out, "source": src}
    with _LOCK:
        _CACHE[key] = res
        while len(_CACHE) > 500:
            _CACHE.pop(next(iter(_CACHE)), None)
    return dict(res)

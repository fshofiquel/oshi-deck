"""Translations of posts (tweets / YouTube community posts) into English, for the Translate button on the
Posts page - through DeepL's official API with your own key (free plan: 500,000 characters a month;
settings["deepl_key"]). Without a key the UI opens the post in Google Translate in your browser instead
(nothing is sent from the app). Only the text you ask to translate is sent. Results are cached for the
session. Docs: https://developers.deepl.com/api-reference/translate/request-translation"""
import threading

import requests

MAX_CHARS = 5000                 # longer posts: the start is translated
_CACHE = {}
_LOCK = threading.Lock()
_session = requests.Session()


class TranslateError(Exception):
    pass


def endpoint(key):
    """Free-plan keys end in ":fx" and use api-free.deepl.com; paid ones api.deepl.com."""
    return "https://api-free.deepl.com/v2/translate" if key.strip().endswith(":fx") else "https://api.deepl.com/v2/translate"


def parse(data):
    """DeepL's answer -> (translated text, detected source language code, lower case)."""
    try:
        t = data["translations"][0]
        text = t["text"]
    except (KeyError, IndexError, TypeError) as e:
        raise TranslateError("Unexpected answer from DeepL") from e
    if not isinstance(text, str) or not text:
        raise TranslateError("DeepL returned nothing")
    return text, str(t.get("detected_source_language") or "").lower()


def translate(text, key, target="EN-US"):
    """-> {"text": translation, "source": language code, "by": "DeepL"}. Raises TranslateError."""
    key = (key or "").strip()
    if not key:
        raise TranslateError("No DeepL key set (Settings > Accounts & keys)")
    text = (text or "").strip()[:MAX_CHARS]
    if not text:
        raise TranslateError("Nothing to translate")
    ck = (target, text)
    with _LOCK:
        if ck in _CACHE:
            return dict(_CACHE[ck])
    try:
        r = _session.post(endpoint(key), json={"text": [text], "target_lang": target},
                          headers={"Authorization": f"DeepL-Auth-Key {key}"}, timeout=20)
    except requests.RequestException as e:
        raise TranslateError(f"Couldn't reach DeepL ({e.__class__.__name__})") from e
    if r.status_code == 403:
        raise TranslateError("DeepL didn't accept the key - check it in Settings > Accounts & keys")
    if r.status_code == 456:
        raise TranslateError("This month's DeepL quota is used up")
    if r.status_code == 429:
        raise TranslateError("DeepL is busy - try again in a moment")
    if not r.ok:
        raise TranslateError(f"DeepL answered {r.status_code}")
    try:
        out, src = parse(r.json())
    except ValueError as e:
        raise TranslateError("Unexpected answer from DeepL") from e
    res = {"text": out, "source": src, "by": "DeepL"}
    with _LOCK:
        _CACHE[ck] = res
        while len(_CACHE) > 500:
            _CACHE.pop(next(iter(_CACHE)), None)
    return dict(res)


def usage(key):
    """Test a key without spending characters (DeepL's /v2/usage) -> {"used", "limit"}. Raises TranslateError."""
    key = (key or "").strip()
    if not key:
        raise TranslateError("Enter a key first")
    url = endpoint(key).replace("/v2/translate", "/v2/usage")
    try:
        r = _session.get(url, headers={"Authorization": f"DeepL-Auth-Key {key}"}, timeout=15)
    except requests.RequestException as e:
        raise TranslateError(f"Couldn't reach DeepL ({e.__class__.__name__})") from e
    if r.status_code == 403:
        raise TranslateError("DeepL didn't accept this key")
    if not r.ok:
        raise TranslateError(f"DeepL answered {r.status_code}")
    try:
        d = r.json()
        return {"used": int(d.get("character_count") or 0), "limit": int(d.get("character_limit") or 0)}
    except (ValueError, TypeError, AttributeError) as e:
        raise TranslateError("Unexpected answer from DeepL") from e

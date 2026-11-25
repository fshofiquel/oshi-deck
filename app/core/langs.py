"""Stream languages, from titles.

* title_lang(title): the language of one title - an explicit tag first (【EN】, [ENG], 【JP】, (ID),
  【KR】...), else the script: kana = Japanese, Hangul = Korean, Latin letters = English, or
  Indonesian when its common words are there. None when it can't tell (e.g. just a game name).
* Profiles: each channel's languages, learned from the titles of its recent videos (the RSS feed
  the monitor already reads). The most used language is the channel's main one; a stream in
  another language (e.g. Hyakuto Kyoko's 【EN】 streams) is "unusual" and gets a pill on its card.
  Kept in data/langs.json so the list is there right after a restart.
"""
import json
import os
import re
import threading

from .settings import DATA_DIR

FILE = os.path.join(DATA_DIR, "langs.json")
LABELS = {"ja": "JP", "en": "EN", "id": "ID", "ko": "KR"}
NAMES = {"ja": "Japanese", "en": "English", "id": "Indonesian", "ko": "Korean"}

# a tag on its own inside brackets: 【EN】 [ENG] (JP) 「ID」 【EN/JP】...
_BRACKETS = re.compile(r"[【\[\(「『〖]\s*([^】\]\)」』〗]{1,20}?)\s*[】\]\)」』〗]")
_TAG_WORDS = {
    "en": {"en", "eng", "english", "英語"},
    "ja": {"jp", "jpn", "ja", "japanese", "日本語"},
    "id": {"id", "indo", "bahasa", "indonesia"},
    "ko": {"kr", "kor", "korean", "한국어"},
}
_KANA = re.compile(r"[\u3041-\u3096\u30a1-\u30fa\u30fc]")
_HANGUL = re.compile(r"[\uac00-\ud7a3]")
_HAN = re.compile(r"[\u3400-\u9fff]")      # kanji / hanzi without kana: Japanese or Chinese - can't tell
_LATIN_WORD = re.compile(r"[A-Za-z][A-Za-z']+")
_ID_WORDS = {"yang", "dan", "ini", "itu", "aku", "kita", "bareng", "ngobrol", "sama", "untuk", "dengan", "dari",
             "apa", "gak", "nggak", "banget", "lagi", "mau", "bisa", "tidak", "udah", "sudah",
             "pertama", "kali", "akhirnya", "siapa", "kalian", "teman", "nyanyi", "cerita", "malam"}
_EN_WORDS = {"the", "and", "with", "you", "my", "is", "are", "to", "of", "we", "this", "let's", "lets", "first",
             "time", "for", "it", "in", "on", "i", "me", "our", "your", "can", "will", "what", "how", "play",
             "playing", "chat", "stream", "together", "finally", "new", "game", "again", "more", "just"}


_SUBS = re.compile(r"\bsub(s|bed|titles?)?\b|\u5b57\u5e55", re.I)     # 【ENG SUB】 = subtitles, not the language spoken


def detect(title):
    """-> (lang, how): how = "tag" (【EN】), "script" (kana / Hangul) or "words" (Latin letters:
    English / Indonesian by common words - a guess, e.g. a JP talent's "【APEX】Ranked Grind Live");
    (None, None) when it can't tell."""
    t = title or ""
    tagged = set()
    for inner in _BRACKETS.findall(t):
        if _SUBS.search(inner):
            continue
        for part in re.split(r"[/|,・&+\s]+", inner.strip().lower()):
            for lang, words in _TAG_WORDS.items():
                if part in words:
                    tagged.add(lang)
    if len(tagged) == 1:
        return tagged.pop(), "tag"
    if tagged:                       # 【EN/JP】: bilingual, no single language
        return None, None
    if _KANA.search(t):
        return "ja", "script"
    if _HANGUL.search(t):
        return "ko", "script"
    if _HAN.search(t):
        return None, None
    words = [w.lower() for w in _LATIN_WORD.findall(t)]
    if len(words) < 3:
        return None, None
    ind = sum(w in _ID_WORDS for w in words)
    eng = sum(w in _EN_WORDS for w in words)
    if ind and ind >= eng:
        return "id", "words"
    # English: common English words, or a longer all-Latin title without Indonesian ones
    return ("en", "words") if eng or len(words) >= 4 else (None, None)


def title_lang(title):
    return detect(title)[0]


def profile(titles):
    """{"main": lang, "langs": [...]} or None. A Latin-letters guess counts half (English game names
    in a JP talent's titles); the main language needs a clear majority, a channel's other languages
    at least a fifth of the weight."""
    counts = {}
    for t in titles:
        lang, how = detect(t)
        if lang:
            counts[lang] = counts.get(lang, 0) + (0.5 if how == "words" else 1)
    total = sum(counts.values())
    if total < 4:
        return None
    ranked = sorted(counts, key=counts.get, reverse=True)
    if counts[ranked[0]] / total <= 0.5:
        return None
    langs = [x for x in ranked if counts[x] >= 2 and counts[x] / total >= 0.2]
    return {"main": ranked[0], "langs": langs or ranked[:1]}


class Profiles:
    def __init__(self, path=FILE):
        self._path = path
        self._lock = threading.Lock()
        try:
            with open(path, encoding="utf-8") as f:
                self._data = json.load(f)
            if not isinstance(self._data, dict):
                self._data = {}
        except (OSError, ValueError):
            self._data = {}

    def learn(self, channel_key, titles):
        p = profile(titles)
        if not p:
            return
        with self._lock:
            if self._data.get(channel_key) == p:
                return
            self._data[channel_key] = p
            try:
                tmp = self._path + ".tmp"
                with open(tmp, "w", encoding="utf-8") as f:
                    json.dump(self._data, f, ensure_ascii=False)
                os.replace(tmp, self._path)
            except OSError:
                pass

    def get(self, channel_key):
        with self._lock:
            return self._data.get(channel_key)

    def all(self):
        with self._lock:
            return dict(self._data)


PROFILES = Profiles()


def stream_lang(stream):
    """-> (lang, unusual) for a stream: its title's language, and whether that's not the channel's
    main language. Only on firm evidence - a tag (【EN】) or another script (kana / Hangul) - and
    only when the channel's languages are known: a Latin-letters guess never marks a stream."""
    lang, how = detect(stream.get("title"))
    p = PROFILES.get(stream.get("channel_key") or "")
    return lang, bool(lang and how in ("tag", "script") and p and lang != p["main"])

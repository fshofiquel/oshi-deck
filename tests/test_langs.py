"""Checks the stream-language detection (core/monitoring/langs.py).

Run:  python tests/test_langs.py      (no network; Profiles write only to a scratch file)

Cases are real titles: Hyakuto Kyoko's feed (2026-11-25) - her English streams are tagged 【EN】,
her Japanese ones aren't - plus titles from holodex_titles.json that were read wrongly once.
"""
import json
import os
import shutil
import sys
import tempfile

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "app"))
from core.monitoring import langs  # noqa: E402

CASES = [
    ("【EN】4K COLLAB!!!! WHOOOOOHOOOOO!!!!  | PEAK【Hyakuto Kyoko/Hololive/ASOBI★MAWARI-TAI!】", "en"),
    ("MTGはじめたい人集合～～！！ゼロから遊び方を解説するよ～～！！ | MTGアリーナ【百灯キョーコ/ホロライブ/アソビ★まわり隊！】", "ja"),
    ("【EN】Only got an hour to finish Five Nights at Freddy's!! | FNAF【Hyakuto Kyoko/Hololive】", "en"),
    ("【マイクラ】実は未プレイ！？０からいろいろ覚えていくぞーー！！！【百灯キョーコ/ホロライブ/アソビ★まわり隊！】", "ja"),
    ("[ENG] chill zatsudan", "en"),
    ("【JP】久しぶりの日本語配信！", "ja"),
    ("【EN/JP】bilingual karaoke", None),                 # two languages: no single one
    ("REDEBUT 2.0 Behind the scene! +QNA dan open po merch", "id"),
    ("【GRADUATION STREAM】Jika aku harus merangkumnya... \"Aku bahagia.\" #MissionCompialete", "id"),
    ("FREE CHAT 프리챗", "ko"),
    ("【冒頭無料配信】HOSHIMACHI SUISEI ARENA TOUR 2026 Once Upon a Stellar 横浜公演Day2", None),   # kanji only
    ("FREE CHAT", None),                                  # too short to tell
    ("【ENG SUB】雑談", None),                             # subtitles, not the language spoken (kanji only)
    ("【EN SUB】マイクラ", "ja"),
    ("100k Subscribers Celebration! Plucking 100 \"hairs\" w/ webcam!", "en"),
    ("Big Chill! - Brick by Brick: Tidy Up the Small Town!【Maria Marionette | NIJISANJI EN】", "en"),
]


def check(cond, msg):
    print(("ok   " if cond else "FAIL ") + msg)
    return cond


ok = True
for title, want in CASES:
    got = langs.title_lang(title)
    ok &= check(got == want, f"{want!s:4} <- {title[:60]}")

# Kyoko's feed: mostly Japanese, English often enough to be one of her languages; main = Japanese
kyoko = [t for t, _ in CASES[:4]] + [
    "叫んだら終わり！！さすがにクリア済みだし全然平気っしょ！ | Don't Scream【百灯キョーコ/ホロライブ/アソビ★まわり隊！】",
    "【EN】THE DLC BEGINS!! | Cuphead: The Delicious Last Course | Cuphead【Hyakuto Kyoko/Hololive】",
    "#8 レベル上げ禁止！死んだら最初から！の縛りでダークソウル！！※ネタバレ注意【百灯キョーコ/ホロライブ/アソビ★まわり隊！】",
    "【ダークソウル】激ムズ縛りでオンスモ撃破！？その後悲劇が…！！【百灯キョーコ/ホロライブ/アソビ★まわり隊！】",
]
p = langs.profile(kyoko)
ok &= check(p == {"main": "ja", "langs": ["ja", "en"]}, f"Kyoko's profile: {p}")
ok &= check(langs.profile(["FREE CHAT", "雑談"]) is None, "too few readable titles: no profile")
# a JP channel whose titles are mostly kanji-only plus a few English game names: no main language guessed
ok &= check(langs.profile(["雑談", "歌枠", "【APEX】Ranked Grind Live", "Elden Ring Boss Fight Part 3",
                           "【Minecraft】Hardcore Day 5 w/ Friends"]) is None, "only guesses: no profile")

scratch = tempfile.mkdtemp(prefix="langs-test-")
try:
    prof = langs.Profiles(os.path.join(scratch, "langs.json"))
    prof.learn("youtube:UCkyoko", kyoko)
    with open(os.path.join(scratch, "langs.json"), encoding="utf-8") as f:
        ok &= check(json.load(f)["youtube:UCkyoko"]["main"] == "ja", "profiles are saved")
    real, langs.PROFILES = langs.PROFILES, prof
    try:
        en = {"title": CASES[0][0], "channel_key": "youtube:UCkyoko"}
        jp = {"title": CASES[1][0], "channel_key": "youtube:UCkyoko"}
        unknown = {"title": CASES[0][0], "channel_key": "youtube:UCother"}
        ok &= check(langs.stream_lang(en) == ("en", True), "Kyoko's EN stream is unusual")
        ok &= check(langs.stream_lang(jp) == ("ja", False), "her JP stream is not")
        ok &= check(langs.stream_lang(unknown) == ("en", False), "channel without a profile: never unusual")
        game = {"title": "【APEX】Ranked Grind Live", "channel_key": "youtube:UCkyoko"}
        ok &= check(langs.stream_lang(game) == ("en", False), "English game name (a guess) never marks a stream")
        subs = {"title": "【EN SUB】マイクラ", "channel_key": "youtube:UCkyoko"}
        ok &= check(langs.stream_lang(subs) == ("ja", False), "【EN SUB】 Japanese stream is not unusual")
    finally:
        langs.PROFILES = real
finally:
    shutil.rmtree(scratch, ignore_errors=True)

print("ALL OK" if ok else "SOME FAILED")
sys.exit(0 if ok else 1)

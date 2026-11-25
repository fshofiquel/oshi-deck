"""Checks the stream tags (core/monitoring/streamflags.py: karaoke, big events, unarchived, members-only).

Run:  python tests/test_streamflags.py      (no extra packages, no network)

1. CASES: titles checked by hand - incl. ones that were tagged wrongly once (a mention of an
   event isn't the event: "5周年を迎える週の朝こよ", "デビューから2ヶ月").
2. holodex_titles.json: 1,661 real stream titles with the topic Holodex's editors gave them
   (downloaded once, 2026-11-23). For each event: how many real ones the title rules catch, and
   how many ordinary streams they wrongly tag. LIMITS below are what the rules reached; a change
   that makes them worse fails. (Holodex topics also tag streams at runtime, so title rules only
   need to be good, not complete.)
"""
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "app"))
from core.monitoring.streamflags import flags  # noqa: E402

# (title, expected events, karaoke?[, Holodex topic])
CASES = [
    # Holodex's topic decides when there is one
    ("雑談 / chill", ["birthday"], False, "Birthday"),
    ("【 #歌枠 耐久 】同接50人耐久歌枠!", [], True, "singing"),
    ("【歌枠】誕生日なので歌います!", ["birthday"], True, "singing"),
    ("【1周年】デビュー1周年記念配信", ["anniversary"], False, "Anniversary"),
    ("【初配信】はじめまして！", ["debut"], False, "Debut_Stream"),
    ("【APEX】誕生日だから盛れるんじゃないのッ...!?!", ["birthday"], False, "apex"),
    ("📣#王猛ちたむ誕生日2026 グッズ販売中っ!", [], False, "Birthday"),
    ("【3D LIVE】endurance concert special", ["3d", "concert"], False, "Concert"),
    # mentions only -> nothing
    ("【 #朝こよ】5周年を迎える週の火曜日の朝も！朝こよ〜！#308【博衣こより/hololive】", [], False),
    ("熱千めらの目指していくもの デビューから2ヶ月経って", [], False),
    ("1周年まであと3日！雑談", [], False),
    ("since my debut... chatting", [], False),
    ("誕生日まであと2日なので雑談", [], False),
    ("my birthday is next week lol | Minecraft", [], False),
    ("【Splatoon3】フェス参加！", [], False),
    ("新グッズお披露目！", [], False),
    ("𖹭𖹭𖹭 新衣装グッズ2026 販売中 | 12/7 18:00まで!! 𖹭𖹭𖹭", [], False),
    ("⧛ 3Dお披露目振り返り ⧚ これは1年間のロハのお話しー☆", [], False),
    ("【3Dおつかれさま】色々ふり返ったり【ぶいすぽっ!】", [], False),
    ("結果発表！ランキング", [], False),
    ("NASA Science Live: announcement of results", [], False),
    ("【ギター弾き語り】練習の成果をお披露目!えるるんギター発表会", [], False),
    ("卒業式の思い出を高校の友達と話す", [], False),
    ("【Minecraft】chill", [], False),
    ("【3DS】ポケモン", [], False),
    # karaoke with a goal is karaoke, not "endurance" / "milestone"
    ("【 #歌枠 耐久 】同接50人耐久歌枠!元気な歌声聞いていきませんか?", [], True),
    ("【耐久歌枠】チャンネル登録者12000人耐久!あなたに見つけてもらいたいなーっ!!", [], True),
    # real events
    ("【#FUWAMOCO1周年】1st anniversary!", ["anniversary"], False),
    ("【5周年記念配信】ありがとう！", ["anniversary"], False),
    ("【歌枠 - Karaoke】2周年迎えたーッ!!めでたいので恒例歌枠🎤✨", ["anniversary"], True),
    ("【初配信】はじめまして！", ["debut"], False),
    ("【DEBUT STREAM】hello world", ["debut"], False),
    ("【#白銀ノエル生誕祭2026】お誕生日カウントダウン", ["birthday"], False),
    ("【#れりあ誕生祭2026 】赤ちゃんになりたい※告知アリ", ["birthday"], False),
    ("🐰BIRTHDAY【絢世ユウ / PhaseConnect】", ["birthday"], False),
    ("【朝活🎂#31】誕生日朝活配信!🍳", ["birthday"], False),
    ("【1st LIVE】concert night", ["concert"], False),
    ("【全編無料配信】HIMEHINA WORLD Tour 2026『LIFETIME is BUBBLIN -GRAND FINALE-』", ["concert"], False),
    ("【新衣装お披露目】", ["outfit"], False),
    ("Second outfit debut", ["outfit"], False),
    ("【新衣裝發表】回魂夜：今晚,院長回來了。", ["outfit"], False),
    ("【卒業配信】最後の配信", ["graduation"], False),
    ("【#VEE卒業式】VEEでいれるのは今日まで。みんなで卒業式!", ["graduation"], False),
    ("【畢業快樂】海裡有點冷,但我的心很溫暖", ["graduation"], False),
    ("【誕生日3DLIVE】Happy birthday!!", ["3d", "concert", "birthday"], False),
    ("【重大発表】お知らせ", ["announce"], False),
    ("【登録者10万人突破記念】ありがとう！", ["milestone"], False),
    ("【耐久】クリアまで終われない", ["endurance"], False),
    ("【歌枠】unarchived karaoke", [], True),
    ("【#メアリ爆誕2026】誕生日やりたい事を詰め込んで欲望大解放しよう!", ["birthday"], False),
    ("【APEX】誕生日だから盛れるんじゃないのッ...!?!", ["birthday"], False),
    ("📣⸝⸝#王猛ちたむ誕生日2026 グッズ販売中っ!", [], False),
    ("✨ 5周年グッズ&ボイス 販売中✨", [], False),
    ("🎉🦃【Schedule Time!】ARMIS ANNIVERSARY IS NEAR! 🦃🎉", [], False),
    ("【週年紀念3D ASMR】超真實的零距離", ["3d", "anniversary"], False),
]

# event -> (Holodex topic, min share of real ones caught by title, max false alarms on ordinary streams)
LIMITS = {
    "birthday": ("Birthday", 0.90, 2),
    "anniversary": ("Anniversary", 0.90, 2),
    "debut": ("Debut_Stream", 0.88, 2),
    "3d": ("3D_Stream", 0.85, 2),
    "concert": ("Concert", 0.60, 2),
    "outfit": ("Outfit_Reveal", 0.85, 2),
    "graduation": ("Graduation", 0.78, 2),
    "endurance": ("endurance", 0.72, 2),
}
EVENT_TOPICS = {t for t, _, _ in LIMITS.values()} | {"celebration", "announce"}
# Holodex files merch / voice-pack sale frames under Birthday / Anniversary too: not streams to tag,
# so they're left out of "real ones" (and must not be tagged - checked in CASES)
from core.monitoring.streamflags import MERCH  # noqa: E402


def main():
    failures = 0
    for title, events, karaoke, *topic in CASES:
        f = flags(title, topic[0] if topic else None)
        if sorted(f["events"]) != sorted(events) or f["karaoke"] != karaoke:
            failures += 1
            print(f"CASE FAIL  {title}\n           got events={f['events']} karaoke={f['karaoke']}, "
                  f"expected events={events} karaoke={karaoke}")
    print(f"hand-checked titles: {len(CASES) - failures}/{len(CASES)} right")

    corpus = json.load(open(os.path.join(HERE, "holodex_titles.json"), encoding="utf-8"))
    print(f"\nreal titles ({len(corpus)}):   caught    false alarms")
    for ev, (topic, min_share, max_fa) in LIMITS.items():
        real = [v for v in corpus.values() if v["topic"] == topic and not MERCH.search(v["title"])]
        caught = sum(1 for v in real if ev in flags(v["title"])["events"])
        fa = [v["title"] for v in corpus.values()
              if v["topic"] not in EVENT_TOPICS and v["topic"] != "singing" and ev in flags(v["title"])["events"]]
        share = caught / max(len(real), 1)
        bad = share < min_share or len(fa) > max_fa
        failures += bad
        print(f"  {ev:12} {caught:3}/{len(real):3} {share:4.0%} (min {min_share:.0%})   {len(fa)} (max {max_fa})"
              + ("   <-- FAIL" if bad else ""))
        if bad:
            for t in fa[:5]:
                print("       false alarm:", t[:100])
    singing = [v for v in corpus.values() if v["topic"] == "singing"]
    k_caught = sum(1 for v in singing if flags(v["title"])["karaoke"])
    k_fa = sum(1 for v in corpus.values() if v["topic"] not in EVENT_TOPICS and v["topic"] != "singing"
               and flags(v["title"])["karaoke"])
    k_bad = k_caught / len(singing) < 0.85 or k_fa > 3
    failures += k_bad
    print(f"  {'karaoke':12} {k_caught:3}/{len(singing):3} {k_caught / len(singing):4.0%} (min 85%)   {k_fa} (max 3)"
          + ("   <-- FAIL" if k_bad else ""))
    # full pipeline as the app runs it (title + Holodex topic): every real event stream must be tagged
    # with its event, and ordinary ones must stay (almost) untagged
    missed = [v["title"] for v in corpus.values() for ev, (tp, _, _) in LIMITS.items()
              if v["topic"] == tp and not MERCH.search(v["title"]) and ev not in flags(v["title"], v["topic"])["events"]]
    wrong = [v["title"] for v in corpus.values() if v["topic"] not in EVENT_TOPICS and v["topic"] != "singing"
             and flags(v["title"], v["topic"])["events"]]
    p_bad = bool(missed) or len(wrong) > 4
    failures += p_bad
    print(f"\nwith Holodex topics (as the app runs): real events missed {len(missed)}, "
          f"ordinary streams tagged {len(wrong)} (max 4)" + ("   <-- FAIL" if p_bad else ""))
    for x in (missed + wrong)[:5]:
        print("       ", x[:100])
    print("\nALL OK" if not failures else f"\n{failures} FAILED")
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())

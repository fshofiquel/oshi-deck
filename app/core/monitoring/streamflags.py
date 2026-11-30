"""Karaoke, big events (birthday, 3D, debut...), unarchived, members-only - read from a stream's
title plus the Holodex topic.

The only copy of these rules: every stream sent to the UI carries the result as "flags"
(shell/events.py flagged), and the cards just show it (ui/js/orgs.js). Titles mix English and Japanese, so both are matched.
"""
import re

# singing streams; covers / MVs / original-song premieres are uploads, not karaoke
KARAOKE = re.compile(
    r"karaoke|カラオケ|歌枠|うたわく|utawaku|歌配信|歌雑談|singing\s*(?:stream|time|session)|"
    r"\bsing(?:ing)?\b[^|]{0,20}\b(?:stream|along)\b|\bsongs?\s*stream|unarchived\s*sing", re.I)
NOT_KARAOKE = re.compile(r"歌ってみた|\bcover\b|\bMV\b|music\s*video|original\s*song|オリジナル曲", re.I)
UNARCHIVED = re.compile(
    r"un-?archived?|no[\s-]*archive|non-?archived?|not\s*(?:being\s*)?archived|won'?t\s*be\s*archived|"
    r"archive\s*(?:will\s*be\s*)?(?:off|deleted|private)|no\s*vods?\b|vods?\s*(?:off|deleted)|"
    r"アーカイブ\s*(?:なし|無し|無|残りません|残らない|残しません|は?残しません|非公開)|ｱｰｶｲﾌﾞ\s*(?:なし|無し)|アーカイブ×|"
    r"アーカイブ残(?:らない|りません)|歌枠リレー", re.I)
MEMBERS = re.compile(r"メン限|メンバー(?:シップ)?限定|members?\s*-?\s*only|membership\s*(?:stream|only|limited)|"
                     r"【\s*members?\s*】|\[\s*members?\s*\]", re.I)
SINGING_TOPICS = {"singing", "karaoke"}

# Big events: (id, label, Holodex topics, title pattern, unless-pattern) - most important first (the
# card's glow and the notification use the first that matches). A title must be ABOUT the event
# (a 【tag】, "...配信", "... stream"), not just mention it ("5周年を迎える週の朝こよ", "デビューから2ヶ月",
# merch sales, clips, review streams). Checked against 1,661 real titles with Holodex topics:
# tests/test_streamflags.py. Holodex's "announce" / "celebration" topics are mostly merch and info
# boards, so they don't count.
EVENTS = [
    ("graduation", "Graduation", {"graduation"},
     r"卒業(?:配信|ライブ|LIVE|式|に|の\s*お知らせ)|【[^】]{0,30}卒業[^】]{0,30}】|畢業|\bgraduation\b|最後の(?:配信|雑談)|last\s*(?:stream|moment)|final\s*stream|今までありがとう",
     r"学校|高校|中学|大学"),
    ("debut", "Debut", {"debut_stream"},
     r"初配信|デビュー配信|debut\s*(?:stream|live)|【[^】]{0,30}(?:debut|デビュー)[^】]{0,30}】|\[[^\]]{0,30}debut[^\]]{0,30}\]",
     r"デビューから|since\s*(?:my\s*|our\s*)?debut|周年|anniversary|outfit|model\s*debut"),
    ("3d", "3D", {"3d_stream"},
     r"(?<![A-Za-z0-9.])3D(?![Ss](?![A-Za-z]))|３Ｄ",
     r"振り返|ふり返|おつかれ|お疲れ|clip|切り抜き|#shorts|同時視聴"),
    ("concert", "Concert", {"concert"},
     r"concert|コンサート|ワンマンライブ|ミニライブ|連続ライブ|\b\d+(?:st|nd|rd|th)\s*live\b|live\s*concert|3D\s*LIVE|公演|world\s*tour|ライブ本編",
     r"まで\s*あと|まで\d+日|振り返|clip|切り抜き|同時視聴|cheering\s*room|watch\s*party|#shorts"),
    ("birthday", "Birthday", {"birthday"},
     r"生誕祭|誕生祭|爆誕|誕生日|\bbirthday\b|\bbday\b|BD\s*3D|BD\d{4}|生日(?:特別|快樂|會|直播|配信|企劃)|我生日|생일",
     r"誕生日まで\s*あと|until\s*(?:my\s*)?birthday|birthday\s*is\s*(?:next|coming|soon|in\s*\d)|グッズ|goods|販売|発売中|ボイス|voice\s*pack|#shorts"),
    ("anniversary", "Anniversary", {"anniversary"},
     r"(?:\d+(?:\.\d+)?|[一二三四五六七八九十半])\s*[周週]年|第[一二三四五六七八九十\d]+個?[周週]年|[周週]年(?:記念|紀念|企劃|企画|特別)|\banniversary\b|\banniv\b",
     r"[周週]年まで\s*あと|[周週]年を迎える週|until\s*(?:our\s*|my\s*)?\d*\w*\s*anniv|is\s*near|グッズ|goods|販売|発売中|周邊|ボイス|voice\s*pack|壁紙|clip|#shorts"),
    ("milestone", "Milestone", set(),
     r"(?:突破|達成)記念|登録者\s*\d+(?:\.\d+)?\s*万?\s*人?\s*(?:突破|達成|記念)|\d+(?:\.\d+)?\s*[kKmM]\s*(?:subs|subscribers)?\s*(?:celebration|special|記念)|milestone\s*stream|収益化記念",
     r"耐久|まで\s*あと|goal|目標|グッズ|goods|販売"),
    ("outfit", "New outfit", {"outfit_reveal"},
     r"新衣[装裝]|new\s*outfit|outfit\s*(?:reveal|debut)|衣[装裝]お披露目|新モデル|new\s*model|model\s*(?:reveal|debut)|(?:衣装|モデル|2\.0)\s*お披露目",
     r"グッズ|goods|販売|発売|切り抜き|clip|#shorts"),
    ("announce", "Announcement", set(),
     r"重大発表|重大告知|(?:big|important|special|major)\s*announcement|announcement\s*stream|お知らせ配信",
     r"グッズ|goods|販売|発売"),
    ("endurance", "Endurance", {"endurance"},
     r"耐久|endurance|subathon",
     r"歌枠|karaoke|singing|歌回"),
]
_EVENT_RX = [(i, label, topics, re.compile(rx, re.I), re.compile(nrx, re.I) if nrx else None)
             for i, label, topics, rx, nrx in EVENTS]
EVENT_LABELS = {i: label for i, label, *_ in EVENTS}


# merch / voice-pack sale frames: Holodex files them under Birthday / Anniversary too - no event
MERCH = re.compile(r"グッズ|goods|販売|発売|周邊|merch|ボイス|voice\s*pack|壁紙", re.I)
# events that can't be the same stream: when Holodex names one, the title can't add the other
CONFLICTS = {
    "debut": {"anniversary", "graduation"},
    "graduation": {"debut"},
    "anniversary": {"debut"},
    "concert": {"endurance"},
}


def flags(title, topic=None, members=False):
    """-> {"karaoke", "unarchived", "members_only": bool, "events": [event ids, most important first]}

    Holodex's topic (set by its editors) is the tie-breaker when there is one: its event always
    counts, and title-based events that contradict it are dropped. Without a topic (Twitch,
    channels Holodex doesn't track, or not tagged yet) the title rules decide."""
    t = title or ""
    top = (topic or "").lower()
    merch = bool(MERCH.search(t))
    singing = top in SINGING_TOPICS
    karaoke = bool(singing or (KARAOKE.search(t) and not NOT_KARAOKE.search(t)))
    from_topic = {i for i, _, topics, _, _ in _EVENT_RX if top in topics and not merch}
    from_title = {i for i, _, _, rx, nrx in _EVENT_RX if rx.search(t) and not (nrx and nrx.search(t))}
    if top:
        blocked = set()
        for e in from_topic:
            blocked |= CONFLICTS.get(e, set())
        if singing:
            blocked.add("endurance")               # a karaoke with a goal is still a karaoke
        from_title -= blocked
    found = from_topic | from_title
    events = [i for i, *_ in _EVENT_RX if i in found]          # most important first
    return {"karaoke": karaoke, "unarchived": bool(UNARCHIVED.search(t)),
            "members_only": bool(members or MEMBERS.search(t)), "events": events}


def tag(stream, topic=None):
    """A copy of the stream with its "flags" (for the UI)."""
    f = flags(stream.get("title"), topic or stream.get("topic"), stream.get("members_only"))
    return dict(stream, flags=f)

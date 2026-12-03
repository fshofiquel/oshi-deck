"""Checks the pure parts of core/desktop/strip.py (the mini player strip above the tray) with FAKES: no window made,
no player. Views from a session / the music state, which source wins, buttons per kind, show / hide rules, the
layout + hit testing, snapping / placing on screen, icon shapes, colours, the button actions.

Run:  python tests/test_strip.py      (~1 s)
"""
import os
import sys
from types import SimpleNamespace as NS

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "app"))
from core.desktop import strip as st  # noqa: E402

ok = True


def check(cond, msg):
    global ok
    print(("ok   " if cond else "FAIL ") + msg)
    ok &= bool(cond)


# ---- views
check(st.fmt_time(5) == "0:05" and st.fmt_time(3734) == "1:02:14" and st.fmt_time(None) == "" and st.fmt_time(-3) == "0:00",
      "time format: m:ss, h:mm:ss, bad -> empty, negative -> 0")
stream = {"channel": "Hoshimachi Suisei", "title": "Karaoke"}
live = NS(id="s1", state="watching", stream=stream, vod=False, paused=False, pos=12.0, duration=None)
vod = NS(id="s2", state="watching", stream=stream, vod=True, paused=True, pos=61.0, duration=3600.0)
v = st.video_view(live)
check(v["kind"] == "video" and v["live"] and v["sid"] == "s1" and v["name"] == "Hoshimachi Suisei" and v["title"] == "Karaoke"
      and v["pos"] is None and not v["popped"], f"live session -> live view, no time: {v}")
v2 = st.video_view(vod, popped=True)
check(not v2["live"] and v2["paused"] and v2["pos"] == 61.0 and v2["dur"] == 3600.0 and v2["popped"], "VOD session -> time + popped")
check(st.video_view(None) is None and st.video_view(NS(id="x", state="choosing", stream={})) is None
      and st.video_view(NS(id="x", state="ended", stream={})) is None, "no session / choosing / ended -> nothing")
check(st.video_view(NS(id="x", state="launching", stream={"handle": "@h"}))["name"] == "@h", "no channel name -> the handle")
song = {"name": "Stellar Stellar", "channel": "Suisei Channel", "stream_title": "3D live"}
m = st.music_view({"state": "playing", "song": song, "pos": 30.5, "duration": 200, "paused": False})
check(m["kind"] == "music" and not m["live"] and not m["paused"] and m["title"] == "Stellar Stellar" and m["name"] == "Suisei Channel"
      and m["dur"] == 200, f"music playing -> view: {m}")
check(st.music_view({"state": "paused", "song": song})["paused"], "music paused -> paused")
check(st.music_view({"state": "idle", "song": song}) is None and st.music_view({"state": "playing", "song": None}) is None
      and st.music_view(None) is None, "music idle / no song / nothing -> no view")
check(st.music_view({"state": "playing", "song": {"stream_title": "From stream"}})["title"] == "From stream", "song without a name -> its stream title")

# ---- which one
vp, vx = dict(v, paused=False), dict(v, paused=True)
mp, mx = dict(m, paused=False), dict(m, paused=True)
check(st.pick(vp, None, None) is vp and st.pick(None, mp, None) is mp and st.pick(None, None, "music") is None, "only one -> that one")
check(st.pick(vx, mp, "video") is mp and st.pick(vp, mx, "music") is vp, "one paused -> the playing one")
check(st.pick(vp, mp, "music") is mp and st.pick(vp, mp, None) is vp and st.pick(vx, mx, "music") is mx, "both alike -> the preferred, else video")
ch = st.Chooser()
check(ch.choose(vp, None) is vp and ch.prefer == "video", "chooser: video starts -> preferred")
check(ch.choose(vp, mp) is mp and ch.prefer == "music", "music starts while the video plays -> the music shows (it started last)")
check(ch.choose(vp, mp) is mp, "... and stays while both keep playing")
ch.choose(vx, mp); ch.choose(vp, mp)
check(ch.prefer == "video" and ch.choose(vp, mp) is vp, "video resumed after music -> the video again")

# ---- buttons
left, right = st.controls(v)
check([a for a, _ in left] == ["playpause"] and left[0][1] == "pause" and [a for a, _ in right] == ["popout", "stop"], "live: play-pause | pop out, stop")
left, right = st.controls(v2)
check([a for a, _ in left] == ["back", "playpause", "forward"] and left[1][1] == "play", "VOD paused: back / play / forward")
left, right = st.controls(m)
check([a for a, _ in left] == ["prev", "playpause", "next"] and [a for a, _ in right] == ["stop"], "music: prev / pause / next | stop (no pop out)")

# ---- show / hide
check(st.should_show(True, v, False, False), "on + something plays + app not in front -> shown")
check(not st.should_show(False, v, False, False) and not st.should_show(True, None, False, False)
      and not st.should_show(True, v, True, False) and not st.should_show(True, v, False, True)
      and not st.should_show(True, v2, False, False), "off / nothing / app in front / fullscreen app / popped out -> hidden")
check(st.should_show(True, m, False, False), "music -> shown")

# ---- layout + hits
lay = st.layout(v, 470, 30, 1.0, time_w=0, badge_w=30)
acts = [a for a, _i, _r in lay["buttons"]]
check(acts == ["playpause", "stop", "popout"], f"live layout: buttons {acts}")
pp = lay["buttons"][0][2]
check(pp[0] == 4 and pp[2] == 24 and lay["badge"] and lay["badge"][0] > pp[0] + pp[2] and lay["time"] is None, "play-pause at the left, LIVE badge after it, no time")
stop_r = [r for a, _i, r in lay["buttons"] if a == "stop"][0]
check(stop_r[0] + stop_r[2] == 470 - 4, "stop at the right edge")
tx, _ty, tw, _th = lay["text"]
check(tx > lay["badge"][0] + lay["badge"][2] and tx + tw < [r for a, _i, r in lay["buttons"] if a == "popout"][0][0], "text between badge and pop out")
check(st.hit(lay, pp[0] + 5, 10) == "playpause" and st.hit(lay, stop_r[0] + 3, 15) == "stop" and st.hit(lay, tx + 10, 15) == "text", "hits: buttons + the text area")
lay2 = st.layout(v2, 470, 30, 1.0, time_w=90)
check(lay2["badge"] is None and lay2["time"] and lay2["time"][2] == 90 and lay2["text"][0] + lay2["text"][2] < lay2["time"][0], "VOD: no badge, time left of the right buttons")
lay3 = st.layout(v, 705, 45, 1.5, badge_w=45)
check(lay3["buttons"][0][2][2] == 36, "150 % scaling: 36 px buttons")
check(st.time_text(v2) == "1:01 / 1:00:00" and st.time_text(v) == "" and st.time_text(dict(m, dur=0)) == "", "time text: VOD / live none / no length none")

# ---- position
work = (0, 0, 1920, 1032)
check(st.default_pos(470, 30, work) == (1920 - 470 - 8, 1032 - 30 - 8), "default: above the tray (bottom-right of the work area)")
check(st.snap_pos(1440, 995, 470, 30, work) == (1442, 994), "near the bottom-right corner -> snapped to it")
check(st.snap_pos(700, 500, 470, 30, work) == (700, 500), "middle -> stays")
check(st.snap_pos(-50, -50, 470, 30, work) == (8, 8), "dragged off the top-left -> kept on screen, snapped")
check(st.snap_pos(3000, 2000, 470, 30, work) == (1442, 994), "dragged off the bottom-right -> back on screen")
works = [work, (1920, 0, 3840, 1080)]
check(st.place({"x": 2000, "y": 100}, 470, 30, works, work) == (2000, 100), "remembered spot on the 2nd screen -> kept")
check(st.place({"x": 3600, "y": 100}, 470, 30, works, work) == st.default_pos(470, 30, work), "remembered spot sticks out -> default")
check(st.place(None, 470, 30, works, work) == st.default_pos(470, 30, work) and st.place({"x": "a"}, 470, 30, works, work) == st.default_pos(470, 30, work),
      "nothing / junk remembered -> default")

# ---- icons + colours
for k in ("play", "pause", "back", "forward", "prev", "next", "close", "clone"):
    shapes = st.strip_icon(k, 24)
    pts = [p for kind, d in shapes for p in (d if kind == "poly" else [(d[0], d[1]), (d[0] + d[2], d[1] + d[3])] if kind == "rect" else [(d[0], d[1]), (d[2], d[3])])]
    check(shapes and all(0 <= x <= 24 and 0 <= y <= 24 for x, y in pts), f"icon {k}: shapes inside the square")
check(st.strip_icon("nope", 24) == [], "unknown icon -> nothing")
check(st.colors({"theme": "grey", "accent": "red"})["bg"] == st.THEMES["grey"]["bg"] and st.colors({})["accent"] == st.ACCENTS["purple"]
      and st.colors({"theme": "weird"})["bg"] == st.THEMES["black"]["bg"], "colours follow theme / accent, unknown -> defaults")

# ---- actions
calls = []
streams = NS(taskbar_action=lambda a: calls.append(("tb", a)) or True, set_popout=lambda on: calls.append(("pop", on)) or True,
             close=lambda sid: calls.append(("close", sid)) or True)
music = NS(toggle_pause=lambda: calls.append("m-pp"), prev=lambda: calls.append("m-prev"), next=lambda: calls.append("m-next"),
           stop=lambda: calls.append("m-stop"))
for a in ("playpause", "back", "forward", "popout", "stop"):
    st.run_action(a, v2, streams, music)
check(calls == [("tb", "playpause"), ("tb", "back"), ("tb", "forward"), ("pop", True), ("close", "s2")], f"video buttons -> the player: {calls}")
calls.clear()
for a in ("playpause", "prev", "next", "stop", "popout"):
    st.run_action(a, m, streams, music)
check(calls == ["m-pp", "m-prev", "m-next", "m-stop"], f"music buttons -> the music player (no pop out): {calls}")
check(st.run_action("stop", None, streams, music) is False, "no view -> nothing")

# ---- saving Settings from the page doesn't put an old strip spot back (the page's copy is stale)
from api.settings import SettingsApi  # noqa: E402
saved = {}
fake_app = NS(settings=NS(get=lambda k, d=None: None, update=lambda v: saved.update(v) or dict(saved)),
              monitor=NS(refresh=lambda: None), tweets=NS(poke=lambda: None), log=lambda *a: None)
api = SettingsApi(); api._app = fake_app
api.save_settings({"mini_strip": False, "mini_strip_pos": {"x": 1, "y": 2}, "popout_window": {"x": 5}})
check(saved == {"mini_strip": False}, f"save_settings drops the app-owned spots: {saved}")

print("ALL OK" if ok else "SOME FAILED")
sys.exit(0 if ok else 1)

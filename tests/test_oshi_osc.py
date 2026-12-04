"""Headless logic tests for the player overlay app/mpv/oshi-osc (mpv --vo=null, no window).

A generated test script drives the overlay (key presses, script-messages, simulated clicks) and prints
`T|check|<name>|ok/FAIL|<detail>` lines. Rendering itself is not visible here; the overlay's ASS building runs
(headless uses a 1280x720 fallback size) and must not raise Lua errors.

Run: python tests/test_oshi_osc.py   (skips when mpv/ffmpeg are missing)
"""
import os
import re
import shutil
import subprocess
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SCRIPT_DIR = os.path.join(ROOT, "app", "mpv", "oshi-osc")
# mpv (the console build, mpv.com, prints to stdout) and ffmpeg: from OSHI_MPV / OSHI_FFMPEG, else PATH; the
# test is skipped without them
MPV = os.environ.get("OSHI_MPV") or shutil.which("mpv.com") or shutil.which("mpv") or ""
FFMPEG = os.environ.get("OSHI_FFMPEG") or shutil.which("ffmpeg") or ""
TEMP = os.path.join(tempfile.gettempdir(), "oshi-osc-test")

META = """;FFMETADATA1
[CHAPTER]
TIMEBASE=1/1000
START=0
END=40000
title=Intro
[CHAPTER]
TIMEBASE=1/1000
START=40000
END=80000
title=Middle
[CHAPTER]
TIMEBASE=1/1000
START=80000
END=120000
title=Outro
"""
SRT = "1\n00:00:01,000 --> 00:00:05,000\nhello\n\n2\n00:00:10,000 --> 00:00:15,000\nworld\n"

TEST_LUA = r'''
local utils = require 'mp.utils'
local function out(...) print("T|" .. table.concat({...}, "|")) end
local function check(name, cond, detail) out("check", name, cond and "ok" or "FAIL", tostring(detail)) end
local function P(n) return mp.get_property_native(n) end
local function near(a, b, tol) return type(a) == "number" and math.abs(a - b) <= (tol or 0.6) end

local got = {}
mp.register_script_message("oshideck", function(a, b) got[#got + 1] = a .. ":" .. (b or "") end)
local D = {}
mp.register_script_message("oshi-osc-dumped", function(js) D = utils.parse_json(js) or {} end)
local function key(k) mp.commandv("keypress", k) end
local function last() return got[#got] end

local steps = {}
local function step(fn, delay) steps[#steps + 1] = { fn, delay or 0.35 } end
local function run(i)
	local s = steps[i]
	if not s then out("done", "1"); mp.commandv("quit"); return end
	local ok, err = pcall(s[1])
	if not ok then out("check", "step" .. i, "FAIL", tostring(err)) end
	mp.add_timeout(s[2], function() run(i + 1) end)
end

step(function()
	mp.commandv("script-message", "oshi-osc-setup", utils.format_json({
		title = "Test title", qualities = { { id = "720", label = "720p" }, { id = "1080", label = "1080p" } },
		quality = "720", accent = "#3366ff", theater = false, fullscreen = false, has_next = true }))
	mp.commandv("script-message", "oshi-osc-dump")
end, 0.6)
step(function()
	check("setup_title", D.title == "Test title", D.title)
	check("setup_qualities", D.nq == 2, D.nq)
	check("setup_accent", D.accent == "&HFF6633&", D.accent)
	check("setup_has_next_button", D.has_next == true and D.buttons and D.buttons.next ~= nil, "")
	check("chapter_segments", D.segs == 3, D.segs)
	check("not_live", D.live == false, D.live)
	check("rendered", D.drawn == true and (D.events or 0) > 20 and (D.ass_len or 0) > 500, tostring(D.events) .. "/" .. tostring(D.ass_len))
	-- partial state update
	mp.commandv("script-message", "oshi-osc-state", utils.format_json({ has_next = false, theater = true }))
	mp.commandv("script-message", "oshi-osc-state", "{not json")
	mp.commandv("script-message", "oshi-osc-dump")
end)
step(function()
	check("state_partial", D.has_next == false and D.theater == true and D.title == "Test title" and D.buttons.next == nil, "")
	mp.commandv("script-message", "oshi-osc-state", utils.format_json({ has_next = true, theater = false }))
	mp.set_property_number("volume", 50)
	mp.commandv("seek", "10", "absolute+exact")
end)
step(function()
	-- seek keys
	check("start_pos", near(P("time-pos"), 10), P("time-pos"))
	key("l")
end)
step(function() check("key_l", near(P("time-pos"), 20), P("time-pos")); key("j") end)
step(function() check("key_j", near(P("time-pos"), 10), P("time-pos")); key("RIGHT") end)
step(function() check("key_right", near(P("time-pos"), 15), P("time-pos")); key("LEFT") end)
step(function() check("key_left", near(P("time-pos"), 10), P("time-pos")); key("5") end)
step(function() check("key_digit5", near(P("time-pos"), 60, 1), P("time-pos")); key("HOME") end)
step(function() check("key_home", near(P("time-pos"), 0), P("time-pos")); key("k") end)
-- play / pause
step(function() check("key_k_unpauses", P("pause") == false, P("pause")); key("SPACE") end)
step(function() check("key_space_pauses", P("pause") == true, P("pause")); key("k") end)
step(function() check("key_k_unpauses2", P("pause") == false, P("pause")); key("k") end)
-- speed
step(function() check("k_pause_again", P("pause") == true, P("pause")); key(">") end)
step(function() check("key_faster", near(P("speed"), 1.25, 0.001), P("speed")); key("<"); key("<") end)
step(function() check("key_slower", near(P("speed"), 0.75, 0.001), P("speed")); for _ = 1, 4 do key("<") end end)
step(function() check("speed_min", near(P("speed"), 0.25, 0.001), P("speed")); for _ = 1, 9 do key(">") end end)
step(function() check("speed_max", near(P("speed"), 2, 0.001), P("speed")); mp.set_property_number("speed", 1) end)
-- volume
step(function() key("UP") end, 0.2)
step(function() check("key_up", near(P("volume"), 55, 0.01), P("volume")); key("DOWN"); key("DOWN") end)
step(function() check("key_down", near(P("volume"), 45, 0.01), P("volume")); key("m") end)
step(function() check("key_m_mutes", P("mute") == true, P("mute")); key("m") end)
step(function() check("key_m_unmutes", P("mute") == false, P("mute")); key("WHEEL_UP") end)
step(function() check("wheel_up_volume", near(P("volume"), 50, 0.01), P("volume")); key("WHEEL_DOWN") end)
step(function() check("wheel_down_volume", near(P("volume"), 45, 0.01), P("volume")); for _ = 1, 30 do key("DOWN") end end)
step(function() check("volume_floor", near(P("volume"), 0, 0.01), P("volume")); mp.set_property_number("volume", 90); for _ = 1, 6 do key("UP") end end, 0.6)
step(function() check("volume_cap_100", near(P("volume"), 100, 0.01), P("volume")); mp.set_property_number("volume", 50) end)
-- frame step (paused)
step(function() mp.commandv("seek", "30", "absolute+exact") end)
step(function() key(".") end, 0.4)
step(function() check("frame_step", P("time-pos") ~= nil and P("time-pos") > 30.05, P("time-pos")); key(",") end, 0.4)
step(function() check("frame_back_step", P("time-pos") ~= nil and P("time-pos") < 30.15, P("time-pos")) end, 0.2)
-- captions: the mkv carries one subtitle track
step(function() local n = 0; for _, t in ipairs(P("track-list")) do if t.type == "sub" then n = n + 1 end end; check("sub_track_present", n == 1, n); mp.set_property_number("sid", 1) end)
step(function() key("C") end)
step(function() check("key_c_off", P("sid") == false, P("sid")); key("C") end)
step(function() check("key_c_on", P("sid") == 1, P("sid")) end, 0.2)
-- messages to the app
step(function() key("f") end, 0.2)
step(function() check("msg_fullscreen", last() == "fullscreen:toggle", last()); key("t") end, 0.2)
step(function() check("msg_theater", last() == "theater:toggle", last()); key("I") end, 0.2)
step(function() check("msg_mini", last() == "mini:", last()); key("ESC") end, 0.2)
step(function() check("msg_escape", last() == "escape:", last()) end, 0.2)
-- clicks: next button, gear menu, quality
step(function()
	mp.commandv("script-message", "oshi-osc-test-move", "400", "300")
	mp.commandv("script-message", "oshi-osc-dump")
end, 0.5)
step(function()
	check("controls_visible_after_move", (D.vis or 0) > 0.9, D.vis)
	local b = D.buttons.next
	mp.commandv("script-message", "oshi-osc-test-click", tostring(b[1]), tostring(b[2]))
end, 0.3)
step(function() check("click_next", last() == "next:", last()) end, 0.1)
step(function()
	mp.commandv("script-message", "oshi-osc-dump")
end, 0.2)
step(function()
	local b = D.buttons.gear
	mp.commandv("script-message", "oshi-osc-test-click", tostring(b[1]), tostring(b[2]))
	mp.commandv("script-message", "oshi-osc-dump")
end, 0.3)
step(function()
	check("gear_opens_menu", D.menu == "root" and D.menu_rows == 4, tostring(D.menu) .. "/" .. tostring(D.menu_rows))
	local g = D.menu_geom
	-- row 3 = Quality
	mp.commandv("script-message", "oshi-osc-test-click", tostring(g.x0 + 40), tostring(g.first_y + g.rowh * 2.5))
	mp.commandv("script-message", "oshi-osc-dump")
end, 0.3)
step(function()
	check("quality_page", D.menu == "quality" and D.menu_rows == 3, tostring(D.menu) .. "/" .. tostring(D.menu_rows))
	local g = D.menu_geom
	-- row 3 = 1080p (row 1 back, row 2 720p)
	mp.commandv("script-message", "oshi-osc-test-click", tostring(g.x0 + 40), tostring(g.first_y + g.rowh * 2.5))
	mp.commandv("script-message", "oshi-osc-dump")
end, 0.3)
step(function()
	check("msg_quality", last() == "quality:1080", last())
	check("menu_closed_after_pick", D.menu == nil and D.quality == "1080", tostring(D.menu) .. "/" .. tostring(D.quality))
	local b = D.buttons.gear
	mp.commandv("script-message", "oshi-osc-test-click", tostring(b[1]), tostring(b[2]))
	mp.commandv("script-message", "oshi-osc-dump")
end, 0.3)
step(function()
	local g = D.menu_geom
	-- row 2 = Playback speed
	mp.commandv("script-message", "oshi-osc-test-click", tostring(g.x0 + 40), tostring(g.first_y + g.rowh * 1.5))
	mp.commandv("script-message", "oshi-osc-dump")
end, 0.3)
step(function()
	check("speed_page", D.menu == "speed" and D.menu_rows == 9, tostring(D.menu) .. "/" .. tostring(D.menu_rows))
	local g = D.menu_geom
	-- row 2 = 0.25
	mp.commandv("script-message", "oshi-osc-test-click", tostring(g.x0 + 40), tostring(g.first_y + g.rowh * 1.5))
end, 0.3)
step(function() check("menu_speed_pick", near(P("speed"), 0.25, 0.001), P("speed")); mp.set_property_number("speed", 1) end, 0.2)
step(function() mp.commandv("script-message", "oshi-osc-test-noclip") end, 0.1)
-- right-click: our own menu at the cursor (2.8.5), not mpv's
step(function()
	mp.commandv("script-message-to", "oshi_osc", "oshi-osc-state", '{"url":"https://www.youtube.com/watch?v=abc"}')
	mp.commandv("script-message", "oshi-osc-test-rclick", "300", "200")
	mp.commandv("script-message", "oshi-osc-dump")
end, 0.3)
step(function()
	check("rclick_menu_at_cursor", D.menu == "ctx" and D.menu_geom and math.abs(D.menu_geom.x0 - 300) < 2, tostring(D.menu) .. " x0=" .. tostring(D.menu_geom and D.menu_geom.x0))
	check("rclick_menu_items", (D.menu_rows or 0) >= 12, D.menu_rows)
	local g = D.menu_geom
	-- row 2 = Loop
	mp.commandv("script-message", "oshi-osc-test-click", tostring(g.x0 + 40), tostring(g.first_y + g.rowh * 1.5))
	mp.commandv("script-message", "oshi-osc-dump")
end, 0.3)
step(function()
	check("rclick_loop", P("loop-file") == "inf" and D.menu == nil, tostring(P("loop-file")) .. "/" .. tostring(D.menu))
	mp.set_property("loop-file", "no")
	mp.commandv("script-message", "oshi-osc-test-rclick", "300", "200")
	mp.commandv("script-message", "oshi-osc-dump")
end, 0.3)
step(function()
	local g = D.menu_geom
	-- row 8 = Open on YouTube (Pause, Loop, Speed, Quality, Subtitles, Copy URL, Copy URL at time, Open)
	mp.commandv("script-message", "oshi-osc-test-click", tostring(g.x0 + 40), tostring(g.first_y + g.rowh * 7.5))
end, 0.3)
step(function()
	check("rclick_open", last() == "open:", last())
	mp.commandv("script-message", "oshi-osc-test-rclick", "1270", "700")
	mp.commandv("script-message", "oshi-osc-dump")
end, 0.3)
step(function()
	check("rclick_flips_at_edges", D.menu == "ctx" and D.menu_geom.x1 <= 1280 and D.menu_geom.x0 < 1270, tostring(D.menu_geom and D.menu_geom.x0))
	mp.commandv("script-message", "oshi-osc-test-rclick", "1270", "700")       -- a second right-click closes it
	mp.commandv("script-message", "oshi-osc-dump")
end, 0.3)
step(function() check("rclick_again_closes", D.menu == nil, tostring(D.menu)) end, 0.1)
-- right-click "Pop out" (2.9.0): after "Mini player", sends popout:toggle; labelled "Back into the app" while popped
step(function()
	mp.commandv("script-message", "oshi-osc-test-rclick", "300", "200")
	mp.commandv("script-message", "oshi-osc-dump")
end, 0.3)
step(function()
	local lab = D.menu_labels or {}
	check("rclick_popout_item", lab[9] == "Mini player" and lab[10] == "Pop out (mpv window)", tostring(lab[9]) .. "/" .. tostring(lab[10]))
	local g = D.menu_geom
	-- row 10 = Pop out
	mp.commandv("script-message", "oshi-osc-test-click", tostring(g.x0 + 40), tostring(g.first_y + g.rowh * 9.5))
end, 0.3)
step(function()
	check("rclick_popout_sends", last() == "popout:", last())
	mp.commandv("script-message-to", "oshi_osc", "oshi-osc-state", '{"popped":true}')
	mp.commandv("script-message", "oshi-osc-test-rclick", "300", "200")
	mp.commandv("script-message", "oshi-osc-dump")
end, 0.3)
step(function()
	local lab = D.menu_labels or {}
	check("rclick_popout_no_popped_state", lab[10] == "Pop out (mpv window)", tostring(lab[10]))     -- 2.10.1: no "Back into the app" any more
	mp.commandv("script-message-to", "oshi_osc", "oshi-osc-state", '{"popped":false}')
	mp.commandv("script-message", "oshi-osc-test-rclick", "300", "200")       -- closes it
end, 0.3)
-- Copy URL at current time: t= rebuilt (even when it was the first parameter)
step(function()
	mp.commandv("script-message-to", "oshi_osc", "oshi-osc-state", '{"url":"https://www.youtube.com/watch?t=30&v=abc"}')
	mp.commandv("seek", "42", "absolute+exact")
end, 0.4)
step(function()
	mp.commandv("script-message", "oshi-osc-test-rclick", "300", "200")
	mp.commandv("script-message", "oshi-osc-dump")
end, 0.3)
step(function()
	local g = D.menu_geom
	-- row 7 = Copy URL at current time
	mp.commandv("script-message", "oshi-osc-test-click", tostring(g.x0 + 40), tostring(g.first_y + g.rowh * 6.5))
end, 0.3)
step(function() mp.commandv("script-message", "oshi-osc-dump") end, 0.2)
step(function() local c = D.last_copy or ""; check("copy_url_at_time", c == "https://www.youtube.com/watch?v=abc&t=42s", c) end, 0.1)
-- clip menu: A-B loop runs ab-loop
step(function()
	local b = D.buttons.gear
	mp.commandv("script-message", "oshi-osc-test-click", tostring(b[1]), tostring(b[2]))
	mp.commandv("script-message", "oshi-osc-dump")
end, 0.3)
step(function()
	local g = D.menu_geom
	mp.commandv("script-message", "oshi-osc-test-click", tostring(g.x0 + 40), tostring(g.first_y + g.rowh * 3.5)) -- Clip
	mp.commandv("script-message", "oshi-osc-dump")
end, 0.3)
step(function()
	check("clip_page", D.menu == "clip" and D.menu_rows == 3, tostring(D.menu) .. "/" .. tostring(D.menu_rows))
	local g = D.menu_geom
	mp.commandv("script-message", "oshi-osc-test-click", tostring(g.x0 + 40), tostring(g.first_y + g.rowh * 1.5)) -- A-B loop
end, 0.3)
step(function() check("clip_ab_loop", P("ab-loop-a") ~= "no" and P("ab-loop-a") ~= nil, P("ab-loop-a")) end, 0.1)
-- seek by clicking the bar (50 %)
step(function()
	mp.set_property("ab-loop-a", "no"); mp.set_property("ab-loop-b", "no")
	mp.commandv("script-message", "oshi-osc-dump")
end, 0.3)
step(function()
	mp.commandv("script-message", "oshi-osc-test-move", "300", "200")
end, 0.2)
step(function()
	local b = D.bar
	mp.commandv("script-message", "oshi-osc-test-click", tostring(b.x + b.w * 0.5), tostring(b.y))
end, 0.6)
step(function() check("click_bar_seeks_half", near(P("time-pos"), 60, 3), P("time-pos")) end, 0.2)
-- clip keys must not be bound by us
step(function()
	local ours, clipkeys = {}, {}
	local bad = {}
	for _, b in ipairs(P("input-bindings") or {}) do
		local k = (b.key or ""):lower()
		if (b.cmd or ""):find("oshi_osc", 1, true) then
			ours[#ours + 1] = k
			if k == "z" or k == "e" or k == "alt+z" or k == "ctrl+x" or k == "alt+x" then bad[#bad + 1] = k end
			if b.key == "c" or b.key == "i" then bad[#bad + 1] = b.key end -- mpv-cut's keys (a popular clip script; Shift+C / Shift+I are ours)
		end
	end
	check("bindings_registered", #ours > 25, #ours)
	check("clip_keys_untouched", #bad == 0, table.concat(bad, ","))
	local has_space = false
	for _, k in ipairs(ours) do if k == "space" then has_space = true end end
	check("space_bound_by_us", has_space, "")
end, 0.2)
-- live stream (forced through a test hook): pill instead of the bar, no errors
step(function() mp.commandv("script-message", "oshi-osc-test-live", "1"); mp.commandv("script-message", "oshi-osc-test-move", "310", "210") end, 0.4)
step(function() mp.commandv("script-message", "oshi-osc-dump") end, 0.4)
step(function()
	check("live_no_segments", D.segs == 0 and D.live == true, tostring(D.segs) .. "/" .. tostring(D.live))
	check("live_renders", D.drawn == true and (D.events or 0) > 10, D.events)
	mp.commandv("script-message", "oshi-osc-test-live", "0")
end, 0.2)

mp.register_event("file-loaded", function()
	if #steps > 0 and not _G.__started then _G.__started = true; mp.add_timeout(0.5, function() run(1) end) end
end)
mp.add_timeout(90, function() out("timeout", "1"); mp.commandv("quit") end)
'''


def _tool_ok():
    return os.path.exists(MPV) and os.path.exists(FFMPEG)


@unittest.skipUnless(_tool_ok(), "mpv/ffmpeg not found")
class OshiOscHeadless(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = TEMP
        shutil.rmtree(cls.tmp, ignore_errors=True)
        os.makedirs(cls.tmp)
        with open(os.path.join(cls.tmp, "meta.txt"), "w", encoding="utf-8") as f:
            f.write(META)
        with open(os.path.join(cls.tmp, "subs.srt"), "w", encoding="utf-8") as f:
            f.write(SRT)
        media = os.path.join(cls.tmp, "test.mkv")
        r = subprocess.run([FFMPEG, "-v", "error", "-y", "-f", "lavfi", "-i", "testsrc=duration=120:size=160x90:rate=5",
                            "-i", os.path.join(cls.tmp, "meta.txt"), "-i", os.path.join(cls.tmp, "subs.srt"),
                            "-map", "0", "-map", "2", "-map_metadata", "1", "-c:v", "mpeg4", "-g", "10", "-c:s", "srt",
                            media], capture_output=True, text=True, timeout=120)
        if r.returncode != 0:
            raise RuntimeError("ffmpeg failed: " + r.stderr[-500:])
        lua = os.path.join(cls.tmp, "driver.lua")
        with open(lua, "w", encoding="utf-8") as f:
            f.write(TEST_LUA)
        log = os.path.join(cls.tmp, "mpv.log")
        cmd = [MPV, "--no-config", "--vo=null", "--ao=null", "--idle=yes", "--force-window=no", "--pause=yes",
               "--keep-open=yes", "--msg-level=all=v", "--log-file=" + log,
               "--script=" + SCRIPT_DIR, "--script=" + lua, media]
        p = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, encoding="utf-8",
                             errors="replace")
        try:
            stdout, _ = p.communicate(timeout=120)
        except subprocess.TimeoutExpired:
            p.kill()
            stdout, _ = p.communicate()
            stdout += "\nT|timeout|1"
        finally:
            if p.poll() is None:
                p.kill()
        cls.stdout = stdout
        try:
            with open(log, encoding="utf-8", errors="replace") as f:
                cls.log = f.read()
        except OSError:
            cls.log = ""
        cls.checks = {}
        for line in stdout.splitlines():
            m = re.search(r"T\|check\|([^|]+)\|(ok|FAIL)\|(.*)$", line)
            if m:
                cls.checks[m.group(1)] = (m.group(2), m.group(3))

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.tmp, ignore_errors=True)

    def test_finished(self):
        self.assertIn("T|done|1", self.stdout, self.stdout[-3000:])
        self.assertNotIn("T|timeout", self.stdout)

    def test_no_lua_errors(self):
        bad = [l for l in (self.log + "\n" + self.stdout).splitlines()
               if "oshi_osc" in l and re.search(r"error|traceback|Lua error", l, re.I)]
        self.assertEqual(bad, [])

    def test_script_loaded(self):
        self.assertIn("oshi-osc ready", self.stdout + self.log)

    def test_checks(self):
        self.assertGreater(len(self.checks), 40, self.stdout[-3000:])
        failed = {k: v[1] for k, v in self.checks.items() if v[0] != "ok"}
        info = [l for l in self.stdout.splitlines() if "T|info|" in l]
        self.assertEqual(failed, {}, info)


if __name__ == "__main__":
    unittest.main(verbosity=2)

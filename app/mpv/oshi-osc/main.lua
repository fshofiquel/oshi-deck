-- Oshi Deck player overlay (YouTube-style controls drawn by mpv itself).
-- Loaded only into the app's embedded player. Talks to the app with script-messages:
--   script -> app : script-message oshideck <action> <arg>
--                   actions: fullscreen (toggle|on|off), escape, mini, popout (toggle), theater (toggle), quality (<id>), next
--   app -> script : script-message oshi-osc-setup <json>   {title, qualities:[{id,label}], quality, accent, theater, fullscreen, has_next, popped}
--                   script-message oshi-osc-state <json>   (same keys, partial update)
local mp = require 'mp'
local utils = require 'mp.utils'
local msg = require 'mp.msg'

local dir = mp.get_script_directory()
if dir then package.path = dir .. "/?.lua;" .. package.path end
local U = require 'oshi_util'
local fmt = string.format
local clamp, round = U.clamp, U.round

local HIDE_AFTER = 2.5
local S = {
	title = nil, qualities = {}, quality = nil, accent = U.ass_color("#ff0033"),
	theater = false, fullscreen = false, has_next = false, popped = false,
	w = 1280, h = 720, scale = 1, hidpi = 1,
	pos = 0, dur = nil, pause = false, vol = 100, mute = false, speed = 1, seekable = true,
	chapters = {}, ranges = {}, tracks = {}, sid = false, idle = true, mtitle = "", cursor_mode = nil,
	mx = nil, my = nil, hover = false, last_activity = -1e9,
	vis = 0, vis_target = 0, vol_anim = 0, vol_target = 0,
	menu = nil, drag = nil, flash = nil, thumb = nil, thumb_on = false, thumb_t = nil,
	last_sid = nil, loaded = false, dirty_light = false, last_render = 0, thumb_x = nil, thumb_y = nil, uosc_menu = false, click_timer = nil, last_dbl = 0, last_seek_drag = 0, dirty = true, drawn = false,
}
local overlay = mp.create_osd_overlay("ass-events")
local layout_cache

local function now() return mp.get_time() end
local function dirty() S.dirty = true end
local function dirty_light() S.dirty_light = true end
local ticker -- 30 Hz timer, only running while something animates / is visible
local function kick() if ticker and not ticker:is_enabled() then ticker:resume() end end
local function clear_thumb()
	if S.thumb_on then
		mp.commandv("script-message-to", "thumbfast", "clear")
		S.thumb_on, S.thumb_t, S.thumb_x, S.thumb_y = false, nil, nil, nil
	end
end

local function send(action, arg)
	mp.commandv("script-message", "oshideck", action, arg or "")
end

local function poke()
	S.last_activity = now()
	dirty()
	kick()
end

-- ---------------------------------------------------------------- state from mpv
local function is_live()
	if S.idle or not S.loaded then return false end -- still loading: unknown, no LIVE pill
	return S.force_live or not S.dur or S.dur <= 0 or S.seekable == false
end

local function sub_tracks()
	local out = {}
	for _, t in ipairs(S.tracks) do if t.type == "sub" then out[#out + 1] = t end end
	return out
end

local function track_label(t)
	local l = t.title or t.lang or ("Track " .. tostring(t.id))
	if t.title and t.lang and not t.title:lower():find(t.lang:lower(), 1, true) then l = t.title .. " (" .. t.lang .. ")" end
	return l
end

local function cur_sub_label()
	if not S.sid then return "Off" end
	for _, t in ipairs(sub_tracks()) do if t.id == S.sid then return track_label(t) end end
	return "On"
end

local function cur_quality_label()
	for _, q in ipairs(S.qualities) do if q.id == S.quality then return q.label or tostring(q.id) end end
	return S.quality and tostring(S.quality) or "Auto"
end

local function fmt_speed(v) return (fmt("%.2f", v):gsub("0+$", ""):gsub("%.$", "")) end

local function update_dims()
	local d = mp.get_property_native("osd-dimensions") or {}
	local w, h = tonumber(d.w) or 0, tonumber(d.h) or 0
	if w < 50 or h < 50 then w, h = 1280, 720 end -- headless / not yet sized
	local hidpi = tonumber((mp.get_property_native("display-hidpi-scale"))) or 1
	if hidpi < 0.5 then hidpi = 1 end
	S.w, S.h, S.hidpi = w, h, hidpi
	S.scale = hidpi * clamp(h / 600 / hidpi, 0.8, 1.7)
	dirty()
end

-- ---------------------------------------------------------------- actions
local function flash(kind, text)
	S.flash = { kind = kind, text = text, t0 = now() }
	dirty()
	kick()
end

local function toggle_pause()
	local p = not S.pause
	mp.set_property_bool("pause", p)
	S.pause = p
	flash(p and "pause" or "play")
	poke()
end

local function seek_rel(n)
	if is_live() and not S.seekable then return end
	mp.commandv("seek", tostring(n), "relative+exact")
	if math.abs(n) >= 10 then flash(n > 0 and "fwd" or "back", fmt("%d s", math.abs(n))) end
	poke()
end

local function seek_abs(t, mode)
	mp.commandv("seek", fmt("%.3f", t), mode or "absolute+exact")
end

local function seek_percent(p)
	if not S.dur or S.dur <= 0 then return end
	mp.commandv("seek", fmt("%.2f", p), "absolute-percent+exact")
	poke()
end

local function set_volume(v)
	v = clamp(round(v), 0, 100)
	mp.set_property_number("volume", v)
	if v > 0 and S.mute then mp.set_property_bool("mute", false) end
	S.vol = v
	flash("text", fmt("%d%%", v))
	poke()
end

local function vol_by(d) set_volume((mp.get_property_number("volume", S.vol)) + d) end

local function toggle_mute()
	local m = not S.mute
	mp.set_property_bool("mute", m)
	S.mute = m
	flash("text", m and "Muted" or fmt("%d%%", S.vol))
	poke()
end

local function set_speed(v)
	v = clamp(round(v * 100) / 100, 0.25, 2)
	mp.set_property_number("speed", v)
	S.speed = v
	flash("text", fmt_speed(v) .. "x")
	poke()
end

local function toggle_captions()
	local subs = sub_tracks()
	if S.sid then
		S.last_sid = S.sid
		mp.set_property("sid", "no")
		flash("text", "Captions off")
	elseif #subs == 0 then
		flash("text", "No captions")
	else
		local pick = subs[1].id
		for _, t in ipairs(subs) do if t.id == S.last_sid then pick = t.id end end
		mp.set_property_number("sid", pick)
		flash("text", "Captions on")
	end
	poke()
end

local function close_menu() if S.menu then S.menu = nil; poke() end end
-- page "root" = the gear's settings menu; "ctx" = the right-click menu at `at` (sub-pages go back to where they came from)
local function open_menu(page, at)
	S.menu = { page = page or "root", home = page or "root", at = at, scroll = 0, hover = nil }; poke()
end

local function copy_text(t, what)
	if not t or t == "" then return end
	S.last_copy = t
	if S.no_clipboard then return end            -- tests: never touch the real clipboard
	mp.set_property("clipboard/text", t)
	mp.osd_message(what .. " copied", 1.5)
end
local function url_at_time()
	local u, pos = S.url or "", math.floor(S.pos or 0)
	if u:find("youtube%.com") or u:find("youtu%.be") then
		-- rebuilt from its parts: any old t= dropped wherever it was, ours added last
		local base, query = u:match("^([^?#]*)%??([^#]*)")
		local parts = {}
		for kv in (query or ""):gmatch("[^&]+") do
			if not kv:match("^t=") then parts[#parts + 1] = kv end
		end
		parts[#parts + 1] = "t=" .. pos .. "s"
		return (base or u) .. "?" .. table.concat(parts, "&")
	end
	return u
end

local function menu_items()
	local m = S.menu
	local items = {}
	local function sub(label, page) return { label = label, go = page } end
	if m.page == "root" then
		items[1] = { label = "Subtitles/CC", value = cur_sub_label(), go = "subs" }
		items[2] = { label = "Playback speed", value = fmt_speed(S.speed) == "1" and "Normal" or fmt_speed(S.speed), go = "speed" }
		if #S.qualities > 0 then items[#items + 1] = { label = "Quality", value = cur_quality_label(), go = "quality" } end
		items[#items + 1] = { label = "Clip", go = "clip" }
		return items
	end
	if m.page == "ctx" then
		local function act(label, fn, extra)
			local it = { label = label, fn = function() fn(); close_menu() end }
			for k, v in pairs(extra or {}) do it[k] = v end
			items[#items + 1] = it
		end
		local yt = (S.url or ""):find("youtu") ~= nil
		act(S.pause and "Play" or "Pause", toggle_pause)
		act("Loop", function() mp.set_property("loop-file", mp.get_property("loop-file") == "inf" and "no" or "inf") end,
			{ checked = mp.get_property("loop-file") == "inf" })
		items[#items + 1] = { label = "Playback speed", value = fmt_speed(S.speed) == "1" and "Normal" or fmt_speed(S.speed), go = "speed" }
		if #S.qualities > 0 then items[#items + 1] = { label = "Quality", value = cur_quality_label(), go = "quality" } end
		items[#items + 1] = { label = "Subtitles/CC", value = cur_sub_label(), go = "subs" }
		if S.url then
			act("Copy video URL", function() copy_text(S.url, "Video URL") end)
			if not is_live() then act("Copy URL at current time", function() copy_text(url_at_time(), "URL at current time") end) end
			act(yt and "Open on YouTube" or "Open in the browser", function() send("open") end)
		end
		act("Mini player", function() send("mini") end)
		act(S.popped and "Back into the app" or "Pop out", function() send("popout", "toggle") end)
		act("Theater mode", function() send("theater", "toggle") end, { checked = S.theater })
		act("Fullscreen", function() send("fullscreen", "toggle") end, { checked = S.fullscreen })
		items[#items + 1] = { label = "Clip", go = "clip" }
		act("Screenshot", function() mp.commandv("screenshot", "video") end)
		act("Stats for nerds", function() mp.commandv("script-binding", "stats/display-stats-toggle") end)
		return items
	end
	local titles = { subs = "Subtitles/CC", speed = "Playback speed", quality = "Quality", clip = "Clip" }
	items[1] = { label = titles[m.page] or m.page, back = true }
	if m.page == "subs" then
		items[#items + 1] = { label = "Off", checked = not S.sid, fn = function() mp.set_property("sid", "no"); close_menu() end }
		for _, t in ipairs(sub_tracks()) do
			items[#items + 1] = { label = track_label(t), checked = S.sid == t.id,
				fn = function() mp.set_property_number("sid", t.id); close_menu() end }
		end
	elseif m.page == "speed" then
		for _, v in ipairs({ 0.25, 0.5, 0.75, 1, 1.25, 1.5, 1.75, 2 }) do
			items[#items + 1] = { label = v == 1 and "Normal" or fmt_speed(v), checked = math.abs(S.speed - v) < 0.001,
				fn = function() set_speed(v); close_menu() end }
		end
	elseif m.page == "quality" then
		for _, q in ipairs(S.qualities) do
			items[#items + 1] = { label = q.label or tostring(q.id), checked = q.id == S.quality,
				fn = function() S.quality = q.id; send("quality", tostring(q.id)); close_menu() end }
		end
	elseif m.page == "clip" then
		items[#items + 1] = { label = "A-B loop (z)", fn = function() mp.commandv("ab-loop"); close_menu() end }
		items[#items + 1] = { label = "Save clip (e)", fn = function() mp.commandv("script-binding", "streamsave/cache-write"); close_menu() end }
	end
	return items
end

local function menu_geom()
	local items = menu_items()
	local g = U.menu_layout(S.w, S.h, S.scale, #items, S.menu.at)
	local maxscroll = math.max(0, #items - g.rows)
	S.menu.scroll = clamp(S.menu.scroll, 0, maxscroll)
	return g, items
end

local function menu_click(x, y)
	local g, items = menu_geom()
	if not U.in_rect(g, x, y) then return false end
	local row = math.floor((y - g.first_y) / g.rowh) + 1
	local it = items[row + S.menu.scroll]
	if row >= 1 and row <= g.rows and it then
		if it.back then S.menu.page = S.menu.home or "root"; S.menu.scroll = 0
		elseif it.go then S.menu.page = it.go; S.menu.scroll = 0
		elseif it.fn then it.fn() end
	end
	poke()
	return true
end

local function press(id)
	if id == "play" then toggle_pause()
	elseif id == "next" then send("next")
	elseif id == "vol" then toggle_mute()
	elseif id == "cc" then toggle_captions()
	elseif id == "gear" then if S.menu then close_menu() else open_menu("root") end
	elseif id == "mini" then send("mini")
	elseif id == "theater" then send("theater", "toggle")
	elseif id == "fullscreen" then send("fullscreen", "toggle")
	end
	poke()
end

-- ---------------------------------------------------------------- layout / hit-testing
local lay_key, lay_val
local function get_layout()
	local k = fmt("%d,%d,%.3f,%s,%.3f", S.w, S.h, S.scale, tostring(S.has_next), S.vol_anim)
	if k ~= lay_key then lay_key, lay_val = k, U.layout(S.w, S.h, S.scale, { has_next = S.has_next, vol_anim = S.vol_anim }) end
	return lay_val
end

local seg_key, seg_val
local function get_segments(L)
	if is_live() or not S.dur or S.dur <= 0 then return {} end
	local k = fmt("%s|%.2f|%.2f|%.2f|%d", tostring(L), S.dur, L.bar.x, L.bar.w, #S.chapters)
	if k ~= seg_key then seg_key, seg_val = k, U.build_segments(S.dur, S.chapters, L.bar.x, L.bar.w, 2 * S.scale) end
	return seg_val
end

-- returns kind ("bar" | "btn" | "vol" | "menu" | nil), id
local function hit(x, y)
	if not x then return nil end
	if S.menu then
		local g = menu_geom()
		if U.in_rect(g, x, y) then return "menu" end
	end
	if S.vis_target <= 0 then return nil end
	local L = get_layout()
	if not is_live() and x >= L.bar.x - 6 and x <= L.bar.x + L.bar.w + 6 and y >= L.bar.y0 and y <= L.bar.y1 then return "bar" end
	for id, r in pairs(L.btn) do if U.in_rect(r, x, y) then return "btn", id end end
	if U.in_rect(L.vol.zone, x, y) then return "vol" end
	return nil
end

local function bar_time(x)
	local L = get_layout()
	return U.x_to_time(get_segments(L), clamp(x, L.bar.x, L.bar.x + L.bar.w))
end

local function vol_from_x(x)
	local L = get_layout()
	if L.vol.x1 - L.vol.x0 < 4 then return S.vol end
	return clamp((x - L.vol.x0) / (L.vol.x1 - L.vol.x0), 0, 1) * 100
end

-- ---------------------------------------------------------------- rendering
local function render()
	S.dirty, S.dirty_light, S.last_render = false, false, now()
	if S.idle or (S.vis <= 0.01 and not S.flash) then
		clear_thumb()
		if S.drawn then overlay:remove(); S.drawn = false end
		return
	end
	local w, h, s = S.w, S.h, S.scale
	local vis = S.vis
	local L = get_layout()
	local segs = get_segments(L)
	local live = is_live()
	local ev = {}
	local accent = S.accent
	local FONT = "\\fnSegoe UI"
	local function shape(path, col, op, extra)
		if path == "" or op <= 0 then return end
		ev[#ev + 1] = fmt("{\\an7\\pos(0,0)\\bord0\\shad0\\1c%s\\1a%s%s\\p1}%s{\\p0}", col, U.ass_alpha(op), extra or "", path)
	end
	local function text(x, y, an, fs, str, col, op, extra)
		if str == "" or op <= 0 then return end
		ev[#ev + 1] = fmt("{\\an%d\\pos(%.1f,%.1f)%s\\fs%.1f\\bord0\\shad%.1f\\1c%s\\1a%s\\4c&H000000&\\4a&H70&%s}%s",
			an, x, y, FONT, fs, 1.2 * s, col, U.ass_alpha(op), extra or "", U.esc(str))
	end
	local WHITE = "&HFFFFFF&"

	if vis > 0.01 then
		-- gradients: exact integer tiles (no gaps, no overlap) with stepped alpha
		local function gradient(y_top, y_bot, peak, up)
			y_top, y_bot = math.floor(y_top), math.floor(y_bot)
			local step = math.max(2, math.floor(4 * s))
			local total = y_bot - y_top
			local y = y_top
			while y < y_bot do
				local y2 = math.min(y_bot, y + step)
				local f = ((y + y2) / 2 - y_top) / total -- 0 at the top edge, 1 at the bottom edge
				if not up then f = 1 - f end
				shape(U.rrect(0, y, w, y2, 0), "&H000000&", peak * (f ^ 1.6) * vis)
				y = y2
			end
		end
		gradient(h - math.min(200 * s, h * 0.34), h, 0.8, true)
		gradient(0, math.min(110 * s, h * 0.2), 0.55, false)
		-- title
		local title = S.title or S.mtitle
		if title and title ~= "" then
			local fs = 20 * s
			text(18 * s, 16 * s, 7, fs, U.truncate(title, w - 36 * s, fs), WHITE, vis, "\\b1")
		end

		-- seek bar
		local hovered = S.drag == "bar" or (S.vis_target > 0 and select(1, hit(S.mx, S.my)) == "bar")
		local bh = (hovered and 6 or 4) * s
		local by = L.bar.y
		if live then
			local pw, ph = 52 * s, 22 * s
			shape(U.rrect(L.bar.x, by - ph / 2, L.bar.x + pw, by + ph / 2, 4 * s), accent, vis)
			text(L.bar.x + pw / 2, by, 5, 14 * s, "LIVE", WHITE, vis, "\\b1")
		elseif #segs > 0 then
			local tr, bf, pl = {}, {}, {}
			for _, sg in ipairs(segs) do tr[#tr + 1] = U.rrect(sg.x0, by - bh / 2, sg.x1, by + bh / 2, bh / 2) end
			for _, r in ipairs(S.ranges) do
				for _, sp in ipairs(U.spans(segs, r.s, r.e)) do bf[#bf + 1] = U.rrect(sp.x0, by - bh / 2, sp.x1, by + bh / 2, bh / 2) end
			end
			local pos = S.drag == "bar" and S.drag_t or S.pos
			for _, sp in ipairs(U.spans(segs, 0, pos)) do pl[#pl + 1] = U.rrect(sp.x0, by - bh / 2, sp.x1, by + bh / 2, bh / 2) end
			shape(table.concat(tr, " "), WHITE, 0.28 * vis)
			shape(table.concat(bf, " "), WHITE, 0.4 * vis)
			shape(table.concat(pl, " "), accent, vis)
			local kx = U.time_to_x(segs, pos)
			shape(U.circle(kx, by, (hovered and 8 or 6.5) * s), accent, vis)

			-- hover tooltip + thumbnail
			local want_thumb = false
			if hovered and S.mx then
				local hx = clamp(S.mx, L.bar.x, L.bar.x + L.bar.w)
				local ht = U.x_to_time(segs, hx)
				local ch = U.chapter_at(S.chapters, ht)
				local ctitle = ch and ch.title and ch.title ~= "" and ch.title or nil
				local fs = 15 * s
				local tw = math.max(U.text_w(U.fmt_time(ht), fs * 1.1), ctitle and U.text_w(ctitle, fs * 0.9) or 0) + 18 * s
				tw = math.min(tw, w - 20 * s)
				local blockh = (ctitle and 44 or 26) * s
				local cx = clamp(hx, 10 * s + tw / 2, w - 10 * s - tw / 2)
				local ty1 = by - 16 * s -- bottom of the tooltip block
				local th = S.thumb
				if th and th.available and not th.disabled and (th.width or 0) > 0 and (th.height or 0) > 0 then
					local tbw, tbh = th.width, th.height
					local tx = round(clamp(hx - tbw / 2, 12 * s, w - tbw - 12 * s))
					local ty = round(ty1 - blockh - 10 * s - tbh)
					local b = 2 * s
					shape(U.frame(tx - b, ty - b, tx + tbw + b, ty + tbh + b, b, 3 * s), WHITE, 0.9 * vis) -- hollow: thumbfast draws inside
					if S.thumb_t ~= round(ht * 2) / 2 or not S.thumb_on or S.thumb_x ~= tx or S.thumb_y ~= ty then
						S.thumb_t, S.thumb_x, S.thumb_y = round(ht * 2) / 2, tx, ty
						mp.commandv("script-message-to", "thumbfast", "thumb", fmt("%.2f", ht), tostring(tx), tostring(ty))
					end
					S.thumb_on = true
					want_thumb = true
				end
				shape(U.rrect(cx - tw / 2, ty1 - blockh, cx + tw / 2, ty1, 6 * s), "&H000000&", 0.55 * vis)
				text(cx, ty1 - 5 * s, 2, fs * 1.1, U.fmt_time(ht), WHITE, vis, "\\b1")
				if ctitle then text(cx, ty1 - 24 * s, 2, fs * 0.9, U.truncate(ctitle, tw, fs * 0.9), "&HE0E0E0&", vis) end
			end
			if not want_thumb then clear_thumb() end
		end

		-- control row
		local ir = 11 * s
		local function btn_icon(id, name, o, active)
			local b = L.btn[id]
			if not b then return end
			local op = vis
			shape(U.icon(name, b.cx, b.cy, ir, o), WHITE, op)
			if active then shape(U.rrect(b.cx - 9 * s, b.cy + 12 * s, b.cx + 9 * s, b.cy + 14.5 * s, 1 * s), accent, vis) end
		end
		btn_icon("play", S.pause and "play" or "pause")
		btn_icon("next", "next")
		local lvl = (S.vol <= 0 and 0) or (S.vol < 50 and 1 or 2)
		btn_icon("vol", "volume", { level = lvl, mute = S.mute })
		if S.vol_anim > 0.02 then
			local x0, x1, cy = L.vol.x0, L.vol.x1, L.vol.cy
			if x1 - x0 > 6 then
				local f = S.mute and 0 or S.vol / 100
				shape(U.rrect(x0, cy - 2 * s, x1, cy + 2 * s, 2 * s), WHITE, 0.3 * vis * S.vol_anim)
				shape(U.rrect(x0, cy - 2 * s, x0 + (x1 - x0) * f, cy + 2 * s, 2 * s), WHITE, vis * S.vol_anim)
				shape(U.circle(x0 + (x1 - x0) * f, cy, 6 * s), WHITE, vis * S.vol_anim)
			end
		end
		local fs = 14 * s
		if not live and S.dur then
			local tt = U.fmt_time(S.pos) .. " / " .. U.fmt_time(S.dur or 0)
			text(L.text_x, L.cy, 4, fs, tt, WHITE, vis)
			local ch = U.chapter_at(S.chapters, S.pos)
			if ch and ch.title and ch.title ~= "" then
				local used = U.text_w(tt, fs) + 10 * s
				text(L.text_x + used, L.cy, 4, fs, U.truncate("· " .. ch.title, L.text_w - used, fs), "&HD0D0D0&", vis)
			end
		end
		local ccb = L.btn.cc
		shape(U.icon("cc", ccb.cx, ccb.cy, ir), WHITE, vis * (S.sid and 1 or 0.9))
		text(ccb.cx, ccb.cy + 0.5 * s, 5, 9.5 * s, "CC", WHITE, vis * (S.sid and 1 or 0.9), "\\b1")
		if S.sid then shape(U.rrect(ccb.cx - 11 * s, ccb.cy + 13 * s, ccb.cx + 11 * s, ccb.cy + 15.5 * s, 1 * s), accent, vis) end
		btn_icon("gear", "gear")
		btn_icon("mini", "mini")
		btn_icon("theater", "theater", { on = S.theater })
		btn_icon("fullscreen", "fullscreen", { on = S.fullscreen })

		-- settings menu
		if S.menu then
			local g, items = menu_geom()
			shape(U.rrect(g.x0, g.y0, g.x1, g.y1, 12 * s), "&H1C1C1C&", 0.9 * vis)
			local hi = S.menu.hover
			for row = 1, g.rows do
				local it = items[row + S.menu.scroll]
				if not it then break end
				local ry = g.first_y + (row - 1) * g.rowh
				local cy = ry + g.rowh / 2
				if hi == row then shape(U.rrect(g.x0 + 6 * s, ry + 2 * s, g.x1 - 6 * s, ry + g.rowh - 2 * s, 8 * s), WHITE, 0.12 * vis) end
				local lx = g.x0 + 18 * s
				if it.back then
					text(lx, cy, 4, 14.5 * s, "<  " .. it.label, WHITE, vis, "\\b1")
					shape(U.rrect(g.x0 + 8 * s, ry + g.rowh - 1.5 * s, g.x1 - 8 * s, ry + g.rowh, 0), WHITE, 0.15 * vis)
				else
					if it.checked ~= nil then
						if it.checked then text(lx, cy, 4, 14 * s, "✓", WHITE, vis) end
						lx = lx + 24 * s
					end
					text(lx, cy, 4, 14 * s, U.truncate(it.label, g.x1 - lx - 40 * s, 14 * s), WHITE, vis)
					local rx = g.x1 - 16 * s
					if it.go then
						text(rx, cy, 6, 15 * s, ">", "&HB0B0B0&", vis)
						rx = rx - 18 * s
					end
					if it.value then text(rx, cy, 6, 13 * s, U.truncate(it.value, 130 * s, 13 * s), "&HB0B0B0&", vis) end
				end
			end
			if #items > g.rows then -- tiny scroll indicator
				local frac = g.rows / #items
				local ty0 = g.first_y + (S.menu.scroll / #items) * (g.rows * g.rowh)
				shape(U.rrect(g.x1 - 5 * s, ty0, g.x1 - 3 * s, ty0 + frac * g.rows * g.rowh, 1 * s), WHITE, 0.3 * vis)
			end
		end
	end

	if vis <= 0.01 then clear_thumb() end

	-- centre flash
	local f = S.flash
	if f then
		local p = (now() - f.t0) / 0.55
		if p >= 1 then S.flash = nil
		else
			local op = (1 - p) ^ 0.8
			local r = (34 + 8 * p) * s
			local cx, cy = w / 2, h / 2 - 18 * s
			shape(U.circle(cx, cy, r), "&H000000&", 0.6 * op)
			if f.kind == "text" then
				text(cx, cy, 5, 20 * s, f.text or "", WHITE, op, "\\b1")
			else
				local icon = ({ play = "play", pause = "pause", fwd = "fwd10", back = "back10" })[f.kind] or "play"
				local ys = (f.kind == "fwd" or f.kind == "back") and -6 * s or 0
				shape(U.icon(icon, cx, cy + ys, 15 * s * (1 + 0.2 * p)), WHITE, op)
				if f.text then text(cx, cy + 20 * s, 5, 12 * s, (f.kind == "back" and "-" or "+") .. f.text, WHITE, op, "\\b1") end
			end
		end
	end

	overlay.res_x, overlay.res_y = w, h
	overlay.z = 5
	overlay.data = table.concat(ev, "\n")
	overlay:update()
	S.drawn = true
	S.last_ass_len = #overlay.data
	S.last_events = #ev
end

local function want_visible()
	if S.idle then return false end
	return S.pause or S.menu ~= nil or S.drag ~= nil or (now() - S.last_activity) < HIDE_AFTER
end

local last_tick = now()
local function tick()
	local t = now()
	local dt = math.min(0.1, t - last_tick)
	last_tick = t
	local want = want_visible()
	S.vis_target = want and 1 or 0
	local v = S.vis
	if want then v = math.min(1, v + dt / 0.18) else v = math.max(0, v - dt / 0.35) end
	if v ~= S.vis then S.vis = v; S.dirty = true end
	local over_vol = S.drag == "vol" or (S.vis_target > 0 and select(1, hit(S.mx, S.my)) == "vol")
		or (S.vis_target > 0 and S.mx and S.vol_anim > 0 and U.in_rect(get_layout().vol.zone, S.mx, S.my))
	S.vol_target = over_vol and 1 or 0
	local a = S.vol_anim
	if a < S.vol_target then a = math.min(1, a + dt / 0.15) elseif a > S.vol_target then a = math.max(0, a - dt / 0.15) end
	if a ~= S.vol_anim then S.vol_anim = a; S.dirty = true end
	if S.flash then S.dirty = true end
	-- cursor: hidden by mpv after 2.5 s unless a menu / pause / drag keeps the controls up
	local mode = want and (now() - S.last_activity >= HIDE_AFTER) and "no" or "2500"
	if mode ~= S.cursor_mode then S.cursor_mode = mode; mp.set_property("cursor-autohide", mode) end
	-- time-pos alone redraws at ~10 Hz
	if S.dirty or (S.dirty_light and t - S.last_render >= 0.1) then render() end
	-- nothing visible, animating or pending: stop the timer (poke / flash / messages restart it)
	if not want and S.vis <= 0 and not S.flash and S.vol_anim <= 0 and not S.dirty then ticker:stop() end
end

-- ---------------------------------------------------------------- mouse
local function on_mouse_pos(_, v)
	if type(v) ~= "table" then return end
	local moved = v.x ~= S.mx or v.y ~= S.my
	S.mx, S.my, S.hover = v.x, v.y, v.hover
	if not v.hover or (v.x or -1) < 0 then S.mx, S.my = nil, nil end
	if moved and v.hover then
		poke()
		if S.drag == "bar" and S.mx then
			S.drag_t = bar_time(S.mx)
			if now() - S.last_seek_drag > 0.08 then S.last_seek_drag = now(); seek_abs(S.drag_t, "absolute+keyframes") end
		elseif S.drag == "vol" and S.mx then
			local nv = clamp(round(vol_from_x(S.mx)), 0, 100)
			if nv ~= S.vol then mp.set_property_number("volume", nv); if S.mute then mp.set_property_bool("mute", false) end; S.vol = nv end
		elseif S.menu and S.mx then
			local g = menu_geom()
			local row = U.in_rect(g, S.mx, S.my) and math.floor((S.my - g.first_y) / g.rowh) + 1 or nil
			S.menu.hover = (row and row >= 1 and row <= g.rows) and row or nil
		end
	end
	dirty()
end

local function video_click()
	if S.click_timer then S.click_timer:kill() end
	S.click_timer = mp.add_timeout((mp.get_property_number("input-doubleclick-time", 300)) / 1000 + 0.06, function() S.click_timer = nil; if not S.idle then toggle_pause() end end)
end

local function handle_down(x, y)
	poke()
	if S.menu then
		if menu_click(x, y) then return end
		local kind, id = hit(x, y)
		close_menu()
		if kind == "btn" and id == "gear" then return end -- the gear toggles it shut
		if kind ~= nil then return end
		return
	end
	local kind, id = hit(x, y)
	if kind == "bar" then
		S.drag = "bar"
		S.drag_t = bar_time(x)
		S.last_seek_drag = now()
		seek_abs(S.drag_t, "absolute+keyframes")
	elseif kind == "btn" then press(id)
	elseif kind == "vol" then
		local L = get_layout()
		if x >= L.vol.x0 - 4 * S.scale and L.vol.x1 - L.vol.x0 > 4 then
			S.drag = "vol"
			set_volume(vol_from_x(x))
			S.flash = nil
		end
	else video_click()
	end
end

local function handle_up()
	if S.drag == "bar" and S.drag_t then seek_abs(S.drag_t, "absolute+exact") end
	S.drag, S.drag_t = nil, nil
	poke()
end

local function mouse_xy()
	return S.mx or -1, S.my or -1
end

local function on_click(e)
	if e.event == "down" then
		send("focus") -- the app gives mpv's window the keyboard (an embedded mpv never takes it by itself)
		handle_down(mouse_xy())
	elseif e.event == "up" then handle_up()
	end
end

local function on_dbl(e)
	if e.event == "up" then return end
	local t = now()
	if t - S.last_dbl < 0.3 then return end
	S.last_dbl = t
	local x, y = mouse_xy()
	local kind = hit(x, y)
	if kind or S.menu then
		handle_down(x, y) -- buttons and the bar treat a double click like a click
		return
	end
	if S.click_timer then S.click_timer:kill(); S.click_timer = nil end
	send("fullscreen", "toggle")
end

local function on_wheel(dir)
	poke()
	local x, y = mouse_xy()
	if S.menu and U.in_rect(menu_geom(), x, y) then
		local g, items = menu_geom()
		S.menu.scroll = clamp(S.menu.scroll + dir, 0, math.max(0, #items - g.rows))
		return
	end
	vol_by(dir * -5)
end

-- ---------------------------------------------------------------- keys
local function bind(key, name, fn, opts)
	mp.add_forced_key_binding(key, "oshi-" .. name, function(e)
		if e and e.event == "up" then return end
		fn()
	end, opts or { complex = true })
end

local function setup_keys()
	local rep = { complex = true, repeatable = true }
	bind("SPACE", "space", toggle_pause)
	bind("k", "k", toggle_pause)
	bind("j", "j", function() seek_rel(-10) end, rep)
	bind("l", "l", function() seek_rel(10) end, rep)
	bind("LEFT", "left", function() seek_rel(-5) end, rep)
	bind("RIGHT", "right", function() seek_rel(5) end, rep)
	bind("UP", "up", function() vol_by(5) end, rep)
	bind("DOWN", "down", function() vol_by(-5) end, rep)
	bind("f", "f", function() send("fullscreen", "toggle") end)
	bind("m", "m", toggle_mute)
	bind("C", "captions", toggle_captions)
	for d = 0, 9 do bind(tostring(d), "num" .. d, function() seek_percent(d * 10) end) end
	bind("HOME", "home", function() seek_abs(0); poke() end)
	bind("END", "end", function() seek_percent(100) end)
	bind("<", "slower", function() set_speed(mp.get_property_number("speed", S.speed) - 0.25) end, rep)
	bind(">", "faster", function() set_speed(mp.get_property_number("speed", S.speed) + 0.25) end, rep)
	bind(",", "fstep-back", function() if S.pause then mp.commandv("frame-back-step"); poke() end end, rep)
	bind(".", "fstep", function() if S.pause then mp.commandv("frame-step"); poke() end end, rep)
	bind("t", "t", function() send("theater", "toggle") end)
	bind("I", "mini", function() send("mini") end)
	bind("ESC", "esc", function()
		if S.menu then close_menu() else send("escape") end
	end)
	S.bind_mouse()
end

-- mouse bindings: dropped while a uosc menu is open so uosc keeps the clicks / wheel (best effort)
local function on_right(e)
	if e and e.event ~= "down" then return end
	send("focus")
	if S.menu then close_menu(); return end
	if S.idle then return end
	-- the cursor's spot; the middle of the video if the mouse hasn't been seen yet
	open_menu("ctx", { x = S.mx or (S.w or 1280) / 2, y = S.my or (S.h or 720) / 2 })
end
function S.bind_mouse()
	mp.add_forced_key_binding("MBTN_LEFT", "oshi-click", on_click, { complex = true })
	-- right-click: our menu instead of mpv's own (that one is built from the user's input.conf - Open Files, Pan & Scan...)
	mp.add_forced_key_binding("MBTN_RIGHT", "oshi-rclick", on_right, { complex = true })
	mp.add_forced_key_binding("MBTN_LEFT_DBL", "oshi-dbl", on_dbl, { complex = true })
	mp.add_forced_key_binding("WHEEL_UP", "oshi-wheel-up", function() on_wheel(-1) end)
	mp.add_forced_key_binding("WHEEL_DOWN", "oshi-wheel-down", function() on_wheel(1) end)
end
function S.unbind_mouse()
	for _, n in ipairs({ "oshi-click", "oshi-rclick", "oshi-dbl", "oshi-wheel-up", "oshi-wheel-down" }) do mp.remove_key_binding(n) end
end
mp.observe_property("user-data/uosc/menu/type", "native", function(_, v)
	local open = type(v) == "string" and v ~= ""
	if open == S.uosc_menu then return end
	S.uosc_menu = open
	if open then S.unbind_mouse() else S.bind_mouse() end
end)

-- ---------------------------------------------------------------- app messages
local function apply_state(json)
	local t = utils.parse_json(json or "")
	if type(t) ~= "table" then msg.warn("bad json from the app"); return end
	if t.title ~= nil then S.title = (t.title ~= "" and t.title) or nil end
	if t.url ~= nil then S.url = (t.url ~= "" and t.url) or nil end
	if type(t.qualities) == "table" then S.qualities = t.qualities end
	if t.quality ~= nil then S.quality = t.quality end
	if t.accent ~= nil then S.accent = U.ass_color(t.accent) end
	if t.theater ~= nil then S.theater = t.theater and true or false end
	if t.fullscreen ~= nil then S.fullscreen = t.fullscreen and true or false end
	if t.has_next ~= nil then S.has_next = t.has_next and true or false end
	if t.popped ~= nil then S.popped = t.popped and true or false end
	dirty()
end

mp.register_script_message("oshi-osc-setup", function(json) apply_state(json); poke() end)
mp.register_script_message("oshi-osc-state", apply_state)

local function on_thumb_info(json)
	local t = type(json) == "table" and json or utils.parse_json(json or "")
	if type(t) == "table" then S.thumb = t end
end
mp.register_script_message("thumbfast-info", on_thumb_info)
mp.observe_property("user-data/thumbfast", "native", function(_, v) if type(v) == "table" then S.thumb = v end end)

-- test hooks (harmless in the app): dump state / simulate mouse
mp.register_script_message("oshi-osc-dump", function()
	local L = get_layout()
	local segs = get_segments(L)
	local out = {
		vis = S.vis, vis_target = S.vis_target, live = is_live(), segs = #segs, menu = S.menu and S.menu.page or nil,
		w = S.w, h = S.h, scale = S.scale, has_next = S.has_next, theater = S.theater, fullscreen = S.fullscreen,
		title = S.title, accent = S.accent, quality = S.quality, nq = #S.qualities, ass_len = S.last_ass_len, events = S.last_events,
		drawn = S.drawn, last_copy = S.last_copy, buttons = {}, vol_anim = S.vol_anim, sid = S.sid, nsubs = #sub_tracks(), pos = S.pos, dur = S.dur,
	}
	for id, r in pairs(L.btn) do out.buttons[id] = { round(r.cx), round(r.cy) } end
	out.bar = { x = L.bar.x, y = L.bar.y, w = L.bar.w }
	if S.menu then
		local g, items = menu_geom()
		out.menu_rows = #items
		out.menu_labels = {}
		for i, it in ipairs(items) do out.menu_labels[i] = it.label end
		out.menu_geom = { x0 = g.x0, x1 = g.x1, first_y = g.first_y, rowh = g.rowh, rows = g.rows }
	end
	local js = utils.format_json(out)
	print("OSHI_DUMP " .. js)
	mp.commandv("script-message", "oshi-osc-dumped", js)
end)
-- x may be a button id ("gear", "play", ...) or "bar" (then y is a 0..1 fraction, default 0.5)
local function test_xy(x, y)
	if tonumber(x) then return tonumber(x), tonumber(y) end
	local L = get_layout()
	if x == "bar" then return L.bar.x + L.bar.w * (tonumber(y) or 0.5), L.bar.y end
	local b = L.btn[x]
	if b then return b.cx, b.cy end
	return -1, -1
end
mp.register_script_message("oshi-osc-test-move", function(x, y)
	x, y = test_xy(x, y)
	on_mouse_pos(nil, { x = x, y = y, hover = true })
end)
mp.register_script_message("oshi-osc-test-click", function(x, y)
	x, y = test_xy(x, y)
	on_mouse_pos(nil, { x = x, y = y, hover = true })
	handle_down(x, y); handle_up()
end)
mp.register_script_message("oshi-osc-test-live", function(v) S.force_live = (v == "1"); dirty() end)
mp.register_script_message("oshi-osc-test-noclip", function() S.no_clipboard = true end)
mp.register_script_message("oshi-osc-test-rclick", function(x, y)
	x, y = test_xy(x, y)
	on_mouse_pos(nil, { x = x, y = y, hover = true })
	on_right({ event = "down" })
end)

-- ---------------------------------------------------------------- observers
mp.observe_property("osd-dimensions", "native", update_dims)
mp.observe_property("display-hidpi-scale", "native", update_dims)
mp.observe_property("mouse-pos", "native", on_mouse_pos)
mp.observe_property("time-pos", "number", function(_, v) S.pos = v or 0; if S.vis > 0 then dirty_light() end end)
mp.observe_property("duration", "number", function(_, v) S.dur = v; dirty() end)
mp.observe_property("seekable", "bool", function(_, v) S.seekable = v; dirty() end)
mp.observe_property("pause", "bool", function(_, v) S.pause = v and true or false; poke() end)
mp.observe_property("volume", "number", function(_, v) S.vol = v or S.vol; dirty() end)
mp.observe_property("mute", "bool", function(_, v) S.mute = v and true or false; dirty() end)
mp.observe_property("speed", "number", function(_, v) S.speed = v or 1; dirty() end)
mp.observe_property("chapter-list", "native", function(_, v) S.chapters = type(v) == "table" and v or {}; dirty() end)
mp.observe_property("track-list", "native", function(_, v) S.tracks = type(v) == "table" and v or {}; dirty() end)
mp.observe_property("sid", "native", function(_, v) S.sid = (type(v) == "number") and v or false; dirty() end)
mp.observe_property("media-title", "string", function(_, v) S.mtitle = v or ""; dirty() end)
mp.observe_property("idle-active", "bool", function(_, v) S.idle = v and true or false; if S.idle then S.menu = nil; clear_thumb() end; dirty(); kick() end)
mp.observe_property("demuxer-cache-state", "native", function(_, v)
	local r = {}
	if type(v) == "table" and type(v["seekable-ranges"]) == "table" then
		for _, x in ipairs(v["seekable-ranges"]) do
			if x.start and x["end"] then r[#r + 1] = { s = x.start, e = x["end"] } end
		end
	end
	S.ranges = r
	if S.vis > 0 then dirty_light() end
end)

mp.register_event("start-file", function() S.loaded = false; S.dur = nil; S.seekable = true; dirty() end)
mp.register_event("file-loaded", function()
	S.loaded = true
	S.flash, S.menu, S.drag = nil, nil, nil
	clear_thumb()
	mp.set_property("osd-bar", "no")
	poke()
end)

mp.set_property("osd-bar", "no")
mp.set_property("cursor-autohide-fs-only", "no")
setup_keys()
update_dims()
ticker = mp.add_periodic_timer(1 / 30, tick)
msg.info("oshi-osc ready")

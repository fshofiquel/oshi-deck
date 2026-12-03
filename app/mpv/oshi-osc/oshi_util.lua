-- Pure helpers for the Oshi Deck overlay (no mpv calls): formatting, chapter segments, layout, ASS shapes.
local U = {}
local fmt = string.format

function U.clamp(v, lo, hi) if v < lo then return lo elseif v > hi then return hi end return v end
function U.round(v) return math.floor(v + 0.5) end

function U.fmt_time(sec)
	sec = tonumber(sec) or 0
	if sec < 0 then sec = 0 end
	sec = math.floor(sec)
	local h, m, s = math.floor(sec / 3600), math.floor(sec / 60) % 60, sec % 60
	if h > 0 then return fmt("%d:%02d:%02d", h, m, s) end
	return fmt("%d:%02d", m, s)
end

-- "#rrggbb" -> ASS "&HBBGGRR&" (falls back to YouTube red)
function U.ass_color(hex)
	local r, g, b = tostring(hex or ""):match("^#?(%x%x)(%x%x)(%x%x)$")
	if not r then r, g, b = "ff", "00", "33" end
	return ("&H%s%s%s&"):format(b:upper(), g:upper(), r:upper())
end

-- opacity 0..1 -> ASS alpha "&HAA&" (00 = opaque)
function U.ass_alpha(op)
	return ("&H%02X&"):format(255 - U.round(255 * U.clamp(op, 0, 1)))
end

function U.esc(s)
	s = tostring(s or ""):gsub("[\r\n]+", " "):gsub("\\", "/"):gsub("{", "("):gsub("}", ")")
	return s
end

local function utf8_chars(str)
	local chars = {}
	for ch in tostring(str):gmatch("[^\128-\191][\128-\191]*") do chars[#chars + 1] = ch end
	return chars
end

-- rough text width (px) for truncation/pills; Segoe UI averages ~0.52 em
function U.text_w(str, fs)
	return #utf8_chars(str) * fs * 0.52
end

function U.truncate(str, max_w, fs)
	str = tostring(str or "")
	if max_w <= 0 then return "" end
	local maxc = math.floor(max_w / (fs * 0.52))
	local chars = utf8_chars(str)
	if #chars <= maxc then return str end
	if maxc <= 1 then return "" end
	return table.concat(chars, "", 1, maxc - 1) .. "..."
end

-- Chapter segments of the seek bar. chapters = [{time=, title=}], returns list of {t0,t1,x0,x1}.
function U.build_segments(duration, chapters, bar_x, bar_w, gap)
	local bounds = { 0 }
	for _, c in ipairs(chapters or {}) do
		local t = tonumber(c.time)
		if t and t > 0.5 and t < duration - 0.5 and t > bounds[#bounds] + 0.5 then bounds[#bounds + 1] = t end
	end
	local n = #bounds
	local avail = math.max(1, bar_w - gap * (n - 1))
	local segs, x = {}, bar_x
	for i = 1, n do
		local t0, t1 = bounds[i], bounds[i + 1] or duration
		local w = (t1 - t0) / duration * avail
		segs[i] = { t0 = t0, t1 = t1, x0 = x, x1 = x + w }
		x = x + w + gap
	end
	return segs
end

function U.chapter_at(chapters, t)
	local found
	for _, c in ipairs(chapters or {}) do
		if tonumber(c.time) and c.time <= t + 0.001 then found = c else break end
	end
	return found
end

function U.x_to_time(segs, x)
	if #segs == 0 then return 0 end
	for i, s in ipairs(segs) do
		local nxt = segs[i + 1]
		if x <= s.x1 or not nxt then
			return U.clamp(s.t0 + (x - s.x0) / math.max(0.001, s.x1 - s.x0) * (s.t1 - s.t0), s.t0, s.t1)
		end
		if x < nxt.x0 then -- in the gap: snap to the nearer side
			return (x - s.x1 < nxt.x0 - x) and s.t1 or nxt.t0
		end
	end
	return segs[#segs].t1
end

local function seg_x(s, t)
	return s.x0 + U.clamp((t - s.t0) / math.max(0.001, s.t1 - s.t0), 0, 1) * (s.x1 - s.x0)
end

function U.time_to_x(segs, t)
	for i, s in ipairs(segs) do
		if t <= s.t1 or i == #segs then return seg_x(s, t) end
	end
	return 0
end

-- x spans {x0,x1} covering [t1,t2] across the segments
function U.spans(segs, t1, t2)
	local out = {}
	if t2 <= t1 then return out end
	for _, s in ipairs(segs) do
		local a, b = math.max(t1, s.t0), math.min(t2, s.t1)
		if b > a then out[#out + 1] = { x0 = seg_x(s, a), x1 = seg_x(s, b) } end
	end
	return out
end

-- ASS drawing helpers
local function n1(v) return fmt("%.1f", v) end
U.n1 = n1

local function join(p)
	local out = {}
	for _, v in ipairs(p) do out[#out + 1] = type(v) == "number" and n1(v) or v end
	return table.concat(out, " ")
end

function U.rrect(x0, y0, x1, y1, r, ccw)
	local w, h = x1 - x0, y1 - y0
	if w <= 0 or h <= 0 then return "" end
	r = math.min(r or 0, w / 2, h / 2)
	if r < 0.5 then
		if ccw then return join({ "m", x0, y0, "l", x0, y1, x1, y1, x1, y0 }) end
		return join({ "m", x0, y0, "l", x1, y0, x1, y1, x0, y1 })
	end
	local c = r * 0.5523
	if not ccw then
		return join({ "m", x0 + r, y0, "l", x1 - r, y0, "b", x1 - r + c, y0, x1, y0 + r - c, x1, y0 + r,
			"l", x1, y1 - r, "b", x1, y1 - r + c, x1 - r + c, y1, x1 - r, y1,
			"l", x0 + r, y1, "b", x0 + r - c, y1, x0, y1 - r + c, x0, y1 - r,
			"l", x0, y0 + r, "b", x0, y0 + r - c, x0 + r - c, y0, x0 + r, y0 })
	end
	return join({ "m", x0 + r, y0, "b", x0 + r - c, y0, x0, y0 + r - c, x0, y0 + r,
		"l", x0, y1 - r, "b", x0, y1 - r + c, x0 + r - c, y1, x0 + r, y1,
		"l", x1 - r, y1, "b", x1 - r + c, y1, x1, y1 - r + c, x1, y1 - r,
		"l", x1, y0 + r, "b", x1, y0 + r - c, x1 - r + c, y0, x1 - r, y0 })
end

function U.circle(cx, cy, r) return U.rrect(cx - r, cy - r, cx + r, cy + r, r) end

-- hollow rounded rectangle (outer clockwise + inner counter-clockwise)
function U.frame(x0, y0, x1, y1, t, r)
	return U.rrect(x0, y0, x1, y1, r) .. " " .. U.rrect(x0 + t, y0 + t, x1 - t, y1 - t, math.max(0, (r or 0) - t), true)
end

-- polygon from flat {x,y,x,y...}
function U.poly(pts)
	local out = { "m", pts[1], pts[2], "l" }
	for i = 3, #pts do out[#out + 1] = pts[i] end
	return join(out)
end

local function arc_ring(cx, cy, r0, r1, a0, a1)
	local pts, steps = {}, 8
	for i = 0, steps do
		local a = math.rad(a0 + (a1 - a0) * i / steps)
		pts[#pts + 1] = cx + math.cos(a) * r1; pts[#pts + 1] = cy + math.sin(a) * r1
	end
	for i = steps, 0, -1 do
		local a = math.rad(a0 + (a1 - a0) * i / steps)
		pts[#pts + 1] = cx + math.cos(a) * r0; pts[#pts + 1] = cy + math.sin(a) * r0
	end
	return U.poly(pts)
end

-- Icon drawing (unit box -1..1 scaled by r around cx,cy). Returns an ASS drawing string.
function U.icon(name, cx, cy, r, o)
	o = o or {}
	local function P(...) -- scale unit coordinates
		local a, out = { ... }, {}
		for i = 1, #a, 2 do out[i] = cx + a[i] * r; out[i + 1] = cy + a[i + 1] * r end
		return out
	end
	if name == "play" then return U.poly(P(-0.55, -0.8, 0.85, 0, -0.55, 0.8))
	elseif name == "pause" then
		return U.poly(P(-0.65, -0.75, -0.2, -0.75, -0.2, 0.75, -0.65, 0.75)) .. " " .. U.poly(P(0.2, -0.75, 0.65, -0.75, 0.65, 0.75, 0.2, 0.75))
	elseif name == "next" then
		return U.poly(P(-0.8, -0.7, 0.4, 0, -0.8, 0.7)) .. " " .. U.poly(P(0.5, -0.7, 0.8, -0.7, 0.8, 0.7, 0.5, 0.7))
	elseif name == "back10" or name == "fwd10" then
		local d = name == "fwd10" and 1 or -1
		return U.poly(P(d * -0.1, -0.7, d * 0.8, 0, d * -0.1, 0.7)) .. " " .. U.poly(P(d * -0.95, -0.7, d * -0.2, 0, d * -0.95, 0.7))
	elseif name == "volume" then
		local s = U.poly(P(-0.95, -0.3, -0.55, -0.3, -0.1, -0.75, -0.1, 0.75, -0.55, 0.3, -0.95, 0.3))
		local lvl = o.level or 2
		if o.mute or lvl <= 0 then
			return s .. " " .. U.poly(P(0.15, -0.45, 0.3, -0.6, 0.95, 0.45, 0.8, 0.6)) .. " " .. U.poly(P(0.8, -0.6, 0.95, -0.45, 0.3, 0.6, 0.15, 0.45))
		end
		s = s .. " " .. arc_ring(cx - 0.1 * r, cy, r * 0.5, r * 0.7, -50, 50)
		if lvl >= 2 then s = s .. " " .. arc_ring(cx - 0.1 * r, cy, r * 0.82, r * 1.02, -50, 50) end
		return s
	elseif name == "fullscreen" then
		local t, c = 0.22, {}
		for _, q in ipairs({ { -1, -1 }, { 1, -1 }, { 1, 1 }, { -1, 1 } }) do
			local sx, sy = q[1], q[2]
			local a = o.on and 0.35 or 0.95 -- exit icon: corners point inward
			local d = o.on and 1 or -1
			c[#c + 1] = U.poly(P(sx * a, sy * a, sx * a, sy * (a + d * 0.55), sx * (a + d * t), sy * (a + d * 0.55),
				sx * (a + d * t), sy * (a + d * t), sx * (a + d * 0.55), sy * (a + d * t), sx * (a + d * 0.55), sy * a))
		end
		return table.concat(c, " ")
	elseif name == "cc" then
		return U.frame(cx - r * 1.0, cy - r * 0.7, cx + r * 1.0, cy + r * 0.7, math.max(1.5, r * 0.14), r * 0.25)
	elseif name == "gear" then
		local pts, teeth = {}, 8
		for i = 0, teeth - 1 do
			local a = i * 2 * math.pi / teeth
			local hw, ho = 0.17, 0.12 -- half angular width of tooth top / base
			for _, v in ipairs({ { a - 0.30, 0.72 }, { a - 0.17, 1.0 }, { a + 0.17, 1.0 }, { a + 0.30, 0.72 } }) do
				pts[#pts + 1] = cx + math.cos(v[1]) * v[2] * r; pts[#pts + 1] = cy + math.sin(v[1]) * v[2] * r
			end
		end
		local hole, k = {}, 12
		for i = 0, k - 1 do
			local a = -math.rad(i * 360 / k)
			hole[#hole + 1] = cx + math.cos(a) * r * 0.34; hole[#hole + 1] = cy + math.sin(a) * r * 0.34
		end
		return U.poly(pts) .. " " .. U.poly(hole)
	elseif name == "mini" then
		return U.frame(cx - r * 1.0, cy - r * 0.7, cx + r * 1.0, cy + r * 0.7, math.max(1.5, r * 0.14), r * 0.12)
			.. " " .. U.rrect(cx + r * 0.2, cy + r * 0.02, cx + r * 0.78, cy + r * 0.46, r * 0.06)
	elseif name == "theater" then
		local hw, hh = o.on and 0.75 or 1.0, o.on and 0.75 or 0.55
		return U.frame(cx - r * hw, cy - r * hh, cx + r * hw, cy + r * hh, math.max(1.5, r * 0.14), r * 0.1)
	end
	return ""
end

-- Control layout. s = ui scale; o = {has_next, vol_anim}. All rects are {x0,y0,x1,y1}.
function U.layout(w, h, s, o)
	o = o or {}
	local L = { s = s, w = w, h = h, btn = {} }
	local pad, bsz = 14 * s, 40 * s
	L.bar = { x = pad, w = math.max(10, w - 2 * pad), y = h - 62 * s, y0 = h - 62 * s - 12 * s, y1 = h - 62 * s + 10 * s }
	local cy = h - 26 * s
	L.cy = cy
	local function box(id, x)
		L.btn[id] = { x0 = x, y0 = cy - bsz / 2, x1 = x + bsz, y1 = cy + bsz / 2, cx = x + bsz / 2, cy = cy }
		return x + bsz
	end
	local x = 8 * s
	x = box("play", x)
	if o.has_next then x = box("next", x) end
	x = box("vol", x)
	local sw = (o.vol_anim or 0) * 62 * s
	L.vol = { x0 = x + 2 * s, x1 = x + 2 * s + math.max(0, sw - 8 * s), cy = cy,
		zone = { x0 = L.btn.vol.x0, y0 = L.btn.vol.y0, x1 = x + sw, y1 = L.btn.vol.y1 } }
	x = x + sw + 8 * s
	L.text_x = x
	local rx = w - 8 * s
	for _, id in ipairs({ "fullscreen", "theater", "mini", "gear", "cc" }) do rx = rx - bsz; box(id, rx) end
	L.right_x = rx
	L.text_w = math.max(0, rx - L.text_x - 12 * s)
	return L
end

function U.in_rect(r, x, y) return r and x >= r.x0 and x <= r.x1 and y >= r.y0 and y <= r.y1 end

-- Settings menu geometry for n rows
-- at = {x, y}: a right-click menu at the cursor (kept inside the video: opens left / up near the edges);
-- without it the settings menu above the gear button
function U.menu_layout(w, h, s, n, at)
	local rowh, mw = 38 * s, 270 * s
	if at then
		local pad = 8 * s
		local max_rows = math.max(3, math.floor((h - 2 * pad - 16 * s) / rowh))
		local rows = math.min(n, max_rows)
		local ph = rows * rowh + 16 * s
		local x0 = at.x
		if x0 + mw > w - pad then x0 = math.max(pad, at.x - mw) end
		local y0 = at.y
		if y0 + ph > h - pad then y0 = math.max(pad, h - pad - ph) end
		return { x0 = x0, x1 = x0 + mw, y0 = y0, y1 = y0 + ph, rowh = rowh, rows = rows, max_rows = max_rows, first_y = y0 + 8 * s }
	end
	local bottom = h - 62 * s - 22 * s
	local max_rows = math.max(3, math.floor((bottom - 32 * s) / rowh))
	local rows = math.min(n, max_rows)
	local ph = rows * rowh + 16 * s
	local x1 = w - 14 * s
	return { x0 = x1 - mw, x1 = x1, y0 = bottom - ph, y1 = bottom, rowh = rowh, rows = rows, max_rows = max_rows, first_y = bottom - ph + 8 * s }
end

return U

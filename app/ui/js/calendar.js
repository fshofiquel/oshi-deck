/* Calendar (month grid + day list) and talent profile pages.
 * Backend: App.calendar / talent_dates (main.py), core/monitoring/history.py (past streams), core/monitoring/monitor.py
 * calendar_streams (live + upcoming, also beyond the Upcoming window), core/sources/profiles.py (official
 * site, else VTuber wiki). */
"use strict";

S.cal = { y: null, m: null, sel: null, data: null, range: "", loadedAt: 0, loading: false,
	show: { streams: true, past: true, dates: true } };
S.profileKeys = {};          // "provider:id" -> true: has a profile (name clicks open it)
S.profile = { key: null, data: null, past: null, loading: false };

const WEEKDAYS = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"];
const MONTHS = ["January", "February", "March", "April", "May", "June", "July", "August", "September", "October", "November", "December"];

function pad2(n) { return String(n).padStart(2, "0"); }
function dayKey(d) { return `${d.getFullYear()}-${pad2(d.getMonth() + 1)}-${pad2(d.getDate())}`; }
function fromDayKey(k) { const [y, m, d] = k.split("-").map(Number); return new Date(y, m - 1, d); }
function hhmm(t) { if (!t) return "--:--"; const d = new Date(t * 1000); return `${pad2(d.getHours())}:${pad2(d.getMinutes())}`; }
function ordinal(n) { const s = n % 100 >= 11 && n % 100 <= 13 ? "th" : ({ 1: "st", 2: "nd", 3: "rd" })[n % 10] || "th"; return n + s; }
function streamTime(s) { return s.started_at || s.scheduled_at || 0; }
function followOf(key) { return S.follows.find(f => `${f.provider}:${f.id}` === key) || null; }

// the grid: Monday on/before the 1st, 6 weeks
function calGrid() {
	const first = new Date(S.cal.y, S.cal.m, 1);
	const start = new Date(first);
	start.setDate(1 - ((first.getDay() + 6) % 7));
	const days = [];
	for (let i = 0; i < 42; i++) { const d = new Date(start); d.setDate(start.getDate() + i); days.push(d); }
	return days;
}

async function loadCalendar(force) {
	const days = calGrid();
	const start = days[0].getTime() / 1000, end = new Date(days[41].getFullYear(), days[41].getMonth(), days[41].getDate() + 1).getTime() / 1000;
	const range = `${start}-${end}`;
	if (!force && S.cal.range === range && Date.now() - S.cal.loadedAt < 60000) return;
	if (S.cal.loading) return;
	S.cal.loading = true;
	try {
		const data = await api().calendar(start, end);
		S.cal.data = data || { streams: [], dates: [] };
		S.cal.range = range;
		S.cal.loadedAt = Date.now();
	} catch (e) {
		S.cal.data = S.cal.data || { streams: [], dates: [] };
		S.cal.range = range;              // retried after a minute, not on every render
		S.cal.loadedAt = Date.now();
	} finally {
		S.cal.loading = false;
	}
	if (S.route.name === "calendar") render(false);
}

function calBuckets() {
	const by = {};
	const add = (k, kind, x) => { (by[k] = by[k] || { streams: [], dates: [] })[kind].push(x); };
	const d = S.cal.data || { streams: [], dates: [] };
	for (const s of d.streams || []) {
		const t = streamTime(s);
		if (!t) continue;
		if (s.status === "ended" ? !S.cal.show.past : !S.cal.show.streams) continue;
		S.itemIndex[s.key] = s;
		add(dayKey(new Date(t * 1000)), "streams", s);
	}
	if (S.cal.show.dates) for (const x of d.dates || []) add(x.date, "dates", x);
	for (const k of Object.keys(by)) by[k].streams.sort((a, b) => streamTime(a) - streamTime(b));
	return by;
}

function dateLabel(x) {
	if (x.kind === "birthday") return "Birthday";
	if (x.kind === "debut") return "Debut";
	return `${ordinal(x.years)} debut anniversary`;
}
function dateIcon(x) { return x.kind === "birthday" ? "fa-birthday-cake" : "fa-star"; }

function calCellItem(s) {
	const fl = streamFlags(s);
	const ev = fl.events.length ? BIG_EVENTS.find(e => e.id === fl.events[0]) : null;
	const cls = s.status === "live" ? "live" : s.status === "ended" ? "ended" : "upcoming";
	return `<div class="cal-item ${cls} ${ev || fl.karaoke ? "big" : ""}" ${ev ? `style="--ev:${ev.color}"` : fl.karaoke ? `style="--ev:${KARAOKE_COLOR}"` : ""} title="${esc((s.channel || "") + " - " + (s.title || ""))}">
		<span class="t">${s.status === "live" ? `<i class="fa fa-circle"></i>` : hhmm(streamTime(s))}</span><span class="n">${esc(s.channel || s.handle || "")}</span></div>`;
}

function renderCalendar() {
	const now = new Date();
	if (S.cal.y == null) { S.cal.y = now.getFullYear(); S.cal.m = now.getMonth(); S.cal.sel = dayKey(now); }
	loadCalendar(false);
	const days = calGrid(), by = calBuckets(), today = dayKey(now);
	const cells = days.map(d => {
		const k = dayKey(d), b = by[k] || { streams: [], dates: [] };
		const items = b.streams.slice(0, 3).map(calCellItem).join("");
		const more = b.streams.length > 3 ? `<div class="cal-more">+${b.streams.length - 3} more</div>` : "";
		const dates = b.dates.length ? `<div class="cal-dates">${b.dates.slice(0, 3).map(x =>
			`<span class="cal-date ${x.kind}" title="${esc(x.name + " - " + dateLabel(x))}"><i class="fa ${dateIcon(x)}"></i>${esc(x.name.split(/[\s(|【]/)[0])}</span>`).join("")}${b.dates.length > 3 ? `<span class="cal-date more">+${b.dates.length - 3}</span>` : ""}</div>` : "";
		return `<div class="cal-day ${d.getMonth() !== S.cal.m ? "other" : ""} ${k === today ? "today" : ""} ${k === S.cal.sel ? "sel" : ""}" data-action="cal-day" data-day="${k}">
			<div class="cal-num">${d.getDate()}</div>${dates}${items}${more}</div>`;
	}).join("");
	const toggle = (id, label, icon) => `<button type="button" class="btn ${S.cal.show[id] ? "btn-primary active" : "btn-default"} icon-and-text small" data-action="cal-toggle" data-id="${id}"><i class="fa ${icon}"></i>${label}</button>`;
	const head = `<header><h2>Calendar</h2>
		<div class="cal-nav"><button type="button" class="btn btn-default" data-action="cal-move" data-n="-1" title="Previous month"><i class="fa fa-chevron-left"></i></button>
		<span class="cal-month">${MONTHS[S.cal.m]} ${S.cal.y}</span>
		<button type="button" class="btn btn-default" data-action="cal-move" data-n="1" title="Next month"><i class="fa fa-chevron-right"></i></button>
		<button type="button" class="btn btn-default" data-action="cal-today">Today</button></div>
		${quickBar(toggle("streams", "Streams", "fa-video-camera") + toggle("past", "Past", "fa-history") + toggle("dates", "Birthdays & anniversaries", "fa-birthday-cake") +
			`<button type="button" class="btn btn-default" data-action="cal-refresh" title="Refresh"><i class="fa fa-refresh"></i></button>`)}</header>`;
	const grid = `<div class="cal-grid">${WEEKDAYS.map(w => `<div class="cal-wd">${w}</div>`).join("")}${cells}</div>`;
	const note = !S.cal.data ? `<div class="loading-big"><span class="spinner"></span></div>` : "";
	return head + note + grid + calDayList(by[S.cal.sel] || { streams: [], dates: [] });
}

function calDayList(b) {
	const d = fromDayKey(S.cal.sel);
	const title = d.toLocaleDateString(undefined, { weekday: "long", day: "numeric", month: "long", year: "numeric" });
	const dates = b.dates.map(x => {
		const f = followOf(x.key);
		return `<li class="cal-date-row ${x.kind}" data-action="open-profile" data-key="${esc(x.key)}">
			${f && f.avatar ? `<img class="av" src="${esc(f.avatar)}" referrerpolicy="no-referrer" alt="">` : `<i class="fa ${dateIcon(x)} av"></i>`}
			<span><b>${esc(x.name)}</b> - ${esc(dateLabel(x))}</span><i class="fa ${dateIcon(x)} mark"></i></li>`;
	}).join("");
	const streams = b.streams.map(calStreamRow).join("");
	const empty = !b.dates.length && !b.streams.length ? `<p class="cal-empty">Nothing on this day${S.cal.show.past ? "" : " (past streams are hidden)"}.</p>` : "";
	return `<section class="cal-list"><h3>${esc(title)}</h3>${dates ? `<ul class="cal-dates-list">${dates}</ul>` : ""}
		${streams ? `<ul class="cal-streams">${streams}</ul>` : ""}${empty}</section>`;
}

function calStreamRow(s) {
	const fl = streamFlags(s);
	let when;
	if (s.status === "live") when = `<span class="badge live">LIVE</span>`;
	else if (s.status === "ended") {
		const dur = s.ended_at && s.started_at ? Math.max(0, s.ended_at - s.started_at) : 0;
		when = `${hhmm(s.started_at)}${dur ? `<small>${Math.floor(dur / 3600)}h ${pad2(Math.floor(dur % 3600 / 60))}m</small>` : ""}`;
	} else when = `${hhmm(s.scheduled_at || 0)}<small>${esc(timeUntil(s.scheduled_at))}</small>`;
	const key = s.channel_key || "";
	return `<li class="cal-stream ${s.status}" data-key="${esc(s.key)}" data-action="cal-launch">
		<div class="when">${when}</div>
		${s.avatar ? `<img class="av" src="${esc(s.avatar)}" referrerpolicy="no-referrer" alt="">` : `<i class="fa ${providerIcon(s.provider)} av"></i>`}
		<div class="what"><div class="who"><a data-action="open-profile" data-key="${esc(key)}">${esc(s.channel || s.handle || "")}</a>
			<i class="fa ${providerIcon(s.provider)}"></i></div><div class="title" title="${esc(s.title || "")}">${esc(s.title || "")}</div></div>
		<div class="pills">${langPill(s)}${flagPills(fl)}</div></li>`;
}

ROUTES["calendar"] = renderCalendar;

Object.assign(ACTIONS, {
	"cal-day": el => { S.cal.sel = el.dataset.day; render(false); },
	"cal-move": el => {
		const n = Number(el.dataset.n);
		const d = new Date(S.cal.y, S.cal.m + n, 1);
		S.cal.y = d.getFullYear(); S.cal.m = d.getMonth();
		const today = new Date();
		S.cal.sel = d.getFullYear() === today.getFullYear() && d.getMonth() === today.getMonth() ? dayKey(today) : dayKey(d);
		S.cal.data = null;
		render(false);
	},
	"cal-today": () => { const t = new Date(); S.cal.y = t.getFullYear(); S.cal.m = t.getMonth(); S.cal.sel = dayKey(t); render(false); },
	"cal-toggle": el => { S.cal.show[el.dataset.id] = !S.cal.show[el.dataset.id]; lsSet("cal-show", S.cal.show); render(false); },
	"cal-refresh": () => loadCalendar(true),
	"cal-launch": el => {
		const s = streamFromEl(el);
		if (!s) return;
		if (s.status !== "ended") return launch(s);
		// a past stream: its archive (YouTube in mpv), else the page in the browser
		if (s.provider === "youtube" && s.video_id) return launch(Object.assign({}, s, { status: "video" }));
		if (s.url) api().open_url(s.url);
	},
	"open-profile": el => {
		const key = typeof canonicalKey === "function" ? canonicalKey(el.dataset.key) : el.dataset.key;
		if (key && S.profileKeys[key]) { S.profile.key = null; return go("profile", { key }); }      // fresh data
		const i = (key || "").indexOf(":"), provider = key.slice(0, i), id = key.slice(i + 1);
		if (provider === "youtube" && id) return go("channel", { id, tab: "streams" });
		// no profile, not YouTube (Twitch...): the channel / stream in the browser
		const s = streamFromEl(el), f = key && followOf(key);
		if (f) api().open_url(channelUrl(f.provider, f.id, f.handle));
		else if (s && s.url) api().open_url(s.url);
	},
	"profile-channel": el => go("channel", { id: el.dataset.id, tab: "streams" }),
});
try { Object.assign(S.cal.show, lsGet("cal-show", {})); } catch (e) { /* defaults */ }

/* ------------------------------------------------------------- profile page */
async function loadProfile(key) {
	const same = S.profile.key === key;      // a refresh: keep showing what's there meanwhile
	S.profile = { key, data: same ? S.profile.data : null, past: same ? S.profile.past : null, loading: true };
	try {
		const [data, past] = await Promise.all([api().profile(key), api().channel_history(key)]);
		if (S.profile.key !== key) return;
		S.profile.data = data;
		S.profile.past = past || [];
	} catch (e) { /* stays empty */ }
	S.profile.loading = false;
	if (S.route.name === "profile") render(false);
}

function nextDate(month, day, from) {
	let d = new Date(from.getFullYear(), month - 1, day);
	if (d < new Date(from.getFullYear(), from.getMonth(), from.getDate())) d = new Date(from.getFullYear() + 1, month - 1, day);
	return d;
}
function daysUntil(d) {
	const t = new Date(); const t0 = new Date(t.getFullYear(), t.getMonth(), t.getDate());
	return Math.round((d - t0) / 86400000);
}
function inDays(n) { return n === 0 ? "today" : n === 1 ? "tomorrow" : `in ${n} days`; }
function srcBadge(src) { return src ? `<span class="src ${esc(src)}" title="From the ${src === "official" ? "official website" : "Virtual YouTuber wiki"}">${src === "official" ? "Official" : "Wiki"}</span>` : ""; }

// a profile's facts / hashtags / links / sources as HTML pieces (the profile page and the talent page's About)
function profileParts(d, key) {
	const today = new Date();
	const facts = [];
	if (d.birthday) {
		const nd = nextDate(d.birthday.month, d.birthday.day, today), n = daysUntil(nd);
		facts.push(`<tr><th>Birthday</th><td>${esc(nd.toLocaleDateString(undefined, { month: "long", day: "numeric" }))} <span class="soon">${n <= 30 ? "<i class=\"fa fa-birthday-cake\"></i> " : ""}${inDays(n)}</span>${srcBadge(d.birthday.src)}</td></tr>`);
	}
	if (d.debut && d.debut.date) {
		const dd = fromDayKey(d.debut.date), nd = nextDate(dd.getMonth() + 1, dd.getDate(), today), n = daysUntil(nd);
		const years = nd.getFullYear() - dd.getFullYear();
		facts.push(`<tr><th>Debut</th><td>${esc(dd.toLocaleDateString(undefined, { year: "numeric", month: "long", day: "numeric" }))}
			${years > 0 ? `<span class="soon">${ordinal(years)} anniversary ${inDays(n)}</span>` : ""}${srcBadge(d.debut.src)}</td></tr>`);
	}
	const g = channelGroup(ytIdOf({ channel_key: key, provider: key.slice(0, key.indexOf(":")), channel_id: key.slice(key.indexOf(":") + 1) }));
	const logo = g && groupLogo(g);
	if (g) facts.push(`<tr><th>Group</th><td>${logo ? `<img class="group-logo ${logo.dark ? "dark" : ""}" src="${esc(logo.src)}" alt="">` : ""}${esc(g.org ? g.org + " › " : "")}${esc(g.label)}</td></tr>`);
	const pl = (S.monitor.channel_langs || {})[key];
	if (pl && pl.langs) facts.push(`<tr><th>Streams in</th><td>${esc(pl.langs.map(x => LANG_NAMES[x] || x).join(", "))}</td></tr>`);
	for (const x of d.fields || []) {
		const v = x.url ? `<a data-action="open-url" data-url="${esc(x.url)}">${esc(x.value)}</a>` : esc(x.value).replace(/\n/g, "<br>");
		facts.push(`<tr><th>${esc(x.label)}</th><td>${v}${srcBadge(x.src)}</td></tr>`);
	}
	const tags = (d.hashtags || []).map(h => `<a class="hashtag" data-action="open-url" data-url="${esc("https://x.com/hashtag/" + encodeURIComponent(h.tag.replace(/^#/, "")))}" title="${esc(h.label)}">${esc(h.tag)}</a>`).join("");
	const links = (d.links || []).map(l => `<a class="btn btn-default icon-and-text small" data-action="open-url" data-url="${esc(l.url)}"><i class="fa fa-external-link"></i>${esc(l.label)}</a>`).join("");
	const srcs = [d.official && `<a data-action="open-url" data-url="${esc(d.official)}">official website</a>`,
		d.wiki && `<a data-action="open-url" data-url="${esc("https://virtualyoutuber.fandom.com/wiki/" + encodeURIComponent(d.wiki.replace(/ /g, "_")))}">Virtual YouTuber wiki</a>`].filter(Boolean).join(" and ");
	return { facts, tags, links, srcs };
}

function renderProfile(p) {
	const key = p.key;
	if (S.profile.key !== key) loadProfile(key);
	const f = followOf(key) || {};
	const d = S.profile.data;
	if (!d) {
		return `<header><h2>${esc(f.name || key)}</h2></header>` + (S.profile.loading ? `<div class="loading-big"><span class="spinner"></span></div>`
			: `<p>No profile found for this channel yet (it's looked up from the official site or the VTuber wiki in the background).</p>`);
	}
	const { facts, tags, links, srcs } = profileParts(d, key);
	// this channel's streams: live / upcoming now, past from the history
	const nowList = S.monitor.streams.filter(s => s.channel_key === key);
	nowList.forEach(s => { S.itemIndex[s.key] = s; });
	(S.profile.past || []).forEach(s => { S.itemIndex[s.key] = s; });
	const streamsHtml = nowList.length || (S.profile.past || []).length
		? `<ul class="cal-streams">${nowList.map(calStreamRow).join("")}${(S.profile.past || []).map(calStreamRow).join("")}</ul>`
		: `<p class="cal-empty">No streams recorded yet (the history starts with version 1.17).</p>`;
	const provider = key.slice(0, key.indexOf(":")), id = key.slice(key.indexOf(":") + 1);
	return `<header data-context="channel" data-provider="${esc(provider)}" data-id="${esc(id)}" data-name="${esc(d.name || f.name || "")}" data-handle="${esc(f.handle || "")}"><h2>${esc(d.name || f.name || key)}${d.name_native ? ` <small>${esc(d.name_native)}</small>` : ""}</h2>
		${quickBar((provider === "youtube" ? `<button type="button" class="btn btn-default icon-and-text" data-action="profile-channel" data-id="${esc(id)}"><i class="fa fa-youtube-play"></i>Channel videos</button>` : ""))}</header>
		<div class="profile">
			${d.image ? `<div class="profile-art"><img src="${esc(d.image)}" alt="" referrerpolicy="no-referrer"></div>` : ""}
			<div class="profile-main">
				${d.catch ? `<p class="catch">${esc(d.catch)}</p>` : ""}
				${d.intro ? `<p class="intro">${esc(d.intro).replace(/\n/g, "<br>")}</p>` : ""}
				${tags ? `<div class="hashtags">${tags}</div>` : ""}
				<table class="profile-facts">${facts.join("")}</table>
				${links ? `<div class="profile-links">${links}</div>` : ""}
				<h3>Streams</h3>${streamsHtml}
				${srcs ? `<p class="profile-src">From the ${srcs}.</p>` : ""}
			</div>
		</div>`;
}
ROUTES["profile"] = renderProfile;

// a click on a talent's name opens their profile when they have one
const _openChannelNoProfile = ACTIONS["open-channel"];
ACTIONS["open-channel"] = el => {
	const s = streamFromEl(el);
	const c = s ? null : channelFromEl(el);
	const raw = s ? channelKeyOf(s) : c ? `${c.provider}:${c.id}` : null;
	const key = typeof canonicalKey === "function" ? canonicalKey(raw) : raw;      // Twitch -> the talent's main channel
	if (key && S.profileKeys[key]) { S.profile.key = null; return go("profile", { key }); }
	return _openChannelNoProfile(el);
};

async function loadProfileKeys() {
	try { S.profileKeys = (await api().profiles_index()) || {}; } catch (e) { /* not ready yet */ }
}

// updates from the backend
const _evtBeforeCalendar = window.__evt;
window.__evt = (name, data) => {
	if (name === "profiles") {
		S.profileKeys = data || {};
		// new talent dates: reload the calendar now and then (profiles arrive every few seconds at first)
		if (S.route.name === "calendar" && Date.now() - S.cal.loadedAt > 30000) loadCalendar(true);
		// the open profile may just have been found / refreshed
		if (S.route.name === "profile" && S.profile.key && !S.profile.loading) loadProfile(S.profile.key);
		return;
	}
	_evtBeforeCalendar(name, data);
	if (name === "monitor") {
		if (!Object.keys(S.profileKeys).length && !S._profileKeysAsked) { S._profileKeysAsked = true; loadProfileKeys(); }
		if (S.route.name === "calendar") loadCalendar(false);
		if (S.route.name === "profile") render(false);
	}
};

/* Calendar > Export: a .ics file for Google / Outlook / Windows Calendar (core/desktop/icsexport.py) */
function icsDialog() {
	const o = S.icsOpts || (S.icsOpts = { oshi: true, all: false, big: true, dates: true, days: 14 });
	const box = (k, label, hint) => `<div class="check-box ${o[k] ? "checked" : ""}" data-action="ics-toggle" data-key="${k}"><i></i><div><div>${esc(label)}</div>${hint ? `<div>${esc(hint)}</div>` : ""}</div></div>`;
	confirmModal("Export to your calendar",
		`<p>Saves a calendar file (.ics) to import into Google Calendar, Outlook or Windows Calendar. Importing a newer one again updates the same streams.</p>
		${box("oshi", "Your oshi's streams", "Upcoming streams of the talents you starred")}
		${box("all", "All followed streams", "Every upcoming stream of everyone you follow (can be a lot)")}
		${box("big", "Big events and karaoke", "3D lives, concerts, birthday streams, karaoke... of anyone you follow")}
		${box("dates", "Birthdays and anniversaries", "As all-day events")}
		<p class="launch-label">The next</p><div class="radio-buttons horizontal">${[7, 14, 30].map(d => `<button type="button" class="btn ${o.days === d ? "checked" : ""}" data-action="ics-days" data-days="${d}">${d} days</button>`).join("")}</div>`,
		`<button type="button" class="btn btn-success icon-and-text" data-action="ics-go"><i class="fa fa-calendar-plus-o"></i>Export...</button>
		 <button type="button" class="btn btn-default icon-and-text" data-action="modal-dismiss"><i class="fa fa-times"></i>Cancel</button>`);
}
Object.assign(ACTIONS, {
	"ics-open": () => icsDialog(),
	"ics-toggle": el => { S.icsOpts[el.dataset.key] = !S.icsOpts[el.dataset.key]; icsDialog(); },
	"ics-days": el => { S.icsOpts.days = +el.dataset.days; icsDialog(); },
	"ics-go": async () => {
		const o = S.icsOpts;
		if (!o.oshi && !o.all && !o.big && !o.dates) { toast("Tick something to export"); return; }
		const r = await api().export_ics(o).catch(() => ({ ok: false, message: "Export failed" }));
		if (r.ok) closeModal();
		if (r.message) toast(r.message);
	},
});
const _renderCalendarBeforeIcs = ROUTES["calendar"];
ROUTES["calendar"] = function (p) {
	const html = _renderCalendarBeforeIcs(p);
	const btn = `<button type="button" class="btn btn-default icon-and-text" data-action="ics-open" title="Save the coming streams / dates as a calendar file"><i class="fa fa-calendar-plus-o"></i>Export</button>`;
	return html.replace(/<\/h2>/, () => `</h2>${btn}`);
};

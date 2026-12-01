/* The core pages: Followed streams / upcoming / channels (grouped by company), Search, the Now playing bar,
 * About (with "What's new") and Log. */
"use strict";


/* ------------------------------------------------------------------- pages */
/* One header for the four Live tabs (Today / Live / Upcoming / Big events). Each tab stays its own route. */
function liveCounts() {
	const st = S.monitor.streams;
	const live = filtered(st.filter(s => s.status === "live")), up = filtered(st.filter(s => s.status === "upcoming"));
	return { live: live.length, up: up.length, big: live.concat(up).filter(s => isBig(streamFlags(s))).length };
}
const LIVE_TABS = [["user.followedStreams", "Live"], ["user.followedUpcoming", "Upcoming"], ["live.big", "Big events"]];
function liveHead(route, bar, small) {
	const c = liveCounts(), n = { "user.followedStreams": c.live, "user.followedUpcoming": c.up, "live.big": c.big };
	const tabs = LIVE_TABS.map(([r, label]) => `<li class="${r === route ? "active" : ""}" data-action="goto" data-route="${r}" tabindex="0">${label}${n[r] !== undefined ? ` <small>${n[r]}</small>` : ""}</li>`).join("");
	return `<header><h2>Live${small ? ` <small>${small}</small>` : ""}</h2>${bar}</header><ul class="sub-menu live-tabs">${tabs}</ul>`;
}

function renderFollowedStreams() {
	const live = sortStreams(filtered(S.monitor.streams.filter(s => s.status === "live")));
	const sortBtn = `<button type="button" class="btn btn-default" data-action="cycle-sort" title="Sort by: ${esc(S.settings.sort)}"><i class="fa fa-sort-amount-desc"></i></button>`;
	let body;
	if (live.length) {
		body = `<ul class="content-list streams">${live.map(streamItem).join("")}</ul>`;
	} else if (!S.follows.length) {
		body = `<p>You are not following any channels yet.</p>
		<ul class="list-empty">
			<li><a data-action="goto" data-route="settings" data-tab="channels"><i class="fa fa-caret-right"></i>Import or add channels</a></li>
			<li><a data-action="focus-search"><i class="fa fa-caret-right"></i>Search YouTube for live streams</a></li>
		</ul>`;
	} else if (!S.monitor.last_check) {
		body = `<div class="loading-big"><span class="spinner"></span></div>`;
	} else {
		body = `<p>The returned list of followed streams is empty.</p>
		<ul class="list-empty">
			<li><a data-action="goto" data-route="user.followedUpcoming"><i class="fa fa-caret-right"></i>See upcoming streams</a></li>
			<li><a data-action="focus-search"><i class="fa fa-caret-right"></i>Search YouTube for live streams</a></li>
		</ul>`;
	}
	return `${liveHead("user.followedStreams", quickBar(collabButton() + sortBtn + cardSizeButtons() + `<button type="button" class="btn btn-default" data-action="refresh" title="Refresh"><i class="fa fa-refresh"></i></button>` + settingsCog("appearance", "Settings: stream cards and lists")))}
		${filterChips()}${checkingLine()}${body}`;
}

function renderFollowedUpcoming() {
	const up = pinStreams(filtered(S.monitor.streams.filter(s => s.status === "upcoming"))
		.sort((a, b) => (a.scheduled_at || 0) - (b.scheduled_at || 0)));
	const hours = S.settings.upcoming_hours || 24;
	const body = up.length ? `<ul class="content-list streams">${up.map(streamItem).join("")}</ul>`
		: (!S.monitor.last_check ? `<div class="loading-big"><span class="spinner"></span></div>`
			: `<p>None of your followed channels has a stream scheduled within the next ${hours} hours.</p>`);
	return `${liveHead("user.followedUpcoming", quickBar(cardSizeButtons() + `<button type="button" class="btn btn-default" data-action="refresh" title="Refresh"><i class="fa fa-refresh"></i></button>` + settingsCog("appearance", "Settings: stream cards and lists")))}
		${filterChips()}${checkingLine()}${body}`;
}

// the Talents list: sorted with the column headers (S.channelSort: status / name / company / added, S.channelSortRev = reversed)
const CHANNEL_SORTS = { name: "Name", company: "Company", status: "Status", added: "Followed since" };
const CHANNEL_SORT_DESC = { added: true };          // newest first is this column's natural order (arrow down)
function channelRank(c) {
	// a talent with several channels (js/talentlink.js): live / upcoming on any of them counts
	const ks = [followKey(c), ...((c._linked || []).map(followKey))];
	if (S.monitor.streams.some(s => ks.includes(s.channel_key) && s.status === "live")) return 0;
	if (S.monitor.streams.some(s => ks.includes(s.channel_key) && s.status === "upcoming")) return 1;
	return 2;
}
function companySortKey(c) {
	const { org, g } = talentInfo(c);
	return (!org ? "2" : /independent/i.test(org) ? "1" : "0") + org.toLowerCase() + "|" + (g ? g.sort : "~");
}
function sortChannels(list) {
	const by = CHANNEL_SORTS[S.channelSort] ? S.channelSort : "status";
	const nm = (a, b) => (a.name || "").localeCompare(b.name || "");
	const cmp = by === "added" ? (a, b) => (b.added || 0) - (a.added || 0) || nm(a, b)
		: by === "name" ? nm
		: by === "company" ? (a, b) => { const x = companySortKey(a), y = companySortKey(b); return x < y ? -1 : x > y ? 1 : nm(a, b); }
		: (a, b) => channelRank(a) - channelRank(b) || nm(a, b);
	const out = list.slice().sort(cmp);
	return S.channelSortRev ? out.reverse() : out;
}
function channelHead() {
	const by = CHANNEL_SORTS[S.channelSort] ? S.channelSort : "status";
	const col = k => {
		const on = by === k, desc = !!CHANNEL_SORT_DESC[k] !== !!S.channelSortRev;
		return `<button type="button" class="ch-col ch-${k} ${on ? "on" : ""}" data-action="channel-sort" data-sort="${k}" title="Sort by ${esc(CHANNEL_SORTS[k].toLowerCase())}${on ? " (click again to reverse)" : ""}">${CHANNEL_SORTS[k]}${on ? `<i class="fa fa-caret-${desc ? "down" : "up"}"></i>` : ""}</button>`;
	};
	return `<div class="channel-head" role="group" aria-label="Sort the talents"><span></span>${col("name")}${col("company")}${col("status")}${col("added")}<span class="ch-accs">Accounts</span><span></span></div>`;
}
// the groups you folded (localStorage "talentGroupsFolded": ids of company | generation)
function talentFolded() {
	if (!S._tgFolded) {
		let a = [];
		try { a = JSON.parse(localStorage.getItem("talentGroupsFolded") || "[]"); } catch (e) { /* none */ }
		S._tgFolded = new Set(Array.isArray(a) ? a : []);
	}
	return S._tgFolded;
}

// the Talents list's search box: name, @handle, a linked channel's name, company, branch / group (backlog 22)
function talentSearchNorm(t) { return String(t || "").normalize("NFKD").replace(/[\u0300-\u036f]/g, "").toLowerCase().replace(/^@/, "").trim(); }
function talentSearchText(c) {
	const { org, g } = talentInfo(c);
	const pth = (g && (S.orgPaths[org] || {})[g.value]) || {};
	const chans = [c, ...(c._linked || [])];
	const parts = [org, g && g.label, g && g.value, pth.branch, pth.group];
	for (const x of chans) parts.push(x.name, x.handle, x.handle && x.handle.replace(/^@/, ""), x.id);
	return talentSearchNorm(parts.filter(Boolean).join(" | "));
}
function talentMatches(c, q) {
	const words = talentSearchNorm(q).split(/\s+/).filter(Boolean).map(w => w.replace(/^@/, ""));
	if (!words.length) return true;
	const text = talentSearchText(c);
	return words.every(w => text.includes(w));          // every word somewhere: "myth gura", "holox", "@kanata"
}
function talentsBody(list) {
	const q = S.talentQuery || "";
	const shown = q.trim() ? list.filter(c => talentMatches(c, q)) : list;
	if (!list.length) return `<p>The returned list of followed channels is empty.</p>
		<ul class="list-empty"><li><a data-action="goto" data-route="settings" data-tab="channels"><i class="fa fa-caret-right"></i>Import or add channels</a></li></ul>`;
	if (!shown.length) return `<p class="cal-empty"><i class="fa fa-search"></i> No talent matches "${esc(q.trim())}".</p>`;
	const note = q.trim() ? `<p class="tl-matches">${shown.length} of ${list.length} talents</p>` : "";
	return note + channelHead() + (S.channelGroups ? groupedChannels(shown, !!q.trim()) : `<ul class="content-list channels rows">${shown.map(c => channelItem(c)).join("")}</ul>`);
}
function talentsList() { return sortChannels(mergeTalents(filtered(S.follows))); }     // one entry per talent

function renderFollowedChannels() {
	const list = talentsList();
	const groupBtn = `<button type="button" class="btn ${S.channelGroups ? "btn-primary active" : "btn-default"}" data-action="toggle-channel-groups" title="${S.channelGroups ? "Grouped by company and generation - click for one list" : "Group by company and generation"}"><i class="fa fa-sitemap"></i></button>`;
	const addBtn = `<button type="button" class="btn btn-default" data-action="goto" data-route="settings" data-tab="channels" title="Add / import channels"><i class="fa fa-plus"></i></button>`;
	return `<header><h2>Talents</h2>${headlineTotals(list.length)}
		${quickBar(groupBtn + addBtn + settingsCog("channels", "Settings: channels (add, import, blocked)"))}</header>
		${filterChips()}${checkingLine()}
		${list.length ? `<div class="tl-search"><i class="fa fa-search"></i><input type="search" id="talent-search" placeholder="Search name, @handle, company, group" title="Search talents by name, @handle, company or group" value="${esc(S.talentQuery || "")}" autocomplete="off" spellcheck="false" aria-label="Search talents"></div>` : ""}
		<div id="tl-body">${talentsBody(list)}</div>`;
}
// typing filters in place (the box keeps focus); Esc clears it
document.addEventListener("input", e => {
	if (e.target.id !== "talent-search") return;
	S.talentQuery = e.target.value;
	const body = document.getElementById("tl-body");
	if (body) { body.innerHTML = talentsBody(talentsList()); if (typeof bindImages === "function") bindImages(body); }
});
// live data while the box has focus: render() leaves a page with a focused input alone, so refresh just the list
function talentsRefreshInPlace() {
	const box = document.getElementById("talent-search"), body = document.getElementById("tl-body");
	if (!box || !body || document.activeElement !== box || S.route.name !== "user.followedChannels") return;
	body.innerHTML = talentsBody(talentsList());
	if (typeof bindImages === "function") bindImages(body);
}
document.addEventListener("keydown", e => {
	if (e.key === "Escape" && e.target.id === "talent-search" && e.target.value) {
		e.preventDefault(); e.stopPropagation();
		e.target.value = ""; e.target.dispatchEvent(new Event("input", { bubbles: true }));
	}
}, true);

// Followed Channels by company (Holodex org, else the VTuber wiki's) and group / generation (Holodex,
// in Holodex's order): one heading per company + generation (click = fold it); inside, the order of the column headers
function groupedChannels(list, searching) {
	const orgs = new Map();
	for (const c of list) {
		const { org, g } = talentInfo(c);
		const ok = org.toLowerCase();
		if (!orgs.has(ok)) orgs.set(ok, { name: org, groups: new Map(), n: 0 });
		const o = orgs.get(ok);
		if (!ORG_STYLES[o.name] && ORG_STYLES[org]) o.name = org;      // "hololive" (wiki) + "Hololive" (Holodex)
		const gk = g ? g.key : "";
		if (!o.groups.has(gk)) o.groups.set(gk, { g, items: [] });
		o.groups.get(gk).items.push(c);
		o.n++;
	}
	const rank = name => !name ? 2 : /independent/i.test(name) ? 1 : 0;      // companies, independents, the rest
	const byCode = (a, b) => (a < b ? -1 : a > b ? 1 : 0);
	const flip = S.channelSort === "company" && S.channelSortRev;
	const folded = searching ? new Set() : talentFolded();      // a search shows its matches even in folded groups
	const sections = [...orgs.values()].sort((a, b) => rank(a.name) - rank(b.name) || a.name.localeCompare(b.name));
	if (flip) sections.reverse();
	return sections.map(o => {
		const groups = [...o.groups.values()].sort((a, b) => (!a.g) - (!b.g) || (a.g && b.g ? byCode(a.g.sort, b.g.sort) : 0));
		if (flip) groups.reverse();
		return groups.map(x => {
			const id = `${o.name.toLowerCase()}|${x.g ? x.g.key : ""}`, off = folded.has(id);
			const pth = (x.g && (S.orgPaths[o.name] || {})[x.g.value]) || {};
			const label = (o.name || "Other channels") + (x.g ? " \u00b7 " + x.g.label : "");
			return `<section class="org-section tg-section ${off ? "folded" : ""}"><h3 class="tg-head"><button type="button" class="tg-btn" ${searching ? "disabled" : `data-action="toggle-talent-group" data-id="${esc(id)}"`} aria-expanded="${off ? "false" : "true"}" title="${off ? "Show" : "Fold"} ${esc(label)}${x.g && x.g.label !== x.g.value ? ` (Holodex: ${esc(x.g.value)})` : ""}"><i class="fa fa-caret-${off ? "right" : "down"}"></i><span class="tg-name">${esc(label)}</span><small>${x.items.length}</small></button>${o.name && x.g && typeof opGoAttrs === "function" ? `<button type="button" class="tg-open" ${opGoAttrs(o.name, pth.branch, pth.group || x.g.label)} title="Open the ${esc(pth.group || x.g.label)} page"><i class="fa fa-external-link"></i></button>` : ""}</h3>
			${off ? "" : `<ul class="content-list channels rows">${x.items.map(c => channelItem(c)).join("")}</ul>`}</section>`;
		}).join("");
	}).join("");
}

function renderSearch(p) {
	const r = S.search;
	const titles = { all: "All search results", channels: "Channel search results: ", streams: "Stream search results: ", videos: "Video search results: " };
	let body = "";
	if (r.loading) body = `<div class="loading-big"><span class="spinner"></span></div>`;
	else if (r.result) {
		const { items, channels, error } = r.result;
		if (error) body += `<p class="noresults"><i class="fa fa-exclamation-triangle"></i> ${esc(error)}</p>`;
		if (!items.length && !channels.length) body += `<section class="noresults">Your query didn't match anything.</section>`;
		const both = p.filter === "all";
		const live = items.filter(i => i.status === "live"), rest = items.filter(i => i.status !== "live");
		if (channels.length) body += `${both ? "<h3>Channels</h3>" : ""}<ul class="content-list channels">${channels.map(c => channelItem(c, { search: true, description: c.description })).join("")}</ul>`;
		if (live.length) body += `${both || p.filter === "videos" ? "<h3>Live now</h3>" : ""}<ul class="content-list streams">${live.map(i => streamItem(itemToStream(i))).join("")}</ul>`;
		if (rest.length) body += `${both ? "<h3>Videos</h3>" : ""}<ul class="content-list streams">${rest.map(i => streamItem(itemToStream(i))).join("")}</ul>`;
		if (r.result.continuation) body += fetchMoreButton("search", r.fetching);
	}
	return `<h2>${esc(titles[p.filter] || titles.all)}<span>${esc(p.q)}</span></h2>${body}`;
}

/* ---- the bottom "Now playing" bar (replaces the old Watching page) ---- */
// the groups that still have a session
function npGroups() { return Object.values(S.collabs || {}).filter(g => g.sessions.some(sid => S.sessions[sid])); }
function npShort(name) { name = String(name || ""); return name.length > 10 ? name.slice(0, 9) + "..." : name; }
function npIcon(sess) {
	return sess.state === "watching" ? "fa-play" : sess.state === "error" ? "fa-exclamation-triangle" : sess.state === "ended" ? "fa-stop" : "fa-spinner fa-spin";
}
// the session the bar shows in full: the one picked with its chip, else the newest single stream
function npFocusSession(singles) {
	const picked = S.npFocus && singles.find(x => x.id === S.npFocus);
	return picked || singles.slice().sort((a, b) => (a.started || 0) - (b.started || 0)).pop() || null;
}
// the player controls of one session; position and volume are filled in place (npSyncLive), so they are not in the markup
function npControlsHtml(sess) {
	const vod = !!sess.vod, id = sess.id;
	const playing = !sess.paused;
	return `<button type="button" class="np-btn np-play" data-action="np-pause" data-session="${id}" title="${playing ? "Pause" : "Play"} (Space)" aria-label="${playing ? "Pause" : "Play"}"><i class="fa ${playing ? "fa-pause" : "fa-play"}"></i></button>
		${vod && sess.duration
			? `<span class="np-time">0:00</span><input type="range" class="np-seek" min="0" max="${Math.round(sess.duration)}" step="1" value="0" data-session="${id}" aria-label="Seek"><span class="np-dur">${fmtTime(sess.duration)}</span>`
			: vod ? "" : `<span class="np-livemark" title="Playing a live stream">LIVE</span>`}
		<button type="button" class="np-btn np-mute" data-action="np-mute" data-session="${id}" title="${sess.muted ? "Unmute" : "Mute"}" aria-label="${sess.muted ? "Unmute" : "Mute"}"><i class="fa ${sess.muted ? "fa-volume-off" : "fa-volume-up"}"></i></button>
		<input type="range" class="np-volume" min="0" max="100" step="1" value="${sess.volume == null ? 100 : sess.volume}" data-session="${id}" title="Volume" aria-label="Volume">`;
}
// the focused session in full: avatar, title, channel / quality, the controls, chat, full controls, stop
function npMainHtml(sess) {
	const s = sess.stream || {};
	const watching = sess.state === "watching";
	const av = s.avatar ? `<img src="${esc(s.avatar)}" alt="" data-fallback="avatar">` : `<i class="fa ${providerIcon(s.provider)}"></i>`;
	return `<div class="np-main ${sess.state}" data-session="${sess.id}">
		<span class="np-av">${av}</span>
		<span class="np-meta"><b class="np-title" title="${esc(s.title || "")}">${esc(s.title || s.channel || s.url || "")}</b>
			<span class="np-sub"><i class="fa ${npIcon(sess)}"></i> ${esc(s.channel || s.handle || "")} &middot; ${esc(qualityLabel(sess.playing || sess.quality))}</span></span>
		${watching && sess.ipc ? npControlsHtml(sess) : ""}
		<span class="np-end">
			<button type="button" class="np-btn" data-action="session-chat" title="Open chat" aria-label="Open chat"><i class="fa fa-comments"></i></button>
			<button type="button" class="np-btn" data-action="open-dialog" title="Open full controls" aria-label="Open full controls"><i class="fa fa-sliders"></i></button>
			<button type="button" class="np-btn np-stop" data-action="close-session" title="Close stream" aria-label="Close stream"><i class="fa fa-times"></i></button>
		</span>
	</div>`;
}
// the focused session in full, then "+N playing" with a chip for each other single stream / multi-stream group
function nowPlayingBarHtml() {
	const groups = npGroups();
	const inGroup = new Set([].concat(...groups.map(g => g.sessions)));
	const singles = Object.values(S.sessions).filter(x => !inGroup.has(x.id)).sort((a, b) => a.started - b.started);
	const focus = npFocusSession(singles);
	const chips = singles.filter(x => x !== focus).map(sess => {
		const s = sess.stream || {};
		return `<div class="np-chip ${sess.state}" data-session="${sess.id}" data-action="np-focus" tabindex="0" role="button" title="Show this stream's controls">
			<i class="fa ${npIcon(sess)}"></i><b>${esc(s.channel || s.handle || s.url || "")}</b><span>${esc(qualityLabel(sess.playing || sess.quality))}</span>
			<button type="button" class="btn btn-hint" data-action="session-chat" title="Open chat"><i class="fa fa-comments"></i></button>
			<button type="button" class="btn btn-danger" data-action="close-session" title="Close stream"><i class="fa fa-times"></i></button>
		</div>`;
	});
	const gchips = groups.map(g => {
		const live = g.sessions.map(sid => S.sessions[sid]).filter(Boolean);
		const names = live.map(x => npShort(x.stream && (x.stream.channel || x.stream.handle)));
		return `<div class="np-chip np-group ${S.npGroup === g.id ? "open" : ""}" data-action="np-group" data-group="${g.id}" title="Open the multi-stream controls">
			<i class="fa fa-object-group"></i><b>Multi-stream ${live.length}</b><span>${esc(names.slice(0, 3).join(", ") + (names.length > 3 ? ".." : ""))}</span>
		</div>`;
	});
	const others = gchips.concat(chips);
	const more = focus && others.length ? `<span class="np-more">+${Object.keys(S.sessions).length - 1} playing</span>` : "";
	return (focus ? npMainHtml(focus) : "") + (others.length ? `<div class="np-others">${more}${others.join("")}</div>` : "");
}
// every volume slider of one session shows the same level (the bottom bar's and the video page's); 0-100 %
function npVolumeSync(sid, v, except) {
	if (typeof document === "undefined" || v == null) return;
	const val = String(Math.min(100, Math.max(0, Math.round(v))));
	for (const el of document.querySelectorAll(".np-volume")) {
		if (el !== except && el.dataset.session === sid && el.value !== val) el.value = val;
	}
}
// position, times and volume change without touching the markup (a seek bar ticking every second must not rebuild the bar)
function npSyncLive(barEl) {
	const main = barEl.querySelector(".np-main");
	const sess = main && S.sessions[main.dataset.session];
	if (!sess) return;
	const seek = main.querySelector(".np-seek"), time = main.querySelector(".np-time"), vol = main.querySelector(".np-volume");
	if (seek && !S.seeking && sess.pos != null) {
		seek.value = Math.round(sess.pos);
		if (time) time.textContent = fmtTime(sess.pos);
		seek.style.setProperty("--np-fill", (seek.max > 0 ? Math.min(100, 100 * seek.value / seek.max) : 0) + "%");
	}
	if (vol && !S.draggingVolume && sess.volume != null) npVolumeSync(sess.id, sess.volume, null);
}
// what the panel above the bar holds for one group: its head + each member session
function nowPlayingPanelHtml(g) {
	const members = g.sessions.map(sid => S.sessions[sid]).filter(Boolean);
	return collabHead(g) + `<ul class="np-list">${members.map(sessionPresentation).join("")}</ul>`;
}
function closeNowPanel() { S.npGroup = null; updateNowPlaying(); }
// redraw the bar (and the open panel) in place; skips what would break a drag or an open drop-down
function updateNowPlaying() {
	const box = typeof document !== "undefined" && document.getElementById("now-playing");
	if (!box) return;
	const groups = npGroups();
	if (S.npGroup && !groups.some(g => g.id === S.npGroup)) S.npGroup = null;     // the group ended
	const bar = nowPlayingBarHtml();
	box.classList.toggle("hidden", !bar);
	document.body.classList.toggle("np-on", !!bar);
	let barEl = box.querySelector(".np-bar"), panelEl = box.querySelector(".np-panel");
	if (!barEl) {
		box.innerHTML = '<div class="np-panel hidden"></div><div class="np-bar"></div>';
		barEl = box.querySelector(".np-bar"); panelEl = box.querySelector(".np-panel");
	}
	if (!barEl || !panelEl) return;   // no real page (test stub)
	if (barEl._html !== bar && !S.draggingVolume && !S.seeking) {
		const had = barEl.contains(document.activeElement) && document.activeElement.dataset ? document.activeElement.dataset.action : "";
		barEl.innerHTML = bar; barEl._html = bar;
		const again = had && barEl.querySelector('[data-action="' + had + '"]');   // keep the keyboard focus on the same button
		if (again) again.focus();
	}
	npSyncLive(barEl);
	const g = S.npGroup && groups.find(x => x.id === S.npGroup);
	panelEl.classList.toggle("hidden", !g);
	if (!g) { panelEl.innerHTML = ""; panelEl._html = ""; return; }
	if (S.draggingVolume || panelEl.querySelector(".drop-down.expanded")) return;
	const html = nowPlayingPanelHtml(g);
	if (panelEl._html !== html) { panelEl.innerHTML = html; panelEl._html = html; bindImages(panelEl); }
}

function sessionPresentation(sess) { return runHooks("sessionPresentation", sessionPresentationBase(sess), sess); }
function sessionPresentationBase(sess) {
	const s = sess.stream;
	const stateText = { preparing: "Preparing...", choosing: "Choose a quality", launching: "Launching...", watching: "Watching", ended: "Stream ended", error: "Error" }[sess.state];
	return `<li class="stream-presentation" data-session="${sess.id}">
		<div class="image">
			<section class="preview ${s.provider || ""} opened" data-action="open-dialog">
				${s.thumbnail ? `<img class="previewImage" src="${esc(s.thumbnail)}" data-fallback="preview">` : `<div class="previewError"></div>`}
			</section>
		</div>
		<div class="info">
			<h3 class="title"><i class="fa ${providerIcon(s.provider)} provider"></i><a data-action="open-session-channel">${esc(s.channel || s.handle || s.url)}</a></h3>
			<div class="state ${sess.state}"><i class="fa ${sess.state === "watching" ? "fa-play" : sess.state === "error" ? "fa-exclamation-triangle" : sess.state === "ended" ? "fa-stop" : "fa-spinner fa-spin"}"></i> ${stateText} &middot; ${esc(qualityLabel(sess.quality))}</div>
			${s.started_at || s.viewers != null ? `<div class="stats-row">
				<span><i class="fa fa-clock-o"></i>${hoursFromNow(s.started_at)}</span>
				<span><i class="fa fa-users"></i>${fmtViewers(s.viewers)}</span></div>` : ""}
			<div class="status" data-selectable>${esc(s.title || "")}</div>
			<footer class="buttons">
				<div class="button-list-horizontal">
					<button type="button" class="btn btn-primary" data-action="open-dialog" title="Open dialog"><i class="fa fa-arrow-up"></i></button>
					<button type="button" class="btn btn-danger" data-action="close-session" title="Close stream"><i class="fa fa-times"></i></button>
				</div>
				<div class="button-list-horizontal">
					<button type="button" class="btn btn-hint" data-action="session-chat" title="Open chat"><i class="fa fa-comments"></i></button>
					<button type="button" class="btn btn-info" data-action="session-share" title="Copy stream URL to clipboard"><i class="fa fa-share-alt"></i></button>
				</div>
				${qualityDropdown(sess)}
			</footer>
		</div>
	</li>`;
}

function qualityDropdown(sess) {
	// the stream's real qualities once Streamlink has listed them (e.g. 1080p60, 720p60, 480p, ...),
	// otherwise the resolution presets
	const current = sess.playing || sess.quality;
	const opts = sess.available && sess.available.length
		? sess.available.slice().sort((a, b) => streamHeight(b) - streamHeight(a)).map(n => [n, qualityLabel(n)])
		: S.qualities.map(q => [q.id, q.label]);
	return `<div class="drop-down stream-quality" data-session="${sess.id}">
		<div class="selection" data-action="dropdown-toggle">${esc(qualityLabel(current))}</div>
		<ul>${opts.map(([v, l]) => `<li class="${v === current ? "selected" : ""}" data-action="session-quality" data-value="${esc(v)}">${esc(l)}</li>`).join("")}</ul>
	</div>`;
}

// the player Streamlink uses (its "player=" config, or Settings > Player), named from its file
function playerName() {
	const exe = (S.mpv || "").split(/[\\/]/).pop().toLowerCase().replace(/\.(exe|com)$/, "");
	const known = { mpv: "mpv", vlc: "VLC", "mpc-hc64": "MPC-HC", "mpc-hc": "MPC-HC", "mpc-be64": "MPC-BE", "mpc-be": "MPC-BE",
		potplayermini64: "PotPlayer", potplayermini: "PotPlayer", potplayer: "PotPlayer", iina: "IINA" };
	return exe ? (known[exe] || exe) : "your player";
}
// version from the last update check, when there is one (" 8.6.3")
function componentVersion(id) {
	const it = ((S.updates && S.updates.items) || []).find(i => i.id === id);
	if (!it || !it.current) return "";
	if (id === "mpv" && !/mpv/i.test(playerName())) return "";
	return " " + esc(String(it.current).replace(/^build /, "(build ") + (/^build /.test(it.current) ? ")" : ""));
}

function renderAbout() {
	loadChangelog();
	return `<main-about class="content-about">
	<dl>
		<dt>Application</dt><dd>Oshi Deck v${esc(S.version)} <button type="button" class="btn btn-default small icon-and-text" data-action="app-restart" style="margin-left:.8em"><i class="fa fa-repeat"></i>Restart app</button> <button type="button" class="btn btn-default small icon-and-text" data-action="wn-open"><i class="fa fa-star"></i>What's new</button></dd>
		<dt>Based on</dt><dd><a data-action="open-url" data-url="https://github.com/streamlink/streamlink-twitch-gui">Streamlink Twitch GUI</a> (layout, theme and behaviour)</dd>
		<dt>Playback</dt><dd><a data-action="open-url" data-url="https://streamlink.github.io/">Streamlink</a>${componentVersion("streamlink")} + ${esc(playerName())}${componentVersion("mpv")}</dd>
		<dt>Monitoring</dt><dd>YouTube via <a data-action="open-url" data-url="https://github.com/yt-dlp/yt-dlp">yt-dlp</a>, Twitch via Twitch's public GQL API</dd>
		<dt>Followed channels</dt><dd>${S.follows.filter(f => f.provider === "youtube").length} YouTube, ${S.follows.filter(f => f.provider === "twitch").length} Twitch</dd>
		<dt>Last check</dt><dd>${S.monitor.last_check ? esc(fmtDate(S.monitor.last_check)) : "never"}</dd>
		<dt>Log</dt><dd><button type="button" class="btn btn-default small icon-and-text" data-action="goto" data-route="log"><i class="fa fa-file-text-o"></i>Open the log</button></dd>
	</dl>
	<section class="changelog" id="changelog">${S.changelog ? changelogHtml() : '<span class="spinner"></span>'}</section></main-about>`;
}
// "What's new": ui/CHANGELOG.md, rendered (headings + bullet lists only) - one version at a time, picked from a drop-down
function mdBlock(lines) {
	let html = "", inList = false;
	const close = () => { if (inList) { html += "</ul>"; inList = false; } };
	for (const raw of lines) {
		const line = raw.trimEnd();
		if (/^### /.test(line)) { close(); html += `<h4>${esc(line.slice(4))}</h4>`; }
		else if (/^- /.test(line)) { if (!inList) { html += "<ul>"; inList = true; } html += `<li>${esc(line.slice(2))}</li>`; }
		else if (line.trim()) { close(); html += `<p class="hint">${esc(line)}</p>`; }
		else close();
	}
	close();
	return html;
}
function parseChangelog(md) {
	const versions = [];
	let cur = null;
	for (const line of md.split(/\r?\n/)) {
		if (/^# /.test(line)) continue;
		if (/^## /.test(line)) { cur = { title: line.slice(3).trim(), lines: [] }; versions.push(cur); }
		else if (cur) cur.lines.push(line);
	}
	return versions.map(v => ({ title: v.title, html: mdBlock(v.lines) }));
}
function changelogHtml() {
	const vs = S.changelog || [];
	if (!vs.length) return "";
	const i = Math.min(S.changelogPick || 0, vs.length - 1);
	return `<div class="cl-head"><h2>What's new</h2>
		<select class="form-control cl-version" aria-label="Version">${vs.map((v, n) => `<option value="${n}"${n === i ? " selected" : ""}>${esc(v.title)}</option>`).join("")}</select></div>
		<div class="cl-body">${vs[i].html}</div>`;
}
async function loadChangelog() {
	if (!S.changelog) {
		try {
			S.changelog = parseChangelog(await (await fetch("CHANGELOG.md?v=" + encodeURIComponent(S.version || ""))).text());
		} catch (e) {
			S.changelog = [];
		}
	}
	const el = document.getElementById("changelog");
	if (el) el.innerHTML = changelogHtml();
}
document.addEventListener("change", e => {
	if (!e.target.matches(".cl-version")) return;
	S.changelogPick = Number(e.target.value) || 0;
	const el = document.getElementById("changelog");
	if (el) el.innerHTML = changelogHtml();
});

function renderLog() {
	const lines = S.log.slice(-800).reverse();
	return `<header><h2>Log</h2>${quickBar(`<button type="button" class="btn btn-default" data-action="copy-log" title="Copy log"><i class="fa fa-clipboard"></i></button>`)}</header>
	<ul class="log-list" data-selectable>${lines.map(l => `<li class="${esc(l.level)}"><span class="t">${esc(new Date(l.t * 1000).toLocaleTimeString())}</span><span class="src">${esc(l.source)}</span>${esc(l.line)}</li>`).join("")}</ul>`;
}

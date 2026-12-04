/* Oshi Deck - front end.
 * Pages/components mirror Streamlink Twitch GUI's routes and templates:
 *   user.followedStreams / user.followedChannels / search / settings.* / about
 *   stream-item, channel-item, stream-presentation, modal-streaming, search-bar, quick-bar, settings-row
 */
"use strict";

const S = {
	settings: {}, follows: [], monitor: { streams: [], channel_status: {} }, sessions: {}, qualities: [],
	log: [], lsmFile: "", version: "",
	account: null, signedIn: false, progress: {}, itemIndex: {}, pages: {}, mpv: "",
	route: { name: "user.followedStreams", params: {} }, back: [], fwd: [],
	modalSession: null, modalShowLog: false, modalOther: null,
	draft: null, search: { q: "", filter: "all", loading: false, result: null },
	filter: "all", channelSort: "status",
	channelGroups: (() => { try { return localStorage.getItem("channelGroups") !== "0"; } catch (e) { return true; } })(),
};

/* ----------------------------------------------------------------- routing */
// the Settings page: each feature adds its rows with settingsPart((html, p) => html), in load order
const SETTINGS_PARTS = [];
function settingsPart(fn) { SETTINGS_PARTS.push(fn); }
function renderSettingsAll(p) { return SETTINGS_PARTS.reduce((html, fn) => fn(html, p), renderSettings(p)); }

const ROUTES = {
	"user.followedStreams": renderFollowedStreams,
	"user.followedUpcoming": renderFollowedUpcoming,
	"user.followedChannels": renderFollowedChannels,
	"search": renderSearch,
	"settings": renderSettingsAll,
	"about": renderAbout,
	"log": renderLog,
};

function go(name, params = {}, push = true) {
	if (!ROUTES[name]) name = "user.followedStreams";
	if (push) {
		keepScroll();
		S.back.push(S.route);
		S.fwd = [];
	}
	if (name === "settings" && S.route.name !== "settings") S.draft = deepCopy(S.settings);
	S.route = { name, params };
	render(true);
}
function goBack() { if (S.back.length) { keepScroll(); S.fwd.push(S.route); S.route = S.back.pop(); render(true); restoreScroll(); } }
function goForward() { if (S.fwd.length) { keepScroll(); S.back.push(S.route); S.route = S.fwd.pop(); render(true); restoreScroll(); } }
// back / forward return to where you were on that page (the Posts page keeps its own place: feed.js)
function keepScroll() { const m = $("#content"); if (m) S.route.scroll = m.scrollTop; }
function restoreScroll() {
	const y = S.route.scroll, m = $("#content");
	if (!y || !m || S.route.name === "tweets") return;
	m.scrollTop = y;
	if (typeof requestAnimationFrame === "function") requestAnimationFrame(() => { if (m.scrollTop < y) m.scrollTop = y; });   // pictures still loading
}

// a page's HTML: its route + the features' "page:<name>" hooks
// what the list pages show from a "monitor" update (not the progress / percent, which tick during a check);
// the live thumbnails' refresh slot (every 10 min, see cards.js) is part of it
function monitorSig(d) {
	try { return JSON.stringify([d.streams, d.channel_status, d.channel_langs, d.error, d.mode, !!d.checking, Math.floor((d.last_check || 0) / 600)]); }
	catch (e) { return String(Math.random()); }
}
let _lastScroll = 0, _idleTimer = 0;
document.addEventListener("scroll", () => { _lastScroll = Date.now(); }, true);
// a redraw of live data, held back while you're scrolling (a full page redraw mid-scroll is what stutters)
function renderWhenIdle(route) {
	route = route || S.route.name;
	clearTimeout(_idleTimer);
	if (S.route.name !== route) return;              // you went to another page meanwhile: it draws itself
	const wait = 700 - (Date.now() - _lastScroll);
	if (wait > 0) { _idleTimer = setTimeout(() => renderWhenIdle(route), wait); return; }
	render(false);
}
function drawPage(name, params) { return runHooks("page:" + name, ROUTES[name](params), params); }

// features that act around every redraw: aroundRender(routeChanged => { before; return () => { after }; })
// - "before" parts run last-loaded first, "after" parts first-loaded first (like nested wrappers)
const RENDER_AROUND = [];
function aroundRender(fn) { RENDER_AROUND.push(fn); }
function render(routeChanged = false) {
	const afters = RENDER_AROUND.slice().reverse().map(fn => fn(routeChanged));
	renderRoute(routeChanged);
	afters.reverse().forEach(f => f && f());
}
function renderRoute(routeChanged) {
	const main = $("#content");
	const scroll = main.scrollTop;
	// keep focus/caret in inputs alive when re-rendering live data
	if (!routeChanged && main.contains(document.activeElement) && document.activeElement.tagName === "INPUT") {
		updateChrome();
		return;
	}
	main.innerHTML = drawPage(S.route.name, S.route.params) || "";
	if (routeChanged) {
		main.style.animation = "none"; void main.offsetWidth; main.style.animation = "";
		main.scrollTop = 0;
	} else {
		$$(".content-list", main).forEach(el => el.classList.add("no-anim"));
		$$("fieldset, .stream-presentation", main).forEach(el => el.style.animation = "none");
		main.scrollTop = scroll;
	}
	bindImages(main);
	updateChrome();
}

function updateChrome() {
	const live = S.monitor.streams.filter(s => s.status === "live").length;
	$("#count-live").textContent = live ? live : "";
	$("#count-channels").textContent = S.follows.length ? S.follows.length : "";
	updateNowPlaying();
	const ind = $("#user-indicator");
	ind.classList.toggle("hidden", !S.settings.notify && !S.monitor.checking);
	ind.classList.toggle("indicator-error", !!S.monitor.error);
	ind.classList.toggle("indicator-busy", !!S.monitor.checking);
	const last = S.monitor.last_check ? fmtDate(S.monitor.last_check, false) : "never";
	$("#btn-user").classList.toggle("btn-no-user", !S.account);
	$("#btn-user").title = (S.account ? `Signed in as ${S.account.name}\n` : "Not signed in to YouTube\n") +
		`${S.follows.length} followed channels\nLast check: ${last}` +
		(S.monitor.checking ? `\nChecking followed channels... ${S.monitor.percent || 0}%` : "") +
		(S.monitor.error ? `\n${S.monitor.error}` : "") +
		`\nNotifications: ${S.settings.notify ? "enabled" : "disabled"}`;
	applyCardSize();
	document.body.classList.toggle("show-provider", true);
	document.body.className = document.body.className.replace(/accent-\w+/, "accent-" + (S.settings.accent || "purple"));
	document.body.classList.toggle("theme-black", (S.settings.theme || "black") === "black");
	document.body.classList.toggle("theme-grey", S.settings.theme === "grey");
	$("#search-input").placeholder = "Search talents, streams";
	runHooks("chrome", null);   // the rail + Followed list + active nav item (js/rail.js)
	topProgress();
}
// the thin bar at the very top: whatever background work is running, on every page. bgJobs() lists it (first =
// shown): the channel check, Holodex tags / oshi marks, the music library's first fill, Posts / tweets catching up.
// Steady refreshes (a few channels at a time) don't count - only real catching up (under 80 % fresh).
function bgJobs() {
	const out = [], m = S.monitor || {};
	const cnt = (d, t, what) => t ? `${d || 0} of ${t} ${what}` : "";
	if (m.checking) {
		const pct = Math.max(m.percent || 0, S.checkPct || 0);
		S.checkPct = pct;
		const steps = m.steps || [], i = steps.findIndex(x => x.state === "active"), cur = steps[i];
		out.push({ name: "Checking followed channels", pct,
			detail: cur ? `Step ${i + 1} of ${steps.length}: ${cur.label}${cur.total ? ` - ${cur.done}/${cur.total}` : ""}` : "Starting..." });
	}
	const h = S.holodex || {}, wa = S.wikiActivity;
	if (h.enabled && (h.busy || h.action)) out.push({ name: "Loading Holodex tags", pct: h.total ? 100 * (h.looked_up || 0) / h.total : null,
		detail: h.action || cnt(h.looked_up, h.total, "channels") });
	if (wa && S.settings.org_frames !== false && (wa.busy || wa.action)) out.push({ name: "Loading oshi marks", pct: wa.total ? 100 * (wa.done || 0) / wa.total : null,
		detail: wa.action || cnt(wa.done, wa.total, "talents") });
	const ms = (S.music && S.music.lib && S.music.lib.status) || {};
	if (ms.busy && ms.channels_total) out.push({ name: "Collecting songs", pct: 100 * (ms.channels_done || 0) / ms.channels_total,
		detail: cnt(ms.channels_done, ms.channels_total, "talents") + " (Music)" });
	const catching = (a, name, what) => {
		if (a && a.total && a.done < a.total * 0.8 && a.enabled !== false) out.push({ name, pct: 100 * a.done / a.total, detail: a.action || cnt(a.done, a.total, what) });
	};
	if (S.tweets) { catching(S.tweets.pactivity, "Reading community posts", "channels"); catching(S.tweets.activity, "Reading tweets", "accounts"); }
	return out;
}
function topProgress() {
	const el = document.getElementById("top-progress");
	if (!el) return;
	const jobs = bgJobs(), on = jobs.length > 0, top = jobs[0];
	el.classList.toggle("on", on);
	el.classList.toggle("indet", on && top.pct == null);
	el.dataset.jobs = jobs.map(j => j.name).join(", ");
	if (el.firstElementChild) el.firstElementChild.style.width = (on ? (top.pct == null ? 30 : Math.max(Math.round(top.pct), 2)) : 100) + "%";
	const btn = document.getElementById("btn-activity");
	if (btn) {
		btn.classList.toggle("busy", on);
		btn.title = on ? "Background activity: " + jobs.map(j => j.name).join(", ") : "Background activity (nothing running)";
	}
	activityPopRefresh(jobs);
}
// the title bar's activity button: a popup with every running job, its progress and current step (the detailed
// version of the thin top bar)
function activityPopHtml(jobs) {
	const m = S.monitor || {};
	const rows = jobs.map(j => {
		const pct = j.pct == null ? null : Math.max(0, Math.min(100, Math.round(j.pct)));
		return `<li><div class="ap-row"><b>${esc(j.name)}</b><span>${pct == null ? "" : pct + "%"}</span></div>
			<div class="ap-bar ${pct == null ? "indet" : ""}"><div style="width:${pct == null ? 30 : Math.max(pct, 2)}%"></div></div>
			${j.detail ? `<p>${esc(j.detail)}</p>` : ""}</li>`;
	}).join("");
	const last = m.last_check ? `Last full check: ${esc(fmtDate(m.last_check, false))}` : "No full check yet";
	return `<div class="ap-head"><b><i class="fa fa-tasks"></i> Background activity</b><span>${jobs.length ? `${jobs.length} running` : "Nothing running"}</span></div>
		${rows ? `<ul class="ap-list">${rows}</ul>` : `<p class="ap-quiet">All caught up - the app checks again on its own.</p>`}
		<div class="ap-foot"><span>${last}</span><a data-action="activity-health" tabindex="0">All background jobs (Health)</a></div>`;
}
function activityPopRefresh(jobs) {
	const pop = document.getElementById("activity-pop");
	if (!pop || pop.classList.contains("hidden")) return;
	const html = activityPopHtml(jobs || bgJobs());
	if (pop._html !== html) { pop.innerHTML = html; pop._html = html; }
}
function activityPopToggle(open) {
	const pop = document.getElementById("activity-pop"), btn = document.getElementById("btn-activity");
	if (!pop) return;
	const show = open == null ? pop.classList.contains("hidden") : !!open;
	pop.classList.toggle("hidden", !show);
	if (btn) btn.setAttribute("aria-expanded", String(show));
	if (show) { pop._html = ""; activityPopRefresh(); }
}
// its click actions are in actions.js (ACTIONS is defined there, after this file)
if (typeof document !== "undefined" && document.addEventListener) {
	// close on a click outside it, or Esc
	document.addEventListener("click", e => {
		const pop = document.getElementById("activity-pop");
		if (!pop || pop.classList.contains("hidden") || !e.target.closest) return;
		if (!e.target.closest("#activity-pop") && !e.target.closest("#btn-activity")) activityPopToggle(false);
	});
	// Esc closes the popup first - and only the popup (not a dialog / fullscreen behind it as well)
	document.addEventListener("keydown", e => {
		const pop = document.getElementById("activity-pop");
		if (e.key === "Escape" && pop && !pop.classList.contains("hidden")) { activityPopToggle(false); e.stopImmediatePropagation(); }
	});
}

function bindImages(root) {
	$$("img[data-fallback]", root).forEach(img => {
		img.addEventListener("error", function retry() {
			// image servers rate-limit a page full of avatars (HTTP 429): try twice more before giving up
			const n = Number(img.dataset.retry || 0);
			if (n < 2 && !img.src.startsWith("data:") && !img.src.startsWith("blob:")) {
				img.dataset.retry = n + 1;
				const src = img.src;
				img.addEventListener("error", retry, { once: true });
				setTimeout(() => { img.src = "about:blank"; img.src = src; }, 2000 * (n + 1) + Math.random() * 1500);
				return;
			}
			const div = document.createElement("div");
			div.className = "previewError";
			if (img.dataset.fallback === "logo") div.innerHTML = `<i class="fa ${img.dataset.icon || "fa-user"}"></i>`;
			img.replaceWith(div);
		}, { once: true });
	});
}

/* --------------------------------------------------------------- events */
document.addEventListener("click", e => {
	if (!e.target.closest(".context-menu")) hideContextMenu();
	if (!e.target.closest(".search-bar")) $("#search-dropdown").classList.add("hidden");
	if (!e.target.closest(".drop-down")) $$(".drop-down.expanded").forEach(d => d.classList.remove("expanded"));
	if (S.npGroup && !e.target.closest("#now-playing")) closeNowPanel();   // click outside the multi-stream panel
	const el = e.target.closest("[data-action]");
	if (el && ACTIONS[el.dataset.action]) {
		e.preventDefault();
		e.stopPropagation();
		ACTIONS[el.dataset.action](el, e);
		return;
	}
	const nav = e.target.closest("#rail [data-route], #main-menu [data-route]");
	if (nav) go(nav.dataset.route);
	if (e.target === $("#modal-service") && S.modalSession) closeModal();
});

document.addEventListener("contextmenu", e => {
	if (e.target.closest("input")) return;
	e.preventDefault();
	const stream = e.target.closest("[data-context=stream]") && streamFromEl(e.target);
	if (stream) {
		const chURL = stream.provider === "twitch" ? stream.url : channelUrl("youtube", stream.channel_id, stream.handle);
		const followed = S.follows.some(f => `${f.provider}:${f.id}` === stream.channel_key);
		const items = [
			{ icon: "fa-play", label: stream.status === "upcoming" ? "Scheduled " + fmtDate(stream.scheduled_at) : "Launch stream", run: () => launch(stream) },
			...(stream.status !== "upcoming" && typeof vdPlayInWindow === "function" ? [{ icon: "fa-window-restore", label: "Launch in mpv window", run: () => vdPlayInWindow(stream) }] : []),
			...(stream.status !== "upcoming" ? ["1080p60", "1080p", "720p60", "720p", "480p"].map(q => ({ icon: "fa-eye", label: "Launch in " + qualityLabel(q), run: () => launch(stream, q) })) : []),
			"-",
			{ icon: "fa-comments", label: "Open chat", run: () => api().open_chat(stream) },
			{ icon: "fa-external-link", label: "Open in browser", run: () => api().open_url(stream.url) },
			{ icon: "fa-user", label: "Channel page", run: () => stream.provider === "youtube" && stream.channel_id ? go("channel", { id: stream.channel_id, tab: "streams" }) : api().open_url(chURL) },
			{ icon: "fa-clipboard", label: "Copy link address", run: () => { api().copy(stream.url); toast("Copied"); } },
			"-",
			followed
				? { icon: "fa-heart", label: "Unfollow channel", run: async () => { S.follows = await api().unfollow(stream.provider, stream.channel_id); render(false); } }
				: { icon: "fa-heart-o", label: "Follow channel", run: async () => { S.follows = await api().follow({ provider: stream.provider, id: stream.channel_id, name: stream.channel, handle: stream.handle }); toast("Following " + stream.channel); render(false); } },
			...(stream.channel_key ? [{ icon: "fa-ban", label: "Block channel", run: () => blockChannel(stream.channel_key, stream.channel) }] : []),
			...talentMenuItems(stream.channel_key, stream.channel),
		];
		showContextMenu(e.clientX, e.clientY, items);
		return;
	}
	const c = e.target.closest("[data-context=channel]") && channelFromEl(e.target);
	if (c) {
		const url = channelUrl(c.provider, c.id, c.handle);
		const following = S.follows.some(f => f.provider === c.provider && f.id === c.id);
		const live = S.monitor.streams.find(s => s.channel_key === `${c.provider}:${c.id}` && s.status === "live");
		showContextMenu(e.clientX, e.clientY, [
			...(live ? [{ icon: "fa-play", label: "Launch stream", run: () => launch(live) }, "-"] : []),
			{ icon: "fa-external-link", label: "Open in browser", run: () => api().open_url(url) },
			{ icon: "fa-clipboard", label: "Copy channel URL", run: () => { api().copy(url); toast("Copied"); } },
			"-",
			following
				? { icon: "fa-heart", label: unfollowLabel(c, e.target),
					run: () => unfollowFlow(c, e.target) }
				: { icon: "fa-heart-o", label: "Follow", run: async () => { S.follows = await api().follow(c); render(false); } },
			{ icon: "fa-ban", label: "Block channel", run: () => blockChannel(`${c.provider}:${c.id}`, c.name) },
			...talentMenuItems(`${c.provider}:${c.id}`, c.name),
		]);
	}
});

document.addEventListener("input", e => {
	const el = e.target;
	if (el.dataset.setting) {
		S.draft[el.dataset.setting] = el.dataset.num ? Number(el.value) : el.value;
		settingsDirtyUpdate();
	} else if (el.dataset.quality) {
		const q = S.draft.qualities = Object.assign({}, S.draft.qualities);
		q[el.dataset.quality] = Object.assign({}, q[el.dataset.quality], { [el.dataset.field]: el.value });
		settingsDirtyUpdate();
	}
});

document.addEventListener("keydown", e => {
	if (e.target.id === "search-input" && e.key === "Enter") {
		$("#search-dropdown").classList.add("hidden");
		doSearch(e.target.value, S.search.filter || "all");
	} else if (e.target.id === "add-channel" && e.key === "Enter") {
		ACTIONS["add-channel"]();
	} else if (e.key === "Enter" && ((S.modalSession && S.sessions[S.modalSession] && S.sessions[S.modalSession].state === "choosing")
		|| (S.route.name === "video" && S.choice && S.sessions[S.choice.sid] && S.sessions[S.choice.sid].state === "choosing"))) {
		e.preventDefault();
		ACTIONS["confirm-launch"]();
	} else if (e.key === "Enter" && typeof wizEnter === "function" && wizEnter(e)) {
		e.preventDefault();                           // setup wizard: Enter = Next
	} else if (e.key === "Enter" && e.target.dataset && e.target.dataset.action && e.target.getAttribute("tabindex") !== null
		&& !["BUTTON", "A", "INPUT", "SELECT", "TEXTAREA"].includes(e.target.tagName) && !e.target.closest(".check-box, .radio-item")) {
		e.preventDefault();                           // a focused row / tile / tab (Talents rows, Home tiles...): Enter = click
		e.target.click();
	} else if (e.key === "Escape") {                 // closes the top-most thing only
		if ($$(".context-menu").length) hideContextMenu();
		else if (typeof wizActive === "function" && wizActive()) wizEscape();
		else if (S.modalSession || S.modalOther) closeModal();
		else if (S.npGroup) closeNowPanel();
	} else if (e.key === "F5") {
		e.preventDefault();
		ACTIONS.refresh();
	} else if (e.altKey && e.key === "ArrowLeft") goBack();
	else if (e.altKey && e.key === "ArrowRight") goForward();
});
document.addEventListener("mouseup", e => {
	if (e.button === 3) goBack();
	if (e.button === 4) goForward();
});

/* frameless window: drag by the title bar, resize by the edges (native, keeps Aero Snap) */
$("#titlebar").addEventListener("mousedown", e => {
	if (e.button !== 0 || e.target.closest("button, input")) return;
	api().win_drag("caption");
});
$("#titlebar").addEventListener("dblclick", e => {
	if (e.target.closest("button, input")) return;
	api().win_maximize();
});
$$("[data-resize]").forEach(el => el.addEventListener("mousedown", e => {
	if (e.button === 0) { e.preventDefault(); api().win_drag(el.dataset.resize); }
}));

/* ------------------------------------------------------- python -> js */
// Every feature listens with onEvt(names, (data, name) => ...): all listeners get every event (core first,
// then in load order), and the page is redrawn once at the end however many of them asked for it.
const EVT = {};
function onEvt(names, fn) { for (const n of [].concat(names)) (EVT[n] = EVT[n] || []).push(fn); }

window.__evt = (name, data) => {
	const realRender = render;
	let want = null;                          // null: no redraw asked; else whether the route changed
	render = (routeChanged = false) => { want = !!(want || routeChanged); };
	try {
		for (const fn of [coreEvt, ...(EVT[name] || [])]) {
			try { fn === coreEvt ? coreEvt(name, data) : fn(data, name); }
			catch (e) { console.error("event " + name, e); }
		}
	} finally {
		render = realRender;
	}
	if (want !== null) render(want);
	topProgress();                           // any event may start / end background work
};

function coreEvt(name, data) {
	if (name === "monitor-progress") {
		if (!S.monitor.checking && data.checking) S.checkPct = 0;   // a new check
		Object.assign(S.monitor, data);
		refreshActivity();
		updateChrome();
		return;
	}
	if (name === "holodex-activity") {
		S.holodex = data;
		refreshActivity();
		return;
	}
	if (name === "monitor") {
		if (!data.checking) S.checkPct = 0;
		// 2.8.3: many "monitor" updates change nothing on screen (Holodex tags, Spaces, other platforms...) - those
		// don't redraw the list pages any more; a real change waits until you stop scrolling
		const sig = monitorSig(data), same = sig === S._monSig;
		S._monSig = sig;
		S.monitor = data;
		if (["myday", "live.big", "user.followedStreams", "user.followedUpcoming", "user.followedChannels", "about"].includes(S.route.name) && !same) renderWhenIdle();
		else updateChrome();
	} else if (name === "session") {
		if (data.patch) {      // player controls: pause / volume / position, no full session
			if (S.sessions[data.id]) { Object.assign(S.sessions[data.id], data.patch); updateNowPlaying(); }
			return;
		}
		if (data.removed) delete S.sessions[data.id];
		else S.sessions[data.id] = data;
		if (data.vod && data.pos && data.duration && data.stream && data.stream.video_id) {
			S.progress[data.stream.video_id] = Math.round(100 * data.pos / data.duration);
		}
		if (S.modalSession === data.id) renderModal();
		updateChrome();   // also updates the bottom bar in place
	} else if (name === "open-session") {
		S.sessions[data.id] = data;
		openSessionModal(data.id, true);
		updateChrome();
	} else if (name === "log") {
		S.log.push(data);
		if (S.log.length > 2000) S.log.splice(0, S.log.length - 2000);
		if (S.route.name === "log") render(false);
	} else if (name === "window") {
		document.body.classList.toggle("maximized", !!data.maximized);
		$(".btn-max").className = "btn-max fa " + (data.maximized ? "fa-clone" : "fa-plus");
	} else if (name === "goto") {
		go(data);
	} else if (name === "setting") {                    // changed outside the page (the tray menu)
		S.settings[data.key] = data.value;
		if (S.draft) S.draft[data.key] = data.value;
		if (S.route.name === "settings") render(true);
	} else if (name === "progress") {
		S.progress[data.video_id] = data.percent;
	} else if (name === "account") {
		S.account = data;
		// a cookies.txt you set keeps counting even when the account name can't be read with it
		S.signedIn = !!data || S.cookiesVia === "cookies";
		S.pages = {};
		if (S.route.name === "settings") render(true);
		else updateChrome();
		if (data) toast(`Signed in as ${data.name}`);
	} else if (name === "account-login-failed") {
		S.loginPending = false;
		if (S.route.name === "settings") render(false);
	} else if (name === "follows") {
		S.follows = data;
		render(false);
	} else if (name === "confirm-quit") {
		confirmModal("Are you sure you want to quit?", `There are still ${data} streams running.`,
			`<button type="button" class="btn btn-primary icon-and-text" data-action="quit-cancel"><i class="fa fa-arrow-left"></i>Cancel</button>
			 <button type="button" class="btn btn-danger icon-and-text" data-action="quit-close"><i class="fa fa-times"></i>Close streams</button>
			 <button type="button" class="btn btn-info icon-and-text" data-action="quit-keep"><i class="fa fa-sign-out"></i>Keep streams</button>`);
	}
}

/* refresh relative times every minute (Twitch GUI updates these with interval=60000) */
setInterval(() => {
	if (["myday", "live.big", "user.followedStreams", "user.followedUpcoming", "user.followedChannels"].includes(S.route.name)) render(false);
}, 60000);

async function boot() {
	const d = await api().init();
	Object.assign(S, {
		settings: d.settings, follows: d.follows, monitor: d.monitor, qualities: d.qualities,
		log: d.log, lsmFile: d.lsm_file, version: d.version, logoFiles: d.logo_files || null,
		holodex: d.holodex || {},
		wiki: d.wiki || {},
		xSignedIn: !!d.x_signed_in, fresh: !!d.fresh_install,
		updates: d.updates || { items: [], count: 0, popup: false },
		account: d.account, signedIn: d.signed_in, cookiesVia: d.cookies_via || "", progress: d.progress || {}, mpv: d.mpv,
		tags: d.tags || { channels: {}, videos: {} },
	});
	d.sessions.forEach(s => S.sessions[s.id] = s);
	S.draft = deepCopy(S.settings);
	go(S.settings.homepage || "myday", {}, false);
	if (!S.follows.length && S.lsmFile) go("settings", { tab: "channels" }, false);
	runHooks("boot");
}
// started from frontend.js once its pages/actions are registered

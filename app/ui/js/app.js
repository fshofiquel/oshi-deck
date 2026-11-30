/* Streamlink YouTube GUI - front end.
 * Pages/components mirror Streamlink Twitch GUI's routes and templates:
 *   user.followedStreams / user.followedChannels / search / watching / settings.* / about
 *   stream-item, channel-item, stream-presentation, modal-streaming, search-bar, quick-bar, settings-row
 */
"use strict";

const $ = (sel, root = document) => root.querySelector(sel);
const $$ = (sel, root = document) => Array.from(root.querySelectorAll(sel));
const api = () => window.pywebview.api;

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

/* ------------------------------------------------------------------ helpers */
function esc(s) {
	return String(s == null ? "" : s).replace(/[&<>"']/g, c => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
}
function fmtViewers(n) {
	if (n == null) return "?";
	if (n >= 1e6) return (n / 1e6).toFixed(n >= 1e7 ? 0 : 1).replace(/\.0$/, "") + "m";
	if (n >= 1e4) return Math.round(n / 1e3) + "k";
	if (n >= 1e3) return (n / 1e3).toFixed(1).replace(/\.0$/, "") + "k";
	return String(n);
}
function hoursFromNow(ts) {               // Twitch GUI's hours-from-now helper: "8h50m"
	if (!ts) return "?";
	const m = Math.max(0, Math.floor((Date.now() / 1000 - ts) / 60));
	const h = Math.floor(m / 60);
	return h ? `${h}h${String(m % 60).padStart(2, "0")}m` : `${m}m`;
}
function timeUntil(ts) {
	if (!ts) return "";
	const d = Math.round((ts - Date.now() / 1000) / 60);
	if (d <= 0) return "starting soon";
	if (d >= 48 * 60) return `in ${Math.round(d / 1440)}d`;
	const h = Math.floor(d / 60), m = d % 60;
	return "in " + (h ? `${h}h${String(m).padStart(2, "0")}m` : `${m}m`);
}
function fmtDate(ts, withDate = true) {
	if (!ts) return "";
	const d = new Date(ts * 1000), now = new Date();
	const time = d.toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" });
	if (!withDate) return time;
	const tomorrow = new Date(now); tomorrow.setDate(now.getDate() + 1);
	if (d.toDateString() === now.toDateString()) return "Today " + time;
	if (d.toDateString() === tomorrow.toDateString()) return "Tomorrow " + time;
	return d.toLocaleDateString([], { weekday: "short", month: "short", day: "numeric" }) + " " + time;
}
function fmtTime(sec) {
	if (sec == null || isNaN(sec)) return "--:--";
	sec = Math.floor(sec);
	const h = Math.floor(sec / 3600), m = Math.floor(sec % 3600 / 60), s = sec % 60;
	return (h ? `${h}:${String(m).padStart(2, "0")}` : `${m}`) + `:${String(s).padStart(2, "0")}`;
}
function fmtFullDate(ts) {
	return ts ? new Date(ts * 1000).toLocaleDateString([], { weekday: "long", year: "numeric", month: "long", day: "numeric" }) : "";
}
function providerIcon(p) { return p === "twitch" ? "fa-twitch" : p === "event" ? "fa-calendar-check-o" : p === "web" ? "fa-external-link" : !p || p === "youtube" ? "fa-youtube-play" : "fa-television"; }
const PROVIDER_NAMES = { youtube: "YouTube", twitch: "Twitch", event: "Event", twitcasting: "TwitCasting", niconico: "niconico",
	bilibili: "bilibili", x: "X Spaces", web: "Elsewhere (opens in the browser)", kick: "Kick", soop: "SOOP", openrec: "OPENREC", showroom: "SHOWROOM" };
function providerName(p) { return PROVIDER_NAMES[p] || "YouTube"; }
function channelUrl(provider, id, handle) {
	if (provider === "twitch") return `https://www.twitch.tv/${handle || id}`;
	if (provider && provider !== "youtube") {          // Kick, TwitCasting, bilibili...: the follow's own account URL
		const f = S.follows.find(x => x.provider === provider && x.id === id);
		return (f && f.url) || "";
	}
	return `https://www.youtube.com/channel/${id}`;
}
function toast(text) {
	const el = document.createElement("div");
	el.className = "app-toast";
	el.textContent = text;
	document.body.appendChild(el);
	setTimeout(() => el.remove(), 1800);
}
function lsGet(k, d) { try { const v = localStorage.getItem(k); return v ? JSON.parse(v) : d; } catch (e) { return d; } }
function lsSet(k, v) { try { localStorage.setItem(k, JSON.stringify(v)); } catch (e) { /* ignore */ } }
function deepCopy(o) { return JSON.parse(JSON.stringify(o)); }
function followKey(f) { return `${f.provider}:${f.id}`; }
function isWatchingKey(key) {
	return Object.values(S.sessions).some(s => s.stream.key === key && ["preparing", "choosing", "launching", "watching"].includes(s.state));
}
function qualityLabel(id) {
	const legacy = { source: "best", high: "720p60", medium: "480p", low: "360p" };
	id = legacy[id] || id;
	const preset = (S.qualities || []).find(q => q.id === id);
	if (preset) return preset.label;
	if (/^2160p/.test(id || "")) return `4K (${id})`;
	if (/^audio/.test(id || "")) return "Audio only";
	return id || "Best";
}
function pickDefaultQuality(names, pref) {
	// names sorted best first; the default preset, or the closest lower quality
	if (!names.length) return pref;
	const legacy = { source: "best", high: "720p", medium: "480p", low: "360p" };
	pref = legacy[pref] || pref || "best";
	if (names.includes(pref)) return pref;
	if (pref === "best") return names[0];
	if (pref === "worst") return names[names.length - 1];
	if (pref === "audio") return names.find(n => /^audio/.test(n)) || names[names.length - 1];
	// "1080p" means 1080p at 30fps, "1080p60" allows 60fps (streamHeight: height*1000 + fps)
	const cap = streamHeight(pref) > 0 ? streamHeight(pref) : 99999999;
	const video = names.filter(n => streamHeight(n) > 0);
	return video.find(n => streamHeight(n) <= cap) || video[video.length - 1] || names[0];
}
function streamHeight(name) {
	const m = /^(\d+)p(\d+)?/.exec(name || "");
	return m ? +m[1] * 1000 + (+m[2] || 30) : (name === "audio_only" ? 0 : -1);
}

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
	"watching": renderWatching,
	"settings": renderSettingsAll,
	"about": renderAbout,
	"log": renderLog,
};

function go(name, params = {}, push = true) {
	if (!ROUTES[name]) name = "user.followedStreams";
	if (push) {
		S.back.push(S.route);
		S.fwd = [];
	}
	if (name === "settings" && S.route.name !== "settings") S.draft = deepCopy(S.settings);
	S.route = { name, params };
	render(true);
}
function goBack() { if (S.back.length) { S.fwd.push(S.route); S.route = S.back.pop(); render(true); } }
function goForward() { if (S.fwd.length) { S.back.push(S.route); S.route = S.fwd.pop(); render(true); } }

function render(routeChanged = false) {
	const main = $("#content");
	const scroll = main.scrollTop;
	// keep focus/caret in inputs alive when re-rendering live data
	if (!routeChanged && main.contains(document.activeElement) && document.activeElement.tagName === "INPUT") {
		updateChrome();
		return;
	}
	main.innerHTML = ROUTES[S.route.name](S.route.params) || "";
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
	$$("#main-menu a").forEach(a => a.classList.toggle("active", a.dataset.route === S.route.name));
	const live = S.monitor.streams.filter(s => s.status === "live").length;
	const up = S.monitor.streams.filter(s => s.status === "upcoming").length;
	$("#count-live").textContent = live ? live : "";
	$("#count-upcoming").textContent = up ? up : "";
	$("#count-channels").textContent = S.follows.length ? S.follows.length : "";
	const active = Object.values(S.sessions).filter(s => ["preparing", "choosing", "launching", "watching"].includes(s.state)).length;
	$("#btn-watching").classList.toggle("btn-hidden", !Object.keys(S.sessions).length);
	$("#watching-count").textContent = active || Object.keys(S.sessions).length;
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
	document.body.classList.toggle("show-info", S.settings.show_info === "always");
	if (typeof applyCardSize === "function") applyCardSize();
	document.body.classList.toggle("show-provider", true);
	document.body.className = document.body.className.replace(/accent-\w+/, "accent-" + (S.settings.accent || "purple"));
	document.body.classList.toggle("theme-black", (S.settings.theme || "black") === "black");
	document.body.classList.toggle("theme-grey", S.settings.theme === "grey");
	$("#search-input").placeholder = "Search";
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

/* ---------------------------------------------------------- shared pieces */
function quickBar(inner) {
	// always-visible page toolbar (Twitch GUI hides these behind a "..." button - too many clicks)
	return `<div class="page-toolbar">${inner}</div>`;
}
function providerFilterButtons() {
	const b = (id, icon, title) => `<button type="button" class="btn btn-default ${S.filter === id ? "active" : ""}"
		data-action="set-filter" data-value="${id}" title="${title}"><i class="fa ${icon}"></i></button>`;
	return `<div class="multibtn">${b("all", "fa-th", "All providers")}${b("youtube", "fa-youtube-play", "YouTube only")}${b("twitch", "fa-twitch", "Twitch only")}</div><span class="toolbar-gap"></span>`;
}
function filtered(list) { return S.filter === "all" ? list : list.filter(x => x.provider === S.filter); }
// Activity panel (Followed pages): what the app is doing right now - the channel check, step by
// step, and the Holodex tag lookups - with an overall bar. Updated in place from live events.
const STEP_INFO = {
	twitch: () => "Asks Twitch which of your Twitch channels are live - one request for all of them.",
	feeds: () => "Reads each YouTube channel's RSS feed for new videos and scheduled streams (every 5 minutes).",
	tabs: () => "Every 2 hours: opens each channel's Live tab, for 24/7 streams and streams scheduled long ago that the feed doesn't list.",
	status: m => m.mode === "api"
		? "Asks the YouTube Data API (your key) whether each found video is live, upcoming or finished - 50 videos per request."
		: "Asks YouTube whether each found video is live, upcoming or finished - one request per video (an API key makes this much faster).",
	viewers: () => "Gets the viewer count of each live stream (needed only without an API key).",
};
function activityOpen() {
	if (S.activityOpen == null) {
		try { S.activityOpen = localStorage.getItem("activityOpen") !== "0"; } catch (e) { S.activityOpen = true; }
	}
	return S.activityOpen;
}
function stepIcon(state) {
	if (state === "done") return `<i class="fa fa-check act-done"></i>`;
	if (state === "active") return `<span class="spinner"></span>`;
	return `<i class="fa fa-circle-o act-wait"></i>`;
}
function holodexRow(h) {
	if (!h || !h.enabled) return `<li><i class="fa fa-minus act-wait"></i><div><b>Holodex tags</b><span class="act-count">off</span>
		<p>No Holodex API key (Settings &rsaquo; Accounts &amp; keys), so no tags are looked up.</p></div></li>`;
	const fmtT = t => t ? new Date(t * 1000).toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" }) : "";
	const lines = [];
	if (h.busy) lines.push(`Looking up which of your YouTube channels Holodex tracks (org / group) - one every ${h.spacing} s to go easy on Holodex, live channels first. Done once, then once a month.`);
	else lines.push(`All ${h.total} channels looked up: ${h.tracked} are on Holodex and get tags, the rest have none. Checked again once a month.`);
	if (h.action) lines.push(`Now: ${esc(h.action)}`);
	lines.push(h.last_topics ? `Stream topics (e.g. Minecraft, Talk): last fetched ${fmtT(h.last_topics)}, next around ${fmtT(h.next_topics)} if new live streams need one.`
		: "Stream topics (e.g. Minecraft, Talk) are fetched once channels are known and live.");
	if (h.error) lines.push(`<span class="act-err">${esc(h.error)}</span>`);
	return `<li>${stepIcon(h.busy || h.action ? "active" : "done")}<div><b>Holodex tags</b><span class="act-count">${h.looked_up}/${h.total} channels &middot; ${h.tracked} tagged</span>
		${lines.map(l => `<p>${l}</p>`).join("")}</div></li>`;
}
function activityPanel() {
	const m = S.monitor, h = S.holodex || {};
	const wa = S.wikiActivity, wikiBusy = !!(wa && S.settings.org_frames !== false && (wa.busy || wa.action));
	const tagsBusy = !!(h.enabled && (h.busy || h.action)) || wikiBusy;
	if (!m.checking && !tagsBusy) {
		return m.error ? `<div class="status-line" id="activity"><i class="fa fa-exclamation-triangle"></i> ${esc(m.error)}</div>` : `<div id="activity"></div>`;
	}
	let pct, title, sub;
	const steps = m.checking ? (m.steps || []) : [];
	if (m.checking) {
		pct = Math.max(m.percent || 0, S.checkPct || 0);      // never let the bar go back mid-check
		S.checkPct = pct;
		const i = steps.findIndex(x => x.state === "active"), cur = steps[i];
		title = "Checking followed channels";
		sub = cur ? `Step ${i + 1} of ${steps.length}: ${esc(cur.label)}${cur.total ? ` &middot; ${cur.done}/${cur.total}` : ""}` : "Starting...";
	} else {
		const hBusy = h.enabled && (h.busy || h.action);
		const done = (hBusy ? h.looked_up : 0) + (wikiBusy ? wa.done : 0), total = (hBusy ? h.total : 0) + (wikiBusy ? wa.total : 0);
		pct = total ? Math.floor(100 * done / total) : 0;
		title = hBusy ? "Loading Holodex tags" + (wikiBusy ? " and oshi marks" : "") : "Loading oshi marks";
		sub = esc((hBusy && h.action) || (wikiBusy && wa.action) || `${done}/${total} channels`);
	}
	const open = activityOpen();
	const last = m.last_check ? ` &middot; last full check ${fmtDate(m.last_check, false)}` : "";
	const details = open ? `<ul class="act-steps">
		${steps.map(x => `<li class="act-${x.state}">${stepIcon(x.state)}<div><b>${esc(x.label)}</b>${x.total ? `<span class="act-count">${x.done}/${x.total}</span>` : ""}
			<p>${STEP_INFO[x.id] ? STEP_INFO[x.id](m) : ""}</p></div></li>`).join("")}
		${holodexRow(h)}
		</ul>` : "";
	return `<div class="check-progress" id="activity">
		<div class="cp-head"><span class="spinner"></span><b>${title}</b><span class="cp-step">${sub}</span><span class="cp-pct">${pct}%</span>
			<button type="button" class="btn btn-default small cp-toggle" data-action="activity-toggle" title="${open ? "Hide" : "Show"} what the app is doing">${open ? "Hide details" : "Details"} <i class="fa fa-chevron-${open ? "up" : "down"}"></i></button></div>
		<div class="cp-bar"><div style="width:${pct}%"></div></div>${details}</div>`;
}
function checkingLine() { return activityPanel(); }
function refreshActivity() {
	const el = document.getElementById("activity");
	if (el) el.outerHTML = activityPanel();
}
function headlineTotals(n) { return `<div class="total">(${n})</div>`; }

function streamItem(s) {
	S.itemIndex[s.key] = s;
	const opened = isWatchingKey(s.key);
	const live = s.status === "live";
	const video = s.status === "video";
	const thumb = s.thumbnail ? s.thumbnail + (live ? (s.thumbnail.includes("?") ? "&" : "?") + "t=" + (S.monitor.last_check || 0) : "") : "";
	const external = s.provider === "twitch" && S.settings.twitch_click !== "streamlink";
	let left, right;
	if (live) {
		left = s.started_at
			? `<span title="Online since ${esc(fmtDate(s.started_at))}"><i class="fa fa-clock-o"></i> ${hoursFromNow(s.started_at)}</span>`
			: `<span><i class="fa fa-circle live-dot"></i> Live</span>`;
		right = `<span title="Current viewers: ${s.viewers == null ? "?" : s.viewers}">${fmtViewers(s.viewers)} <i class="fa fa-users"></i></span>`;
	} else if (video) {
		left = `<span title="${esc(s.published_text || "")}"><i class="fa fa-calendar-o"></i> ${esc(s.published_text || s.duration_text || "")}</span>`;
		right = `<span title="${esc(s.views_text || "")}">${esc((s.views_text || "").replace(/ views?$/, ""))} ${s.views_text ? `<i class="fa fa-eye"></i>` : ""}</span>`;
	} else {
		left = s.scheduled_at
			? `<span title="${esc(fmtFullDate(s.scheduled_at))}"><i class="fa fa-calendar"></i> ${esc(fmtDate(s.scheduled_at))}</span>`
			: `<span title="${esc(s.published_text || "")}"><i class="fa fa-calendar"></i> ${esc((s.published_text || "Upcoming").replace("Scheduled for ", ""))}</span>`;
		right = `<span title="Scheduled">${esc(timeUntil(s.scheduled_at))} <i class="fa fa-hourglass-half"></i></span>`;
	}
	const pct = s.video_id != null ? (S.progress[s.video_id] != null ? S.progress[s.video_id] : s.progress) : null;
	return `<li class="stream-item ${video ? "video-item" : ""}" data-key="${esc(s.key)}" data-context="stream">
		<header>
			<i class="fa ${providerIcon(s.provider)} provider" title="${providerName(s.provider)}"></i>
			<span><a data-action="open-channel" title="${esc(s.channel)}">${esc(s.channel || s.handle || "")}</a></span>
			<span class="spacer">${s.members_only ? `<i class="fa fa-star members" title="Members only"></i>` : ""}</span>
		</header>
		<section class="preview ${s.provider} ${opened ? "opened" : ""} ${external ? "external" : ""}" data-action="launch">
			${thumb ? `<img class="previewImage" src="${esc(thumb)}" data-fallback="preview" loading="lazy">` : `<div class="previewError"></div>`}
			${video && s.duration_text ? `<span class="duration-badge">${esc(s.duration_text)}</span>` : ""}
			${s.premiere ? `<span class="premiere-badge"><i class="fa fa-film"></i> Premiere</span>` : ""}
			${pct ? `<div class="watch-progress"><div style="width:${Math.min(100, pct)}%"></div></div>` : ""}
			<footer>
				<div class="bottom">${esc(s.game ? s.game + " - " + s.title : s.title)}</div>
				<div class="details"><div>
					<div class="stats">${left}${right}</div>
					<div class="status">${esc(s.title)}</div>
				</div></div>
			</footer>
			<div class="btn-expand" data-action="expand" title="Show stream details"><i class="fa fa-chevron-up"></i></div>
		</section>
		<footer>${left}${right}</footer>
	</li>`;
}

function channelItem(c, opts = {}) {
	const key = followKey(c);
	const st = opts.status || S.monitor.channel_status[key] || "unknown";
	const live = S.monitor.streams.find(s => s.channel_key === key && s.status === "live");
	const up = S.monitor.streams.filter(s => s.channel_key === key && s.status === "upcoming")
		.sort((a, b) => (a.scheduled_at || 0) - (b.scheduled_at || 0))[0];
	let stats;
	if (live) {
		stats = `<div class="stats online"><span><i class="fa fa-circle live-dot"></i> Live</span>
			<span title="Online since ${esc(fmtDate(live.started_at))}"><i class="fa fa-clock-o"></i> ${hoursFromNow(live.started_at)}</span>
			<span title="Current viewers"><i class="fa fa-users"></i> ${fmtViewers(live.viewers)}</span></div>`;
	} else if (up) {
		stats = `<div class="stats upcoming"><i class="fa fa-calendar"></i> Scheduled ${esc(fmtDate(up.scheduled_at))} (${esc(timeUntil(up.scheduled_at))})</div>`;
	} else if (opts.followers != null) {
		stats = `<div class="stats"><i class="fa fa-users"></i> ${fmtViewers(opts.followers)} subscribers</div>`;
	} else if (st === "gone") {
		stats = `<div class="stats offline"><i class="fa fa-ban"></i> channel no longer exists</div>`;
	} else if (st === "unknown" || st === "error") {
		stats = `<div class="stats offline"><i class="fa fa-question"></i> ${st === "error" ? "check failed" : "not checked yet"}</div>`;
	} else {
		stats = `<div class="stats offline"><i class="fa fa-bed"></i> is offline right now</div>`;
	}
	const status = (live && live.title) || (up && up.title) || opts.description || "";
	const following = S.follows.some(f => f.provider === c.provider && f.id === c.id);
	return `<li class="channel-item" data-provider="${esc(c.provider)}" data-id="${esc(c.id)}" data-handle="${esc(c.handle || "")}"
			data-name="${esc(c.name)}" data-avatar="${esc(c.avatar || "")}" data-context="channel">
		<div class="logo" data-action="channel-logo" title="${esc(c.name)}">
			${c.avatar ? `<img src="${esc(c.avatar)}" data-fallback="logo" data-icon="${providerIcon(c.provider)}" loading="lazy">`
		: `<div class="previewError"><i class="fa ${providerIcon(c.provider)}"></i></div>`}
			${live ? `<div class="live-ring"></div>` : ""}
		</div>
		<div class="text">
			<header><i class="fa ${providerIcon(c.provider)} provider"></i><span><a data-action="open-channel">${esc(c.name || c.handle || c.id)}</a></span></header>
			${stats}
			${c.added && !opts.search ? `<div class="followed-since" title="Followed since"><i class="fa fa-fw fa-calendar"></i> ${esc(fmtFullDate(c.added))}</div>` : ""}
			${c.handle && opts.search ? `<div class="followed-since">${esc(c.handle)}</div>` : ""}
			${status ? `<div class="status" title="${esc(status)}">${esc(status)}</div>` : `<div class="status status-missing">${c.provider === "youtube" ? esc(c.handle || "No channel description") : "No channel description"}</div>`}
			${opts.search ? `<div class="actions">${following
				? `<button type="button" class="btn btn-danger icon-and-text small" data-action="unfollow"><i class="fa fa-heart"></i>Unfollow</button>`
				: `<button type="button" class="btn btn-success icon-and-text small" data-action="follow"><i class="fa fa-heart-o"></i>Follow</button>`}</div>` : ""}
		</div>
	</li>`;
}

// orgs.js pins karaoke streams to the top
function pinStreams(list) { return list; }
function sortStreams(list) {
	const by = S.settings.sort || "viewers";
	return pinStreams(list.slice().sort((a, b) => {
		if (by === "name") return (a.channel || "").localeCompare(b.channel || "");
		if (by === "uptime") return (a.started_at || 0) - (b.started_at || 0);
		return (b.viewers || 0) - (a.viewers || 0);
	}));
}

/* ------------------------------------------------------------------- pages */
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
	return `<header><h2>Followed Streams</h2>${headlineTotals(live.length)}
		${quickBar(collabButton() + providerFilterButtons() + sortBtn + cardSizeButtons() + `<button type="button" class="btn btn-default" data-action="refresh" title="Refresh"><i class="fa fa-refresh"></i></button>`)}</header>
		${checkingLine()}${body}`;
}

function renderFollowedUpcoming() {
	const up = pinStreams(filtered(S.monitor.streams.filter(s => s.status === "upcoming"))
		.sort((a, b) => (a.scheduled_at || 0) - (b.scheduled_at || 0)));
	const hours = S.settings.upcoming_hours || 24;
	const body = up.length ? `<ul class="content-list streams">${up.map(streamItem).join("")}</ul>`
		: (!S.monitor.last_check ? `<div class="loading-big"><span class="spinner"></span></div>`
			: `<p>None of your followed channels has a stream scheduled within the next ${hours} hours.</p>`);
	return `<header><h2>Upcoming Streams</h2>${headlineTotals(up.length)}
		${quickBar(providerFilterButtons() + cardSizeButtons() + `<button type="button" class="btn btn-default" data-action="refresh" title="Refresh"><i class="fa fa-refresh"></i></button>`)}</header>
		${checkingLine()}${body}`;
}

function renderFollowedChannels() {
	const rank = c => {
		// a talent with several channels (js/talentlink.js): live / upcoming on any of them counts
		const ks = [followKey(c), ...((c._linked || []).map(followKey))];
		if (S.monitor.streams.some(s => ks.includes(s.channel_key) && s.status === "live")) return 0;
		if (S.monitor.streams.some(s => ks.includes(s.channel_key) && s.status === "upcoming")) return 1;
		return 2;
	};
	let list = filtered(S.follows);
	if (typeof mergeTalents === "function") list = mergeTalents(list);     // one entry per talent
	if (S.channelSort === "added") list = list.slice().sort((a, b) => (b.added || 0) - (a.added || 0));
	else if (S.channelSort === "name") list = list.slice().sort((a, b) => (a.name || "").localeCompare(b.name || ""));
	else list = list.slice().sort((a, b) => rank(a) - rank(b) || (a.name || "").localeCompare(b.name || ""));
	const sortTitles = { status: "live first", name: "name", added: "date followed" };
	const sortBtn = `<button type="button" class="btn btn-default" data-action="cycle-channel-sort" title="Sort by: ${sortTitles[S.channelSort]}"><i class="fa fa-sort"></i></button>`;
	const groupBtn = `<button type="button" class="btn ${S.channelGroups ? "btn-primary active" : "btn-default"}" data-action="toggle-channel-groups" title="${S.channelGroups ? "Grouped by company and generation - click for one list" : "Group by company and generation"}"><i class="fa fa-sitemap"></i></button>`;
	const addBtn = `<button type="button" class="btn btn-default" data-action="goto" data-route="settings" data-tab="channels" title="Add / import channels"><i class="fa fa-plus"></i></button>`;
	return `<header><h2>Talents</h2>${headlineTotals(list.length)}
		${quickBar(providerFilterButtons() + sortBtn + groupBtn + addBtn)}</header>
		${checkingLine()}
		${list.length && S.channelGroups ? groupedChannels(list)
		: list.length ? `<ul class="content-list channels">${list.map(c => channelItem(c)).join("")}</ul>`
		: `<p>The returned list of followed channels is empty.</p>
		<ul class="list-empty"><li><a data-action="goto" data-route="settings" data-tab="channels"><i class="fa fa-caret-right"></i>Import or add channels</a></li></ul>`}`;
}

// Followed Channels by company (Holodex org, else the VTuber wiki's) and group / generation (Holodex,
// in Holodex's order); inside each section the list keeps the order of the sort button
function groupedChannels(list) {
	const orgs = new Map();
	for (const c of list) {
		const key = followKey(c);
		const org = orgOf({ provider: c.provider, channel_id: c.id, channel_key: key }, S.wiki[key] || null) || "";
		const ok = org.toLowerCase();
		if (!orgs.has(ok)) orgs.set(ok, { name: org, groups: new Map(), n: 0 });
		const o = orgs.get(ok);
		if (!ORG_STYLES[o.name] && ORG_STYLES[org]) o.name = org;      // "hololive" (wiki) + "Hololive" (Holodex)
		const g = c.provider === "youtube" ? channelGroup(c.id) : null;
		const gk = g ? g.key : "";
		if (!o.groups.has(gk)) o.groups.set(gk, { g, items: [] });
		o.groups.get(gk).items.push(c);
		o.n++;
	}
	const rank = name => !name ? 2 : /independent/i.test(name) ? 1 : 0;      // companies, independents, the rest
	const byCode = (a, b) => (a < b ? -1 : a > b ? 1 : 0);
	return [...orgs.values()].sort((a, b) => rank(a.name) - rank(b.name) || a.name.localeCompare(b.name)).map(o => {
		const groups = [...o.groups.values()].sort((a, b) => (!a.g) - (!b.g) || (a.g && b.g ? byCode(a.g.sort, b.g.sort) : 0));
		const heads = groups.some(x => x.g);
		return `<section class="org-section"><h3 class="org-head">${esc(o.name || "Other channels")} <small>${o.n}</small></h3>
			${groups.map(x => `${heads ? `<h4 class="group-head" ${x.g && x.g.label !== x.g.value ? `title="Holodex: ${esc(x.g.value)}"` : ""}>${esc(x.g ? x.g.label : "No group")} <small>${x.items.length}</small></h4>` : ""}
			<ul class="content-list channels">${x.items.map(c => channelItem(c)).join("")}</ul>`).join("")}</section>`;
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

function renderWatching() {
	const list = Object.values(S.sessions).sort((a, b) => b.started - a.started);
	if (!list.length) {
		return `<h2>All streams have been closed</h2>
		<p>What to do next?</p>
		<ul class="list-empty">
			<li><a data-action="goto" data-route="user.followedStreams"><i class="fa fa-caret-right"></i>Watch your followed streams</a></li>
			<li><a data-action="focus-search"><i class="fa fa-caret-right"></i>Search YouTube for live streams</a></li>
		</ul>`;
	}
	return `<h2>You're watching</h2><ul class="watching-list">${list.map(sessionPresentation).join("")}</ul>`;
}

function sessionPresentation(sess) {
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
		<dt>Application</dt><dd>Streamlink YouTube GUI v${esc(S.version)} <button type="button" class="btn btn-default small icon-and-text" data-action="app-restart" style="margin-left:.8em"><i class="fa fa-repeat"></i>Restart app</button></dd>
		<dt>Based on</dt><dd><a data-action="open-url" data-url="https://github.com/streamlink/streamlink-twitch-gui">Streamlink Twitch GUI</a> (layout, theme and behaviour)</dd>
		<dt>Playback</dt><dd><a data-action="open-url" data-url="https://streamlink.github.io/">Streamlink</a>${componentVersion("streamlink")} + ${esc(playerName())}${componentVersion("mpv")}</dd>
		<dt>Monitoring</dt><dd>YouTube via <a data-action="open-url" data-url="https://github.com/yt-dlp/yt-dlp">yt-dlp</a>, Twitch via Twitch's public GQL API</dd>
		<dt>Followed channels</dt><dd>${S.follows.filter(f => f.provider === "youtube").length} YouTube, ${S.follows.filter(f => f.provider === "twitch").length} Twitch</dd>
		<dt>Last check</dt><dd>${S.monitor.last_check ? esc(fmtDate(S.monitor.last_check)) : "never"}</dd>
	</dl>
	<section class="changelog" id="changelog">${S.changelogHtml || '<span class="spinner"></span>'}</section></main-about>`;
}
// "What's new": ui/CHANGELOG.md, rendered (headings + bullet lists only)
async function loadChangelog() {
	if (S.changelogHtml) return;
	try {
		const md = await (await fetch("CHANGELOG.md?v=" + encodeURIComponent(S.version || ""))).text();
		let html = "", inList = false;
		for (const raw of md.split(/\r?\n/)) {
			const line = raw.trimEnd();
			const close = () => { if (inList) { html += "</ul>"; inList = false; } };
			if (/^# /.test(line)) continue;
			if (/^## /.test(line)) { close(); html += `<h3>${esc(line.slice(3))}</h3>`; }
			else if (/^### /.test(line)) { close(); html += `<h4>${esc(line.slice(4))}</h4>`; }
			else if (/^- /.test(line)) { if (!inList) { html += "<ul>"; inList = true; } html += `<li>${esc(line.slice(2))}</li>`; }
			else if (line.trim()) { close(); html += `<p class="hint">${esc(line)}</p>`; }
			else close();
		}
		if (inList) html += "</ul>";
		S.changelogHtml = `<h2>What's new</h2>${html}`;
	} catch (e) {
		S.changelogHtml = "";
	}
	const el = document.getElementById("changelog");
	if (el) el.innerHTML = S.changelogHtml;
}

function renderLog() {
	const lines = S.log.slice(-800).reverse();
	return `<header><h2>Log</h2>${quickBar(`<button type="button" class="btn btn-default" data-action="copy-log" title="Copy log"><i class="fa fa-clipboard"></i></button>`)}</header>
	<ul class="log-list" data-selectable>${lines.map(l => `<li class="${esc(l.level)}"><span class="t">${esc(new Date(l.t * 1000).toLocaleTimeString())}</span><span class="src">${esc(l.source)}</span>${esc(l.line)}</li>`).join("")}</ul>`;
}

/* ---------------------------------------------------------------- settings */
const SETTINGS_TABS = [
	["main", "Main"], ["gui", "Gui"], ["streaming", "Streaming"], ["player", "Player"], ["streams", "Streams"],
	["chat", "Chat"], ["notifications", "Notifications"], ["channels", "Channels"], ["about", "About"],
];

function row(icon, title, descr, control, extra = "") {
	return `<section class="settings-row"><div><p><i class="fa ${icon}"></i>${title}</p><p>${descr}</p>${extra}</div><div>${control}</div></section>`;
}
function chk(key, label, descr = "") {
	const on = !!S.draft[key];
	return `<div class="check-box ${on ? "checked" : ""}" data-action="toggle-setting" data-key="${key}"><i></i><div><div>${label}</div>${descr ? `<div>${descr}</div>` : ""}</div></div>`;
}
function radios(key, items) {
	return `<div class="radio-buttons">${items.map(([v, label, descr]) => `<div class="radio-item ${String(S.draft[key]) === String(v) ? "checked" : ""}"
		data-action="radio-setting" data-key="${key}" data-value="${v}"><i></i><div><div>${label}</div>${descr ? `<div>${descr}</div>` : ""}</div></div>`).join("")}</div>`;
}
function dropdown(key, items) {
	// the list can still be empty (e.g. qualities not loaded yet): show the current value, don't throw
	const cur = items.find(([v]) => String(v) === String(S.draft[key])) || items[0] || [S.draft[key], S.draft[key] == null ? "" : String(S.draft[key])];
	return `<div class="drop-down" data-key="${key}"><div class="selection" data-action="dropdown-toggle">${esc(cur[1])}</div>
		<ul>${items.map(([v, l]) => `<li class="${String(v) === String(S.draft[key]) ? "selected" : ""}" data-action="dropdown-setting" data-key="${key}" data-value="${esc(v)}">${esc(l)}</li>`).join("")}</ul></div>`;
}
function textInput(key, placeholder = "", browse = "") {
	return `<div class="input-group"><input type="text" data-setting="${key}" value="${esc(S.draft[key] || "")}" placeholder="${esc(placeholder)}">
		${browse ? `<button type="button" class="btn btn-default" data-action="browse" data-key="${key}" data-kind="${browse}" title="Browse"><i class="fa fa-folder-open"></i></button>` : ""}</div>`;
}
function numInput(key, min, max) {
	return `<input type="number" data-setting="${key}" data-num="1" min="${min}" max="${max}" value="${esc(S.draft[key])}">`;
}

function renderSettings(p) {
	const tab = p.tab || "main";
	const d = S.draft || (S.draft = deepCopy(S.settings));
	let body = "";
	if (tab === "main") {
		body = `<fieldset><legend>YouTube monitoring</legend>
			${row("fa-key", "YouTube API key", `Optional, recommended. With your own free <b>YouTube Data API v3</b> key the live checks use YouTube's official API, the same way Livestream Monitor does (about 5,000 of the free 10,000 daily units at a 2 minute interval). It also detects members-only streams reliably. Without a key a light check is used. The key is not linked to your YouTube account. <a data-action="open-url" data-url="https://console.cloud.google.com/apis/library/youtube.googleapis.com">Get a key</a>`,
			`<div class="input-group"><input type="password" data-setting="youtube_api_key" value="${esc(S.draft.youtube_api_key || "")}" placeholder="AIza... (leave empty for the light check)">
			<button type="button" class="btn btn-default" data-action="toggle-secret" title="Show / hide"><i class="fa fa-eye"></i></button><button type="button" class="btn btn-default" data-action="test-api-key" title="Test key"><i class="fa fa-check"></i></button></div><div class="result" id="api-key-result"></div>`)}
		</fieldset>
		<fieldset><legend>Theme</legend>
			${row("fa-adjust", "Background", "Pitch black (great on OLED screens) or the classic grey.",
			radios("theme", [["black", "Pitch black"], ["grey", "Grey", "The look before 1.27"]]))}
			${row("fa-paint-brush", "Accent color", "The highlight color of the interface.",
			radios("accent", [["purple", "Twitch purple", "Same as Streamlink Twitch GUI"], ["red", "YouTube red"]]))}
		</fieldset>
		<fieldset><legend>Homepage</legend>
			${row("fa-home", "Homepage", "The page shown when the application starts.",
			dropdown("homepage", [["myday", "My day"], ["user.followedStreams", "Followed streams"], ["user.followedUpcoming", "Upcoming streams"], ["user.followedChannels", "Followed channels"], ["watching", "Watching"]]))}
		</fieldset>`;
	} else if (tab === "gui") {
		body = `<fieldset><legend>Integration</legend>
			${row("fa-window-minimize", "Minimize / close", "Where the application goes when the window gets closed.",
			chk("close_to_tray", "Close to tray", "Keeps checking for live streams and notifying you in the background") +
			chk("start_minimized", "Start minimized to tray"))}
			${row("fa-power-off", "Windows startup", "Starts the app when you sign in to Windows, minimized to the tray, so it can notify you right away. Listed in Task Manager under Startup apps.",
			chk("run_at_startup", "Start with Windows (minimized to the tray)"))}
		</fieldset>`;
	} else if (tab === "streaming") {
		body = `<fieldset><legend>Streaming provider</legend>
			${row("fa-terminal", "Streamlink", "Path to the Streamlink executable. Streamlink also reads its own config file, so your player, cache and title settings there still apply.",
			textInput("streamlink_path", "streamlink.exe", "exe") + `<div><button type="button" class="btn btn-default icon-and-text small" data-action="test-streamlink"><i class="fa fa-check"></i>Validate</button><div class="result" id="streamlink-result"></div></div>`)}
		</fieldset>
		<fieldset><legend>Updates</legend>
			${row("fa-refresh", "Components", "The programs the app relies on. YouTube and Twitch change things now and then, and an older yt-dlp or Streamlink then stops working. Checks GitHub only when you click. yt-dlp, deno, mpv and the two chat extensions can be updated from here (with a backup / their own updater); Streamlink opens its release page.",
			`<div class="updates-list">${UPDATE_COMPONENTS.map(([id, label]) => `<div class="update-row"><b>${label}</b><span class="result" id="upd-${id}"></span><button type="button" class="btn btn-default small" data-action="component-check" data-name="${id}">Check</button></div>`).join("")}
			<button type="button" class="btn btn-primary icon-and-text small" data-action="component-check-all"><i class="fa fa-search"></i>Check all</button></div>`)}
		</fieldset>
		<fieldset><legend>X (Spaces)</legend>
			${row("fa-twitter", "X sign-in", "X Spaces (from Holodex: a talent hosting a Space) are played through yt-dlp, which needs a signed-in X session. Sign in once in an app window; only the x.com cookies are exported, to <code>data/x-cookies.txt</code>, and only used for Spaces.",
			`<div>${S.xSignedIn ? `<span class="result ok" style="margin-right:.6em">Signed in</span><button type="button" class="btn btn-default icon-and-text small" data-action="x-logout"><i class="fa fa-sign-out"></i>Remove X sign-in</button>`
				: `<button type="button" class="btn btn-primary icon-and-text small" data-action="x-login"><i class="fa fa-sign-in"></i>Sign in to X</button>`}</div>`)}
		</fieldset>
		<fieldset><legend>YouTube (members-only streams)</legend>
			${row("fa-key", "yt-dlp handover", "Like your <code>the yt-dlp handover</code>: yt-dlp opens the video with your cookies, then hands the direct HLS stream URL to Streamlink. Needed for members-only streams. Turn off to let Streamlink's YouTube plugin open the URL itself.",
			chk("ytdlp_handover", "Get YouTube streams through yt-dlp + cookies") + chk("mark_watched", "Mark videos as watched", "--mark-watched (your yt-dlp.conf also sets this)"))}
			${row("fa-terminal", "yt-dlp", "Path to <code>yt-dlp.exe</code>. It runs from its own folder, so the <code>yt-dlp.conf</code> next to it is used.",
			textInput("ytdlp_path", "yt-dlp.exe", "exe"))}
			${row("fa-file-text-o", "cookies.txt", "Exported from a browser where you're signed in to YouTube. A throwaway copy is given to yt-dlp each time, so this file is never modified.",
			textInput("cookies_path", "cookies.txt", "txt") + `<div class="ck-row"><button type="button" class="btn btn-default icon-and-text small" data-action="check-cookies"><i class="fa fa-stethoscope"></i>Check</button><span class="result" id="cookies-result"></span></div>`)}
		</fieldset>
		<fieldset><legend>Stream quality</legend>
			${row("fa-video-camera", "Default quality", "The quality streams and videos start in. If a stream doesn't have it, the next lower quality is used. You can switch to any of the stream's own qualities from the stream dialog.",
			dropdown("quality", S.qualities.map(q => [q.id, q.label])))}
			${row("fa-hand-pointer-o", "Before launching", "Show the stream's real qualities first and only start when you click Launch (or press Enter). The default quality is pre-selected.",
			chk("confirm_quality", "Choose the quality before a stream starts"))}
		</fieldset>
		<fieldset><legend>Advanced</legend>
			${row("fa-sign-in", "Player input", "How Streamlink transports the stream to your player.",
			radios("player_input", [["stdin", "Standard input", "Default"], ["fifo", "Named pipe", "--player-fifo"], ["http", "HTTP", "--player-continuous-http"], ["passthrough", "Passthrough", "--player-passthrough hls"]]))}
			${row("fa-times-circle-o", "Player behaviour", "", chk("player_no_close", "Don't close the player when the stream ends", "--player-no-close"))}
			${row("fa-repeat", "Retry", "<code>--retry-open</code> and <code>--retry-streams</code>",
			`<div>Open attempts ${numInput("retry_open", 1, 99)}</div><div>Stream retries (seconds) ${numInput("retry_streams", 0, 999)}</div>`)}
			${row("fa-cogs", "Advanced parameters", "Enables custom parameters, <code>--hls-live-edge</code> and <code>--stream-segment-threads</code>.",
			chk("advanced", "Enable advanced parameters") +
			`<div>${textInput("custom_params", "e.g. --hls-segment-stream-data")}</div>
			<div>HLS live edge ${numInput("hls_live_edge", 1, 10)} &nbsp; Segment threads ${numInput("stream_segment_threads", 1, 10)}</div>`)}
		</fieldset>`;
	} else if (tab === "about") {
		body = renderAbout();
	} else if (tab === "player") {
		body = `<fieldset><legend>Videos and past streams</legend>
			${row("fa-shield", "Ad blocking", "uBlock Origin Lite blocks ads and trackers in the chat windows. Live streams (Streamlink) and past videos (mpv, via yt-dlp - resumes where you left off) don't get YouTube's ads anyway. Changing this needs an app restart.",
			chk("adblock", "Block ads (uBlock Origin Lite)"))}
			${row("fa-film", "mpv", `Leave empty to use the player from your Streamlink config${S.mpv ? ` (<code>${esc(S.mpv)}</code>)` : ""}.`,
			textInput("mpv_path", "Same as Streamlink's player", "exe"))}
		</fieldset>
		<fieldset><legend>Player</legend>
			${row("fa-play-circle", "Player executable", "Leave empty to use the <b>default</b> player from your Streamlink config file (currently set there).",
			textInput("player_path", "Default (from streamlink config)", "exe"))}
			${row("fa-list", "Player parameters", "Custom player parameters (<code>--player-args</code>). Leave empty to use your Streamlink config. Streamlink variables like <code>{title}</code> and <code>{author}</code> work here.",
			textInput("player_args", "Default (from streamlink config)"))}
		</fieldset>`;
	} else if (tab === "streams") {
		body = `<fieldset><legend>Stream cards</legend>
			${row("fa-th-large", "Card size", "Size of the stream cards. Also adjustable with the zoom buttons in the ⋯ menu on the stream pages.",
			radios("card_size", [["small", "Small"], ["medium", "Medium"], ["large", "Large"], ["xlarge", "Extra large"]]))}
			${row("fa-id-card-o", "Hover card", "Hovering a stream shows a card with the full title, channel, uptime, viewers and description.",
			chk("hover_card", "Show details when hovering a stream"))}
		</fieldset>
		<fieldset><legend>Stream information</legend>
			${row("fa-info-circle", "Stream info", "When to show the stream title on top of the preview images.",
			radios("show_info", [["title", "On mouse-over"], ["always", "Always"]]))}
			${row("fa-sort-amount-desc", "Sort order", "Sort order of the followed streams.",
			radios("sort", [["viewers", "Viewers"], ["uptime", "Uptime"], ["name", "Channel name"]]))}
			${row("fa-calendar", "Upcoming streams", "Show scheduled YouTube streams that start within this many hours. (Many channels keep \"free chat\" rooms scheduled years ahead; those are hidden.)",
			numInput("upcoming_hours", 1, 720) + " hours")}
		</fieldset>
		<fieldset><legend>Twitch</legend>
			${row("fa-twitch", "Twitch streams", "Twitch channels are monitored. Choose what clicking a live Twitch stream does.",
			radios("twitch_click", [["browser", "Open in browser", "Monitor only"], ["streamlink", "Launch with Streamlink"]]))}
		</fieldset>
		<fieldset><legend>Launch dialog</legend>
			${row("fa-window-maximize", "Streaming dialog", "", chk("show_modal", "Show the stream dialog when launching a stream"))}
		</fieldset>`;
	} else if (tab === "chat") {
		body = `<fieldset><legend>Chat</legend>
			${row("fa-comments", "Open chat", "Where the stream chat opens. The chat window uses the app's YouTube sign-in, so you can write in chat when you're signed in.",
			radios("chat_mode", [["window", "In its own window", "Default"], ["browser", "In my web browser"]]))}
			${row("fa-columns", "Dock to the player", "While a stream plays, the chat sits against the left side of the player window and follows it when you move or resize it. It hides while the player is minimized or fullscreen and closes with it. Drag its edge to change the width.",
			chk("chat_docked", "Dock the chat to the left of the player"))}
			${row("fa-thumb-tack", "Chat window", "", chk("chat_on_top", "Keep the chat window on top of other windows", "When not docked"))}
			${row("fa-language", "LiveTL", `<a data-action="open-url" data-url="https://github.com/LiveTL/LiveTL">LiveTL</a> runs inside the chat window: translation filter (Open LiveTL, TL Popout, Embed TLs) and HyperChat, a much lighter replacement for YouTube's chat. Changing this needs an app restart.`,
			chk("chat_livetl", "Use LiveTL in the chat window") + `<div><button type="button" class="btn btn-default icon-and-text small" data-action="livetl-settings"><i class="fa fa-cog"></i>LiveTL settings</button><div class="result" id="livetl-result"></div></div>`)}
			${row("fa-play-circle", "Launching", "", chk("chat_on_launch", "Open chat when launching a stream"))}
		</fieldset>`;
	} else if (tab === "notifications") {
		body = `<fieldset><legend>Notifications</legend>
			${row("fa-bullhorn", "Notifications", "Get a desktop notification when a followed channel goes live.",
			chk("notify", "Enable notifications") + chk("notify_youtube", "YouTube channels") + chk("notify_twitch", "Twitch channels") +
			chk("notify_upcoming", "Notify shortly before scheduled streams start", "\"... is about to go live\" - not when they get scheduled") +
			`<div>${numInput("notify_soon_minutes", 1, 120)} minutes before it starts</div>
			<div>No "is live" notification for streams live longer than ${numInput("notify_max_age_days", 1, 30)} day(s)</div>` +
			chk("notify_dates", "Birthdays and debut anniversaries", "A notification on the day, once per talent (from their profile: official site or VTuber wiki)"))}
			${row("fa-mouse-pointer", "Click action", "What happens when you click a notification.",
			radios("notify_click", [["launch", "Launch stream"], ["browser", "Open in browser"], ["window", "Show the application window"]]))}
			${row("fa-clock-o", "Interval", "Check followed channels every ... minutes. New streams and premieres are discovered through each channel's RSS feed every 5 minutes; live status is checked every interval.",
			numInput("check_interval", 1, 120) + " minutes")}

			${row("fa-flask", "Test", "", `<button type="button" class="btn btn-default icon-and-text small" data-action="test-notification"><i class="fa fa-bell"></i>Test notification</button>`)}
		</fieldset>`;
	} else if (tab === "channels") {
		const yt = S.follows.filter(f => f.provider === "youtube").length;
		const tw = S.follows.length - yt;
		body = `<fieldset><legend>Add channel</legend>
			${row("fa-plus", "Follow a channel", "YouTube: <code>@handle</code>, channel URL, <code>UC…</code> id or a video URL.<br>Twitch: <code>twitch.tv/name</code> or <code>twitch:name</code>.",
			`<div class="input-group"><input type="text" id="add-channel" placeholder="@handle, URL or twitch:name"><button type="button" class="btn btn-success" data-action="add-channel" title="Follow"><i class="fa fa-plus"></i></button></div><div class="result" id="add-result"></div>`)}
		</fieldset>
		<fieldset><legend>Blocked channels</legend>
			${row("fa-ban", "Blocked", "Never shown in your lists or notified - e.g. channels Holodex finds your talents guesting on, or collab partners you don't want to see. Block a channel by right-clicking its stream card.",
			(S.settings.blocked_channels || []).length
				? `<ul class="blocked-list">${S.settings.blocked_channels.map(b => `<li><span>${esc(b.name || b.key)}</span><small>${esc(b.key.split(":")[0])}</small><button type="button" class="btn btn-default small" data-action="unblock-channel" data-key="${esc(b.key)}">Unblock</button></li>`).join("")}</ul>`
				: `<div class="hint">No blocked channels.</div>`)}
		</fieldset>
		<fieldset><legend>Import</legend>
			${row("fa-download", "Livestream Monitor", "Import channels from a Livestream Monitor <code>livestreams.json</code> file (YouTube and Twitch). Channels you already follow are skipped.",
			`<div class="input-group"><input type="text" id="lsm-path" value="${esc(S.lsmFile)}" placeholder="livestreams.json"><button type="button" class="btn btn-default" data-action="browse-lsm" title="Browse"><i class="fa fa-folder-open"></i></button></div>
			<div><button type="button" class="btn btn-primary icon-and-text small" data-action="import-lsm"><i class="fa fa-download"></i>Import</button><div class="result" id="lsm-result"></div></div>`)}
			${row("fa-youtube-play", "YouTube subscriptions", "Import the channels your YouTube account is subscribed to. Uses the <code>cookies.txt</code> set in Settings > Streaming (must be signed in).",
			`<div><button type="button" class="btn btn-primary icon-and-text small" data-action="import-subs"><i class="fa fa-download"></i>Import subscriptions</button><div class="result" id="subs-result"></div></div>`)}
		</fieldset>
		<fieldset><legend>Followed channels (${yt} YouTube, ${tw} Twitch)</legend>
			<ul class="settings-channels">${S.follows.slice().sort((a, b) => (a.name || "").localeCompare(b.name || "")).map(f => `
				<li data-provider="${f.provider}" data-id="${esc(f.id)}">
					${f.avatar ? `<img src="${esc(f.avatar)}" loading="lazy" data-fallback="logo">` : `<div class="noimg"></div>`}
					<div class="name"><i class="fa ${providerIcon(f.provider)}"></i>${esc(f.name)}<small>${esc(f.handle || f.id)}</small></div>
					<button type="button" class="btn btn-danger small" data-action="unfollow" title="Unfollow"><i class="fa fa-trash-o"></i></button>
				</li>`).join("")}</ul>
		</fieldset>`;
	}
	const dirty = JSON.stringify(S.draft) !== JSON.stringify(S.settings);
	return `<div class="content-settings"><h2>Settings</h2>
		<header><ul class="sub-menu">${SETTINGS_TABS.map(([id, name]) => `<li class="${id === tab ? "active" : ""}" data-action="settings-tab" data-tab="${id}">${name}</li>`).join("")}</ul></header>
		${body}
		<div class="settings-submit ${dirty ? "" : "faded"}" id="settings-submit">
			<button type="button" class="btn btn-success icon-and-text" data-action="settings-apply"><i class="fa fa-check"></i>Apply</button>
			<button type="button" class="btn btn-danger icon-and-text" data-action="settings-discard"><i class="fa fa-trash-o"></i>Discard</button>
		</div></div>`;
}
function settingsDirtyUpdate() {
	const el = $("#settings-submit");
	if (el) el.classList.toggle("faded", JSON.stringify(S.draft) === JSON.stringify(S.settings));
}

/* ------------------------------------------------------- streaming modal */
const ERROR_HEADERS = {
	log: "Error: Couldn't launch the stream",
	provider: "Error: Streamlink misconfiguration",
	player: "Error: Player misconfiguration",
	"unable-to-open": "Error: Unable to open stream",
	"no-streams-found": "Error: No streams found",
	timeout: "Error: Timeout",
	"ytdlp-outdated": "Error: yt-dlp needs an update",
	internal: "Error",
};
const ERROR_BODIES = {
	provider: "Please check your settings and/or (re)install Streamlink.",
	player: "Please check your player settings.",
	"unable-to-open": "Streamlink was unable to open the stream.",
	"no-streams-found": "Streamlink was unable to find the stream. It may have gone offline, or it is members-only.",
	timeout: "Either the channel has gone offline, or your connection has been interrupted.",
	"ytdlp-outdated": "YouTube changed its player, and this version of yt-dlp can't open it yet. The yt-dlp team usually ships a fix within a day or two - update it below (the current version is kept as a backup).",
};

function openSessionModal(id) {
	S.modalSession = id;
	S.modalOther = null;
	S.modalShowLog = false;
	renderModal();
}
function closeModal() {
	S.modalSession = null;
	S.modalOther = null;
	renderModal();
}
function modalLog(sess, cls = "") {
	const lines = sess.log.filter(l => l.level !== "debug" || cls.includes("tall")).slice(-60);
	return `<div class="modal-log ${cls}" data-selectable><ul>${lines.map(l => `<li class="${l.level}">${esc(l.line)}</li>`).join("")}</ul></div>`;
}
function renderModal() {
	const svc = $("#modal-service");
	if (S.modalOther) {
		svc.innerHTML = S.modalOther;
		svc.classList.add("active");
		S.modalRenderedFor = null;
		return;
	}
	const sess = S.modalSession && S.sessions[S.modalSession];
	if (!sess) {
		svc.classList.remove("active");
		S.modalRenderedFor = null;
		return;
	}
	const s = sess.stream;
	const name = esc(s.channel || s.handle || "stream");
	const chan = `<a data-action="open-session-channel">`;
	let html;
	const footerMain = (hideLog) => `<div class="modal-footer">
		<div class="button-list-horizontal-wide">
			<button type="button" class="btn btn-primary" data-action="modal-continue" title="Continue"><i class="fa fa-arrow-left"></i></button>
			<button type="button" class="btn btn-danger" data-action="close-session" title="Close stream"><i class="fa fa-times"></i></button>
			<button type="button" class="btn btn-log ${sess.warning ? "btn-danger" : "btn-info"} ${hideLog ? "invisible" : ""}" data-action="modal-log" title="Toggle Streamlink log"><i class="fa ${sess.warning ? "fa-exclamation" : "fa-ellipsis-v"}"></i></button>
		</div>
		<div class="button-list-horizontal-wide">
			<button type="button" class="btn btn-hint" data-action="session-chat" title="Open chat"><i class="fa fa-comments"></i></button>
			<button type="button" class="btn btn-info" data-action="session-share" title="Copy stream URL to clipboard"><i class="fa fa-share-alt"></i></button>
			<button type="button" class="btn btn-primary" data-action="open-session-channel" title="Open channel in browser"><i class="fa ${providerIcon(s.provider)}"></i></button>
		</div>
		${qualityDropdown(sess)}
	</div>`;
	if (sess.state === "choosing") {
		// pick the quality first; nothing plays until "Launch"
		const names = (sess.available || []).slice().sort((a, b) => streamHeight(b) - streamHeight(a));
		if (!S.choice || S.choice.sid !== sess.id) {
			S.choice = { sid: sess.id, quality: pickDefaultQuality(names, sess.quality), makeDefault: false,
				chat: !!S.settings.chat_on_launch };
		}
		html = `<div class="modal-header">${chan}Launch: ${name}</a></div>
			<div class="modal-body">
				${s.title ? `<section class="content launch-title" data-selectable>${esc(s.title)}</section>` : ""}
				<p class="launch-label">Quality</p>
				<div class="radio-buttons horizontal launch-qualities">${names.map(n =>
					`<button type="button" class="btn ${n === S.choice.quality ? "checked" : ""}" data-action="choose-quality" data-value="${esc(n)}">${esc(qualityLabel(n))}</button>`).join("")}</div>
				<div class="check-box ${S.choice.makeDefault ? "checked" : ""}" data-action="choose-default" style="margin-top:.75em"><i></i><div><div>Make this my default</div></div></div>
				<div class="check-box ${S.choice.chat ? "checked" : ""}" data-action="choose-chat" style="margin-top:.4em;margin-left:1.5em"><i></i><div><div>Open chat${S.settings.chat_docked !== false ? " (docked to the player)" : ""}</div></div></div>
			</div>
			<div class="modal-footer left">
				<button type="button" class="btn btn-success icon-and-text" data-action="confirm-launch" title="Launch (Enter)"><i class="fa fa-play"></i>Launch</button>
				<button type="button" class="btn btn-danger icon-and-text" data-action="close-session"><i class="fa fa-times"></i>Cancel</button>
			</div>`;
	} else if (sess.state === "preparing") {
		html = `<div class="modal-header">Preparing, please wait</div>
			<div class="modal-body loading"><span class="spinner"></span></div>
			<div class="modal-footer left"><button type="button" class="btn btn-danger icon-and-text" data-action="close-session"><i class="fa fa-times"></i>Abort</button></div>`;
	} else if (sess.state === "launching") {
		html = `<div class="modal-header">${chan}Launching: ${name}</a></div>
			<div class="modal-body">Waiting for Streamlink to launch the stream...</div>
			${modalLog(sess, "tall")}${footerMain(true)}`;
	} else if (sess.state === "watching") {
		html = `<div class="modal-header">${chan}Watching: ${name}</a></div>
			<div class="modal-body">
				${s.game ? `<div class="game"><i class="fa fa-gamepad"></i> ${esc(s.game)}</div>` : ""}
				<div class="stats-row">${sess.vod
					? `<span title="Position"><i class="fa fa-play"></i>${fmtTime(sess.pos)} / ${fmtTime(sess.duration)}</span>
					   <span title="Views"><i class="fa fa-eye"></i>${esc((s.views_text || "").replace(/ views?$/, "") || "-")}</span>`
					: `<span title="Online since ${esc(fmtDate(s.started_at))}"><i class="fa fa-clock-o"></i>${hoursFromNow(s.started_at)}</span>
					   <span title="Current viewers"><i class="fa fa-users"></i>${fmtViewers(s.viewers)}</span>`}
					<span title="Quality"><i class="fa fa-sliders"></i>${esc(qualityLabel(sess.quality))}</span>
				</div>
				${S.modalShowLog ? modalLog(sess) : `<section class="content" data-selectable>${esc(s.title || "")}</section>`}
			</div>${footerMain(false)}`;
	} else if (sess.state === "ended") {
		html = sess.vod
			? `<div class="modal-header">${chan}Video closed: ${name}</a></div>
			<div class="modal-body">Stopped at ${fmtTime(sess.pos)}${sess.duration ? ` of ${fmtTime(sess.duration)}` : ""}. Your position has been saved.</div>
			<div class="modal-footer left">
				<button type="button" class="btn btn-danger icon-and-text" data-action="close-session"><i class="fa fa-times"></i>Close</button>
				<button type="button" class="btn btn-success icon-and-text" data-action="restart-session"><i class="fa fa-play"></i>Resume</button>
				<button type="button" class="btn btn-info icon-and-text" data-action="restart-session" data-from-start="1"><i class="fa fa-step-backward"></i>Start over</button>
			</div>`
			: `<div class="modal-header">${chan}Stream ended: ${name}</a></div>
			<div class="modal-body">Do you want to restart the stream now?</div>
			<div class="modal-footer left">
				<button type="button" class="btn btn-danger icon-and-text" data-action="close-session"><i class="fa fa-times"></i>Close</button>
				<button type="button" class="btn btn-success icon-and-text" data-action="restart-session"><i class="fa fa-play"></i>Restart</button>
			</div>`;
	} else {
		const kind = (sess.error && sess.error.kind) || "internal";
		const msg = (sess.error && sess.error.message) || "";
		const extra = ERROR_BODIES[kind] || "";
		html = `<div class="modal-header">${esc(ERROR_HEADERS[kind] || "Error")}</div>
			<div class="modal-body error" data-selectable>${esc(msg)}${extra ? `<br><br>${esc(extra)}` : ""}</div>
			${sess.log.length ? modalLog(sess, "tall") : ""}
			<div class="modal-footer left">
				<button type="button" class="btn btn-danger icon-and-text" data-action="close-session"><i class="fa fa-times"></i>Close</button>
				${kind === "ytdlp-outdated" ? `<button type="button" class="btn btn-primary icon-and-text" data-action="ytdlp-update-restart"><i class="fa fa-download"></i>Update yt-dlp and restart</button>` : ""}
				<button type="button" class="btn btn-success icon-and-text" data-action="restart-session"><i class="fa fa-play"></i>Restart</button>
			</div>`;
	}
	// Streamlink output arrives line by line and re-renders this dialog: only animate it when it opens,
	// and don't touch it while the quality list is open
	const sameDialog = S.modalRenderedFor === sess.id && svc.classList.contains("active");
	if (sameDialog && svc.querySelector(".drop-down.expanded")) return;
	svc.innerHTML = `<div class="modal-dialog streaming modal-streaming ${sameDialog ? "no-anim" : ""}" data-session="${sess.id}">${html}</div>`;
	svc.classList.add("active");
	S.modalRenderedFor = sess.id;
	const log = $(".modal-log", svc);
	if (log) log.scrollTop = log.scrollHeight;
}

function confirmModal(header, body, buttons) {
	S.modalOther = `<div class="modal-dialog"><div class="modal-header">${header}</div><div class="modal-body">${body}</div>
		<div class="modal-footer left">${buttons}</div></div>`;
	renderModal();
}

/* ---------------------------------------------------------------- actions */
function streamFromEl(el) {
	const li = el.closest("[data-key]");
	if (!li) return null;
	const key = li.dataset.key;
	return S.monitor.streams.find(s => s.key === key) || S.itemIndex[key] || null;
}

async function launch(stream, quality, startAt) {
	if (!stream) return;
	// live streams: Streamlink; past videos: mpv (resumes where you left off)
	if (stream.status === "upcoming") {
		const when = stream.scheduled_at ? `${fmtDate(stream.scheduled_at)} (${timeUntil(stream.scheduled_at)})` : (stream.published_text || "later").replace("Scheduled for ", "");
		confirmModal("This stream hasn't started yet", `${esc(stream.channel)} is scheduled to go live ${esc(when)}.`,
			`<button type="button" class="btn btn-primary icon-and-text" data-action="modal-dismiss"><i class="fa fa-arrow-left"></i>Back</button>
			 <button type="button" class="btn btn-info icon-and-text" data-action="open-url" data-url="${esc(stream.url)}"><i class="fa fa-external-link"></i>Open in browser</button>`);
		return;
	}
	const sess = await api().launch(stream, quality || null, startAt == null ? null : startAt);
	if (!sess) return;           // opened in its own window / the browser (no stream session)
	S.sessions[sess.id] = sess;
	updateChrome();
	if (S.settings.show_modal) openSessionModal(sess.id);
}

async function doSearch(q, filter) {
	q = (q || "").trim();
	if (!q) return;
	// pasted a link / video id / @handle? launch it directly
	if (/^(https?:\/\/|www\.)|youtu\.be\/|twitch\.tv\//i.test(q) || /^[0-9A-Za-z_-]{11}$/.test(q) && /[0-9_-]/.test(q)) {
		const sess = await api().launch_url(q, null);
		if (sess) { S.sessions[sess.id] = sess; updateChrome(); if (S.settings.show_modal) openSessionModal(sess.id); }
		return;
	}
	const hist = lsGet("search-history", []).filter(h => !(h.query === q && h.filter === filter));
	hist.unshift({ query: q, filter, date: Date.now() });
	lsSet("search-history", hist.slice(0, 50));
	S.search = { q, filter, loading: true, result: null };
	go("search", { q, filter });
	const res = await api().search(q, filter, null);
	if (S.search.q !== q) return;
	S.search.loading = false;
	S.search.result = res;
	if (S.route.name === "search") render(false);
}

function renderSearchDropdown() {
	const dd = $("#search-dropdown");
	const filter = S.search.filter || "all";
	const hist = lsGet("search-history", []).slice(0, 5);
	const names = { all: "All", channels: "Channels", streams: "Streams", videos: "Videos" };
	dd.innerHTML = `<section class="filters"><div>Filter results</div><div class="radio-buttons horizontal">
		${["all", "channels", "streams", "videos"].map(f => `<button type="button" class="btn ${f === filter ? "checked" : ""}" data-action="search-filter" data-value="${f}">${names[f]}</button>`).join("")}</div></section>
		${hist.length ? `<section class="recent"><header><div>Recent queries</div><div class="clear" data-action="search-clear-history"><i class="fa fa-trash-o"></i></div></header>
		<ul>${hist.map((h, i) => `<li data-action="search-history" data-index="${i}"><div class="filter">${names[h.filter] || h.filter}</div><div class="query">${esc(h.query)}</div><div class="date">${esc(new Date(h.date).toLocaleDateString())}</div></li>`).join("")}</ul></section>` : ""}`;
}

function showContextMenu(x, y, items) {
	hideContextMenu();
	const ul = document.createElement("ul");
	ul.className = "context-menu";
	ul.innerHTML = items.map(it => it === "-" ? `<li class="sep"></li>` : `<li data-idx="${items.indexOf(it)}"><i class="fa ${it.icon}"></i>${esc(it.label)}</li>`).join("");
	document.body.appendChild(ul);
	const r = ul.getBoundingClientRect();
	ul.style.left = Math.min(x, window.innerWidth - r.width - 4) + "px";
	ul.style.top = Math.min(y, window.innerHeight - r.height - 4) + "px";
	ul.addEventListener("click", e => {
		const li = e.target.closest("li[data-idx]");
		if (li) { hideContextMenu(); items[+li.dataset.idx].run(); }
	});
}
function hideContextMenu() { $$(".context-menu").forEach(m => m.remove()); }

function channelFromEl(el) {
	const li = el.closest("[data-provider][data-id]");
	if (!li) return null;
	return { provider: li.dataset.provider, id: li.dataset.id, handle: li.dataset.handle, name: li.dataset.name, avatar: li.dataset.avatar };
}

const ACTIONS = {
	"home": () => go(S.settings.homepage || "user.followedStreams"),
	"goto": el => go(el.dataset.route, el.dataset.tab ? { tab: el.dataset.tab } : {}),
	"back": goBack,
	"forward": goForward,
	"refresh": () => { api().refresh(); S.monitor.checking = true; render(false); },
	"win-min": () => api().win_minimize(),
	"win-max": () => api().win_maximize(),
	"win-close": () => api().win_close(),
	"focus-search": () => $("#search-input").focus(),
	"search-submit": () => doSearch($("#search-input").value, S.search.filter || "all"),
	"search-clear": () => { $("#search-input").value = ""; $("#search-input").focus(); },
	"search-dropdown": () => { const dd = $("#search-dropdown"); renderSearchDropdown(); dd.classList.toggle("hidden"); },
	"search-filter": el => { S.search.filter = el.dataset.value; renderSearchDropdown(); },
	"search-clear-history": () => { lsSet("search-history", []); renderSearchDropdown(); },
	"search-history": el => {
		const h = lsGet("search-history", [])[+el.dataset.index];
		$("#search-dropdown").classList.add("hidden");
		if (h) { $("#search-input").value = h.query; doSearch(h.query, h.filter); }
	},
	"set-filter": el => { S.filter = el.dataset.value; render(false); },
	"cycle-sort": async () => {
		const order = ["viewers", "uptime", "name"];
		const next = order[(order.indexOf(S.settings.sort) + 1) % order.length];
		S.settings = await api().save_settings({ sort: next });
		toast("Sorted by " + next);
		render(false);
	},
	"toggle-channel-groups": () => {
		S.channelGroups = !S.channelGroups;
		try { localStorage.setItem("channelGroups", S.channelGroups ? "1" : "0"); } catch (e) { /* private mode */ }
		render(false);
	},
	"cycle-channel-sort": () => {
		const order = ["status", "name", "added"];
		S.channelSort = order[(order.indexOf(S.channelSort) + 1) % order.length];
		render(false);
	},
	"launch": el => {
		const prev = el.closest(".preview");
		if (prev && prev.classList.contains("expanded")) { prev.classList.remove("expanded"); return; }
		launch(streamFromEl(el));
	},
	"expand": el => el.closest(".preview").classList.toggle("expanded"),
	"open-channel": el => {
		// Twitch GUI opens the channel page inside the app; Twitch channels (monitor-only) open in the browser
		const s = streamFromEl(el);
		if (s) {
			if (s.provider === "twitch") return api().open_url(s.url);
			if (s.channel_id) return go("channel", { id: s.channel_id, tab: "streams" });
			return api().open_url(s.url);
		}
		const c = channelFromEl(el);
		if (!c) return;
		if (c.provider === "youtube") go("channel", { id: c.id, tab: "streams" });
		else { const u = channelUrl(c.provider, c.id, c.handle); if (u) api().open_url(u); }
	},
	"channel-logo": el => {
		const c = channelFromEl(el);
		const live = c && S.monitor.streams.find(s => s.channel_key === `${c.provider}:${c.id}` && s.status === "live");
		if (live) launch(live);
		else if (c && c.provider === "youtube") go("channel", { id: c.id, tab: "streams" });
		else if (c) api().open_url(channelUrl(c.provider, c.id, c.handle));
	},
	"follow": async el => {
		const c = channelFromEl(el);
		S.follows = await api().follow(c);
		toast(`Following ${c.name}`);
		render(false);
	},
	"unfollow": async el => {
		const c = channelFromEl(el);
		S.follows = await api().unfollow(c.provider, c.id);
		toast(`Unfollowed ${c.name || c.id}`);
		render(false);
	},
	"open-url": el => api().open_url(el.dataset.url),
	"open-dialog": el => openSessionModal(el.closest("[data-session]").dataset.session),
	"choose-quality": el => { S.choice.quality = el.dataset.value; renderModal(true); },
	"choose-default": () => { S.choice.makeDefault = !S.choice.makeDefault; renderModal(true); },
	"choose-chat": () => { S.choice.chat = !S.choice.chat; renderModal(true); },
	"confirm-launch": async () => {
		const c = S.choice;
		if (!c || !S.sessions[c.sid]) return;
		const r = await api().confirm_stream(c.sid, c.quality, c.makeDefault, c.chat);
		if (r && r.settings) { S.settings = r.settings; S.draft = deepCopy(S.settings); }
		if (c.makeDefault) toast("Default quality: " + qualityLabel(S.settings.quality));
		S.choice = null;
	},
	"close-session": async el => {
		const id = el.closest("[data-session]").dataset.session;
		await api().close_stream(id);
		delete S.sessions[id];
		if (S.modalSession === id) closeModal();
		render(false);
	},
	"restart-session": async el => {
		const id = el.closest("[data-session]").dataset.session;
		const sess = await api().restart_stream(id, !!el.dataset.fromStart);
		delete S.sessions[id];
		if (sess) { S.sessions[sess.id] = sess; openSessionModal(sess.id); }
		render(false);
	},
	"session-chat": el => { const s = S.sessions[el.closest("[data-session]").dataset.session]; if (s) api().open_chat(s.stream); },
	"session-share": el => {
		const s = S.sessions[el.closest("[data-session]").dataset.session];
		if (s) { api().copy(s.stream.url); toast("Copied stream URL to clipboard"); }
	},
	"open-session-channel": el => {
		const s = S.sessions[el.closest("[data-session]").dataset.session];
		if (!s) return;
		const st = s.stream;
		api().open_url(st.provider === "twitch" ? st.url : (st.channel_id ? channelUrl("youtube", st.channel_id) : st.url));
	},
	"session-quality": async el => {
		const id = el.closest("[data-session]").dataset.session;
		const sess = await api().set_quality(id, el.dataset.value);
		if (sess) S.sessions[id] = sess;
		$$(".drop-down.expanded").forEach(d => d.classList.remove("expanded"));
		renderModal(); render(false);
	},
	"modal-continue": () => closeModal(),
	"modal-dismiss": () => closeModal(),
	"modal-log": () => { S.modalShowLog = !S.modalShowLog; renderModal(); },
	"dropdown-toggle": el => {
		const dd = el.closest(".drop-down");
		const open = !dd.classList.contains("expanded");
		$$(".drop-down.expanded").forEach(d => d.classList.remove("expanded"));
		if (open) {
			dd.classList.add("expanded");
			const r = dd.getBoundingClientRect();
			dd.classList.toggle("upwards", r.bottom + 160 > window.innerHeight);
		}
	},
	/* settings */
	"settings-tab": el => { S.route.params = { tab: el.dataset.tab }; render(true); },
	"toggle-setting": el => { S.draft[el.dataset.key] = !S.draft[el.dataset.key]; el.classList.toggle("checked"); settingsDirtyUpdate(); },
	"radio-setting": el => {
		S.draft[el.dataset.key] = el.dataset.value;
		$$(`.radio-item[data-key="${el.dataset.key}"]`).forEach(r => r.classList.toggle("checked", r === el));
		settingsDirtyUpdate();
	},
	"dropdown-setting": el => {
		S.draft[el.dataset.key] = el.dataset.value;
		const dd = el.closest(".drop-down");
		dd.classList.remove("expanded");
		$(".selection", dd).textContent = el.textContent;
		$$("li", dd).forEach(li => li.classList.toggle("selected", li === el));
		settingsDirtyUpdate();
	},
	"settings-apply": async () => {
		S.settings = await api().save_settings(S.draft);
		S.draft = deepCopy(S.settings);
		toast("Settings saved");
		render(false);
	},
	"settings-discard": () => { S.draft = deepCopy(S.settings); render(false); },
	"browse": async el => {
		const p = await api().browse_file(el.dataset.kind, S.draft[el.dataset.key] || "");
		if (p) { S.draft[el.dataset.key] = p; render(false); settingsDirtyUpdate(); }
	},
	"test-streamlink": async () => {
		const out = $("#streamlink-result");
		out.className = "result"; out.textContent = "Checking...";
		const r = await api().test_streamlink(S.draft.streamlink_path);
		out.className = "result " + (r.ok ? "ok" : "err");
		out.textContent = r.message;
	},
	"test-notification": () => api().test_notification(),
	"livetl-settings": async () => {
		const r = await api().open_livetl_settings();
		const out = $("#livetl-result");
		out.className = "result " + (r.ok ? "ok" : "err");
		out.textContent = r.ok ? "" : r.message;
	},
	"toggle-secret": el => {
		const input = el.closest(".input-group") && el.closest(".input-group").querySelector("input");
		if (!input) return;
		const show = input.type === "password";
		input.type = show ? "text" : "password";
		el.innerHTML = `<i class="fa ${show ? "fa-eye-slash" : "fa-eye"}"></i>`;
	},
	"check-cookies": async () => {
		const out = $("#cookies-result");
		out.className = "result"; out.textContent = "Checking with YouTube...";
		const r = await api().check_youtube_cookies(S.draft.cookies_path || "");
		out.className = "result " + (r.ok ? "ok" : "err");
		out.textContent = r.message;
	},
	"test-api-key": async () => {
		const out = $("#api-key-result");
		out.className = "result"; out.textContent = "Testing...";
		const r = await api().test_api_key(S.draft.youtube_api_key || "");
		out.className = "result " + (r.ok ? "ok" : "err");
		out.textContent = r.message;
	},
	"add-channel": async () => {
		const input = $("#add-channel");
		const out = $("#add-result");
		out.className = "result"; out.textContent = "Looking up channel...";
		const r = await api().add_channel(input.value);
		out.className = "result " + (r.ok ? "ok" : "err");
		if (r.ok) {
			S.follows = r.follows;
			out.textContent = r.added ? `Now following ${r.entry.name}` : `You already follow ${r.entry.name}`;
			input.value = "";
			setTimeout(() => render(false), 1200);
		} else out.textContent = r.message;
	},
	"browse-lsm": async () => {
		const p = await api().browse_file("json", $("#lsm-path").value);
		if (p) $("#lsm-path").value = p;
	},
	"import-lsm": async () => {
		const out = $("#lsm-result");
		out.className = "result"; out.textContent = "Importing...";
		const r = await api().import_livestream_monitor($("#lsm-path").value);
		out.className = "result " + (r.ok ? "ok" : "err");
		if (r.ok) {
			S.follows = r.follows;
			out.textContent = `Imported ${r.added} new channels (${r.total} in file: ${r.youtube} YouTube, ${r.twitch} Twitch). Checking them now...`;
			updateChrome();
		} else out.textContent = r.message;
	},
	"import-subs": async () => {
		const out = $("#subs-result");
		if (JSON.stringify(S.draft) !== JSON.stringify(S.settings)) S.settings = await api().save_settings(S.draft);
		out.className = "result"; out.textContent = "Reading your subscriptions...";
		const r = await api().import_subscriptions();
		out.className = "result " + (r.ok ? "ok" : "err");
		if (r.ok) { S.follows = r.follows; out.textContent = `Imported ${r.added} new channels (${r.total} subscriptions).`; updateChrome(); }
		else out.textContent = r.message;
	},
	"copy-log": () => { api().copy(S.log.map(l => `${new Date(l.t * 1000).toLocaleTimeString()} [${l.source}] ${l.line}`).join("\r\n")); toast("Copied"); },
	"quit-cancel": () => closeModal(),
	"quit-keep": () => api().win_quit(false),
	"quit-close": () => api().win_quit(true),
};

/* --------------------------------------------------------------- events */
document.addEventListener("click", e => {
	if (!e.target.closest(".context-menu")) hideContextMenu();
	if (!e.target.closest(".search-bar")) $("#search-dropdown").classList.add("hidden");
	if (!e.target.closest(".drop-down")) $$(".drop-down.expanded").forEach(d => d.classList.remove("expanded"));
	const el = e.target.closest("[data-action]");
	if (el && ACTIONS[el.dataset.action]) {
		e.preventDefault();
		e.stopPropagation();
		ACTIONS[el.dataset.action](el, e);
		return;
	}
	const nav = e.target.closest("#main-menu a[data-route]");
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
			...(typeof talentMenuItems === "function" ? talentMenuItems(stream.channel_key, stream.channel) : []),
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
				? { icon: "fa-heart", label: typeof unfollowLabel === "function" ? unfollowLabel(c, e.target) : "Unfollow",
					run: async () => { if (typeof unfollowFlow === "function") return unfollowFlow(c, e.target); S.follows = await api().unfollow(c.provider, c.id); render(false); } }
				: { icon: "fa-heart-o", label: "Follow", run: async () => { S.follows = await api().follow(c); render(false); } },
			{ icon: "fa-ban", label: "Block channel", run: () => blockChannel(`${c.provider}:${c.id}`, c.name) },
			...(typeof talentMenuItems === "function" ? talentMenuItems(`${c.provider}:${c.id}`, c.name) : []),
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
	} else if (e.key === "Enter" && S.modalSession && S.sessions[S.modalSession] && S.sessions[S.modalSession].state === "choosing") {
		e.preventDefault();
		ACTIONS["confirm-launch"]();
	} else if (e.key === "Escape") {
		hideContextMenu();
		if (S.modalSession || S.modalOther) closeModal();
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
	if (e.button !== 0 || e.target.closest("button, input, .search-bar, .logo")) return;
	api().win_drag("caption");
});
$("#titlebar").addEventListener("dblclick", e => {
	if (e.target.closest("button, input, .search-bar, .logo")) return;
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
		S.monitor = data;
		if (["user.followedStreams", "user.followedUpcoming", "user.followedChannels", "about"].includes(S.route.name)) render(false);
		else updateChrome();
	} else if (name === "session") {
		if (data.removed) delete S.sessions[data.id];
		else S.sessions[data.id] = data;
		if (data.vod && data.pos && data.duration && data.stream && data.stream.video_id) {
			S.progress[data.stream.video_id] = Math.round(100 * data.pos / data.duration);
		}
		if (S.modalSession === data.id) renderModal();
		if (S.route.name === "watching" && !$("#content .drop-down.expanded") && !S.draggingVolume) render(false);
		else updateChrome();
	} else if (name === "open-session") {
		S.sessions[data.id] = data;
		openSessionModal(data.id);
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
	} else if (name === "progress") {
		S.progress[data.video_id] = data.percent;
	} else if (name === "account") {
		S.account = data;
		S.signedIn = !!data;
		S.pages = {};
		if (S.route.name === "user") render(true);
		else updateChrome();
		if (data) toast(`Signed in as ${data.name}`);
	} else if (name === "account-login-failed") {
		S.loginPending = false;
		if (S.route.name === "user") render(false);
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
	if (["user.followedStreams", "user.followedUpcoming", "user.followedChannels", "watching"].includes(S.route.name)) render(false);
}, 60000);

async function boot() {
	const d = await api().init();
	Object.assign(S, {
		settings: d.settings, follows: d.follows, monitor: d.monitor, qualities: d.qualities,
		log: d.log, lsmFile: d.lsm_file, version: d.version,
		holodex: d.holodex || {},
		wiki: d.wiki || {},
		xSignedIn: !!d.x_signed_in,
		updates: d.updates || { items: [], count: 0, popup: false },
		account: d.account, signedIn: d.signed_in, progress: d.progress || {}, mpv: d.mpv,
		tags: d.tags || { channels: {}, videos: {} },
	});
	d.sessions.forEach(s => S.sessions[s.id] = s);
	S.draft = deepCopy(S.settings);
	go(S.settings.homepage || "user.followedStreams", {}, false);
	if (!S.follows.length && S.lsmFile) go("settings", { tab: "channels" }, false);
}
// started from frontend.js once its pages/actions are registered

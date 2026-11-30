/* Shared pieces of the pages: the quick bar and provider filter, the Activity panel (what the app is
 * checking right now), the stream and channel cards, stream sorting. */
"use strict";


/* ---------------------------------------------------------- shared pieces */
function quickBar(inner) {
	// always-visible page toolbar (Twitch GUI hides these behind a "..." button - too many clicks)
	return `<div class="page-toolbar">${inner}</div>`;
}
// a page's settings button: opens its part of Settings
function settingsCog(tab, title) {
	return `<button type="button" class="btn btn-default" data-action="goto" data-route="settings" data-tab="${esc(tab)}" title="${esc(title)}"><i class="fa fa-cog"></i></button>`;
}
function providerFilterButtons() { return runHooks("providerFilterButtons", providerFilterButtonsBase()); }
function providerFilterButtonsBase() {
	const b = (id, icon, title) => `<button type="button" class="btn btn-default ${S.filter === id ? "active" : ""}"
		data-action="set-filter" data-value="${id}" title="${title}"><i class="fa ${icon}"></i></button>`;
	return `<div class="multibtn">${b("all", "fa-th", "All providers")}${b("youtube", "fa-youtube-play", "YouTube only")}${b("twitch", "fa-twitch", "Twitch only")}</div><span class="toolbar-gap"></span>`;
}
function filtered(list) { return runHooks("filtered", filteredBase(list), list); }
function filteredBase(list) { return S.filter === "all" ? list : list.filter(x => x.provider === S.filter); }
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
function holodexRow(h) { return runHooks("holodexRow", holodexRowBase(h), h); }
function holodexRowBase(h) {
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

function streamItem(s) { return runHooks("streamItem", streamItemBase(s), s); }
function streamItemBase(s) {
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

function channelItem(c, opts = {}) { return runHooks("channelItem", channelItemBase(c, opts), c, opts); }
function channelItemBase(c, opts = {}) {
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

// the order of a stream list: orgs.js pins karaoke / big events and keeps collab POVs together, oshi.js puts oshi first
function pinStreams(list) { return runHooks("pinStreams", list); }
function sortStreams(list) {
	const by = S.settings.sort || "viewers";
	return pinStreams(list.slice().sort((a, b) => {
		if (by === "name") return (a.channel || "").localeCompare(b.channel || "");
		if (by === "uptime") return (a.started_at || 0) - (b.started_at || 0);
		return (b.viewers || 0) - (a.viewers || 0);
	}));
}

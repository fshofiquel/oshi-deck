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
	const c = (id, icon, label) => fchip("prov", `data-action="set-filter" data-value="${S.filter === id ? "all" : id}"`, `<i class="fa ${icon}"></i>${label}`, S.filter === id, label + " only");
	return `<span class="chip-sep"></span>${c("youtube", "fa-youtube-play", "YouTube")}${c("twitch", "fa-twitch", "Twitch")}`;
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
	// live thumbnails change while it runs: fetched again every 10 min (2.8.3: was on every check - all of them
	// re-downloaded every 2 minutes)
	const thumb = s.thumbnail ? s.thumbnail + (live ? (s.thumbnail.includes("?") ? "&" : "?") + "t=" + Math.floor((S.monitor.last_check || 0) / 600) : "") : "";
	const external = s.provider === "twitch" && S.settings.twitch_click !== "streamlink";
	let badge, br, when;
	if (live) {
		badge = `<span class="sc-badge live"><i class="fa fa-circle live-dot"></i>LIVE</span>`;
		br = `<span class="sc-br" title="Current viewers: ${s.viewers == null ? "?" : s.viewers}"><i class="fa fa-eye"></i>${fmtViewers(s.viewers)}</span>`;
		when = s.started_at ? `<span class="sc-when" title="Online since ${esc(fmtDate(s.started_at))}">Started ${hoursFromNow(s.started_at)} ago</span>` : "";
	} else if (video) {
		badge = "";
		br = s.duration_text ? `<span class="sc-br"><i class="fa fa-clock-o"></i>${esc(s.duration_text)}</span>` : "";
		when = `<span class="sc-when" title="${esc(s.published_text || "")}">${esc([s.published_text, s.views_text].filter(Boolean).join(" - "))}</span>`;
	} else {
		badge = `<span class="sc-badge up"><i class="fa fa-clock-o"></i>UPCOMING</span>`;
		br = s.scheduled_at ? `<span class="sc-br" title="Scheduled"><i class="fa fa-hourglass-half"></i>${esc(timeUntil(s.scheduled_at))}</span>` : "";
		when = s.scheduled_at
			? `<span class="sc-when" title="${esc(fmtFullDate(s.scheduled_at))}">${esc(fmtDate(s.scheduled_at))}</span>`
			: `<span class="sc-when" title="${esc(s.published_text || "")}">${esc((s.published_text || "Upcoming").replace("Scheduled for ", ""))}</span>`;
	}
	const pct = s.video_id != null ? (S.progress[s.video_id] != null ? S.progress[s.video_id] : s.progress) : null;
	const name = s.channel || s.handle || "";
	const av = typeof avatarOf === "function" ? avatarOf(s) : s.avatar;
	const avatar = av ? `<img src="${esc(av)}" alt="" referrerpolicy="no-referrer" data-fallback="logo" data-icon="${providerIcon(s.provider)}" loading="lazy">` : `<b>${esc(name.slice(0, 1).toUpperCase() || "?")}</b>`;
	// slots (<!--/name--> marks the end of each): the hooks (tags / orgs / oshi...) put their part of the card there
	return `<li class="stream-item sc ${video ? "video-item" : ""}" data-key="${esc(s.key)}" data-context="stream">
		<section class="preview ${s.provider} ${opened ? "opened" : ""} ${external ? "external" : ""}" data-action="launch">
			${thumb ? `<img class="previewImage" src="${esc(thumb)}" data-fallback="preview" loading="lazy">` : `<div class="previewError"></div>`}
			<div class="sc-tl">${badge}${s.premiere ? `<span class="sc-badge premiere-badge"><i class="fa fa-film"></i>Premiere</span>` : ""}</div>
			<div class="sc-pills"><!--/pills--></div>
			${br}
			${pct ? `<div class="watch-progress"><div style="width:${Math.min(100, pct)}%"></div></div>` : ""}
		</section>
		<div class="sc-info">
			<span class="sc-av" data-action="open-channel" title="${esc(name)}">${avatar}</span>
			<div class="sc-text">
				<div class="sc-title" title="${esc(s.game ? s.game + " - " + s.title : s.title)}">${esc(s.title)}</div>
				<div class="sc-chan"><i class="fa ${providerIcon(s.provider)} provider" title="${providerName(s.provider)}"></i><a data-action="open-channel" title="${esc(s.channel)}">${esc(name)}</a>${s.members_only ? `<i class="fa fa-star members" title="Members only"></i>` : ""}</div>
				<div class="sc-meta"><span class="sc-org"><!--/org--></span><span class="sc-stars"><!--/stars--></span>${when}</div>
				<div class="sc-extra"><!--/extra--></div>
			</div>
		</div>
	</li>`;
}
// a hook's part of the card: goes at the end of the named slot (pills, org, stars, extra)
function fillSlot(html, slot, inner) {
	return inner ? html.replace(`<!--/${slot}-->`, m => inner + m) : html;
}

// the chip row above the lists (All / Oshi / Karaoke / orgs / languages ... / YouTube / Twitch): the same state as
// before - S.tagFilter (incl. "flag:..."), S.filter (provider) - read from the option list the tagFilterControl hooks build
function fchip(cls, attrs, inner, on, title) {
	return `<button type="button" class="fchip ${cls} ${on ? "on" : ""}" ${attrs} aria-pressed="${on ? "true" : "false"}"${title ? ` title="${esc(title)}"` : ""}>${inner}</button>`;
}
function filterChips() { return runHooks("filterChips", filterChipsBase(), filterSource()); }
function filterChipsBase() {
	const sel = tagFilterControl(filterSource());
	let chips = "", groups = [];
	const re = /<option value="([^"]+)"([^>]*)>([^<]*)<\/option>/g;
	let m;
	while ((m = re.exec(sel))) {
		const label = m[3].replace(/^(Topic|Org|Group|Language): /, "").replace(/^\u2605 /, "");
		const star = m[3].startsWith("\u2605") ? `<i class="fa fa-star"></i>` : "";
		const plain = label.replace(/&lt;/g, "<").replace(/&gt;/g, ">").replace(/&quot;/g, '"').replace(/&#39;/g, "'").replace(/&amp;/g, "&");
		const chip = fchip("tag", `data-action="tag-filter" data-value="${m[1]}"`, star + label, / selected/.test(m[2]), "Show only: " + plain);
		if (m[1].startsWith("group:")) groups.push({ chip, on: / selected/.test(m[2]) }); else chips += chip;
	}
	// "All" = no tag filter AND every provider (the YouTube / Twitch chips are the provider filter)
	const row = `<div class="chip-row" role="group" aria-label="Filter">${fchip("all", 'data-action="chip-all"', "All", !S.tagFilter && S.filter === "all")}${chips}${groups.length <= GROUP_FOLD_MIN ? groups.map(g => g.chip).join("") : ""}${providerFilterButtons()}</div>`;
	if (groups.length <= GROUP_FOLD_MIN) return row;
	// 2.8.4: many "Company > Group" chips (the Talents page has ~50) fold away behind one button (remembered);
	// a picked group stays visible while folded
	const open = !!lsGet("chipGroupsOpen", false);
	const shown = open ? groups : groups.filter(g => g.on);
	return row + `<div class="chip-row chip-groups ${open ? "open" : ""}" role="group" aria-label="Groups">`
		+ `<button type="button" class="fchip chip-groups-toggle" data-action="chips-groups" aria-expanded="${open}" title="${open ? "Hide" : "Show"} the groups">`
		+ `<i class="fa fa-caret-${open ? "down" : "right"}"></i> Groups <small>${groups.length}</small></button>${shown.map(g => g.chip).join("")}</div>`;
}
const GROUP_FOLD_MIN = 6;          // up to this many group chips just stay in the row

function channelItem(c, opts = {}) { return runHooks("channelItem", channelItemBase(c, opts), c, opts); }
// the company (Holodex org, else the VTuber wiki's) and the generation / group of a talent: the Company column + the group headings
function talentInfo(c) {
	const key = followKey(c);
	const org = orgOf({ provider: c.provider, channel_id: c.id, channel_key: key }, S.wiki[key] || null) || "";
	return { org, g: c.provider === "youtube" ? channelGroup(c.id) : null };
}
// search results keep the card (channelCardBase); the Talents page is one line per talent (channelRowBase)
function channelItemBase(c, opts = {}) { return opts.search ? channelCardBase(c, opts) : channelRowBase(c, opts); }
// One line per talent. The channelItem hooks fill the slots (<!--/name--> etc.): tags.js -> tags, talentlink.js -> status
// (Graduated) + accounts (linked / X / found), oshi.js -> oshi. talents.js swaps the text of the name link for the logo.
function channelRowBase(c, opts = {}) {
	const key = followKey(c);
	const keys = [key, ...((c._linked || []).map(followKey))];       // a talent with several channels: live / upcoming on any of them
	const st = opts.status || S.monitor.channel_status[key] || "unknown";
	const mine = s => keys.includes(s.channel_key);
	const live = S.monitor.streams.find(s => mine(s) && s.status === "live");
	const up = S.monitor.streams.filter(s => mine(s) && s.status === "upcoming").sort((a, b) => (a.scheduled_at || 0) - (b.scheduled_at || 0))[0];
	const titleOf = s => s && s.title ? `<span class="cr-title" title="${esc(s.title)}">${esc(s.title)}</span>` : "";
	let status;
	if (live) {
		status = `<span class="cr-live" data-action="tp-open" data-key="${esc(live.channel_key)}" title="Watch the live stream"><i class="fa fa-circle live-dot"></i>LIVE</span>`
			+ `<span class="cr-uptime" title="Online since ${esc(fmtDate(live.started_at))}">${hoursFromNow(live.started_at)}</span>${titleOf(live)}`;
	} else if (up) {
		status = `<span class="cr-up" title="${esc(fmtFullDate(up.scheduled_at))} (${esc(timeUntil(up.scheduled_at))})"><i class="fa fa-clock-o"></i> ${esc(fmtDate(up.scheduled_at))}</span>${titleOf(up)}`;
	} else if (st === "gone") {
		status = `<span class="cr-off"><i class="fa fa-ban"></i> Channel no longer exists</span>`;
	} else if (st === "unknown" || st === "error") {
		status = `<span class="cr-off">${st === "error" ? "Check failed" : "Not checked yet"}</span>`;
	} else {
		status = `<span class="cr-off">Offline</span>`;
	}
	const { org, g } = talentInfo(c);
	const company = org || g ? `<span class="cr-org">${esc(org || "")}</span>${g ? `<span class="cr-gen">${org ? " &middot; " : ""}${esc(g.label)}</span>` : ""}` : `<span class="cr-gen">&mdash;</span>`;
	const real = c.added && !c.imported;
	const since = real ? new Date(c.added * 1000).toLocaleDateString([], { month: "short", year: "numeric" }) : "Imported";
	const sinceTip = real ? fmtFullDate(c.added) : "No real follow date (came in with an import)";
	const name = c.name || c.handle || c.id;
	const av = c.avatar ? `<img src="${esc(c.avatar)}" alt="" data-fallback="logo" data-icon="${providerIcon(c.provider)}" loading="lazy">` : `<span class="cr-av-l">${esc(String(name).slice(0, 1).toUpperCase() || "?")}</span>`;
	const own = `<span class="cr-acc ${live && live.channel_key === key ? "live" : ""}" title="${esc(providerName(c.provider))}: ${esc(c.handle || c.name || c.id)}">${platIcon(c.provider)}</span>`;
	return `<li class="channel-item channel-row ${live ? "is-live" : ""}" data-provider="${esc(c.provider)}" data-id="${esc(c.id)}" data-handle="${esc(c.handle || "")}"
			data-name="${esc(c.name)}" data-avatar="${esc(c.avatar || "")}" data-context="channel" data-action="open-channel" tabindex="0">
		<span class="cr-av">${av}${live ? `<span class="live-ring"></span>` : ""}</span>
		<div class="cr-name" title="${esc(name)}"><a data-action="open-channel">${esc(name)}</a><!--/name--></div>
		<div class="cr-co">${company}<!--/tags--></div>
		<div class="cr-status"><span class="cr-st">${status}</span><!--/status--></div>
		<div class="cr-since" title="${esc(sinceTip)}">${esc(since)}</div>
		<div class="cr-accs">${own}<!--/accounts--></div>
		<div class="cr-oshi"><!--/oshi--></div>
	</li>`;
}
function channelCardBase(c, opts = {}) {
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

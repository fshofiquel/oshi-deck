/* Holodex tags: stream topic (e.g. Minecraft, Singing) and channel org / group, only for channels
 * Holodex tracks. Chips on cards + a tag filter on the Followed pages. Backend: core/holodex.py */
"use strict";

S.tags = { channels: {}, videos: {}, mentions: {} };
S.tagFilter = "";

function prettyTag(t) {
	return String(t || "").replace(/_/g, " ").replace(/\b\w/g, c => c.toUpperCase());
}
function streamTags(s) {
	if (!s || s.provider !== "youtube") return [];
	const out = [];
	const topic = s.video_id && S.tags.videos[s.video_id];
	if (topic) out.push({ kind: "topic", value: topic, label: prettyTag(topic) });
	const ch = s.channel_id && S.tags.channels[s.channel_id];
	if (ch && ch.org) out.push({ kind: "org", value: ch.org, label: ch.org });
	if (ch && ch.suborg) out.push({ kind: "group", value: ch.suborg, label: ch.suborg });
	return out;
}
function channelTags(c) {
	const ch = c && c.provider === "youtube" && S.tags.channels[c.id];
	if (!ch) return [];
	return [ch.org && { kind: "org", value: ch.org, label: ch.org }, ch.suborg && { kind: "group", value: ch.suborg, label: ch.suborg }].filter(Boolean);
}
function tagChips(tags) {
	if (!tags.length) return "";
	return `<div class="tag-row">${tags.map(t => `<span class="tag-chip tag-${t.kind}" data-action="tag-filter" data-value="${esc(t.kind + ":" + t.value)}" title="Show only ${esc(t.label)}">${esc(t.label)}</span>`).join("")}</div>`;
}
function matchesTagFilter(tags) {
	if (!S.tagFilter) return true;
	return tags.some(t => t.kind + ":" + t.value === S.tagFilter);
}

// chips on stream cards and channel items
const _streamItemNoTags = streamItem;
streamItem = function (s) {
	const html = _streamItemNoTags(s);
	const chips = tagChips(streamTags(s));
	return chips ? html.replace(/<\/li>\s*$/, () => chips + "</li>") : html;       // a function: tag names with $ stay as they are
};
const _channelItemNoTags = channelItem;
channelItem = function (c, opts) {
	const html = _channelItemNoTags(c, opts);
	const chips = tagChips(channelTags(c));
	return chips ? html.replace("</header>", () => "</header>" + chips) : html;
};

// tag filter on the Followed pages: applied through the existing provider filter
const _filteredNoTags = filtered;
filtered = function (list) {
	const base = _filteredNoTags(list);
	if (!S.tagFilter) return base;
	return base.filter(x => matchesTagFilter(x.status ? streamTags(x) : channelTags(x)));
};
function tagFilterControl(source) {
	// only the tags that are present right now
	const seen = new Map();
	for (const x of source) {
		for (const t of (x.status ? streamTags(x) : channelTags(x))) seen.set(t.kind + ":" + t.value, t);
	}
	if (!seen.size && !S.tagFilter) return "";
	const opts = [...seen.entries()].sort((a, b) => a[1].kind.localeCompare(b[1].kind) || a[1].label.localeCompare(b[1].label));
	return `<select class="tag-select" data-tag-select title="Filter by Holodex tag">
		<option value="">All tags</option>
		${opts.map(([k, t]) => `<option value="${esc(k)}" ${S.tagFilter === k ? "selected" : ""}>${t.kind === "topic" ? "Topic" : t.kind === "org" ? "Org" : "Group"}: ${esc(t.label)}</option>`).join("")}
	</select><span class="toolbar-gap"></span>`;
}
const _providerFilterButtonsNoTags = providerFilterButtons;
providerFilterButtons = function () {
	let source = [];
	if (S.route.name === "user.followedStreams") source = S.monitor.streams.filter(s => s.status === "live");
	else if (S.route.name === "user.followedUpcoming") source = S.monitor.streams.filter(s => s.status === "upcoming");
	else if (S.route.name === "user.followedChannels") source = S.follows;
	return tagFilterControl(source) + _providerFilterButtonsNoTags();
};
document.addEventListener("change", e => {
	if (e.target.matches("[data-tag-select]")) {
		S.tagFilter = e.target.value;
		render(false);
	}
});
ACTIONS["tag-filter"] = el => {
	S.tagFilter = S.tagFilter === el.dataset.value ? "" : el.dataset.value;
	if (!["user.followedStreams", "user.followedUpcoming", "user.followedChannels"].includes(S.route.name)) go("user.followedStreams");
	else render(false);
};

// hover card: tags under the title
const _showHoverCardNoTags = showHoverCard;
showHoverCard = function (li) {
	_showHoverCardNoTags(li);
	const card = document.getElementById("hover-card");
	const s = streamFromEl(li);
	if (card && s) {
		const chips = tagChips(streamTags(s));
		if (chips) card.querySelector(".title").insertAdjacentHTML("afterend", chips);
	}
};

// settings: Holodex key (Settings > Main) and the attribution (Settings > About)
const _renderSettingsNoTags = ROUTES["settings"];
ROUTES["settings"] = function (p) {
	let html = _renderSettingsNoTags(p);
	if ((p.tab || "main") === "main") {
		const rowHtml = row("fa-tags", "Holodex tags", `Optional. With your own <b>Holodex</b> API key (log in at holodex.net, then Account Settings), channels Holodex tracks get tags: the stream's topic (e.g. Minecraft, Singing) and the channel's org/group. Only those channels are looked up, each once a month, plus one small request for the topics of live streams every 15 minutes at most - well within <a data-action="open-url" data-url="https://docs.holodex.net/">Holodex's API terms</a>. Nothing is sent without a key.`,
			`<div class="input-group"><input type="text" data-setting="holodex_key" value="${esc(S.draft.holodex_key || "")}" placeholder="Holodex API key (leave empty for no tags)">
			<button type="button" class="btn btn-default" data-action="test-holodex-key" title="Test key"><i class="fa fa-check"></i></button></div><div class="result" id="holodex-key-result"></div>`);
		html = html.replace(/(<fieldset><legend>YouTube monitoring<\/legend>[\s\S]*?)(<\/fieldset>)/, `$1${rowHtml}$2`);
	}
	if (p.tab === "about") {
		html = html.replace("</dl>", `<dt>Tags</dt><dd>Stream topics and channel orgs from <a data-action="open-url" data-url="https://holodex.net">Holodex</a></dd></dl>`);
	}
	return html;
};
ACTIONS["test-holodex-key"] = async () => {
	const out = $("#holodex-key-result");
	out.className = "result"; out.textContent = "Testing...";
	const r = await api().test_holodex_key(S.draft.holodex_key || "");
	out.className = "result " + (r.ok ? "ok" : "err");
	out.textContent = r.message;
};

ACTIONS["activity-toggle"] = () => {
	S.activityOpen = !activityOpen();
	try { localStorage.setItem("activityOpen", S.activityOpen ? "1" : "0"); } catch (e) { /* private mode */ }
	refreshActivity();
};

// updates from the backend
const _evtBeforeTags = window.__evt;
window.__evt = (name, data) => {
	if (name === "tags") {
		S.tags = data || { channels: {}, videos: {} };
		if (["user.followedStreams", "user.followedUpcoming", "user.followedChannels", "browse.streams", "search", "channel"].includes(S.route.name)) render(false);
		return;
	}
	_evtBeforeTags(name, data);
};

/* Holodex tags: stream topic (e.g. Minecraft, Singing) and channel org / group, only for channels
 * Holodex tracks. Chips on cards + a tag filter on the Followed pages. Backend: core/holodex.py */
"use strict";

S.tags = { channels: {}, videos: {}, mentions: {} };
S.tagFilter = "";

function prettyTag(t) {
	return String(t || "").replace(/_/g, " ").replace(/\b\w/g, c => c.toUpperCase());
}
// Groups (generations / units) come from Holodex. hololive's are shown the way the official site
// labels them (hololive.hololivepro.com/en/talents, checked 2026-11-25); every other org keeps
// Holodex's own group name - nothing else is shortened.
const OFFICIAL_GROUPS = {
	Hololive: {
		"0th Generation": "Gen 0", "1st Generation": "Gen 1", "2nd Generation": "Gen 2", "GAMERS": "hololive GAMERS",
		"3rd Generation (Fantasy)": "Gen 3", "4th Generation (holoForce)": "Gen 4", "5th Generation (holoFive)": "Gen 5",
		"6th Generation -holoX-": "Secret Society holoX",
		"Indonesia 1st Gen (AREA 15)": "AREA15", "Indonesia 2nd Gen (holoro)": "holoro", "Indonesia 3rd Gen (holoh3ro)": "holoh3ro",
		"English -Myth-": "Myth", "English -Promise-": "Promise", "English -Advent-": "Advent", "English -Justice-": "Justice",
		"DEV_IS ReGLOSS": "ReGLOSS", "DEV_IS FLOW GLOW": "FLOW GLOW",
	},
};
// Holodex buckets that aren't groups: "Official" = brand channels (hololive English, holoAN, ...),
// "Misc" = the card game / hololive Dreams channels
const HIDDEN_GROUPS = { Hololive: ["Official", "Misc"] };

// the group of a YouTube channel id: {key (org + Holodex name: the filter value), value (Holodex name),
// label (shown), sort, org} or null. Without Holodex's sort key a group goes after the others.
function channelGroup(cid) {
	const ch = cid && S.tags.channels[cid];
	if (!ch || !ch.suborg || (HIDDEN_GROUPS[ch.org] || []).includes(ch.suborg)) return null;
	return { key: `${ch.org || ""} › ${ch.suborg}`, value: ch.suborg, label: (OFFICIAL_GROUPS[ch.org] || {})[ch.suborg] || ch.suborg,
		sort: ch.sort || "~" + ch.suborg, org: ch.org };
}
// the YouTube channel behind a stream - also for a talent's streams on other platforms
function ytIdOf(s) {
	const k = (s && s.channel_key) || "";
	if (k.startsWith("youtube:")) return k.slice(8);
	return s && s.provider === "youtube" ? s.channel_id : null;
}
function groupTag(cid) {
	const g = channelGroup(cid);
	return g && { kind: "group", value: g.key, label: g.label, full: g.value, org: g.org };
}
function streamTags(s) {
	// org + group also for a talent's streams on other platforms (their YouTube channel's)
	const cid = s && ytIdOf(s);
	if (!cid) return [];
	const out = [];
	const topic = s.provider === "youtube" && s.video_id && S.tags.videos[s.video_id];
	if (topic) out.push({ kind: "topic", value: topic, label: prettyTag(topic) });
	const ch = S.tags.channels[cid];
	if (ch && ch.org) out.push({ kind: "org", value: ch.org, label: ch.org });
	const g = groupTag(cid);
	if (g) out.push(g);
	return out;
}
function channelTags(c) {
	const ch = c && c.provider === "youtube" && S.tags.channels[c.id];
	if (!ch) return [];
	return [ch.org && { kind: "org", value: ch.org, label: ch.org }, groupTag(c.id)].filter(Boolean);
}
function tagChips(tags) {
	if (!tags.length) return "";
	return `<div class="tag-row">${tags.map(t => `<span class="tag-chip tag-${t.kind}" data-action="tag-filter" data-value="${esc(t.kind + ":" + t.value)}" title="${t.full && t.full !== t.label ? esc(t.full) + " - " : ""}Show only ${esc(t.label)}">${esc(t.label)}</span>`).join("")}</div>`;
}
function matchesTagFilter(tags) {
	if (!S.tagFilter) return true;
	return tags.some(t => t.kind + ":" + t.value === S.tagFilter);
}

// chips on stream cards and channel items
const _streamItemNoTags = streamItem;
streamItem = function (s) {
	const html = _streamItemNoTags(s);
	// the group is on the card's company band (orgs.js) when that's shown
	const chips = tagChips(streamTags(s).filter(t => t.kind !== "group" || S.settings.org_frames === false || !orgFrame(s)));
	return chips ? html.replace(/<\/li>\s*$/, () => chips + "</li>") : html;       // a function: tag names with $ stay as they are
};
const _channelItemNoTags = channelItem;
channelItem = function (c, opts) {
	const html = _channelItemNoTags(c, opts);
	// grouped Followed Channels page: org + group are the section headings
	const grouped = S.route.name === "user.followedChannels" && S.channelGroups && !(opts && opts.search);
	const chips = tagChips(channelTags(c).filter(t => !grouped || t.kind === "topic"));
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
		${opts.map(([k, t]) => `<option value="${esc(k)}" ${S.tagFilter === k ? "selected" : ""}>${t.kind === "topic" ? "Topic" : t.kind === "org" ? "Org" : "Group"}: ${esc(t.kind === "group" && t.org ? t.org + " › " + t.label : t.label)}</option>`).join("")}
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
		// org + group at the top, topic chip under the title
		const org = orgOf(s, S.wiki[channelKeyOf(s)] || null), g = channelGroup(ytIdOf(s));
		if (org || g) {
			card.querySelector("header").insertAdjacentHTML("afterend", `<div class="hover-org"><i class="fa fa-sitemap"></i>${esc(org || g.org || "")}${g ? ` <span>›</span> <b title="${esc(g.value)}">${esc(g.label)}</b>` : ""}</div>`);
		}
		const chips = tagChips(streamTags(s).filter(t => t.kind === "topic"));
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

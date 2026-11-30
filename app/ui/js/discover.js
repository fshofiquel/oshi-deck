/* Finding more of your talents: channels they have that you don't follow yet (core/sources/newchannels.py)
 * - a panel at the top of Followed > Channels with Follow / Dismiss. */
"use strict";

S.newChannels = [];
S.newChannelErrors = {};     // key -> why following it failed
S.newChannelsOpen = false;

function newChannelsPanel() {
	const list = S.newChannels || [];
	if (!list.length) return "";
	const shown = S.newChannelsOpen ? list : list.slice(0, 4);
	const rows = shown.map(c => {
		const where = providerName(c.provider);
		const handle = c.handle || c.channel_id || "";
		return `<li class="nc-row">
			<i class="fa ${providerIcon(c.provider)}"></i>
			<span class="nc-text"><b>${esc(c.name || c.talent)}</b> on ${where}
				<a data-action="open-url" data-url="${esc(c.url)}" title="${esc(c.url)}">${esc(handle)}</a></span>
			<button type="button" class="btn btn-success icon-and-text small" data-action="nc-follow" data-key="${esc(c.key)}"><i class="fa fa-heart-o"></i>Follow</button>
			<button type="button" class="btn btn-default small" data-action="nc-dismiss" data-key="${esc(c.key)}" title="Not interested - don't show it again"><i class="fa fa-times"></i></button>
			${S.newChannelErrors[c.key] ? `<div class="nc-error"><i class="fa fa-exclamation-triangle"></i> ${esc(S.newChannelErrors[c.key])}</div>` : ""}
		</li>`;
	}).join("");
	const more = list.length > 4 ? `<a class="nc-more" data-action="nc-toggle">${S.newChannelsOpen ? "Show fewer" : `Show all ${list.length}`}</a>` : "";
	const all = list.length > 1 ? `<button type="button" class="btn btn-success icon-and-text small nc-all" data-action="nc-follow-all" ${S.ncBusy ? "disabled" : ""}><i class="fa fa-heart"></i>${S.ncBusy ? esc(S.ncBusy) : `Follow all ${list.length}`}</button>` : "";
	return `<section class="new-channels"><h3><i class="fa fa-plus-circle"></i> New channels of talents you follow <small>${list.length}</small>${all}</h3>
		<p class="nc-hint">From their VTuber wiki and official pages - channels you don't follow yet (e.g. a Twitch channel next to their YouTube one).</p>
		<ul>${rows}</ul>${more}</section>`;
}

const _renderChannelsNoNew = ROUTES["user.followedChannels"];
ROUTES["user.followedChannels"] = function (p) {
	const html = _renderChannelsNoNew(p);
	const panel = newChannelsPanel();
	return panel ? html.replace(/<\/header>/, () => "</header>" + panel) : html;
};

Object.assign(ACTIONS, {
	"nc-follow": async el => {
		el.disabled = true;
		const r = await api().follow_new_channel(el.dataset.key);
		if (r.ok) {
			S.follows = r.follows || S.follows;
			S.newChannels = r.new_channels || S.newChannels.filter(c => c.key !== el.dataset.key);
			delete S.newChannelErrors[el.dataset.key];
			toast(`Following ${(r.entry && r.entry.name) || "the channel"}`);
			if (typeof S.talentAccounts !== "undefined") { try { S.talentAccounts = (await api().talent_accounts()) || S.talentAccounts; } catch (e) { /* later */ } }
		} else {
			S.newChannelErrors[el.dataset.key] = r.message || "Couldn't follow it";
		}
		render(false);
	},
	"nc-dismiss": async el => {
		S.newChannels = (await api().dismiss_new_channel(el.dataset.key)) || [];
		render(false);
	},
	"nc-toggle": () => { S.newChannelsOpen = !S.newChannelsOpen; render(false); },
	"nc-follow-all": async () => {
		if (S.ncBusy) return;
		const keys = (S.newChannels || []).map(c => c.key);
		let ok = 0;
		try {
		for (let i = 0; i < keys.length; i++) {
			S.ncBusy = `Following ${i + 1} of ${keys.length}...`;
			render(false);
			try {
				const r = await api().follow_new_channel(keys[i]);
				if (r.ok) { ok++; S.follows = r.follows || S.follows; delete S.newChannelErrors[keys[i]]; if (r.new_channels) S.newChannels = r.new_channels; }
				else S.newChannelErrors[keys[i]] = r.message || "Couldn't follow it";
			} catch (e) { S.newChannelErrors[keys[i]] = "Couldn't follow it"; }
		}
		} finally {
			S.ncBusy = null;
		}
		const failed = keys.length - ok;
		toast(failed ? `Followed ${ok} - ${failed} couldn't be followed (see the list)` : `Followed all ${ok}`);
		render(false);
	},
});

// Settings > Notifications
const _renderSettingsNoDiscover = ROUTES["settings"];
ROUTES["settings"] = function (p) {
	let html = _renderSettingsNoDiscover(p);
	if (p.tab === "notifications") {
		html += `<fieldset><legend>Talents</legend>${row("fa-plus-circle", "New channels", "When a talent you follow turns out to have a channel you don't follow (e.g. they started streaming on Twitch). Checked weekly from their VTuber wiki and official pages; the list is at the top of Followed &rsaquo; Talents.",
			chk("notify_new_channels", "Notify me about new channels of talents I follow"))}</fieldset>`;
	}
	return html;
};

async function loadNewChannels() {
	try { S.newChannels = (await api().new_channels()) || []; } catch (e) { /* backend not ready */ }
	if (S.route.name === "user.followedChannels") render(false);
}
const _evtBeforeDiscover = window.__evt;
window.__evt = (name, data) => {
	if (name === "newchannels") {
		S.newChannels = data || [];
		if (S.route.name === "user.followedChannels") render(false);
		return _evtBeforeDiscover(name, data);         // talentlink.js / talentpage.js listen too
	}
	_evtBeforeDiscover(name, data);
	if (name === "monitor" && !S._newChannelsAsked) { S._newChannelsAsked = true; loadNewChannels(); }
};

// Settings > Notifications: community posts
const _renderSettingsNoPosts = ROUTES["settings"];
ROUTES["settings"] = function (p) {
	let html = _renderSettingsNoPosts(p);
	if (p.tab === "notifications") {
		html += `<fieldset><legend>Posts</legend>${row("fa-comment", "YouTube community posts", "New posts of the channels you follow (Posts page). Members-only posts need your YouTube sign-in and a membership.",
			chk("notify_members_posts", "Notify me about members-only posts") + chk("notify_posts", "Notify me about all new community posts (grouped)"))}</fieldset>`;
	}
	return html;
};

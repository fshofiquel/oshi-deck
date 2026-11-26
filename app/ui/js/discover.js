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
		const where = c.provider === "twitch" ? "Twitch" : "YouTube";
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
		html += `<fieldset><legend>Talents</legend>${row("fa-plus-circle", "New channels", "When a talent you follow turns out to have a channel you don't follow (e.g. they started streaming on Twitch). Checked weekly from their VTuber wiki and official pages; the list is at the top of Followed &rsaquo; Channels.",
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
		return;
	}
	_evtBeforeDiscover(name, data);
	if (name === "monitor" && !S._newChannelsAsked) { S._newChannelsAsked = true; loadNewChannels(); }
};

/* ------------------------------------------------------------------ Tweets
 * The followed talents' own tweets (core/sources/tweets.py, via your X sign-in + gallery-dl).
 * Off until switched on here; reads slowly on purpose. */
S.tweets = { list: null, activity: null, org: "", loadedAt: 0 };

function tweetAgo(ts) {
	const s = Math.max(0, Date.now() / 1000 - ts);
	if (s < 3600) return Math.max(1, Math.round(s / 60)) + "m";
	if (s < 86400) return Math.round(s / 3600) + "h";
	return Math.round(s / 86400) + "d";
}
function tweetText(t) {
	// links clickable, the rest as plain text
	return esc(t || "").replace(/https?:\/\/[^\s<]+?(?=&quot;|&#39;|[\s<]|$)/g, u => `<a data-action="open-url" data-url="${u}">${u.replace(/^https?:\/\//, "").slice(0, 40)}${u.length > 48 ? "..." : ""}</a>`).replace(/\n/g, "<br>");
}
function tweetOrg(t) { return (S.tags.channels[(t.key || "").split(":")[1]] || {}).org || ""; }
function tweetCard(t) {
	const key = t.key || "";
	const f = followOf(key) || {};
	const av = typeof avatarFor === "function" ? avatarFor(key, f.avatar) : f.avatar;
	const name = t.name || f.name || t.handle;
	const logo = typeof talentLogoImg === "function" ? talentLogoImg(key, name, "tw-logo") : "";
	const media = (t.media || []).slice(0, 4);
	const grid = media.length ? `<div class="tw-media n${media.length}">${media.map(u =>
		`<div class="tw-m"><img src="${esc(u)}" alt="" loading="lazy" referrerpolicy="no-referrer"></div>`).join("")}</div>` : "";
	const quote = t.quote && (t.quote.text || t.quote.handle)
		? `<div class="tw-quote">${t.quote.handle ? `<div class="tw-qh">@${esc(t.quote.handle)}</div>` : ""}<div>${tweetText(t.quote.text)}</div></div>` : "";
	return `<li class="tweet" data-action="open-url" data-url="${esc(t.url)}" title="Open on X">
		<div class="tw-left">${av ? `<img class="tw-av" src="${esc(av)}" alt="" referrerpolicy="no-referrer">` : `<div class="tw-av"></div>`}</div>
		<div class="tw-body">
			<div class="tw-head">
				<span class="tw-name">${esc(name)}</span>${logo}
				<span class="tw-meta">@${esc(t.handle)} &middot; <span title="${esc(fmtDate(t.date))}">${tweetAgo(t.date)}</span></span>
				<i class="fa fa-twitter tw-x"></i>
			</div>
			${t.is_reply && t.reply_to ? `<div class="tw-reply"><i class="fa fa-reply"></i> Replying to @${esc(t.reply_to)}</div>` : ""}
			<div class="tw-text">${tweetText(t.text)}</div>
			${quote}${grid}
		</div></li>`;
}
function tweetDay(ts) {
	const d = new Date(ts * 1000), t = new Date();
	const day = x => new Date(x.getFullYear(), x.getMonth(), x.getDate()).getTime();
	const diff = Math.round((day(t) - day(d)) / 86400000);
	if (diff === 0) return "Today";
	if (diff === 1) return "Yesterday";
	return d.toLocaleDateString(undefined, { weekday: "short", day: "numeric", month: "short" });
}

async function loadTweets(force) {
	if (!force && Date.now() - S.tweets.loadedAt < 30000) return;
	S.tweets.loadedAt = Date.now();
	try {
		const [list, activity] = await Promise.all([api().tweets(null), api().tweets_activity()]);
		S.tweets.list = list || [];
		S.tweets.activity = activity;
	} catch (e) { S.tweets.list = S.tweets.list || []; }
	if (S.route.name === "tweets") render(false);
}

function tweetStatus(a) {
	a = a || {};
	return `<p class="tw-status">${a.error ? `<i class="fa fa-exclamation-triangle"></i> ${esc(a.error)}`
		: `${a.done || 0} of ${a.total || 0} accounts read${a.busy ? " - reading..." : ""} &middot; ${a.found || 0} tweets`}</p>`;
}

function renderTweets() {
	loadTweets(false);
	const on = !!S.settings.tweets_enabled, signed = !!S.xSignedIn;
	const head = `<header><h2>Tweets</h2>${quickBar(
		(on ? `<div class="check-box ${S.settings.tweets_replies ? "checked" : ""}" data-action="tw-replies" title="Also their replies to other people"><i></i><div><div>Replies to others</div></div></div>` : "")
		+ `<button type="button" class="btn btn-default" data-action="tw-refresh" title="Refresh"><i class="fa fa-refresh"></i></button>`)}</header>`;
	if (!on || !signed) {
		return head + `<section class="tw-intro">
			<p>The <b>own tweets</b> of the talents you follow (no retweets; quote tweets and their threads included), newest first.</p>
			<p>It reads X <b>through the X account you sign in with here</b>. X doesn't officially allow this, so it goes slowly on purpose
			(one account about every 25 s, each about every 3 hours, a 15-minute pause if X pushes back) - still, <b>use a spare X account</b>,
			not your main one. Their X accounts come from their VTuber wiki / official pages.</p>
			<div class="tw-steps">
				${signed ? `<span class="result ok"><i class="fa fa-check"></i> Signed in to X</span>`
					: `<button type="button" class="btn btn-primary icon-and-text" data-action="x-login"><i class="fa fa-sign-in"></i>1. Sign in to X</button>`}
				<button type="button" class="btn ${on ? "btn-success" : "btn-default"} icon-and-text" data-action="tw-enable" ${signed ? "" : "disabled"}>
					<i class="fa fa-power-off"></i>${on ? "On" : "2. Turn the tweet feed on"}</button>
			</div></section>`;
	}
	const status = tweetStatus(S.tweets.activity || {});
	let list = S.tweets.list;
	if (list === null) return head + `<div class="tw-wrap">${status}<div class="loading-big"><span class="spinner"></span></div></div>`;
	// newest first, always (the backend sorts too - this keeps the page right whatever order data arrives in)
	list = list.slice().sort((a, b) => (b.date || 0) - (a.date || 0) || String(b.id).localeCompare(String(a.id)));
	const counts = {};
	list.forEach(t => { const o = tweetOrg(t); if (o) counts[o] = (counts[o] || 0) + 1; });
	const chips = Object.keys(counts).length > 1 ? `<div class="tw-chips">
		<button type="button" class="tw-chip ${S.tweets.org ? "" : "on"}" data-action="tw-org" data-org="">All <small>${list.length}</small></button>
		${Object.keys(counts).sort().map(o => `<button type="button" class="tw-chip ${S.tweets.org === o ? "on" : ""}" data-action="tw-org" data-org="${esc(o)}">${esc(o)} <small>${counts[o]}</small></button>`).join("")}
	</div>` : "";
	if (S.tweets.org) list = list.filter(t => tweetOrg(t) === S.tweets.org);
	let html = "", day = "";
	for (const t of list) {
		const d = tweetDay(t.date || 0);
		if (d !== day) { html += `<li class="tw-day">${esc(d)}</li>`; day = d; }
		html += tweetCard(t);
	}
	const body = list.length ? `<ul class="tweets">${html}</ul>`
		: `<p class="cal-empty">No tweets yet - the first ones show up as accounts are read (it's slow on purpose).</p>`;
	return head + `<div class="tw-wrap">${chips}${status}${body}</div>`;
}
ROUTES["tweets"] = renderTweets;

Object.assign(ACTIONS, {
	"tw-enable": async () => { S.settings = await api().save_settings({ tweets_enabled: !S.settings.tweets_enabled }); loadTweets(true); render(false); },
	"tw-replies": async () => { S.settings = await api().save_settings({ tweets_replies: !S.settings.tweets_replies }); render(false); },
	"tw-refresh": () => loadTweets(true),
	"tw-org": el => { S.tweets.org = el.dataset.org || ""; render(false); },
});
document.addEventListener("change", e => {
	if (e.target.matches("[data-tw-org]")) { S.tweets.org = e.target.value; render(false); }
});
const _evtBeforeTweets = window.__evt;
window.__evt = (name, data) => {
	if (name === "tweets") { if (S.route.name === "tweets") loadTweets(true); return; }
	if (name === "tweets-activity") {
		const had = S.tweets.activity;
		S.tweets.activity = data;
		const line = document.querySelector(".tw-status");
		if (S.route.name === "tweets" && line && had && !!had.enabled === !!(data && data.enabled)) line.outerHTML = tweetStatus(data);
		else if (S.route.name === "tweets") render(false);
		return;
	}
	_evtBeforeTweets(name, data);
	if (name === "x-account" && S.route.name === "tweets") render(false);
};

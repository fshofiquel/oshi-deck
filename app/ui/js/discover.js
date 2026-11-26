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
		return;
	}
	_evtBeforeDiscover(name, data);
	if (name === "monitor" && !S._newChannelsAsked) { S._newChannelsAsked = true; loadNewChannels(); }
};

/* ------------------------------------------------------------------- Posts
 * One feed: the followed talents' own tweets (core/sources/tweets.py, via your X sign-in + gallery-dl,
 * off until switched on) and their YouTube community posts (core/sources/posts.py, members-only ones
 * too with your YouTube sign-in). Newest first, day headings, source + company chips. */
S.tweets = { list: null, posts: null, activity: null, pactivity: null, org: "", src: "", loadedAt: 0 };
S.translations = {};         // post id -> "busy" | {text, source} | {error}
S.feedById = {};
// Translate button: X's language tag when it has one; otherwise text in a non-Latin script
const NO_TRANSLATE = new Set(["en", "und", "zxx", "qme", "qam", "qht", "qst", "art"]);
// posts without a language tag (YouTube posts, tweets saved before 1.26): non-Latin script, or Latin
// text that doesn't read as English (Indonesian, Spanish...) - judged by common words
const EN_WORDS = new Set(("the and is are to you i a of in it for on with this that my we be will was have "
	+ "your me so at just thank thanks today stream tonight tomorrow everyone see what can do not but all "
	+ "from about love here how its it's i'm im don't dont come watch new happy birthday now live hour hours "
	+ "day days has had started up wake give us our only left like or something check show oh wow we're very "
	+ "much more one two last first time going get got let let's lets who when where why there they them he "
	+ "she his her if out no yes good morning night play playing game hurry remain remains").split(" "));
const ID_WORDS = new Set(("yang dan di ini itu aku kamu untuk dengan ada nanti jam hari sudah belum aja "
	+ "lagi juga kalian terima kasih semua mau bisa jangan banget dong sama ke dari buat kita gak nggak "
	+ "tidak akan malam besok siang selamat").split(" "));
function looksEnglish(text) {
	const words = (text.toLowerCase().replace(/https?:\/\/\S+|[@#]\S+/g, " ").match(/\p{L}[\p{L}']*/gu) || []);
	let en = 0, id = 0;
	for (const w of words) { if (EN_WORDS.has(w)) en++; if (ID_WORDS.has(w)) id++; }
	if (id >= 2 && id >= en) return false;
	if (words.length < 6) return id === 0;                   // too little to tell: only with Indonesian words
	return en / words.length >= 0.12;
}
function needsTranslate(p) {
	if (!p.text || !p.text.trim()) return false;
	if (p.lang) return !NO_TRANSLATE.has(p.lang);
	if (/(?!\p{Script=Latin})(?!\p{Script=Common})(?!\p{Script=Inherited})\p{L}/u.test(p.text)) return true;
	return !looksEnglish(p.text);
}
function langName(code) {
	try { return new Intl.DisplayNames(["en"], { type: "language" }).of(code) || code; } catch (e) { return code || "another language"; }
}
function translateBox(p) {
	const t = S.translations[p.id];
	if (t && t.text && t.source === "en") {
		return `<div class="tw-tr-link">This post is already in English <a data-action="post-tr-hide" data-id="${esc(p.id)}">OK</a></div>`;
	}
	if (t && t.text) {
		return `<div class="tw-tr"><div class="tw-tr-h"><i class="fa fa-language"></i> Translated from ${esc(langName(t.source))}
			<a data-action="post-tr-hide" data-id="${esc(p.id)}">Hide</a></div>${tweetText(t.text)}</div>`;
	}
	if (!needsTranslate(p)) return "";
	if (t === "busy") return `<div class="tw-tr-link busy"><i class="fa fa-spinner fa-spin"></i> Translating...</div>`;
	const err = t && t.error ? `<span class="tw-tr-err">${esc(t.error)} - <a data-action="open-url" data-url="${esc("https://translate.google.com/?sl=auto&tl=en&op=translate&text=" + encodeURIComponent(p.text.slice(0, 4000)))}">open in Google Translate</a></span>` : "";
	return `<div class="tw-tr-link"><a data-action="post-translate" data-id="${esc(p.id)}"><i class="fa fa-language"></i> Translate</a>${err}</div>`;
}          // space id -> live | upcoming | ended (core/sources/spaces.py)
const SPACE_LINK = /(?:x|twitter)\.com\/i\/spaces\/([A-Za-z0-9]{6,})/i;
function spaceBox(p) {
	const m = p.kind === "x" && SPACE_LINK.exec(p.text || "");
	if (!m) return "";
	const sid = m[1], st = S.spaceStates[sid];
	const label = st === "live" ? "Live now" : st === "upcoming" ? "Scheduled" : st === "ended" ? "Ended" : "X Space";
	return `<div class="post-space ${esc(st || "")}"><i class="fa fa-microphone"></i> <b>${esc(label)}</b> <span>X Space</span>
		${st === "live" ? `<button type="button" class="btn btn-success small" data-action="space-listen" data-sid="${esc(sid)}" data-name="${esc(p.name || "")}"><i class="fa fa-headphones"></i> Listen</button>` : ""}</div>`;
}

function tweetAgo(ts) {
	const s = Math.max(0, Date.now() / 1000 - ts);
	if (s < 3600) return Math.max(1, Math.round(s / 60)) + "m";
	if (s < 86400) return Math.round(s / 3600) + "h";
	return Math.round(s / 86400) + "d";
}
function tweetText(t) {
	// links clickable, the rest as plain text (escaped first)
	return esc(t || "").replace(/https?:\/\/[^\s<]+?(?=&quot;|&#39;|[\s<]|$)/g, u => `<a data-action="open-url" data-url="${u}">${u.replace(/^https?:\/\//, "").slice(0, 40)}${u.length > 48 ? "..." : ""}</a>`).replace(/\n/g, "<br>");
}
function postOrg(p) { const k = p.key || ""; return (S.tags.channels[k.slice(k.indexOf(":") + 1)] || {}).org || ""; }
function postDay(ts) {
	const d = new Date(ts * 1000), t = new Date();
	const day = x => new Date(x.getFullYear(), x.getMonth(), x.getDate()).getTime();
	const diff = Math.round((day(t) - day(d)) / 86400000);
	if (diff === 0) return "Today";
	if (diff === 1) return "Yesterday";
	return d.toLocaleDateString(undefined, { weekday: "short", day: "numeric", month: "short" });
}
function mediaGrid(urls) {
	const list = (urls || []).slice(0, 4);
	if (!list.length) return "";
	const more = (urls || []).length > 4 ? `<span class="pm-more">+${urls.length - 4}</span>` : "";
	return `<div class="tw-media n${list.length}">${list.map((u, i) => `<div class="tw-m"><img src="${esc(u)}" alt="" loading="lazy" referrerpolicy="no-referrer">${i === 3 ? more : ""}</div>`).join("")}</div>`;
}
function pollHtml(poll) {
	if (!poll || !(poll.choices || []).length) return "";
	const rows = poll.choices.map(c => {
		const pct = typeof c.percent === "number" ? Math.max(0, Math.min(100, c.percent)) : null;
		return `<div class="pp-choice"><div class="pp-bar" style="width:${pct == null ? 0 : pct}%"></div>
			<span class="pp-text">${esc(c.text)}</span>${pct == null ? "" : `<span class="pp-pct">${Math.round(pct)}%</span>`}</div>`;
	}).join("");
	return `<div class="post-poll">${rows}${poll.total ? `<div class="pp-total">${esc(poll.total)}</div>` : ""}</div>`;
}

// one card for both kinds: {kind: "x"|"yt", key, name, handle, date, text, url, media, quote, reply, poll, video, members}
function postCard(p) {
	const f = followOf(p.key || "") || {};
	const av = typeof avatarFor === "function" ? avatarFor(p.key || "", f.avatar) : f.avatar;
	const name = p.name || f.name || p.handle || "";
	const logo = typeof talentLogoImg === "function" ? talentLogoImg(p.key || "", name, "tw-logo") : "";
	const meta = p.kind === "x" ? `@${esc(p.handle)} &middot; ` : "";
	const icon = p.kind === "x" ? `<span class="post-src x" title="A tweet on X"><i class="fa fa-twitter"></i> Tweet</span>`
		: `<span class="post-src yt" title="A YouTube community post"><i class="fa fa-youtube-play"></i> YouTube post</span>`;
	const quote = p.quote && (p.quote.text || p.quote.handle)
		? `<div class="tw-quote">${p.quote.handle ? `<div class="tw-qh">@${esc(p.quote.handle)}</div>` : ""}<div>${tweetText(p.quote.text)}</div></div>` : "";
	const video = p.video && p.video.id ? `<div class="post-video" data-action="open-url" data-url="${esc("https://www.youtube.com/watch?v=" + p.video.id)}">
		<img src="${esc("https://i.ytimg.com/vi/" + p.video.id + "/mqdefault.jpg")}" alt="" loading="lazy"><span><i class="fa fa-play-circle"></i> ${esc(p.video.title || "Video")}</span></div>` : "";
	return `<li class="tweet src-${p.kind} ${p.members ? "members" : ""}" data-action="open-url" data-url="${esc(p.url)}" title="${p.kind === "x" ? "Open on X" : "Open on YouTube"}">
		<div class="tw-left">${av ? `<img class="tw-av" src="${esc(av)}" alt="" referrerpolicy="no-referrer">` : `<div class="tw-av"></div>`}</div>
		<div class="tw-body">
			<div class="tw-head">
				<span class="tw-name">${esc(name)}</span>${logo}
				${p.members ? `<span class="post-members" title="Members-only post"><i class="fa fa-star"></i> Members</span>` : ""}
				<span class="tw-meta">${meta}<span title="${esc(fmtDate(p.date))}">${tweetAgo(p.date)}</span></span>
				${icon}
			</div>
			${p.reply ? `<div class="tw-reply"><i class="fa fa-reply"></i> Replying to @${esc(p.reply)}</div>` : ""}
			<div class="tw-text">${tweetText(p.text)}</div>
			${translateBox(p)}${spaceBox(p)}${quote}${pollHtml(p.poll)}${video}${mediaGrid(p.media)}
		</div></li>`;
}

function feedItems() {
	const tweets = (S.tweets.list || []).map(t => ({ kind: "x", key: t.key, name: t.name, handle: t.handle, date: t.date || 0, id: "x" + t.id,
		text: t.text, url: t.url, media: t.media, quote: t.quote, reply: t.is_reply ? t.reply_to : null, lang: t.lang || "" }));
	const posts = (S.tweets.posts || []).map(p => ({ kind: "yt", key: p.key, name: p.channel, date: p.date || 0, id: "y" + p.id,
		text: p.text, url: p.url, media: p.images, poll: p.poll, video: p.video, members: !!p.members_only }));
	const all = tweets.concat(posts).sort((a, b) => b.date - a.date || String(b.id).localeCompare(String(a.id)));
	S.feedById = Object.fromEntries(all.map(p => [p.id, p]));
	return all;
}

async function loadTweets(force) {
	if (!force && Date.now() - S.tweets.loadedAt < 30000) return;
	S.tweets.loadedAt = Date.now();
	try {
		const [list, posts, activity, pactivity, spaces] = await Promise.all([api().tweets(null), api().posts(), api().tweets_activity(), api().posts_activity(), api().space_states()]);
		S.spaceStates = spaces || {};
		S.tweets.list = list || [];
		S.tweets.posts = posts || [];
		S.tweets.activity = activity;
		S.tweets.pactivity = pactivity;
	} catch (e) { S.tweets.list = S.tweets.list || []; S.tweets.posts = S.tweets.posts || []; }
	if (S.route.name === "tweets") render(false);
}
function tweetStatus(a) {
	a = a || {};
	const p = S.tweets.pactivity || {};
	const yt = `YouTube: ${p.done || 0} of ${p.total || 0} channels${p.busy ? " - reading..." : ""}${p.signed_in === false ? ` (signed out - members-only posts need your YouTube sign-in)` : ""}`;
	const x = !a.enabled ? "X: off" : a.error ? `<i class="fa fa-exclamation-triangle"></i> X: ${esc(a.error)}`
		: `X: ${a.done || 0} of ${a.total || 0} accounts${a.busy ? " - reading..." : ""}`;
	return `<p class="tw-status">${yt} &middot; ${x}</p>`;
}

function renderTweets() {
	loadTweets(false);
	const on = !!S.settings.tweets_enabled, signed = !!S.xSignedIn;
	const head = `<header><h2>Posts</h2>${quickBar(
		(on ? `<div class="check-box ${S.settings.tweets_replies ? "checked" : ""}" data-action="tw-replies" title="Also their replies to other people on X"><i></i><div><div>X replies to others</div></div></div>` : "")
		+ `<button type="button" class="btn btn-default" data-action="tw-refresh" title="Refresh"><i class="fa fa-refresh"></i></button>`)}</header>`;
	// tweets aren't set up: a small banner (YouTube posts show anyway)
	const banner = on && signed ? "" : `<section class="tw-intro small">
		<p><i class="fa fa-twitter"></i> <b>Tweets</b> can join this feed too: it reads X <b>through the X account you sign in with</b>,
		slowly on purpose - X doesn't officially allow this, so <b>use a spare X account</b>.</p>
		<div class="tw-steps">
			${signed ? `<span class="result ok"><i class="fa fa-check"></i> Signed in to X</span>`
				: `<button type="button" class="btn btn-primary icon-and-text small" data-action="x-login"><i class="fa fa-sign-in"></i>1. Sign in to X</button>`}
			<button type="button" class="btn ${on ? "btn-success" : "btn-default"} icon-and-text small" data-action="tw-enable" ${signed ? "" : "disabled"}>
				<i class="fa fa-power-off"></i>${on ? "Tweets on" : "2. Turn tweets on"}</button>
		</div></section>`;
	const status = tweetStatus(S.tweets.activity || {});
	if (S.tweets.posts === null) return head + `<div class="tw-wrap">${banner}${status}<div class="loading-big"><span class="spinner"></span></div></div>`;
	let list = feedItems();
	const src = S.tweets.src;
	const nX = list.filter(p => p.kind === "x").length, nY = list.filter(p => p.kind === "yt").length, nM = list.filter(p => p.members).length;
	const srcChip = (id, label, n, icon) => `<button type="button" class="tw-chip ${src === id ? "on" : ""}" data-action="tw-src" data-src="${id}">${icon ? `<i class="fa ${icon}"></i> ` : ""}${label} <small>${n}</small></button>`;
	const srcChips = `<div class="tw-chips">${srcChip("", "All", list.length)}${srcChip("yt", "YouTube", nY, "fa-youtube-play")}${srcChip("x", "X", nX, "fa-twitter")}${nM ? srcChip("members", "Members-only", nM, "fa-star") : ""}</div>`;
	if (src === "x" || src === "yt") list = list.filter(p => p.kind === src);
	if (src === "members") list = list.filter(p => p.members);
	const counts = {};
	list.forEach(p => { const o = postOrg(p); if (o) counts[o] = (counts[o] || 0) + 1; });
	const orgChips = Object.keys(counts).length > 1 ? `<div class="tw-chips orgs">
		<button type="button" class="tw-chip ${S.tweets.org ? "" : "on"}" data-action="tw-org" data-org="">All companies</button>
		${Object.keys(counts).sort().map(o => `<button type="button" class="tw-chip ${S.tweets.org === o ? "on" : ""}" data-action="tw-org" data-org="${esc(o)}">${esc(o)} <small>${counts[o]}</small></button>`).join("")}
	</div>` : "";
	if (S.tweets.org) list = list.filter(p => postOrg(p) === S.tweets.org);
	let html = "", day = "";
	for (const p of list.slice(0, 400)) {
		const d = postDay(p.date || 0);
		if (d !== day) { html += `<li class="tw-day">${esc(d)}</li>`; day = d; }
		html += postCard(p);
	}
	const body = list.length ? `<ul class="tweets">${html}</ul>`
		: `<p class="cal-empty">Nothing yet - posts show up as channels are read (a channel every few seconds; tweets slower on purpose).</p>`;
	return head + `<div class="tw-wrap">${banner}${srcChips}${orgChips}${status}${body}</div>`;
}
ROUTES["tweets"] = renderTweets;

Object.assign(ACTIONS, {
	"tw-enable": async () => { S.settings = await api().save_settings({ tweets_enabled: !S.settings.tweets_enabled }); loadTweets(true); render(false); },
	"tw-replies": async () => { S.settings = await api().save_settings({ tweets_replies: !S.settings.tweets_replies }); render(false); },
	"tw-refresh": () => loadTweets(true),
	"tw-org": el => { S.tweets.org = el.dataset.org || ""; render(false); },
	"tw-src": el => { S.tweets.src = el.dataset.src || ""; render(false); },
	"post-translate": async el => {
		const id = el.dataset.id, p = S.feedById[id];
		if (!p || S.translations[id] === "busy") return;
		S.translations[id] = "busy";
		render(false);
		let r;
		try { r = await api().translate_text(p.text); } catch (e) { r = { ok: false, error: "Translation failed" }; }
		S.translations[id] = r && r.ok ? { text: r.text, source: r.source } : { error: (r && r.error) || "Translation failed" };
		if (S.route.name === "tweets") render(false);
	},
	"post-tr-hide": el => { delete S.translations[el.dataset.id]; render(false); },
	"space-listen": el => launch({ key: "x:space:" + el.dataset.sid, provider: "x", status: "live",
		url: "https://x.com/i/spaces/" + el.dataset.sid, channel: el.dataset.name || "X Space", title: "X Space" }),
});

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

const _evtBeforeTweets = window.__evt;
window.__evt = (name, data) => {
	if (name === "tweets" || name === "posts") { S.tweets.loadedAt = 0; if (S.route.name === "tweets") loadTweets(true); return; }
	if (name === "spaces") { S.spaceStates = data || {}; if (S.route.name === "tweets") render(false); return; }
	if (name === "tweets-activity" || name === "posts-activity") {
		if (name === "tweets-activity") S.tweets.activity = data; else S.tweets.pactivity = data;
		const line = document.querySelector(".tw-status");
		if (S.route.name === "tweets" && line) line.outerHTML = tweetStatus(S.tweets.activity || {});
		return;
	}
	_evtBeforeTweets(name, data);
	if (name === "x-account" && S.route.name === "tweets") render(false);
};

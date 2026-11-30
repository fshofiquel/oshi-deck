/* Posts feed, drawing one post: translate button, Spaces links, media grid, quotes, polls, videos,
 * counts, threads, and the source chips. Used by the Posts page (feed.js) and the talent page. */
"use strict";


/* ------------------------------------------------------------ translate */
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
		return `<div class="fd-tr-link">This post is already in English <a data-action="post-tr-hide" data-id="${esc(p.id)}">OK</a></div>`;
	}
	if (t && t.text) {
		return `<div class="fd-tr"><div class="fd-tr-h"><i class="fa fa-language"></i> Translated from ${esc(langName(t.source))}${t.by ? ` by ${esc(t.by)}` : ""}
			<a data-action="post-tr-hide" data-id="${esc(p.id)}">Hide</a></div>${tweetText(t.text)}</div>`;
	}
	if (!needsTranslate(p)) return "";
	const gt = "https://translate.google.com/?sl=auto&tl=en&op=translate&text=" + encodeURIComponent(p.text.slice(0, 4000));
	// no DeepL key: the post opens in Google Translate in the browser (nothing is sent from the app)
	if (!(S.settings.deepl_key || "").trim()) {
		return `<div class="fd-tr-link"><a data-action="open-url" data-url="${esc(gt)}" title="Opens Google Translate in your browser - add a free DeepL key in Settings > Accounts & keys to translate right here"><i class="fa fa-language"></i> Translate <i class="fa fa-external-link"></i></a></div>`;
	}
	if (t === "busy") return `<div class="fd-tr-link busy"><i class="fa fa-spinner fa-spin"></i> Translating...</div>`;
	const err = t && t.error ? `<span class="fd-tr-err">${esc(t.error)} - <a data-action="open-url" data-url="${esc(gt)}">open in Google Translate</a></span>` : "";
	return `<div class="fd-tr-link"><a data-action="post-translate" data-id="${esc(p.id)}"><i class="fa fa-language"></i> Translate</a>${err}</div>`;
}

/* ------------------------------------------------------------ small pieces */
const SPACE_LINK = /(?:x|twitter)\.com\/i\/spaces\/([A-Za-z0-9]{6,})/i;
function spaceBox(p) {
	const m = p.kind === "x" && SPACE_LINK.exec(p.text || "");
	if (!m) return "";
	const sid = m[1], st = S.spaceStates[sid];
	const label = st === "live" ? "Live now" : st === "upcoming" ? "Scheduled" : st === "ended" ? "Ended" : "X Space";
	return `<div class="fd-space ${esc(st || "")}"><i class="fa fa-microphone"></i> <b>${esc(label)}</b> <span>X Space</span>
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
function fmtCount(n) {
	if (n >= 1e6) return (n / 1e6).toFixed(n >= 1e7 ? 0 : 1).replace(/\.0$/, "") + "M";
	if (n >= 1e3) return (n / 1e3).toFixed(n >= 1e4 ? 0 : 1).replace(/\.0$/, "") + "K";
	return String(n);
}
function fmtDuration(s) {
	s = Math.round(s || 0);
	return Math.floor(s / 60) + ":" + String(s % 60).padStart(2, "0");
}
function copyText(text) { api().copy(text); toast("Copied"); }

// pbs.twimg.com images come in sizes: small (grids), large (viewer), orig
function imgSize(url, name) {
	if (!/^https?:\/\/pbs\.twimg\.com\//.test(url || "")) return url || "";
	if (/[?&]name=/.test(url)) return url.replace(/([?&]name=)[^&]*/, "$1" + name);
	return url + (url.includes("?") ? "&" : "?") + "name=" + name;
}
// media: new objects, or the plain image URL strings of tweets saved earlier
function normMedia(list) {
	return (list || []).map(m => typeof m === "string" ? { type: "photo", url: m, w: 0, h: 0, alt: "", poster: "", duration: 0 }
		: { type: m.type || "photo", url: m.url || "", w: m.w || 0, h: m.h || 0, alt: m.alt || "", poster: m.poster || "", duration: m.duration || 0,
			thumb: m.thumb || "" }).filter(m => m.url);
}

/* ------------------------------------------------------------ media grid */
function mediaCell(p, m, i, n, more) {
	const at = `data-id="${esc(p.id)}" data-i="${i}"`;
	const alt = m.alt ? `<span class="fd-badge fd-alt" title="${esc(m.alt)}">ALT</span>` : "";
	const style = n === 1 && m.w && m.h ? ` style="aspect-ratio:${m.w}/${m.h}"` : "";
	const nat = n === 1 && !(m.w && m.h) ? " nat" : "";
	const poster = m.poster ? imgSize(m.poster, "small") : "";
	const expand = `<button type="button" class="fd-expand" data-action="feed-view" ${at} title="Expand"><i class="fa fa-expand"></i></button>`;
	if (m.type === "video") {
		return `<div class="fd-m vid${nat}" data-action="feed-play" ${at}${style}>
			${poster ? `<img src="${esc(poster)}" alt="" loading="lazy" referrerpolicy="no-referrer">` : ""}
			<span class="fd-play"><i class="fa fa-play"></i></span>${m.duration ? `<span class="fd-badge fd-dur">${fmtDuration(m.duration)}</span>` : ""}${expand}${alt}</div>`;
	}
	if (m.type === "gif") {
		return `<div class="fd-m${nat}" data-action="feed-view" ${at}${style}>
			<video class="fd-vid fd-gif" muted loop playsinline preload="metadata" src="${esc(m.url)}" ${poster ? `poster="${esc(poster)}"` : ""} data-pid="${esc(p.id)}"></video>
			<span class="fd-badge fd-gifb">GIF</span>${alt}</div>`;
	}
	return `<div class="fd-m${nat}" data-action="feed-view" ${at}${style}>
		<img src="${esc(m.thumb || imgSize(m.url, "small"))}" alt="" loading="lazy" referrerpolicy="no-referrer">${more || ""}${alt}</div>`;
}
function mediaGrid(p) {
	const all = p.media, list = all.slice(0, 4);
	if (!list.length) return "";
	const more = all.length > 4 ? `<span class="pm-more">+${all.length - 4}</span>` : "";
	return `<div class="fd-media n${list.length}">${list.map((m, i) => mediaCell(p, m, i, list.length, i === 3 ? more : "")).join("")}</div>`;
}
function quoteMedia(list) {
	const m = normMedia(list).map(x => x.type === "photo" ? x.url : x.poster).filter(Boolean).slice(0, 4);
	if (!m.length) return "";
	return `<div class="fd-qm n${m.length}">${m.map(u => `<img src="${esc(imgSize(u, "small"))}" alt="" loading="lazy" referrerpolicy="no-referrer">`).join("")}</div>`;
}
function quoteHtml(q) {
	if (!q || !(q.text || q.handle)) return "";
	const open = q.url ? ` data-action="open-url" data-url="${esc(q.url)}"` : "";
	return `<div class="fd-quote ${q.url ? "link" : ""}"${open}><div class="fd-qh">${q.name ? `<b>${esc(q.name)}</b> ` : ""}${q.handle ? `<span>@${esc(q.handle)}</span>` : ""}</div>
		${q.text ? `<div class="fd-qtext">${tweetText(q.text)}</div>` : ""}${quoteMedia(q.media)}</div>`;
}
function pollHtml(poll) {
	if (!poll || !(poll.choices || []).length) return "";
	const rows = poll.choices.map(c => {
		const pct = typeof c.percent === "number" ? Math.max(0, Math.min(100, c.percent)) : null;
		return `<div class="pp-choice"><div class="pp-bar" style="width:${pct == null ? 0 : pct}%"></div>
			<span class="pp-text">${esc(c.text)}</span>${pct == null ? "" : `<span class="pp-pct">${Math.round(pct)}%</span>`}</div>`;
	}).join("");
	return `<div class="fd-poll">${rows}${poll.total ? `<div class="pp-total">${esc(poll.total)}</div>` : ""}</div>`;
}
function videoBox(v) {
	if (!v || !v.id) return "";
	return `<div class="fd-yv" data-action="open-url" data-url="${esc("https://www.youtube.com/watch?v=" + v.id)}">
		<img src="${esc("https://i.ytimg.com/vi/" + v.id + "/mqdefault.jpg")}" alt="" loading="lazy"><span><i class="fa fa-play-circle"></i> ${esc(v.title || "Video")}</span></div>`;
}
function noteBox(p) {
	return p.note ? `<div class="fd-note"><b><i class="fa fa-info-circle"></i> Readers added context</b><div>${tweetText(p.note)}</div></div>` : "";
}
function countsRow(p) {
	const c = p.counts || {};
	const tid = p.kind === "x" && ((p.url || "").match(/\/status\/(\d+)/) || [])[1];
	const like = tid ? `<button type="button" class="fd-like ${S.feed.liked && S.feed.liked[tid] === true ? "done" : ""}" data-action="feed-like" data-tid="${esc(tid)}" title="Like on X (opens X's Like window - click Like there)">${likeBtnHtml(tid)}</button>` : "";
	const parts = [["replies", "fa-comment-o"], ["reposts", "fa-retweet"], ["likes", "fa-heart-o"], ["views", "fa-eye"]]
		.filter(([k]) => c[k] > 0)
		.map(([k, icon]) => `<span title="${esc(c[k].toLocaleString() + " " + k)}"><i class="fa ${icon}"></i> ${fmtCount(c[k])}</span>`);
	const replies = tid ? `<button type="button" class="fd-like fd-replies" data-action="feed-replies" data-url="${esc(p.url)}" title="The replies on X, in a window"><i class="fa fa-comments-o"></i> Replies</button>` : "";
	return parts.length || like ? `<div class="fd-counts">${parts.join("")}${replies}${like}</div>` : "";
}

/* ------------------------------------------------------------ posts, threads */
// one post (a tweet or a YouTube post); o.next / o.cont draw the thread connector above / below the avatar
function postHtml(p, o = {}) {
	const f = followOf(p.key || "") || {};
	const av = typeof avatarFor === "function" ? avatarFor(p.key || "", f.avatar) : f.avatar;
	const name = p.name || f.name || p.handle || "";
	const logo = typeof talentLogoImg === "function" ? talentLogoImg(p.key || "", name, "fd-logo") : "";
	const src = p.kind === "x" ? `<span class="fd-src x" title="A tweet on X"><i class="fa fa-twitter"></i></span>`
		: p.kind === "outfit" ? `<span class="fd-src outfit" title="A new outfit (from the wiki)"><i class="fa fa-magic"></i> New outfit</span>`
		: `<span class="fd-src yt" title="A YouTube community post"><i class="fa fa-youtube-play"></i></span>`;
	const reply = p.reply && p.reply !== (p.handle || "").toLowerCase() ? `<div class="fd-reply"><i class="fa fa-reply"></i> Replying to @${esc(p.reply)}</div>` : "";
	if (p.kind === "outfit") o = Object.assign({}, o, { talent: true });
	return `<div class="fd-post ${o.next ? "has-next" : ""} ${o.cont ? "cont" : ""} ${p.members ? "members" : ""}" data-id="${esc(p.id)}" data-action="${o.talent ? "open-talent" : "feed-open"}" data-key="${esc(p.key || "")}" data-url="${esc(p.url)}">
		<div class="fd-left">${av ? `<img class="fd-av" src="${esc(av)}" alt="" referrerpolicy="no-referrer" data-action="open-talent" data-key="${esc(p.key || "")}" title="${esc(name)}'s talent page">` : `<div class="fd-av"></div>`}</div>
		<div class="fd-main">
			<div class="fd-head"><b class="fd-name" data-action="open-talent" data-key="${esc(p.key || "")}" title="${esc(name)}'s talent page">${esc(name)}</b>${logo}
				${p.members ? `<span class="fd-members" title="Members-only post"><i class="fa fa-star"></i> Members</span>` : ""}
				${p.kind === "x" ? `<span class="fd-handle">@${esc(p.handle)}</span>` : ""}${src}
				<span class="fd-dot">&middot;</span><time class="fd-time" title="${esc(fmtDate(p.date))}">${tweetAgo(p.date)}</time></div>
			${reply}
			${p.text ? `<div class="fd-text">${tweetText(p.text)}</div>` : ""}
			${translateBox(p)}${spaceBox(p)}${mediaGrid(p)}${quoteHtml(p.quote)}${pollHtml(p.poll)}${videoBox(p.video)}${noteBox(p)}${countsRow(p)}
		</div></div>`;
}
function itemHtml(it) {
	if (!it.thread) return `<li class="fd-item" data-id="${esc(it.id)}">${postHtml(it)}</li>`;
	const open = !!S.feed.open[it.id], n = it.thread.length - 1;
	const shown = open ? it.thread : [it.thread[0]];
	const posts = shown.map((p, i) => postHtml(p, { next: open ? i < n : true, cont: i > 0 })).join("");
	const btn = `<button type="button" class="fd-more" data-action="feed-thread" data-id="${esc(it.id)}">${open ? "Hide thread" : `Show thread (${n} more)`}</button>`;
	return `<li class="fd-item thread" data-id="${esc(it.id)}">${posts}<div class="fd-morerow ${open ? "" : "line"}"><div class="fd-left"></div>${btn}</div></li>`;
}

function feedPosts() {
	const tweets = (S.tweets.list || []).map(t => ({ kind: "x", key: t.key, name: t.name, handle: t.handle, date: t.date || 0, id: "x" + t.id, tid: String(t.id),
		text: t.text, url: t.url, media: normMedia(t.media), quote: t.quote, reply: t.is_reply ? (t.reply_to || "").toLowerCase() || "?" : null, isReply: !!t.is_reply,
		lang: t.lang || "", counts: t.counts || null, conv: t.conv ? String(t.conv) : "", note: t.note || "" }));
	const posts = (S.tweets.posts || []).map(p => ({ kind: "yt", key: p.key, name: p.channel, date: p.date || 0, id: "y" + p.id,
		text: p.text, url: p.url, media: normMedia((p.images || []).map(u => ({ type: "photo", url: u }))), poll: p.poll, video: p.video, members: !!p.members_only, counts: null, note: "" }));
	// new outfits (core/sources/outfits.py): a card each, clicking opens the talent page
	const outfits = (S.tweets.outfits || []).map(n => ({ kind: "outfit", key: n.key, name: n.talent, date: n.time || 0,
		id: "o" + (n.page || "") + "|" + (n.file || ""), text: (n.name || "New outfit") + (n.artist ? " - by " + n.artist : ""),
		url: n.page_url || "", media: normMedia([{ type: "photo", url: n.url, thumb: n.thumb }]), counts: null, note: "" }));
	const all = tweets.concat(posts, outfits).sort((a, b) => b.date - a.date || String(b.id).localeCompare(String(a.id)));
	S.feedById = Object.fromEntries(all.map(p => [p.id, p]));
	return all;
}
// Threads: tweets of one handle in one conversation where each is a reply to that same handle form one item,
// placed at its newest tweet; the oldest tweet (the conversation's first one, when we have it) heads it.
function groupThreads(all) {
	const selfReply = p => p.reply && p.reply === (p.handle || "").toLowerCase();
	const groups = new Map();
	for (const p of all) {
		if (p.kind !== "x" || !p.conv || !(selfReply(p) || p.tid === p.conv)) continue;
		const k = (p.handle || "").toLowerCase() + "|" + p.conv;
		if (!groups.has(k)) groups.set(k, []);
		groups.get(k).push(p);
	}
	const items = [], done = new Set();
	for (const p of all) {                                  // newest first: a thread appears at its newest tweet
		const g = p.kind === "x" && p.conv ? groups.get((p.handle || "").toLowerCase() + "|" + p.conv) : null;
		if (!g || g.length < 2 || !g.some(selfReply) || !g.includes(p)) { items.push(p); continue; }
		if (done.has(g)) continue;
		done.add(g);
		const thread = g.slice().sort((a, b) => a.date - b.date || a.tid.localeCompare(b.tid));
		items.push({ id: thread[0].id, key: thread[0].key, date: p.date, thread, kind: "x" });
	}
	return items;
}
const itemPosts = it => it.thread || [it];
const SRC_TEST = {
	x: p => p.kind === "x", yt: p => p.kind === "yt", members: p => p.members,
	media: p => p.media.length > 0 || !!p.video, replies: p => !!p.isReply, quotes: p => !!p.quote,
};
const SRC_CHIPS = [["", "All"], ["x", "Tweets", "fa-twitter"], ["yt", "YouTube", "fa-youtube-play"], ["media", "Media", "fa-picture-o"],
	["replies", "Replies", "fa-reply"], ["quotes", "Quotes", "fa-quote-left"], ["members", "Members-only", "fa-star"]];

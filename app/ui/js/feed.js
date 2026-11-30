/* ------------------------------------------------------------------- Posts feed
 * One feed: the followed talents' own tweets (core/sources/tweets.py, via your X sign-in + gallery-dl,
 * off until switched on) and their YouTube community posts (core/sources/posts.py, members-only ones
 * too with your YouTube sign-in). Newest first, one centred column, day headings, self-reply threads
 * collapsed, a "new since you last looked" line, a "N new posts" pill while scrolled down, media grids
 * with an in-app viewer, a right-click menu. */
S.tweets = { list: null, posts: null, activity: null, pactivity: null, org: "", src: "", talent: "", loadedAt: 0 };
S.translations = {};         // post id -> "busy" | {text, source} | {error}
S.feedById = {};
S.spaceStates = S.spaceStates || {};          // space id -> live | upcoming | ended (core/sources/spaces.py)
// open: thread ids shown expanded; seenIds: the post ids you had seen when the page was entered ("postsSeenIds");
// pending: fetched data held back while scrolled down {list, posts, activity, pactivity, n}
S.feed = { open: {}, seen: 0, active: false, timer: 0, pending: null, view: null };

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

/* ------------------------------------------------------------ loading */
async function loadTweets(force) {
	if (!force && Date.now() - S.tweets.loadedAt < 30000) return;
	S.tweets.loadedAt = Date.now();
	let d = null;
	try {
		const [list, posts, activity, pactivity, spaces, outfits] = await Promise.all([api().tweets(null), api().posts(), api().tweets_activity(), api().posts_activity(), api().space_states(),
			api().outfits_news().catch(() => [])]);
		S.tweets.outfits = outfits || [];
		S.spaceStates = spaces || {};
		d = { list: list || [], posts: posts || [], activity, pactivity, n: 0 };
	} catch (e) { S.tweets.list = S.tweets.list || []; S.tweets.posts = S.tweets.posts || []; }
	if (d) feedData(d);
	if (S.route.name === "tweets") render(false);
}
function countNew(d) {
	const known = S.feedById;
	return d.list.filter(t => !known["x" + t.id]).length + d.posts.filter(p => !known["y" + p.id]).length;
}
function videoPlaying() {
	return [...document.querySelectorAll("#content video.fd-vid:not(.fd-gif)")].some(v => !v.paused && !v.ended);
}
// new posts while scrolled down (or a video playing) are held back; the pill offers them
function feedData(d) {
	const first = S.tweets.posts === null, content = $("#content");
	if (!first && S.route.name === "tweets" && content) {
		const fresh = countNew(d);
		if (fresh && (content.scrollTop > 200 || videoPlaying())) {
			S.feed.pending = Object.assign(d, { n: fresh });
			updatePill();
			return;
		}
	}
	applyData(d);
}
function applyData(d) {
	S.tweets.list = d.list; S.tweets.posts = d.posts; S.tweets.activity = d.activity; S.tweets.pactivity = d.pactivity;
	S.feed.pending = null;
}
function pillHtml() {
	const n = S.feed.pending ? S.feed.pending.n : 0;
	return n ? `<button type="button" class="fd-pill" data-action="feed-newposts"><i class="fa fa-arrow-up"></i> ${n} new post${n > 1 ? "s" : ""}</button>` : "";
}
function updatePill() { const box = document.querySelector(".fd-pillbox"); if (box) box.innerHTML = pillHtml(); }

function tweetStatus(a) {
	a = a || {};
	const p = S.tweets.pactivity || {};
	const yt = `YouTube: ${p.done || 0} of ${p.total || 0} channels${p.busy ? " - reading..." : ""}${p.signed_in === false ? ` (signed out - members-only posts need your YouTube sign-in)` : ""}`;
	const x = !a.enabled ? "X: off" : a.error ? `<i class="fa fa-exclamation-triangle"></i> X: ${esc(a.error)}`
		: `X: ${a.done || 0} of ${a.total || 0} accounts${a.busy ? " - reading..." : ""}`;
	return `<p class="tw-status">${yt} &middot; ${x}</p>`;
}

/* ------------------------------------------------------------ last visit */
// what you've seen is kept by post id (a tweet fetched late is still new to you): "postsSeenIds"
const SEEN_KEEP = 5000;
function loadSeen() {
	try { const v = JSON.parse(localStorage.getItem("postsSeenIds") || "null"); return Array.isArray(v) ? v : null; } catch (e) { return null; }
}
function markSeen() {
	const ids = Object.keys(S.feedById || {});
	if (!ids.length) return;
	const all = [...new Set([...ids, ...(loadSeen() || [])])].slice(0, SEEN_KEEP);
	try { localStorage.setItem("postsSeenIds", JSON.stringify(all)); } catch (e) { /* storage blocked */ }
}
function isNewItem(it) {
	if (!S.feed.seenIds) return false;                      // the very first visit: nothing is "new"
	return (it.thread ? it.thread.map(p => p.id) : [it.id]).some(id => !S.feed.seenIds.has(id));
}
function enterFeed() {
	S.feed.active = true;
	const seen = loadSeen();
	S.feed.seenIds = seen ? new Set(seen) : null;           // this visit's view of what you'd seen before
	if (S.feed.pending) applyData(S.feed.pending);
	clearTimeout(S.feed.timer);
	S.feed.timer = setTimeout(markSeen, 10000);
}
function leaveFeed() {
	if (!S.feed.active) return;
	S.feed.active = false;
	clearTimeout(S.feed.timer);
	markSeen();
}
window.addEventListener("beforeunload", () => { if (S.feed.active) markSeen(); });

/* ------------------------------------------------------------ the page */
function feedFilters(items) {
	const chip = ([id, label, icon]) => {
		const n = id ? items.filter(it => itemPosts(it).some(SRC_TEST[id])).length : items.length;
		if (id === "members" && !n) return "";
		return `<button type="button" class="tw-chip ${S.tweets.src === id ? "on" : ""}" data-action="tw-src" data-src="${id}">${icon ? `<i class="fa ${icon}"></i> ` : ""}${label} <small>${n}</small></button>`;
	};
	return SRC_CHIPS.map(chip).join("");
}
function talentSelect(items) {
	const names = new Map();
	for (const it of items) for (const p of itemPosts(it)) {
		if (!p.key || names.has(p.key)) continue;
		names.set(p.key, (followOf(p.key) || {}).name || p.name || p.handle || p.key);
	}
	if (S.tweets.talent && !names.has(S.tweets.talent)) S.tweets.talent = "";
	if (names.size < 2) return "";
	const opts = [...names].sort((a, b) => a[1].localeCompare(b[1]));
	return `<select class="fd-talent" data-fd-talent title="Only one talent">
		<option value="">All talents</option>${opts.map(([k, n]) => `<option value="${esc(k)}" ${S.tweets.talent === k ? "selected" : ""}>${esc(n)}</option>`).join("")}</select>`;
}
// one talent's posts (threads grouped like on the Posts page), for the talent page - read-only
function talentFeedItems(keys) {
	const ks = new Set(keys);
	return groupThreads(feedPosts()).filter(it => (it.thread || [it]).some(x => ks.has(x.key)));
}
// opts.plain (the talent page's Posts tab): no "Where you left off" line, no unseen marks - the Posts page's
// own seen state belongs to the Posts page
function feedList(items, opts = {}) {
	let html = "", day = "", sawNew = false, divided = false;
	for (const it of items.slice(0, 400)) {
		const fresh = !opts.plain && isNewItem(it);
		const d = postDay(it.date || 0);
		if (d !== day) { html += `<li class="fd-day">${esc(d)}</li>`; day = d; }
		if (fresh) sawNew = true;
		else if (sawNew && !divided) { html += `<li class="fd-new"><span>Where you left off</span></li>`; divided = true; }
		html += fresh ? itemHtml(it).replace('<li class="fd-item', '<li class="fd-item fd-unseen') : itemHtml(it);
	}
	return html;
}

function renderTweets() {
	loadTweets(false);
	if (!S.feed.active) enterFeed();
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
	if (S.tweets.posts === null) return head + `<div class="fd-wrap">${banner}${status}<div class="loading-big"><span class="spinner"></span></div></div>`;
	const all = groupThreads(feedPosts());
	const chips = `<div class="tw-chips">${feedFilters(all)}</div>`;
	let items = all;
	if (SRC_TEST[S.tweets.src]) items = items.filter(it => itemPosts(it).some(SRC_TEST[S.tweets.src]));
	const counts = {};
	items.forEach(it => { const o = postOrg(it); if (o) counts[o] = (counts[o] || 0) + 1; });
	const orgChips = Object.keys(counts).length > 1 ? `<div class="tw-chips orgs">
		<button type="button" class="tw-chip ${S.tweets.org ? "" : "on"}" data-action="tw-org" data-org="">All companies</button>
		${Object.keys(counts).sort().map(o => `<button type="button" class="tw-chip ${S.tweets.org === o ? "on" : ""}" data-action="tw-org" data-org="${esc(o)}">${esc(o)} <small>${counts[o]}</small></button>`).join("")}
	</div>` : "";
	if (S.tweets.org) items = items.filter(it => postOrg(it) === S.tweets.org);
	const talents = talentSelect(items);
	if (S.tweets.talent) items = items.filter(it => itemPosts(it).some(p => p.key === S.tweets.talent));
	const body = items.length ? `<ul class="fd-list" data-context="post">${feedList(items)}</ul>`
		: `<p class="cal-empty">Nothing yet - posts show up as channels are read (a channel every few seconds; tweets slower on purpose).</p>`;
	return head + `<div class="fd-wrap"><div class="fd-pillbox">${pillHtml()}</div>${banner}<div class="fd-filters">${chips}${talents}</div>${orgChips}${status}${body}</div>`;
}
ROUTES["tweets"] = renderTweets;

/* GIFs play only while on screen; leaving the page counts as "seen" */
const gifObserver = typeof IntersectionObserver === "function" ? new IntersectionObserver(entries => {
	for (const en of entries) {
		if (en.isIntersecting) en.target.play().catch(() => { });
		else en.target.pause();
	}
}, { threshold: 0.25 }) : null;
// the post at the top of the view and how far down it is (for keeping your place)
function feedAnchor() {
	const c = $("#content");
	if (!c || !c.querySelector(".fd-list") || c.scrollTop < 10) return null;
	const top = c.getBoundingClientRect().top;
	const el = [...c.querySelectorAll(".fd-list > li.fd-item")].find(li => li.getBoundingClientRect().bottom > top + 4);
	return el ? { id: el.dataset.id, off: el.getBoundingClientRect().top - top } : null;
}
function restoreAnchor(a) {
	const c = $("#content");
	if (!a || !c) return false;
	const el = [...c.querySelectorAll(".fd-list > li.fd-item")].find(li => li.dataset.id === a.id);
	if (el) c.scrollTop += (el.getBoundingClientRect().top - c.getBoundingClientRect().top) - a.off;
	return !!el;
}
// where you were is also kept across restarts ("postsLeftAt")
function saveLeftAt(a) {
	S.feed.leftAt = a;
	try { localStorage.setItem("postsLeftAt", JSON.stringify(a)); } catch (e) { /* storage blocked */ }
}
function loadLeftAt() {
	try { const a = JSON.parse(localStorage.getItem("postsLeftAt") || "null"); return a && a.id ? a : null; } catch (e) { return null; }
}
window.addEventListener("beforeunload", () => { if (S.route.name === "tweets") { const a = feedAnchor(); if (a) saveLeftAt(a); } });
const _renderBeforeFeed = render;
render = function (routeChanged) {
	const anchor = feedAnchor();                                // taken from the page as it is now
	_renderBeforeFeed(routeChanged);
	if (S.route.name !== "tweets") {
		if (anchor) saveLeftAt(anchor);                         // where you were, for when you come back (also after a restart)
		if (S.feed.view) closeViewer();
		leaveFeed();
		return;
	}
	if (!routeChanged) restoreAnchor(anchor);                   // an update: stay on the same post
	else S.feed.goBack = S.feed.leftAt || loadLeftAt();          // coming back: return to where you were...
	if (S.feed.goBack && (restoreAnchor(Object.assign({}, S.feed.goBack)) || S.tweets.posts !== null && S.tweets.list !== null)) {
		S.feed.goBack = null;                                   // ...as soon as that post is on the page (after a restart they load a moment later)
	}
	if (gifObserver) { gifObserver.disconnect(); $$("#content video.fd-gif").forEach(v => gifObserver.observe(v)); }
};

/* ------------------------------------------------------------ viewer */
function viewerMedia(m, pid) {
	if (m.type === "photo") return `<img class="fd-vimg" src="${esc(imgSize(m.url, "large"))}" alt="${esc(m.alt)}" draggable="false">`;
	const gif = m.type === "gif";
	return `<video class="fd-vid fd-vvid" src="${esc(m.url)}" ${m.poster ? `poster="${esc(imgSize(m.poster, "large"))}"` : ""} ${gif ? "muted loop" : "controls"} autoplay playsinline data-pid="${esc(pid)}"></video>`;
}
function showViewer() {
	const v = S.feed.view, p = S.feedById[v.pid];
	const m = p.media[v.i], n = p.media.length;
	v.zoom = false; v.x = 0; v.y = 0;
	const label = p.kind === "x" ? "X" : "YouTube";
	v.el.innerHTML = `<div class="fd-stage">${viewerMedia(m, p.id)}</div>
		<div class="fd-vtop"><span class="fd-count">${n > 1 ? `${v.i + 1} / ${n}` : ""}</span>
			<span class="fd-vbtns"><button type="button" data-action="fv-orig"><i class="fa fa-download"></i> Open original</button>
			<button type="button" data-action="fv-open"><i class="fa fa-external-link"></i> Open on ${label}</button>
			<button type="button" class="icon" data-action="fv-close" title="Close (Esc)"><i class="fa fa-times"></i></button></span></div>
		${n > 1 ? `<button type="button" class="fd-nav prev" data-action="fv-prev" title="Previous"><i class="fa fa-chevron-left"></i></button>
			<button type="button" class="fd-nav next" data-action="fv-next" title="Next"><i class="fa fa-chevron-right"></i></button>` : ""}`;
	for (const d of [-1, 1]) {                              // preload the neighbours
		const nb = p.media[(v.i + d + n) % n];
		if (nb && nb.type === "photo") new Image().src = imgSize(nb.url, "large");
	}
}
function openViewer(pid, i) {
	const p = S.feedById[pid];
	if (!p || !p.media[i]) return;
	closeViewer();
	const el = document.createElement("div");
	el.className = "fd-viewer";
	document.body.appendChild(el);
	S.feed.view = { pid, i, zoom: false, x: 0, y: 0, el };
	el.addEventListener("click", e => { if (e.target === el || e.target.classList.contains("fd-stage")) closeViewer(); });
	el.addEventListener("wheel", viewerWheel, { passive: false });
	el.addEventListener("pointerdown", viewerPointer);
	document.addEventListener("keydown", viewerKey, true);
	showViewer();
}
function closeViewer() {
	const v = S.feed.view;
	if (!v) return;
	v.el.remove();
	S.feed.view = null;
	document.removeEventListener("keydown", viewerKey, true);
}
function stepViewer(d) {
	const v = S.feed.view, p = v && S.feedById[v.pid], n = p && p.media ? p.media.length : 0;
	if (n < 2) return;
	v.i = (v.i + d + n) % n;
	showViewer();
}
function viewerKey(e) {
	const act = { Escape: closeViewer, ArrowLeft: () => stepViewer(-1), ArrowRight: () => stepViewer(1) }[e.key];
	if (!act) return;
	e.preventDefault(); e.stopPropagation();
	act();
}
function applyZoom() {
	const v = S.feed.view, img = v && v.el.querySelector(".fd-vimg");
	if (!img) return;
	img.classList.toggle("zoomed", v.zoom);
	img.style.transform = v.zoom ? `translate(${v.x}px, ${v.y}px) scale(2.5)` : "";
}
function setZoom(on) {
	const v = S.feed.view;
	if (!v) return;
	v.zoom = on;
	if (!on) { v.x = 0; v.y = 0; }
	applyZoom();
}
function viewerWheel(e) {
	if (!e.target.classList.contains("fd-vimg") && !e.target.classList.contains("fd-stage")) return;
	e.preventDefault();
	setZoom(e.deltaY < 0);
}
// click on the picture toggles zoom; dragging while zoomed pans
function viewerPointer(e) {
	const v = S.feed.view;
	if (!v || !e.target.classList.contains("fd-vimg")) return;
	e.preventDefault();
	const sx = e.clientX, sy = e.clientY, ox = v.x, oy = v.y;
	let moved = false;
	const move = ev => {
		if (!v.zoom) return;
		const dx = ev.clientX - sx, dy = ev.clientY - sy;
		if (Math.abs(dx) + Math.abs(dy) > 4) moved = true;
		v.x = ox + dx; v.y = oy + dy;
		applyZoom();
	};
	const up = () => {
		window.removeEventListener("pointermove", move);
		window.removeEventListener("pointerup", up);
		if (!moved && S.feed.view === v) setZoom(!v.zoom);
	};
	window.addEventListener("pointermove", move);
	window.addEventListener("pointerup", up);
}
const viewerPost = () => S.feed.view && S.feedById[S.feed.view.pid];

/* ------------------------------------------------------------ right-click menu */
function postMenu(p, target) {
	const items = [];
	const link = target.closest("a[data-url]");
	if (link) items.push({ icon: "fa-clipboard", label: "Copy link address", run: () => copyText(link.dataset.url) },
		{ icon: "fa-external-link", label: "Open link", run: () => api().open_url(link.dataset.url) }, "-");
	const cell = target.closest(".fd-m[data-i]"), m = cell && p.media[+cell.dataset.i];
	if (m) {
		const what = m.type === "photo" ? "image" : m.type === "gif" ? "GIF" : "video";
		const url = imgSize(m.url, "orig");
		items.push({ icon: "fa-clipboard", label: `Copy ${what} link`, run: () => copyText(url) },
			{ icon: "fa-picture-o", label: `Open ${what} in browser`, run: () => api().open_url(url) }, "-");
	}
	const sel = String(window.getSelection() || "").trim();
	if (sel) items.push({ icon: "fa-files-o", label: "Copy selection", run: () => copyText(sel) });
	const where = p.kind === "x" ? "X" : "YouTube";
	items.push({ icon: "fa-clipboard", label: "Copy link", run: () => copyText(p.url) });
	if (p.text) items.push({ icon: "fa-files-o", label: "Copy text", run: () => copyText(p.text) });
	items.push({ icon: "fa-external-link", label: "Open on " + where, run: () => api().open_url(p.url) });
	if (p.kind === "x") items.push({ icon: "fa-comments-o", label: "Show replies", run: () => api().open_x_page(p.url) });
	if (needsTranslate(p) && !S.translations[p.id]) items.push({ icon: "fa-language", label: "Translate", run: () => ACTIONS["post-translate"]({ dataset: { id: p.id } }) });
	const tk = typeof talentKeyFor === "function" && talentKeyFor(p.key);         // js/talentpage.js
	if (tk) items.unshift({ icon: "fa-id-card-o", label: "Open talent page", run: () => go("talent", { key: tk }) }, "-");
	return items;
}
// capture phase on document: runs before the app's own menu, which then doesn't see the event
document.addEventListener("contextmenu", e => {
	if (!e.target.closest || !e.target.closest("[data-context=post]") || e.target.closest("input, select, textarea")) return;
	const el = e.target.closest(".fd-post[data-id]"), p = el && S.feedById[el.dataset.id];
	if (!p) return;
	e.preventDefault();
	e.stopPropagation();
	showContextMenu(e.clientX, e.clientY, postMenu(p, e.target));
}, true);

document.addEventListener("change", e => {
	if (e.target.matches && e.target.matches("select[data-fd-talent]")) { S.tweets.talent = e.target.value; render(false); }
});
// a video that won't play (X's mp4 refused, offline...): say so with a link
document.addEventListener("error", e => {
	const v = e.target;
	if (!v || v.tagName !== "VIDEO" || !v.classList.contains("fd-vid")) return;
	const p = S.feedById[v.dataset.pid];
	const msg = document.createElement("div");
	msg.className = "fd-cant";
	msg.innerHTML = p ? `Can't play here - <a data-action="open-url" data-url="${esc(p.url)}">Open on ${p.kind === "x" ? "X" : "YouTube"}</a>` : "Can't play here";
	v.replaceWith(msg);
}, true);

/* ------------------------------------------------------------ actions */
Object.assign(ACTIONS, {
	"tw-enable": async () => { S.settings = await api().save_settings({ tweets_enabled: !S.settings.tweets_enabled }); loadTweets(true); render(false); },
	"tw-replies": async () => { S.settings = await api().save_settings({ tweets_replies: !S.settings.tweets_replies }); render(false); },
	"tw-refresh": () => loadTweets(true),
	"tw-org": el => { S.tweets.org = el.dataset.org || ""; render(false); },
	"tw-src": el => { S.tweets.src = el.dataset.src || ""; render(false); },
	"feed-noop": () => { },
	// clicking a post opens it, unless the click ended a text selection
	"feed-open": el => { if (!String(window.getSelection() || "").trim() && el.dataset.url) api().open_url(el.dataset.url); },
	"feed-thread": el => { S.feed.open[el.dataset.id] = !S.feed.open[el.dataset.id]; render(false); },
	"feed-newposts": () => {
		if (S.feed.pending) applyData(S.feed.pending);
		render(false);
		const c = $("#content");
		if (c) c.scrollTop = 0;
	},
	"feed-view": el => openViewer(el.dataset.id, +el.dataset.i),
	"feed-play": el => {
		const p = S.feedById[el.dataset.id], m = p && p.media[+el.dataset.i];
		if (!m) return;
		el.dataset.action = "feed-noop";
		el.classList.remove("vid");
		el.innerHTML = `<video class="fd-vid" src="${esc(m.url)}" ${m.poster ? `poster="${esc(imgSize(m.poster, "small"))}"` : ""} controls autoplay playsinline data-pid="${esc(p.id)}"></video>
			<button type="button" class="fd-expand" data-action="feed-view" data-id="${esc(p.id)}" data-i="${esc(el.dataset.i)}" title="Expand"><i class="fa fa-expand"></i></button>`;
	},
	"fv-close": closeViewer,
	"fv-prev": () => stepViewer(-1),
	"fv-next": () => stepViewer(1),
	"fv-orig": () => { const v = S.feed.view, p = viewerPost(); if (p) api().open_url(imgSize(p.media[v.i].url, "orig")); },
	"fv-open": () => { const p = viewerPost(); if (p) api().open_url(p.url); },
	"post-translate": async el => {
		const id = el.dataset.id, p = S.feedById[id];
		if (!p || S.translations[id] === "busy") return;
		S.translations[id] = "busy";
		render(false);
		let r;
		try { r = await api().translate_text(p.text); } catch (e) { r = { ok: false, error: "Translation failed" }; }
		S.translations[id] = r && r.ok ? { text: r.text, source: r.source, by: r.by || "" } : { error: (r && r.error) || "Translation failed" };
		if (S.route.name === "tweets") render(false);
	},
	"post-tr-hide": el => { delete S.translations[el.dataset.id]; render(false); },
	"space-listen": el => launch({ key: "x:space:" + el.dataset.sid, provider: "x", status: "live",
		url: "https://x.com/i/spaces/" + el.dataset.sid, channel: el.dataset.name || "X Space", title: "X Space" }),
});

const _evtBeforeTweets = window.__evt;
window.__evt = (name, data) => {
	if (name === "tweets" || name === "posts") {
		S.tweets.loadedAt = 0;
		if (S.route.name === "tweets") loadTweets(true);
		return _evtBeforeTweets(name, data);           // the talent page refreshes on these too
	}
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

// Like: done in the background (main.py like_tweet clicks X's own Like page in a hidden window)
function likeBtnHtml(tid) {
	const st = (S.feed.liked || {})[tid];
	return st === "busy" ? `<i class="fa fa-spinner fa-spin"></i> Liking` : `<i class="fa ${st ? "fa-heart" : "fa-heart-o"}"></i> ${st ? "Liked" : "Like"}`;
}
function setLike(tid, st) {
	S.feed.liked = S.feed.liked || {};
	if (st) S.feed.liked[tid] = st; else delete S.feed.liked[tid];
	$$("#content .fd-like").filter(el => el.dataset.tid === String(tid)).forEach(el => { el.classList.toggle("done", st === true); el.innerHTML = likeBtnHtml(tid); });
}
ACTIONS["feed-like"] = async el => {
	const tid = el.dataset.tid;
	if ((S.feed.liked || {})[tid]) return;               // liked / being liked
	if (!S.settings.x_auto_like) {
		// X's Like window: you click Like there (the heart fills in once it's opened)
		const ok = await api().like_tweet(tid).catch(() => false);
		if (!ok) { toast("Couldn't open X's Like window"); return; }
		if (!S.xSignedIn) toast("Sign in to X in that window first (only once)");
		setLike(tid, true);
		return;
	}
	setLike(tid, "busy");
	const ok = await api().like_tweet(tid).catch(() => false);
	if (!ok) { setLike(tid, null); toast("Couldn't like it"); }
};
const _evtBeforeLike = window.__evt;
window.__evt = (name, data) => {
	if (name !== "tweet-like") return _evtBeforeLike(name, data);
	const st = data && data.state;
	if (st === "done" || st === "already") setLike(data.tid, true);
	else {
		setLike(data.tid, null);
		toast(st === "login" ? "X wants you to sign in - finish it in the window, then like again"
			: st === "manual" ? "Couldn't like it by itself - click Like in X's window" : "Liking failed - see Log");
	}
};

// Settings > Main > Translation: the DeepL key (official API, free plan)
const _renderSettingsNoDeepl = ROUTES["settings"];
ROUTES["settings"] = function (p) {
	let html = _renderSettingsNoDeepl(p);
	if ((p.tab || "main") === "main") {
		html += `<fieldset><legend>Translation</legend>
			${row("fa-language", "DeepL key", "Translates posts right in the Posts page with DeepL's official API. Free plan: 500,000 characters a month - sign up at deepl.com/pro-api (API Free), then copy the key from your account's API keys page. Without a key, Translate opens Google Translate in your browser.",
				`<div class="input-group"><input type="password" data-setting="deepl_key" value="${esc(S.draft.deepl_key || "")}" placeholder="DeepL API key (ends in :fx on the free plan)"><button type="button" class="btn btn-default" data-action="toggle-secret" title="Show / hide"><i class="fa fa-eye"></i></button><button type="button" class="btn btn-default" data-action="test-deepl-key" title="Test key"><i class="fa fa-check"></i></button></div><div class="result" id="deepl-key-result"></div>
				<div><a data-action="open-url" data-url="https://www.deepl.com/pro-api">Get a free DeepL API key</a></div>`)}
		</fieldset>`;
	}
	return html;
};

ACTIONS["test-deepl-key"] = async () => {
	const out = $("#deepl-key-result");
	out.className = "result"; out.textContent = "Testing...";
	const r = await api().test_deepl_key(S.draft.deepl_key || "");
	out.className = "result " + (r.ok ? "ok" : "err");
	out.textContent = r.message;
};

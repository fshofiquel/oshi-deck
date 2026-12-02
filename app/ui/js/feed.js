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

/* ------------------------------------------------------------ loading */
// one load at a time: a forced load asked while one runs is done once, right after it (posts + tweets events
// often come together)
let _twLoading = null, _twAgain = false;
function loadTweets(force) {
	if (_twLoading) { if (force) _twAgain = true; return _twLoading; }
	_twLoading = loadTweetsNow(force).finally(() => {
		_twLoading = null;
		if (_twAgain) { _twAgain = false; return loadTweets(true); }
	});
	return _twLoading;
}
async function loadTweetsNow(force) {
	if (!force && Date.now() - S.tweets.loadedAt < 30000) return;
	S.tweets.loadedAt = Date.now();
	const first = !Array.isArray(S.tweets.posts);         // nothing shown yet (the spinner): always draw
	let d = null;
	try {
		const [list, posts, activity, pactivity, spaces, outfits] = await Promise.all([api().tweets(null), api().posts(), api().tweets_activity(), api().posts_activity(), api().space_states(),
			api().outfits_news().catch(() => [])]);
		S.tweets.outfits = outfits || [];
		S.spaceStates = spaces || {};
		d = { list: list || [], posts: posts || [], activity, pactivity, n: 0 };
	} catch (e) { S.tweets.list = S.tweets.list || []; S.tweets.posts = S.tweets.posts || []; }
	// redraw only when what the page shows changed: held back behind the "new posts" pill (scrolled down) or the
	// same posts again = no full redraw (2.8.2: every new batch redrew ~600 cards, even mid-scroll)
	const changed = d ? feedData(d) : true;
	if (S.route.name === "tweets" && (changed || first)) render(false);
}
function countNew(d) {
	const known = S.feedById;
	return d.list.filter(t => !known["x" + t.id]).length + d.posts.filter(p => !known["y" + p.id]).length;
}
function videoPlaying() {
	return [...document.querySelectorAll("#content video.fd-vid:not(.fd-gif)")].some(v => !v.paused && !v.ended);
}
// new posts while scrolled down (or a video playing) are held back; the pill offers them
// -> true when the shown data changed (the page should redraw)
function feedData(d) {
	const first = S.tweets.posts === null, content = $("#content");
	if (!first && S.route.name === "tweets" && content) {
		const fresh = countNew(d);
		if (fresh && (content.scrollTop > 200 || videoPlaying())) {
			S.feed.pending = Object.assign(d, { n: fresh });
			updatePill();
			return false;
		}
	}
	return applyData(d);
}
// ids + a cheap "did it change" part (text length, media count, quote / thread): an edited post redraws too
const feedSigOf = x => `${x.id}:${(x.text || "").length}:${(x.media || x.images || []).length}:${x.quote ? 1 : 0}:${(x.thread || []).length}`;
function feedSig(d) { return (d.list || []).map(feedSigOf).join(",") + "|" + (d.posts || []).map(feedSigOf).join(","); }
function applyData(d) {
	const sig = feedSig(d), changed = sig !== S.feed.sig;
	S.tweets.list = d.list; S.tweets.posts = d.posts; S.tweets.activity = d.activity; S.tweets.pactivity = d.pactivity;
	S.feed.pending = null;
	S.feed.sig = sig;
	return changed;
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
function feedFilters(items) { return runHooks("feedFilters", feedFiltersBase(items), items); }
function feedFiltersBase(items) {
	const chip = ([id, label, icon]) => {
		const n = id ? items.filter(it => itemPosts(it).some(SRC_TEST[id])).length : items.length;
		if (id === "members" && !n) return "";
		return fchip(`src-${id || "all"}${id ? "" : " all"}`, `data-action="tw-src" data-src="${id}"`, `${icon ? `<i class="fa ${icon}"></i>` : ""}${label} <small>${n}</small>`, S.tweets.src === id);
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
		+ `<button type="button" class="btn btn-default" data-action="tw-refresh" title="Refresh"><i class="fa fa-refresh"></i></button>`
		+ settingsCog("feeds", "Settings: Posts (tweets, Like)"))}</header>`;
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
		${fchip("all", 'data-action="tw-org" data-org=""', "All companies", !S.tweets.org)}
		${Object.keys(counts).sort().map(o => fchip("org", `data-action="tw-org" data-org="${esc(o)}"`, `${esc(o)} <small>${counts[o]}</small>`, S.tweets.org === o)).join("")}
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
function saveLeftAt(a) {                              // null = at the top: nothing to come back to
	S.feed.leftAt = a;
	try { if (a) localStorage.setItem("postsLeftAt", JSON.stringify(a)); else localStorage.removeItem("postsLeftAt"); } catch (e) { /* storage blocked */ }
}
// where you are right now: undefined = can't tell (no posts drawn yet, or a restore still settling - save nothing),
// null = at the top, else the post at the top of the view
function currentSpot(leaving = false) {          // leaving: the route has already switched, the page is still Posts
	const c = $("#content");
	if ((!leaving && S.route.name !== "tweets") || S.feed.goBack || _pin || !c || !c.querySelector(".fd-list > li.fd-item")) return undefined;
	return c.scrollTop < 10 ? null : (feedAnchor() || undefined);
}
function saveSpot(spot) { if (spot !== undefined) saveLeftAt(spot); }
// saved while you scroll (a moment after you stop) - closing the app on the Posts page keeps your place too
let _leftAtTimer = 0;
function noteScroll() {
	if (S.route.name !== "tweets") return;
	clearTimeout(_leftAtTimer);
	_leftAtTimer = setTimeout(() => saveSpot(currentSpot()), 500);
}
{ const c = $("#content"); if (c && c.addEventListener) c.addEventListener("scroll", noteScroll, { passive: true }); }
// Pictures above the post you were reading get their height only once they've loaded - after the list is drawn -
// so everything shifts. For a few seconds after a restore, the post is put back whenever the list changes size;
// the moment you scroll yourself (wheel, keys, dragging) it stops.
let _pin = null;
function unpinAnchor() {
	if (!_pin) return;
	_pin.ro.disconnect(); clearTimeout(_pin.timer);
	_pin.c.removeEventListener("wheel", unpinAnchor); _pin.c.removeEventListener("pointerdown", unpinAnchor);
	window.removeEventListener("keydown", unpinAnchor, true);
	_pin = null;
}
function pinAnchor(a) {
	unpinAnchor();
	const c = $("#content"), list = c && c.querySelector(".fd-list");
	if (!a || !list || typeof ResizeObserver !== "function") return;
	const ro = new ResizeObserver(() => restoreAnchor(a));
	ro.observe(list);
	c.addEventListener("wheel", unpinAnchor, { passive: true });
	c.addEventListener("pointerdown", unpinAnchor);
	window.addEventListener("keydown", unpinAnchor, true);
	_pin = { ro, c, timer: setTimeout(unpinAnchor, 4000) };
}
function loadLeftAt() {
	try { const a = JSON.parse(localStorage.getItem("postsLeftAt") || "null"); return a && a.id ? a : null; } catch (e) { return null; }
}
window.addEventListener("beforeunload", () => saveSpot(currentSpot()));
aroundRender(routeChanged => {
	const anchor = feedAnchor();                                // taken from the page as it is now
	const spot = S.feed.active ? currentSpot(true) : undefined;  // for leaving: undefined = nothing reliable to save
	return () => {
		if (S.route.name !== "tweets") {
			if (S.feed.active) saveSpot(spot);                      // where you were (null = the top), for when you come back
			unpinAnchor();
			if (S.feed.view) closeViewer();
			leaveFeed();
			return;
		}
		if (!routeChanged) {                                         // an update: stay on the same post
			if (restoreAnchor(anchor)) pinAnchor(anchor);
		} else S.feed.goBack = S.feed.leftAt || loadLeftAt();        // coming back: return to where you were...
		const back = S.feed.goBack && Object.assign({}, S.feed.goBack);
		if (back && restoreAnchor(back)) {
			S.feed.goBack = null;                                   // ...as soon as that post is on the page (after a restart they load a moment later)
			pinAnchor(back);
		} else if (back && S.tweets.posts !== null && S.tweets.list !== null) S.feed.goBack = null;   // loaded, but it's gone
		if (gifObserver) { gifObserver.disconnect(); $$("#content video.fd-gif").forEach(v => gifObserver.observe(v)); }
	};
});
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
	const tk = talentKeyFor(p.key);         // js/talentpage.js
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
	// a compact bar (its poster as a small picture) instead of an empty full-size player
	const poster = v.getAttribute("poster");
	msg.innerHTML = (poster ? `<img src="${esc(poster)}" alt="" referrerpolicy="no-referrer">` : `<i class="fa fa-video-camera"></i>`)
		+ `<span>Can't play this video here${p ? ` - <a data-action="open-url" data-url="${esc(p.url)}">Open on ${p.kind === "x" ? "X" : "YouTube"}</a>` : ""}</span>`;
	const cell = v.closest(".fd-m");
	if (cell) { cell.classList.add("cant"); cell.style.aspectRatio = ""; cell.removeAttribute("data-action"); }
	v.replaceWith(msg);
}, true);

/* ------------------------------------------------------------ actions */
Object.assign(ACTIONS, {
	"tw-enable": async () => { S.settings = await api().save_settings({ tweets_enabled: !S.settings.tweets_enabled }); loadTweets(true); render(false); },
	"tw-replies": async () => { S.settings = await api().save_settings({ tweets_replies: !S.settings.tweets_replies }); render(false); },
	"tw-refresh": () => Promise.resolve(loadTweets(true)).then(() => { if (S.route.name === "tweets") render(false); }),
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

// new posts / tweets: the Posts page and Home's Today feed (which shows them too) load them right away; any other
// page gets them the next time it's opened (loadedAt = 0)
onEvt(["tweets", "posts"], () => {
	S.tweets.loadedAt = 0;
	if (S.route.name === "tweets") loadTweets(true);
	else if (S.route.name === "myday") {
		const before = S.feed.sig;
		Promise.resolve(loadTweets(true)).then(() => { if (S.route.name === "myday" && S.feed.sig !== before) render(false); }).catch(() => {});
	}
});
onEvt("spaces", data => { S.spaceStates = data || {}; if (S.route.name === "tweets") render(false); });
onEvt(["tweets-activity", "posts-activity"], (data, name) => {
	if (name === "tweets-activity") S.tweets.activity = data; else S.tweets.pactivity = data;
	const line = document.querySelector(".tw-status");
	if (S.route.name === "tweets" && line) line.outerHTML = tweetStatus(S.tweets.activity || {});
});
onEvt("x-account", () => { if (S.route.name === "tweets") render(false); });

// Like: done in the background (shell/accounts.py like_tweet clicks X's own Like page in a hidden window)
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
onEvt("tweet-like", data => {
	const st = data && data.state;
	if (st === "done" || st === "already") setLike(data.tid, true);
	else {
		setLike(data.tid, null);
		toast(st === "login" ? "X wants you to sign in - finish it in the window, then like again"
			: st === "manual" ? "Couldn't like it by itself - click Like in X's window" : "Liking failed - see Log");
	}
});

// Settings > Main > Translation: the DeepL key (official API, free plan)
settingsPart((html, p) => {
	if ((p.tab || "main") === "main") {
		html += `<fieldset><legend>Translation</legend>
			${row("fa-language", "DeepL key", "Translates posts right in the Posts page with DeepL's official API. Free plan: 500,000 characters a month - sign up at deepl.com/pro-api (API Free), then copy the key from your account's API keys page. Without a key, Translate opens Google Translate in your browser.",
				`<div class="input-group"><input type="password" data-setting="deepl_key" value="${esc(S.draft.deepl_key || "")}" placeholder="DeepL API key (ends in :fx on the free plan)"><button type="button" class="btn btn-default" data-action="toggle-secret" title="Show / hide"><i class="fa fa-eye"></i></button><button type="button" class="btn btn-default" data-action="test-deepl-key" title="Test key"><i class="fa fa-check"></i></button></div><div class="result" id="deepl-key-result"></div>
				<div><a data-action="open-url" data-url="https://www.deepl.com/pro-api">Get a free DeepL API key</a></div>`)}
		</fieldset>`;
	}
	return html;
});

ACTIONS["test-deepl-key"] = async () => {
	const out = $("#deepl-key-result");
	out.className = "result"; out.textContent = "Testing...";
	const r = await api().test_deepl_key(S.draft.deepl_key || "");
	out.className = "result " + (r.ok ? "ok" : "err");
	out.textContent = r.message;
};

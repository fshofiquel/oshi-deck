/* Home (route "myday"): the daily briefing, layout "A Magazine" (docs/plan-home.md).
 * Greeting + since-your-last-visit chips, hero (top live oshi + small oshi cards), the mixed Today feed (posts,
 * official news, members-only, new videos, outfits) with filter chips, and a sidebar (live & later today, collabs,
 * birthdays & events). Data: S.tweets (feedPosts), S.monitor.streams, S.myday.dates, S.oshi, plus the backend's
 * home_news() / home_uploads() (S.home.news / S.home.uploads; events "news" / "uploads"). Loaded after oshi.js. */
"use strict";

S.home = { news: [], uploads: [], loadedAt: 0, filter: "", shown: 12, seenAt: undefined };     // seenAt: undefined = not read yet (homeSeen)
const HOME_FILTERS = [["", "All"], ["post", "Posts"], ["news", "News"], ["members", "Members"], ["video", "Videos"]];
const HOME_PAGE = 12;

function homeLoad(force) {
	if (!force && Date.now() - S.home.loadedAt < 5 * 60000) return;
	S.home.loadedAt = Date.now();
	const api0 = api();
	const redraw = () => { if (S.route.name === "myday") render(false); };
	if (typeof api0.home_news === "function") {
		Promise.resolve(api0.home_news()).then(r => { if (Array.isArray(r)) { S.home.news = r; redraw(); } }).catch(() => {});
	}
	if (typeof api0.home_uploads === "function") {
		Promise.resolve(api0.home_uploads()).then(r => { if (Array.isArray(r)) { S.home.uploads = r; redraw(); } }).catch(() => {});
	}
	if (typeof loadTweets === "function") Promise.resolve(loadTweets(false)).then(redraw).catch(() => {});
}
onEvt("news", () => { S.home.loadedAt = 0; if (S.route.name === "myday") homeLoad(true); });
onEvt("uploads", () => { S.home.loadedAt = 0; if (S.route.name === "myday") homeLoad(true); });

// "since your last visit" = since you last had the app open: saved when the window is hidden (tray / minimized) or the
// app closes, read again when it's shown - clicking around inside the app (a talent page and back) doesn't reset it
function homeSeenRead() { try { const v = +localStorage.getItem("homeSeenAt"); return v > 0 ? v : null; } catch (e) { return null; } }
function homeSeenSave() { try { localStorage.setItem("homeSeenAt", String(Math.floor(Date.now() / 1000))); } catch (e) { /* storage blocked */ } }
function homeSeen() {
	if (S.home.seenAt === undefined) S.home.seenAt = homeSeenRead();
	return S.home.seenAt;
}
document.addEventListener("visibilitychange", () => {
	if (document.visibilityState === "hidden") homeSeenSave();
	else { S.home.seenAt = homeSeenRead(); if (S.route.name === "myday") render(false); }
});
window.addEventListener("beforeunload", homeSeenSave);
// safety net (the tray may hide the window without a visibility change): away from the app for 10+ minutes counts too
let _homeAway = 0;
window.addEventListener("blur", () => { clearTimeout(_homeAway); _homeAway = setTimeout(() => { homeSeenSave(); _homeAway = -1; }, 10 * 60 * 1000); });
window.addEventListener("focus", () => {
	if (_homeAway === -1) { S.home.seenAt = homeSeenRead(); if (S.route.name === "myday") render(false); }
	clearTimeout(_homeAway); _homeAway = 0;
});

/* ------------------------------------------------------------ small pieces */
function homeAv(key, name, cls, url) {
	const f = followOf(key) || {};
	const av = avatarFor(key, url || f.avatar);
	return av ? `<img class="${cls}" src="${esc(av)}" alt="" loading="lazy" referrerpolicy="no-referrer">`
		: `<span class="${cls} fb">${esc((name || f.name || "?").trim().charAt(0).toUpperCase())}</span>`;
}
function homeThumb(url) { return String(url || "").replace("{width}", "640").replace("{height}", "360"); }
function homeAgo(ts) { return tweetAgo(ts) + " ago"; }
function homeGreeting() { const h = new Date().getHours(); return h < 5 ? "Good night" : h < 12 ? "Good morning" : h < 18 ? "Good afternoon" : "Good evening"; }
function homeSince(ts) {
	const d = new Date(ts * 1000), t = new Date();
	const days = Math.round((new Date(t.getFullYear(), t.getMonth(), t.getDate()) - new Date(d.getFullYear(), d.getMonth(), d.getDate())) / 86400000);
	const clock = hhmm(ts);
	return days === 0 ? "today " + clock : days === 1 ? "yesterday " + clock : d.toLocaleDateString(undefined, { weekday: "short", day: "numeric", month: "short" }) + " " + clock;
}
// when an upcoming stream starts: the time today; "Tomorrow 9:00 PM"; the weekday within a week ("Sat 9:00 PM");
// after that the date ("Dec 12, 9:00 PM")
function homeWhen(ts) {
	if (!ts) return "";
	const d = new Date(ts * 1000), t = new Date();
	const days = Math.round((new Date(d.getFullYear(), d.getMonth(), d.getDate()) - new Date(t.getFullYear(), t.getMonth(), t.getDate())) / 86400000);
	const clock = hhmm(ts);
	if (days <= 0) return clock;
	if (days === 1) return "Tomorrow " + clock;
	if (days < 7) return d.toLocaleDateString(undefined, { weekday: "short" }) + " " + clock;
	return d.toLocaleDateString(undefined, { month: "short", day: "numeric" }) + ", " + clock;
}
// "at 9:00 PM" / "tomorrow 9:00 PM" / "on Sat 9:00 PM" / "on Dec 12, 9:00 PM" (the big card's "Next:" line)
function homeNextWhen(ts) {
	const w = homeWhen(ts);
	if (w === hhmm(ts)) return "at " + w;                  // today: just the clock (any locale's format)
	return w.startsWith("Tomorrow") ? "tomorrow" + w.slice(8) : "on " + w;
}
function homeStreams() {
	const blocked = Array.isArray(S.settings.blocked_channels) ? new Set(S.settings.blocked_channels.map(b => b && b.key)) : new Set();
	const all = S.monitor.streams.filter(s => !blocked.has(s.channel_key));
	all.forEach(s => { S.itemIndex[s.key] = s; });
	return all;
}
const homeMembersStream = s => !!((s.flags && s.flags.members_only) || s.members_only);

/* ------------------------------------------------------------ hero */
// the big card cycles through your live oshi: every 8 s (not while the mouse is on it, the window is hidden or
// another page is open); the arrows / dots switch at once
function heroGo(k) { S.home.heroKey = k; render(false); }
function heroStep(dir) {
	const ks = S.home.heroKeys || [];
	if (ks.length < 2) return;
	const i = Math.max(0, ks.indexOf(S.home.heroKey));
	heroGo(ks[(i + dir + ks.length) % ks.length]);
}
ACTIONS["hero-step"] = el => heroStep(+el.dataset.dir || 1);
ACTIONS["hero-go"] = el => heroGo(el.dataset.k);
setInterval(() => {
	if (S.route.name !== "myday" || document.visibilityState === "hidden" || (S.home.heroKeys || []).length < 2) return;
	const big = document.querySelector(".hm-big");
	if (big && big.matches && big.matches(":hover, :focus-within")) return;
	heroStep(1);
}, 8000);
function homeHero(all, oshiKeys) {
	if (!oshiKeys.length) return `<p class="md-hint"><i class="fa fa-star-o"></i> Star your oshi on their talent page (or right-click a stream &gt; Oshi) - they'll be first here.</p>`;
	const keysOf = k => (S.talentGroups && S.talentGroups[k]) || [k];
	const liveOf = k => all.filter(s => s.status === "live" && keysOf(k).includes(s.channel_key)).sort((a, b) => (b.viewers || 0) - (a.viewers || 0))[0];
	const nextOf = k => all.filter(s => s.status === "upcoming" && s.scheduled_at && keysOf(k).includes(s.channel_key)).sort((a, b) => a.scheduled_at - b.scheduled_at)[0];
	const rows = oshiKeys.map(k => ({ k, live: liveOf(k), next: nextOf(k) }));
	// every live oshi takes a turn in the big card (most stars first); the one shown is remembered by talent, so
	// it stays put when someone else goes live / ends
	const liveRows = rows.filter(r => r.live).sort((a, b) => (S.oshi[b.k] - S.oshi[a.k]) || ((b.live.viewers || 0) - (a.live.viewers || 0)));
	S.home.heroKeys = liveRows.map(r => r.k);
	const top = liveRows.find(r => r.k === S.home.heroKey) || liveRows[0];
	if (top) S.home.heroKey = top.k;
	const nav = liveRows.length > 1 ? `<div class="hm-heronav">
			<button type="button" class="hm-arrow" data-action="hero-step" data-dir="-1" title="Previous live oshi" aria-label="Previous live oshi"><i class="fa fa-chevron-left"></i></button>
			${liveRows.map(r => `<button type="button" class="hm-dot ${r.k === top.k ? "on" : ""}" data-action="hero-go" data-k="${esc(r.k)}" title="${esc((followOf(r.k) || {}).name || r.k)}" aria-label="${esc((followOf(r.k) || {}).name || r.k)}"></button>`).join("")}
			<button type="button" class="hm-arrow" data-action="hero-step" data-dir="1" title="Next live oshi" aria-label="Next live oshi"><i class="fa fa-chevron-right"></i></button></div>` : "";
	let big;
	if (top) {
		const s = top.live, f = followOf(top.k) || {};
		const name = f.name || s.channel || top.k;
		big = `<article class="hm-big" data-key="${esc(s.key)}">
			${s.thumbnail ? `<img class="hm-bg" src="${esc(homeThumb(s.thumbnail))}" alt="" loading="lazy" referrerpolicy="no-referrer">` : ""}
			<div class="hm-shade"></div>
			<div class="hm-bigin">
				<div class="hm-tags"><span class="hm-live"><i class="fa fa-circle"></i> LIVE</span>${s.viewers != null ? `<span class="hm-tag"><i class="fa fa-eye"></i> ${esc(fmtViewers(s.viewers))}</span>` : ""}<span class="hm-tag"><i class="fa fa-star"></i> Oshi</span></div>
				<div class="hm-bigmain" data-action="open-talent" data-key="${esc(top.k)}" tabindex="0">${homeAv(top.k, name, "hm-bigav")}
					<div><h3 class="hm-bigtitle" title="${esc(s.title || "")}">${esc(s.title || "")}</h3><div class="hm-bigsub">${esc(name)}${s.started_at ? ` &middot; started ${esc(tweetAgo(s.started_at))} ago` : ""}</div></div></div>
				<div class="hm-acts"><button type="button" class="hm-btn pri" data-action="cal-launch" data-key="${esc(s.key)}"><i class="fa fa-play"></i> Watch</button>
					<button type="button" class="hm-btn" data-action="home-chat" data-key="${esc(s.key)}"><i class="fa fa-comments-o"></i> Open chat</button></div>
				${nav}
			</div></article>`;
	} else {
		const nx = rows.filter(r => r.next).sort((a, b) => a.next.scheduled_at - b.next.scheduled_at)[0];
		big = `<article class="hm-big idle"><div class="hm-bigin"><div class="hm-tags"><span class="hm-tag"><i class="fa fa-moon-o"></i> Quiet</span></div>
			<h3 class="hm-bigtitle">None of your oshi is live right now</h3>
			<div class="hm-bigsub">${nx ? `Next: ${esc((followOf(nx.k) || {}).name || nx.k)} ${esc(homeNextWhen(nx.next.scheduled_at))} (${esc(timeUntil(nx.next.scheduled_at))})` : "Nothing scheduled soon."}</div></div></article>`;
	}
	const rest = rows.filter(r => !top || r.k !== top.k).sort((a, b) => (a.live ? 0 : a.next ? 1 : 2) - (b.live ? 0 : b.next ? 1 : 2) || S.oshi[b.k] - S.oshi[a.k] || (a.next && b.next ? a.next.scheduled_at - b.next.scheduled_at : 0));
	const shown = S.myday.allOshi ? rest : rest.slice(0, 4);
	const card = r => {
		const f = followOf(r.k) || {}, s = r.live;
		const stat = s ? `<span class="hm-pill live">LIVE</span>` : r.next ? `<span class="hm-pill"><i class="fa fa-clock-o"></i> ${esc(homeWhen(r.next.scheduled_at))}</span>` : `<span class="hm-pill quiet">Offline</span>`;
		const sub = s ? s.title : r.next ? r.next.title : "Nothing scheduled";
		return `<li class="hm-oshi ${s ? "is-live" : ""}" data-action="open-talent" data-key="${esc(r.k)}" tabindex="0">${homeAv(r.k, f.name, "hm-oav")}
			<div class="hm-otext"><b>${esc(f.name || r.k)}</b><span title="${esc(sub || "")}">${esc(sub || "")}</span></div>${stat}</li>`;
	};
	const more = rest.length > 4 ? `<button type="button" class="hm-link" data-action="md-all-oshi">${S.myday.allOshi ? "Show fewer" : `Show all oshi (${oshiKeys.length})`}</button>` : "";
	return `<div class="hm-hero">${big}<div><ul class="hm-oshis">${shown.map(card).join("")}</ul>${more}</div></div>`;
}

/* ------------------------------------------------------------ the feed */
function homeItems(all, seen) {
	const now = Date.now() / 1000;
	const d0 = new Date(); d0.setHours(0, 0, 0, 0);
	const midnight = d0.getTime() / 1000;
	const gather = cut => {
		const out = [];
		const posts = feedPosts().filter(p => p.date >= cut);
		const talk = posts.filter(p => p.kind !== "outfit" && !p.isReply);
		const score = p => ((p.counts && p.counts.likes) || 0) * (1 + oshiTier(p.key)) + oshiTier(p.key) * 500;
		talk.filter(p => !p.members).sort((a, b) => score(b) - score(a)).slice(0, 5).forEach(p => out.push({ type: "post", ts: p.date, p }));
		talk.filter(p => p.members).slice(0, 6).forEach(p => out.push({ type: "members", ts: p.date, p }));
		posts.filter(p => p.kind === "outfit").forEach(p => out.push({ type: "outfit", ts: p.date, p }));
		(S.home.news || []).filter(n => n && (n.date || 0) >= cut).forEach(n => out.push({ type: "news", ts: n.date || 0, n }));
		(S.home.uploads || []).filter(u => u && (u.date || 0) >= cut).forEach(u => out.push({ type: "video", ts: u.date || 0, u }));
		all.filter(s => homeMembersStream(s) && (s.status === "live" || (s.status === "upcoming" && s.scheduled_at && s.scheduled_at >= cut && s.scheduled_at < midnight + 86400)))
			.forEach(s => out.push({ type: "members", ts: Math.min(now, s.started_at || s.scheduled_at || now), s }));
		return out.sort((a, b) => b.ts - a.ts);
	};
	let items = gather(midnight);
	if (items.length < 5 && seen && seen < midnight) items = gather(Math.max(seen, midnight - 3 * 86400));    // a quiet day: back to your last visit
	return items;
}
function homeCard(it, seen) {
	const dot = seen && it.ts > seen ? `<i class="hm-new" title="New since your last visit"></i>` : "";
	if (it.n) {
		const n = it.n, x = n.source === "x";
		const label = x ? "Official post" : "Official news";
		const src = x ? "@" + (n.account || "") : "hololive production";
		const day = new Date((n.date || 0) * 1000).toLocaleDateString(undefined, { month: "short", day: "numeric" });
		return `<li class="hm-card news" data-action="open-url" data-url="${esc(n.url || "")}" tabindex="0">${dot}
			${n.image ? `<div class="hm-img"><img src="${esc(n.image)}" alt="" loading="lazy" referrerpolicy="no-referrer"></div>` : ""}
			<div class="hm-body"><div class="hm-kind blue"><i class="fa fa-bullhorn"></i> ${label}<span>${esc(src)} &middot; ${esc(day)}</span></div>
				<h4>${esc(n.title || "")}</h4>${n.summary ? `<p>${esc(n.summary)}</p>` : ""}</div></li>`;
	}
	if (it.u) {
		const u = it.u, f = followOf(u.key) || {};
		return `<li class="hm-card video" data-action="tp-play" data-vid="${esc(u.video_id)}" data-title="${esc(u.title || "")}" data-channel="${esc(u.channel || f.name || "")}" tabindex="0">${dot}
			${u.thumbnail ? `<div class="hm-img"><img src="${esc(u.thumbnail)}" alt="" loading="lazy" referrerpolicy="no-referrer"></div>` : ""}
			<div class="hm-body"><div class="hm-kind orange"><i class="fa fa-youtube-play"></i> Video</div><h4>${esc(u.title || "")}</h4>
				<div class="hm-by" data-action="open-talent" data-key="${esc(u.key || "")}">${homeAv(u.key || "", u.channel || f.name, "hm-sav")}<span>${esc(u.channel || f.name || "")} &middot; ${esc(homeAgo(u.date))}</span></div></div></li>`;
	}
	if (it.s) {
		const s = it.s, live = s.status === "live";
		return `<li class="hm-card video members-s" data-action="cal-launch" data-key="${esc(s.key)}" tabindex="0">${dot}
			${s.thumbnail ? `<div class="hm-img"><img src="${esc(homeThumb(s.thumbnail))}" alt="" loading="lazy" referrerpolicy="no-referrer"></div>` : ""}
			<div class="hm-body"><div class="hm-kind green"><i class="fa fa-star"></i> Members stream${live ? ` <b class="hm-live sm">LIVE</b>` : ` <span>${esc(homeWhen(s.scheduled_at))}</span>`}</div><h4>${esc(s.title || "")}</h4>
				<div class="hm-by" data-action="open-talent" data-key="${esc(s.channel_key || "")}">${homeAv(s.channel_key || "", s.channel, "hm-sav", s.avatar)}<span>${esc(s.channel || "")}</span></div></div></li>`;
	}
	const p = it.p;
	const f = followOf(p.key || "") || {}, name = p.name || f.name || p.handle || "";
	if (p.kind === "outfit") {
		const img = (p.media[0] || {});
		return `<li class="hm-card outfit" data-action="open-talent" data-key="${esc(p.key || "")}" tabindex="0">${dot}
			${img.url ? `<div class="hm-img"><img src="${esc(img.thumb || img.url)}" alt="" loading="lazy" referrerpolicy="no-referrer"></div>` : ""}
			<div class="hm-body"><div class="hm-kind purple"><i class="fa fa-magic"></i> New outfit</div><h4>${esc(p.text || "New outfit")}</h4>
				<div class="hm-by">${homeAv(p.key || "", name, "hm-sav")}<span>${esc(name)} &middot; ${esc(homeAgo(p.date))}</span></div></div></li>`;
	}
	const c = p.counts || {};
	const counts = (c.likes ? `<span><i class="fa fa-heart"></i> ${esc(fmtCount(c.likes))}</span>` : "") + (c.reposts ? `<span><i class="fa fa-retweet"></i> ${esc(fmtCount(c.reposts))}</span>` : "");
	const m = p.media[0], thumb = m && (m.type === "photo" ? (m.thumb || imgSize(m.url, "small")) : m.poster ? imgSize(m.poster, "small") : "");
	const src = p.kind === "x" ? `<i class="fa fa-twitter"></i>` : `<i class="fa fa-youtube-play"></i>`;
	return `<li class="hm-card post ${p.members ? "members" : ""}" ${p.url ? `data-action="open-url" data-url="${esc(p.url)}" tabindex="0"` : ""}>${dot}
		<div class="hm-pbody"><div class="hm-phead" data-action="open-talent" data-key="${esc(p.key || "")}">${homeAv(p.key || "", name, "hm-pav")}
			<div><b>${esc(name)}</b><span>${src} ${p.members ? "Members post" : "Post"} &middot; ${esc(homeAgo(p.date))}</span></div>
			${p.members ? `<span class="hm-mem"><i class="fa fa-star"></i> Members</span>` : ""}</div>
			${p.text ? `<div class="hm-ptext">${esc(p.text)}</div>` : ""}${counts ? `<div class="hm-counts">${counts}</div>` : ""}</div>
		${thumb ? `<div class="hm-pimg"><img src="${esc(thumb)}" alt="" loading="lazy" referrerpolicy="no-referrer">${p.media.length > 1 ? `<em>+${p.media.length - 1}</em>` : ""}</div>` : ""}</li>`;
}
function homeFeed(all, seen) {
	const items = homeItems(all, seen);
	const f = S.home.filter;
	const inF = it => !f || (f === "post" ? it.type === "post" : f === "news" ? it.type === "news" || it.type === "outfit" : it.type === f);
	const list = items.filter(inF);
	const shown = list.slice(0, S.home.shown);
	const chips = HOME_FILTERS.map(([id, label]) => `<button type="button" class="hm-chip ${f === id ? "on" : ""}" data-action="home-filter" data-id="${id}">${label}</button>`).join("");
	const loading = S.tweets.list === null && S.tweets.posts === null && !items.length;
	const body = loading ? `<ul class="hm-feed">${'<li class="hm-card skel"></li>'.repeat(3)}</ul>`
		: shown.length ? `<ul class="hm-feed">${shown.map(it => homeCard(it, seen)).join("")}</ul>`
		: `<p class="md-quiet hm-empty">${f ? "Nothing of this kind today." : "Nothing new today yet - posts, news and videos from your talents show up here."}</p>`;
	return `<div class="hm-feedhead"><h3>Today <small>${items.length} item${items.length === 1 ? "" : "s"}</small></h3><div class="hm-chips">${chips}</div></div>${body}
		${list.length > shown.length ? `<button type="button" class="hm-link more" data-action="home-more">Show more (${list.length - shown.length})</button>` : ""}`;
}

/* ------------------------------------------------------------ sidebar */
function homeSide(all, dates) {
	const now = Date.now() / 1000, d0 = new Date(); d0.setHours(0, 0, 0, 0);
	const endOfDay = d0.getTime() / 1000 + 86400;
	const day = all.filter(s => s.status === "live" || (s.status === "upcoming" && s.scheduled_at && s.scheduled_at < endOfDay));
	const tl = day.filter(s => s.status === "live").sort((a, b) => oshiTier(b.channel_key) - oshiTier(a.channel_key) || (b.viewers || 0) - (a.viewers || 0))
		.concat(day.filter(s => s.status !== "live").sort((a, b) => a.scheduled_at - b.scheduled_at));
	const tlRow = s => `<li class="hm-tl ${s.status}" data-action="cal-launch" data-key="${esc(s.key)}" tabindex="0">
		<span class="hm-tlwhen ${s.status === "live" ? "now" : ""}">${s.status === "live" ? "NOW" : esc(hhmm(s.scheduled_at))}</span>${homeAv(s.channel_key || "", s.channel, "hm-tlav", s.avatar)}
		<div><b title="${esc(s.title || "")}">${esc(s.title || "")}</b><span>${esc(s.channel || "")}</span></div></li>`;
	const groups = collabGroups(), seenG = new Set();
	const collabs = day.filter(s => {
		const g = groups.byKey[s.key];
		if (g) { if (seenG.has(g)) return false; seenG.add(g); return true; }
		return collabPeople(s).length >= 1;
	}).sort((a, b) => (a.scheduled_at || a.started_at || 0) - (b.scheduled_at || b.started_at || 0)).slice(0, 4);
	const colRow = s => {
		const g = groups.byKey[s.key];
		const povs = g ? groups.members[g].map(k => all.find(x => x.key === k)).filter(Boolean) : [s];
		const avs = povs.map(p => ({ key: p.channel_key, name: p.channel, url: p.avatar })).concat(collabPeople(s).map(x => ({ key: "", name: x.name, url: x.avatar })));
		const seenN = new Set(), uniq = avs.filter(a => !seenN.has(a.name) && seenN.add(a.name)).slice(0, 4);
		return `<li class="hm-col" data-action="cal-launch" data-key="${esc(s.key)}" tabindex="0"><span class="hm-stack">${uniq.map(a => homeAv(a.key, a.name, "hm-stav", a.url)).join("")}</span>
			<div><b title="${esc(s.title || "")}">${esc(s.title || "")}</b><span>${s.status === "live" ? "LIVE now" : esc(hhmm(s.scheduled_at))}</span></div></li>`;
	};
	const todayKey = dayKey(d0);
	const label = x => {
		const when = x.date === todayKey ? "today" : inDays(daysUntil(fromDayKey(x.date)));
		return (x.kind === "birthday" ? `Birthday ${when}` : x.kind === "anniversary" ? `${ordinal(x.years || 0)} anniversary${x.date === todayKey ? "" : " " + when}` : `Debut ${when}`).toUpperCase();
	};
	const sorted = (dates || []).slice().sort((a, b) => (a.date < b.date ? -1 : a.date > b.date ? 1 : 0) || oshiTier(b.key) - oshiTier(a.key)).slice(0, 6);
	const dateRow = x => `<li class="hm-date ${x.date === todayKey ? "today" : ""}" data-action="open-talent" data-key="${esc(x.key)}" tabindex="0">${homeAv(x.key, x.name, "hm-dav")}
		<div><b>${oshiTier(x.key) ? `<i class="fa fa-star oshi-badge t${oshiTier(x.key)}"></i>` : ""}${esc(x.name || x.key)}</b><span class="${esc(x.kind || "")}"><i class="fa ${x.kind === "birthday" ? "fa-birthday-cake" : "fa-star"}"></i> ${esc(label(x))}</span></div></li>`;
	// karaoke: live now, then the next 7 days (its own box at the top - so not repeated under events)
	const kara = all.filter(s => streamFlags(s).karaoke && (s.status === "live"
		|| (s.status === "upcoming" && s.scheduled_at && s.scheduled_at > now - 3600 && s.scheduled_at < now + 7 * 86400)))
		.sort((a, b) => (a.status === "live" ? 0 : 1) - (b.status === "live" ? 0 : 1) || (a.status === "live" ? oshiTier(b.channel_key) - oshiTier(a.channel_key) : a.scheduled_at - b.scheduled_at));
	const karaWhen = s => s.status === "live" ? "LIVE" : s.scheduled_at <= now ? "SOON" : s.scheduled_at < endOfDay ? esc(hhmm(s.scheduled_at))
		: `<small>${esc(new Date(s.scheduled_at * 1000).toLocaleDateString(undefined, { weekday: "short" }))}</small>${esc(hhmm(s.scheduled_at))}`;
	const karaRow = s => `<li class="hm-tl hm-kara ${s.status}" data-action="cal-launch" data-key="${esc(s.key)}" tabindex="0">
		<span class="hm-tlwhen ${s.status === "live" ? "now" : ""}">${karaWhen(s)}</span>${homeAv(s.channel_key || "", s.channel, "hm-tlav", s.avatar)}
		<div><b title="${esc(s.title || "")}">${esc(s.title || "")}</b><span>${esc(s.channel || "")}${streamFlags(s).unarchived ? ` &middot; <em class="hm-unarch">unarchived</em>` : ""}</span></div></li>`;
	const events = all.filter(s => s.status === "upcoming" && s.scheduled_at && s.scheduled_at >= endOfDay && s.scheduled_at < now + 8 * 86400 && streamFlags(s).events.length > 0)
		.sort((a, b) => a.scheduled_at - b.scheduled_at).slice(0, 2);
	const evRow = s => `<li class="hm-date" data-action="cal-launch" data-key="${esc(s.key)}" tabindex="0">${homeAv(s.channel_key || "", s.channel, "hm-dav", s.avatar)}
		<div><b title="${esc(s.title || "")}">${esc(s.channel || "")}</b><span class="event"><i class="fa fa-microphone"></i> ${esc((s.title || "").slice(0, 28))} &middot; ${esc(new Date(s.scheduled_at * 1000).toLocaleDateString(undefined, { month: "short", day: "numeric" }))}</span></div></li>`;
	const box = (title, n, link, inner) => `<section class="hm-box"><div class="hm-boxh"><h3>${title}${n != null ? ` <small>${n}</small>` : ""}</h3>${link ? `<a data-action="goto" data-route="${link}" tabindex="0">All</a>` : ""}</div>${inner}</section>`;
	const dl = dates === null ? `<div class="loading-big"><span class="spinner"></span></div>` : "";
	return `<aside class="hm-side">
		${box(`<i class="fa fa-microphone"></i> Karaoke`, kara.length > 5 ? `5 of ${kara.length}` : kara.length || null, "live.big",
			kara.length ? `<ul>${kara.slice(0, 5).map(karaRow).join("")}</ul>` : `<p class="md-quiet">No karaoke live or coming up this week.</p>`).replace('class="hm-box"', 'class="hm-box hm-karaoke"')}
		${box("Live &amp; later today", day.length, "user.followedStreams", tl.length ? `<ul>${tl.slice(0, 8).map(tlRow).join("")}</ul>` : `<p class="md-quiet">Nothing live or scheduled today.</p>`)}
		${collabs.length ? box("Collabs today", collabs.length, "user.followedStreams", `<ul>${collabs.map(colRow).join("")}</ul>`) : ""}
		${box("Birthdays &amp; events", null, "calendar", dl || (sorted.length || events.length ? `<ul>${sorted.map(dateRow).join("")}${events.map(evRow).join("")}</ul>` : `<p class="md-quiet">None this week.</p>`))}
	</aside>`;
}

/* ------------------------------------------------------------ the page */
function renderHome() {
	if (S.oshi === null) loadOshi();
	mydayLoadDates();
	homeLoad(false);
	const seen = homeSeen();
	const all = homeStreams();
	const oshiKeys = Object.keys(S.oshi || {}).sort((a, b) => (S.oshi[b] - S.oshi[a]) || ((followOf(a) || {}).name || a).localeCompare((followOf(b) || {}).name || b));
	const today = new Date().toLocaleDateString(undefined, { weekday: "long", day: "numeric", month: "long" });
	// since your last visit (counted over everything, not just what the feed shows)
	let chips = "";
	if (seen) {
		const posts = feedPosts().filter(p => p.date > seen);
		const n = { post: posts.filter(p => p.kind !== "outfit" && !p.isReply).length, news: (S.home.news || []).filter(x => x && x.date > seen).length,
			video: (S.home.uploads || []).filter(x => x && x.date > seen).length, outfit: posts.filter(p => p.kind === "outfit").length };
		const chip = (c, one, many) => c ? `<span class="hm-sc"><i class="hm-new"></i><b>${c}</b> ${c === 1 ? one : many}</span>` : "";
		const parts = chip(n.post, "new post", "new posts") + chip(n.news, "news", "news") + chip(n.video, "new video", "new videos") + chip(n.outfit, "new outfit", "new outfits");
		chips = `<span class="hm-since"><i class="fa fa-history"></i> Since ${esc(homeSince(seen))}</span>${parts || `<span class="hm-sc quiet">Nothing new</span>`}`;
	}
	return `<header class="hm-head"><div><div class="hm-date0">${esc(today)}</div><h2>${homeGreeting()}</h2></div><div class="hm-sinceRow">${chips}${quickBar(settingsCog("notifications", "Settings: notifications (your oshi's too)"))}</div></header>
		<div class="myday home"><div class="hm-tools"><!--mv-slot--></div>${homeHero(all, oshiKeys)}
		<div class="hm-cols"><div class="hm-main">${homeFeed(all, seen)}</div>${homeSide(all, S.myday.dates)}</div></div>`;
}
ROUTES["myday"] = renderHome;

Object.assign(ACTIONS, {
	"home-filter": el => { S.home.filter = el.dataset.id || ""; S.home.shown = HOME_PAGE; render(false); },
	"home-more": () => { S.home.shown += HOME_PAGE; render(false); },
	"home-chat": el => { const s = streamFromEl(el); if (s) api().open_chat(s); },
});

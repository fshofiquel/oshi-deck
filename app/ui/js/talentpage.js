/* The talent page (docs/plan-step4-talent-page.md): one page per talent - all their linked channels.
 * Header + "Now" strip always on top, tabs below (Streams / About; Posts follows in step 4). The header
 * shows at once from what the UI has (follows, avatars, logos); the rest comes from api().talent_page(key)
 * (shell/talentdata.py talent_page). The old "profile" route opens this page. */
"use strict";

S.tp = { key: null, data: null, loading: false, postsAsked: false };

function tpKeys(key, d) {
	if (d && Array.isArray(d.keys) && d.keys.length) return d.keys;
	const main = canonicalKey(key);
	return (S.talentGroups && S.talentGroups[main]) || [key];
}

async function loadTalentPage(key) {
	const same = S.tp.key === key;
	S.tp = { key, data: same ? S.tp.data : null, loading: true, postsAsked: S.tp.postsAsked, streams: same ? S.tp.streams : null, posts: same ? S.tp.posts : null };
	let d = null;
	try { d = await api().talent_page(key); } catch (e) { d = null; }
	if (S.tp.key !== key) return;                                   // you moved on meanwhile
	S.tp.loading = false;
	S.tp.data = d;
	if (d && d.main && d.main !== key && S.route.name === "talent") {
		// opened from one of their other channels: show it under the talent's main key (replaces, no extra Back step)
		S.route.params = Object.assign({}, S.route.params, { key: d.main });
		S.tp.key = d.main;
	}
	if (S.route.name === "talent") render(false);
}

function tpAgo(t) {
	if (!t) return "";
	const d = Math.floor((Date.now() / 1000 - t) / 86400);
	return d <= 0 ? "today" : d === 1 ? "yesterday" : `${d} days ago`;
}

function tpDates(prof) {
	if (!prof) return [];
	const today = new Date(), out = [];
	if (prof.birthday && prof.birthday.month) {
		const n = daysUntil(nextDate(prof.birthday.month, prof.birthday.day, today));
		out.push({ n, html: `<i class="fa fa-birthday-cake"></i> Birthday ${inDays(n)}` });
	}
	if (prof.debut && prof.debut.date) {
		const dd = fromDayKey(prof.debut.date), nd = nextDate(dd.getMonth() + 1, dd.getDate(), today), n = daysUntil(nd);
		const years = nd.getFullYear() - dd.getFullYear();
		if (years > 0) out.push({ n, html: `<i class="fa fa-star"></i> ${ordinal(years)} anniversary ${inDays(n)}` });
	}
	return out.sort((a, b) => a.n - b.n);
}

// the "company › branch › group" chip: each part opens its page (js/orgpage.js); S.orgPaths maps Holodex's group
// name to the branch / group as the app shows them, the raw names stand in until it is loaded
function tpGroupLinks(g) {
	const path = (S.orgPaths[g.org] || {})[g.value] || {};
	const group = path.group || g.label, branch = path.branch || "";
	const indie = /independent/i.test(g.org || "");
	const parts = [];
	if (g.org && !indie) parts.push(opCrumb(g.org, g.org));
	if (branch && !indie) parts.push(opCrumb(branch, g.org, branch));
	parts.push(g.org ? opCrumb(group, g.org, branch, group) : esc(group));
	return parts.join(" › ");
}

function tpHeader(main, keys, d, name, f) {
	const prof = d && d.profile;
	const av = avatarFor(main, f.avatar);
	const logo = talentLogoImg(main, name, "tp-logo");
	const g = channelGroup(ytIdOf({ channel_key: main, provider: splitKey(main)[0], channel_id: splitKey(main)[1] }));
	const gl = g && groupLogo(g);
	const mark = S.wiki && S.wiki[main] && S.wiki[main].emoji;
	const pl = (S.monitor.channel_langs || {})[main];
	const grad = (d && d.graduated) || (S.graduated && S.graduated[main]);
	const follows = (d && d.follows) || keys.map(k => followOf(k)).filter(Boolean);
	const open = follows.map(x => `<button type="button" class="btn btn-default small tp-open" data-action="open-url" data-url="${esc(channelUrl(x.provider, x.id, x.handle))}"
		title="${esc((x.name || x.id) + " on " + providerName(x.provider))}" aria-label="${esc((x.name || x.id) + " on " + providerName(x.provider))}"><i class="fa ${providerIcon(x.provider)}"></i></button>`).join("");
	const yt = follows.find(x => x.provider === "youtube");
	const info = (tpYtIds(keys).map(i => S.tpVideos.info[i]).find(Boolean)) || {};
	const live = S.monitor.streams.find(s => keys.includes(s.channel_key) && s.status === "live");
	if (live) S.itemIndex[live.key] = live;
	const handle = f.handle || info.handle || "";
	const org = g ? `<span class="tp-chip tp-group">${gl ? `<img class="group-logo ${gl.dark ? "dark" : ""}" src="${esc(gl.src)}" alt="">` : ""}${tpGroupLinks(g)}</span>` : "";
	return `<header class="tp-head ${live ? "is-live" : ""}" data-context="channel" data-provider="${esc(f.provider || "")}" data-id="${esc(f.id || "")}" data-name="${esc(name)}" data-handle="${esc(f.handle || "")}">
		<div class="tp-banner">${info.banner ? `<img src="${esc(info.banner)}" alt="" referrerpolicy="no-referrer">` : ""}</div>
		<div class="tp-id">
			<div class="tp-avwrap">${av ? `<img class="tp-av" src="${esc(av)}" alt="" referrerpolicy="no-referrer">` : `<div class="tp-av"></div>`}</div>
			<div class="tp-title">
				<h2>${logo || esc(name)}${logo ? ` <span class="tp-name">${esc(name)}</span>` : ""}${live ? `<span class="tp-livebadge"><i class="fa fa-circle"></i>LIVE</span>` : ""}${prof && prof.name_native ? ` <small>${esc(prof.name_native)}</small>` : ""}</h2>
				<div class="tp-meta">
					${org}
					${handle ? `<span class="tp-handle">${esc(handle)}</span>` : ""}
					${info.subscribers ? `<span class="tp-subs">${esc(info.subscribers)}</span>` : ""}
					${follows.length ? oshiStarsHtml(main) : ""}
					${mark ? `<span class="tp-mark" title="Oshi mark">${oshiMarkHtml(mark)}</span>` : ""}
					${pl && pl.langs ? `<span class="tp-langs"><i class="fa fa-language"></i> ${esc(pl.langs.map(x => (typeof LANG_NAMES !== "undefined" && LANG_NAMES[x]) || x).join(", "))}</span>` : ""}
					${grad ? `<span class="grad-badge" title="${esc(grad)}"><i class="fa fa-graduation-cap"></i> Graduated</span>` : ""}
				</div>
			</div>
			${prof && prof.image ? `<img class="tp-art" src="${esc(prof.image)}" alt="" referrerpolicy="no-referrer" data-action="tp-tab" data-tab="about" title="Their art - About">` : ""}
			<div class="tp-actions">
				${live ? `<button type="button" class="btn btn-primary icon-and-text tp-watch" data-action="cal-launch" data-key="${esc(live.key)}"><i class="fa fa-play"></i>Watch live</button>` : ""}
				${yt ? `<button type="button" class="btn btn-default icon-and-text small" data-action="tp-tab" data-tab="videos"><i class="fa fa-youtube-play"></i>Videos</button>` : ""}
				${follows.length ? `<button type="button" class="btn btn-default icon-and-text small" data-action="tp-unfollow"><i class="fa fa-heart"></i>Unfollow</button>` : ""}
				${open}
			</div>
		</div>
	</header>`;
}

function tpNow(keys, d) {
	const grad = d && d.graduated;
	const prof = d && d.profile;
	const mine = S.monitor.streams.filter(s => keys.includes(s.channel_key));
	mine.forEach(s => { S.itemIndex[s.key] = s; });
	const live = mine.filter(s => s.status === "live");
	const up = mine.filter(s => s.status === "upcoming").sort((a, b) => (a.scheduled_at || 0) - (b.scheduled_at || 0));
	const facts = [];
	if (grad) facts.push(`<span><i class="fa fa-graduation-cap"></i> ${esc(grad)}</span>`);
	else if (!live.length && up[0] && up[0].scheduled_at) facts.push(`<span class="tp-next"><i class="fa fa-clock-o"></i> Next stream ${esc(fmtDate(up[0].scheduled_at))}</span>`);
	else if (!live.length && !up.length) facts.push(`<span class="tp-quiet">Nothing scheduled</span>`);
	if (!grad) for (const x of tpDates(prof).slice(0, 2)) facts.push(`<span>${x.html}</span>`);
	if (d && d.last_streamed && !live.length) facts.push(`<span><i class="fa fa-history"></i> Last streamed ${esc(tpAgo(d.last_streamed))}</span>`);
	let html = `<div class="tp-facts">${facts.join("")}</div>`;
	if (live.length || up.length) {
		const upRow = s => `<li class="tp-up" data-key="${esc(s.key)}" data-context="stream" data-action="cal-launch" tabindex="0">
			<div class="tp-upth">${s.thumbnail ? `<img src="${esc(s.thumbnail)}" alt="" loading="lazy" referrerpolicy="no-referrer">` : ""}</div>
			<div class="tp-uptext"><b>${esc(s.title)}</b><span><i class="fa fa-clock-o"></i> ${esc(s.scheduled_at ? fmtDate(s.scheduled_at) : "Upcoming")}${s.scheduled_at ? ` &middot; ${esc(timeUntil(s.scheduled_at))}` : ""}</span></div></li>`;
		html += `<div class="tp-top ${live.length && up.length ? "two" : ""}">`
			+ (live.length ? `<div class="tp-livecol"><h3 class="tp-h live"><i class="fa fa-circle"></i> Live now</h3><ul class="content-list streams tp-livecard">${live.map(streamItem).join("")}</ul></div>` : "")
			+ (up.length ? `<div class="tp-upcol"><h3 class="tp-h">Upcoming</h3><ul class="tp-uplist">${up.slice(0, 5).map(upRow).join("")}</ul></div>` : "")
			+ `</div>`;
	}
	// their latest posts (from the Posts feed; read-only here - nothing is marked as seen)
	if (S.tweets && S.tweets.posts !== null && S.tweets.list !== null) {
		const ks = new Set(keys);
		const posts = feedPosts().filter(x => ks.has(x.key)).slice(0, 3);
		if (posts.length) html += `<h3 class="tp-h">Latest posts</h3><ul class="tp-posts">${posts.map(x => `<li data-action="open-url" data-url="${esc(x.url || "")}" title="${esc(x.kind === "x" ? "Open on X" : "Open on YouTube")}">
			<i class="fa ${x.kind === "x" ? "fa-twitter" : "fa-youtube-play"}"></i><span class="tp-ptext">${esc((x.text || (x.media && x.media.length ? "(media)" : "")).slice(0, 160))}</span>
			<span class="tp-pwhen">${esc(tweetAgo(x.date))}</span></li>`).join("")}</ul>`;
	}
	return `<section class="tp-now">${html}</section>`;
}

// Posts tab: their tweets + community posts + new outfits, drawn like the Posts page (js/feed.js) but read-only
// for its state: own filter, no seen marks / "Where you left off", the Posts page's filters untouched
const TP_POSTS_PAGE = 40;
function tpPosts(keys) {
	if (!S.tweets || S.tweets.posts === null || S.tweets.list === null)
		return `<div class="loading-big"><span class="spinner"></span></div>`;
	const st = S.tp.posts || (S.tp.posts = { src: "", shown: TP_POSTS_PAGE });
	const all = talentFeedItems(keys);
	const posts = it => it.thread || [it];
	const kinds = { x: it => posts(it).some(p => p.kind === "x"), yt: it => posts(it).some(p => p.kind === "yt"),
		media: it => posts(it).some(p => (p.media || []).length || (p.quote && (p.quote.media || []).length)) };
	const list = st.src && kinds[st.src] ? all.filter(kinds[st.src]) : all;
	if (!all.length) {
		const xOff = !S.settings.tweets_enabled;
		return `<p class="cal-empty">No posts from them in the last two weeks.${xOff ? " (Tweets are off - Settings > Feeds.)" : ""}</p>`;
	}
	const chip = (id, label, n, icon) => `<button type="button" class="tw-chip ${st.src === id ? "on" : ""}" data-action="tp-psrc" data-src="${id}">${icon ? `<i class="fa ${icon}"></i> ` : ""}${esc(label)} <small>${n}</small></button>`;
	const chips = `<div class="tw-chips tp-chips">${chip("", "All", all.length)}${chip("x", "Tweets", all.filter(kinds.x).length, "fa-twitter")}${chip("yt", "YouTube", all.filter(kinds.yt).length, "fa-youtube-play")}${chip("media", "Media", all.filter(kinds.media).length, "fa-picture-o")}</div>`;
	const shown = list.slice(0, st.shown);
	return chips + `<div class="fd-wrap tp-feed"><ul class="fd-list" data-context="post">${feedList(shown, { plain: true })}</ul></div>`
		+ (list.length > shown.length ? `<button type="button" class="btn btn-default icon-and-text small tp-more" data-action="tp-pmore"><i class="fa fa-chevron-down"></i>Show ${Math.min(TP_POSTS_PAGE, list.length - shown.length)} more</button>` : "");
}

// Clips & songs tab (core/sources/clips.py): setlists with jump-to-song, fan clips (EN), their own clip
// channels, collabs - asked when the tab opens (kept 6 h by the app); everything plays in the app's player
function tpMediaLoad(key, force) {
	if (!force && S.tp.media && S.tp.media.key === key) return;
	S.tp.media = { key, data: null, loading: true };
	api().talent_media(key, !!force).then(d => { if (S.tp.media && S.tp.media.key === key) { S.tp.media = { key, data: d || {}, loading: false }; if (S.route.name === "talent") render(false); } })
		.catch(() => { if (S.tp.media && S.tp.media.key === key) S.tp.media = { key, data: { error: "Couldn't load them" }, loading: false }; });
}
function tpDur(s) { s = Math.max(0, Math.round(s || 0)); const h = Math.floor(s / 3600), m = Math.floor(s % 3600 / 60), x = s % 60; return (h ? h + ":" + String(m).padStart(2, "0") : m) + ":" + String(x).padStart(2, "0"); }
function tpVideoAttrs(v, start) {
	return `data-action="tp-play" data-vid="${esc(v.video_id)}" data-title="${esc(v.title || "")}" data-channel="${esc(v.channel || "")}"${start ? ` data-start="${start}"` : ""}`;
}
function tpVideoTile(v, sub) {
	return `<figure class="tp-clip" ${tpVideoAttrs(v)} title="${esc(v.title || "")}"><div class="tp-cthumb"><img src="${esc(v.thumb)}" alt="" loading="lazy" referrerpolicy="no-referrer">${v.duration ? `<span>${tpDur(v.duration)}</span>` : ""}</div>
		<figcaption>${esc(v.title || "")}<small>${esc(sub || "")}${v.date ? ` &middot; ${esc(tweetAgo(v.date))}` : ""}</small></figcaption></figure>`;
}
function tpMedia(main) {
	tpMediaLoad(main, false);
	const m = S.tp.media;
	if (!m || m.loading || !m.data) return `<div class="loading-big"><span class="spinner"></span></div>`;
	const d = m.data;
	let html = `<div class="tp-media-top"><button type="button" class="btn btn-default icon-and-text small" data-action="tp-media-refresh"><i class="fa fa-refresh"></i>Refresh</button></div>`;
	if (d.error) html += `<p class="bk-err"><i class="fa fa-exclamation-triangle"></i> ${esc(d.error)}</p>`;
	if (!d.holodex) html += `<p class="cal-empty"><i class="fa fa-info-circle"></i> Fan clips, collabs and setlists come from Holodex - add your Holodex key in Settings &rsaquo; Accounts &amp; keys.</p>`;
	if ((d.setlists || []).length) {
		html += `<h3 class="tp-h">Songs <small>setlists from Holodex - click a song to play from there</small></h3>` + d.setlists.map(sl =>
			`<details class="tp-setlist" ${d.setlists.indexOf(sl) === 0 ? "open" : ""}><summary><b>${esc(sl.title)}</b> <small>${esc(tweetAgo(sl.date))} &middot; ${sl.songs.length} songs</small></summary>
			<ol>${sl.songs.map(s => `<li ${tpVideoAttrs(sl, s.start)}><span class="tp-at">${tpDur(s.start)}</span> <b>${esc(s.name)}</b>${s.artist ? ` <small>${esc(s.artist)}</small>` : ""}</li>`).join("")}</ol></details>`).join("");
	}
	if ((d.clips || []).length) html += `<h3 class="tp-h">Fan clips <small>English, from Holodex</small></h3><div class="tp-clips">${d.clips.map(v => tpVideoTile(v, v.channel)).join("")}</div>`;
	for (const o of d.own || []) html += `<h3 class="tp-h">${esc(o.channel || "Their clip channel")} <small>latest uploads</small></h3><div class="tp-clips">${o.videos.map(v => tpVideoTile(Object.assign({ channel: o.channel }, v), "")).join("")}</div>`;
	if ((d.collabs || []).length) html += `<h3 class="tp-h">Collabs <small>on other channels, from Holodex</small></h3><div class="tp-clips">${d.collabs.map(v => tpVideoTile(v, v.channel)).join("")}</div>`;
	if (!(d.setlists || []).length && !(d.clips || []).length && !(d.own || []).length && !(d.collabs || []).length && d.holodex && !d.error)
		html += `<p class="cal-empty">Nothing found yet.</p>`;
	return html;
}

// Streams tab: upcoming + the last 60 days, per account if they have several, by day, 30 past streams at a time
const TP_PAGE = 30;
function tpDayKey(ts) { const d = new Date((ts || 0) * 1000); return d.getFullYear() + "-" + d.getMonth() + "-" + d.getDate(); }
function tpDayLabel(ts) { return postDay(ts); }
function tpPastCard(s) {
	const dur = s.ended_at && s.started_at ? Math.max(0, s.ended_at - s.started_at) : 0;
	const extra = { published_text: s.started_at ? tweetAgo(s.started_at) : "", duration_text: dur ? tpDur(dur) : "" };
	// a YouTube archive plays in the app's player; anything else (Twitch, other sites) opens its page in the browser,
	// as before (calendar.js cal-launch on an ended stream)
	if (s.provider === "youtube" && s.video_id) return streamItem(Object.assign({}, s, { status: "video" }, extra));
	return streamItem(Object.assign({}, s, { status: "ended" }, extra)).replace('data-action="launch"', 'data-action="cal-launch"');
}
function tpCardsByDay(list, when) {
	let html = "", day = "";
	for (const s of list) {
		const k = tpDayKey(when(s));
		if (k !== day) { html += `<li class="tp-day">${esc(tpDayLabel(when(s)))}</li>`; day = k; }
		html += tpPastCard(s);
	}
	return html;
}
function tpStreams(keys, d) {
	const st = S.tp.streams || (S.tp.streams = { only: "", shown: TP_PAGE });
	const accounts = ((d && d.follows) || keys.map(k => followOf(k)).filter(Boolean)).map(f => ({ key: `${f.provider}:${f.id}`, f }));
	const only = accounts.some(a => a.key === st.only) ? st.only : "";
	const pick = s => !only || s.channel_key === only;
	const up = S.monitor.streams.filter(s => keys.includes(s.channel_key) && s.status === "upcoming" && pick(s))
		.sort((a, b) => (a.scheduled_at || 0) - (b.scheduled_at || 0));
	const past = ((d && d.history) || []).filter(pick);
	[...up, ...past].forEach(s => { S.itemIndex[s.key] = s; });
	if (!d && !up.length) return `<div class="loading-big"><span class="spinner"></span></div>`;
	const chips = accounts.length > 1 ? `<div class="tw-chips tp-chips">
		<button type="button" class="tw-chip ${only ? "" : "on"}" data-action="tp-sf" data-key="">All accounts</button>
		${accounts.map(a => `<button type="button" class="tw-chip ${only === a.key ? "on" : ""}" data-action="tp-sf" data-key="${esc(a.key)}"><i class="fa ${providerIcon(a.f.provider)}"></i> ${esc(a.f.name || a.f.id)}</button>`).join("")}</div>` : "";
	const hours = Math.round(past.reduce((t, s) => t + Math.max(0, (s.ended_at || s.started_at || 0) - (s.started_at || 0)), 0) / 3600);
	const summary = past.length ? `<p class="tp-sum">${past.length} stream${past.length > 1 ? "s" : ""} in the last 60 days${hours ? ` &middot; ${hours} h live` : ""}</p>` : "";
	const shown = past.slice(0, st.shown);
	return chips
		+ `<h3 class="tp-h">Recent <small>last 60 days</small></h3>${summary}`
		+ (past.length ? `<ul class="content-list streams tp-recent">${tpCardsByDay(shown, s => s.started_at)}</ul>`
			+ (past.length > shown.length ? `<button type="button" class="btn btn-default icon-and-text small tp-more" data-action="tp-more"><i class="fa fa-chevron-down"></i>Show ${Math.min(TP_PAGE, past.length - shown.length)} more</button>` : "")
			: `<p class="cal-empty">No streams recorded in the last 60 days${only ? " on this account" : ""} (the history starts with version 1.17).</p>`);
}

function tpAccounts(main, keys, d) {
	const follows = (d && d.follows) || keys.map(k => followOf(k)).filter(Boolean);
	const status = S.monitor.channel_status || {};
	const rows = follows.map(x => {
		const k = `${x.provider}:${x.id}`, st = status[k] || "";
		return `<div class="talent-platform" data-action="open-url" data-url="${esc(channelUrl(x.provider, x.id, x.handle))}" title="${esc(channelUrl(x.provider, x.id, x.handle))}">
			${platIcon(x.provider)}
			<span class="tp-name">${esc(x.name || x.id)}</span>${x.handle ? ` <small>${esc(x.handle)}</small>` : ""}
			<span class="tp-off ${esc(st)}">${st === "live" ? "Live" : st === "upcoming" ? "Scheduled" : esc(providerName(x.provider))}</span></div>`;
	}).join("");
	const extra = extraRows(keys);
	return `<h3 class="tp-h">Accounts</h3><div class="tp-accounts">${rows}${extra}</div>`;
}

function tpAbout(main, keys, d) {
	if (!d) return `<div class="loading-big"><span class="spinner"></span></div>`;
	const prof = d.profile;
	let html = "";
	if (prof) {
		const { facts, tags, links, srcs } = profileParts(prof, main);
		html += `<div class="profile">
			${prof.image ? `<div class="profile-art"><img src="${esc(prof.image)}" alt="" referrerpolicy="no-referrer"></div>` : ""}
			<div class="profile-main">
				${prof.catch ? `<p class="catch">${esc(prof.catch)}</p>` : ""}
				${prof.intro ? `<p class="intro">${esc(prof.intro).replace(/\n/g, "<br>")}</p>` : ""}
				${tags ? `<div class="hashtags">${tags}</div>` : ""}
				<table class="profile-facts">${facts.join("")}</table>
				${links ? `<div class="profile-links">${links}</div>` : ""}
				${srcs ? `<p class="profile-src">From the ${srcs}.</p>` : ""}
			</div></div>`;
	} else {
		html += `<p class="cal-empty">No profile found yet - it's looked up from their official site or the Virtual YouTuber wiki in the background.</p>`;
	}
	return html + tpOutfits(main, d) + tpPartners(d) + tpAccounts(main, keys, d);
}

// About > Streams often with: collab partners from the stream history (recorded since 1.36.3)
function tpPartners(d) {
	const ps = (d && d.partners) || [];
	if (!ps.length) return "";
	return `<h3 class="tp-h">Streams often with</h3><div class="tp-partners">${ps.map(p => {
		const act = p.key ? `data-action="open-talent" data-key="${esc(p.key)}" title="${esc(p.name)} - their talent page"`
			: `data-action="open-url" data-url="${esc("https://www.youtube.com/channel/" + p.id)}" title="${esc(p.name)} on YouTube"`;
		return `<span class="tp-partner" ${act}>${p.photo ? `<img src="${esc(p.photo)}" alt="" loading="lazy" referrerpolicy="no-referrer">` : `<span class="tp-pav"></span>`}
			<b>${esc(p.name || p.id)}</b><small>${p.count} collab${p.count > 1 ? "s" : ""}</small></span>`;
	}).join("")}</div>`;
}

// About > Outfits (core/sources/outfits.py): outfits first, 3D-model shots folded; "New" until you've seen it
const OUTFIT_NEW_DAYS = 14;
function outfitSeen() { try { return new Set(JSON.parse(localStorage.getItem("outfitsSeen") || "[]")); } catch (e) { return new Set(); } }
function outfitIsNew(o, seen) { return o.first_seen && Date.now() / 1000 - o.first_seen < OUTFIT_NEW_DAYS * 86400 && !seen.has(o.file); }
function tpOutfitsNew(d) {
	const of = d && d.outfits, seen = outfitSeen();
	return of && (of.outfits || []).some(o => !o.model3d && outfitIsNew(o, seen));
}
function tpOutfits(main, d) {
	const of = d && d.outfits;
	if (!of || !(of.outfits || []).length) return "";
	const seen = outfitSeen(), all = of.outfits;
	const pid = "outfits:" + main;
	// the in-app viewer (js/viewer.js) shows these like a post's images
	S.feedById = S.feedById || {};
	S.feedById[pid] = { id: pid, kind: "outfit", url: of.page_url || "", media: all.map(o => ({ type: "photo", url: o.url, thumb: o.thumb, alt: o.name, w: 0, h: 0, poster: "", duration: 0 })) };
	const tile = (o, i) => `<figure class="tp-outfit ${outfitIsNew(o, seen) ? "new" : ""}" data-action="feed-view" data-id="${esc(pid)}" data-i="${i}" title="${esc(o.name + (o.artist ? " - by " + o.artist : ""))}">
		<img src="${esc(o.thumb || o.url)}" alt="" loading="lazy" referrerpolicy="no-referrer">${outfitIsNew(o, seen) ? `<span class="tp-new">New</span>` : ""}
		<figcaption>${esc(o.name)}${o.artist ? `<small>${esc(o.artist)}</small>` : ""}</figcaption></figure>`;
	const main3 = all.map((o, i) => [o, i]).filter(([o]) => !o.model3d), models = all.map((o, i) => [o, i]).filter(([o]) => o.model3d);
	return `<h3 class="tp-h">Outfits <small>${main3.length}</small></h3>
		<div class="tp-outfits">${main3.map(([o, i]) => tile(o, i)).join("")}</div>
		${models.length ? `<details class="tp-3d"><summary>3D model (${models.length})</summary><div class="tp-outfits">${models.map(([o, i]) => tile(o, i)).join("")}</div></details>` : ""}
		<p class="profile-src">From the <a data-action="open-url" data-url="${esc(of.page_url || "")}">${esc(of.source || "wiki")}</a>; checked daily for new outfits.</p>`;
}
function tpMarkOutfitsSeen(d) {
	const of = d && d.outfits;
	if (!of) return;
	const seen = outfitSeen();
	(of.outfits || []).forEach(o => seen.add(o.file));
	try { localStorage.setItem("outfitsSeen", JSON.stringify([...seen].slice(-3000))); } catch (e) { /* storage blocked */ }
}

// Videos tab (the old YouTube channel page): their uploads straight from YouTube - Videos / Streams chips, one chip
// per YouTube account, "Fetch more" paging. Asked when the tab opens and kept while the app runs; Refresh asks again.
S.tpVideos = { acc: "", mode: "videos", cache: {}, info: {} };
function tpYtIds(keys) { return keys.filter(k => k.startsWith("youtube:")).map(k => k.slice(8)); }
function tpVideosEntry(id, mode, force) {
	const V = S.tpVideos, ck = id + "|" + mode;
	if (V.cache[ck] && !force) return V.cache[ck];
	const e = V.cache[ck] = { loading: true, ok: true, items: [], continuation: null };
	const fail = msg => { if (V.cache[ck] === e) { Object.assign(e, { loading: false, ok: false, message: msg }); if (S.route.name === "talent") render(false); } };
	try {
		Promise.resolve(api().channel_page(id, mode, null)).then(r => {
			if (V.cache[ck] !== e) return;
			if (!r || r.ok === false) return fail((r && r.message) || "Couldn't load the videos");
			if (r.info && r.info.name) V.info[id] = r.info;
			Object.assign(e, { loading: false, items: r.items || [], continuation: r.continuation || null });
			if (S.route.name === "talent") render(false);
		}).catch(err => fail(String(err)));
	} catch (err) { fail(String(err)); }
	return e;
}
function tpVideosCurrent() {
	const V = S.tpVideos, ids = tpYtIds(tpKeys(S.route.params.key || "", S.tp.data));
	const id = ids.includes(V.acc) ? V.acc : ids[0];
	return id ? V.cache[id + "|" + V.mode] : null;
}
function tpVideos(keys, d) {
	const V = S.tpVideos, ids = tpYtIds(keys);
	if (!ids.length) return `<p class="cal-empty">No YouTube channel linked to them.</p>`;
	const id = ids.includes(V.acc) ? V.acc : ids[0];
	const e = tpVideosEntry(id, V.mode, false);
	const chip = (on, act, attrs, label) => `<button type="button" class="tw-chip ${on ? "on" : ""}" data-action="${act}" ${attrs}>${label}</button>`;
	const nameOf = i => (V.info[i] && V.info[i].name) || (followOf("youtube:" + i) || {}).name || i;
	const modes = [["videos", "Videos"], ["streams", "Streams"]].map(([m, l]) => chip(V.mode === m, "tp-vmode", `data-mode="${m}"`, l)).join("");
	const accs = ids.length > 1 ? ids.map(i => chip(i === id, "tp-vacc", `data-id="${esc(i)}"`, `<i class="fa fa-youtube-play"></i> ${esc(nameOf(i))}`)).join("") : "";
	const info = V.info[id] || {}, following = !!followOf("youtube:" + id);
	const follow = following ? "" : `<button type="button" class="btn btn-primary icon-and-text small" data-action="tp-follow" data-id="${esc(id)}"
		data-name="${esc(info.name || "")}" data-handle="${esc(info.handle || "")}" data-avatar="${esc(info.avatar || "")}"><i class="fa fa-heart-o"></i>Follow</button>`;
	const bar = `<div class="tw-chips tp-chips tp-vbar">${modes}${accs ? `<span class="tp-vsep"></span>${accs}` : ""}
		<span class="tp-vspace"></span>${follow}<button type="button" class="btn btn-default icon-and-text small" data-action="tp-vrefresh"><i class="fa fa-refresh"></i>Refresh</button></div>`;
	if (e.loading) return bar + `<div class="loading-big"><span class="spinner"></span></div>`;
	if (!e.ok) return bar + `<p class="bk-err"><i class="fa fa-exclamation-triangle"></i> ${esc(e.message || "Something went wrong")}</p>`;
	let body;
	if (!e.items.length) body = `<p class="cal-empty">Nothing to show.</p>`;
	else if (V.mode === "streams") {
		const by = st => e.items.filter(i => i.status === st);
		body = [["live", "Live now"], ["upcoming", "Upcoming"], ["video", "Past streams"]].map(([st, l]) => by(st).length ? `<h3 class="tp-h">${l}</h3>${streamsList(by(st))}` : "").join("");
	} else body = streamsList(e.items);
	return bar + body + (e.continuation ? fetchMoreButton("videos", e.fetching, "tp-vmore") : "");
}

const TP_TABS = [["streams", "Streams"], ["videos", "Videos"], ["posts", "Posts"], ["clips", "Clips & songs"], ["about", "About"]];

function renderTalent(p) {
	const key = p.key || "";
	if (S.tp.key !== key) loadTalentPage(key);
	if (!S.tp.postsAsked && S.tweets && S.tweets.posts === null) {
		S.tp.postsAsked = true;
		Promise.resolve(loadTweets(false)).then(() => { if (S.route.name === "talent") render(false); }).catch(() => {});
	}
	const d = S.tp.key === key ? S.tp.data : null;
	const keys = tpKeys(key, d);
	const main = (d && d.main) || (canonicalKey(key));
	let f = followOf(main) || followOf(key) || ((d && d.follows && d.follows[0]) || {});
	// a YouTube channel you don't follow (search results, collab guests): name / avatar come from its page
	const gi = !f.id && S.tpVideos.info[tpYtIds(keys)[0]];
	if (gi) f = { provider: "youtube", id: tpYtIds(keys)[0], name: gi.name, handle: gi.handle, avatar: gi.avatar };
	const name = (d && d.profile && d.profile.name) || f.name || key;
	const hasYt = tpYtIds(keys).length > 0;
	const tabs0 = TP_TABS.filter(t => t[0] !== "videos" || hasYt);           // Videos only with a YouTube account
	const tab = tabs0.some(t => t[0] === p.tab) ? p.tab : "streams";
	const notFollowed = d && !d.followed;
	const dot = id => id === "about" && tab !== "about" && tpOutfitsNew(d) ? ` <span class="tp-dot" title="New outfit"></span>` : "";
	const tabs = `<ul class="sub-menu tp-tabs" role="tablist">${tabs0.map(([id, label]) => `<li class="${id === tab ? "active" : ""}" role="tab" tabindex="0" aria-selected="${id === tab}" data-action="tp-tab" data-tab="${id}">${esc(label)}${dot(id)}</li>`).join("")}</ul>`;
	// what's live / next / the facts line stay on top of every tab (as before 2.1.3); the tab's own content below
	const body = tpNow(keys, d) + (tab === "about" ? tpAbout(main, keys, d) : tab === "posts" ? tpPosts(keys) : tab === "clips" ? tpMedia(main) : tab === "videos" ? tpVideos(keys, d) : tpStreams(keys, d));
	if (tab === "about" && d) setTimeout(() => tpMarkOutfitsSeen(d), 3000);      // seen once About was open a moment
	return `<div class="talent-page">${tpHeader(main, keys, d, name, f)}
		${tabs}<div class="tp-body">${notFollowed ? `<p class="tp-notfollowed"><i class="fa fa-info-circle"></i> You don't follow ${esc(name)} (any more).</p>` : ""}${body}</div></div>`;
}

ROUTES["talent"] = renderTalent;
// the old profile page opens the talent page (Calendar links, hover card)
ROUTES["profile"] = function (p) {
	S.route = { name: "talent", params: { key: p.key } };
	return renderTalent(S.route.params);
};

Object.assign(ACTIONS, {
	"open-talent": el => { const k = el.dataset.key; if (k) go("talent", { key: canonicalKey(k) }); },
	"tp-play": el => {
		const vid = el.dataset.vid;
		if (!vid) return;
		launch({ key: "youtube:" + vid, provider: "youtube", status: "video", video_id: vid, url: "https://www.youtube.com/watch?v=" + vid,
			channel: el.dataset.channel || "", title: el.dataset.title || "" }, null, el.dataset.start ? +el.dataset.start : undefined);
	},
	"tp-media-refresh": () => { const k = S.tp.media && S.tp.media.key; if (k) { tpMediaLoad(k, true); render(false); } },
	"tp-psrc": el => { S.tp.posts = { src: el.dataset.src || "", shown: TP_POSTS_PAGE }; render(false); },
	"tp-pmore": () => { const st = S.tp.posts || { src: "", shown: TP_POSTS_PAGE }; st.shown += TP_POSTS_PAGE; S.tp.posts = st; render(false); },
	"tp-sf": el => { S.tp.streams = { only: el.dataset.key || "", shown: TP_PAGE }; render(false); },
	"tp-more": () => { const st = S.tp.streams || { only: "", shown: TP_PAGE }; st.shown += TP_PAGE; S.tp.streams = st; render(false); },
	"tp-vmode": el => { S.tpVideos.mode = el.dataset.mode; render(false); },
	"tp-vacc": el => { S.tpVideos.acc = el.dataset.id; render(false); },
	"tp-vrefresh": () => {
		const V = S.tpVideos, ids = tpYtIds(tpKeys(S.route.params.key || "", S.tp.data)), id = ids.includes(V.acc) ? V.acc : ids[0];
		if (id) { tpVideosEntry(id, V.mode, true); render(false); }
	},
	"tp-vmore": async () => {
		const e = tpVideosCurrent(), V = S.tpVideos;
		if (!e || !e.continuation || e.fetching) return;
		const ids = tpYtIds(tpKeys(S.route.params.key || "", S.tp.data)), id = ids.includes(V.acc) ? V.acc : ids[0], mode = V.mode;
		e.fetching = true; render(false);
		let more = null;
		try { more = await api().channel_page(id, mode, e.continuation); } catch (err) { more = null; }
		e.fetching = false;
		if (more && more.ok) {
			const seen = new Set(e.items.map(i => i.video_id));
			e.items = e.items.concat((more.items || []).filter(i => !seen.has(i.video_id)));
			e.continuation = more.continuation;
		} else e.continuation = null;
		if (S.route.name === "talent") render(false);
	},
	"tp-follow": async el => {
		const id = el.dataset.id;
		S.follows = await api().follow({ provider: "youtube", id, name: el.dataset.name, handle: el.dataset.handle, avatar: el.dataset.avatar });
		toast("Following " + (el.dataset.name || id));
		S.tp.key = null;                                      // ask the talent page again (it is followed now)
		render(false);
	},
	"tp-tab": el => { S.route.params = Object.assign({}, S.route.params, { tab: el.dataset.tab }); render(false); },
	"tp-unfollow": () => {
		const d = S.tp.data, f = (d && d.follows && d.follows[0]) || followOf(S.route.params.key);
		if (f) unfollowFlow(f, null);
	},
});

// live state / avatars / talents / accounts change while the page is open: draw it again
onEvt(["monitor", "talents", "avatars", "newchannels", "talent-logos", "tweets", "posts", "outfits"], (data, name) => {
	if (S.route.name !== "talent") return;
	if (name === "outfits" || name === "talents" || name === "newchannels") S.tp.key = null;   // links / accounts / outfits changed: ask again
	render(false);
});

// a notification about a new outfit: open that talent's page
onEvt("goto-talent", data => { if (data) go("talent", { key: data, tab: "about" }); });
onEvt("outfits", data => { if (S.tweets) S.tweets.outfits = (data && data.news) || S.tweets.outfits; });

/* Getting to the talent page (plan step 5): a followed talent's name / avatar anywhere opens it - stream cards,
 * the Talents list, the Calendar, Posts (js/feed.js) - and right-click > Open talent page. Not followed (a
 * collab guest, a search result): what it did before (their channel page / the browser). */
function talentKeyFor(raw) {
	if (!raw) return null;
	const key = canonicalKey(raw);
	return followOf(key) || followOf(raw) ? key : null;
}
function rawKeyFromEl(el) {
	const s = streamFromEl(el);
	if (s) return channelKeyOf(s);
	const c = channelFromEl(el);
	return c ? `${c.provider}:${c.id}` : (el.dataset && el.dataset.key) || null;
}
const _openChannelBeforeTalent = ACTIONS["open-channel"];
ACTIONS["open-channel"] = (el, e) => {
	const key = talentKeyFor(rawKeyFromEl(el));
	return key ? go("talent", { key }) : _openChannelBeforeTalent(el, e);
};
const _openProfileBeforeTalent = ACTIONS["open-profile"];
ACTIONS["open-profile"] = (el, e) => {
	const key = talentKeyFor(el.dataset.key);
	return key ? go("talent", { key }) : _openProfileBeforeTalent(el, e);
};
// right-click menus of streams / channels (app.js) and posts (feed.js)
// (added before the items so far; oshi.js / multiview.js, loaded later, add theirs around it)
addHook("talentMenuItems", (own, key) => {
	const k = talentKeyFor(key);
	return k ? ["-", { icon: "fa-id-card-o", label: "Open talent page", run: () => go("talent", { key: k }) }, ...own] : own;
});
// (Posts' own right-click menu adds "Open talent page" itself - js/feed.js loads after this file)

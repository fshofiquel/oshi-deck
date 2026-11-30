/* The frame (2.1.0): the rail on the far left (Home / Live / Calendar, your oshi as round avatars with a red ring
 * when live, Settings), the navigation column (logo, search, Home / Live / Upcoming / Posts / Calendar / Talents,
 * then "Followed": one entry per talent with a status line) and the active states. The static parts are in
 * index.html (#rail, #main-menu); the oshi avatars (#rail-oshi) and the Followed list (#followed-list) are drawn
 * here from S.follows / S.monitor / S.oshi, and refreshed from updateChrome (hook "chrome") without a page redraw -
 * the HTML is only written when it changed. Loaded last. */
"use strict";

// one entry per talent: {key (main), name, avatar, live (stream|null), up (today's next stream|null), tier}
function railTalents() {
	const now = Date.now() / 1000, endOfDay = new Date().setHours(24, 0, 0, 0) / 1000;
	const streams = (S.monitor && S.monitor.streams) || [];
	return mergeTalents(S.follows || []).map(c => {
		const key = canonicalKey(followKey(c));
		const keys = (S.talentGroups && S.talentGroups[key]) || [key];
		const mine = streams.filter(s => keys.includes(s.channel_key));
		const live = mine.find(s => s.status === "live") || null;
		const up = live ? null : mine.filter(s => s.status === "upcoming" && s.scheduled_at && s.scheduled_at < endOfDay && s.scheduled_at > now - 1800)
			.sort((a, b) => a.scheduled_at - b.scheduled_at)[0] || null;
		return { key, name: c.name || c.handle || c.id, avatar: avatarFor(key, avatarFor(followKey(c), c.avatar)), live, up, tier: oshiTier(key) };
	});
}
function railAvatar(t) {
	const letter = esc((t.name || "?").trim().charAt(0).toUpperCase());
	return `<span class="rv">${t.avatar ? `<img src="${esc(t.avatar)}" alt="" referrerpolicy="no-referrer" data-fallback="logo">` : `<b>${letter}</b>`}</span>`;
}
function railActiveKey() {
	return S.route.name === "talent" && S.route.params && S.route.params.key ? canonicalKey(S.route.params.key) : "";
}
// your oshi, most stars first
function railOshiHtml(talents) {
	const on = railActiveKey();
	return (talents || railTalents()).filter(t => t.tier > 0)
		.sort((a, b) => b.tier - a.tier || a.name.localeCompare(b.name))
		.map(t => `<button type="button" class="rail-btn rail-av${t.live ? " live" : ""}${t.key === on ? " active" : ""}" data-action="open-talent" data-key="${esc(t.key)}" title="${esc(t.name + (t.live ? " (live)" : ""))}" aria-label="${esc(t.name)}">${railAvatar(t)}${t.live ? `<i class="rail-dot"></i>` : ""}</button>`).join("");
}
// the Followed list: live first, then on later today, then the rest by name
function followedListHtml(talents) {
	const on = railActiveKey();
	const rank = t => t.live ? 0 : t.up ? 1 : 2;
	const all = (talents || railTalents()).slice().sort((a, b) => rank(a) - rank(b)
		|| (rank(a) === 1 ? a.up.scheduled_at - b.up.scheduled_at : 0) || a.name.localeCompare(b.name));
	// who's live now (+ starting within the hour); everyone only on request - the full list is the Talents page
	const soon = Date.now() / 1000 + 3600;
	const list = S.followedAll ? all : all.filter(t => t.live || (t.up && t.up.scheduled_at && t.up.scheduled_at < soon));
	const toggle = all.length > list.length || S.followedAll
		? `<button type="button" class="fl-more" data-action="followed-all">${S.followedAll ? "Only who's live" : `Show everyone (${all.length})`}</button>` : "";
	if (!list.length && !S.followedAll) return `<p class="fl-empty">Nobody's live right now.</p>` + toggle;
	return list.map(t => {
		const st = t.live ? `<span class="fl-st live">Playing ${esc(t.live.game || t.live.title || "live")}</span>`
			: t.up ? `<span class="fl-st up">Starts ${esc(fmtDate(t.up.scheduled_at, false))}</span>` : `<span class="fl-st">Offline</span>`;
		return `<button type="button" class="fl-item${t.key === on ? " active" : ""}${t.live ? " live" : ""}" data-action="open-talent" data-key="${esc(t.key)}" title="${esc(t.name)}">
			${railAvatar(t)}<span class="fl-txt"><b class="fl-name">${esc(t.name)}</b>${st}</span>${t.live ? `<i class="fl-dot"></i>` : ""}</button>`;
	}).join("") + toggle;
}
ACTIONS["followed-all"] = () => { S.followedAll = !S.followedAll; updateRail(); };
function railSetHtml(el, html) {
	if (!el || el._html === html) return;
	el._html = html;
	const y = el.scrollTop;
	el.innerHTML = html;
	el.scrollTop = y;
	bindImages(el);
}
function updateRail() {
	const talents = railTalents();
	railSetHtml($("#rail-oshi"), railOshiHtml(talents));
	railSetHtml($("#followed-list"), followedListHtml(talents));
	const n = $("#followed-count"), head = $("#followed-head");
	const liveN = talents.filter(t => t.live).length;
	if (head && head.firstChild) head.firstChild.textContent = S.followedAll ? "Followed" : "Live now";
	if (n) n.textContent = S.followedAll ? (talents.length ? " · " + talents.length : "") : (liveN ? " · " + liveN : "");
	const r = S.route.name;
	// Live is also active on its Upcoming / Big events tabs (they have no item of their own)
	const own = ["myday", "user.followedStreams", "user.followedChannels", "tweets", "calendar", "settings"];
	$$("#rail [data-route], #main-menu [data-route]").forEach(b => {
		const route = b.dataset.route;
		b.classList.toggle("active", route === r || (route === "user.followedStreams" && !own.includes(r) && LIVE_TABS.some(t => t[0] === r)));
	});
}
addHook("chrome", () => { updateRail(); return null; });

/* Your oshi (core/desktop/oshi.py): 1-3 stars per talent - star them on their talent page or by right-click.
 * 1 star: pinned first in Followed streams, "Oshi" filters (streams, Posts), first on My day. 2-3 stars change
 * the notifications (main.py). Also the "My day" page: who's live now, on later today, today's birthdays /
 * anniversaries, and your oshi at a glance. Loaded after feed.js (it extends the Posts filters). */
"use strict";

S.oshi = null;              // {talent main key: 1..3}; null = not loaded yet
S.myday = { dates: null, at: 0 };

function oshiTier(key) {
	if (!S.oshi || !key) return 0;
	const main = canonicalKey(key);
	return S.oshi[main] || S.oshi[key] || 0;
}
// Today: a long oshi list would push everything else down - live ones first, then who streams in the next 24 h,
// then the rest (most stars first); only the first OSHI_SHOWN unless "Show all"
const OSHI_SHOWN = 6;
function oshiShown(keys, streams) {
	const soon = Date.now() / 1000 + 86400;
	const rank = k => {
		const ks = (S.talentGroups && S.talentGroups[k]) || [k];
		const mine = streams.filter(s => ks.includes(s.channel_key));
		if (mine.some(s => s.status === "live")) return 0;
		return mine.some(s => s.status === "upcoming" && (s.scheduled_at || 0) < soon) ? 1 : 2;
	};
	const sorted = keys.map((k, i) => [k, rank(k), i]).sort((a, b) => a[1] - b[1] || a[2] - b[2]).map(x => x[0]);
	return S.myday.allOshi ? sorted : sorted.slice(0, OSHI_SHOWN);
}
function oshiMore(keys) {
	if (keys.length <= OSHI_SHOWN) return "";
	return `<button type="button" class="btn btn-default small md-more" data-action="md-all-oshi">${S.myday.allOshi ? "Show fewer" : `Show all (${keys.length})`}</button>`;
}
ACTIONS["md-all-oshi"] = () => { S.myday.allOshi = !S.myday.allOshi; render(false); };
async function loadOshi() {
	try { S.oshi = (await api().oshi()) || {}; } catch (e) { S.oshi = S.oshi || {}; }
	render(false);
}
function oshiStarsHtml(key) {
	const t = oshiTier(key);
	const tips = ["", "Oshi: pinned first, Oshi filters", "Oshi ★★: + notifications always come, own sound", "Oshi ★★★: + live notification stays on screen, also in full screen"];
	return `<span class="oshi-stars" title="Your oshi - click a star (click the same star again to remove)">${[1, 2, 3].map(i =>
		`<i class="fa ${i <= t ? "fa-star" : "fa-star-o"}" data-action="oshi-set" data-key="${esc(key)}" data-tier="${i <= t && i === t ? 0 : i}" title="${esc(tips[i])}"></i>`).join("")}</span>`;
}
// Talents list: each talent's stars (set them right there; faint until hovered when not an oshi) + "Oshi only"
addHook("channelItem", (html, c, opts) => {
	if (!c || (opts && opts.search) || S.route.name !== "user.followedChannels" || !S.oshi) return html;
	const k = talentKeyFor(followKey(c));
	if (!k) return html;
	return html.replace("</header>", () => `<span class="ci-oshi ${oshiTier(k) ? "" : "none"}">${oshiStarsHtml(k)}</span></header>`);
});
addHook("providerFilterButtons", html => {
	if (S.route.name !== "user.followedChannels" || !S.oshi) return html;
	const on = !!S.oshiOnly;
	return fchip("oshi", 'data-action="oshi-only"', `<i class="fa fa-star"></i>Oshi only`, on, on ? "Showing only your oshi - click to show everyone" : "Show only your oshi") + html;
});
// its own switch (not the shared tag filter): only the Talents list, and your tag filter stays as it was
ACTIONS["oshi-only"] = () => { S.oshiOnly = !S.oshiOnly; render(false); };
ACTIONS["oshi-set"] = async el => {
	const key = canonicalKey(el.dataset.key);
	const tier = +el.dataset.tier || 0;
	try { S.oshi = await api().set_oshi(key, tier); } catch (e) { toast("Couldn't save it"); return; }
	toast(tier ? `Oshi: ${"★".repeat(tier)}` : "Not an oshi any more");
	render(false);
};

// right-click: set the stars
addHook("talentMenuItems", (items, key, name) => {
	const main = talentKeyFor(key);
	if (!main) return items;
	const t = oshiTier(main);
	const set = n => () => ACTIONS["oshi-set"]({ dataset: { key: main, tier: String(n) } });
	return [...items, "-", ...[1, 2, 3].filter(n => n !== t).map(n => ({ icon: "fa-star", label: `Oshi ${"★".repeat(n)}`, run: set(n) })),
		...(t ? [{ icon: "fa-star-o", label: "Not an oshi", run: set(0) }] : [])];
});

// stream cards: stars in the meta line (one per tier); Followed streams: oshi first (more stars first)
addHook("streamItem", (html, s) => {
	const t = s && oshiTier(s.channel_key);
	return t ? fillSlot(html, "stars", Array.from({ length: t }, () => `<i class="fa fa-star oshi-badge t${t}" title="Oshi ${"★".repeat(t)}"></i>`).join("")) : html;
});
addHook("pinStreams", (out, list) => {
	if (S.route.name !== "user.followedStreams" || !S.oshi) return out;
	return out.map((s, i) => [s, i]).sort((a, b) => oshiTier(b[0].channel_key) - oshiTier(a[0].channel_key) || a[1] - b[1]).map(x => x[0]);
});

// the stream filter (tags dropdown): "★ Oshi"
addHook("filtered", list => S.tagFilter === "flag:oshi" || (S.oshiOnly && S.oshi && S.route.name === "user.followedChannels")
	? list.filter(x => oshiTier(x.channel_key || (x.provider && x.id ? `${x.provider}:${x.id}` : ""))) : list);
addHook("tagFilterControl", (html, source) => {
	const saved = S.tagFilter;
	const any = (source || []).some(x => oshiTier(x.channel_key || (x.provider && x.id ? `${x.provider}:${x.id}` : "")));
	if (!any && saved !== "flag:oshi") return html;
	const opt = `<option value="flag:oshi" ${saved === "flag:oshi" ? "selected" : ""}>★ Oshi</option>`;
	if (!html) return `<select class="tag-select" data-tag-select title="Filter"><option value="">All tags</option>${opt}</select><span class="toolbar-gap"></span>`;
	return html.replace(/(<select[^>]*>\s*<option value="">[^<]*<\/option>)/, (m) => m + opt);
});

// Posts: an "Oshi" chip (js/feed.js SRC_TEST / SRC_CHIPS)
SRC_TEST.oshi = p => oshiTier(p.key) > 0;
SRC_CHIPS.splice(1, 0, ["oshi", "Oshi", "fa-star"]);
addHook("feedFilters", (html, items) => {
	const n = items.filter(it => itemPosts(it).some(SRC_TEST.oshi)).length;
	return n || S.tweets.src === "oshi" ? html : html.replace(/<button[^>]*data-src="oshi"[\s\S]*?<\/button>/, "");
});

/* ---------------------------------------------------------------- My day */
function mydayLoadDates() {
	if (Date.now() - S.myday.at < 10 * 60000) return;
	S.myday.at = Date.now();
	const d0 = new Date(); d0.setHours(0, 0, 0, 0);
	const start = Math.floor(d0.getTime() / 1000), end = start + 8 * 86400;
	api().calendar(start, end).then(r => { S.myday.dates = (r && r.dates) || []; if (S.route.name === "myday") render(false); })
		.catch(() => { S.myday.dates = S.myday.dates || []; });
}
function renderMyDay() {
	if (S.oshi === null) loadOshi();
	mydayLoadDates();
	const now = Date.now() / 1000, d0 = new Date(); d0.setHours(0, 0, 0, 0);
	const endOfDay = d0.getTime() / 1000 + 86400;
	const blocked = typeof S.settings.blocked_channels === "object" ? new Set((S.settings.blocked_channels || []).map(b => b && b.key)) : new Set();
	const all = S.monitor.streams.filter(s => !blocked.has(s.channel_key));
	all.forEach(s => { S.itemIndex[s.key] = s; });
	const later = all.filter(s => s.status === "upcoming" && s.scheduled_at && s.scheduled_at < endOfDay)
		.sort((a, b) => (a.scheduled_at || 0) - (b.scheduled_at || 0));
	const dates = S.myday.dates;
	const todayKey = dayKey(d0);
	const dateRow = x => {
		const what = x.kind === "birthday" ? `<i class="fa fa-birthday-cake"></i> Birthday` : x.kind === "anniversary" ? `<i class="fa fa-star"></i> ${ordinal(x.years || 0)} anniversary` : `<i class="fa fa-star"></i> Debut`;
		const when = x.date === todayKey ? "today" : inDays(daysUntil(fromDayKey(x.date)));
		const f = followOf(x.key) || {}, av = avatarFor(x.key, f.avatar);
		return `<li class="md-date ${x.kind || ""} ${x.date === todayKey ? "today" : ""}" data-action="open-talent" data-key="${esc(x.key)}">${av ? `<img class="md-dav" src="${esc(av)}" alt="" referrerpolicy="no-referrer">` : `<span class="md-dav"></span>`}
			<div class="md-dtext"><b>${oshiTier(x.key) ? `<i class="fa fa-star oshi-badge t${oshiTier(x.key)}"></i>` : ""}${esc(x.name || x.key)}</b><span>${what}</span></div><em class="md-when">${esc(when)}</em></li>`;
	};
	const sortedDates = (dates || []).slice().sort((a, b) => (a.date < b.date ? -1 : a.date > b.date ? 1 : 0) || oshiTier(b.key) - oshiTier(a.key));
	// your oshi at a glance
	const oshiKeys = Object.keys(S.oshi || {}).sort((a, b) => (S.oshi[b] - S.oshi[a]) || ((followOf(a) || {}).name || a).localeCompare((followOf(b) || {}).name || b));
	const oshiRow = k => {
		const keys = (S.talentGroups && S.talentGroups[k]) || [k];
		const mine = all.filter(s => keys.includes(s.channel_key));
		const l = mine.find(s => s.status === "live");
		const next = mine.filter(s => s.status === "upcoming").sort((a, b) => (a.scheduled_at || 0) - (b.scheduled_at || 0))[0];
		const f = followOf(k) || {};
		const av = avatarFor(k, f.avatar);
		const status = l ? `<span class="md-live">LIVE</span> ${esc(l.title || "")}` : next ? `Next: ${esc(fmtDate(next.scheduled_at))}` : `<span class="md-quiet">Nothing scheduled</span>`;
		return `<li class="md-oshi ${l ? "is-live" : ""}" data-action="open-talent" data-key="${esc(k)}" tabindex="0"><span class="md-avwrap">${av ? `<img src="${esc(av)}" alt="" referrerpolicy="no-referrer">` : `<span class="md-av"></span>`}</span>
			<b>${esc(f.name || k)}<i class="fa fa-star oshi-badge t${S.oshi[k]}"></i></b><span class="md-status">${status}</span></li>`;
	};
	const today = d0.toLocaleDateString(undefined, { weekday: "long", month: "long", day: "numeric" });
	// Home: its own page (no Live tabs - Live is one click away in the menu)
	return `<header><h2>Today <small>${esc(today)}</small></h2>${quickBar(settingsCog("notifications", "Settings: notifications (your oshi's too)"))}</header><div class="myday">
		${oshiKeys.length ? `<section><h3>Your oshi</h3><ul class="md-oshis">${oshiShown(oshiKeys, all).map(oshiRow).join("")}</ul>${oshiMore(oshiKeys)}</section>`
			: `<p class="md-hint"><i class="fa fa-star-o"></i> Star your oshi on their talent page (or right-click a stream > Oshi ★) - they'll be first here.</p>`}
		<section><h3>Later today <small>${later.length}</small></h3>${later.length ? `<ul class="tl-list">${later.map(tlStreamRow).join("")}</ul>` : `<p class="md-quiet">Nothing else scheduled today.</p>`}</section>
		<section><h3>Birthdays &amp; anniversaries <small>this week</small></h3>${dates === null ? `<div class="loading-big"><span class="spinner"></span></div>`
			: sortedDates.length ? `<ul class="md-dates">${sortedDates.map(dateRow).join("")}</ul>` : `<p class="md-quiet">None this week.</p>`}</section>
	</div>`;
}
ROUTES["myday"] = renderMyDay;

onEvt("oshi", data => { S.oshi = data || {}; render(false); });
onEvt("monitor", () => {
	if (S.oshi === null) loadOshi();
	if (S.route.name === "myday") render(false);
});

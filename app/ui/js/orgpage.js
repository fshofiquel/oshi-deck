/* Company / branch / group pages (docs/plan-groups.md, layout A "channel page"): every talent of a company,
 * branch or group - not only the ones you follow - with a Follow button, the live + upcoming streams of them,
 * the official links and a short summary. Data: api().org_page(org) (shell: org cache, Holodex) - drawn at once
 * from the cache; the "orgs" event says fresh data arrived. Route "org" with {org, branch?, group?}. */
"use strict";

S.orgPaths = S.orgPaths || {};        // org -> {Holodex group name: {branch, group}} (api().org_paths())
S.op = { data: {}, sum: {}, bf: {}, alumni: {} };

function loadOrgPaths() {
	try {
		Promise.resolve(api().org_paths()).then(p => {
			if (p && typeof p === "object") { S.orgPaths = p; if (["talent", "org", "user.followedChannels"].includes(S.route.name)) render(false); }
		}).catch(() => {});
	} catch (e) { /* backend not ready yet: asked again with the next event */ }
}
function opLoad(org, force) {
	const old = S.op.data[org];
	// a failed / key-less answer is asked again after a while (e.g. a Holodex key was added meanwhile)
	const stale = old && old.d && (old.d.ok === false || old.d.no_key) && Date.now() - (old.t || 0) > 30000;
	if (old && !force && !stale && (old.loading || old.d)) return old;
	const e = S.op.data[org] = { loading: true, d: old ? old.d : null, t: Date.now() };
	const done = d => { e.loading = false; e.d = d || { ok: false }; if (S.route.name === "org") render(false); };
	try { Promise.resolve(api().org_page(org)).then(done).catch(() => done(null)); } catch (err) { setTimeout(() => done(null), 0); }
	return e;
}
function opSummary(org, branch, group) {
	const k = [org, branch || "", group || ""].join("|");
	let e = S.op.sum[k];
	if (e) return e.v;
	e = S.op.sum[k] = { v: null };
	try {
		Promise.resolve(api().org_summary(org, branch || null, group || null)).then(v => {
			e.v = v && v.text ? v : null;
			if (e.v && S.route.name === "org") render(false);
		}).catch(() => {});
	} catch (err) { /* nothing */ }
	return null;
}

function opGoAttrs(org, branch, group) {
	return `data-action="op-go" data-org="${esc(org || "")}"${branch ? ` data-branch="${esc(branch)}"` : ""}${group ? ` data-group="${esc(group)}"` : ""}`;
}
function opCrumb(label, org, branch, group) { return `<a class="op-crumb" ${opGoAttrs(org, branch, group)}>${esc(label)}</a>`; }

const OP_LINK_ICONS = { website: "fa-globe", x: "fa-twitter", youtube: "fa-youtube-play" };
function opLinks(links) {
	return (links || []).filter(l => l && l.url).map(l => {
		const label = String(l.url).replace(/^https?:\/\/(www\.)?/, "").replace(/\/+$/, "");
		return `<a class="op-link" data-action="open-url" data-url="${esc(l.url)}" title="${esc(l.url)}"><i class="fa ${OP_LINK_ICONS[l.kind] || "fa-link"}"></i>${esc(label)}</a>`;
	}).join("");
}

// the page's scope: which branch / group the route points at, and its talents
function opScope(d, p) {
	const branches = d.branches || [];
	const flat = !!d.flat || branches.length <= 1;
	const inGroups = b => [].concat(...(b.groups || []).map(g => g.talents || []));
	if (p.group) {
		for (const strict of [true, false]) {
			for (const b of branches) {
				if (strict && p.branch && !flat && b.name !== p.branch) continue;
				// the app's group name, or (links made before org_paths arrived) a raw Holodex group name
				const g = (b.groups || []).find(x => x.name === p.group || (!strict && (x.raw || []).includes(p.group)));
				if (g) return { level: "group", branch: b, group: g, flat, talents: g.talents || [] };
			}
		}
		return { level: "missing", flat, talents: [] };
	}
	if (p.branch && !flat) {
		const b = branches.find(x => x.name === p.branch);
		if (!b) return { level: "missing", flat, talents: [] };
		return { level: "branch", branch: b, flat, talents: inGroups(b) };
	}
	return { level: "company", flat, talents: [].concat(...branches.map(inGroups), d.official || []) };
}
function opUnique(list) { const seen = new Set(); return list.filter(t => t && !seen.has(t.id) && seen.add(t.id)); }

function opTile(t, big) {
	const key = "youtube:" + t.id, f = followOf(key);
	const live = (S.monitor.channel_status || {})[key] === "live";
	const label = t.english_name || t.name || t.id;
	const av = avatarFor(key, t.photo);
	return `<li class="op-tile ${f ? "followed" : ""} ${live ? "live" : ""} ${t.inactive ? "inactive" : ""}" data-provider="youtube" data-id="${esc(t.id)}" data-name="${esc(t.name || label)}" data-avatar="${esc(t.photo || "")}">
		<div class="op-av" data-action="op-open" title="${esc(t.name || label)}">${av ? `<img src="${esc(av)}" alt="" loading="lazy" referrerpolicy="no-referrer">` : ""}${live ? `<span class="op-live">LIVE</span>` : ""}</div>
		<b class="op-name" data-action="op-open" title="${esc(t.name || label)}">${esc(label)}</b>
		${t.subscribers && big ? `<small class="op-subs">${esc(fmtViewers(t.subscribers))} subscribers</small>` : ""}
		${f ? `<button type="button" class="btn btn-default small op-btn" data-action="op-open" title="Open their talent page">Following</button>`
			: `<button type="button" class="btn btn-primary small op-btn" data-action="follow">+ Follow</button>`}</li>`;
}
function opGrid(list, big) { return `<ul class="op-grid ${big ? "big" : ""}">${list.map(t => opTile(t, big)).join("")}</ul>`; }

function opLive(talents, max) {
	const ids = new Set(talents.map(t => "youtube:" + t.id));
	const mine = S.monitor.streams.filter(s => ids.has(s.channel_key) && !s.placeholder && (s.status === "live" || s.status === "upcoming"));
	mine.forEach(s => { S.itemIndex[s.key] = s; });
	const live = mine.filter(s => s.status === "live").sort((a, b) => (b.viewers || 0) - (a.viewers || 0));
	const up = mine.filter(s => s.status === "upcoming").sort((a, b) => (a.scheduled_at || 0) - (b.scheduled_at || 0));
	if (!live.length && !up.length) return "";
	const shown = live.concat(up).slice(0, max || 1000);
	const row = s => `<li class="op-lv ${s.status}" data-key="${esc(s.key)}" data-context="stream" data-action="cal-launch" tabindex="0">
		<div class="op-lvth">${s.thumbnail ? `<img src="${esc(s.thumbnail)}" alt="" loading="lazy" referrerpolicy="no-referrer">` : ""}${s.status === "live" ? `<span class="op-live">LIVE</span>` : ""}</div>
		<div class="op-lvtext"><b>${esc(s.title)}</b><span>${esc(s.channel || "")} &middot; ${s.status === "live" ? `LIVE${s.viewers ? " &middot; " + esc(fmtViewers(s.viewers)) : ""}` : esc(s.scheduled_at ? timeUntil(s.scheduled_at) : "Upcoming")}</span></div></li>`;
	return `<section class="op-sec"><h3 class="op-h">Live &amp; upcoming <small>${live.length} live &middot; ${up.length} soon</small></h3><ul class="op-lvlist">${shown.map(row).join("")}</ul></section>`;
}

function opGroupSec(org, b, g, big, flat) {
	return `<div class="op-group"><h4 class="op-gh">${opCrumb(g.name + " ›", org, flat ? "" : b.name, g.name)}<small>${(g.talents || []).length}</small></h4>${opGrid(g.talents || [], big)}</div>`;
}
function opBranchSec(org, b, withLink) {
	const n = opUnique([].concat(...(b.groups || []).map(g => g.talents || []))).length;
	return `<section class="op-branch"><h3 class="op-bh">${esc(b.name)} <small>${n}</small>${b.note ? `<span class="op-note">${esc(b.note)}</span>` : ""}${withLink ? opCrumb("branch page ›", org, b.name) : ""}</h3>
		${(b.groups || []).map(g => opGroupSec(org, b, g, false, false)).join("")}</section>`;
}

function renderOrg(p) {
	const org = p.org || "";
	const d = opLoad(org, false).d;
	if (!d) return `<div class="org-page"><div class="loading-big"><span class="spinner"></span></div></div>`;
	if (d.ok === false) return `<div class="org-page"><h2 class="op-title-plain">${esc(org)}</h2><p class="cal-empty"><i class="fa fa-info-circle"></i> Add a Holodex API key in Settings &rsaquo; Accounts &amp; keys to see all talents.</p></div>`;
	const sc = opScope(d, p);
	const co = d.company || {}, indie = !!d.independent;
	const cname = co.name || org;
	if (sc.level === "missing") return `<div class="org-page"><p class="cal-empty">That page wasn't found. ${indie ? "" : opCrumb(cname, org)}</p></div>`;
	const talents = opUnique(sc.talents);
	const gRaws = g => [g.name].concat(g.raw || []);
	const raws = sc.level === "group" ? new Set(gRaws(sc.group))
		: sc.level === "branch" ? new Set([].concat(...(sc.branch.groups || []).map(gRaws))) : null;
	const alumni = (d.alumni || []).filter(t => !raws || raws.has(t.group_raw));
	const styled = ORG_STYLES[org] || ORG_STYLES[cname] || {};
	// title, breadcrumb, logo, links
	let title = cname, crumbs = [], links = co.links, logo;
	if (sc.level === "branch") {
		title = sc.branch.name; links = sc.branch.links;
		crumbs = [indie ? "" : opCrumb(cname, org), `<span class="op-cur">${esc(sc.branch.name)}</span>`];
	} else if (sc.level === "group") {
		title = sc.group.name; links = sc.flat ? null : sc.branch.links;
		crumbs = [indie ? "" : opCrumb(cname, org), sc.flat || indie ? "" : opCrumb(sc.branch.name, org, sc.branch.name), `<span class="op-cur">${esc(sc.group.name)}</span>`];
	}
	const logoFile = co.logo || styled.logo;
	if (sc.level === "group") {
		const gl = groupLogo({ label: sc.group.name, value: (sc.group.raw || [])[0] || sc.group.name, org });
		logo = gl ? `<div class="op-logo ${gl.dark ? "dark" : ""}"><img src="${esc(gl.src)}" alt=""></div>` : `<div class="op-logo text"><span>${esc(sc.group.name)}</span></div>`;
	} else logo = `<div class="op-logo ${styled.dark ? "dark" : ""}">${logoFile && hasLogo("orgs", logoFile) ? `<img src="img/orgs/${esc(logoFile)}" alt="">` : `<span>${esc(cname)}</span>`}</div>`;
	const nFol = talents.filter(t => followOf("youtube:" + t.id)).length;
	const stats = `${sc.level === "company" && !sc.flat ? `<span><b>${(d.branches || []).length}</b> branches</span>` : ""}<span><b>${talents.length}</b> talents</span><span><b>${nFol}</b> you follow</span>`;
	const grad = styled.grad ? `style="background:linear-gradient(110deg, ${esc(styled.grad)})"` : "";
	const sum = opSummary(org, sc.level === "company" ? "" : sc.branch.name, sc.level === "group" ? sc.group.name : "");
	const crumbHtml = crumbs.filter(Boolean).join(` <span class="op-sep">›</span> `);
	const head = `<header class="op-head"><div class="op-banner" ${grad}></div>
		<div class="op-id">${logo}<div class="op-title">
			${crumbHtml ? `<div class="op-crumbs">${crumbHtml}</div>` : ""}
			<h2>${esc(title)}</h2>
			${sc.level === "company" && co.parent ? `<div class="op-by">by ${esc(co.parent)}</div>` : ""}
			<div class="op-links">${opLinks(links)}</div></div>
			<div class="op-stats">${stats}</div></div></header>`;
	const summary = sum ? `<p class="op-sum">${esc(sum.text)}${sum.url ? ` <a data-action="open-url" data-url="${esc(sum.url)}">more on the VTuber wiki</a>` : ""}</p>` : "";
	// the talents
	let body;
	if (sc.level === "group") body = opGrid(talents, true);
	else if (sc.level === "branch") body = (sc.branch.groups || []).map(g => opGroupSec(org, sc.branch, g, false, false)).join("");
	else {
		const bs = d.branches || [], pick = S.op.bf[org] && bs.some(b => b.name === S.op.bf[org]) ? S.op.bf[org] : "";
		const chips = !sc.flat ? `<div class="tw-chips op-chips"><button type="button" class="tw-chip ${pick ? "" : "on"}" data-action="op-branch" data-branch="">All</button>${bs.map(b => `<button type="button" class="tw-chip ${pick === b.name ? "on" : ""}" data-action="op-branch" data-branch="${esc(b.name)}">${esc(b.name)}</button>`).join("")}</div>` : "";
		body = chips + (sc.flat ? bs.map(b => (b.groups || []).map(g => opGroupSec(org, b, g, false, true)).join("")).join("")
			: bs.filter(b => !pick || b.name === pick).map(b => opBranchSec(org, b, true)).join(""));
		if ((d.official || []).length && !pick) body += `<section class="op-branch"><h3 class="op-bh">Official channels <small>${d.official.length}</small></h3>${opGrid(d.official, false)}</section>`;
	}
	if (!talents.length) body = d.loading ? `<div class="loading-big"><span class="spinner"></span></div>`
		: d.no_key ? `<p class="cal-empty"><i class="fa fa-info-circle"></i> Add a Holodex API key in Settings &rsaquo; Accounts &amp; keys to see all talents.</p>`
		: `<p class="cal-empty">No talents found.</p>`;
	const akey = [org, p.branch || "", p.group || ""].join("|"), aopen = !!S.op.alumni[akey];
	const alum = alumni.length ? `<section class="op-alumni ${aopen ? "open" : ""}"><button type="button" class="op-ah" data-action="op-alumni" data-key="${esc(akey)}" aria-expanded="${aopen}"><i class="fa fa-caret-${aopen ? "down" : "right"}"></i> Alumni &middot; ${alumni.length}</button>${aopen ? opGrid(alumni, false) : ""}</section>` : "";
	return `<div class="org-page op-${sc.level}">${head}${summary}${opLive(talents, sc.level === "company" ? 4 : 0)}
		<section class="op-sec"><h3 class="op-h">Talents${d.loading ? ` <small><span class="spinner"></span> updating</small>` : ""}</h3>${body}</section>${alum}</div>`;
}
ROUTES["org"] = renderOrg;

Object.assign(ACTIONS, {
	"op-go": el => {
		const ds = (el.closest("[data-org]") || el).dataset;
		if (ds.org) go("org", Object.assign({ org: ds.org }, ds.branch ? { branch: ds.branch } : {}, ds.group ? { group: ds.group } : {}));
	},
	"op-open": el => {
		const t = el.closest("[data-provider][data-id]");
		if (!t) return;
		const id = t.dataset.id, key = "youtube:" + id;
		if (followOf(key)) go("talent", { key: canonicalKey(key) });
		else go("channel", { id, tab: "streams" });
	},
	"op-branch": el => { S.op.bf[S.route.params.org] = el.dataset.branch || ""; render(false); },
	"op-alumni": el => { S.op.alumni[el.dataset.key] = !S.op.alumni[el.dataset.key]; render(false); },
});

// fresh data for an org: ask again (cached answers are instant); the paths change with it
onEvt("orgs", data => {
	const org = data && data.org;
	if (org) {
		// only summaries that had nothing yet are asked again (a found one stays - no flicker)
		for (const k of Object.keys(S.op.sum)) if (k.startsWith(org + "|") && !S.op.sum[k].v) delete S.op.sum[k];
		if (S.op.data[org]) opLoad(org, true);
	}
	loadOrgPaths();
});
onEvt("tags", () => loadOrgPaths());
onEvt("monitor", () => { if (!S._orgPathsAsked) { S._orgPathsAsked = true; loadOrgPaths(); } });

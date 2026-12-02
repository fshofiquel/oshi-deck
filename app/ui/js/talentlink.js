/* A talent's channels on several platforms belong together (core/sources/talents.py, data/talents.json):
 * one entry per talent in Followed > Channels with a row per platform, and their Twitch streams use the
 * main (YouTube) channel's company, group, logo, hover info and profile. Plus the local copies of the
 * followed channels' avatars (core/sources/avatars.py): no rate-limited images. */
"use strict";

S.talentGroups = {};         // main key -> [channel keys]
S.talentMap = {};            // channel key -> main key
S.avatars = {};              // channel key -> blob: URL of the local avatar copy
S.graduated = {};            // channel key -> why it counts as graduated (core/sources/graduation.py)
S.talentAccounts = { x: {}, found: [] };   // their X accounts + found accounts you don't follow yet

// a platform's icon: Font Awesome for YouTube / Twitch, the app's own images for the others
function platIcon(p) {
	if (typeof PLATFORM_ICONS !== "undefined" && PLATFORM_ICONS.includes(p) && hasLogo("platforms", p + ".png")) return `<img class="tp-icon" src="img/platforms/${p}.png" alt="">`;
	return `<i class="fa ${providerIcon(p)}"></i>`;
}

function canonicalKey(key) { return (key && S.talentMap[key]) || key; }

function setTalents(groups) {
	S.talentGroups = groups || {};
	S.talentMap = {};
	for (const [main, keys] of Object.entries(S.talentGroups)) for (const k of keys) S.talentMap[k] = main;
}

// ---------------------------------------------------------------- avatars
function toBlobUrl(dataUrl) {
	try {
		const [head, b64] = dataUrl.split(",");
		const bin = atob(b64), bytes = new Uint8Array(bin.length);
		for (let i = 0; i < bin.length; i++) bytes[i] = bin.charCodeAt(i);
		return URL.createObjectURL(new Blob([bytes], { type: (head.match(/data:([^;]+)/) || [])[1] || "image/jpeg" }));
	} catch (e) { return dataUrl; }
}
function addAvatars(map) {
	for (const [key, src] of Object.entries(map || {})) {
		if (!src) continue;
		const old = S.avatars[key];
		// pictures still loading may use the old copy: free it a minute later, not right away
		if (old && old.startsWith("blob:")) setTimeout(() => URL.revokeObjectURL(old), 60000);
		S.avatars[key] = toBlobUrl(src);
	}
}
// the local copy when there is one, else the web address
function avatarFor(key, url) { return (key && S.avatars[key]) || url || ""; }

// ----------------------------------------------------- Followed > Channels
// one entry per talent: the main channel, with the others attached as c._linked
function mergeTalents(list) {
	const inList = new Set(list.map(followKey));
	const out = [];
	for (const c of list) {
		const key = followKey(c), main = S.talentMap[key];
		if (!main) { out.push(c); continue; }
		if (main !== key && inList.has(main)) continue;           // shown with its main channel
		const linked = (S.talentGroups[main] || []).filter(k => k !== key && inList.has(k))
			.map(k => S.follows.find(f => followKey(f) === k)).filter(Boolean);
		out.push(Object.assign({}, c, { _linked: linked }));
	}
	return out;
}

// Talents row: the other channels of the talent (live dot, click = watch / open, right-click = the channel menu), their X account,
// and the accounts found on their pages that you don't follow (a "+" icon: click = Follow it too)
function accountIcons(c) {
	const group = [c, ...(c._linked || [])];
	const keys = group.map(followKey);
	let out = "";
	for (const l of group.slice(1)) {
		const key = followKey(l);
		const live = S.monitor.streams.some(s => s.channel_key === key && s.status === "live");
		out += `<span class="cr-acc talent-platform ${live ? "live" : ""}" data-action="tp-open" data-key="${esc(key)}" title="${esc(providerName(l.provider))}: ${esc(l.handle || l.name || l.id)}${live ? " - live now" : ""}"
			data-context="channel" data-provider="${esc(l.provider)}" data-id="${esc(l.id)}" data-name="${esc(l.name || "")}" data-handle="${esc(l.handle || "")}" data-avatar="${esc(l.avatar || "")}">${platIcon(l.provider)}</span>`;
	}
	const xh = keys.map(k => S.talentAccounts.x[k]).find(Boolean);
	if (xh) out += `<span class="cr-acc extra" data-action="open-url" data-url="${esc("https://x.com/" + xh)}" title="Their X account: @${esc(xh)}">${platIcon("x")}</span>`;
	for (const f of S.talentAccounts.found || []) {
		if (!keys.includes(f.from_key)) continue;
		out += `<span class="cr-acc extra notfollowed" data-action="nc-follow" data-key="${esc(f.key)}" title="${esc(providerName(f.provider))}: ${esc(f.handle || f.channel_id || f.url)} - click to follow it too">${platIcon(f.provider)}</span>`;
	}
	return out;
}
// their X account and the accounts found on their pages that you don't follow (Follow button)
function extraRows(keys) {
	const ks = new Set(keys);
	let out = "";
	const xh = keys.map(k => S.talentAccounts.x[k]).find(Boolean);
	if (xh) out += `<div class="talent-platform extra" data-action="open-url" data-url="${esc("https://x.com/" + xh)}" title="Their X account">
		${platIcon("x")}<span class="tp-name">@${esc(xh)}</span><span class="tp-off">X</span></div>`;
	for (const c of S.talentAccounts.found || []) {
		if (!ks.has(c.from_key)) continue;
		out += `<div class="talent-platform extra notfollowed" data-action="open-url" data-url="${esc(c.url)}" title="${esc(c.url)}">
			${platIcon(c.provider)}<span class="tp-name">${esc(c.handle || c.channel_id || c.url)}</span>
			<button type="button" class="btn btn-success small tp-follow" data-action="nc-follow" data-key="${esc(c.key)}" title="Follow this account too"><i class="fa fa-heart-o"></i> Follow</button></div>`;
	}
	return out;
}

addHook("channelItem", (html, c, opts) => {
	const key = c ? followKey(c) : "";
	const local = c && S.avatars[key];
	if (local && c.avatar) html = html.replace(`<img src="${esc(c.avatar)}"`, () => `<img src="${esc(local)}"`);
	const grad = c && (S.graduated[key] || (c._linked || []).map(x => S.graduated[followKey(x)]).find(Boolean));
	const badge = grad ? `<span class="grad-badge" title="${esc(grad)} - not checked any more (right-click > Mark as active)"><i class="fa fa-graduation-cap"></i> Graduated</span>` : "";
	if (c && !(opts && opts.search)) {
		// the Talents row: Graduated replaces the status text (the row is dimmed); the talent's other accounts are icons after its own
		if (grad) html = fillSlot(html.replace('class="channel-item channel-row', m => m + " is-grad"), "status", badge);
		return fillSlot(html, "accounts", accountIcons(c));
	}
	if (grad) html = html.replace(/<\/header>/, () => badge + "</header>");
	return html;
});

// -------------------------------------------------------- right-click menu
function talentLinkMenuItems(key, name) {
	if (!key || !followOf(key)) return [];
	const items = [{ icon: "fa-link", label: "Link with another channel...", run: () => openLinkDialog(key, name) }];
	items.push(S.graduated[key]
		? { icon: "fa-undo", label: "Mark as active (check it again)", run: () => markGraduated(key, false) }
		: { icon: "fa-graduation-cap", label: "Mark as graduated (stop checking)", run: () => markGraduated(key, true) });
	if (S.talentMap[key]) items.push({ icon: "fa-chain-broken", label: "Unlink from this talent", run: async () => {
		setTalents(await api().unlink_channel(key));
		toast("Unlinked");
		render(false);
	} });
	return items;
}
async function markGraduated(key, value) {
	S.graduated = (await api().mark_graduated(key, value)) || {};
	toast(value ? "Marked as graduated - not checked any more" : "Marked as active - checked again");
	render(false);
}
async function loadGraduated() {
	try { S.graduated = (await api().graduated()) || {}; S._gradAt = Date.now(); } catch (e) { /* not ready */ }
}

// Unfollow: a talent with several channels -> all of them (after a confirmation), a single platform row -> just that one
function talentChannelsOf(c, target) {
	const key = `${c.provider}:${c.id}`;
	const onRow = target && target.closest && target.closest(".talent-platform");
	const main = S.talentMap[key];
	if (onRow || !main) return [key];
	return (S.talentGroups[main] || [key]).filter(k => S.follows.some(f => followKey(f) === k));
}
function unfollowLabel(c, target) {
	const keys = talentChannelsOf(c, target);
	return keys.length > 1 ? `Unfollow talent (all ${keys.length} channels)` : "Unfollow";
}
// channels that are probably the same talent but aren't linked (an indie's "Bao The Whale Plays",
// "...VODs", "bao" on Twitch): one name / handle starts with the other, or they share a long start
function normName(s) { return String(s || "").toLowerCase().replace(/^@/, "").replace(/[^a-z0-9\u3040-\u30ff\u4e00-\u9fff]/g, ""); }
function sameNameAs(a, b) {
	const xs = [normName(a.name), normName(a.handle)].filter(x => x.length >= 3);
	const ys = [normName(b.name), normName(b.handle)].filter(y => y.length >= 3);
	return xs.some(x => ys.some(y => {
		if (x.startsWith(y) || y.startsWith(x)) return true;
		let n = 0;
		while (n < x.length && n < y.length && x[n] === y[n]) n++;
		return n >= 6;
	}));
}
function lookAlikes(c, keys) {
	const have = new Set(keys);
	return S.follows.filter(f => !have.has(followKey(f)) && sameNameAs(c, f)).map(followKey);
}
async function unfollowFlow(c, target) {
	const keys = talentChannelsOf(c, target);
	const onRow = target && target.closest && target.closest(".talent-platform");
	const similar = onRow ? [] : lookAlikes(c, keys);
	if (keys.length < 2 && !similar.length) {
		S.follows = await api().unfollow(c.provider, c.id);
		render(false);
		return;
	}
	const li = (k, guess) => { const f = followOf(k) || {}; return `<li><label><input type="checkbox" data-unf-key="${esc(k)}" checked>
		<i class="fa ${providerIcon(f.provider)}"></i> ${esc(f.name || k)}${f.handle ? ` <small>${esc(f.handle)}</small>` : ""}${guess ? ` <span class="unf-guess" title="Not linked to this talent - found by its name">same name?</span>` : ""}</label></li>`; };
	confirmModal(`Unfollow ${esc(c.name || "this talent")}?`,
		`<p>${keys.length > 1 ? "This talent's channels" : "This channel"}${similar.length ? " and channels with the same name" : ""} - untick any you want to keep:</p>
		<ul class="unfollow-list">${keys.map(k => li(k, false)).join("")}${similar.map(k => li(k, true)).join("")}</ul>
		<p class="hint">To unfollow just one platform, right-click its row in the talent's entry.</p>`,
		`<button type="button" class="btn btn-danger icon-and-text" data-action="unfollow-talent"><i class="fa fa-heart"></i>Unfollow selected</button>
		 <button type="button" class="btn btn-default icon-and-text" data-action="modal-dismiss"><i class="fa fa-times"></i>Cancel</button>`);
}
ACTIONS["unfollow-talent"] = async () => {
	const keys = $$("input[data-unf-key]").filter(i => i.checked).map(i => i.dataset.unfKey);
	closeModal();
	if (!keys.length) return;
	for (const k of keys) {
		S.follows = await api().unfollow(...splitKey(k));
	}
	toast(`Unfollowed ${keys.length} channel${keys.length > 1 ? "s" : ""}`);
	render(false);
};

// the link picker: a search box over every followed channel (avatars + platform), the same-name ones first;
// a channel link / @handle you don't follow yet can be followed and linked in one go
const LINK_MAX = 60;
function linkLooksLikeChannel(q) { return /^(https?:\/\/|www\.|@|twitch:)|youtube\.com|youtu\.be|twitch\.tv/i.test(q.trim()); }
function linkRow(f, guess) {
	const k = followKey(f), main = S.talentMap[k], mainF = main && main !== k ? followOf(main) : null;
	return `<li class="lk-row" data-action="link-pick" data-key="${esc(k)}" tabindex="0">
		<span class="lk-av">${f.avatar || S.avatars[k] ? `<img src="${esc(avatarFor(k, f.avatar))}" alt="" loading="lazy">` : esc((f.name || "?").slice(0, 1))}</span>
		<span class="lk-text"><b>${esc(f.name || f.id)}</b><small>${platIcon(f.provider)} ${esc(providerName(f.provider))}${f.handle ? ` &middot; ${esc(f.handle)}` : ""}${mainF ? ` &middot; linked to ${esc(mainF.name || main)}` : ""}</small></span>
		${guess ? `<span class="lk-guess" title="Found by its name">same name?</span>` : ""}</li>`;
}
function linkResults(q) {
	const src = followOf(S.linkKey) || {};
	const others = S.follows.filter(f => followKey(f) !== S.linkKey);
	const n = normName(q);
	const guesses = others.filter(f => sameNameAs(src, f));
	const gk = new Set(guesses.map(followKey));
	let list;
	if (n) {
		const hit = f => [f.name, f.handle, f.id].some(x => normName(x).includes(n));
		const starts = f => [f.name, f.handle].some(x => normName(x).startsWith(n));
		list = others.filter(hit).sort((a, b) => (gk.has(followKey(b)) - gk.has(followKey(a))) || (starts(b) - starts(a)) || (a.name || "").localeCompare(b.name || ""));
	} else {
		list = guesses.concat(others.filter(f => !gk.has(followKey(f))).sort((a, b) => (a.name || "").localeCompare(b.name || "")));
	}
	const extra = q.trim() && linkLooksLikeChannel(q) ? `<li class="lk-row lk-new" data-action="link-follow" tabindex="0"><span class="lk-av"><i class="fa fa-plus"></i></span>
		<span class="lk-text"><b>Follow and link &ldquo;${esc(q.trim())}&rdquo;</b><small>A channel you don't follow yet (YouTube link / @handle, twitch.tv/name, ...)</small></span></li>` : "";
	const rows = list.slice(0, LINK_MAX).map(f => linkRow(f, gk.has(followKey(f)))).join("");
	const more = list.length > LINK_MAX ? `<li class="lk-more">${list.length - LINK_MAX} more - type to narrow it down</li>` : "";
	const none = !rows && !extra ? `<li class="lk-more">No followed channel matches. Paste the channel's link (or @handle) to follow and link it.</li>` : "";
	return extra + rows + more + none;
}
function openLinkDialog(key, name) {
	S.linkKey = key;
	confirmModal(`Link ${esc(name || key)}`,
		`<p>Which channel is the same talent? They'll be shown as one, and the other platform takes its company, group, logo and profile.</p>
		<input id="link-q" class="form-control" type="search" autocomplete="off" placeholder="Search your channels, or paste a channel link / @handle" aria-label="Search channels">
		<ul id="link-results" class="link-results">${linkResults("")}</ul>
		<p id="link-error" class="nc-error hidden"></p>`,
		`<button type="button" class="btn btn-default icon-and-text" data-action="modal-dismiss"><i class="fa fa-times"></i>Cancel</button>`);
	const q = document.getElementById("link-q");
	if (q && q.focus) q.focus();
}
document.addEventListener("input", e => {
	if (!e.target.matches || !e.target.matches("#link-q") || S.linkBusy) return;
	const ul = document.getElementById("link-results");
	if (ul) ul.innerHTML = linkResults(e.target.value || "");
});
function linkDone(groups, label) {
	setTalents(groups);
	closeModal();
	toast(label);
	render(false);
}
ACTIONS["link-pick"] = async el => {
	if (!el.dataset.key || !S.linkKey) return;
	linkDone(await api().link_channels(S.linkKey, el.dataset.key), "Linked");
};
ACTIONS["link-follow"] = async el => {
	const q = document.getElementById("link-q"), err = document.getElementById("link-error");
	const text = q ? q.value.trim() : "";
	if (!text || S.linkBusy) return;
	S.linkBusy = true;
	el.classList.add("busy");
	if (q) q.disabled = true;
	const label = el.querySelector("b");
	label.textContent = "Looking it up...";
	let r;
	try { r = await api().follow_and_link(S.linkKey, text); } finally { S.linkBusy = false; if (q) q.disabled = false; }
	if (r && r.follows) S.follows = r.follows;
	if (r && r.ok) {
		S.follows = r.follows || S.follows;
		linkDone(r.talents, `Following and linked ${(r.entry && r.entry.name) || "the channel"}`);
		return;
	}
	el.classList.remove("busy");
	label.textContent = `Follow and link “${text}”`;
	if (err) { err.textContent = (r && r.message) || "Couldn't find that channel"; err.classList.remove("hidden"); }
};

// Talents page: "Same talent?" - a non-YouTube channel that isn't linked yet whose name / handle starts like a
// followed YouTube channel's (amanekanata_hololive ~ @AmaneKanata). Suggestions only: Link or Not the same.
function linkSuggestions() {
	const no = new Set(S.settings.link_suggest_dismissed || []);
	const forms = f => [...new Set([normName(f.name), normName(f.handle)])].filter(x => x.length >= 5);
	const yts = S.follows.filter(f => f.provider === "youtube").map(f => [f, forms(f)]);
	const out = [];
	for (const f of S.follows) {
		const k = followKey(f);
		if (f.provider === "youtube" || S.talentMap[k]) continue;
		let best = null;
		for (const a of forms(f)) for (const [y, ys] of yts) for (const b of ys) {
			if (!(a.startsWith(b) || b.startsWith(a))) continue;
			const len = Math.min(a.length, b.length);
			if (!best || len > best.len) best = { len, y };
		}
		if (best && !no.has(k + "|" + followKey(best.y))) out.push({ from: f, to: best.y });
	}
	return out.sort((a, b) => (a.to.name || "").localeCompare(b.to.name || ""));
}
function linkSuggestPanel() {
	const list = linkSuggestions();
	if (!list.length) return "";
	const shown = S.linkSuggestOpen ? list : list.slice(0, 4);
	const who = f => `<span class="ls-ch">${platIcon(f.provider)} <b>${esc(f.name || f.id)}</b>${f.handle ? ` <small>${esc(f.handle)}</small>` : ""}</span>`;
	const rows = shown.map(x => {
		const a = followKey(x.from), b = followKey(x.to);
		return `<li class="nc-row">
		<span class="nc-text">${who(x.from)} <i class="fa fa-arrows-h ls-eq"></i> ${who(x.to)}</span>
		<button type="button" class="btn btn-success icon-and-text small" data-action="ls-link" data-a="${esc(a)}" data-b="${esc(b)}"><i class="fa fa-link"></i>Link</button>
		<button type="button" class="btn btn-default small icon-and-text" data-action="ls-no" data-a="${esc(a)}" data-b="${esc(b)}" title="Not the same talent - don't suggest it again"><i class="fa fa-times"></i>Not the same</button></li>`;
	}).join("");
	const more = list.length > 4 ? `<a class="nc-more" data-action="ls-toggle">${S.linkSuggestOpen ? "Show fewer" : `Show all ${list.length}`}</a>` : "";
	return `<section class="new-channels link-suggest"><h3><i class="fa fa-link"></i> Same talent? <small>${list.length}</small></h3>
		<p class="nc-hint">Channels you follow that aren't linked to a talent yet, matched by name. Link them to show them as one talent (for any other: right-click a talent &rsaquo; Link with another channel...).</p>
		<ul>${rows}</ul>${more}</section>`;
}
addHook("page:user.followedChannels", html => {
	const panel = linkSuggestPanel();
	return panel ? html.replace(/<\/header>/, () => "</header>" + panel) : html;
});
Object.assign(ACTIONS, {
	"ls-link": async el => {
		el.disabled = true;
		setTalents(await api().link_channels(el.dataset.a, el.dataset.b));
		toast("Linked");
		render(false);
	},
	"ls-no": async el => {
		const pair = el.dataset.a + "|" + el.dataset.b;
		S.settings = await api().save_settings({ link_suggest_dismissed: (S.settings.link_suggest_dismissed || []).concat([pair]) });
		render(false);
	},
	"ls-toggle": () => { S.linkSuggestOpen = !S.linkSuggestOpen; render(false); },
});
ACTIONS["tp-open"] = el => {
	const key = el.dataset.key;
	const live = S.monitor.streams.find(s => s.channel_key === key && s.status === "live");
	if (live) return launch(live);
	const f = followOf(key);
	if (!f) return;
	if (f.provider === "youtube") go("channel", { id: f.id, tab: "streams" });
	else api().open_url(channelUrl(f.provider, f.id, f.handle));
};

// app.js adds talentMenuItems (talents.js) to its menus: add the link items there too
addHook("talentMenuItems", (items, key, name) => [...items, ...talentLinkMenuItems(key, name)]);

// ---------------------------------------------------------------- loading
async function loadTalentsAndAvatars() {
	try { setTalents(await api().talents()); } catch (e) { /* backend not ready */ }
	try { addAvatars(await api().avatars()); } catch (e) { /* backend not ready */ }
	await loadGraduated();
	try { S.talentAccounts = (await api().talent_accounts()) || S.talentAccounts; } catch (e) { /* not ready */ }
	render(false);
}
onEvt("talents", data => { setTalents(data); render(false); });
onEvt("newchannels", () => {
	api().talent_accounts().then(a => { S.talentAccounts = a || S.talentAccounts; if (S.route.name === "user.followedChannels") render(false); }).catch(() => {});
});
onEvt("avatars", data => {
	addAvatars(data);
	if (S.route.name === "user.followedChannels") render(false);
});
onEvt("monitor", () => {
	if (!S._talentsAsked) { S._talentsAsked = true; loadTalentsAndAvatars(); }
	else if (Date.now() - (S._gradAt || 0) > 600000) loadGraduated();      // every 10 min
});

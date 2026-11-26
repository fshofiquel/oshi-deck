/* A talent's channels on several platforms belong together (core/sources/talents.py, data/talents.json):
 * one entry per talent in Followed > Channels with a row per platform, and their Twitch streams use the
 * main (YouTube) channel's company, group, logo, hover info and profile. Plus the local copies of the
 * followed channels' avatars (core/sources/avatars.py): no rate-limited images. */
"use strict";

S.talentGroups = {};         // main key -> [channel keys]
S.talentMap = {};            // channel key -> main key
S.avatars = {};              // channel key -> blob: URL of the local avatar copy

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

function platformRow(c) {
	const key = followKey(c);
	const live = S.monitor.streams.find(s => s.channel_key === key && s.status === "live");
	const up = !live && S.monitor.streams.find(s => s.channel_key === key && s.status === "upcoming");
	const state = live ? `<span class="tp-live"><i class="fa fa-circle"></i> Live</span>`
		: up ? `<span class="tp-up"><i class="fa fa-calendar"></i> ${esc(timeUntil(up.scheduled_at))}</span>` : `<span class="tp-off">offline</span>`;
	return `<div class="talent-platform" data-action="tp-open" data-key="${esc(key)}" title="${esc(c.name || "")}"
		data-context="channel" data-provider="${esc(c.provider)}" data-id="${esc(c.id)}" data-name="${esc(c.name || "")}"
		data-handle="${esc(c.handle || "")}" data-avatar="${esc(c.avatar || "")}">
		<i class="fa ${providerIcon(c.provider)}"></i><span class="tp-name">${esc(c.handle || c.name || c.id)}</span>${state}</div>`;
}

const _channelItemNoLink = channelItem;
channelItem = function (c, opts) {
	const key = c ? followKey(c) : "";
	let html = _channelItemNoLink(c, opts);
	const local = c && S.avatars[key];
	if (local && c.avatar) html = html.replace(`<img src="${esc(c.avatar)}"`, () => `<img src="${esc(local)}"`);
	if (c && c._linked && c._linked.length) {
		const rows = [c, ...c._linked].map(platformRow).join("");
		html = html.replace(/(<div class="text">[\s\S]*?<\/header>)/, (m) => m + `<div class="talent-platforms">${rows}</div>`);
	}
	return html;
};

// -------------------------------------------------------- right-click menu
function talentLinkMenuItems(key, name) {
	if (!key || !followOf(key)) return [];
	const items = [{ icon: "fa-link", label: "Link with another channel...", run: () => openLinkDialog(key, name) }];
	if (S.talentMap[key]) items.push({ icon: "fa-chain-broken", label: "Unlink from this talent", run: async () => {
		setTalents(await api().unlink_channel(key));
		toast("Unlinked");
		render(false);
	} });
	return items;
}
function openLinkDialog(key, name) {
	S.linkKey = key;
	const others = S.follows.filter(f => followKey(f) !== key)
		.sort((a, b) => (a.name || "").localeCompare(b.name || ""));
	confirmModal(`Link ${esc(name || key)}`,
		`<p>Which followed channel is the same talent? They'll be shown as one, and the other platform takes its company, group, logo and profile.</p>
		<select id="link-other" class="link-select">${others.map(f => `<option value="${esc(followKey(f))}">${esc(f.name || f.id)} (${esc(providerName(f.provider))})</option>`).join("")}</select>`,
		`<button type="button" class="btn btn-primary icon-and-text" data-action="link-apply"><i class="fa fa-link"></i>Link</button>
		 <button type="button" class="btn btn-default icon-and-text" data-action="modal-dismiss"><i class="fa fa-times"></i>Cancel</button>`);
}
ACTIONS["link-apply"] = async () => {
	const sel = document.getElementById("link-other");
	if (!sel || !sel.value) return;
	setTalents(await api().link_channels(S.linkKey, sel.value));
	closeModal();
	toast("Linked");
	render(false);
};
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
const _talentMenuItemsNoLink = talentMenuItems;
talentMenuItems = function (key, name) {
	return [..._talentMenuItemsNoLink(key, name), ...talentLinkMenuItems(key, name)];
};

// ---------------------------------------------------------------- loading
async function loadTalentsAndAvatars() {
	try { setTalents(await api().talents()); } catch (e) { /* backend not ready */ }
	try { addAvatars(await api().avatars()); } catch (e) { /* backend not ready */ }
	render(false);
}
const _evtBeforeLink = window.__evt;
window.__evt = (name, data) => {
	if (name === "talents") { setTalents(data); render(false); return; }
	if (name === "avatars") {
		addAvatars(data);
		if (S.route.name === "user.followedChannels") render(false);
		return;
	}
	_evtBeforeLink(name, data);
	if (name === "monitor" && !S._talentsAsked) { S._talentsAsked = true; loadTalentsAndAvatars(); }
};

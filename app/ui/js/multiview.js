/* Multi-stream shortcuts (the multi-stream itself: js/collab.js + core/playback/collab.py):
 * - "Watch all POVs together" for a collab (right-click any of its live cards);
 * - "Watch my live oshi together" (My day, Followed streams) - sound on the most-starred one;
 * - from a live talent's page: "Watch with..." (pick others) / "Add to the multi-stream" (one that's playing);
 * - the setup you used last (layout, quality, chat, sound follows click, glued) is the default next time,
 *   remembered per number of streams. Loaded after oshi.js. */
"use strict";

function mvSetups() { try { return JSON.parse(localStorage.getItem("multiviewSetup") || "{}") || {}; } catch (e) { return {}; } }
function mvSetupFor(n) {
	const all = mvSetups();
	if (all[n]) return all[n];
	const near = Object.keys(all).map(Number).sort((a, b) => Math.abs(a - n) - Math.abs(b - n))[0];   // else the closest count
	return near ? all[near] : null;
}
// a fresh dialog: the remembered setup for this many streams on top of the settings' defaults
function mvDialogDefaults(members, soundKey) {
	const saved = mvSetupFor(members.length) || {};
	return {
		layout: saved.layout || S.settings.collab_layout || "side", chat: saved.chat || S.settings.collab_chat || "none",
		quality: COLLAB_QUALITIES.includes(saved.quality) ? saved.quality : COLLAB_QUALITIES.includes(S.settings.quality) ? S.settings.quality : "best",
		sound: soundKey ? [soundKey] : (members[0] ? [members[0].key] : []),
		follow: saved.follow != null ? !!saved.follow : !!S.settings.collab_follow_click,
		glued: saved.glued != null ? !!saved.glued : S.settings.collab_glued !== false,
	};
}
// open the dialog with these streams already picked
function openMultiview(streams, soundKey) {
	const list = streams.filter(collabPickable);
	if (list.length < 2) { toast("Multi-stream needs at least two live streams"); return; }
	resetCollabSel();
	S.collabSel = { active: false, keys: list.map(s => s.key), addTo: null };
	list.forEach(s => { S.itemIndex[s.key] = s; });
	S.collabDlg = mvDialogDefaults(list, soundKey);
	openCollabDialog();
}

// remembered setup: picked by hand (Watch together) too, and saved when you start one
ACTIONS["collab-next"] = () => {
	// adding to one that's playing keeps the dialog's own defaults; a new one starts from what you used last
	S.collabDlg = S.collabSel.addTo ? null : mvDialogDefaults(collabStreams());
	openCollabDialog();
};
const _collabGoBeforeMv = ACTIONS["collab-go"];
ACTIONS["collab-go"] = async (el, e) => {
	const c = S.collabDlg;
	if (c && !S.collabSel.addTo) {
		const all = mvSetups();
		all[collabStreams().length] = { layout: c.layout, quality: c.quality, chat: c.chat, follow: c.follow, glued: c.glued };
		try { localStorage.setItem("multiviewSetup", JSON.stringify(all)); } catch (err) { /* storage blocked */ }
	}
	return _collabGoBeforeMv(el, e);
};

// collab POVs: the live, pickable streams in the same collab group as this channel's live stream
function mvPovsOf(channelKey) {
	const s = S.monitor.streams.find(x => x.channel_key === channelKey && x.status === "live");
	if (!s || typeof collabGroups !== "function") return [];
	const g = collabGroups(), num = g.byKey[s.key];
	if (!num) return [];
	return S.monitor.streams.filter(x => g.byKey[x.key] === num && collabPickable(x));
}
const _talentMenuBeforeMv = talentMenuItems;
talentMenuItems = function (key, name) {
	const items = _talentMenuBeforeMv(key, name);
	const povs = mvPovsOf(key);
	return povs.length >= 2 ? [{ icon: "fa-object-group", label: `Watch all POVs together (${povs.length})`, run: () => openMultiview(povs, (povs.find(x => x.channel_key === key) || povs[0]).key) }, ...items] : items;
};

// live oshi together
function mvLiveOshi() {
	if (typeof oshiTier !== "function") return [];
	const best = new Map();                  // one stream per talent (their highest-viewer live one)
	for (const s of S.monitor.streams) {
		if (s.status !== "live" || !collabPickable(s) || !oshiTier(s.channel_key)) continue;
		const t = typeof canonicalKey === "function" ? canonicalKey(s.channel_key) : s.channel_key;
		if (!best.has(t) || (s.viewers || 0) > (best.get(t).viewers || 0)) best.set(t, s);
	}
	return [...best.values()].sort((a, b) => oshiTier(b.channel_key) - oshiTier(a.channel_key));
}
function mvOshiButton() {
	const live = mvLiveOshi();
	return live.length >= 2 ? `<button type="button" class="btn btn-default icon-and-text small" data-action="mv-oshi" title="Open every oshi who's live now in one multi-stream (sound on the most-starred)"><i class="fa fa-star"></i>Watch my live oshi (${live.length})</button>` : "";
}
ACTIONS["mv-oshi"] = () => { const live = mvLiveOshi(); openMultiview(live, live[0] && live[0].key); };
const _collabButtonBeforeMv = collabButton;
collabButton = function () { return mvOshiButton() + _collabButtonBeforeMv(); };
const _renderMyDayBeforeMv = ROUTES["myday"];
ROUTES["myday"] = function (p) {
	const html = _renderMyDayBeforeMv(p);
	const btn = mvOshiButton();
	return btn ? html.replace(/(<h3>Live now <small>\d+<\/small>)/, (m) => `${m} ${btn}`) : html;
};

// a live talent's page: Watch with... / Add to the multi-stream
function mvTalentButtons(keys) {
	const live = S.monitor.streams.find(s => keys.includes(s.channel_key) && s.status === "live" && collabPickable(s));
	if (!live) return "";
	const playingCollab = Object.keys(S.collabs || {})[0];
	const playing = playingCollab || Object.values(S.sessions || {}).map(x => x).find(x => ["watching", "launching"].includes(x.state) && !x.vod && x.stream && x.stream.key !== live.key);
	const target = playingCollab || (playing && playing.id);
	return `<div class="mv-talent"><button type="button" class="btn btn-default icon-and-text small" data-action="mv-with" data-key="${esc(live.key)}"><i class="fa fa-object-group"></i>Watch with...</button>
		${target ? `<button type="button" class="btn btn-default icon-and-text small" data-action="mv-add" data-key="${esc(live.key)}" data-target="${esc(target)}"><i class="fa fa-plus"></i>Add to the multi-stream</button>` : ""}</div>`;
}
ACTIONS["mv-with"] = el => {
	resetCollabSel();
	S.collabSel = { active: true, keys: [el.dataset.key], addTo: null };
	go("user.followedStreams");
	renderCollabBar();
	toast("Tick the other streams, then Watch together");
};
ACTIONS["mv-add"] = el => {
	resetCollabSel();
	S.collabSel = { active: false, keys: [el.dataset.key], addTo: el.dataset.target };
	S.collabDlg = null;
	openCollabDialog();
};
const _renderTalentBeforeMv = ROUTES["talent"];
ROUTES["talent"] = function (p) {
	const html = _renderTalentBeforeMv(p);
	const d = S.tp && S.tp.data;
	const keys = typeof tpKeys === "function" ? tpKeys(p.key || "", d) : [p.key];
	const btns = mvTalentButtons(keys);
	return btns ? html.replace(/(<h3 class="tp-h live">[\s\S]*?<\/h3>)/, (m) => m + btns) : html;
};

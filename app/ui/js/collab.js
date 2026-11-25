/* Multi-stream ("collab" in the code): several live streams, each in its own player (their latency
 * differs), arranged in a layout and optionally glued together. Pick them with the Multi-stream
 * button (tick cards -> Watch together), or add streams to one that's already playing.
 * Backend: core/playback/collab.py */
"use strict";

S.collabSel = { active: false, keys: [], addTo: null };
S.collabs = {};
const COLLAB_LAYOUTS = [["side", "Side by side", "fa-columns"], ["grid", "Grid", "fa-th-large"],
	["main_stack", "Main + stack", "fa-th-list"], ["main_row", "Main + row", "fa-window-maximize"], ["free", "Free", "fa-arrows"]];
const COLLAB_QUALITIES = ["best", "1080p60", "1080p", "720p60", "720p", "480p"];

function collabButton() {
	return `<button type="button" class="btn icon-and-text small ${S.collabSel.active ? "btn-primary active" : "btn-default"}" data-action="collab-toggle" title="Multi-stream: pick several live streams and watch them at once"><i class="fa fa-object-group"></i>${S.collabSel.active ? "Picking..." : "Multi-stream"}</button><span class="toolbar-gap"></span>`;
}
function collabPickable(s) {
	if (s.status !== "live") return false;
	return s.provider !== "twitch" || S.settings.twitch_click === "streamlink";
}

const _streamItemPlain = streamItem;
streamItem = function (s) {
	let html = _streamItemPlain(s);
	if (S.collabSel.active && collabPickable(s)) {
		const picked = S.collabSel.keys.includes(s.key);
		html = html.replace('<li class="stream-item', `<li class="stream-item collab-pick ${picked ? "picked" : ""}`)
			.replace('<section class="preview', '<span class="pick-mark"><i class="fa fa-check"></i></span><section class="preview');
	}
	return html;
};

function renderCollabBar() {
	let bar = document.getElementById("collab-bar");
	if (!S.collabSel.active) {
		if (bar) bar.remove();
		return;
	}
	if (!bar) {
		bar = document.createElement("div");
		bar.id = "collab-bar";
		document.body.appendChild(bar);
	}
	const n = S.collabSel.keys.length + (S.collabSel.addTo ? 1 : 0);
	bar.innerHTML = `<span><i class="fa fa-object-group"></i> ${S.collabSel.addTo ? "Add to the multi-stream: " : "Multi-stream: "}${S.collabSel.keys.length} selected</span>
		<button type="button" class="btn btn-success icon-and-text" data-action="collab-next" ${S.collabSel.keys.length && n >= 2 ? "" : "disabled"}><i class="fa fa-play"></i>Watch together</button>
		<button type="button" class="btn btn-danger icon-and-text" data-action="collab-cancel"><i class="fa fa-times"></i>Cancel</button>`;
}

function collabStreams() {
	return S.collabSel.keys.map(k => S.monitor.streams.find(s => s.key === k) || S.itemIndex[k]).filter(Boolean);
}

function openCollabDialog() {
	const list = collabStreams();
	const joining = S.collabSel.addTo && S.collabs[S.collabSel.addTo];
	const playing = S.collabSel.addTo && !joining && S.sessions[S.collabSel.addTo];
	const members = (playing ? [playing.stream] : []).concat(list);
	const c = S.collabDlg = S.collabDlg || {
		layout: S.settings.collab_layout || "side", chat: S.settings.collab_chat || "none",
		quality: COLLAB_QUALITIES.includes(S.settings.quality) ? S.settings.quality : "best",
		sound: joining ? [] : (members[0] ? [members[0].key] : []), follow: !!S.settings.collab_follow_click, glued: S.settings.collab_glued !== false,
	};
	const btns = (items, action, current) => `<div class="radio-buttons horizontal">${items.map(([v, label, icon]) =>
		`<button type="button" class="btn ${current === v ? "checked" : ""}" data-action="${action}" data-value="${v}">${icon ? `<i class="fa ${icon}"></i> ` : ""}${label}</button>`).join("")}</div>`;
	S.modalOther = `<div class="modal-dialog collab-dialog"><div class="modal-header">Watch together</div>
		<div class="modal-body">
			<p class="launch-label">Streams - click to turn each one's sound on or off</p>
			<ul class="collab-list">${members.map(m => {
				const on = c.sound.includes(m.key);
				return `<li class="${on ? "audio" : ""}" data-action="collab-audio" data-key="${esc(m.key)}" title="${on ? "Sound on - click to mute" : "Muted - click for sound"}">
					<i class="fa ${on ? "fa-volume-up" : "fa-volume-off"}"></i><b>${esc(m.channel || m.handle || "")}</b><span>${esc(m.title || "")}</span></li>`;
			}).join("")}</ul>
			<div class="check-box ${c.follow ? "checked" : ""}" data-action="collab-follow"><i></i><div><div>Sound follows the window I click</div><div>Clicking a player gives it the sound and mutes the others</div></div></div>
			${joining ? "" : `<div class="check-box ${c.glued ? "checked" : ""}" data-action="collab-glued"><i></i><div><div>Keep the windows together</div><div>Moving, resizing or minimizing one does the same to all. Turn off to place each window on its own (e.g. a stream next to a karaoke)</div></div></div>`}
			${joining ? "" : `<p class="launch-label">Layout</p>${btns(COLLAB_LAYOUTS, "collab-layout", c.layout)}`}
			<p class="launch-label">Quality</p>${btns(COLLAB_QUALITIES.map(q => [q, qualityLabel(q)]), "collab-quality", c.quality)}
			<p class="launch-label">Chat</p>${btns([["none", "No chat"], ["separate", "Separate windows"], ["docked", "Docked to the stream with sound"]], "collab-chat", c.chat)}
		</div>
		<div class="modal-footer left">
			<button type="button" class="btn btn-success icon-and-text" data-action="collab-go"><i class="fa fa-play"></i>${joining ? "Add" : "Watch together"}</button>
			<button type="button" class="btn btn-danger icon-and-text" data-action="modal-dismiss"><i class="fa fa-times"></i>Cancel</button>
		</div></div>`;
	renderModal();
}

function resetCollabSel() {
	S.collabSel = { active: false, keys: [], addTo: null };
	S.collabDlg = null;
	renderCollabBar();
}

Object.assign(ACTIONS, {
	"collab-toggle": () => {
		const on = !S.collabSel.active;
		resetCollabSel();
		S.collabSel.active = on;
		render(false);
		renderCollabBar();
	},
	"collab-cancel": () => { resetCollabSel(); render(false); },
	"collab-next": () => { S.collabDlg = null; openCollabDialog(); },
	"collab-audio": el => {
		const k = el.dataset.key, snd = S.collabDlg.sound, i = snd.indexOf(k);
		if (i >= 0) snd.splice(i, 1); else snd.push(k);
		openCollabDialog();
	},
	"collab-follow": () => { S.collabDlg.follow = !S.collabDlg.follow; openCollabDialog(); },
	"collab-glued": () => { S.collabDlg.glued = !S.collabDlg.glued; openCollabDialog(); },
	"collab-layout": el => { S.collabDlg.layout = el.dataset.value; openCollabDialog(); },
	"collab-quality": el => { S.collabDlg.quality = el.dataset.value; openCollabDialog(); },
	"collab-chat": el => { S.collabDlg.chat = el.dataset.value; openCollabDialog(); },
	"collab-go": async () => {
		const c = S.collabDlg;
		const g = await api().collab_launch(collabStreams(), c.quality, c.layout, c.sound, c.chat, S.collabSel.addTo, c.follow, c.glued);
		if (!S.collabSel.addTo && S.settings.collab_glued !== c.glued) { S.settings.collab_glued = c.glued; api().save_settings({ collab_glued: c.glued }); }
		if (g) S.collabs[g.id] = g;
		resetCollabSel();
		closeModal();
		go("watching");
	},
	"collab-add": el => {
		// add streams to a collab (or turn a playing stream into one): pick them on the stream page
		resetCollabSel();
		S.collabSel = { active: true, keys: [], addTo: el.dataset.target };
		go("user.followedStreams");
		renderCollabBar();
		toast("Tick the streams to add, then Watch together");
	},
	"collab-mute": el => {
		const sess = S.sessions[el.dataset.session];
		if (sess) api().collab_set_mute(el.dataset.group, sess.id, !sess.muted);
	},
	"collab-set-follow": el => {
		const g = S.collabs[el.dataset.group];
		if (g) api().collab_set_follow(g.id, !g.follow_click);
	},
	"collab-set-glued": el => {
		const g = S.collabs[el.dataset.group];
		if (g) api().collab_set_glued(g.id, !g.glued);
	},
	"collab-set-layout": el => api().collab_set_layout(el.dataset.group, el.dataset.value),
	"collab-close": el => api().collab_close(el.dataset.group),
});

// volume sliders on the Watching page
document.addEventListener("change", e => {
	if (e.target.matches(".collab-volume")) api().collab_set_volume(e.target.dataset.group, e.target.dataset.session, Number(e.target.value));
});
// don't re-render the Watching page while a volume slider is being dragged
document.addEventListener("pointerdown", e => { if (e.target.matches(".collab-volume")) S.draggingVolume = true; });
document.addEventListener("pointerup", () => { S.draggingVolume = false; });

// in pick mode, clicking a card ticks it instead of launching
const _launchAction = ACTIONS.launch;
ACTIONS.launch = el => {
	if (!S.collabSel.active) return _launchAction(el);
	const li = el.closest(".collab-pick");
	if (!li) return toast("Only live streams can be watched together");
	const k = li.dataset.key, i = S.collabSel.keys.indexOf(k);
	if (i >= 0) S.collabSel.keys.splice(i, 1);
	else S.collabSel.keys.push(k);
	render(false);
	renderCollabBar();
};

// Watching page: a sound button on collab streams, a "Collab" button on normal ones, and a header per collab
const _sessionPresentation = sessionPresentation;
sessionPresentation = function (sess) {
	const html = _sessionPresentation(sess);
	const g = sess.collab && S.collabs[sess.collab];
	let extra = "";
	if (g) {
		extra = `<button type="button" class="btn ${sess.muted ? "btn-default" : "btn-success"}" data-action="collab-mute" data-group="${g.id}" data-session="${sess.id}" title="${sess.muted ? "Muted - click for sound" : "Sound on - click to mute"}"><i class="fa ${sess.muted ? "fa-volume-off" : "fa-volume-up"}"></i></button>
			<input type="range" class="collab-volume" min="0" max="130" step="5" value="${sess.volume == null ? 100 : sess.volume}" data-group="${g.id}" data-session="${sess.id}" title="Volume">`;
	} else if (["watching", "launching"].includes(sess.state) && !sess.vod) {
		extra = `<button type="button" class="btn btn-default" data-action="collab-add" data-target="${sess.id}" title="Watch another stream at the same time as this one (multi-stream)"><i class="fa fa-object-group"></i></button>`;
	}
	return html.replace('<button type="button" class="btn btn-hint" data-action="session-chat"',
		extra + '<button type="button" class="btn btn-hint" data-action="session-chat"');
};
const _renderWatching = ROUTES["watching"];
ROUTES["watching"] = function (p) {
	const groups = Object.values(S.collabs).filter(g => g.sessions.some(sid => S.sessions[sid]));
	const head = groups.map(g => `<section class="collab-head">
		<span><i class="fa fa-object-group"></i> Multi-stream · ${g.sessions.filter(sid => S.sessions[sid]).length} streams</span>
		<div class="check-box ${g.glued !== false ? "checked" : ""}" data-action="collab-set-glued" data-group="${g.id}" title="Moving, resizing or minimizing one window does the same to all"><i></i><div><div>Windows together</div></div></div>
		<div class="check-box ${g.follow_click ? "checked" : ""}" data-action="collab-set-follow" data-group="${g.id}"><i></i><div><div>Sound follows clicked window</div></div></div>
		<div class="radio-buttons horizontal">${COLLAB_LAYOUTS.map(([id, label, icon]) => `<button type="button" class="btn ${g.layout === id ? "checked" : ""}" data-action="collab-set-layout" data-group="${g.id}" data-value="${id}" title="${label}"><i class="fa ${icon}"></i></button>`).join("")}</div>
		<button type="button" class="btn btn-primary icon-and-text small" data-action="collab-add" data-target="${g.id}"><i class="fa fa-plus"></i>Add stream</button>
		<button type="button" class="btn btn-danger icon-and-text small" data-action="collab-close" data-group="${g.id}"><i class="fa fa-times"></i>Close all</button>
	</section>`).join("");
	return head + _renderWatching(p);
};

const _evtBeforeCollab = window.__evt;
window.__evt = (name, data) => {
	if (name === "collab") {
		S.collabs[data.id] = data;
		if (S.route.name === "watching") render(false);
		return;
	}
	if (name === "collab-ended") {
		delete S.collabs[data];
		if (S.route.name === "watching") render(false);
		return;
	}
	_evtBeforeCollab(name, data);
};

// last script: start the app
if (window.pywebview && window.pywebview.api) boot();
else window.addEventListener("pywebviewready", boot);

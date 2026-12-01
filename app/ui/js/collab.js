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

function collabButton() { return runHooks("collabButton", collabButtonBase()); }
function collabButtonBase() {
	return `<button type="button" class="btn icon-and-text small ${S.collabSel.active ? "btn-primary active" : "btn-default"}" data-action="collab-toggle" title="Multi-stream: pick several live streams and watch them at once"><i class="fa fa-object-group"></i>${S.collabSel.active ? "Picking..." : "Multi-stream"}</button><span class="toolbar-gap"></span>`;
}
function collabPickable(s) {
	if (s.status !== "live") return false;
	return s.provider !== "twitch" || S.settings.twitch_click === "streamlink";
}

addHook("streamItem", (html, s) => {
	if (S.collabSel.active && collabPickable(s)) {
		const picked = S.collabSel.keys.includes(s.key);
		html = html.replace('<li class="stream-item', `<li class="stream-item collab-pick ${picked ? "picked" : ""}`)
			.replace('<section class="preview', '<span class="pick-mark"><i class="fa fa-check"></i></span><section class="preview');
	}
	return html;
});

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
		S.npGroup = g ? g.id : null;   // open the new group's panel above the bar
		updateNowPlaying();
	},
	"collab-add": el => {
		// add streams to a collab (or turn a playing stream into one): pick them on the stream page
		resetCollabSel();
		S.npGroup = null;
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
	"np-group": el => { S.npGroup = S.npGroup === el.dataset.group ? null : el.dataset.group; updateNowPlaying(); },
});

// volume sliders in the multi-stream panel
document.addEventListener("change", e => {
	if (e.target.matches(".collab-volume")) api().collab_set_volume(e.target.dataset.group, e.target.dataset.session, Number(e.target.value));
});
// don't redraw the panel while a volume slider is being dragged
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

// bottom bar: a sound button on collab streams and a "Collab" button on normal ones
addHook("sessionPresentation", (html, sess) => {
	const g = sess.collab && S.collabs[sess.collab];
	let extra = "";
	if (g) {
		extra = `<button type="button" class="btn ${sess.muted ? "btn-default" : "btn-success"}" data-action="collab-mute" data-group="${g.id}" data-session="${sess.id}" title="${sess.muted ? "Muted - click for sound" : "Sound on - click to mute"}"><i class="fa ${sess.muted ? "fa-volume-off" : "fa-volume-up"}"></i></button>
			<input type="range" class="collab-volume" min="0" max="100" step="1" value="${sess.volume == null ? 100 : sess.volume}" data-group="${g.id}" data-session="${sess.id}" title="Volume">`;
	} else if (["watching", "launching"].includes(sess.state) && !sess.vod) {
		extra = `<button type="button" class="btn btn-default" data-action="collab-add" data-target="${sess.id}" title="Watch another stream at the same time as this one (multi-stream)"><i class="fa fa-object-group"></i></button>`;
	}
	return html.replace('<button type="button" class="btn btn-hint" data-action="session-chat"',
		extra + '<button type="button" class="btn btn-hint" data-action="session-chat"');
});
// the head of a multi-stream group (shown at the top of its panel)
function collabHead(g) {
	return `<section class="collab-head">
		<span><i class="fa fa-object-group"></i> Multi-stream · ${g.sessions.filter(sid => S.sessions[sid]).length} streams</span>
		<div class="check-box ${g.glued !== false ? "checked" : ""}" data-action="collab-set-glued" data-group="${g.id}" title="Moving, resizing or minimizing one window does the same to all"><i></i><div><div>Windows together</div></div></div>
		<div class="check-box ${g.follow_click ? "checked" : ""}" data-action="collab-set-follow" data-group="${g.id}"><i></i><div><div>Sound follows clicked window</div></div></div>
		<div class="radio-buttons horizontal">${COLLAB_LAYOUTS.map(([id, label, icon]) => `<button type="button" class="btn ${g.layout === id ? "checked" : ""}" data-action="collab-set-layout" data-group="${g.id}" data-value="${id}" title="${label}"><i class="fa ${icon}"></i></button>`).join("")}</div>
		<button type="button" class="btn btn-primary icon-and-text small" data-action="collab-add" data-target="${g.id}"><i class="fa fa-plus"></i>Add stream</button>
		<button type="button" class="btn btn-danger icon-and-text small" data-action="collab-close" data-group="${g.id}"><i class="fa fa-times"></i>Close all</button>
	</section>`;
}

onEvt("collab", data => {
	S.collabs[data.id] = data;
	updateNowPlaying();
});
onEvt("collab-ended", data => {
	delete S.collabs[data];
	updateNowPlaying();   // closes the panel when its group ended
});

// last script: start the app
if (window.pywebview && window.pywebview.api) boot();
else window.addEventListener("pywebviewready", boot);

// the bar's controls (mpv IPC): the player reports back, so the buttons don't pretend
Object.assign(ACTIONS, {
	"np-pause": el => { const s = S.sessions[el.dataset.session]; if (s) api().player_pause(s.id, !s.paused); },
	"np-mute": el => { const s = S.sessions[el.dataset.session]; if (s) api().player_mute(s.id, !s.muted); },
	"np-focus": el => { S.npFocus = el.dataset.session; updateNowPlaying(); },
});
document.addEventListener("change", e => {
	if (e.target.matches(".np-volume")) {
		const s = S.sessions[e.target.dataset.session];
		if (s) s.volume = Number(e.target.value);
		api().player_volume(e.target.dataset.session, Number(e.target.value));
	}
	else if (e.target.matches(".np-seek")) { api().player_seek(e.target.dataset.session, Number(e.target.value)); S.seeking = false; }
});
// volume: sent while dragging (at most ~8x a second) and kept in the session right away, so a redraw of the bar (on
// release, or a player update) never snaps the slider back to the old value before mpv confirms the new one
let _npVolTimer = 0, _npVolLast = null;
document.addEventListener("input", e => {
	if (!e.target.matches(".np-volume")) return;
	const sid = e.target.dataset.session, v = Number(e.target.value), s = S.sessions[sid];
	if (s) s.volume = v;
	npVolumeSync(sid, v, e.target);              // the same video's other slider (bar <-> video page) follows
	_npVolLast = [sid, v];
	if (!_npVolTimer) _npVolTimer = setTimeout(() => { _npVolTimer = 0; if (_npVolLast) api().player_volume(_npVolLast[0], _npVolLast[1]); }, 120);
});
document.addEventListener("input", e => {
	if (!e.target.matches(".np-seek")) return;
	const t = e.target.parentNode.querySelector(".np-time");
	if (t) t.textContent = fmtTime(Number(e.target.value));
	e.target.style.setProperty("--np-fill", (e.target.max > 0 ? 100 * e.target.value / e.target.max : 0) + "%");
});
document.addEventListener("pointerdown", e => {
	if (e.target.matches(".np-volume")) S.draggingVolume = true;
	else if (e.target.matches(".np-seek")) S.seeking = true;
});
document.addEventListener("pointerup", () => { S.draggingVolume = false; S.seeking = false; updateNowPlaying(); });
// a cancelled drag (touch, Alt+Tab mid-drag) must not leave the bar frozen
for (const [t, ev] of [[document, "pointercancel"], [window, "blur"]]) t.addEventListener(ev, () => { if (S.seeking || S.draggingVolume) { S.draggingVolume = false; S.seeking = false; updateNowPlaying(); } });
document.addEventListener("keydown", e => {
	if ((e.key === "Enter" || e.key === " ") && e.target.matches && e.target.matches(".np-chip[data-action=np-focus]")) { e.preventDefault(); ACTIONS["np-focus"](e.target); }
});

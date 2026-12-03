/* First-run setup wizard: a step-by-step dialog (Back / Skip / Next + progress dots). Opens once on a fresh
 * install (Python tells us: init().fresh_install) and from Settings > General > Run the setup wizard.
 * It adds no setting code of its own: the settings steps show the very same rows Settings shows (found by
 * title with collectSettingsRows) and edit the same S.draft; imports / oshi / restore use their own actions.
 * Drawn through the modal service (S.modalOther). Loaded last. */
"use strict";

// settings steps list the row titles they show; the others are drawn by a function below
const WIZ_STEPS = [
	{ id: "welcome", title: "Welcome", icon: "fa-hand-peace-o" },
	{ id: "streaming", title: "Streaming", icon: "fa-play-circle",
		info: "Streamlink opens the streams and a player shows them. Both are normally found by themselves.",
		rows: ["Streamlink", "Player executable", "Default quality"] },
	{ id: "accounts", title: "Accounts & keys", icon: "fa-key",
		info: "All optional - each one switches on something extra, and each has its own check button.",
		rows: ["YouTube sign-in", "cookies.txt", "YouTube API key", "Holodex tags", "DeepL key", "X sign-in"] },
	{ id: "import", title: "Who you follow", icon: "fa-download" },
	{ id: "oshi", title: "Your oshi", icon: "fa-star" },
	{ id: "notifications", title: "Notifications", icon: "fa-bullhorn",
		info: "When should the app tell you something is live?",
		rows: ["Notifications", "While in full screen"] },
	{ id: "look", title: "Look", icon: "fa-paint-brush",
		info: "Pick the background, the accent color and the card size. It all changes in Settings > Appearance later.",
		rows: ["Background", "Accent color", "Card size"] },
	{ id: "extras", title: "Extras", icon: "fa-puzzle-piece",
		info: "Ad blocking for videos (uBlock Origin Lite).",
		rows: ["Ad blocking"] },
	{ id: "chat", title: "Chat", icon: "fa-comments",
		info: "Streams play inside the app with their chat beside the video. Pick how the chat looks." },
	{ id: "backups", title: "Backups", icon: "fa-floppy-o",
		info: "Where your backups go: a folder on this PC and / or your Google Drive.",
		rows: ["Backup folder", "Backups"] },
	{ id: "done", title: "Done", icon: "fa-check" },
];

S.wiz = null;               // {step, q, closing, fresh}: set while the wizard is open

function wizActive() { return !!(S.wiz && S.modalOther && S.modalOther.includes('id="wiz"')); }

/* ------------------------------------------------------------ steps */
// the step to go to from `from` in direction `dir` (+1 / -1): the oshi step is skipped with nobody followed
function wizNext(from, dir) {
	let i = from + dir;
	while (i > 0 && i < WIZ_STEPS.length - 1 && WIZ_STEPS[i].id === "oshi" && !S.follows.length) i += dir;
	return Math.max(0, Math.min(WIZ_STEPS.length - 1, i));
}

// what the wizard knows now, in words (welcome + done)
function wizFacts() {
	const st = S.settings || {};
	const oshi = S.oshi ? Object.values(S.oshi).filter(t => t > 0).length : 0;
	return {
		streamlink: !!(st.streamlink_path || "").trim(),
		player: !!((st.player_path || "").trim() || S.mpv),
		follows: S.follows.length,
		oshi,
		signedIn: !!S.signedIn,
	};
}

function wizRowsHtml(step) {
	const { rows } = collectSettingsRows();
	return step.rows.filter(t => rows[t]).map(t => rows[t]).join("");
}

function wizTalents() {
	const seen = new Map();
	for (const f of S.follows) {
		const k = talentKeyFor(followKey(f)) || canonicalKey(followKey(f));
		if (!seen.has(k)) seen.set(k, { key: k, name: f.name || f.handle || k, avatar: avatarFor(followKey(f), f.avatar) });
	}
	return [...seen.values()].sort((a, b) => a.name.localeCompare(b.name));
}
function wizOshiList() {
	const q = ((S.wiz && S.wiz.q) || "").trim().toLowerCase();
	const all = wizTalents().filter(t => !q || t.name.toLowerCase().includes(q));
	const shown = all.slice(0, 60);
	return (shown.length ? `<ul class="wiz-talents">${shown.map(t => `<li><span class="wiz-av">${t.avatar ? `<img src="${esc(t.avatar)}" alt="" loading="lazy">` : ""}</span>
		<span class="wiz-name">${esc(t.name)}</span>${oshiStarsHtml(t.key)}</li>`).join("")}</ul>` : `<p class="hint">No one matches "${esc(q)}".</p>`)
		+ (all.length > shown.length ? `<p class="hint">${all.length - shown.length} more - type a name to find them.</p>` : "");
}

function wizBody(step) {
	const f = wizFacts();
	const found = (ok, label, miss) => `<li class="${ok ? "ok" : "miss"}"><i class="fa ${ok ? "fa-check-circle" : "fa-circle-o"}"></i> ${ok ? label : miss}</li>`;
	if (step.id === "welcome") return `<p class="wiz-lead">This app shows who is live and what is coming up for the streamers you follow, and opens streams in your own player through Streamlink - with notifications, a calendar and a page for every talent.</p>
		<p>A few quick steps set it up. Every step can be skipped, and you can run this again any time from Settings > General.</p>
		<p class="wiz-sub">What it already found</p>
		<ul class="wiz-found">${found(f.streamlink, "Streamlink", "Streamlink not found yet (next step)")}${found(f.player, "A player", "No player chosen - Streamlink's own default is used")}${found(f.follows > 0, f.follows + " followed channel" + (f.follows === 1 ? "" : "s"), "No followed channels yet (step 4)")}</ul>`;
	if (step.id === "import") return `<p class="wiz-lead">Bring in who you follow. <b id="wiz-count">${S.follows.length}</b> followed channel${S.follows.length === 1 ? "" : "s"} so far.</p>
		<div class="wiz-import">
			<div><b><i class="fa fa-youtube-play"></i> Your YouTube subscriptions</b><p class="hint">${S.signedIn ? "Uses your YouTube sign-in." : "Needs the YouTube sign-in or cookies.txt from the Accounts step - go Back to set it up."}</p>
				<button type="button" class="btn btn-primary icon-and-text small" data-action="wiz-import-subs"><i class="fa fa-download"></i>Import subscriptions</button><div class="result" id="subs-result"></div></div>
			${S.settings.lsm_import ? `			<div><b><i class="fa fa-download"></i> A Livestream Monitor file</b><p class="hint">Your <code>livestreams.json</code> (YouTube and Twitch).</p>
				<div class="input-group"><input type="text" id="lsm-path" value="${esc(S.lsmFile)}" placeholder="livestreams.json"><button type="button" class="btn btn-default" data-action="browse-lsm" title="Browse"><i class="fa fa-folder-open"></i></button></div>
				<button type="button" class="btn btn-primary icon-and-text small" data-action="wiz-import-lsm"><i class="fa fa-download"></i>Import</button><div class="result" id="lsm-result"></div></div>` : ""}
			<div><b><i class="fa fa-undo"></i> A backup</b><p class="hint">Restores follows and settings from a backup file and restarts the app.</p>
				<button type="button" class="btn btn-default icon-and-text small" data-action="wiz-restore"><i class="fa fa-undo"></i>Restore from a backup</button></div>
		</div>`;
	if (step.id === "oshi") return `<p class="wiz-lead">Star the talents you follow most: 1 star pins them first, 2-3 stars make their notifications stand out. Click a star again to remove it.</p>
		<div class="input-group"><input type="text" id="wiz-q" placeholder="Find a talent" value="${esc((S.wiz && S.wiz.q) || "")}" autocomplete="off"></div>
		<div id="wiz-oshi-list">${wizOshiList()}</div>`;
	if (step.id === "done") {
		const st = S.settings, line = (ok, text) => `<li class="${ok ? "ok" : "miss"}"><i class="fa ${ok ? "fa-check-circle" : "fa-circle-o"}"></i> ${text}</li>`;
		return `<p class="wiz-lead">That's it. Here is what is set up:</p><ul class="wiz-found">
			${line(f.streamlink, f.streamlink ? "Streamlink is set" : "Streamlink is not set yet (Settings > Streaming)")}
			${line(f.signedIn, f.signedIn ? "Signed in to YouTube" : "Not signed in to YouTube (optional)")}
			${line(f.follows > 0, f.follows + " followed channel" + (f.follows === 1 ? "" : "s"))}
			${line(f.oshi > 0, f.oshi + " oshi")}
			${line(st.notify, st.notify ? "Notifications on" : "Notifications off")}
			${line(true, "Chat: " + (st.chat_livetl !== false ? "HyperChat / LiveTL" : "plain YouTube chat"))}
			${line(true, "Look: " + (st.theme === "grey" ? "grey" : "pitch black") + ", " + (st.accent === "red" ? "red" : "purple") + " accent")}
			${line(st.adblock, st.adblock ? "Ad blocking for videos on" : "Ad blocking for videos off")}
			${line(true, "Backups: " + (st.backup_dir ? esc(st.backup_dir) : "the data\\backups\\full folder"))}</ul>
			<p class="hint">Finish takes you to Live > Today.</p>`;
	}
	if (step.id === "chat") {
		const on = (S.draft || S.settings).chat_livetl !== false, opt = (v, icon, name, text) => `<button type="button" class="wiz-choice ${on === v ? "on" : ""}" data-action="wiz-chat" data-on="${v ? 1 : 0}" aria-pressed="${on === v}">
			<i class="fa ${icon}"></i><b>${name}</b><span>${text}</span></button>`;
		return `<p class="wiz-lead">${esc(step.info)}</p><div class="wiz-choices">
			${opt(true, "fa-language", "HyperChat / LiveTL", "A lighter, faster chat, plus translation filters (LiveTL). Recommended.")}
			${opt(false, "fa-youtube-play", "Plain YouTube chat", "YouTube's own chat, unchanged.")}</div>
			<p class="hint">You can change this any time next to the video, or in Settings > Chat.</p>`;
	}
	const preview = step.id === "look" ? `<div class="wiz-pv-wrap"><span class="hint">Preview</span><div id="wiz-pv" class="wiz-pv ${wizPreviewClass()}"><b>Live now</b><i></i><i></i></div></div>` : "";
	return `<p class="wiz-lead">${esc(step.info || "")}</p>${preview}<div class="wiz-rows">${wizRowsHtml(step)}</div>`;
}
function wizPreviewClass() {
	const d = S.draft || S.settings || {};
	return "pv-" + (d.theme === "grey" ? "grey" : "black") + " pv-" + (d.accent === "red" ? "red" : "purple");
}

/* ------------------------------------------------------------ the dialog */
function wizHtml() {
	const w = S.wiz, n = WIZ_STEPS.length, step = WIZ_STEPS[w.step];
	const dots = WIZ_STEPS.map((s, i) => `<li class="${i === w.step ? "cur" : i < w.step ? "past" : ""} ${s.id === "oshi" && !S.follows.length ? "skipped" : ""}" title="${esc(s.title)}"></li>`).join("");
	const header = `<div class="modal-header"><i class="fa ${step.icon}"></i> ${esc(step.title)}</div>
		<div class="wiz-progress"><ol class="wiz-dots" aria-label="Step ${w.step + 1} of ${n}">${dots}</ol><span>Step ${w.step + 1} of ${n}</span></div>`;
	if (w.closing) return `<div class="modal-dialog wiz" id="wiz">${header}<div class="modal-body"><p class="wiz-lead">Skip the rest of the setup?</p><p class="hint">What you set so far is kept. You can run the wizard again from Settings > General.</p></div>
		<div class="modal-footer left"><button type="button" class="btn btn-default icon-and-text" data-action="wiz-close-no" id="wiz-keep"><i class="fa fa-arrow-left"></i>Keep going</button>
		<button type="button" class="btn btn-danger icon-and-text" data-action="wiz-close-yes"><i class="fa fa-times"></i>Skip the rest</button></div></div>`;
	const last = w.step === n - 1, first = w.step === 0;
	return `<div class="modal-dialog wiz ${w.drawn === w.step ? "no-anim" : ""}" id="wiz" data-step="${step.id}">${header}<div class="modal-body">${wizBody(step)}</div>
		<div class="modal-footer wiz-footer">
			<button type="button" class="btn btn-default icon-and-text" data-action="wiz-close" title="Close (Esc)"><i class="fa fa-times"></i>Close</button>
			<span class="wiz-gap"></span>
			${first ? "" : `<button type="button" class="btn btn-default icon-and-text" data-action="wiz-back"><i class="fa fa-arrow-left"></i>Back</button>`}
			${first || last ? "" : `<button type="button" class="btn btn-default icon-and-text" data-action="wiz-skip" title="Leave this step as it is"><i class="fa fa-step-forward"></i>Skip</button>`}
			${last ? `<button type="button" class="btn btn-success icon-and-text" id="wiz-next" data-action="wiz-finish"><i class="fa fa-check"></i>Finish</button>`
				: `<button type="button" class="btn btn-primary icon-and-text" id="wiz-next" data-action="wiz-next" title="Next (Enter)">${first ? "Get started" : "Next"}<i class="fa fa-arrow-right"></i></button>`}
		</div></div>`;
}
function wizRender(focus) {
	if (!S.wiz) return;
	S.modalOther = wizHtml();
	renderModal();
	S.wiz.drawn = S.wiz.step;
	if (focus) { const b = $(S.wiz.closing ? "#wiz-keep" : "#wiz-next"); if (b && b.focus) b.focus(); }
}
function wizOpen(fresh) {
	if (!S.draft) S.draft = deepCopy(S.settings);
	S.wiz = { step: 0, q: "", closing: false, fresh: !!fresh, drawn: -1, base: deepCopy(S.draft) };
	if (!S.oshi) loadOshi();
	wizRender(true);
	// opened by itself on a new setup: it comes back after a restart until finished, even once follows are imported
	if (fresh && !S.settings.wizard_started) wizSaveKeys({ wizard_started: true });
}
function wizEnd() { S.wiz = null; closeModal(); }

// Only what THIS step changed is saved (Next / Back / Finish) or dropped (Skip): S.draft may also hold unsaved edits
// from the Settings page, and S.settings may have changed elsewhere meanwhile - both are left alone.
function wizChanged() {
	const base = (S.wiz && S.wiz.base) || {};
	return Object.keys(S.draft || {}).filter(k => JSON.stringify(S.draft[k]) !== JSON.stringify(base[k]));
}
async function wizSaveKeys(values) {          // saves these keys on top of the current settings; true when it worked
	if (!Object.keys(values).length) return true;
	try { S.settings = await api().save_settings(Object.assign(deepCopy(S.settings), values)); }
	catch (e) { toast("Couldn't save the settings"); return false; }
	updateChrome();
	return true;
}
async function wizSave(extra = {}) {
	const vals = Object.fromEntries(wizChanged().map(k => [k, deepCopy(S.draft[k])]));
	return wizSaveKeys(Object.assign(vals, extra));
}
function wizDrop() { const base = S.wiz.base; for (const k of wizChanged()) S.draft[k] = deepCopy(base[k]); }
async function wizMove(dir, save) {
	if (!S.wiz) return;
	if (save) { if (!(await wizSave())) return; } else wizDrop();
	S.wiz.step = wizNext(S.wiz.step, dir);
	S.wiz.q = "";
	S.wiz.base = deepCopy(S.draft);
	wizRender(true);
}
async function wizFinish(markDone = true) {
	if (!(await wizSave(markDone ? { wizard_done: true } : {}))) return;   // not saved: stay open
	if (markDone) S.draft.wizard_done = true;
	wizEnd();
}

function wizEscape() { if (S.wiz) { S.wiz.closing = !S.wiz.closing; wizRender(true); } }
// Enter = Next, except on a button / link (they act themselves), in a text box or check box (typing a key and
// pressing Enter mustn't leave the step), or in the closing question
function wizEnter(e) {
	if (!wizActive() || S.wiz.closing) return false;
	const t = e.target && e.target.tagName;
	if (t === "BUTTON" || t === "A" || t === "SELECT" || t === "TEXTAREA" || t === "INPUT") return false;
	if (e.target.closest && e.target.closest(".check-box, .radio-item")) return false;    // Enter on a toggle / choice flips it only
	if (S.wiz.step === WIZ_STEPS.length - 1) wizFinish(); else wizMove(1, true);
	return true;
}

Object.assign(ACTIONS, {
	"wiz-open": () => wizOpen(false),
	"wiz-next": () => wizMove(1, true),
	"wiz-back": () => wizMove(-1, true),
	"wiz-skip": () => wizMove(1, false),
	"wiz-chat": async el => {
		const on = el.dataset.on === "1", r = await api().set_chat_livetl(on);
		if (r && r.ok === false) { toast(r.message || "Couldn't change the chat"); return; }
		S.settings.chat_livetl = on; S.draft = S.draft || {}; S.draft.chat_livetl = on;
		if (S.wiz && S.wiz.base) S.wiz.base.chat_livetl = on;       // already saved by the call: not a pending change of this step
		wizRender(false);
	},
	"wiz-finish": () => wizFinish(),
	"wiz-close": () => wizEscape(),
	"wiz-close-no": () => wizEscape(),
	"wiz-close-yes": () => wizFinish(),
	// the existing import actions (they write into #subs-result / #lsm-result), then the count is refreshed
	"wiz-import-subs": async () => { await ACTIONS["import-subs"](); const c = $("#wiz-count"); if (c) c.textContent = S.follows.length; },
	"wiz-import-lsm": async () => { await ACTIONS["import-lsm"](); const c = $("#wiz-count"); if (c) c.textContent = S.follows.length; },
	// the existing Restore dialog takes over (it restarts the app); the wizard counts as done
	"wiz-restore": async () => {
		if (!(await wizSave({ wizard_done: true }))) return;
		S.wiz = null;
		ACTIONS["rs-open"]();
	},
});

// redraw the step when something redraws the page (a Browse button, an event), but not while typing or in an open list
aroundRender(() => () => {
	if (!wizActive() || S.wiz.closing) return;
	const svc = $("#modal-service");
	if (svc && svc.querySelector && (svc.querySelector(".drop-down.expanded") || (document.activeElement && svc.contains(document.activeElement) && document.activeElement.tagName === "INPUT"))) return;
	if (WIZ_STEPS[S.wiz.step].id === "oshi") {         // a star click: refresh the list only (keeps the scroll + search)
		const list = $("#wiz-oshi-list");
		if (list) { list.innerHTML = wizOshiList(); return; }
	}
	wizRender(false);
});
// the oshi search filters the list in place; the Look preview follows the draft
document.addEventListener("input", e => {
	if (e.target.id !== "wiz-q" || !S.wiz) return;
	S.wiz.q = e.target.value;
	const list = $("#wiz-oshi-list");
	if (list) list.innerHTML = wizOshiList();
});
document.addEventListener("click", () => setTimeout(() => {
	const pv = $("#wiz-pv");
	if (pv && S.wiz) pv.className = "wiz-pv " + wizPreviewClass();
}, 0));

// a fresh install opens it once the window has loaded
addHook("boot", r => { if (S.fresh) wizOpen(true); return r; });

/* ------------------------------------------------- What's new in 2.0 (the rename to Oshi Deck)
 * Shown once to existing users (setting whats_new_2_0_seen), never on a fresh install (the wizard opens there);
 * also from Settings > About. Drawn through the modal service: Escape closes it (app.js). */
const WN_POINTS = [
	"<b>Talent pages</b>: everything about a talent in one place - profile, streams, videos, clips and songs. Mark your <b>oshi</b> with stars for stronger notifications.",
	"<b>One Live page with tabs</b>: Today, Live, Upcoming and Big events.",
	"<b>Multi-stream</b> shortcuts and the <b>Now playing</b> bar along the bottom.",
	"<b>Calendar export</b> for your calendar app.",
	"A <b>new look</b> and a simpler menu.",
	"<b>Safer data</b>: careful saving, automatic backups and <b>Restore</b>.",
	"A <b>setup wizard</b> for new installs (you can run it any time).",
];
function whatsNewHtml() {
	return `<div class="modal-dialog whats-new" id="whats-new"><div class="modal-header"><i class="fa fa-star"></i> What's new in 2.0</div>
		<div class="modal-body">
			<p class="wn-lead">Streamlink YouTube GUI is now <b>Oshi Deck</b>, with a new icon. Your follows, settings, oshi, history and backups are all still here.</p>
			<h4 class="wn-head">New since 1.32</h4>
			<ul class="wn-list">${WN_POINTS.map(p => `<li>${p}</li>`).join("")}</ul>
			<p class="hint">Start <b>Oshi Deck.exe</b> from now on - your shortcuts and autostart were moved over. A pinned taskbar icon may show the old icon, or the app as a separate button, until Windows refreshes it (sign out and in, or restart Explorer) or you pin it again. Windows' notification settings start fresh for the new name (on).</p>
		</div>
		<div class="modal-footer left">
			<button type="button" class="btn btn-default icon-and-text" data-action="wn-wizard"><i class="fa fa-magic"></i>Open the setup wizard</button>
			<button type="button" class="btn btn-primary icon-and-text" data-action="wn-close" id="wn-close" title="Close (Esc)"><i class="fa fa-times"></i>Close</button>
		</div></div>`;
}
// existing users who haven't seen it; never on a fresh install
function wnShouldShow() { return !S.fresh && !!S.settings && !S.settings.whats_new_2_0_seen; }
function wnMarkSeen() {
	if (S.settings.whats_new_2_0_seen) return;
	S.settings.whats_new_2_0_seen = true;
	if (S.draft) S.draft.whats_new_2_0_seen = true;      // a later Settings save keeps it
	if (typeof api === "function") wizSaveKeys({ whats_new_2_0_seen: true });
}
function wnOpen(remember) {
	S.modalSession = null;
	S.modalOther = whatsNewHtml();
	renderModal();
	const b = $("#wn-close");
	if (b && b.focus) b.focus();
	if (remember) wnMarkSeen();
}
Object.assign(ACTIONS, {
	"wn-open": () => wnOpen(false),
	"wn-close": () => closeModal(),
	"wn-wizard": () => { closeModal(); wizOpen(false); },
});
addHook("boot", r => { if (wnShouldShow()) wnOpen(true); return r; });

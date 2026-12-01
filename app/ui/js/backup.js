/* Settings > Main > Backups: backups of your follows / talents / settings (core/desktop/backup.py) into a
 * local folder, and to your own Google Drive once signed in (core/desktop/gdrive.py). */
"use strict";

S.backup = null;             // {backup: {time, file, error, folder}, drive: {configured, signed_in, last_upload, error}}
S.driveSetup = "";

function backupWhen(t) {
	return t ? new Date(t * 1000).toLocaleString(undefined, { dateStyle: "medium", timeStyle: "short" }) : "never";
}

function backupSection() {
	const st = S.backup || { backup: {}, drive: {} };
	const b = st.backup || {}, d = st.drive || {};
	const last = `<div class="bk-status">${b.error ? `<span class="bk-err"><i class="fa fa-exclamation-triangle"></i> ${esc(b.error)}</span>`
		: `<i class="fa fa-check-circle"></i> Last backup: <b>${esc(backupWhen(b.time))}</b>${b.file ? ` <span class="bk-file">${esc(b.file)}</span>` : ""}`}</div>`;
	const folder = `<div class="input-group"><input type="text" data-setting="backup_dir" value="${esc(S.draft.backup_dir || "")}" placeholder="${esc(b.folder || "data\\backups\\full")}">
		<button type="button" class="btn btn-default" data-action="bk-browse" title="Choose a folder"><i class="fa fa-folder-open"></i></button></div>`;
	const now = `<button type="button" class="btn btn-primary icon-and-text small" data-action="bk-now"><i class="fa fa-floppy-o"></i>Back up now</button>
		<button type="button" class="btn btn-default icon-and-text small" data-action="rs-open"><i class="fa fa-undo"></i>Restore...</button>`;
	const driveState = !d.configured ? `<span class="bk-hint">Not set up yet - see "How to set it up" below.</span>`
		: d.signed_in ? `<span class="result ok"><i class="fa fa-check"></i> Signed in to Google Drive</span>${d.last_upload ? ` <span class="bk-hint">last upload ${esc(backupWhen(d.last_upload))}</span>` : ""}`
		: `<span class="bk-hint">Set up - sign in to start uploading.</span>`;
	const driveBtn = !d.configured ? "" : d.signed_in
		? `<button type="button" class="btn btn-default icon-and-text small" data-action="drive-out"><i class="fa fa-sign-out"></i>Sign out</button>`
		: `<button type="button" class="btn btn-primary icon-and-text small" data-action="drive-in"><i class="fa fa-google"></i>Sign in to Google</button>`;
	return `<fieldset><legend>Backups</legend>
		${row("fa-floppy-o", "Backups", "Your followed channels, talent links, graduated marks, settings, stream history, video progress and your own logos - daily, and a few minutes after you change your follows. The last 30 days are kept. Not included: caches the app downloads again, and your sign-ins. Each backup is also uploaded to your Google Drive once you've signed in to it (Accounts &amp; keys &rsaquo; Sign-ins).",
			last + `<div class="bk-row">${now}</div>` + restoreStatusHtml())}
		${row("fa-folder-open", "Backup folder", "Leave empty for the app's data\\backups\\full folder.", folder)}
		${row("fa-key", "API keys", b.password_set ? "Stored encrypted with your backup password (AES-256) - never readable in a backup file." : "Only ever stored encrypted: set a backup password below, otherwise the keys are left out.",
			chk("backup_keys", "Include the API keys (YouTube, Holodex, DeepL, Google Drive client) in the backup"))}
		${row("fa-lock", "Backup password", "Encrypts the API keys inside your backups. Remembered on this PC (protected by your Windows account), so automatic backups keep working; you type it only when restoring keys, e.g. on a new PC. If you forget it, the keys can't be restored - everything else still can.",
			`<div class="bk-row">${b.password_set ? `<span class="result ok"><i class="fa fa-check"></i> Password set</span>` : `<span class="bk-hint">No password set</span>`}</div>
			<div class="input-group"><input type="password" id="bk-password" placeholder="${b.password_set ? "New backup password" : "Backup password"}" autocomplete="new-password"><button type="button" class="btn btn-default" data-action="toggle-secret" title="Show / hide"><i class="fa fa-eye"></i></button></div>
			<div class="input-group"><input type="password" id="bk-password2" placeholder="Type it again" autocomplete="new-password"></div>
			<div class="bk-row"><button type="button" class="btn btn-default icon-and-text small" data-action="bk-password"><i class="fa fa-lock"></i>${b.password_set ? "Change password" : "Set password"}</button>
			${b.password_set ? `<button type="button" class="btn btn-default icon-and-text small" data-action="bk-password-clear"><i class="fa fa-times"></i>Remove</button>` : ""}</div>`)}
		${row("fa-google", "Google Drive", "Uploads each backup to a \"" + esc((S.backup && S.backup.drive && S.backup.drive.folder_name) || "Oshi Deck backups") + "\" folder in your Drive. Uses your own Google OAuth client (free, one-time setup below); the app can only see the files it creates there.",
			`<div class="input-group"><input type="text" data-setting="gdrive_client_id" value="${esc(S.draft.gdrive_client_id || "")}" placeholder="Client ID (...apps.googleusercontent.com)"></div>
			<div class="input-group"><input type="password" data-setting="gdrive_client_secret" value="${esc(S.draft.gdrive_client_secret || "")}" placeholder="Client secret"><button type="button" class="btn btn-default" data-action="toggle-secret" title="Show / hide"><i class="fa fa-eye"></i></button></div>
			<div class="bk-row">${driveBtn} ${driveState}</div>
			${!d.signed_in && typeof signLinkHtml === "function" ? signLinkHtml("drive") : ""}
			${d.error ? `<div class="bk-err"><i class="fa fa-exclamation-triangle"></i> ${esc(d.error)}</div>` : ""}
			<details class="bk-setup"><summary>How to set it up (about 10 minutes, once)</summary><pre>${esc(S.driveSetup || "...")}</pre></details>`)}
	</fieldset>`;
}

settingsPart((html, p) => {
	if ((p.tab || "main") === "main") {
		if (!S.backup) loadBackupStatus();
		html += backupSection();
	}
	return html;
});

async function loadBackupStatus() {
	try {
		S.backup = await api().backup_status();
		S.restoreStatus = await api().restore_status();
	} catch (e) { S.backup = S.backup || { backup: {}, drive: {} }; }
	// the Drive setup guide on its own: a failing status call above mustn't leave it at "..."
	if (!S.driveSetup) { try { S.driveSetup = await api().drive_setup_text(); } catch (e) { /* shown as "..." */ } }
	if (S.route.name === "settings") render(false);
}

Object.assign(ACTIONS, {
	"bk-now": async el => {
		el.disabled = true;
		try {
			const r = await api().backup_now();
			S.backup = r.status || S.backup;
			toast(r.message || (r.ok ? "Backed up" : "Backup failed"));
		} catch (e) {
			toast("Backup failed");
		} finally {
			render(false);
		}
	},
	"bk-browse": async () => {
		const path = await api().pick_folder(S.draft.backup_dir || "");
		if (path) {
			S.draft.backup_dir = path;
			settingsDirtyUpdate();
			render(false);
		}
	},
	"drive-in": async () => {
		// the client ID / secret must be saved first (the sign-in reads them from the settings)
		if (JSON.stringify(S.draft) !== JSON.stringify(S.settings)) S.settings = await api().save_settings(S.draft);
		const r = await api().drive_sign_in();
		if (r.error) toast(r.error); else toast("Sign in to Google in your browser - this updates by itself afterwards");
		if (!r.error && r.url && typeof signLinkSet === "function") { signLinkSet("drive", r.url); render(false); }
	},
	"drive-out": async () => {
		const r = await api().drive_sign_out();
		S.backup = r.status || S.backup;
		toast(r.message || "Signed out");
		render(false);
	},
});

onEvt("backup", data => {
	S.backup = data || S.backup;
	if (S.backup && S.backup.drive && S.backup.drive.signed_in && S.signLinks) delete S.signLinks.drive;
	if (S.route.name === "settings") render(false);
});

/* ---------------------------------------------------------------- Restore from backup
 * core/desktop/restore.py: the chosen parts are applied at the next start (the app restarts), with a safety
 * copy first and an Undo. Dialog steps: pick a backup -> what's in it / what to restore -> confirm. */
S.rs = null;          // {step: "pick" | "what", sources, drive, driveError, info, busy, error}

function restoreStatusHtml() {
	const st = S.restoreStatus || {};
	const when = t => t ? new Date(t * 1000).toLocaleString(undefined, { dateStyle: "medium", timeStyle: "short" }) : "?";
	let html = "";
	if (st.pending && st.pending.state === "failed") {
		html += `<div class="bk-err"><i class="fa fa-exclamation-triangle"></i> The restore of ${esc(st.pending.source || "a backup")} couldn't be applied - your data wasn't changed. ${esc(st.pending.error || "")}
			<div class="bk-row"><button type="button" class="btn btn-default small" data-action="rs-retry">Try again (restarts)</button>
			<button type="button" class="btn btn-default small" data-action="rs-cancel">Drop it</button></div></div>`;
	} else if (st.pending && st.pending.state === "staged") {
		html += `<div class="bk-hint"><i class="fa fa-clock-o"></i> A restore of ${esc(st.pending.source || "a backup")} is waiting for the next start.
			<a data-action="rs-cancel">Drop it</a></div>`;
	}
	if (st.last) {
		html += `<div class="bk-status"><i class="fa fa-history"></i> ${st.last.kind === "undo" ? "Undid a restore" : `Restored from ${esc(st.last.source || "a backup")}`} on ${esc(when(st.last.time))}
			${st.last.undo ? `<button type="button" class="btn btn-default icon-and-text small" data-action="rs-undo"><i class="fa fa-undo"></i>Undo</button>` : ""}</div>`;
	}
	return html;
}

function rsRender() {
	const r = S.rs;
	if (!r) return;
	const when = t => t ? new Date(t * 1000).toLocaleString(undefined, { dateStyle: "medium", timeStyle: "short" }) : "?";
	const size = n => n > 1048576 ? (n / 1048576).toFixed(1) + " MB" : Math.max(1, Math.round(n / 1024)) + " KB";
	const err = r.error ? `<div class="bk-err"><i class="fa fa-exclamation-triangle"></i> ${esc(r.error)}</div>` : "";
	let body, buttons;
	if (r.step === "pick") {
		const src = r.sources || { local: [] };
		const local = src.local.length ? src.local.slice(0, 15).map(b => `<li data-action="rs-pick" data-path="${esc(b.path)}" data-name="${esc(b.name)}">
			<i class="fa fa-file-archive-o"></i><b>${esc(when(b.time))}</b><span>${esc(size(b.size))}</span></li>`).join("") : `<li class="rs-none">No backups in ${esc(src.folder || "the backup folder")} yet.</li>`;
		const drive = !src.drive ? `<p class="bk-hint">Google Drive: sign in under Accounts &amp; keys to restore from there.</p>`
			: r.drive ? (r.drive.length ? `<ul class="rs-list">${r.drive.slice(0, 15).map(b => `<li data-action="rs-pick" data-drive="${esc(b.id)}" data-name="${esc(b.name)}">
				<i class="fa fa-google"></i><b>${esc(when(b.time))}</b><span>${esc(size(b.size))}</span></li>`).join("")}</ul>` : `<p class="bk-hint">No backups in your Drive folder (Drive only shows backups this Google client uploaded).</p>`)
			: `<button type="button" class="btn btn-default icon-and-text small" data-action="rs-drive" ${r.busy ? "disabled" : ""}><i class="fa fa-google"></i>Show my Google Drive backups</button>${r.driveError ? ` <span class="bk-err">${esc(r.driveError)}</span>` : ""}`;
		body = `<p>Which backup? Nothing changes until you confirm on the next step.</p>
			<h4>Your backup folder</h4><ul class="rs-list">${local}</ul>
			<h4>Google Drive</h4>${drive}
			<p><a data-action="rs-browse">Another backup file...</a></p>${r.busy ? `<p class="bk-hint"><i class="fa fa-spinner fa-spin"></i> ${esc(r.busy)}</p>` : ""}${err}`;
		buttons = `<button type="button" class="btn btn-default icon-and-text" data-action="rs-close"><i class="fa fa-times"></i>Cancel</button>`;
	} else {
		const i = r.info;
		const groups = i.groups.map(g => `<li><label class="${g.available ? "" : "rs-off"}"><input type="checkbox" data-rs-group="${esc(g.id)}" ${g.available ? "checked" : "disabled"}>
			<b>${esc(g.label)}</b> <span>${g.available ? esc(g.summary || "") : "not in this backup"}</span></label></li>`).join("");
		const keysPart = i.keys_encrypted || i.has_keys ? `<li><label><input type="checkbox" id="rs-keys"> <b>Also restore the API keys</b> <span>${i.keys_encrypted ? "encrypted - needs the backup password" : ""}</span></label>
			${i.keys_encrypted ? `<div class="input-group rs-pw"><input type="password" id="rs-password" placeholder="Backup password"></div>` : ""}</li>` : "";
		const notes = [i.bad.length ? `Not offered (damaged or unexpected): ${i.bad.join(", ")}` : "", i.ignored.length ? `Ignored (not part of a backup): ${i.ignored.length} file(s)` : ""].filter(Boolean)
			.map(n => `<p class="bk-hint">${esc(n)}</p>`).join("");
		body = `<p>Backup of <b>${esc(when(i.date))}</b> <span class="bk-hint">(${esc(i.name || "")})</span></p>
			<ul class="rs-groups">${groups}
			<li><label><input type="checkbox" id="rs-paths"> <b>Also restore paths and window layout</b> <span>Streamlink / player / yt-dlp paths, backup folder, window sizes - off: this PC's stay</span></label></li>
			${keysPart}</ul>${notes}
			<p class="bk-hint"><i class="fa fa-shield"></i> Before anything changes, the app saves a copy of your current data - you can Undo the restore afterwards. The app restarts to apply it.</p>${err}`;
		buttons = `<button type="button" class="btn btn-danger icon-and-text" data-action="rs-go" ${r.busy ? "disabled" : ""}><i class="fa fa-undo"></i>${r.busy ? esc(r.busy) : "Restore and restart"}</button>
			<button type="button" class="btn btn-default icon-and-text" data-action="rs-back"><i class="fa fa-arrow-left"></i>Back</button>
			<button type="button" class="btn btn-default icon-and-text" data-action="rs-close"><i class="fa fa-times"></i>Cancel</button>`;
	}
	confirmModal("Restore from backup", body, buttons);
}

async function rsInspect(args) {
	S.rs.busy = "Checking the backup..."; S.rs.error = ""; rsRender();
	const i = await api().restore_inspect(args.path || "", args.drive || "", args.name || "").catch(() => ({ ok: false, error: "Couldn't read it" }));
	S.rs.busy = "";
	if (!i || !i.ok) { S.rs.error = (i && i.error) || "Couldn't read that backup"; rsRender(); return; }
	Object.assign(S.rs, { step: "what", info: i });
	rsRender();
}

Object.assign(ACTIONS, {
	"rs-open": async () => {
		S.rs = { step: "pick", sources: null, drive: null, busy: "Looking for backups...", error: "" };
		rsRender();
		S.rs.sources = await api().restore_sources().catch(() => ({ local: [] }));
		S.rs.busy = "";
		rsRender();
	},
	"rs-drive": async () => {
		S.rs.busy = "Asking Google Drive..."; rsRender();
		const r = await api().restore_drive_list().catch(() => ({ ok: false, error: "Couldn't reach Google Drive" }));
		S.rs.busy = "";
		if (r.ok) S.rs.drive = r.items; else S.rs.driveError = r.error;
		rsRender();
	},
	"rs-browse": async () => {
		const p = await api().restore_pick_file();
		if (p) rsInspect({ path: p });
	},
	"rs-pick": el => rsInspect({ path: el.dataset.path, drive: el.dataset.drive, name: el.dataset.name }),
	"rs-back": () => { Object.assign(S.rs, { step: "pick", error: "" }); rsRender(); },
	"rs-close": () => { S.rs = null; closeModal(); },
	"rs-go": async () => {
		const groups = $$("input[data-rs-group]").filter(x => x.checked && !x.disabled).map(x => x.dataset.rsGroup);
		const paths = !!($("#rs-paths") || {}).checked, keys = !!($("#rs-keys") || {}).checked;
		const pw = ($("#rs-password") || {}).value || "";
		if (!groups.length) { S.rs.error = "Tick at least one part to restore"; rsRender(); return; }
		if (keys && S.rs.info.keys_encrypted && !pw) { S.rs.error = "Type the backup password to restore the keys (or untick them)"; rsRender(); return; }
		S.rs.busy = "Preparing..."; S.rs.error = ""; rsRender();
		const r = await api().restore_stage(S.rs.info.path, groups, paths, keys, pw, S.rs.info.name).catch(() => ({ ok: false, error: "Failed" }));
		if (!r.ok) { S.rs.busy = ""; S.rs.error = r.error; rsRender(); return; }
		S.rs.busy = "Restarting...";
		rsRender();
		toast("Restoring - the app restarts now");
	},
	"rs-undo": async () => {
		confirmModal("Undo the restore?", `<p>Your data goes back to how it was just before the last restore. The app restarts to do it.</p>`,
			`<button type="button" class="btn btn-danger icon-and-text" data-action="rs-undo-go"><i class="fa fa-undo"></i>Undo and restart</button>
			 <button type="button" class="btn btn-default icon-and-text" data-action="modal-dismiss"><i class="fa fa-times"></i>Cancel</button>`);
	},
	"rs-undo-go": async () => {
		const r = await api().restore_undo().catch(() => ({ ok: false, error: "Couldn't undo" }));
		closeModal();
		toast(r.ok ? "Undoing - the app restarts now" : (r.error || "Couldn't undo"));
	},
	"rs-retry": async () => { const r = await api().restore_retry().catch(() => ({ ok: false, error: "Couldn't try again" })); toast(r.ok ? "Trying again - the app restarts now" : r.error); },
	"rs-cancel": async () => { await api().restore_cancel(); S.restoreStatus = await api().restore_status(); render(false); },
	"bk-password": async () => {
		const a = ($("#bk-password") || {}).value || "", b2 = ($("#bk-password2") || {}).value || "";
		if (a.length < 8) { toast("Use at least 8 characters"); return; }
		if (a !== b2) { toast("The two passwords don't match"); return; }
		const r = await api().set_backup_password(a);
		if (r.ok) { S.backup = r.status || S.backup; toast("Backup password set - the next backups include your keys, encrypted"); render(false); }
		else toast(r.error || "Couldn't save it");
	},
	"bk-password-clear": async () => {
		const r = await api().set_backup_password("");
		if (r.ok) { S.backup = r.status || S.backup; toast("Backup password removed - backups leave the keys out"); render(false); }
	},
});

// what happened at this start (a restore applied / failed) - said once, then shown under Backups
(async () => {
	try {
		const st = await api().restore_status();
		S.restoreStatus = st;
		if (st && st.result && st.result.message) toast(st.result.message + (st.result.ok && st.result.kind !== "undo" ? " - Settings > General > Backups has Undo" : ""));
	} catch (e) { /* the app's API isn't ready in tests */ }
})();

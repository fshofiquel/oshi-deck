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
	const now = `<button type="button" class="btn btn-primary icon-and-text small" data-action="bk-now"><i class="fa fa-floppy-o"></i>Back up now</button>`;
	const driveState = !d.configured ? `<span class="bk-hint">Not set up yet - see "How to set it up" below.</span>`
		: d.signed_in ? `<span class="result ok"><i class="fa fa-check"></i> Signed in to Google Drive</span>${d.last_upload ? ` <span class="bk-hint">last upload ${esc(backupWhen(d.last_upload))}</span>` : ""}`
		: `<span class="bk-hint">Set up - sign in to start uploading.</span>`;
	const driveBtn = !d.configured ? "" : d.signed_in
		? `<button type="button" class="btn btn-default icon-and-text small" data-action="drive-out"><i class="fa fa-sign-out"></i>Sign out</button>`
		: `<button type="button" class="btn btn-primary icon-and-text small" data-action="drive-in"><i class="fa fa-google"></i>Sign in to Google</button>`;
	return `<fieldset><legend>Backups</legend>
		${row("fa-floppy-o", "Backups", "Your followed channels, talent links, graduated marks, settings, stream history, video progress and your own logos - daily, and a few minutes after you change your follows. The last 30 days are kept. Not included: caches the app downloads again, and your sign-ins. Each backup is also uploaded to your Google Drive once you've signed in to it (Accounts &amp; keys &rsaquo; Sign-ins).",
			last + `<div class="bk-row">${now}</div>`)}
		${row("fa-folder-open", "Backup folder", "Leave empty for the app's data\\backups\\full folder.", folder)}
		${row("fa-key", "API keys", "", chk("backup_keys", "Include the API keys (YouTube, Holodex, DeepL, Google Drive client secret) in the backup"))}
		${row("fa-google", "Google Drive", "Uploads each backup to a \"Streamlink YouTube GUI backups\" folder in your Drive. Uses your own Google OAuth client (free, one-time setup below); the app can only see the files it creates there.",
			`<div class="input-group"><input type="text" data-setting="gdrive_client_id" value="${esc(S.draft.gdrive_client_id || "")}" placeholder="Client ID (...apps.googleusercontent.com)"></div>
			<div class="input-group"><input type="password" data-setting="gdrive_client_secret" value="${esc(S.draft.gdrive_client_secret || "")}" placeholder="Client secret"><button type="button" class="btn btn-default" data-action="toggle-secret" title="Show / hide"><i class="fa fa-eye"></i></button></div>
			<div class="bk-row">${driveBtn} ${driveState}</div>
			${d.error ? `<div class="bk-err"><i class="fa fa-exclamation-triangle"></i> ${esc(d.error)}</div>` : ""}
			<details class="bk-setup"><summary>How to set it up (about 10 minutes, once)</summary><pre>${esc(S.driveSetup || "...")}</pre></details>`)}
	</fieldset>`;
}

const _renderSettingsNoBackup = ROUTES["settings"];
ROUTES["settings"] = function (p) {
	let html = _renderSettingsNoBackup(p);
	if ((p.tab || "main") === "main") {
		if (!S.backup) loadBackupStatus();
		html += backupSection();
	}
	return html;
};

async function loadBackupStatus() {
	try {
		S.backup = await api().backup_status();
		if (!S.driveSetup) S.driveSetup = await api().drive_setup_text();
	} catch (e) { S.backup = S.backup || { backup: {}, drive: {} }; }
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
			if (typeof settingsDirtyUpdate === "function") settingsDirtyUpdate();
			render(false);
		}
	},
	"drive-in": async () => {
		// the client ID / secret must be saved first (the sign-in reads them from the settings)
		if (JSON.stringify(S.draft) !== JSON.stringify(S.settings)) S.settings = await api().save_settings(S.draft);
		const r = await api().drive_sign_in();
		if (r.error) toast(r.error); else toast("Sign in to Google in your browser - this updates by itself afterwards");
	},
	"drive-out": async () => {
		const r = await api().drive_sign_out();
		S.backup = r.status || S.backup;
		toast(r.message || "Signed out");
		render(false);
	},
});

const _evtBeforeBackup = window.__evt;
window.__evt = (name, data) => {
	if (name === "backup") {
		S.backup = data || S.backup;
		if (S.route.name === "settings") render(false);
		return;
	}
	_evtBeforeBackup(name, data);
};

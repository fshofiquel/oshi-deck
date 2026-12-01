/* Settings > Accounts: YouTube (likes & comments) via the official Data API (2.6.0) - docs/plan-video.md.
 * Signs in with your own Google OAuth client (the one from the Drive backup) - core/sources/ytdata.py. */
"use strict";

S.ytAccount = null;          // {signed_in, configured, error, setup} (api yt_account)

function ytAccountSection() {
	const a = S.ytAccount || {};
	const state = !a.configured ? `<span class="bk-hint">Needs the Client ID / secret of "Google Drive" below.</span>`
		: a.signed_in ? `<span class="result ok"><i class="fa fa-check"></i> Signed in to YouTube</span>`
		: `<span class="bk-hint">Not signed in.</span>`;
	const btn = !a.configured ? "" : a.signed_in
		? `<button type="button" class="btn btn-default icon-and-text small" data-action="yt-out"><i class="fa fa-sign-out"></i>Sign out</button>`
		: `<button type="button" class="btn btn-primary icon-and-text small" data-action="yt-in"><i class="fa fa-google"></i>Sign in to YouTube</button>`;
	return row("fa-youtube-play", "YouTube (likes &amp; comments)",
		"Lets the video page show comments and let you like videos and write comments, through YouTube's official API. Uses the same Google client as the Drive backup.",
		`<div class="bk-row">${btn} ${state}</div>
		${a.error ? `<div class="bk-err"><i class="fa fa-exclamation-triangle"></i> ${esc(a.error)}</div>` : ""}
		<details class="bk-setup"><summary>One extra setup step</summary><pre>${esc(a.setup || "...")}</pre></details>`);
}

settingsPart((html, p) => {
	if ((p.tab || "main") === "main") {
		if (!S.ytAccount) loadYtAccount();
		html += ytAccountSection();
	}
	return html;
});

async function loadYtAccount() {
	S.ytAccount = { signed_in: false, configured: false };      // placeholder so this runs once
	try { S.ytAccount = await api().yt_account(); } catch (e) { /* api not ready */ }
	if (S.route.name === "settings") render(false);
}

Object.assign(ACTIONS, {
	"yt-in": async () => {
		// the client ID / secret must be saved first (the sign-in reads them from the settings)
		if (JSON.stringify(S.draft) !== JSON.stringify(S.settings)) S.settings = await api().save_settings(S.draft);
		const r = await api().yt_sign_in();
		toast(r.message || (r.ok ? "Sign in to Google in your browser" : "Sign-in didn't start"));
	},
	"yt-out": async () => {
		const r = await api().yt_sign_out();
		S.ytAccount = Object.assign({}, S.ytAccount, { signed_in: !!r.signed_in, error: r.error || "" });
		toast(r.message || "Signed out");
		render(false);
	},
});

// the browser sign-in finished (ok or not): refresh the row
onEvt("ytaccount", data => {
	S.ytAccount = Object.assign({}, S.ytAccount, data || {});
	if (S.route.name === "settings") render(false);
});

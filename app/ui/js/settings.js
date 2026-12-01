/* Settings, organised by topic. The rows themselves are still drawn where each feature lives (prefs.js and
 * the feature files, on the old tabs); this file only decides WHERE each row shows: SETTINGS_LAYOUT maps
 * tab -> sections -> row titles. A row that isn't listed is added at the end of its own tab (no 'Other' box), so a new setting never
 * disappears. Also: a search box over all tabs, and status badges on Accounts & keys. Loaded last. */
"use strict";

const SETTINGS_LAYOUT = [
	["general", "General", [
		["Window", ["Homepage", "Minimize / close", "Windows startup"]],
		["Updates", ["Components"]],
		["Backups", ["Backups", "Backup folder", "API keys", "Backup password"]],
		["Health", ["Background jobs"]],
		["Setup", ["Run the setup wizard"]],
	]],
	["appearance", "Appearance", [
		["Theme", ["Background", "Accent color"]],
		["Stream cards", ["Card size", "Hover card", "Company frames", "Talent logos"]],
		["Stream lists", ["Sort order", "Upcoming streams"]],
	]],
	["accounts", "Accounts & keys", [
		["API keys", ["YouTube API key", "Holodex tags", "DeepL key"]],
		["Sign-ins", ["YouTube sign-in", "cookies.txt", "X sign-in", "Google Drive", "YouTube (likes & comments)"]],
	]],
	["streaming", "Streaming", [
		["Streamlink", ["Streamlink", "Default quality", "Before launching", "Retry", "Twitch streams", "Streaming dialog"]],
		["yt-dlp (members-only streams, other sites)", ["yt-dlp handover", "yt-dlp"]],
		["Advanced", ["Player input", "Player behaviour", "Advanced parameters"]],
	]],
	["player", "Player", [
		["Videos and past streams", ["Ad blocking", "mpv"]],
		["Player", ["Player executable", "Player parameters"]],
	]],
	["chat", "Chat", [
		["Chat", ["Open chat", "Dock to the player", "Chat window", "LiveTL", "Launching"]],
	]],
	["feeds", "Feeds", [
		["Posts", ["Tweet feed", "Like"]],
	]],
	["notifications", "Notifications", [
		["Notifications", ["Notifications", "Click action", "Interval", "Test"]],
		["What to notify about", ["New channels", "YouTube community posts", "New outfits"]],
		["Full screen", ["While in full screen"]],
	]],
];
const SETTINGS_PASS = { channels: "Channels", about: "About" };        // drawn as they are
const OLD_SETTINGS_TABS = ["main", "gui", "streaming", "player", "streams", "chat", "notifications"];
const OLD_TO_NEW_TAB = { main: "general", gui: "appearance", streams: "appearance" };

// the tab bar shows the new tabs (prefs.js draws it from this list)
const SETTINGS_TAB_GROUPS = [
	["Everyday", ["general", "appearance", "notifications", "feeds"]],
	["Watching", ["streaming", "player", "chat"]],
	["Sources", ["accounts", "channels"]],
	["", ["about"]],
];
const _tabNames = Object.fromEntries([...SETTINGS_LAYOUT.map(([id, name]) => [id, name]), ["channels", "Channels"], ["about", "About"]]);
SETTINGS_TABS.splice(0, SETTINGS_TABS.length, ...SETTINGS_TAB_GROUPS.flatMap(([, ids]) => ids.map(id => [id, _tabNames[id]])));

// the tab bar: tabs in groups, a small label before each group (the label is not clickable)
function settingsTabBar(tab, query = "") {
	const lis = SETTINGS_TAB_GROUPS.map(([label, ids]) =>
		(label ? `<li class="sub-group">${esc(label)}</li>` : "") +
		ids.map(id => `<li class="${id === tab && !query.trim() ? "active" : ""}" data-action="settings-tab" data-tab="${id}">${esc(_tabNames[id])}</li>`).join("")).join("");
	return `<ul class="sub-menu">${lis}</ul>`;
}

// rows that only existed elsewhere
function extraSettingsRows() {
	const acc = S.account, viaCookies = acc && acc.via === "cookies";
	return {
		"YouTube sign-in": row("fa-youtube-play", "YouTube sign-in", "Signs you in to YouTube inside the app (a Google sign-in window): members-only posts and streams, importing your subscriptions. Without it the app uses the cookies.txt below, if that is signed in.",
			acc && !viaCookies ? `<div class="bk-row">${acc.avatar ? `<img src="${esc(acc.avatar)}" alt="" style="width:2.5em;height:2.5em;border-radius:50%">` : ""}<span class="result ok"><i class="fa fa-check"></i> Signed in as ${esc(acc.name || "your account")}${acc.handle ? ` (${esc(acc.handle)})` : ""}</span>
				<button type="button" class="btn btn-default icon-and-text small" data-action="signout"><i class="fa fa-sign-out"></i>Sign out</button></div>`
				: viaCookies ? `<div class="bk-row"><span class="result ok"><i class="fa fa-check"></i> Through your cookies.txt as ${esc(acc.name || "your account")}</span>
				<button type="button" class="btn btn-default icon-and-text small" data-action="signin" ${S.loginPending ? "disabled" : ""}><i class="fa ${S.loginPending ? "fa-spinner fa-spin" : "fa-sign-in"}"></i>${S.loginPending ? "Waiting for sign-in" : "Sign in here instead"}</button></div>`
				: `${S.signedIn ? `<p class="hint"><span class="spinner"></span> Checking your session...</p>` : ""}<div class="bk-row"><button type="button" class="btn btn-primary icon-and-text small" data-action="signin" ${S.loginPending ? "disabled" : ""}><i class="fa ${S.loginPending ? "fa-spinner fa-spin" : "fa-sign-in"}"></i>${S.loginPending ? "Waiting for sign-in" : "Sign in to YouTube"}</button></div>`,
			`<p class="hint">The chat window and the video page inside the app use this account, so you can write in chat. A Google sign-in window opens inside the app; the session stays in this app's data folder. If Google refuses ("This browser or app may not be secure"), use the cookies.txt below instead.</p>`),
		"Run the setup wizard": row("fa-magic", "Run the setup wizard", "A short step-by-step setup: streaming, accounts, who you follow, your oshi, notifications, look, extras and backups. Every step can be skipped.",
			`<div class="bk-row"><button type="button" class="btn btn-primary icon-and-text small" data-action="wiz-open"><i class="fa fa-magic"></i>Run the setup wizard</button></div>`),
		"Like": row("fa-heart", "Like", "The Like button under tweets opens X's own Like window, where you click Like. Optionally the app clicks it for you, out of sight - that's automating X's website, which X's rules don't allow; use it only with a spare X account.",
			chk("x_auto_like", "Click Like for me (one click, in the background)", "Off by default. If X wants a sign-in or its page changed, the window shows so you can finish it.")),
		"While in full screen": row("fa-desktop", "While in full screen", "When a game, video or anything else fills the screen (also borderless full screen like mpv's), notifications don't pop up over it.",
			radios("notify_fullscreen", [["hold", "Hold them", "Shown when you leave full screen - several as one summary"], ["skip", "Don't show them"], ["show", "Show them anyway"]])),
		"Background jobs": row("fa-heartbeat", "Background jobs", "What the app does in the background. A job that stops making progress is noted in the Log, with the details saved to a file in data\\logs (send it along when reporting a problem).",
			healthList() + `<div class="bk-row"><button type="button" class="btn btn-default icon-and-text small" data-action="open-logs"><i class="fa fa-folder-open"></i>Open the logs folder</button></div>`),
		"New outfits": row("fa-magic", "New outfits", "When a talent you follow gets a new outfit on the wiki (checked daily). It also shows in Posts and with a New badge on their talent page.",
			chk("notify_outfits", "Notify me about new outfits")),
		"Tweet feed": row("fa-twitter", "Tweet feed", "Tweets of the talents you follow in Posts, read with your X sign-in (Accounts & keys). Their own tweets, quotes and replies to themselves.",
			chk("tweets_enabled", "Show tweets in Posts") + chk("tweets_replies", "Also their replies to other people")),
	};
}

const _renderSettingsBeforeLayout = ROUTES["settings"];

// every row of the old tabs, by title (each feature still draws its own)
function collectSettingsRows() {
	const rows = {}, order = [], home = {};          // home: the new tab a row was drawn on (for rows not in the layout)
	const tpl = document.createElement("template");
	for (const tab of OLD_SETTINGS_TABS) {
		tpl.innerHTML = _renderSettingsBeforeLayout({ tab });
		tpl.content.querySelectorAll("section.settings-row").forEach(sec => {
			const p = sec.querySelector("p");
			const title = p ? p.textContent.trim() : "";
			if (title && !(title in rows)) { rows[title] = sec.outerHTML; order.push(title); home[title] = OLD_TO_NEW_TAB[tab] || tab; }
		});
	}
	const extra = extraSettingsRows();
	for (const t of Object.keys(extra)) if (!(t in rows)) { rows[t] = extra[t]; order.push(t); home[t] = "general"; }
	return { rows, order, home };
}

function settingsTabBody(tabId, rows, query, extra = []) {
	const tab = SETTINGS_LAYOUT.find(t => t[0] === tabId);
	if (!tab) return "";
	const q = (query || "").trim().toLowerCase();
	const match = html => !q || html.replace(/<[^>]+>/g, " ").toLowerCase().includes(q);
	const last = tab[2].length - 1;
	return tab[2].map(([legend, titles], i) => {
		// rows not in the layout (e.g. one a feature only shows in some states) join this tab's last section
		const all = i === last ? titles.concat(extra.filter(t => !titles.includes(t))) : titles;
		const inner = all.filter(t => rows[t] && match(rows[t])).map(t => rows[t]).join("");
		return inner ? `<div class="set-sec"><h4 class="set-sec-head">${esc(legend)}</h4>${inner}</div>` : "";
	}).join("");
}
// the rows not placed in the layout whose own tab is tabId (other tabs' strays go to General)
function strayRows(tabId, rows, order, home) {
	const tabs = new Set(SETTINGS_LAYOUT.map(t => t[0]));
	return unplacedSettingsRows(rows, order).filter(t => (tabs.has(home[t]) ? home[t] : "general") === tabId);
}

function unplacedSettingsRows(rows, order) {
	const placed = new Set(SETTINGS_LAYOUT.flatMap(t => t[2].flatMap(s => s[1])));
	return order.filter(t => !placed.has(t));
}

function settingsBadges() {
	const st = S.settings || {}, drive = S.backup && S.backup.drive;
	const b = (ok, label, hint, target) => `<span class="set-badge ${ok ? "ok" : ""}" data-action="settings-jump" data-row="${esc(target || label)}" title="${esc(hint)}"><i class="fa ${ok ? "fa-check-circle" : "fa-circle-o"}"></i> ${esc(label)}</span>`;
	return `<div class="set-badges">
		${b((st.youtube_api_key || "").trim(), "YouTube API key", "Live checks through the official YouTube Data API")}
		${b((st.holodex_key || "").trim(), "Holodex key", "Stream topics, companies / groups, collabs", "Holodex tags")}
		${b((st.deepl_key || "").trim(), "DeepL key", "Translate posts in the app")}
		${b(S.signedIn, (S.account && S.account.via === "cookies") || (!S.account && S.cookiesVia === "cookies") ? "YouTube (cookies.txt)" : "YouTube sign-in", "Members-only posts and streams, subscriptions import - signed in inside the app or through cookies.txt (Check button)", S.account && S.account.via === "cookies" ? "cookies.txt" : "YouTube sign-in")}
		${b(S.xSignedIn, "X sign-in", "Tweet feed and X Spaces")}
		${b(drive && drive.signed_in, "Google Drive", "Backups uploaded to your Drive")}
	</div>`;
}

function settingsSearchResults(rows, order, query, home = {}) {
	const html = SETTINGS_LAYOUT.map(([id, name]) => {
		const body = settingsTabBody(id, rows, query, strayRows(id, rows, order, home));
		return body ? `<h3 class="set-tab-head">${esc(name)}</h3>${body}` : "";
	}).join("");
	return html || `<p class="set-none">No setting matches "${esc(query)}".</p>`;
}

// the category list (left column): search box, the categories, Close settings
const SETTINGS_CATS = [
	["general", "sliders"], ["appearance", "paint-brush"], ["notifications", "bell"], ["feeds", "newspaper-o"], ["streaming", "play-circle"],
	["player", "film"], ["chat", "comments"], ["accounts", "key"], ["channels", "users"], ["about", "info-circle"],
];
function settingsSide(tab, query) {
	const q = (query || "").trim();
	return `<aside class="set-side"><div class="set-search"><i class="fa fa-search"></i><input type="text" id="settings-search" placeholder="Search settings" aria-label="Search settings" value="${esc(query || "")}">${query ? `<i class="fa fa-times" data-action="settings-search-clear" title="Clear"></i>` : ""}</div>
		<nav class="set-cats" aria-label="Settings categories">${SETTINGS_CATS.map(([id, ico]) =>
			`<button type="button" class="set-cat ${id === tab && !q ? "active" : ""}" data-action="settings-tab" data-tab="${id}"><i class="fa fa-${ico}"></i>${esc(_tabNames[id])}</button>`).join("")}</nav>
		<div class="set-side-sep"></div>
		<button type="button" class="set-cat set-close" data-action="settings-close"><i class="fa fa-sign-out"></i>Close settings</button></aside>`;
}
// the floating "unsaved changes" bar (shown only while S.draft differs from S.settings)
function settingsSaveBar() {
	const dirty = JSON.stringify(S.draft) !== JSON.stringify(S.settings);
	return `<div class="settings-submit ${dirty ? "" : "faded"}" id="settings-submit" role="status"><span>You have unsaved changes</span>
		<button type="button" class="btn btn-default" data-action="settings-discard">Discard</button>
		<button type="button" class="btn btn-success icon-and-text" data-action="settings-apply"><i class="fa fa-check"></i>Save</button></div>`;
}
function settingsView(tab, query, title, body) {
	return `<div class="content-settings set-view">${settingsSide(tab, query)}<div class="set-col"><h2 id="set-title">${esc(title)}</h2>${body}${settingsSaveBar()}</div></div>`;
}

ROUTES["settings"] = function (p) {
	let tab = p.tab || "general";
	tab = OLD_TO_NEW_TAB[tab] || tab;                   // old links (e.g. "main") still land somewhere sensible
	const query = S.settingsQuery || "";
	if (SETTINGS_PASS[tab]) {
		// Channels / About are drawn by prefs.js / pages.js: take their body, drop their own heading, tab bar and Apply bar
		const full = _renderSettingsBeforeLayout({ tab });
		const i = full.indexOf("</header>"), j = full.indexOf('<div class="settings-submit');
		const inner = i >= 0 ? full.slice(i + 9, j >= 0 ? j : undefined) : full;
		return settingsView(tab, query, SETTINGS_PASS[tab], `<div id="settings-pass" class="set-pass">${inner}</div>`);
	}
	S.draft = S.draft || deepCopy(S.settings);
	const { rows, order, home } = collectSettingsRows();
	let body;
	if (query.trim()) body = settingsSearchResults(rows, order, query, home);
	else body = (tab === "accounts" ? settingsBadges() : "") + settingsTabBody(tab, rows, "", strayRows(tab, rows, order, home));
	return settingsView(tab, query, query.trim() ? "Search results" : _tabNames[tab] || "Settings", `<div id="settings-body">${body}</div>`);
};

// typing filters in place (render() leaves the page alone while an input has focus)
document.addEventListener("input", e => {
	if (e.target.id !== "settings-search") return;
	S.settingsQuery = e.target.value;
	const bodyEl = $("#settings-body");
	if (!bodyEl) {
		// Channels / About keep their own page: show the results on the topic view instead
		S.route.params = { tab: "general" };
		render(true);
		const i = $("#settings-search");
		if (i) { i.focus(); i.setSelectionRange(i.value.length, i.value.length); }
		return;
	}
	const { rows, order } = collectSettingsRows();
	const tab = OLD_TO_NEW_TAB[S.route.params && S.route.params.tab] || (S.route.params && S.route.params.tab) || "general";
	bodyEl.innerHTML = S.settingsQuery.trim() ? settingsSearchResults(rows, order, S.settingsQuery)
		: (tab === "accounts" ? settingsBadges() : "") + settingsTabBody(tab, rows, "");
	$$(".set-cats .set-cat").forEach(li => li.classList.toggle("active", !S.settingsQuery.trim() && li.dataset.tab === tab));
	const t = $("#set-title");
	if (t) t.textContent = S.settingsQuery.trim() ? "Search results" : _tabNames[tab] || "Settings";
	bindImages(bodyEl);
});
ACTIONS["settings-jump"] = el => {
	const sec = $$("#settings-body section.settings-row").find(s => { const p = s.querySelector("p"); return p && p.textContent.trim() === el.dataset.row; });
	if (!sec) return;
	sec.scrollIntoView({ behavior: "smooth", block: "center" });
	sec.classList.remove("set-flash"); void sec.offsetWidth; sec.classList.add("set-flash");
};
// Health: loaded when Settings is drawn (at most every 10 s), drawn from what was loaded last
function healthList() {
	if (Date.now() - (S._healthAt || 0) > 10000) {
		S._healthAt = Date.now();
		api().health().then(h => { S.health = h || []; if (S.route.name === "settings" && !S.settingsQuery) render(false); }).catch(() => {});
	}
	const list = S.health || [];
	if (!list.length) return `<div class="hl-none">Starting...</div>`;
	const ago = s => s < 90 ? `${s} s` : s < 5400 ? `${Math.round(s / 60)} min` : `${Math.round(s / 3600)} h`;
	return `<ul class="hl-list">${list.map(j => `<li class="hl-${esc(j.state)}"><i class="fa ${j.state === "stuck" ? "fa-exclamation-triangle" : j.state === "working" ? "fa-cog" : "fa-check-circle"}"></i>
		<b>${esc(j.name)}</b><span>${j.state === "stuck" ? `stuck for ${ago(j.since)}${j.doing ? " - " + esc(j.doing) : ""}` : j.state === "working" ? (esc(j.doing) || "working") : "waiting for its next round"}</span></li>`).join("")}</ul>`;
}
ACTIONS["open-logs"] = () => api().open_logs_folder();
ACTIONS["settings-search-clear"] = () => { S.settingsQuery = ""; render(false); };
const _settingsTabAction = ACTIONS["settings-tab"];
ACTIONS["settings-tab"] = (el, e) => { S.settingsQuery = ""; return _settingsTabAction(el, e); };

// the frame's navigation column is hidden while Settings is open (the rail stays); Close settings goes back
aroundRender(() => { document.body.classList.toggle("view-settings", S.route.name === "settings"); return null; });
ACTIONS["settings-close"] = () => {
	S.settingsQuery = "";
	while (S.back.length && S.back[S.back.length - 1].name === "settings") S.back.pop();
	if (S.back.length) goBack(); else go(S.settings.homepage || "myday", {}, false);    // no history: home, without Settings to go back to
};
// toggles and segmented choices are keyboard-usable: Tab to them, Space / Enter flips (the markup has tabindex + role)
document.addEventListener("keydown", e => {
	const el = e.target;
	if ((e.key !== " " && e.key !== "Enter") || !el || !el.classList || !el.dataset || !el.dataset.action) return;
	if (el.classList.contains("check-box") || el.classList.contains("radio-item")) { e.preventDefault(); el.click(); }
});
const _toggleSettingAction = ACTIONS["toggle-setting"];
ACTIONS["toggle-setting"] = (el, e) => { const r = _toggleSettingAction(el, e); el.setAttribute("aria-checked", String(el.classList.contains("checked"))); return r; };

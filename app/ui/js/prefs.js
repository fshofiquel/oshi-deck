/* The Settings page's rows: the input helpers (row, chk, radios, dropdown, textInput, numInput)
 * and the core rows of each tab. Features add theirs with settingsPart (app.js); settings.js
 * arranges them into the tabs. */
"use strict";


/* ---------------------------------------------------------------- settings */
const SETTINGS_TABS = [
	["main", "Main"], ["gui", "Gui"], ["streaming", "Streaming"], ["player", "Player"], ["streams", "Streams"],
	["chat", "Chat"], ["notifications", "Notifications"], ["channels", "Channels"], ["about", "About"],
];

function row(icon, title, descr, control, extra = "") {
	return `<section class="settings-row"><div><p><i class="fa ${icon}"></i>${title}</p><p>${descr}</p>${extra}</div><div>${control}</div></section>`;
}
function chk(key, label, descr = "") {
	const on = !!S.draft[key];
	return `<div class="check-box ${on ? "checked" : ""}" data-action="toggle-setting" data-key="${key}" tabindex="0" role="switch" aria-checked="${on}"><i></i><div><div>${label}</div>${descr ? `<div>${descr}</div>` : ""}</div></div>`;
}
function radios(key, items) {
	// 2-4 choices on the Settings page are drawn as a segmented control (the CSS decides); the choices' own notes then show under it
	// only the chosen one's note shows (the click handler in actions.js switches it)
	const notes = items.filter(it => it[2]).map(([v, label, descr]) => `<div class="seg-note ${String(S.draft[key]) === String(v) ? "on" : ""}" data-key="${key}" data-value="${v}"><b>${label}</b> ${descr}</div>`).join("");
	const list = `<div class="radio-buttons ${items.length <= 4 ? "seg" : ""}" role="radiogroup">${items.map(([v, label, descr]) => `<div class="radio-item ${String(S.draft[key]) === String(v) ? "checked" : ""}"
		data-action="radio-setting" data-key="${key}" data-value="${v}" tabindex="0" role="radio" title="${esc(descr || "")}"><i></i><div><div>${label}</div>${descr ? `<div>${descr}</div>` : ""}</div></div>`).join("")}</div>`;
	return items.length <= 4 && notes ? list + `<div class="seg-notes">${notes}</div>` : list;
}
function dropdown(key, items) {
	// the list can still be empty (e.g. qualities not loaded yet): show the current value, don't throw
	const cur = items.find(([v]) => String(v) === String(S.draft[key])) || items[0] || [S.draft[key], S.draft[key] == null ? "" : String(S.draft[key])];
	return `<div class="drop-down" data-key="${key}"><div class="selection" data-action="dropdown-toggle">${esc(cur[1])}</div>
		<ul>${items.map(([v, l]) => `<li class="${String(v) === String(S.draft[key]) ? "selected" : ""}" data-action="dropdown-setting" data-key="${key}" data-value="${esc(v)}">${esc(l)}</li>`).join("")}</ul></div>`;
}
function textInput(key, placeholder = "", browse = "") {
	return `<div class="input-group"><input type="text" data-setting="${key}" value="${esc(S.draft[key] || "")}" placeholder="${esc(placeholder)}">
		${browse ? `<button type="button" class="btn btn-default" data-action="browse" data-key="${key}" data-kind="${browse}" title="Browse"><i class="fa fa-folder-open"></i></button>` : ""}</div>`;
}
function numInput(key, min, max) {
	return `<input type="number" data-setting="${key}" data-num="1" min="${min}" max="${max}" value="${esc(S.draft[key])}">`;
}

function renderSettings(p) {
	const tab = p.tab || "main";
	const d = S.draft || (S.draft = deepCopy(S.settings));
	let body = "";
	if (tab === "main") {
		body = `<fieldset><legend>YouTube monitoring</legend>
			${row("fa-key", "YouTube API key", `Optional, recommended. With your own free <b>YouTube Data API v3</b> key the live checks use YouTube's official API (about 5,000 of the free 10,000 daily units at a 2 minute interval). It also detects members-only streams reliably. Without a key a light check is used. The key is not linked to your YouTube account. <a data-action="open-url" data-url="https://console.cloud.google.com/apis/library/youtube.googleapis.com">Get a key</a>`,
			`<div class="input-group"><input type="password" data-setting="youtube_api_key" value="${esc(S.draft.youtube_api_key || "")}" placeholder="AIza... (leave empty for the light check)">
			<button type="button" class="btn btn-default" data-action="toggle-secret" title="Show / hide"><i class="fa fa-eye"></i></button><button type="button" class="btn btn-default" data-action="test-api-key" title="Test key"><i class="fa fa-check"></i></button></div><div class="result" id="api-key-result"></div>`)}
		</fieldset>
		<fieldset><legend>Theme</legend>
			${row("fa-adjust", "Background", "Pitch black (great on OLED screens) or the classic grey.",
			radios("theme", [["black", "Pitch black"], ["grey", "Grey", "The look before 1.27"]]))}
			${row("fa-paint-brush", "Accent color", "The highlight color of the interface.",
			radios("accent", [["purple", "Twitch purple", "Same as Streamlink Twitch GUI"], ["red", "YouTube red"]]))}
		</fieldset>
		<fieldset><legend>Homepage</legend>
			${row("fa-home", "Homepage", "The page shown when the application starts.",
			dropdown("homepage", [["myday", "Home"], ["user.followedStreams", "Live"], ["user.followedUpcoming", "Live › Upcoming"], ["live.big", "Live › Big events"], ["user.followedChannels", "Talents"], ["tweets", "Posts"], ["calendar", "Calendar"]]))}
		</fieldset>`;
	} else if (tab === "gui") {
		body = `<fieldset><legend>Integration</legend>
			${row("fa-window-minimize", "Minimize / close", "Where the application goes when the window gets closed.",
			chk("close_to_tray", "Close to tray", "Keeps checking for live streams and notifying you in the background") +
			chk("start_minimized", "Start minimized to tray"))}
			${row("fa-music", "Mini player", "A thin line above the tray with play-pause, the talent and title, pop out and stop - for the video, stream or music playing in the app, while the app isn't in front. Drag it anywhere; double-click opens the app. Also in the tray icon's menu.",
			chk("mini_strip", "Show the mini player strip"))}
			${row("fa-power-off", "Windows startup", "Starts the app when you sign in to Windows, minimized to the tray, so it can notify you right away. Listed in Task Manager under Startup apps.",
			chk("run_at_startup", "Start with Windows (minimized to the tray)"))}
		</fieldset>`;
	} else if (tab === "streaming") {
		body = `<fieldset><legend>Streaming provider</legend>
			${row("fa-terminal", "Streamlink", "Path to the Streamlink executable. Streamlink also reads its own config file, so your player, cache and title settings there still apply.",
			textInput("streamlink_path", "streamlink.exe", "exe") + `<div><button type="button" class="btn btn-default icon-and-text small" data-action="test-streamlink"><i class="fa fa-check"></i>Validate</button><div class="result" id="streamlink-result"></div></div>`)}
		</fieldset>
		<fieldset><legend>Updates</legend>
			${row("fa-refresh", "Components", "The programs the app relies on. YouTube and Twitch change things now and then, and an older yt-dlp or Streamlink then stops working. Checks GitHub only when you click. yt-dlp, deno, mpv and the two chat extensions can be updated from here (with a backup / their own updater); Streamlink opens its release page.",
			`<div class="updates-list">${UPDATE_COMPONENTS.map(([id, label]) => `<div class="update-row"><b>${label}</b><span class="result" id="upd-${id}"></span><button type="button" class="btn btn-default small" data-action="component-check" data-name="${id}">Check</button></div>`).join("")}
			<button type="button" class="btn btn-primary icon-and-text small" data-action="component-check-all"><i class="fa fa-search"></i>Check all</button></div>`)}
		</fieldset>
		<fieldset><legend>X (Spaces)</legend>
			${row("fa-twitter", "X sign-in", "X Spaces (from Holodex: a talent hosting a Space) are played through yt-dlp, which needs a signed-in X session. Sign in once in an app window; only the x.com cookies are exported, to <code>data/x-cookies.txt</code>, and only used for Spaces.",
			`<div>${S.xSignedIn ? `<span class="result ok" style="margin-right:.6em">Signed in</span><button type="button" class="btn btn-default icon-and-text small" data-action="x-logout"><i class="fa fa-sign-out"></i>Remove X sign-in</button>`
				: `<button type="button" class="btn btn-primary icon-and-text small" data-action="x-login"><i class="fa fa-sign-in"></i>Sign in to X</button>`}</div>`)}
		</fieldset>
		<fieldset><legend>YouTube (members-only streams)</legend>
			${row("fa-key", "yt-dlp handover", "yt-dlp opens the video with your cookies, then hands the direct HLS stream URL to Streamlink. Needed for members-only streams. Turn off to let Streamlink's YouTube plugin open the URL itself.",
			chk("ytdlp_handover", "Get YouTube streams through yt-dlp + cookies") + chk("mark_watched", "Mark videos as watched", "yt-dlp --mark-watched: the video shows as watched in your YouTube history"))}
			${row("fa-terminal", "yt-dlp", "Path to <code>yt-dlp.exe</code>. It runs from its own folder, so the <code>yt-dlp.conf</code> next to it is used.",
			textInput("ytdlp_path", "yt-dlp.exe", "exe"))}
			${row("fa-file-text-o", "cookies.txt", "Exported from a browser where you're signed in to YouTube. A throwaway copy is given to yt-dlp each time, so this file is never modified.",
			textInput("cookies_path", "cookies.txt", "txt") + `<div class="ck-row"><button type="button" class="btn btn-default icon-and-text small" data-action="check-cookies"><i class="fa fa-stethoscope"></i>Check</button><span class="result" id="cookies-result"></span></div>`)}
		</fieldset>
		<fieldset><legend>Stream quality</legend>
			${row("fa-video-camera", "Default quality", "The quality streams and videos start in. If a stream doesn't have it, the next lower quality is used. You can switch to any of the stream's own qualities from the stream dialog.",
			dropdown("quality", S.qualities.map(q => [q.id, q.label])))}
			${row("fa-hand-pointer-o", "Before launching", "Show the stream's real qualities first and only start when you click Launch (or press Enter). The default quality is pre-selected.",
			chk("confirm_quality", "Choose the quality before a stream starts"))}
		</fieldset>
		<fieldset><legend>Advanced</legend>
			${row("fa-sign-in", "Player input", "How Streamlink transports the stream to your player.",
			radios("player_input", [["stdin", "Standard input", "Default"], ["fifo", "Named pipe", "--player-fifo"], ["http", "HTTP", "--player-continuous-http"], ["passthrough", "Passthrough", "--player-passthrough hls"]]))}
			${row("fa-times-circle-o", "Player behaviour", "", chk("player_no_close", "Don't close the player when the stream ends", "--player-no-close"))}
			${row("fa-repeat", "Retry", "<code>--retry-open</code> and <code>--retry-streams</code>",
			`<div>Open attempts ${numInput("retry_open", 1, 99)}</div><div>Stream retries (seconds) ${numInput("retry_streams", 0, 999)}</div>`)}
			${row("fa-cogs", "Advanced parameters", "Enables custom parameters, <code>--hls-live-edge</code> and <code>--stream-segment-threads</code>.",
			chk("advanced", "Enable advanced parameters") +
			`<div>${textInput("custom_params", "e.g. --hls-segment-stream-data")}</div>
			<div>HLS live edge ${numInput("hls_live_edge", 1, 10)} &nbsp; Segment threads ${numInput("stream_segment_threads", 1, 10)}</div>`)}
		</fieldset>`;
	} else if (tab === "about") {
		body = renderAbout();
	} else if (tab === "player") {
		body = `<fieldset><legend>Videos and past streams</legend>
			${row("fa-shield", "Ad blocking", "uBlock Origin Lite blocks ads and trackers in the chat windows. Live streams (Streamlink) and past videos (mpv, via yt-dlp - resumes where you left off) don't get YouTube's ads anyway. Changing this needs an app restart.",
			chk("adblock", "Block ads (uBlock Origin Lite)"))}
			${row("fa-film", "mpv", `Leave empty to use the player from your Streamlink config${S.mpv ? ` (<code>${esc(S.mpv)}</code>)` : ""}.`,
			textInput("mpv_path", "Same as Streamlink's player", "exe"))}
		</fieldset>
		<fieldset><legend>Player</legend>
			${row("fa-play-circle", "Player executable", "Leave empty to use the <b>default</b> player from your Streamlink config file (currently set there).",
			textInput("player_path", "Default (from streamlink config)", "exe"))}
			${row("fa-list", "Player parameters", "Custom player parameters (<code>--player-args</code>). Leave empty to use your Streamlink config. Streamlink variables like <code>{title}</code> and <code>{author}</code> work here.",
			textInput("player_args", "Default (from streamlink config)"))}
		</fieldset>`;
	} else if (tab === "streams") {
		body = `<fieldset><legend>Stream cards</legend>
			${row("fa-th-large", "Card size", "Size of the stream cards. Also adjustable with the zoom buttons in the ⋯ menu on the stream pages.",
			radios("card_size", [["small", "Small"], ["medium", "Medium"], ["large", "Large"], ["xlarge", "Extra large"]]))}
			${row("fa-id-card-o", "Hover card", "Hovering a stream shows a card with the full title, channel, uptime, viewers and description.",
			chk("hover_card", "Show details when hovering a stream"))}
		</fieldset>
		<fieldset><legend>Stream information</legend>
			${row("fa-sort-amount-desc", "Sort order", "Sort order of the followed streams.",
			radios("sort", [["viewers", "Viewers"], ["uptime", "Uptime"], ["name", "Channel name"]]))}
			${row("fa-calendar", "Upcoming streams", "Show scheduled YouTube streams that start within this many hours. (Many channels keep \"free chat\" rooms scheduled years ahead; those are hidden.)",
			numInput("upcoming_hours", 1, 720) + " hours")}
		</fieldset>
		<fieldset><legend>Twitch</legend>
			${row("fa-twitch", "Twitch streams", "Twitch channels are monitored. Choose what clicking a live Twitch stream does.",
			radios("twitch_click", [["browser", "Open in browser", "Monitor only"], ["streamlink", "Launch with Streamlink"]]))}
		</fieldset>
		<fieldset><legend>Launch dialog</legend>
			${row("fa-window-maximize", "Streaming dialog", "", chk("show_modal", "Show the stream dialog when launching a stream"))}
		</fieldset>`;
	} else if (tab === "chat") {
		body = `<fieldset><legend>Chat</legend>
			${row("fa-comments", "Open chat", "Where the stream chat opens. The chat window uses the app's YouTube sign-in, so you can write in chat when you're signed in.",
			radios("chat_mode", [["window", "In its own window", "Default"], ["browser", "In my web browser"]]))}
			${row("fa-columns", "Dock to the player", "While a stream plays, the chat sits against the left side of the player window and follows it when you move or resize it. It hides while the player is minimized or fullscreen and closes with it. Drag its edge to change the width.",
			chk("chat_docked", "Dock the chat to the left of the player"))}
			${row("fa-thumb-tack", "Chat window", "", chk("chat_on_top", "Keep the chat window on top of other windows", "When not docked"))}
			${row("fa-language", "LiveTL", `<a data-action="open-url" data-url="https://github.com/LiveTL/LiveTL">LiveTL</a> runs inside the chat window: translation filter (Open LiveTL, TL Popout, Embed TLs) and HyperChat, a much lighter replacement for YouTube's chat. Switches right away.`,
			chk("chat_livetl", "Use LiveTL in the chat window") + `<div><button type="button" class="btn btn-default icon-and-text small" data-action="livetl-settings"><i class="fa fa-cog"></i>LiveTL settings</button><div class="result" id="livetl-result"></div></div>`)}
			${row("fa-play-circle", "Launching", "", chk("chat_on_launch", "Open chat when launching a stream"))}
		</fieldset>`;
	} else if (tab === "notifications") {
		body = `<fieldset><legend>Notifications</legend>
			${row("fa-bullhorn", "Notifications", "Get a desktop notification when a followed channel goes live.",
			chk("notify", "Enable notifications") + chk("notify_youtube", "YouTube channels") + chk("notify_twitch", "Twitch channels") +
			chk("notify_upcoming", "Notify shortly before scheduled streams start", "\"... is about to go live\" - not when they get scheduled") +
			`<div>${numInput("notify_soon_minutes", 1, 120)} minutes before it starts</div>
			<div>No "is live" notification for streams live longer than ${numInput("notify_max_age_days", 1, 30)} day(s)</div>` +
			chk("notify_dates", "Birthdays and debut anniversaries", "A notification on the day, once per talent (from their profile: official site or VTuber wiki)"))}
			${row("fa-mouse-pointer", "Click action", "What happens when you click a notification.",
			radios("notify_click", [["launch", "Launch stream"], ["browser", "Open in browser"], ["window", "Show the application window"]]))}
			${row("fa-clock-o", "Interval", "Check followed channels every ... minutes. New streams and premieres are discovered through each channel's RSS feed every 5 minutes; live status is checked every interval.",
			numInput("check_interval", 1, 120) + " minutes")}

			${row("fa-flask", "Test", "", `<button type="button" class="btn btn-default icon-and-text small" data-action="test-notification"><i class="fa fa-bell"></i>Test notification</button>`)}
		</fieldset>`;
	} else if (tab === "channels") {
		const yt = S.follows.filter(f => f.provider === "youtube").length;
		const tw = S.follows.length - yt;
		body = `<fieldset><legend>Add channel</legend>
			${row("fa-plus", "Follow a channel", "YouTube: <code>@handle</code>, channel URL, <code>UC…</code> id or a video URL.<br>Twitch: <code>twitch.tv/name</code> or <code>twitch:name</code>.",
			`<div class="input-group"><input type="text" id="add-channel" placeholder="@handle, URL or twitch:name"><button type="button" class="btn btn-success" data-action="add-channel" title="Follow"><i class="fa fa-plus"></i></button></div><div class="result" id="add-result"></div>`)}
		</fieldset>
		<fieldset><legend>Blocked channels</legend>
			${row("fa-ban", "Blocked", "Never shown in your lists or notified - e.g. channels Holodex finds your talents guesting on, or collab partners you don't want to see. Block a channel by right-clicking its stream card.",
			(S.settings.blocked_channels || []).length
				? `<ul class="blocked-list">${S.settings.blocked_channels.map(b => `<li><span>${esc(b.name || b.key)}</span><small>${esc(splitKey(b.key)[0])}</small><button type="button" class="btn btn-default small" data-action="unblock-channel" data-key="${esc(b.key)}">Unblock</button></li>`).join("")}</ul>`
				: `<div class="hint">No blocked channels.</div>`)}
		</fieldset>
		<fieldset><legend>Import</legend>
			${!S.settings.lsm_import ? "" : row("fa-download", "Livestream Monitor", "Import channels from a <a data-action=\"open-url\" data-url=\"https://github.com/laurencee/Livestream.Monitor\">Livestream Monitor</a> <code>livestreams.json</code> file (YouTube and Twitch). Channels you already follow are skipped.",
			`<div class="input-group"><input type="text" id="lsm-path" value="${esc(S.lsmFile)}" placeholder="livestreams.json"><button type="button" class="btn btn-default" data-action="browse-lsm" title="Browse"><i class="fa fa-folder-open"></i></button></div>
			<div><button type="button" class="btn btn-primary icon-and-text small" data-action="import-lsm"><i class="fa fa-download"></i>Import</button><div class="result" id="lsm-result"></div></div>`)}
			${row("fa-youtube-play", "YouTube subscriptions", "Import the channels your YouTube account is subscribed to. Uses the <code>cookies.txt</code> set in Settings > Streaming (must be signed in).",
			`<div><button type="button" class="btn btn-primary icon-and-text small" data-action="import-subs"><i class="fa fa-download"></i>Import subscriptions</button><div class="result" id="subs-result"></div></div>`)}
		</fieldset>
		<fieldset><legend>Followed channels (${yt} YouTube, ${tw} Twitch)</legend>
			<ul class="settings-channels">${S.follows.slice().sort((a, b) => (a.name || "").localeCompare(b.name || "")).map(f => `
				<li data-provider="${f.provider}" data-id="${esc(f.id)}">
					${f.avatar ? `<img src="${esc(f.avatar)}" loading="lazy" data-fallback="logo">` : `<div class="noimg"></div>`}
					<div class="name"><i class="fa ${providerIcon(f.provider)}"></i>${esc(f.name)}<small>${esc(f.handle || f.id)}</small></div>
					<button type="button" class="btn btn-danger small" data-action="unfollow" title="Unfollow"><i class="fa fa-trash-o"></i></button>
				</li>`).join("")}</ul>
		</fieldset>`;
	}
	const dirty = JSON.stringify(S.draft) !== JSON.stringify(S.settings);
	return `<div class="content-settings"><h2>Settings</h2>
		<header>${settingsTabBar(tab)}</header>
		${body}
		<div class="settings-submit ${dirty ? "" : "faded"}" id="settings-submit">
			<button type="button" class="btn btn-success icon-and-text" data-action="settings-apply"><i class="fa fa-check"></i>Apply</button>
			<button type="button" class="btn btn-danger icon-and-text" data-action="settings-discard"><i class="fa fa-trash-o"></i>Discard</button>
		</div></div>`;
}
function settingsDirtyUpdate() {
	const el = $("#settings-submit");
	if (el) el.classList.toggle("faded", JSON.stringify(S.draft) === JSON.stringify(S.settings));
}

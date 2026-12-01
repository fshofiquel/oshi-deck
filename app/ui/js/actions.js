/* Clicks: ACTIONS maps data-action="..." to what it does (features add their own keys), plus the
 * search dropdown and the right-click menu helpers. Loaded after app.js (uses goBack / goForward). */
"use strict";


/* ---------------------------------------------------------------- actions */
function streamFromEl(el) {
	const li = el.closest("[data-key]");
	if (!li) return null;
	const key = li.dataset.key;
	return S.monitor.streams.find(s => s.key === key) || S.itemIndex[key] || null;
}

async function launch(stream, quality, startAt) {
	if (!stream) return;
	// live streams: Streamlink; past videos: mpv (resumes where you left off)
	if (stream.status === "upcoming") {
		const when = stream.scheduled_at ? `${fmtDate(stream.scheduled_at)} (${timeUntil(stream.scheduled_at)})` : (stream.published_text || "later").replace("Scheduled for ", "");
		confirmModal("This stream hasn't started yet", `${esc(stream.channel)} is scheduled to go live ${esc(when)}.`,
			`<button type="button" class="btn btn-primary icon-and-text" data-action="modal-dismiss"><i class="fa fa-arrow-left"></i>Back</button>
			 <button type="button" class="btn btn-info icon-and-text" data-action="open-url" data-url="${esc(stream.url)}"><i class="fa fa-external-link"></i>Open in browser</button>`);
		return;
	}
	const sess = await api().launch(stream, quality || null, startAt == null ? null : startAt);
	if (!sess) return;           // opened in its own window / the browser (no stream session)
	S.sessions[sess.id] = sess;
	updateChrome();
	if (S.settings.show_modal) openSessionModal(sess.id, true);
}

async function doSearch(q, filter) {
	q = (q || "").trim();
	if (!q) return;
	// pasted a link / video id / @handle? launch it directly
	if (/^(https?:\/\/|www\.)|youtu\.be\/|twitch\.tv\//i.test(q) || /^[0-9A-Za-z_-]{11}$/.test(q) && /[0-9_-]/.test(q)) {
		const sess = await api().launch_url(q, null);
		if (sess) { S.sessions[sess.id] = sess; updateChrome(); if (S.settings.show_modal) openSessionModal(sess.id, true); }
		return;
	}
	const hist = lsGet("search-history", []).filter(h => !(h.query === q && h.filter === filter));
	hist.unshift({ query: q, filter, date: Date.now() });
	lsSet("search-history", hist.slice(0, 50));
	S.search = { q, filter, loading: true, result: null };
	go("search", { q, filter });
	const res = await api().search(q, filter, null);
	if (S.search.q !== q) return;
	S.search.loading = false;
	S.search.result = res;
	if (S.route.name === "search") render(false);
}

function renderSearchDropdown() {
	const dd = $("#search-dropdown");
	const filter = S.search.filter || "all";
	const hist = lsGet("search-history", []).slice(0, 5);
	const names = { all: "All", channels: "Channels", streams: "Streams", videos: "Videos" };
	dd.innerHTML = `<section class="filters"><div>Filter results</div><div class="radio-buttons horizontal">
		${["all", "channels", "streams", "videos"].map(f => `<button type="button" class="btn ${f === filter ? "checked" : ""}" data-action="search-filter" data-value="${f}">${names[f]}</button>`).join("")}</div></section>
		${hist.length ? `<section class="recent"><header><div>Recent queries</div><div class="clear" data-action="search-clear-history"><i class="fa fa-trash-o"></i></div></header>
		<ul>${hist.map((h, i) => `<li data-action="search-history" data-index="${i}"><div class="filter">${names[h.filter] || h.filter}</div><div class="query">${esc(h.query)}</div><div class="date">${esc(new Date(h.date).toLocaleDateString())}</div></li>`).join("")}</ul></section>` : ""}`;
}

function showContextMenu(x, y, items) {
	hideContextMenu();
	const ul = document.createElement("ul");
	ul.className = "context-menu";
	ul.innerHTML = items.map(it => it === "-" ? `<li class="sep"></li>` : `<li data-idx="${items.indexOf(it)}"><i class="fa ${it.icon}"></i>${esc(it.label)}</li>`).join("");
	document.body.appendChild(ul);
	const r = ul.getBoundingClientRect();
	ul.style.left = Math.min(x, window.innerWidth - r.width - 4) + "px";
	ul.style.top = Math.min(y, window.innerHeight - r.height - 4) + "px";
	ul.addEventListener("click", e => {
		const li = e.target.closest("li[data-idx]");
		if (li) { hideContextMenu(); items[+li.dataset.idx].run(); }
	});
}
function hideContextMenu() { $$(".context-menu").forEach(m => m.remove()); }

function channelFromEl(el) {
	const li = el.closest("[data-provider][data-id]");
	if (!li) return null;
	return { provider: li.dataset.provider, id: li.dataset.id, handle: li.dataset.handle, name: li.dataset.name, avatar: li.dataset.avatar };
}

const ACTIONS = {
	"home": () => go(S.settings.homepage || "myday"),
	"goto": el => go(el.dataset.route, el.dataset.tab ? { tab: el.dataset.tab } : {}),
	"back": goBack,
	"forward": goForward,
	"refresh": () => { api().refresh(); S.monitor.checking = true; render(false); },
	"win-min": () => api().win_minimize(),
	"win-max": () => api().win_maximize(),
	"win-close": () => api().win_close(),
	"focus-search": () => $("#search-input").focus(),
	"search-submit": () => doSearch($("#search-input").value, S.search.filter || "all"),
	"search-clear": () => { $("#search-input").value = ""; $("#search-input").focus(); },
	"search-dropdown": () => { const dd = $("#search-dropdown"); renderSearchDropdown(); dd.classList.toggle("hidden"); },
	"search-filter": el => { S.search.filter = el.dataset.value; renderSearchDropdown(); },
	"search-clear-history": () => { lsSet("search-history", []); renderSearchDropdown(); },
	"search-history": el => {
		const h = lsGet("search-history", [])[+el.dataset.index];
		$("#search-dropdown").classList.add("hidden");
		if (h) { $("#search-input").value = h.query; doSearch(h.query, h.filter); }
	},
	"set-filter": el => { S.filter = el.dataset.value; render(false); },
	"cycle-sort": async () => {
		const order = ["viewers", "uptime", "name"];
		const next = order[(order.indexOf(S.settings.sort) + 1) % order.length];
		S.settings = await api().save_settings({ sort: next });
		toast("Sorted by " + next);
		render(false);
	},
	"toggle-channel-groups": () => {
		S.channelGroups = !S.channelGroups;
		try { localStorage.setItem("channelGroups", S.channelGroups ? "1" : "0"); } catch (e) { /* private mode */ }
		render(false);
	},
	// the Talents column headers: another column sorts by it, the same one again reverses it
	"channel-sort": el => {
		const by = el.dataset.sort;
		if (S.channelSort === by) S.channelSortRev = !S.channelSortRev;
		else { S.channelSort = by; S.channelSortRev = false; }
		render(false);
	},
	// fold / unfold a company-generation group of the Talents list (remembered)
	"toggle-talent-group": el => {
		const f = talentFolded(), id = el.dataset.id;
		if (f.has(id)) f.delete(id); else f.add(id);
		try { localStorage.setItem("talentGroupsFolded", JSON.stringify([...f])); } catch (e) { /* private mode */ }
		render(false);
	},
	"launch": el => {
		launch(streamFromEl(el));
	},
	"open-channel": el => {
		// Twitch GUI opens the channel page inside the app; Twitch channels (monitor-only) open in the browser
		const s = streamFromEl(el);
		if (s) {
			if (s.provider === "twitch") return api().open_url(s.url);
			if (s.channel_id) return go("channel", { id: s.channel_id, tab: "streams" });
			return api().open_url(s.url);
		}
		const c = channelFromEl(el);
		if (!c) return;
		if (c.provider === "youtube") go("channel", { id: c.id, tab: "streams" });
		else { const u = channelUrl(c.provider, c.id, c.handle); if (u) api().open_url(u); }
	},
	"channel-logo": el => {
		const c = channelFromEl(el);
		const live = c && S.monitor.streams.find(s => s.channel_key === `${c.provider}:${c.id}` && s.status === "live");
		if (live) launch(live);
		else if (c && c.provider === "youtube") go("channel", { id: c.id, tab: "streams" });
		else if (c) api().open_url(channelUrl(c.provider, c.id, c.handle));
	},
	"follow": async el => {
		const c = channelFromEl(el);
		S.follows = await api().follow(c);
		toast(`Following ${c.name}`);
		render(false);
	},
	"unfollow": async el => {
		const c = channelFromEl(el);
		S.follows = await api().unfollow(c.provider, c.id);
		toast(`Unfollowed ${c.name || c.id}`);
		render(false);
	},
	"open-url": el => api().open_url(el.dataset.url),
	"open-dialog": el => openSessionModal(el.closest("[data-session]").dataset.session),
	"choose-quality": el => { S.choice.quality = el.dataset.value; renderModal(true); },
	"choose-default": () => { S.choice.makeDefault = !S.choice.makeDefault; renderModal(true); },
	"choose-chat": () => { S.choice.chat = !S.choice.chat; renderModal(true); },
	"confirm-launch": async () => {
		const c = S.choice;
		if (!c || !S.sessions[c.sid]) return;
		const r = await api().confirm_stream(c.sid, c.quality, c.makeDefault, c.chat);
		if (r && r.settings) { S.settings = r.settings; S.draft = deepCopy(S.settings); }
		if (c.makeDefault) toast("Default quality: " + qualityLabel(S.settings.quality));
		S.choice = null;
	},
	"close-session": async el => {
		const id = el.closest("[data-session]").dataset.session;
		await api().close_stream(id);
		delete S.sessions[id];
		if (S.modalSession === id) closeModal();
		render(false);
	},
	"restart-session": async el => {
		const id = el.closest("[data-session]").dataset.session;
		const sess = await api().restart_stream(id, !!el.dataset.fromStart);
		delete S.sessions[id];
		if (sess) { S.sessions[sess.id] = sess; openSessionModal(sess.id, true); }
		render(false);
	},
	"session-chat": el => { const s = S.sessions[el.closest("[data-session]").dataset.session]; if (s) api().open_chat(s.stream); },
	"session-share": el => {
		const s = S.sessions[el.closest("[data-session]").dataset.session];
		if (s) { api().copy(s.stream.url); toast("Copied stream URL to clipboard"); }
	},
	"open-session-channel": el => {
		const s = S.sessions[el.closest("[data-session]").dataset.session];
		if (!s) return;
		const st = s.stream;
		api().open_url(st.provider === "twitch" ? st.url : (st.channel_id ? channelUrl("youtube", st.channel_id) : st.url));
	},
	"session-quality": async el => {
		const id = el.closest("[data-session]").dataset.session;
		const sess = await api().set_quality(id, el.dataset.value);
		if (sess) S.sessions[id] = sess;
		$$(".drop-down.expanded").forEach(d => d.classList.remove("expanded"));
		renderModal(); render(false);
	},
	"modal-continue": () => closeModal(),
	"modal-dismiss": () => closeModal(),
	"modal-log": () => { S.modalShowLog = !S.modalShowLog; renderModal(); },
	"dropdown-toggle": el => {
		const dd = el.closest(".drop-down");
		const open = !dd.classList.contains("expanded");
		$$(".drop-down.expanded").forEach(d => d.classList.remove("expanded"));
		if (open) {
			dd.classList.add("expanded");
			const r = dd.getBoundingClientRect();
			dd.classList.toggle("upwards", r.bottom + 160 > window.innerHeight);
		}
	},
	/* settings */
	"settings-tab": el => { S.route.params = { tab: el.dataset.tab }; render(true); },
	"toggle-setting": el => { S.draft[el.dataset.key] = !S.draft[el.dataset.key]; el.classList.toggle("checked"); settingsDirtyUpdate(); },
	"radio-setting": el => {
		S.draft[el.dataset.key] = el.dataset.value;
		$$(`.radio-item[data-key="${el.dataset.key}"]`).forEach(r => r.classList.toggle("checked", r === el));
		$$(`.seg-note[data-key="${el.dataset.key}"]`).forEach(n => n.classList.toggle("on", n.dataset.value === el.dataset.value));
		settingsDirtyUpdate();
	},
	"dropdown-setting": el => {
		S.draft[el.dataset.key] = el.dataset.value;
		const dd = el.closest(".drop-down");
		dd.classList.remove("expanded");
		$(".selection", dd).textContent = el.textContent;
		$$("li", dd).forEach(li => li.classList.toggle("selected", li === el));
		settingsDirtyUpdate();
	},
	"settings-apply": async () => {
		S.settings = await api().save_settings(S.draft);
		S.draft = deepCopy(S.settings);
		toast("Settings saved");
		render(false);
	},
	"settings-discard": () => { S.draft = deepCopy(S.settings); render(false); },
	"browse": async el => {
		const p = await api().browse_file(el.dataset.kind, S.draft[el.dataset.key] || "");
		if (p) { S.draft[el.dataset.key] = p; render(false); settingsDirtyUpdate(); }
	},
	"test-streamlink": async () => {
		const out = $("#streamlink-result");
		out.className = "result"; out.textContent = "Checking...";
		const r = await api().test_streamlink(S.draft.streamlink_path);
		out.className = "result " + (r.ok ? "ok" : "err");
		out.textContent = r.message;
	},
	"test-notification": () => api().test_notification(),
	"livetl-settings": async () => {
		const r = await api().open_livetl_settings();
		const out = $("#livetl-result");
		out.className = "result " + (r.ok ? "ok" : "err");
		out.textContent = r.ok ? "" : r.message;
	},
	"toggle-secret": el => {
		const input = el.closest(".input-group") && el.closest(".input-group").querySelector("input");
		if (!input) return;
		const show = input.type === "password";
		input.type = show ? "text" : "password";
		el.innerHTML = `<i class="fa ${show ? "fa-eye-slash" : "fa-eye"}"></i>`;
	},
	"check-cookies": async () => {
		const out = $("#cookies-result");
		out.className = "result"; out.textContent = "Checking with YouTube...";
		const r = await api().check_youtube_cookies(S.draft.cookies_path || "");
		out.className = "result " + (r.ok ? "ok" : "err");
		out.textContent = r.message;
	},
	"test-api-key": async () => {
		const out = $("#api-key-result");
		out.className = "result"; out.textContent = "Testing...";
		const r = await api().test_api_key(S.draft.youtube_api_key || "");
		out.className = "result " + (r.ok ? "ok" : "err");
		out.textContent = r.message;
	},
	"add-channel": async () => {
		const input = $("#add-channel");
		const out = $("#add-result");
		out.className = "result"; out.textContent = "Looking up channel...";
		const r = await api().add_channel(input.value);
		out.className = "result " + (r.ok ? "ok" : "err");
		if (r.ok) {
			S.follows = r.follows;
			out.textContent = r.added ? `Now following ${r.entry.name}` : `You already follow ${r.entry.name}`;
			input.value = "";
			setTimeout(() => render(false), 1200);
		} else out.textContent = r.message;
	},
	"browse-lsm": async () => {
		const p = await api().browse_file("json", $("#lsm-path").value);
		if (p) $("#lsm-path").value = p;
	},
	"import-lsm": async () => {
		const out = $("#lsm-result");
		out.className = "result"; out.textContent = "Importing...";
		const r = await api().import_livestream_monitor($("#lsm-path").value);
		out.className = "result " + (r.ok ? "ok" : "err");
		if (r.ok) {
			S.follows = r.follows;
			out.textContent = `Imported ${r.added} new channels (${r.total} in file: ${r.youtube} YouTube, ${r.twitch} Twitch). Checking them now...`;
			updateChrome();
		} else out.textContent = r.message;
	},
	"import-subs": async () => {
		const out = $("#subs-result");
		if (JSON.stringify(S.draft) !== JSON.stringify(S.settings)) S.settings = await api().save_settings(S.draft);
		out.className = "result"; out.textContent = "Reading your subscriptions...";
		const r = await api().import_subscriptions();
		out.className = "result " + (r.ok ? "ok" : "err");
		if (r.ok) { S.follows = r.follows; out.textContent = `Imported ${r.added} new channels (${r.total} subscriptions).`; updateChrome(); }
		else out.textContent = r.message;
	},
	"copy-log": () => { api().copy(S.log.map(l => `${new Date(l.t * 1000).toLocaleTimeString()} [${l.source}] ${l.line}`).join("\r\n")); toast("Copied"); },
	"quit-cancel": () => closeModal(),
	"quit-keep": () => api().win_quit(false),
	"quit-close": () => api().win_quit(true),
};

// the title bar's activity button (app.js activityPopToggle)
Object.assign(ACTIONS, {
	"activity-pop": () => activityPopToggle(),
	"activity-health": () => { activityPopToggle(false); go("settings", { tab: "general" }); },
});

/* YouTube frontend pages, in Streamlink Twitch GUI's style:
 *   YouTube > Home / Subscriptions / History (signed in)
 *   channel page (Live / Videos tabs, follow button)   ~ Twitch GUI "channel"
 */
"use strict";

function itemToStream(i) {
	const key = `youtube:${i.video_id}`;
	const known = S.monitor.streams.find(s => s.key === key);
	if (known) return Object.assign({}, i, known);    // monitor data has exact start times
	let sched = i.scheduled_at;
	const m = !sched && /Scheduled for (.+)$/.exec(i.published_text || "");
	if (m) {
		const t = Date.parse(m[1].replace(/[  ]/g, " ").replace(",", ""));
		if (!isNaN(t)) sched = Math.floor(t / 1000);
	}
	return {
		key, provider: "youtube", status: i.status, video_id: i.video_id,
		channel_key: `youtube:${i.channel_id}`, channel_id: i.channel_id, channel: i.channel, handle: i.handle,
		avatar: i.avatar, title: i.title, viewers: i.viewers, started_at: null, scheduled_at: sched,
		thumbnail: i.thumbnail, game: "", description: i.description || "",
		url: `https://www.youtube.com/watch?v=${i.video_id}`,
		views_text: i.views_text, published_text: i.published_text, duration_text: i.duration_text,
		progress: i.progress, members_only: i.members_only,
	};
}

function fetchMoreButton(page, fetching) {
	// Twitch GUI's infinite-scroll component
	return `<div class="infinite-scroll"><button type="button" class="btn btn-default icon-and-text" data-action="fetch-more" data-page="${esc(page)}" ${fetching ? "disabled" : ""}>
		<i class="fa ${fetching ? "fa-spinner fa-spin" : "fa-chevron-down"}"></i>${fetching ? "Loading" : "Fetch more"}</button></div>`;
}

/* ---------------------------------------------------------- page loader */
function pageKey() { return S.route.name + ":" + JSON.stringify(S.route.params || {}); }

function usePage(loader) {
	const key = pageKey();
	let p = S.pages[key];
	if (!p) {
		p = S.pages[key] = { loading: true };
		loader().then(r => {
			Object.assign(p, r || {}, { loading: false });
			if (pageKey() === key) render(false);
		}).catch(e => {
			Object.assign(p, { loading: false, ok: false, message: String(e) });
			if (pageKey() === key) render(false);
		});
	}
	return p;
}
function reloadPage() { delete S.pages[pageKey()]; render(false); }

function loadingOrError(p) {
	if (p.loading) return `<div class="loading-big"><span class="spinner"></span></div>`;
	if (p.signin) return signInPrompt();
	if (p.ok === false) return `<p><i class="fa fa-exclamation-triangle"></i> ${esc(p.message || "Something went wrong")}</p>
		<ul class="list-empty"><li><a data-action="reload-page"><i class="fa fa-caret-right"></i>Try again</a></li></ul>`;
	return null;
}
function refreshQuickBar(extra = "") {
	return quickBar(extra + `<button type="button" class="btn btn-default" data-action="reload-page" title="Refresh"><i class="fa fa-refresh"></i></button>`);
}
function streamsList(items) {
	let list = items.map(itemToStream);
	if (list.length && list.every(s => s.status === "upcoming")) {
		list = list.sort((a, b) => (a.scheduled_at || 9e12) - (b.scheduled_at || 9e12));
	}
	return `<ul class="content-list streams">${list.map(streamItem).join("")}</ul>`;
}
function signInPrompt() {
	return `<p>Sign in to your YouTube account to see this page.</p>
		<p><button type="button" class="btn btn-primary icon-and-text" data-action="signin"><i class="fa fa-sign-in"></i>Sign in to YouTube</button></p>`;
}

/* ---------------------------------------------------------- channel page */
ROUTES["channel"] = params => {
	const tab = params.tab || "streams";
	const infoKey = "channel-info:" + params.id;
	const p = usePage(() => api().channel_page(params.id, tab, null));
	if (p.info && p.info.name) S.pages[infoKey] = p.info;
	const info = S.pages[infoKey] || {};
	const following = S.follows.some(f => f.provider === "youtube" && f.id === params.id);
	const live = S.monitor.streams.find(s => s.channel_key === `youtube:${params.id}` && s.status === "live");
	const header = `<section class="channel-header">
		<div class="logo">${info.avatar ? `<img src="${esc(info.avatar)}" data-fallback="logo" data-icon="fa-youtube-play">` : `<div class="previewError"><i class="fa fa-youtube-play"></i></div>`}${live ? `<div class="live-ring"></div>` : ""}</div>
		<div class="text">
			<h2>${esc(info.name || "Channel")}</h2>
			<div class="stats">${info.handle ? `<span>${esc(info.handle)}</span>` : ""}${info.subscribers ? `<span><i class="fa fa-users"></i> ${esc(info.subscribers)}</span>` : ""}${info.videos_count ? `<span><i class="fa fa-film"></i> ${esc(info.videos_count)}</span>` : ""}</div>
			<div class="status" title="${esc(info.description || "")}">${esc((info.description || "").split("\n")[0])}</div>
		</div>
		<div class="button-list-horizontal">
			${live ? `<button type="button" class="btn btn-success" data-action="channel-launch-live" title="Launch live stream"><i class="fa fa-play"></i></button>` : ""}
			<button type="button" class="btn ${following ? "btn-danger" : "btn-primary"}" data-action="channel-follow" data-id="${esc(params.id)}"
				data-name="${esc(info.name || "")}" data-handle="${esc(info.handle || "")}" data-avatar="${esc(info.avatar || "")}"
				title="${following ? "Unfollow" : "Follow"} ${esc(info.name || "")}"><i class="fa ${following ? "fa-heart" : "fa-heart-o"}"></i></button>
			<button type="button" class="btn btn-info" data-action="open-url" data-url="https://www.youtube.com/channel/${esc(params.id)}" title="Open in browser"><i class="fa fa-external-link"></i></button>
		</div>
	</section>
	<ul class="sub-menu">${[["streams", "Live"], ["videos", "Videos"]].map(([id, n]) =>
		`<li class="${id === tab ? "active" : ""}" data-action="channel-tab" data-tab="${id}">${n}</li>`).join("")}</ul>`;
	const wait = loadingOrError(p);
	if (wait) return header + wait;
	let body;
	if (tab === "streams") {
		const lv = p.items.filter(i => i.status === "live"), up = p.items.filter(i => i.status === "upcoming"), past = p.items.filter(i => i.status === "video");
		body = (lv.length ? `<h3>Live now</h3>${streamsList(lv)}` : "") + (up.length ? `<h3>Upcoming</h3>${streamsList(up)}` : "") +
			(past.length ? `<h3>Past streams</h3>${streamsList(past)}` : "");
	} else {
		body = streamsList(p.items);
	}
	if (!p.items.length) body = `<p>Nothing to show.</p>`;
	return header + body + (p.continuation ? fetchMoreButton("page", p.fetching) : "");
};

/* ---------------------------------------------------------------- actions */
Object.assign(ACTIONS, {
	"reload-page": () => reloadPage(),
	"channel-tab": el => go("channel", { id: S.route.params.id, tab: el.dataset.tab }),
	"channel-follow": async el => {
		const id = el.dataset.id;
		const following = S.follows.some(f => f.provider === "youtube" && f.id === id);
		if (following) {
			S.follows = await api().unfollow("youtube", id);
			toast("Unfollowed " + (el.dataset.name || id));
		} else {
			S.follows = await api().follow({ provider: "youtube", id, name: el.dataset.name, handle: el.dataset.handle, avatar: el.dataset.avatar });
			toast("Following " + (el.dataset.name || id));
		}
		render(false);
	},
	"channel-launch-live": () => {
		const live = S.monitor.streams.find(s => s.channel_key === `youtube:${S.route.params.id}` && s.status === "live");
		if (live) launch(live);
	},
	"fetch-more": async el => {
		if (el.dataset.page === "search") {
			const r = S.search;
			if (!r.result || !r.result.continuation || r.fetching) return;
			r.fetching = true; render(false);
			const more = await api().search(r.q, r.filter, r.result.continuation);
			r.fetching = false;
			r.result.items = r.result.items.concat(more.items || []);
			r.result.continuation = more.continuation;
			render(false);
			return;
		}
		const p = S.pages[pageKey()];
		if (!p || !p.continuation || p.fetching) return;
		p.fetching = true; render(false);
		const rn = S.route.name, prm = S.route.params;
		let more;
		if (rn === "channel") more = await api().channel_page(prm.id, prm.tab || "streams", p.continuation);
		p.fetching = false;
		if (more && more.ok) {
			const seen = new Set(p.items.map(i => i.video_id));
			p.items = p.items.concat(more.items.filter(i => !seen.has(i.video_id)));
			p.continuation = more.continuation;
		} else p.continuation = null;
		render(false);
	},
	"signin": () => {
		S.loginPending = true;
		api().account_login();
		render(false);
	},
	"signout": () => {
		confirmModal("Sign out?", "Sign out of your YouTube account in this app?",
			`<button type="button" class="btn btn-primary icon-and-text" data-action="modal-dismiss"><i class="fa fa-arrow-left"></i>Cancel</button>
			 <button type="button" class="btn btn-danger icon-and-text" data-action="signout-confirm"><i class="fa fa-sign-out"></i>Sign out</button>`);
	},
	"signout-confirm": async () => {
		closeModal();
		await api().account_logout();
		S.account = null; S.signedIn = false; S.pages = {};
		render(true);
	},
});

/* extra context-menu entries for videos: play from start */
document.addEventListener("contextmenu", e => {
	const li = e.target.closest(".video-item[data-key]");
	if (!li) return;
	setTimeout(() => {
		const menu = $(".context-menu");
		const s = streamFromEl(li);
		if (!menu || !s) return;
		const add = (html, fn) => {
			const item = document.createElement("li");
			item.innerHTML = html;
			item.addEventListener("click", () => { hideContextMenu(); fn(); });
			menu.insertBefore(item, menu.children[1] || null);
		};
		add(`<i class="fa fa-step-backward"></i>Play from the start`, () => launch(s, null, 0));
	}, 0);
});

// the app is started at the end of collab.js (the last script)

/* ---------------------------------------------- card size + hover card */
const CARD_SIZES = ["small", "medium", "large", "xlarge"];
function applyCardSize() {
	CARD_SIZES.forEach(c => document.body.classList.toggle("cards-" + c, (S.settings.card_size || "small") === c));
}
function cardSizeButtons() {
	return `<span class="toolbar-gap"></span><div class="multibtn"><button type="button" class="btn btn-default" data-action="card-size" data-dir="-1" title="Smaller cards"><i class="fa fa-search-minus"></i></button><button type="button" class="btn btn-default" data-action="card-size" data-dir="1" title="Bigger cards"><i class="fa fa-search-plus"></i></button></div><span class="toolbar-gap"></span>`;
}
ACTIONS["card-size"] = async el => {
	const i = CARD_SIZES.indexOf(S.settings.card_size || "small") + Number(el.dataset.dir);
	const next = CARD_SIZES[Math.max(0, Math.min(CARD_SIZES.length - 1, i))];
	S.settings = await api().save_settings({ card_size: next });
	S.draft = deepCopy(S.settings);
	applyCardSize();
};

let hoverTimer = null;
function hideHoverCard() {
	clearTimeout(hoverTimer);
	const el = document.getElementById("hover-card");
	if (el) el.remove();
}
function showHoverCard(li) { showHoverCardBase(li); runHooks("showHoverCard", undefined, li); }
function showHoverCardBase(li) {
	const s = streamFromEl(li);
	if (!s) return;
	hideHoverCard();
	const facts = [];
	if (s.status === "live") {
		facts.push(`<span class="badge ${s.premiere ? "premiere" : "live"}">${s.premiere ? "PREMIERE" : "LIVE"}</span>`);
		if (s.started_at) facts.push(`<span><i class="fa fa-clock-o"></i>${hoursFromNow(s.started_at)} (since ${esc(fmtDate(s.started_at, false))})</span>`);
		if (s.viewers != null) facts.push(`<span><i class="fa fa-users"></i>${Number(s.viewers).toLocaleString()} watching</span>`);
	} else if (s.status === "upcoming") {
		facts.push(`<span class="badge upcoming">UPCOMING</span>`);
		if (s.scheduled_at) facts.push(`<span><i class="fa fa-calendar"></i>${esc(fmtDate(s.scheduled_at))} (${esc(timeUntil(s.scheduled_at))})</span>`);
		else if (s.published_text) facts.push(`<span><i class="fa fa-calendar"></i>${esc(s.published_text)}</span>`);
	} else {
		if (s.duration_text) facts.push(`<span><i class="fa fa-film"></i>${esc(s.duration_text)}</span>`);
		if (s.views_text) facts.push(`<span><i class="fa fa-eye"></i>${esc(s.views_text)}</span>`);
		if (s.published_text) facts.push(`<span><i class="fa fa-calendar-o"></i>${esc(s.published_text)}</span>`);
	}
	if (s.game) facts.push(`<span><i class="fa fa-gamepad"></i>${esc(s.game)}</span>`);
	if (s.members_only) facts.push(`<span><i class="fa fa-star"></i>Members only</span>`);
	const card = document.createElement("div");
	card.id = "hover-card";
	card.innerHTML = `<header>${s.avatar ? `<img src="${esc(s.avatar)}">` : ""}
		<div class="who"><b>${esc(s.channel || s.handle || "")}</b><span><i class="fa ${providerIcon(s.provider)}"></i> ${providerName(s.provider)}${s.handle ? " · " + esc(s.handle) : ""}</span></div></header>
		<div class="title">${esc(s.title || "")}</div>
		<div class="facts">${facts.join("")}</div>
		${s.description ? `<div class="desc">${esc(String(s.description).slice(0, 400))}</div>` : ""}`;
	document.body.appendChild(card);
	const r = li.getBoundingClientRect(), w = card.offsetWidth, h = card.offsetHeight;
	let x = r.right + 10;
	if (x + w > window.innerWidth - 8) x = r.left - w - 10;
	if (x < 8) x = Math.min(window.innerWidth - w - 8, Math.max(8, r.left));
	const y = Math.max(8, Math.min(window.innerHeight - h - 8, r.top));
	card.style.left = x + "px";
	card.style.top = y + "px";
}
document.addEventListener("mouseover", e => {
	const li = e.target.closest(".stream-item");
	if (!li || li.contains(e.relatedTarget)) return;
	hideHoverCard();
	if (S.settings.hover_card === false) return;
	hoverTimer = setTimeout(() => showHoverCard(li), 450);
});
document.addEventListener("mouseout", e => {
	const li = e.target.closest(".stream-item");
	if (li && !li.contains(e.relatedTarget)) hideHoverCard();
});
document.addEventListener("scroll", hideHoverCard, true);
document.addEventListener("mousedown", hideHoverCard, true);

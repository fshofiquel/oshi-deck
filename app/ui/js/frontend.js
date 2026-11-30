/* YouTube frontend pages, in Streamlink Twitch GUI's style:
 *   YouTube > Home / Subscriptions / History (signed in)
 *   (the old channel page is the talent page's Videos tab now - js/talentpage.js)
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

function fetchMoreButton(page, fetching, action = "fetch-more") {
	// Twitch GUI's infinite-scroll component
	return `<div class="infinite-scroll"><button type="button" class="btn btn-default icon-and-text" data-action="${esc(action)}" data-page="${esc(page)}" ${fetching ? "disabled" : ""}>
		<i class="fa ${fetching ? "fa-spinner fa-spin" : "fa-chevron-down"}"></i>${fetching ? "Loading" : "Fetch more"}</button></div>`;
}

function streamsList(items) {
	let list = items.map(itemToStream);
	if (list.length && list.every(s => s.status === "upcoming")) {
		list = list.sort((a, b) => (a.scheduled_at || 9e12) - (b.scheduled_at || 9e12));
	}
	return `<ul class="content-list streams">${list.map(streamItem).join("")}</ul>`;
}

/* ---------------------------------------------------------- channel page */
// the old channel page is the talent page's Videos tab: every old link ("channel", id) lands there
ROUTES["channel"] = params => {
	// old links asked for the channel's streams by default: open those, not the uploads
	S.tpVideos.mode = params.tab === "videos" ? "videos" : "streams";
	S.route = { name: "talent", params: { key: "youtube:" + params.id, tab: "videos" } };
	return drawPage("talent", S.route.params);           // with the talent page's own hooks
};

/* ---------------------------------------------------------------- actions */
Object.assign(ACTIONS, {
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

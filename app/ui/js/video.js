/* In-app video page (2.6.0) - docs/plan-video.md, mock-up docs/design-video/A-youtube-like.html.
 * The picture is the app's own mpv drawn in a native panel the backend places over the page's player box (api().video_rect):
 * HTML can't draw over it, so the controls sit below it, the panel hides while a modal / menu / dropdown is open, and
 * when you leave the page it shrinks to a mini player in the bottom-right corner (320x180) with a frame beside it.
 * Likes / comments: the official YouTube Data API through yt_* calls (your own Google sign-in). */
"use strict";

function vdLoadTheater() { try { return localStorage.getItem("vd-theater") === "1"; } catch (e) { return false; } }
S.video = { theater: vdLoadTheater(), theaterFor: "", sid: null, vid: null, seen: {}, auto: {}, acct: null, acctAsked: false, info: null, infoState: "", cm: null, rep: {}, draft: {}, descOpen: false, stream: null, quality: null, lastSid: null, switching: null, chat: null,
	tab: "", fs: false, reply: null, posting: false, rating: "", likeBusy: false, err: "" };

/* ---------------------------------------------------------------- api (a missing method = an error state, never a throw) */
async function vcall(name, ...args) {
	try {
		const f = window.pywebview && window.pywebview.api && window.pywebview.api[name];
		if (typeof f !== "function") return { ok: false, message: "Not available in this version of the app" };
		const r = await f.apply(window.pywebview.api, args);
		return r == null ? { ok: false, message: "No answer from the app" } : r;
	} catch (e) { return { ok: false, message: String((e && e.message) || e) }; }
}

/* ---------------------------------------------------------------- what is playing */
function vdSession(sid) {
	const id = sid || S.video.sid;
	const s = id && S.sessions[id];
	return s && s.embed ? s : null;
}
// the page's session wherever it plays (the app or the mpv window); vdSession() = only one in the app
function vdPageSession() { const id = S.video.sid; return (id && S.sessions[id]) || null; }
function vdSwitching(sess) { const w = S.video.switching; return !!w && !!sess && w.from === sess.id; }
function vdLive(sess) { return !!sess && (sess.vod === false || (sess.stream && sess.stream.status === "live")); }
function vdVideoId(sess) { return sess && sess.stream ? (sess.stream.video_id || "") : ""; }
function vdAlive(sess) { return !!sess && !["ended", "error"].includes(sess.state); }
function vdChannelId(st) { return st.channel_id || (st.channel_key || "").replace(/^youtube:/, "") || ""; }
function vdTalentKey(st) { return typeof talentKeyFor === "function" && st.channel_key ? talentKeyFor(st.channel_key) : null; }
function vdPick(o, ...names) { for (const n of names) if (o && o[n] != null && o[n] !== "") return o[n]; return null; }
function vdTs(v) { if (typeof v === "number") return v > 1e11 ? v / 1000 : v; if (typeof v === "string") { const t = Date.parse(v); return isNaN(t) ? 0 : t / 1000; } return 0; }
function vdAgo(ts) {
	if (!ts) return "";
	const s = Math.max(0, Date.now() / 1000 - ts), n = (v, u) => `${v} ${u}${v === 1 ? "" : "s"} ago`;
	if (s < 3600) return n(Math.max(1, Math.round(s / 60)), "minute");
	if (s < 86400) return n(Math.round(s / 3600), "hour");
	if (s < 86400 * 30) return n(Math.round(s / 86400), "day");
	if (s < 86400 * 365) return n(Math.round(s / (86400 * 30)), "month");
	return n(Math.round(s / (86400 * 365)), "year");
}
function vdCount(n) { return n == null || n === "" || isNaN(n) ? "" : Number(n).toLocaleString("en-US"); }

// text with links (app's open-url) and timestamps (1:02:15 seeks the player) - everything escaped
function vdRich(text) {
	const out = [];
	let last = 0;
	const raw = String(text == null ? "" : text);
	const re = /(https?:\/\/[^\s<]+)|(?<![\d:])((?:\d{1,2}:)?\d{1,2}:\d{2})(?![\d:])/g;
	let m;
	while ((m = re.exec(raw))) {
		out.push(esc(raw.slice(last, m.index)));
		last = m.index + m[0].length;
		if (m[1]) {
			let u = m[1];
			const tail = /[.,;:!?)\]'"]+$/.exec(u);
			if (tail) { u = u.slice(0, u.length - tail[0].length); last -= tail[0].length; }
			out.push(`<a data-action="open-url" data-url="${esc(u)}" tabindex="0">${esc(u.replace(/^https?:\/\//, "").slice(0, 48))}${u.length > 56 ? "..." : ""}</a>`);
		} else {
			const p = m[2].split(":").map(Number);
			if (p.length === 3 ? p[1] > 59 || p[2] > 59 : p[1] > 59) { out.push(esc(m[0])); continue; }
			const secs = p.length === 3 ? p[0] * 3600 + p[1] * 60 + p[2] : p[0] * 60 + p[1];
			out.push(`<a class="vd-ts" data-action="vd-seek" data-t="${secs}" tabindex="0" title="Jump to ${esc(m[2])}">${esc(m[2])}</a>`);
		}
	}
	out.push(esc(raw.slice(last)));
	return out.join("").replace(/\r?\n/g, "<br>");
}
function vdAvatar(url, name, cls) {
	return url ? `<img class="vd-av ${cls || ""}" src="${esc(url)}" alt="" referrerpolicy="no-referrer" data-fallback="logo" loading="lazy">`
		: `<span class="vd-av ${cls || ""}">${esc(String(name || "?").replace(/^@/, "").slice(0, 1).toUpperCase() || "?")}</span>`;
}

/* ---------------------------------------------------------------- loading: account, details, comments, more from the talent */
function vdReset(vid) {
	const V = S.video;
	Object.assign(V, { vid, info: null, infoState: "", cm: null, rep: {}, descOpen: false, tab: "", reply: null, rating: "", likeBusy: false, err: "" });
}
function vdAlsoRedraw(fn) {
	return (...a) => { const r = fn(...a); vdRedraw(); return r; };
}
function vdRedraw() {
	if (S.route.name !== "video") return;
	const a = typeof document !== "undefined" && document.activeElement;
	if (a && a.matches && a.matches("[data-vd-draft]")) {
		if (!a._vdLater) { a._vdLater = true; a.addEventListener("blur", () => { a._vdLater = false; setTimeout(vdRedraw, 0); }, { once: true }); }
		return;
	}
	render(false);
}
function vdLoadAccount(force) {
	const V = S.video;
	if (V.acctAsked && !force) return;
	V.acctAsked = true;
	vcall("yt_account").then(r => {
		V.acct = r && r.ok !== false ? { signed_in: !!r.signed_in, configured: !!r.configured, error: r.error || "" } : { signed_in: false, configured: false, error: (r && r.message) || "" };
		if (V.acct.signed_in && V.vid && !V.cm) vdLoadComments(true);
		if (V.acct.signed_in && V.info && !V.rating) vdLoadInfo(V.vid, true);
		vdRedraw();
	});
}
function vdLoadInfo(vid, quiet) {
	const V = S.video;
	if (!vid) return;
	if (!quiet) V.infoState = "loading";
	vcall("yt_video", vid).then(r => {
		if (V.vid !== vid) return;
		if (r.ok === false) { V.infoState = "error"; V.err = r.message || ""; }
		else { V.info = r; V.infoState = "ok"; if (r.rating) V.rating = r.rating; }
		vdRedraw();
	});
}
function vdLoadComments(reset) {
	const V = S.video, vid = V.vid;
	if (!vid) return;
	if (reset || !V.cm) V.cm = { order: (V.cm && V.cm.order) || "relevance", items: [], next: null, loading: false, err: "", done: false };
	const c = V.cm;
	if (c.loading) return;
	c.loading = true;
	vcall("yt_comments", vid, c.order, c.next || null).then(r => {
		if (V.vid !== vid || V.cm !== c) return;
		c.loading = false; c.done = true;
		if (r.ok === false) c.err = r.message || "Couldn't load the comments";
		else { c.err = ""; c.items = c.items.concat(r.items || []); c.next = r.next || null; }
		vdRedraw();
	});
	setTimeout(vdRedraw, 0);          // the "loading" state - after the page that asked has finished drawing
}
function vdMoreEntry(cid) {
	const V = S.tpVideos, ck = cid + "|videos";
	if (V.cache[ck]) return V.cache[ck];
	const e = V.cache[ck] = { loading: true, ok: true, items: [], continuation: null };
	const done = fn => { if (V.cache[ck] === e) { fn(); vdRedraw(); } };
	vcall("channel_page", cid, "videos", null).then(r => done(() => {
		if (r.ok === false) Object.assign(e, { loading: false, ok: false, message: r.message || "Couldn't load their videos" });
		else { if (r.info && r.info.name) V.info[cid] = r.info; Object.assign(e, { loading: false, items: r.items || [], continuation: r.continuation || null }); }
	}));
	return e;
}
// called by the page while it draws: starts what the current video still needs (each thing once)
function vdEnsure(sess, st) {
	const V = S.video, vid = vdVideoId(sess) || st.video_id || "";
	if (vid && V.vid !== vid) vdReset(vid);
	if (!V.acctAsked) vdLoadAccount(false);
	if (vid && !V.infoState) vdLoadInfo(vid);
	if (vid && V.acct && V.acct.signed_in && !V.cm) vdLoadComments(true);
	if (sess && vdAlive(sess)) vdLoadChat(sess, st, false);
}

/* ---------------------------------------------------------------- the page */
function vdStreamFor(p) {
	const sess = p.sid && S.sessions[p.sid] ? S.sessions[p.sid]
		: Object.values(S.sessions).find(s => s.embed && (!p.key || (s.stream && s.stream.key === p.key)));
	if (sess) return { sess, st: sess.stream || {} };
	// the player closed: the stream this page showed (S.video.stream) - "Play again" starts that one, not a guess
	// only for this page's own route (its key, its last sid) - an older {sid} route mustn't show the latest stream
	const V = S.video, mine = p.key ? !!V.stream && V.stream.key === p.key : !p.sid || p.sid === V.lastSid || p.sid === V.sid;
	const mem = V.stream && mine ? V.stream : null;
	if (mem) return { sess: null, st: mem };
	const st = (p.key && (S.monitor.streams.find(s => s.key === p.key) || S.itemIndex[p.key])) || (p.key ? { key: p.key, provider: "youtube", video_id: String(p.key).replace(/^youtube:/, ""), status: "video" } : {});
	return { sess: null, st };
}
function renderVideo(p) {
	p = p || {};
	const { sess, st } = vdStreamFor(p), V = S.video;
	if (sess) { V.sid = sess.id; V.stream = sess.stream || V.stream; V.quality = sess.quality || V.quality; }
	if (!sess && p.key && st.video_id && !V.auto[p.key]) {          // a link to a video with no player yet: start it once
		V.auto[p.key] = true;
		vcall("video_open", st, null, null).then(r => {
			if (r && r.id) { S.sessions[r.id] = r; V.seen[r.id] = true; V.sid = r.id; }
			else { V.auto[p.key] = false; toast((r && r.message) || "This one can't play in the app - it opens in the browser or a separate window instead."); }
			vdRedraw();
		});
	}
	vdEnsure(sess, st);
	if (!sess && !st.video_id) return `<div class="vd"><p class="cal-empty"><i class="fa fa-info-circle"></i> Nothing is playing in the app. Pick a video from a talent page or the Home page.</p></div>`;
	const live = vdLive(sess) || st.status === "live", info = V.info || {};
	const title = vdPick(info, "title") || st.title || "";
	const tab = ["desc", "comments", "more"].includes(V.tab) ? V.tab : "desc";
	// layout B (Twitch-style): the video and the chat column side by side on top, everything else below
	return `<div class="vd ${live ? "vd-live" : ""} ${V.theater ? "vd-theater" : ""}"><div class="vd-top">
		<div class="vd-vbox">${vdBox(sess, st)}</div>
		${vdChatCol(sess, st, live)}
	</div><div class="vd-col">
		<h1 class="vd-title" data-selectable>${esc(title)}</h1>
		${vdChannelRow(sess, st, info, live)}
		${vdTabs(sess, st, tab, info)}
	</div></div>`;
}
ROUTES["video"] = renderVideo;

function vdBox(sess, st) {
	const V = S.video, state = sess ? sess.state : "none";
	let inner;
	if (state === "error" && sess.error && sess.error.kind === "processing") {
		// a stream that just ended: YouTube is still processing it - nothing can play it yet (mpv / Streamlink)
		inner = `<div class="vd-msg"><i class="fa fa-hourglass-half"></i><b>YouTube is still processing this stream</b><span>${esc(sess.error.message || "")}</span>
			<span><button type="button" class="btn btn-success icon-and-text small" data-action="vd-yt"><i class="fa fa-external-link"></i>Open on YouTube</button>
			<button type="button" class="btn btn-default icon-and-text small" data-action="vd-retry" data-session="${esc(sess.id)}"><i class="fa fa-repeat"></i>Try again</button></span></div>`;
	} else if (state === "error") {
		const msg = (sess.error && sess.error.message) || "";
		inner = `<div class="vd-msg"><i class="fa fa-exclamation-triangle"></i><b>Couldn't play it in the app</b>${msg ? `<span>${esc(msg)}</span>` : ""}
			<span><button type="button" class="btn btn-success icon-and-text small" data-action="vd-retry" data-session="${esc(sess.id)}"><i class="fa fa-repeat"></i>Try again</button>
			<button type="button" class="btn btn-default icon-and-text small" data-action="vd-window"><i class="fa fa-window-maximize"></i>Play in a separate window</button>
			<button type="button" class="btn btn-default icon-and-text small" data-action="vd-yt"><i class="fa fa-external-link"></i>Open on YouTube</button></span></div>`;
	} else if (sess && !sess.embed && state === "choosing" && (sess.available || []).length) {
		inner = vdQualityPick(sess);                // launched into the mpv window with "confirm quality" on
	} else if (sess && !sess.embed && ["preparing", "launching", "choosing"].includes(state)) {
		inner = `<div class="vd-msg quiet"><span class="spinner"></span><span>Opening the mpv window...</span></div>`;
	} else if (sess && !sess.embed && vdSwitching(sess)) {
		inner = `<div class="vd-msg quiet"><span class="spinner"></span><span>Moving it into the app...</span></div>`;
	} else if (sess && !sess.embed) {
		// 2.10.1: popped out = the normal mpv window; the chat stays here
		const open = vdAlive(sess);
		inner = `<div class="vd-msg"><i class="fa fa-window-restore"></i><b>${open ? "Playing in the mpv window" : "The mpv window was closed"}</b><span><button type="button" class="btn btn-success icon-and-text small" data-action="vd-popin" data-session="${esc(sess.id)}"><i class="fa fa-compress"></i>${open ? "Play here instead" : "Play here"}</button></span></div>`;
	} else if (state === "ended") {
		inner = `<div class="vd-msg"><i class="fa fa-check-circle-o"></i><b>Finished</b><span><button type="button" class="btn btn-success icon-and-text small" data-action="vd-replay" data-session="${esc(sess.id)}"><i class="fa fa-repeat"></i>Replay</button></span></div>`;
	} else if (state === "choosing" && (sess.available || []).length) {
		inner = vdQualityPick(sess);                // "confirm quality" is on: pick it here (the dialog isn't used on this page)
	} else if (!sess || state === "none") {
		inner = `<div class="vd-msg"><i class="fa fa-pause-circle-o"></i><b>The player is closed</b><span><button type="button" class="btn btn-success icon-and-text small" data-action="vd-reopen"><i class="fa fa-play"></i>Play again</button></span></div>`;
	} else {
		inner = `<div class="vd-msg quiet">${["preparing", "launching", "choosing"].includes(state) ? `<span class="spinner"></span><span>Starting the player...</span>` : `<i class="fa fa-film"></i><span>mpv video</span>`}</div>`;
	}
	return `<div class="vd-box" id="vd-box" data-state="${esc(state)}">${st.thumbnail && state !== "error" ? `<img class="vd-poster" src="${esc(st.thumbnail)}" alt="" referrerpolicy="no-referrer">` : ""}${inner}</div>`;
}

// 2.9.1: the quality choice for a stream that plays in this page - the streaming dialog's choice (S.choice, the same
// choose-quality / choose-default / confirm-launch actions) drawn inside the video box. No "open chat": it's beside the video.
function vdQualityPick(sess) {
	const names = (sess.available || []).slice().sort((a, b) => streamHeight(b) - streamHeight(a));
	if (!S.choice || S.choice.sid !== sess.id) S.choice = { sid: sess.id, quality: pickDefaultQuality(names, sess.quality), makeDefault: false, chat: false };
	const c = S.choice;
	return `<div class="vd-msg vd-pick" data-session="${esc(sess.id)}"><b>Quality</b>
		<div class="radio-buttons horizontal launch-qualities">${names.map(n =>
			`<button type="button" class="btn ${n === c.quality ? "checked" : ""}" data-action="choose-quality" data-value="${esc(n)}">${esc(qualityLabel(n))}</button>`).join("")}</div>
		<div class="check-box ${c.makeDefault ? "checked" : ""}" data-action="choose-default"><i></i><div><div>Make this my default</div></div></div>
		<span><button type="button" class="btn btn-success icon-and-text small" data-action="confirm-launch" title="Launch (Enter)"><i class="fa fa-play"></i>Launch</button>
		<button type="button" class="btn btn-danger icon-and-text small" data-action="close-session"><i class="fa fa-times"></i>Cancel</button></span></div>`;
}

function vdChannelRow(sess, st, info, live) {
	const name = vdPick(info, "channel", "channel_title", "channel_name") || st.channel || st.handle || "";
	const av = vdPick(info, "channel_avatar", "avatar") || (typeof avatarOf === "function" ? avatarOf(st) : st.avatar) || "";
	const tk = vdTalentKey(st), cid = vdChannelId(st);
	const subs = vdPick(info, "subscribers", "channel_subscribers"), views = vdPick(info, "views", "view_count");
	const when = vdTs(vdPick(info, "published")) || st.started_at || 0;
	const bits = [subs != null ? `${vdCount(subs)} subscribers` : "", when ? `${live ? "started" : "streamed"} ${vdAgo(when)}` : esc(st.published_text || ""),
		views != null ? `${vdCount(views)} ${live ? "watching" : "views"}` : esc(st.views_text || "")].filter(Boolean);
	const like = vdLikeButton(info);
	const nameHtml = tk ? `<a data-action="open-talent" data-key="${esc(tk)}" tabindex="0">${esc(name)}</a>` : cid && !live ? `<a data-action="open-channel" data-provider="youtube" data-id="${esc(cid)}" tabindex="0">${esc(name)}</a>` : esc(name);
	let g = null;
	try { g = typeof channelGroup === "function" && typeof tpGroupLinks === "function" ? channelGroup(typeof ytIdOf === "function" ? ytIdOf(st) : cid) : null; } catch (e) { g = null; }
	const org = g ? `<span class="tp-chip tp-group vd-org">${tpGroupLinks(g)}</span>` : "";
	const alive = !!sess && ["launching", "watching"].includes(sess.state), windowed = !!sess && !sess.embed;      // pop out once a player runs (keeps the picked quality)
	return `<div class="vd-row">${vdAvatar(av, name, "lg")}
		<div class="vd-who"><div class="vd-name">${nameHtml}${tk && typeof oshiStarsHtml === "function" ? oshiStarsHtml(tk) : ""}${org}</div><div class="vd-sub">${bits.map(x => `<span>${x}</span>`).join(" &middot; ")}</div></div>
		<span class="vd-grow"></span>${like}
		${sess && vdSwitching(sess) ? `<button type="button" class="btn btn-default icon-and-text small vd-pop" disabled><span class="spinner"></span>${windowed ? "Moving it here..." : "Opening the mpv window..."}</button>`
		: windowed ? `<button type="button" class="btn btn-default icon-and-text small vd-pop on" data-action="vd-popin" data-session="${esc(sess.id)}" title="Close the mpv window and play it here"><i class="fa fa-compress"></i>Play here</button>`
			: `<button type="button" class="btn btn-default icon-and-text small vd-pop" data-action="vd-popout" ${alive ? "" : "disabled"} title="Open it in the normal mpv window (videos continue at the same spot)"><i class="fa fa-clone"></i>Pop out</button>`}
		<button type="button" class="btn btn-default icon-and-text small" data-action="vd-yt"><i class="fa fa-youtube-play"></i>Open on YouTube</button>
		<button type="button" class="btn btn-default icon-and-text small" data-action="vd-share" title="Copy the link"><i class="fa fa-share"></i>Share</button></div>`;
}
function vdLikeButton(info) {
	const V = S.video, signed = !!(V.acct && V.acct.signed_in), on = V.rating === "like";
	const n = vdPick(info, "likes", "like_count");
	const tip = signed ? (on ? "Remove your like" : "Like this video") : "Sign in with Google (Settings > Accounts) to like";
	return `<button type="button" class="vd-like ${on ? "on" : ""}" data-action="vd-like" ${V.likeBusy ? "disabled" : ""} title="${esc(tip)}" aria-pressed="${on}"><i class="fa ${on ? "fa-thumbs-up" : "fa-thumbs-o-up"}"></i>${n != null ? esc(fmtViewers(Number(n)).toUpperCase()) : "Like"}</button>`;
}

function vdDescription(st, info) {
	const V = S.video, text = vdPick(info, "description") || "";
	if (!text) return V.infoState === "loading" ? `<div class="vd-desc quiet"><span class="spinner"></span></div>` : "";
	const views = vdPick(info, "views", "view_count"), when = vdTs(vdPick(info, "published"));
	const head = [views != null ? `${vdCount(views)} views` : "", when ? new Date(when * 1000).toLocaleDateString([], { year: "numeric", month: "short", day: "numeric" }) : ""].filter(Boolean).join(" · ");
	return `<div class="vd-desc ${V.descOpen ? "open" : ""}" data-selectable>${head ? `<b>${esc(head)}</b><br>` : ""}<div class="vd-desc-t">${vdRich(text)}</div>
		<a class="vd-more" data-action="vd-desc" tabindex="0" role="button">${V.descOpen ? "Show less" : "...more"}</a></div>`;
}

/* ---------------------------------------------------------------- comments */
function vdAccountHint() {
	const a = S.video.acct;
	if (!a) return `<p class="cal-empty"><span class="spinner"></span></p>`;
	const link = `<a data-action="goto" data-route="settings" data-tab="accounts" tabindex="0">Settings &rsaquo; Accounts</a>`;
	return `<p class="vd-hint"><i class="fa fa-info-circle"></i> ${a.configured
		? `Sign in with Google to see the comments and to like or comment (${link}).`
		: `To see comments and like, set up the YouTube sign-in first (${link}).`}${a.error ? ` <span>${esc(a.error)}</span>` : ""}</p>`;
}
function vdComments(st, info) {
	const V = S.video, a = V.acct, c = V.cm;
	const total = vdPick(info, "comments", "comment_count");
	const head = (n, order) => `<div class="vd-ch"><h2>${n != null ? `${vdCount(n)} comments` : "Comments"}</h2>${order
		? ["relevance", "time"].map(o => `<button type="button" class="tw-chip ${c && c.order === o ? "on" : ""}" data-action="vd-order" data-order="${o}">${o === "time" ? "Newest" : "Top"}</button>`).join("") : ""}</div>`;
	if (!a || !a.signed_in) return `<section class="vd-cm">${head(total, false)}${vdAccountHint()}</section>`;
	const add = `<div class="vd-add">${vdAvatar("", "Y")}<input type="text" class="vd-in" data-vd-draft="new" placeholder="Add a comment... (posts as your Google account)" value="${esc(V.draft.new || "")}" aria-label="Add a comment">
		<button type="button" class="btn btn-primary small" data-action="vd-post" ${V.posting ? "disabled" : ""}>Comment</button></div>`;
	let body;
	if (!c || (c.loading && !c.items.length)) body = `<div class="loading-big"><span class="spinner"></span></div>`;
	else if (c.err && !c.items.length) body = `<p class="vd-hint"><i class="fa fa-exclamation-triangle"></i> ${esc(c.err)}</p>`;
	else if (!c.items.length) body = `<p class="cal-empty">No comments yet.</p>`;
	else body = c.items.map(x => vdComment(x, false)).join("")
		+ (c.err ? `<p class="bk-err">${esc(c.err)}</p>` : "")
		+ (c.next ? `<button type="button" class="btn btn-default icon-and-text small" data-action="vd-cm-more" ${c.loading ? "disabled" : ""}><i class="fa ${c.loading ? "fa-spinner fa-spin" : "fa-chevron-down"}"></i>${c.loading ? "Loading" : "Load more"}</button>` : "");
	return `<section class="vd-cm">${head(total, !(c && c.err && !c.items.length))}${c && c.err && !c.items.length ? "" : add}${body}</section>`;
}
function vdComment(x, isReply) {
	const V = S.video, r = V.rep[x.id], n = Number(x.reply_count || 0);
	const when = vdTs(x.published);
	const open = V.reply === x.id;
	return `<div class="vd-c ${isReply ? "reply" : ""}" data-cid="${esc(x.id)}">${vdAvatar(x.author_avatar, x.author, isReply ? "sm" : "")}
		<div class="vd-cb"><div class="vd-cn">${esc(x.author)}<span>${esc(vdAgo(when))}</span></div>
		<div class="vd-ct" data-selectable>${vdRich(x.text)}</div>
		<div class="vd-ca"><span title="Likes"><i class="fa fa-thumbs-o-up"></i> ${x.likes ? esc(fmtViewers(Number(x.likes)).toUpperCase()) : ""}</span>
			${isReply ? "" : `<a data-action="vd-reply-open" data-id="${esc(x.id)}" tabindex="0" role="button">Reply</a>`}
			${!isReply && n > 0 ? `<a class="vd-rn" data-action="vd-replies" data-id="${esc(x.id)}" tabindex="0" role="button"><i class="fa ${r && r.open ? "fa-caret-up" : "fa-caret-down"}"></i> ${n} ${n === 1 ? "reply" : "replies"}</a>` : ""}</div>
		${open ? `<div class="vd-add vd-radd"><input type="text" class="vd-in" data-vd-draft="r:${esc(x.id)}" placeholder="Add a reply..." value="${esc(V.draft["r:" + x.id] || "")}" aria-label="Reply">
			<button type="button" class="btn btn-primary small" data-action="vd-reply-send" data-id="${esc(x.id)}" ${V.posting ? "disabled" : ""}>Reply</button>
			<button type="button" class="btn btn-default small" data-action="vd-reply-open" data-id="${esc(x.id)}">Cancel</button></div>` : ""}
		${r && r.open ? `<div class="vd-reps">${r.loading && !r.items.length ? `<span class="spinner"></span>` : ""}${r.err ? `<p class="bk-err">${esc(r.err)}</p>` : ""}${r.items.map(y => vdComment(y, true)).join("")}
			${r.next ? `<a class="vd-rn" data-action="vd-replies-more" data-id="${esc(x.id)}" tabindex="0" role="button">Show more replies</a>` : ""}</div>` : ""}
		</div></div>`;
}

/* ---------------------------------------------------------------- chat column (beside the video) + the tabs below */
// The chat is a real iframe, but kept OUTSIDE the page's HTML (a redraw would reload it): vdChatPlace() parks one fixed
// iframe over the empty #vd-chat-body box and moves it along. HyperChat / LiveTL run inside it (the app loads them for the frame).
function vdChatHost() { return (typeof location !== "undefined" && location.hostname) || "127.0.0.1"; }
function vdChatApply(c, r) {                 // the answer of chat_embed_url: a URL, or nothing (-> a short message)
	const url = typeof r === "string" ? r : r && typeof r.url === "string" ? r.url : "";
	c.url = url; c.state = url ? "ok" : "none";
	return c.state;
}
function vdLoadChat(sess, st, force) {
	const V = S.video, key = (st && (st.key || st.video_id)) || "";
	if (!sess || !key) return;
	// same stream: keep it - a "no chat" answer is asked again at most every 30 s (it may have been a hiccup), never in a loop
	if (!force && V.chat && V.chat.key === key && !(V.chat.state === "none" && V.chat.at && Date.now() - V.chat.at >= 30000)) return;
	const c = V.chat = { key, state: "loading", url: "", nonce: ((V.chat && V.chat.nonce) || 0) + 1, at: Date.now() };
	vcall("chat_embed_url", st, vdChatHost()).then(r => { if (V.chat !== c) return; vdChatApply(c, r); vdRedraw(); });
}
function vdChatCol(sess, st, live) {
	const V = S.video, c = V.chat;
	let body;
	if (!sess || !c || c.state === "loading") body = `<div class="vd-chat-msg"><span class="spinner"></span></div>`;
	else if (c.state === "none") body = `<div class="vd-chat-msg"><i class="fa fa-comment-o"></i><span>${live ? "This stream has no chat to show here." : "There is no chat replay for this video."}</span></div>`;
	else body = `<div class="vd-chat-body" id="vd-chat-body" data-src="${esc(c.url)}" data-nonce="${c.nonce || 0}"></div>`;
	return `<aside class="vd-chatcol" id="vd-chatcol" aria-label="${live ? "Live chat" : "Chat replay"}"><div class="vd-chat-in">
		<div class="vd-chat-head"><b>${live ? "Live chat" : "Chat replay"}</b><span class="vd-grow"></span>
			<button type="button" class="vd-chat-pop" data-action="vd-chat" title="Pop the chat out into its own window" aria-label="Pop the chat out"><i class="fa fa-external-link"></i></button></div>
		<div class="vd-chat-wrap">${body}</div></div></aside>`;
}
function vdTabs(sess, st, tab, info) {
	const f = typeof followOf === "function" && st.channel_key ? followOf(st.channel_key) : null;
	const tname = (f && f.name) || st.channel || st.handle || "";
	const tabs = [["desc", "Description"], ["comments", "Comments"], ["more", `More from ${esc(tname || "this channel")}`]];
	const bar = `<div class="vd-tabs" role="tablist">${tabs.map(([id, l]) => `<span class="vd-tab ${id === tab ? "on" : ""}" role="tab" tabindex="0" aria-selected="${id === tab}" data-action="vd-tab" data-tab="${id}">${l}</span>`).join("")}</div>`;
	if (tab === "comments") return bar + vdComments(st, info);
	if (tab === "more") return bar + vdMore(sess, st, tname);
	return bar + (vdDescription(st, info) || `<p class="cal-empty">No description.</p>`);
}
function vdMore(sess, st, tname) {
	const tk = vdTalentKey(st), cid = vdChannelId(st);
	if (!cid) return `<p class="cal-empty">Nothing to show.</p>`;
	const e = vdMoreEntry(cid), cur = vdVideoId(sess) || st.video_id;
	if (e.loading) return `<div class="loading-big"><span class="spinner"></span></div>`;
	if (!e.ok) return `<p class="bk-err"><i class="fa fa-exclamation-triangle"></i> ${esc(e.message || "Something went wrong")}</p>`;
	const items = e.items.filter(i => i.video_id && i.video_id !== cur).slice(0, 20);
	return `<div class="vd-more-grid">` + (items.length ? items.map(v => `<div class="vd-it" tabindex="0" ${typeof tpVideoAttrs === "function" ? tpVideoAttrs(Object.assign({ channel: tname }, v)) : ""} title="${esc(v.title || "")}">
		<div class="vd-th">${v.thumbnail ? `<img src="${esc(v.thumbnail)}" alt="" loading="lazy" referrerpolicy="no-referrer">` : ""}${v.duration_text ? `<span>${esc(v.duration_text)}</span>` : ""}</div>
		<div><div class="vd-it-t">${esc(v.title || "")}</div><div class="vd-it-s">${esc([v.channel || tname, v.published_text].filter(Boolean).join(" · "))}</div></div></div>`).join("")
		: `<p class="cal-empty">Nothing to show.</p>`) + `</div>` + (tk ? `<button type="button" class="btn btn-default icon-and-text small" data-action="open-talent" data-key="${esc(tk)}"><i class="fa fa-id-card-o"></i>Their page</button>` : "");
}
// parks the one chat iframe over the box (rect r), clipped to the content area (a: top / bottom); on = false hides it
let _vdChatEl = null;
function vdChatPlace(on, src, nonce, r, a) {
	if (typeof document === "undefined" || !document.createElement) return null;
	if (!_vdChatEl) {
		if (!on || !src) return null;
		_vdChatEl = document.createElement("iframe");
		_vdChatEl.id = "vd-chat-frame"; _vdChatEl.className = "vd-chat-frame";
		_vdChatEl.setAttribute("allow", "clipboard-write; autoplay");
		_vdChatEl.setAttribute("title", "Chat");
		if (document.body && document.body.appendChild) document.body.appendChild(_vdChatEl);
	}
	const f = _vdChatEl, st = f.style;
	const clipT = on && r && a ? Math.max(0, a.top - r.top) : 0, clipB = on && r && a ? Math.max(0, r.bottom - a.bottom) : 0;
	if (!on || !src || !r || r.width < 8 || r.height < 8 || clipT + clipB >= r.height - 4) { st.display = "none"; return f; }
	const k = src + "|" + (nonce || 0);
	if (f._k !== k) { f._k = k; f.src = src; }
	st.display = "block"; st.left = Math.round(r.left) + "px"; st.top = Math.round(r.top) + "px"; st.width = Math.round(r.width) + "px"; st.height = Math.round(r.height) + "px";
	st.clipPath = clipT || clipB ? `inset(${Math.round(clipT)}px 0 ${Math.round(clipB)}px 0)` : "none";
	return f;
}
function vdChatSync() {
	const V = S.video, sess = vdAlive(vdPageSession()) ? vdPageSession() : null;      // in the app or in the mpv window
	const host = typeof document !== "undefined" && S.route.name === "video" && sess && !V.fs && document.getElementById ? document.getElementById("vd-chat-body") : null;
	if (!host || !host.getBoundingClientRect || !host.dataset || !host.dataset.src) { vdChatPlace(false); return; }
	const main = document.getElementById("content"), m = main && main.getBoundingClientRect ? main.getBoundingClientRect() : null;
	vdChatPlace(true, host.dataset.src, host.dataset.nonce, host.getBoundingClientRect(), { top: m ? m.top : 0, bottom: Math.min(m ? m.bottom : (window.innerHeight || 720), vdBarsTop()) });
}

/* ---------------------------------------------------------------- the native panel: where the video goes */
let _vdLast = "", _vdRaf = 0, _vdWasOn = false, _vdRO = null, _vdWatched = null;
function vdRect(r) { return { left: r.left, right: r.right, top: r.top, bottom: r.bottom, width: r.width != null ? r.width : r.right - r.left, height: r.height != null ? r.height : r.bottom - r.top }; }
// pure: what to tell the backend for a target box, the area it may use and whether something is open above it
function vdPayload(box, area, covered, dpr) {
	const r = vdRect(box), a = vdRect(area), eps = 1.5;
	const fits = r.width > 8 && r.height > 8 && r.left >= a.left - eps && r.right <= a.right + eps && r.top >= a.top - eps && r.bottom <= a.bottom + eps;
	const q = v => Math.round(v * 100) / 100;
	return { x: q(r.left), y: q(r.top), w: q(r.width), h: q(r.height), dpr: dpr || 1, visible: !!fits && !covered };
}
// the native panel is shown only while the video plays (it's opaque: a spinner / the quality buttons under it would be hidden)
function vdPanelReady(sess) { return !!sess && !!sess.embed && sess.state === "watching"; }
function vdCovered(box) {
	if (typeof document === "undefined") return false;
	const svc = document.getElementById("modal-service"), sd = document.getElementById("search-dropdown");
	if ((svc && svc.classList.contains("active") && !svc.classList.contains("mini")) || document.querySelector(".context-menu") || document.querySelector(".drop-down.expanded")
		|| (sd && !sd.classList.contains("hidden")) || (typeof wizActive === "function" && wizActive())) return true;
	if (!box || !document.querySelectorAll) return false;
	// floating bits: only when they actually overlap the video box
	const b = vdRect(box), hit = el => {
		if (!el || !el.getBoundingClientRect) return false;
		const r = vdRect(el.getBoundingClientRect());
		return r.width > 0 && r.height > 0 && r.left < b.right && r.right > b.left && r.top < b.bottom && r.bottom > b.top;
	};
	const floats = [svc && svc.classList.contains("mini") && svc.classList.contains("active") ? svc : null, document.getElementById("hover-card"), document.getElementById("activity-pop"), ...document.querySelectorAll(".app-toast, .mb-queue")].filter(el => el && !(el.classList && el.classList.contains("hidden")));
	if (S.npGroup) floats.push(...document.querySelectorAll("#now-playing > *"));
	return floats.some(hit);
}
function vdBarsTop() {
	let top = window.innerHeight || 720;
	for (const id of ["now-playing", "music-bar"]) {
		const el = document.getElementById(id);
		if (el && !el.classList.contains("hidden")) { const t = el.getBoundingClientRect().top; if (t > 0) top = Math.min(top, t); }
	}
	return top;
}
function vdScheduleReport() {
	if (_vdRaf) return;
	_vdRaf = typeof requestAnimationFrame === "function" ? requestAnimationFrame(vdReport) : 0;
}
function vdReport() {
	_vdRaf = 0;
	vdChatSync();
	const V = S.video, sess = vdAlive(vdSession()) ? vdSession() : null;
	if (V.fs && (!sess || S.route.name !== "video" || vdCovered())) vdLeaveFullscreen();
	if (!sess || V.fs) {
		if (!sess && _vdWasOn) { _vdWasOn = false; _vdLast = ""; vcall("video_rect", 0, 0, 0, 0, window.devicePixelRatio || 1, false); }
		vdMini(null);
		return;
	}
	const onPage = S.route.name === "video";
	const dpr = window.devicePixelRatio || 1, bars = vdBarsTop();
	let box, area;
	if (onPage) {
		vdMini(null);
		const el = document.getElementById("vd-box"), main = document.getElementById("content");
		if (!el || !main) return;
		box = el.getBoundingClientRect();
		const m = main.getBoundingClientRect();
		area = { left: m.left, right: m.right, top: m.top, bottom: Math.min(m.bottom, bars) };
	} else {
		const hole = vdMini(sess, bars);
		if (!hole) return;
		box = hole.getBoundingClientRect();
		area = { left: 0, top: 0, right: window.innerWidth || 1280, bottom: window.innerHeight || 720 };
	}
	// the native panel only once the video plays: before that the page's box (spinner, quality buttons) must be seen + clickable
	const pl = vdPayload(box, area, vdCovered(box) || !vdPanelReady(sess), dpr), key = JSON.stringify(pl);
	if (key === _vdLast) return;
	_vdLast = key; _vdWasOn = pl.visible || _vdWasOn;
	vcall("video_rect", pl.x, pl.y, pl.w, pl.h, pl.dpr, pl.visible);
}
// the mini player's frame: the video hole (320x180) with a bar above it - the bar is what you click (the video itself is native)
function vdMini(sess, bars) {
	if (typeof document === "undefined" || !document.body.appendChild) return null;
	let box = document.getElementById("vd-mini");
	if (!sess) { if (box && box.parentNode) { box.remove(); } return null; }
	if (!box) { box = document.createElement("div"); box.id = "vd-mini"; document.body.appendChild(box); }
	const st = sess.stream || {}, html = `<div class="vm-bar"><span class="vm-t" data-action="vd-return" data-session="${esc(sess.id)}" tabindex="0" role="button" title="Back to the video"><i class="fa fa-expand"></i><b>${esc(st.title || st.channel || "Video")}</b></span>
		<button type="button" class="vm-x" data-action="vd-close" data-session="${esc(sess.id)}" title="Stop and close" aria-label="Stop and close"><i class="fa fa-times"></i></button></div>
		<div class="vm-hole" data-action="vd-return" data-session="${esc(sess.id)}"></div>`;
	if (box._html !== html) { box.innerHTML = html; box._html = html; }
	box.style.bottom = Math.max(12, (window.innerHeight || 720) - (bars == null ? vdBarsTop() : bars) + 12) + "px";
	return box.querySelector ? box.querySelector(".vm-hole") : null;
}
aroundRender(routeChanged => {
	if (routeChanged && S.route.name === "video") S.video.acctAsked = false;       // signed in / out meanwhile: ask again
	return () => {
	if (typeof document === "undefined") return;
	if (document.body && document.body.classList) document.body.classList.toggle("watch-slim", S.route.name === "video"); if (S.route.name !== "video") document.body.classList.remove("slim-search");     // nav column -> icons only
	const el = document.getElementById("vd-box");
	if (_vdRO && el && el !== _vdWatched) { _vdRO.disconnect(); _vdRO.observe(el); _vdWatched = el; }
	vdScheduleReport();
	};
});
if (typeof ResizeObserver === "function") _vdRO = new ResizeObserver(() => vdScheduleReport());
for (const t of ["resize"]) window.addEventListener && window.addEventListener(t, vdScheduleReport);
if (typeof document !== "undefined" && document.addEventListener) {
	document.addEventListener("scroll", vdScheduleReport, true);                    // the content area scrolls
	for (const t of ["click", "keyup", "contextmenu", "focusin"]) document.addEventListener(t, () => setTimeout(vdScheduleReport, 30));
}
// modals / menus open and close from many places; also keeps the chat beside an mpv-window stream in place
setInterval(() => { if (vdSession() || (S.route.name === "video" && vdPageSession())) vdScheduleReport(); }, 400);
{
	// modal / context menu changes report at once, not on the next tick
	const _rm = renderModal; renderModal = function (...a) { const r = _rm.apply(this, a); vdScheduleReport(); return r; };
	const _sm = showContextMenu; showContextMenu = function (...a) { const r = _sm.apply(this, a); vdScheduleReport(); return r; };
	const _hm = hideContextMenu; hideContextMenu = function (...a) { const r = _hm.apply(this, a); vdScheduleReport(); return r; };
}

/* ---------------------------------------------------------------- opening the page + session events */
function vdOpenFor(sess) {
	if (!sess || !sess.embed || S.video.seen[sess.id] || ["error", "ended"].includes(sess.state)) return;
	S.video.seen[sess.id] = true;
	S.video.sid = sess.id;
	if (S.modalSession === sess.id) closeModal();             // the streaming dialog would sit over the native video
	go("video", { sid: sess.id });
}
{
	const _launch = launch;
	launch = async function (...a) {
		await _launch.apply(this, a);
		Object.values(S.sessions).forEach(vdOpenFor);
	};
}
onEvt(["session", "open-session"], (data, name) => {
	if (!data) return;
	if (data.patch) return;
	if (data.removed) {
		const w = S.video.switching;
		if (w && (w.from === data.id || w.to === data.id)) { S.video.switching = null; if (S.route.name === "video") vdRedraw(); }   // a switch that can't finish
		if (S.video.sid === data.id) {
			S.video.lastSid = data.id; S.video.sid = null; S.video.fs = false; _vdLast = "";
			if (S.route.name === "video") vdRedraw(); else vdScheduleReport();
		}
		return;
	}
	if (name === "open-session" && data.embed) { vdOpenFor(data); return; }
	if (data.embed) {
		const first = !S.video.seen[data.id];
		vdOpenFor(data);
		if (!first && S.route.name === "video" && S.video.sid === data.id) vdRedraw();       // state changed (error / ended)
	} else if (S.route.name === "video" && S.video.sid === data.id) {
		vdRedraw();                                     // the mpv window's session (popped out): playing / closed
	}
	vdTellTheater(data);
});
// the overlay inside the video (app/mpv/oshi-osc) asked for something: fullscreen on/off (already done by the app),
// theater layout, mini player, next video. Pure state changes + one redraw; returns what it did (tests).
onEvt("player-action", d => { vdPlayerAction(d); });
function vdPlayerAction(d) {
	const V = S.video;
	if (!d) return "";
	// a switch that ended while the page shows something else: forget it (else the buttons would wait for it forever)
	if (d.sid && V.sid && d.sid !== V.sid) {
		if (["reopened", "reopen-failed"].includes(d.action) && V.switching && V.switching.from === d.sid) V.switching = null;
		return "";
	}
	if (d.action === "theater") { vdSetTheater(!V.theater); return "theater"; }
	if (d.action === "mini") { if (S.route.name === "video") vdGoBackFromPage(); return "mini"; }
	if (d.action === "reopening") {                     // the switch started: the new player loads beside the old one
		V.switching = { from: d.sid, to: d.to, embed: !!d.embed };
		if (d.to) V.seen[d.to] = true;                  // it's this page's stream: no 2nd page for it
		vdRedraw();
		return "reopening";
	}
	if (d.action === "reopened") { V.switching = null; vdAdopt(d.sid, d.session); return "reopened"; }
	if (d.action === "reopen-failed") {                 // the old player plays on
		V.switching = null;
		toast("Couldn't switch the player: " + (d.message || "it didn't start"));
		vdRedraw();
		return "reopen-failed";
	}
	if (d.action === "fullscreen") { V.fs = !!d.on; _vdLast = ""; vdScheduleReport(); return "fullscreen"; }
	if (d.action === "open") {                           // the right-click menu's "Open on YouTube"
		const sess = S.sessions[d.sid || V.sid], url = sess && sess.stream && sess.stream.url;
		if (url) api().open_url(url);
		return "open";
	}
	return d.action === "next" ? "next" : "";          // next: nothing to play next yet
}
function vdSetTheater(on) {
	const V = S.video;
	V.theater = !!on;
	try { localStorage.setItem("vd-theater", V.theater ? "1" : "0"); } catch (e) { /* private mode: not remembered */ }
	vcall("video_theater", V.theater);
	vdRedraw();
}
// a new embedded session starts with the wide layout off: tell the app (-> the overlay's button) when the page wants it on
function vdTellTheater(sess) {
	const V = S.video;
	if (sess && sess.embed && V.theater && V.theaterFor !== sess.id) { V.theaterFor = sess.id; vcall("video_theater", true); }
}

/* ---------------------------------------------------------------- actions */
// a session re-opened as another one (pop out to the mpv window / play here again): the page shows the new one.
// Idempotent - both the button's answer and the "reopened" event call it.
function vdAdopt(oldSid, sess) {
	const V = S.video;
	if (!sess || !sess.id) return false;
	if (V.switching && V.switching.to === sess.id) V.switching = null;
	S.sessions[sess.id] = sess;
	V.seen[sess.id] = true;                             // already on its page: vdOpenFor mustn't navigate again
	if (V.sid !== oldSid && V.lastSid !== oldSid && V.sid !== sess.id) return false;      // the page moved on meanwhile
	V.sid = sess.id; V.stream = sess.stream || V.stream; _vdLast = "";
	if (S.route.name === "video") { S.route.params = Object.assign({}, S.route.params, { sid: sess.id }); vdRedraw(); }
	vdScheduleReport();
	return true;
}
function vdGoBackFromPage() {
	const prev = [...S.back].reverse().find(r => r.name !== "video");
	if (prev) go(prev.name, prev.params || {}); else go("myday");
}
Object.assign(ACTIONS, {
	"vd-seek": el => {
		const s = vdSession();
		if (!s) return;
		let t = Math.max(0, +el.dataset.t || 0);
		if (s.duration > 1 && t >= s.duration) { toast("That time is past the end of this video"); return; }
		s.pos = t; vcall("player_seek", s.id, t);
	},
	"vd-tab": el => { S.video.tab = el.dataset.tab; render(false); },
	"choose-quality": vdAlsoRedraw(ACTIONS["choose-quality"]),      // the quality pick in the video box (vdQualityPick)
	"choose-default": vdAlsoRedraw(ACTIONS["choose-default"]),
	"vd-desc": () => { S.video.descOpen = !S.video.descOpen; render(false); },
	"vd-popout": async () => {                          // 2.10.1: the normal mpv window (the page follows via vdAdopt)
		const old = S.video.sid;
		if (!old || S.video.switching) return;          // a double click: the first switch is on its way
		const r = await vcall("video_popout", old);
		// on its way: the page follows the "reopened" event once the mpv window plays (the video here plays until then)
		if ((!r || r.ok === false) && S.video.sid === old && !S.video.switching) toast((r && r.message) || "Couldn't open the mpv window");
	},
	"vd-popin": async el => {
		const old = el.dataset.session || S.video.sid;
		if (S.video.switching) return;
		const s = S.sessions[old];
		if (s && !vdAlive(s)) { await vdPlayHere(s.stream || S.video.stream); return; }       // the window was closed: start it here
		const r = await vcall("video_popin", old);
		if ((!r || r.ok === false) && !S.video.switching) toast((r && r.message) || "Couldn't play it here");
	},
	"vd-share": () => { const { st } = vdStreamFor(S.route.params || {}); const u = st.url || (st.video_id ? "https://www.youtube.com/watch?v=" + st.video_id : ""); if (u) { api().copy(u); toast("Link copied"); } },
	"vd-chat": () => { const { st } = vdStreamFor(S.route.params || {}); vcall("open_chat", st); },
	"vd-yt": () => { const { st } = vdStreamFor(S.route.params || {}); const u = st.url || (st.video_id ? "https://www.youtube.com/watch?v=" + st.video_id : ""); if (u) vcall("open_url", u); },
	"vd-like": async () => {
		const V = S.video;
		if (!V.acct || !V.acct.signed_in) { go("settings", { tab: "accounts" }); return; }
		const was = V.rating, next = was === "like" ? "none" : "like", info = V.info || {};
		V.rating = next === "like" ? "like" : ""; V.likeBusy = true;
		if (info.likes != null) info.likes = Math.max(0, Number(info.likes) + (next === "like" ? 1 : -1));
		render(false);
		const r = await vcall("yt_rate", V.vid, next);
		V.likeBusy = false;
		if (r.ok === false) {
			V.rating = was;
			if (info.likes != null) info.likes = Math.max(0, Number(info.likes) + (next === "like" ? -1 : 1));
			toast(r.message || "Couldn't change your like");
		}
		vdRedraw();
	},
	"vd-order": el => { const V = S.video, c = V.cm; if (!c || c.order === el.dataset.order) return; V.cm = { order: el.dataset.order, items: [], next: null, loading: false, err: "", done: false }; vdLoadComments(false); },
	"vd-cm-more": () => vdLoadComments(false),
	"vd-replies": el => {
		const V = S.video, id = el.dataset.id, r = V.rep[id] = V.rep[id] || { open: false, items: [], next: null, loading: false, err: "", done: false };
		r.open = !r.open;
		if (r.open && !r.done) ACTIONS["vd-replies-more"](el); else render(false);
	},
	"vd-replies-more": async el => {
		const V = S.video, id = el.dataset.id, r = V.rep[id] = V.rep[id] || { open: true, items: [], next: null, loading: false, err: "", done: false };
		if (r.loading) return;
		r.loading = true; render(false);
		const res = await vcall("yt_replies", id, r.next || null);
		r.loading = false; r.done = true;
		if (res.ok === false) r.err = res.message || "Couldn't load the replies"; else { r.err = ""; r.items = r.items.concat(res.items || []); r.next = res.next || null; }
		vdRedraw();
	},
	"vd-reply-open": el => { const V = S.video; V.reply = V.reply === el.dataset.id ? null : el.dataset.id; render(false); },
	"vd-post": async () => {
		const V = S.video, text = (V.draft.new || "").trim();
		if (!text || V.posting) return;
		V.posting = true; render(false);
		const r = await vcall("yt_comment", V.vid, text);
		V.posting = false;
		if (r.ok === false) toast(r.message || "Couldn't post the comment");
		else { V.draft.new = ""; const it = r.item || r.comment; if (it && V.cm) V.cm.items.unshift(it); else vdLoadComments(true); toast("Comment posted"); }
		vdRedraw();
	},
	"vd-reply-send": async el => {
		const V = S.video, id = el.dataset.id, text = (V.draft["r:" + id] || "").trim();
		if (!text || V.posting) return;
		V.posting = true; render(false);
		const r = await vcall("yt_reply", id, text);
		V.posting = false;
		if (r.ok === false) toast(r.message || "Couldn't post the reply");
		else {
			V.draft["r:" + id] = ""; V.reply = null;
			const rep = V.rep[id] = V.rep[id] || { open: true, items: [], next: null, loading: false, err: "", done: false };
			const it = r.item || r.comment;
			rep.open = true;
			if (it && rep.done) rep.items.push(it); else { rep.done = false; rep.items = []; rep.next = null; ACTIONS["vd-replies-more"](el); }
			toast("Reply posted");
		}
		vdRedraw();
	},
	"vd-mini": () => vdGoBackFromPage(),
	"vd-return": el => { const sid = el.dataset.session || S.video.sid; go("video", sid ? { sid } : {}); },
	"vd-close": async () => { const id = S.video.sid; S.video.fs = false; await vcall("video_close"); if (id) { delete S.sessions[id]; } S.video.sid = null; _vdLast = ""; updateChrome(); if (S.route.name === "video") vdRedraw(); else vdScheduleReport(); },
	"vd-retry": async el => { await vdRestart(el, false); },           // after an error: where it was (Replay = from the start)
	// the fallback when the in-app player can't be used: the old separate mpv window
	"vd-window": async () => { const { st } = vdStreamFor(S.route.params || {}); if (st && (st.key || st.video_id)) { await vcall("video_close"); await vdPlayInWindow(st, S.video.quality); } },
	"vd-replay": async el => { await vdRestart(el, true); },
	"vd-reopen": async () => { const { st } = vdStreamFor(S.route.params || {}); await vdPlayHere(st); },       // the quality it had: not asked again
});
// Try again (where it was) / Replay (from the start): the same quality, not asked again (StreamManager.restart)
// the stream in the normal mpv window, with this page beside it (the chat, the description; "Play here instead"):
// the Live tab's right-click "Launch in mpv window" and the error box's "Play in a separate window"
async function vdPlayInWindow(st, quality) {
	if (!st) return null;
	const inApp = Object.values(S.sessions).find(x => x.embed && vdAlive(x) && x.stream && x.stream.key === st.key);
	if (inApp) {                                        // already playing in the app: pop that one out (no 2nd player)
		S.video.sid = inApp.id;
		if (S.route.name !== "video") go("video", { sid: inApp.id });
		const r = await vcall("video_popout", inApp.id);
		return r && r.ok !== false ? r : null;
	}
	const s = await vcall("launch", st, quality || null, null, false);
	if (!s || !s.id) return null;                       // opened in the browser (setting) / nothing
	const V = S.video;
	S.sessions[s.id] = s; V.seen[s.id] = true; V.sid = s.id; V.stream = s.stream || st; V.quality = s.quality || V.quality;
	if (typeof updateChrome === "function") updateChrome();
	if (S.route.name === "video") { S.route.params = Object.assign({}, S.route.params, { sid: s.id }); vdRedraw(); } else go("video", { sid: s.id });
	return s;
}
// "Play here" after the mpv window was closed: start the stream in the app again (same quality, not asked again)
async function vdPlayHere(st) {
	if (!st) return;
	const s = await vcall("video_open", st, S.video.quality || null, null);
	if (s && s.id) { S.sessions[s.id] = s; S.video.seen[s.id] = true; S.video.sid = s.id; S.route.params = Object.assign({}, S.route.params, { sid: s.id }); }
	else toast((s && s.message) || "This one can't play in the app - try 'Open on YouTube'.");
	vdRedraw();
}
async function vdRestart(el, fromStart) {
	const id = el.dataset.session || S.video.sid;
	const s = await vcall("restart_stream", id, !!fromStart);
	delete S.sessions[id];
	if (s && s.id) { S.sessions[s.id] = s; S.video.seen[s.id] = true; S.video.sid = s.id; S.route.params = Object.assign({}, S.route.params, { sid: s.id }); }
	vdRedraw();
}
function vdLeaveFullscreen() { if (!S.video.fs) return false; S.video.fs = false; _vdLast = ""; vcall("video_fullscreen", false); vdScheduleReport(); return true; }
if (typeof document !== "undefined" && document.addEventListener) {
	document.addEventListener("keydown", e => { if (e.key === "Escape") vdLeaveFullscreen(); });
	document.addEventListener("input", e => {
		const k = e.target && e.target.dataset && e.target.dataset.vdDraft;
		if (k) S.video.draft[k] = e.target.value;
	});
	document.addEventListener("keydown", e => {
		const k = e.target && e.target.dataset && e.target.dataset.vdDraft;
		if (k && e.key === "Enter" && !e.isComposing) {
			e.preventDefault();
			if (k === "new") ACTIONS["vd-post"](); else ACTIONS["vd-reply-send"]({ dataset: { id: k.slice(2) } });
		} else if ((e.key === "Enter" || e.key === " ") && e.target && e.target.matches && e.target.matches("[data-action^=vd-][tabindex], .vd-ts, .vd-more")) {
			if (e.target.tagName !== "BUTTON" && e.target.tagName !== "INPUT") { e.preventDefault(); e.target.click(); }
		}
	});
}
// the slim nav's search icon (2.9.0): open the full nav with the search box; it slims again when you leave it empty
document.addEventListener("click", e => {
	const ico = e.target && e.target.closest && e.target.closest(".main-menu .search-ico");
	if (!ico || !document.body.classList.contains("watch-slim") || document.body.classList.contains("slim-search")) return;
	e.preventDefault(); e.stopPropagation();
	document.body.classList.add("slim-search");
	const inp = document.getElementById("search-input");
	if (inp) setTimeout(() => inp.focus(), 0);
}, true);
document.addEventListener("focusout", e => {
	const bar = e.target && e.target.closest && e.target.closest(".main-menu .search-bar");
	if (!bar || !document.body.classList.contains("slim-search")) return;
	setTimeout(() => {          // still in the search bar (its buttons) or its dropdown, or something typed: stay open
		const inp = document.getElementById("search-input"), dd = document.getElementById("search-dropdown"), a = document.activeElement;
		if ((inp && inp.value) || bar.contains(a) || (dd && dd.contains(a))) return;
		document.body.classList.remove("slim-search");
	}, 150);
});
// a click outside the nav closes the opened search (when nothing is typed) - it can't get stuck open
document.addEventListener("mousedown", e => {
	if (!document.body.classList.contains("slim-search") || (e.target.closest && e.target.closest(".main-menu"))) return;
	const inp = document.getElementById("search-input");
	if (!(inp && inp.value)) document.body.classList.remove("slim-search");
}, true);
// Settings > Chat > LiveTL: switched right away, like the watch page's HyperChat | YouTube switch; the chat column reloads
{
	const _toggle = ACTIONS["toggle-setting"];
	ACTIONS["toggle-setting"] = (el, e) => {
		const r = _toggle(el, e);
		if (el && el.dataset && el.dataset.key === "chat_livetl") {
			const on = !!S.draft.chat_livetl;
			Promise.resolve(vcall("set_chat_livetl", on)).then(() => { S.settings.chat_livetl = on; if (S.video) S.video.chat = null; }).catch(() => {});
		}
		return r;
	};
}

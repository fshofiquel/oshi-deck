/* Music (route "music"): the song library from Holodex's marked karaoke streams, playlists, and the music bar at the
 * bottom (docs/plan-music.md, layout A). Backend: api/music.py (music_library / music_play / music_radio / music_cmd /
 * music_enqueue / music_state / playlists / playlist_save / playlist_delete / song_like), events "music" (player
 * state) and "music-library" (library status). Loaded after home.js (uses homeAv). */
"use strict";

S.music = {
	lib: null,                       // {songs, status, holodex}
	st: null,                        // player state {queue, index, song, paused, pos, duration, volume, shuffle, repeat, radio}
	pl: { playlists: [], liked: [] },
	byId: {}, lists: {},             // song id -> song; table id -> the song ids a row click plays
	q: "", talent: "", sort: { col: "date", dir: -1 }, shown: 60,
	queueOpen: false, loading: false, nameFor: null,
};
const MUSIC_SORTS = { name: s => (s.name || "").toLowerCase(), artist: s => (s.artist || "").toLowerCase(), channel: s => (s.channel || "").toLowerCase(),
	date: s => musicTs(s.date), dur: s => musicDur(s) };

/* ------------------------------------------------------------ data */
function musicTs(d) {
	if (typeof d === "number") return d > 1e12 ? d / 1000 : d;
	const t = Date.parse(d || "");
	return isNaN(t) ? 0 : t / 1000;
}
function musicDur(s) { return Math.max(0, (+s.end || 0) - (+s.start || 0)); }
function musicCover(s) { return s.art || (s.video_id ? `https://i.ytimg.com/vi/${encodeURIComponent(s.video_id)}/mqdefault.jpg` : ""); }
function musicSongs() { return (S.music.lib && Array.isArray(S.music.lib.songs)) ? S.music.lib.songs : []; }
function musicDay(ts) { return ts ? new Date(ts * 1000).toLocaleDateString(undefined, { day: "numeric", month: "short", year: "numeric" }) : ""; }
function musicIsLiked(id) { return S.music.pl.liked.includes(id); }
function musicSongOf(x) { return x && typeof x === "object" ? x : (x != null && S.music.byId[x]) || null; }
function musicCurrent() {
	const st = S.music.st;
	if (!st) return null;
	return musicSongOf(st.song) || musicSongOf((st.queue || [])[st.index]);
}
function musicStatus() {
	const s = (S.music.lib && S.music.lib.status) || {};
	return { busy: !!(s.busy || s.loading), done: +(s.channels_done != null ? s.channels_done : s.done) || 0, total: +(s.channels_total != null ? s.channels_total : s.total) || 0 };
}
function musicSetLib(lib) {
	const m = S.music;
	m.lib = lib;
	m.byId = {};
	for (const s of musicSongs()) m.byId[s.id] = s;
}
function musicSetPl(r) {
	if (!r) return;
	S.music.pl = { playlists: Array.isArray(r) ? r : (r.playlists || []), liked: Array.isArray(r) ? S.music.pl.liked : (r.liked || []) };
}
function musicCall(name, ...args) {
	const a = api();
	return typeof a[name] === "function" ? Promise.resolve(a[name](...args)).catch(() => null) : Promise.resolve(null);
}
function musicRedraw() {
	if (S.route.name !== "music") return;
	const body = document.getElementById("ms-body"), q = document.getElementById("music-search");
	if (body && q && document.activeElement === q) { body.innerHTML = musicBody(); bindImages(body); return; }
	render(false);
}
function musicLoad(force) {
	const m = S.music;
	if (m.loading || (!force && (m.lib || Date.now() - (m.failedAt || 0) < 15000))) return;
	m.loading = true;
	Promise.all([musicCall("music_library"), musicCall("playlists"), musicCall("music_state")]).then(([lib, pl, st]) => {
		m.loading = false;
		if (lib && typeof lib === "object") musicSetLib(lib);
		else m.failedAt = Date.now();
		musicSetPl(pl);
		if (st && typeof st === "object") m.st = st;
		musicRedraw();
		updateMusicBar();
	}).catch(() => { m.loading = false; m.failedAt = Date.now(); });
}
function musicReloadPlaylists() { return musicCall("playlists").then(r => { musicSetPl(r); musicRedraw(); }); }
function musicCmd(name, value) {
	return musicCall("music_cmd", name, value === undefined ? null : value).then(r => {
		if (r && typeof r === "object" && ("queue" in r || "paused" in r)) { S.music.st = Object.assign({}, S.music.st, r); updateMusicBar(); }
		return r;
	});
}
function musicPlayFrom(list, i) {
	const ids = S.music.lists[list];
	if (ids && ids.length) musicCall("music_play", ids, Math.max(0, Math.min(ids.length - 1, +i || 0)));
}
function musicEnqueue(ids, next) { musicCall("music_enqueue", ids, !!next).then(() => toast(next ? "Plays next" : "Added to the queue")); }
function musicLike(id, on) {
	const m = S.music, i = m.pl.liked.indexOf(id);
	if (on && i < 0) m.pl.liked = m.pl.liked.concat([id]);
	if (!on && i >= 0) m.pl.liked = m.pl.liked.filter(x => x !== id);
	musicRedraw();
	updateMusicBar();
	musicCall("song_like", id, !!on).then(r => {
		if (Array.isArray(r)) m.pl.liked = r;
		else return musicReloadPlaylists();
		musicRedraw();
		updateMusicBar();
	});
}
function musicOpenStream(s) {
	if (!s || !s.video_id || typeof launch !== "function") return;
	launch({ key: "youtube:" + s.video_id, provider: "youtube", status: "video", video_id: s.video_id, url: "https://www.youtube.com/watch?v=" + s.video_id,
		title: s.stream_title || s.name, channel: s.channel, channel_key: s.channel_key, thumbnail: `https://i.ytimg.com/vi/${s.video_id}/mqdefault.jpg` }, null, s.start || 0);
}
function musicOpenTalent(key) { if (key) go("talent", { key: canonicalKey(key) }); }

/* ------------------------------------------------------------ grouping */
function musicNorm(t) { return String(t || "").toLowerCase().replace(/\s+/g, " ").trim(); }
// one entry per stream: its songs in order, newest streams first
function musicSetlists(songs) {
	const by = new Map();
	for (const s of songs) {
		if (!s.video_id) continue;
		let g = by.get(s.video_id);
		if (!g) by.set(s.video_id, g = { id: s.video_id, title: s.stream_title || "", channel_key: s.channel_key, channel: s.channel, date: musicTs(s.date), songs: [] });
		g.songs.push(s);
		if (!g.title && s.stream_title) g.title = s.stream_title;
	}
	for (const g of by.values()) g.songs.sort((a, b) => (a.start || 0) - (b.start || 0));
	return [...by.values()].sort((a, b) => b.date - a.date);
}
// the songs sung most often (same name + artist across talents / streams); the newest version plays
function musicMostSung(songs, n) {
	const by = new Map();
	for (const s of songs) {
		const k = musicNorm(s.name) + "|" + musicNorm(s.artist);
		const g = by.get(k);
		if (!g) by.set(k, { song: s, n: 1 });
		else { g.n++; if (musicTs(s.date) > musicTs(g.song.date)) g.song = s; }
	}
	return [...by.values()].sort((a, b) => b.n - a.n || musicTs(b.song.date) - musicTs(a.song.date)).slice(0, n);
}
function musicSearch(q, songs) {
	const terms = musicNorm(q).split(" ").filter(Boolean);
	if (!terms.length) return [];
	return songs.filter(s => {
		const hay = musicNorm([s.name, s.artist, s.channel, s.stream_title].join(" "));
		return terms.every(t => hay.includes(t));
	});
}
function musicTalents(songs) {
	const by = new Map();
	for (const s of songs) if (s.channel_key && !by.has(s.channel_key)) by.set(s.channel_key, s.channel || s.channel_key);
	return [...by.entries()].sort((a, b) => a[1].localeCompare(b[1]));
}

/* ------------------------------------------------------------ pieces */
function musicAv(key, name, cls) { return typeof homeAv === "function" ? homeAv(key, name, cls) : `<span class="${cls} fb">${esc((name || "?").charAt(0))}</span>`; }
function musicPic(url, cls, icon) {
	return url ? `<img class="${cls}" src="${esc(url)}" alt="" loading="lazy" referrerpolicy="no-referrer" data-fallback="logo" data-icon="${icon || "fa-music"}">`
		: `<span class="${cls} fb"><i class="fa ${icon || "fa-music"}"></i></span>`;
}
function musicTable(listId, songs, o = {}) {
	const m = S.music, cur = musicCurrent(), curId = cur && cur.id;
	const th = (col, label, cls) => o.sort
		? `<th class="sortable ${cls || ""}" data-action="music-sort" data-col="${col}" tabindex="0" title="Sort by ${esc(label)}">${label}${m.sort.col === col ? ` <i class="fa fa-caret-${m.sort.dir > 0 ? "up" : "down"}"></i>` : ""}</th>`
		: `<th class="${cls || ""}">${label}</th>`;
	const ids = [];
	let rows = "";
	(o.ids || songs.map(s => s.id)).forEach((id, n) => {
		const s = musicSongOf(id);
		if (!s) {                          // left the library (channel unfollowed)
			rows += `<tr class="ms-row gone"><td class="ms-n">${n + 1}</td><td colspan="6">Not available - this song's talent isn't followed any more</td><td></td>${o.remove ? `<td class="ms-x"><button type="button" class="ms-ico" data-action="music-pl-remove" data-i="${n}" title="Remove from this playlist" aria-label="Remove from this playlist"><i class="fa fa-times"></i></button></td>` : ""}</tr>`;
			return;
		}
		const i = ids.push(s.id) - 1, on = s.id === curId, liked = musicIsLiked(s.id);
		rows += `<tr class="ms-row${on ? " on" : ""}" data-action="music-row" data-list="${esc(listId)}" data-i="${i}" data-id="${esc(s.id)}" data-n="${n}" tabindex="0">
			<td class="ms-n">${on ? `<i class="fa fa-volume-up"></i>` : o.counts ? "" : i + 1}</td>
			<td class="sn" title="${esc(s.name)}">${esc(s.name)}</td>
			<td class="ms-m" title="${esc(s.artist)}">${esc(s.artist)}</td>
			<td><span class="who">${musicAv(s.channel_key, s.channel, "ms-av")}<span>${esc(s.channel)}</span></span></td>
			<td class="ms-h" title="${esc(s.stream_title)}">${esc(s.stream_title)}</td>
			<td class="ms-h">${o.counts ? `&times;${o.counts.get(s.id) || 1}` : esc(musicDay(musicTs(s.date)))}</td>
			<td class="ms-h ms-r">${esc(fmtTime(musicDur(s)))}</td>
			<td class="ms-x"><button type="button" class="ms-ico${liked ? " liked" : ""}" data-action="music-like" data-id="${esc(s.id)}" title="${liked ? "Unlike" : "Like"}" aria-label="${liked ? "Unlike" : "Like"}"><i class="fa ${liked ? "fa-heart" : "fa-heart-o"}"></i></button></td>
			${o.remove ? `<td class="ms-x"><button type="button" class="ms-ico" data-action="music-pl-remove" data-i="${n}" title="Remove from this playlist" aria-label="Remove from this playlist"><i class="fa fa-times"></i></button></td>` : ""}
		</tr>`;
	});
	m.lists[listId] = ids;
	return `<table class="ms-tbl"><thead><tr><th class="ms-n">#</th>${th("name", "Song")}${th("artist", "Original artist")}${th("channel", "Sung by")}<th>Stream</th>${th("date", o.counts ? "Sung" : "Date")}${th("dur", `<i class="fa fa-clock-o"></i>`, "ms-r")}<th class="ms-x"></th>${o.remove ? `<th class="ms-x"></th>` : ""}</tr></thead><tbody>${rows}</tbody></table>`;
}
function musicSec(title, sub, link, inner) {
	return `<section class="ms-sec"><div class="ms-sech"><h3>${title}${sub ? ` <small>${sub}</small>` : ""}</h3>${link || ""}</div>${inner}</section>`;
}
function musicStreamCard(g) {
	return `<div class="ms-card" data-action="music-open" data-view="setlist" data-id="${esc(g.id)}" tabindex="0" role="button" title="${esc(g.title)}">
		<div class="ms-pic">${musicPic(`https://i.ytimg.com/vi/${encodeURIComponent(g.id)}/mqdefault.jpg`, "ms-thumb", "fa-music")}<span class="ms-badge">${g.songs.length} song${g.songs.length === 1 ? "" : "s"}</span></div>
		<div class="ms-ct">${esc(g.title)}</div>
		<div class="ms-cs">${musicAv(g.channel_key, g.channel, "ms-av sm")}<span>${esc(g.channel)}${g.date ? " &middot; " + esc(musicDay(g.date)) : ""}</span></div></div>`;
}
function musicPlaylistCard(id, name, ids, icon) {
	const first = ids.map(musicSongOf).find(Boolean);
	return `<div class="ms-pl" data-action="music-open" data-view="playlist" data-id="${esc(id)}" tabindex="0" role="button">
		<span class="ms-plpic">${first ? musicPic(musicCover(first), "ms-plimg") : `<i class="fa ${icon || "fa-music"}"></i>`}</span>
		<div><b>${esc(name)}</b><span>${ids.length} song${ids.length === 1 ? "" : "s"}</span></div></div>`;
}
function musicNote(icon, title, text, extra) {
	return `<div class="ms-note"><i class="fa ${icon}"></i><h3>${title}</h3><p>${text}</p>${extra || ""}</div>`;
}

/* ------------------------------------------------------------ views */
function musicHome(songs) {
	const m = S.music;
	const oshi = Object.keys(S.oshi || {}).sort((a, b) => (S.oshi[b] - S.oshi[a])).slice(0, 4);
	const radio = `<div class="ms-radio hm-box"><div class="ms-stack">${oshi.map(k => musicAv(k, (followOf(k) || {}).name, "ms-av big")).join("") || `<i class="fa fa-star"></i>`}</div>
		<div class="ms-rt"><b><i class="fa fa-star"></i> Oshi radio</b><span>${oshi.length ? "Endless shuffle of your oshi's songs - 3-star oshi come up most" : "Star your oshi on their talent page and they play here"}</span></div>
		<button type="button" class="hm-btn pri" data-action="music-radio"${oshi.length ? "" : " disabled"}><i class="fa fa-play"></i> Play</button></div>`;
	const sets = musicSetlists(songs);
	const shelf = sets.length ? `<div class="ms-shelf">${sets.slice(0, 12).map(musicStreamCard).join("")}</div>` : `<p class="md-quiet">No setlists yet.</p>`;
	const plCards = [musicPlaylistCard("liked", "Liked songs", m.pl.liked, "fa-heart"),
		...m.pl.playlists.map(p => musicPlaylistCard(p.id, p.name, p.songs || [])),
		`<div class="ms-pl new" data-action="music-pl-new" tabindex="0" role="button"><span class="ms-plpic"><i class="fa fa-plus"></i></span><div><b>New playlist</b><span>Name it, then add songs</span></div></div>`];
	const top = musicMostSung(songs, 10), counts = new Map(top.map(t => [t.song.id, t.n]));
	return radio
		+ musicSec("New setlists", "streams with songs marked", "", shelf)
		+ musicSec("Your playlists", "", "", `<div class="ms-shelf pls">${plCards.join("")}</div>`)
		+ musicSec("Most sung", "across your talents", `<a class="ms-all" data-action="music-open" data-view="all" tabindex="0">All songs (${songs.length})</a>`,
			`<div class="hm-box ms-boxt">${musicTable("most", top.map(t => t.song), { counts })}</div>`);
}
function musicAll(songs) {
	const m = S.music, f = MUSIC_SORTS[m.sort.col] || MUSIC_SORTS.date;
	let list = m.talent ? songs.filter(s => s.channel_key === m.talent) : songs.slice();
	list.sort((a, b) => { const x = f(a), y = f(b); return (x < y ? -1 : x > y ? 1 : 0) * m.sort.dir; });
	const total = list.length;
	list = list.slice(0, m.shown);
	const opts = musicTalents(songs).map(([k, n]) => `<option value="${esc(k)}"${k === m.talent ? " selected" : ""}>${esc(n)}</option>`).join("");
	return `<div class="ms-bar"><button type="button" class="btn btn-default icon-and-text small" data-action="music-open" data-view="home"><i class="fa fa-arrow-left"></i>Music</button>
		<h3 class="ms-vt">All songs <small>${total}</small></h3>
		<select class="ms-talent" title="Only this talent"><option value="">All talents</option>${opts}</select></div>
		<div class="hm-box ms-boxt">${musicTable("all", list, { sort: true })}</div>
		${total > list.length ? `<button type="button" class="hm-link more" data-action="music-more">Show more (${total - list.length} left)</button>` : ""}`;
}
function musicSetlistView(id, songs) {
	const g = musicSetlists(songs).find(x => x.id === id);
	if (!g) return `<div class="ms-bar"><button type="button" class="btn btn-default icon-and-text small" data-action="music-open" data-view="home"><i class="fa fa-arrow-left"></i>Music</button></div>${musicNote("fa-question-circle", "Setlist not found", "This stream isn't in the library any more.")}`;
	return `<div class="ms-bar"><button type="button" class="btn btn-default icon-and-text small" data-action="music-open" data-view="home"><i class="fa fa-arrow-left"></i>Music</button></div>
		<div class="ms-hero"><div class="ms-pic big">${musicPic(`https://i.ytimg.com/vi/${encodeURIComponent(g.id)}/mqdefault.jpg`, "ms-thumb", "fa-music")}</div>
		<div class="ms-heroT"><h3>${esc(g.title)}</h3><div class="ms-cs">${musicAv(g.channel_key, g.channel, "ms-av")}<a data-action="music-talent" data-key="${esc(g.channel_key)}" tabindex="0">${esc(g.channel)}</a><span>&middot; ${esc(musicDay(g.date))} &middot; ${g.songs.length} songs</span></div>
		<div class="hm-acts"><button type="button" class="hm-btn pri" data-action="music-play-list" data-list="setlist"><i class="fa fa-play"></i> Play all</button>
		<button type="button" class="hm-btn" data-action="music-stream-open" data-id="${esc(g.id)}"><i class="fa fa-youtube-play"></i> Open the stream</button></div></div></div>
		<div class="hm-box ms-boxt">${musicTable("setlist", g.songs)}</div>`;
}
function musicPlaylistView(id) {
	const m = S.music, liked = id === "liked";
	const pl = liked ? { id, name: "Liked songs", songs: m.pl.liked } : m.pl.playlists.find(p => p.id === id);
	const back = `<div class="ms-bar"><button type="button" class="btn btn-default icon-and-text small" data-action="music-open" data-view="home"><i class="fa fa-arrow-left"></i>Music</button></div>`;
	if (!pl) return back + musicNote("fa-question-circle", "Playlist not found", "It was deleted.");
	const ids = pl.songs || [];
	const body = ids.length ? `<div class="hm-box ms-boxt">${musicTable("playlist", [], { ids, remove: !liked })}</div>`
		: musicNote("fa-music", "Nothing here yet", liked ? "Click the heart on a song to like it." : "Right-click a song &gt; Add to playlist.");
	return back + `<div class="ms-hero"><span class="ms-plpic big"><i class="fa ${liked ? "fa-heart" : "fa-list-ul"}"></i></span>
		<div class="ms-heroT"><h3>${esc(pl.name)}</h3><div class="ms-cs"><span>${ids.length} song${ids.length === 1 ? "" : "s"}</span></div>
		<div class="hm-acts"><button type="button" class="hm-btn pri" data-action="music-play-list" data-list="playlist"${ids.length ? "" : " disabled"}><i class="fa fa-play"></i> Play</button>
		${liked ? "" : `<button type="button" class="hm-btn" data-action="music-pl-rename" data-id="${esc(id)}"><i class="fa fa-pencil"></i> Rename</button>
		<button type="button" class="hm-btn" data-action="music-pl-delete" data-id="${esc(id)}"><i class="fa fa-trash"></i> Delete</button>`}</div></div></div>` + body;
}
function musicResults(songs) {
	const found = musicSearch(S.music.q, songs), shown = found.slice(0, 200);
	if (!found.length) return musicNote("fa-search", "No songs found", `Nothing matches &ldquo;${esc(S.music.q)}&rdquo; - try a talent's name or the original artist.`);
	return `<h3 class="ms-vt">Results <small>${found.length}</small></h3><div class="hm-box ms-boxt">${musicTable("search", shown)}</div>`;
}
function musicBody() {
	const m = S.music, p = S.route.params || {}, lib = m.lib, songs = musicSongs(), stt = musicStatus();
	if (lib && lib.holodex === false) {
		return musicNote("fa-key", "Songs need a Holodex key", `Song lists come from Holodex. Add your free key in Settings &gt; Accounts &amp; keys, and your talents' karaoke songs appear here.`,
			`<button type="button" class="hm-btn pri" data-action="goto" data-route="settings" data-tab="accounts"><i class="fa fa-key"></i> Open Accounts &amp; keys</button>`);
	}
	if (!lib || (stt.busy && !songs.length)) {
		return musicNote("fa-spinner fa-spin", "Collecting songs...", stt.total ? `${stt.done} of ${stt.total} talents` : "Looking through your talents' karaoke streams.");
	}
	if (!songs.length) {
		return musicNote("fa-music", "No songs yet", "Songs appear for followed talents whose karaoke streams have songs marked on Holodex. Follow a few singers and check back.");
	}
	if (m.q.trim()) return musicResults(songs);
	const view = p.view || "home";
	return view === "setlist" ? musicSetlistView(p.id, songs) : view === "playlist" ? musicPlaylistView(p.id) : view === "all" ? musicAll(songs) : musicHome(songs);
}
function renderMusic() {
	const m = S.music, songs = musicSongs(), stt = musicStatus();
	if (!m.lib) musicLoad(false);
	const talents = new Set(songs.map(s => s.channel_key)).size;
	const sub = songs.length ? `${songs.length.toLocaleString()} songs from ${talents} talent${talents === 1 ? "" : "s"}` : "";
	const busy = stt.busy && songs.length ? `<span class="ms-busy"><i class="fa fa-spinner fa-spin"></i> Collecting songs...${stt.total ? ` ${stt.done} of ${stt.total} talents` : ""}</span>` : "";
	return `<header class="hm-head ms-head"><div><h2>Music</h2><div class="hm-date0">${esc(sub)}${busy}</div></div>
		<div class="ms-search"><i class="fa fa-search"></i><input type="search" id="music-search" placeholder="Search songs, artists, talents" value="${esc(m.q)}" spellcheck="false" autocomplete="off"></div></header>
		<div class="ms"><div id="ms-body">${musicBody()}</div>
		<p class="ms-credit">Song data from <a data-action="open-url" data-url="https://holodex.net" tabindex="0">Holodex</a></p></div>`;
}
ROUTES["music"] = renderMusic;

/* ------------------------------------------------------------ playlists */
function musicNameDialog(title, value, okLabel) {
	confirmModal(esc(title), `<div class="input-group"><input type="text" id="music-name" value="${esc(value)}" maxlength="80" spellcheck="false" placeholder="Playlist name"></div>`,
		`<button type="button" class="btn btn-success icon-and-text" data-action="music-name-ok"><i class="fa fa-check"></i>${esc(okLabel)}</button>
		 <button type="button" class="btn btn-default icon-and-text" data-action="modal-dismiss"><i class="fa fa-times"></i>Cancel</button>`);
}
function musicNewPlaylist(ids) { S.music.nameFor = { kind: "new", ids: ids || [] }; musicNameDialog("New playlist", "", "Create"); }
function musicAddToPlaylist(pl, ids) {
	const songs = (pl.songs || []).concat(ids.filter(id => !(pl.songs || []).includes(id)));
	musicCall("playlist_save", Object.assign({}, pl, { songs })).then(() => { toast(`Added to ${pl.name}`); musicReloadPlaylists(); });
}
function musicPlaylistMenu(ids, x, y) {
	showContextMenu(x, y, [{ icon: "fa-plus", label: "New playlist...", run: () => musicNewPlaylist(ids) }, ...(S.music.pl.playlists.length ? ["-"] : []),
		...S.music.pl.playlists.map(p => ({ icon: "fa-list-ul", label: p.name, run: () => musicAddToPlaylist(p, ids) }))]);
}
function musicSongMenu(s, listId, i, x, y) {
	const liked = musicIsLiked(s.id), inPl = listId === "playlist" && S.route.params.id !== "liked";
	return [
		{ icon: "fa-play", label: "Play", run: () => musicPlayFrom(listId, i) },
		{ icon: "fa-step-forward", label: "Play next", run: () => musicEnqueue([s.id], true) },
		{ icon: "fa-list-ul", label: "Add to queue", run: () => musicEnqueue([s.id], false) },
		{ icon: "fa-plus", label: "Add to playlist...", run: () => musicPlaylistMenu([s.id], x, y) },
		{ icon: liked ? "fa-heart" : "fa-heart-o", label: liked ? "Unlike" : "Like", run: () => musicLike(s.id, !liked) },
		...(inPl ? [{ icon: "fa-times", label: "Remove from this playlist", run: () => musicPlRemove(+S.music.lastN) }] : []),
		"-",
		{ icon: "fa-youtube-play", label: "Open the stream at this song", run: () => musicOpenStream(s) },
		{ icon: "fa-user", label: "Open talent page", run: () => musicOpenTalent(s.channel_key) },
	];
}
function musicPlRemove(n) {
	const pl = S.music.pl.playlists.find(p => p.id === S.route.params.id);
	if (!pl || !(n >= 0)) return;
	musicCall("playlist_save", Object.assign({}, pl, { songs: (pl.songs || []).filter((_, k) => k !== n) })).then(musicReloadPlaylists);
}
document.addEventListener("contextmenu", e => {
	const row = e.target.closest && e.target.closest(".ms-row[data-id]");
	const s = row && S.music.byId[row.dataset.id];
	if (!s) return;
	S.music.lastN = row.dataset.n;
	showContextMenu(e.clientX, e.clientY, musicSongMenu(s, row.dataset.list, +row.dataset.i, e.clientX, e.clientY));
});

/* ------------------------------------------------------------ actions */
Object.assign(ACTIONS, {
	"music-open": el => { S.music.q = ""; S.music.talent = ""; S.music.shown = 60; go("music", { view: el.dataset.view || "home", id: el.dataset.id || "" }); },
	"music-row": el => musicPlayFrom(el.dataset.list, el.dataset.i),
	"music-play-list": el => { const ids = S.music.lists[el.dataset.list]; if (ids && ids.length) musicCall("music_play", ids, 0); },
	"music-radio": () => musicCall("music_radio"),
	"music-like": el => { const id = el.dataset.id || (musicCurrent() || {}).id; if (id) musicLike(id, !musicIsLiked(id)); },
	"music-talent": el => musicOpenTalent(el.dataset.key),
	"music-stream-open": el => { const s = musicSongs().find(x => x.video_id === el.dataset.id); if (s) musicOpenStream(Object.assign({}, s, { start: 0 })); },
	"music-sort": el => {
		const m = S.music, col = el.dataset.col;
		m.sort = m.sort.col === col ? { col, dir: -m.sort.dir } : { col, dir: col === "date" || col === "dur" ? -1 : 1 };
		render(false);
	},
	"music-more": () => { S.music.shown += 100; render(false); },
	"music-pl-new": () => musicNewPlaylist([]),
	"music-pl-rename": el => { const pl = S.music.pl.playlists.find(p => p.id === el.dataset.id); if (pl) { S.music.nameFor = { kind: "rename", id: pl.id }; musicNameDialog("Rename playlist", pl.name, "Rename"); } },
	"music-pl-delete": el => {
		const pl = S.music.pl.playlists.find(p => p.id === el.dataset.id);
		if (!pl) return;
		S.music.nameFor = { kind: "delete", id: pl.id };
		confirmModal("Delete playlist?", `<p>&ldquo;${esc(pl.name)}&rdquo; is deleted. The songs stay in the library.</p>`,
			`<button type="button" class="btn btn-danger icon-and-text" data-action="music-pl-delete-go"><i class="fa fa-trash"></i>Delete</button>
			 <button type="button" class="btn btn-default icon-and-text" data-action="modal-dismiss"><i class="fa fa-times"></i>Cancel</button>`);
	},
	"music-pl-delete-go": () => {
		const f = S.music.nameFor;
		closeModal();
		if (f && f.kind === "delete") musicCall("playlist_delete", f.id).then(() => { musicReloadPlaylists(); go("music", { view: "home" }); });
	},
	"music-pl-remove": el => musicPlRemove(+el.dataset.i),
	"music-name-ok": () => {
		const f = S.music.nameFor, input = document.getElementById("music-name"), name = input ? String(input.value || "").trim() : "";
		if (!f || !name) return;
		closeModal();
		if (f.kind === "new") musicCall("playlist_save", { name, songs: f.ids || [] }).then(() => { toast(`Created ${name}`); musicReloadPlaylists(); });
		else if (f.kind === "rename") {
			const pl = S.music.pl.playlists.find(p => p.id === f.id);
			if (pl) musicCall("playlist_save", Object.assign({}, pl, { name })).then(musicReloadPlaylists);
		}
	},
	// the music bar
	"music-pause": () => musicCmd("pause", !musicStopped(S.music.st)),
	"music-q-jump": el => musicCmd("jump", +el.dataset.i),
	"music-next": () => musicCmd("next"),
	"music-prev": () => musicCmd("prev"),
	"music-shuffle": () => musicCmd("shuffle", !(S.music.st && S.music.st.shuffle)),
	"music-repeat": () => { const r = (S.music.st && S.music.st.repeat) || "off"; musicCmd("repeat", r === "off" ? "all" : r === "all" ? "one" : "off"); },
	"music-queue-toggle": () => { S.music.queueOpen = !S.music.queueOpen; updateMusicBar(); },
	"music-q-remove": el => musicCmd("remove", +el.dataset.i),
	"music-q-clear": () => musicCmd("clear"),
	"music-stop": () => { S.music.queueOpen = false; musicCmd("stop"); },
});
document.addEventListener("keydown", e => {
	if (e.key === "Enter" && e.target.id === "music-name") { e.preventDefault(); ACTIONS["music-name-ok"](); }
});
// typing in the page's search box swaps the body in place (the input keeps focus)
document.addEventListener("input", e => {
	if (e.target.id === "music-search") {
		S.music.q = e.target.value;
		const body = document.getElementById("ms-body");
		if (body) { body.innerHTML = musicBody(); bindImages(body); }
	} else if (e.target.matches && e.target.matches(".mb-seek")) {
		const t = e.target.parentNode.querySelector(".mb-time");
		if (t) t.textContent = fmtTime(Number(e.target.value));
		e.target.style.setProperty("--mb-fill", (e.target.max > 0 ? 100 * e.target.value / e.target.max : 0) + "%");
	} else if (e.target.matches && e.target.matches(".mb-volume")) {
		musicVolume(Number(e.target.value));
	}
});
document.addEventListener("change", e => {
	if (e.target.matches && e.target.matches(".ms-talent")) { S.music.talent = e.target.value; S.music.shown = 60; render(false); }
	else if (e.target.matches && e.target.matches(".mb-seek") && Date.now() - (S._mbSeekAt || 0) > 400) musicSeek(Number(e.target.value));
});
function musicSeek(v) {
	S._mbSeekAt = Date.now();
	S.music.st = Object.assign({}, S.music.st, { pos: v });      // shown at once, not snapped back to the old position
	musicCmd("seek", v);
}
document.addEventListener("pointerdown", e => { if (e.target.matches && e.target.matches(".mb-seek, .mb-volume")) S.mbDrag = e.target.matches(".mb-seek") ? "seek" : "volume"; });
document.addEventListener("pointerup", () => {
	if (!S.mbDrag) return;
	const seek = S.mbDrag === "seek" && document.querySelector("#music-bar .mb-seek");
	S.mbDrag = false;
	if (seek) musicSeek(Number(seek.value));
	updateMusicBar();
});
for (const [t, ev] of [[document, "pointercancel"], [window, "blur"]]) t.addEventListener(ev, () => { if (S.mbDrag) { S.mbDrag = false; updateMusicBar(); } });
document.addEventListener("click", e => {
	const inBar = (e.composedPath ? e.composedPath() : [e.target]).some(n => n && n.id === "music-bar");
	if (S.music.queueOpen && !inBar) { S.music.queueOpen = false; updateMusicBar(); }
});
// volume: shown right away, sent at most ~8x a second while dragging
let _mbVolTimer = 0, _mbVolLast = null;
function musicVolume(v) {
	S.music.st = Object.assign({}, S.music.st, { volume: v });
	_mbVolLast = v;
	if (!_mbVolTimer) _mbVolTimer = setTimeout(() => { _mbVolTimer = 0; if (_mbVolLast != null) musicCmd("volume", _mbVolLast); }, 120);
}

/* ------------------------------------------------------------ events */
onEvt("music", d => {
	const m = S.music, was = (musicCurrent() || {}).id;
	if (d && typeof d === "object") {
		const keepVol = (_mbVolTimer || S.mbDrag === "volume") && m.st ? m.st.volume : undefined;
		m.st = Object.assign({}, m.st, d);
		if (keepVol !== undefined) m.st.volume = keepVol;
	}
	updateMusicBar();
	if ((musicCurrent() || {}).id !== was) musicRedraw();     // the playing row moved
});
let _musicLibAt = 0;
onEvt("music-library", d => {
	const m = S.music;
	if (d && Array.isArray(d.songs)) musicSetLib(d);
	else if (d) m.lib = Object.assign({ songs: [], holodex: true }, m.lib, { status: d });
	// songs arrive while it collects: fetch the library again, at most every 4 s and once at the end
	const busy = musicStatus().busy;
	if (!(d && Array.isArray(d.songs)) && (!busy || Date.now() - _musicLibAt > 4000)) { _musicLibAt = Date.now(); musicCall("music_library").then(lib => { if (lib && typeof lib === "object") { musicSetLib(lib); m._libSig = ""; musicRedraw(); } }); }
	const sig = musicStatus().busy + "/" + musicStatus().done + "/" + ((m.lib && m.lib.songs) || []).length;
	if (sig !== m._libSig) { m._libSig = sig; musicRedraw(); }
});
addHook("boot", r => { musicCall("music_state").then(st => { if (st && typeof st === "object") { S.music.st = st; updateMusicBar(); } }); return r; });
addHook("chrome", r => { updateMusicBar(); return r; });

/* ------------------------------------------------------------ the music bar */
// paused, or the queue ran out / nothing loaded: the big button shows Play (and Play restarts from the current song)
function musicStopped(st) { return !!st && (st.paused || ["ended", "idle", "error"].includes(st.state)); }
function musicQueueHtml(st) {
	const q = st.queue || [];
	const items = q.map((x, i) => {
		const s = musicSongOf(x);
		return `<li class="${i === st.index ? "on" : ""}">${s ? musicPic(musicCover(s), "mb-qimg") : `<span class="mb-qimg fb"></span>`}
			<div data-action="music-q-jump" data-i="${i}" tabindex="0" title="Play now" style="cursor:pointer"><b>${esc(s ? s.name : "Not available")}</b><span>${esc(s ? s.channel : "")}</span></div>
			<button type="button" class="ms-ico" data-action="music-q-remove" data-i="${i}" title="Remove from the queue" aria-label="Remove from the queue"><i class="fa fa-times"></i></button></li>`;
	}).join("");
	return `<div class="mb-queue"><div class="mb-qh"><b>Up next</b><span>${q.length} song${q.length === 1 ? "" : "s"}</span>
		<button type="button" class="btn btn-default small" data-action="music-q-clear"><i class="fa fa-trash"></i> Clear</button>
		<button type="button" class="btn btn-danger small" data-action="music-stop" title="Stop the music and close the bar"><i class="fa fa-stop"></i> Stop</button></div>
		<ul>${items || `<li class="empty">Nothing queued</li>`}</ul></div>`;
}
// live = false draws the position as 0 (updateMusicBar moves it without rebuilding the bar)
function musicBarHtml(live = true) {
	const st = S.music.st || {}, s = musicCurrent();
	if (!s) return "";
	const dur = Math.max(1, Math.round(st.duration || musicDur(s) || 1));
	const pos = live ? Math.min(dur, Math.max(0, Math.round(st.pos || 0))) : 0;
	const liked = musicIsLiked(s.id), rep = st.repeat || "off";
	const vol = st.volume == null ? 100 : st.volume;
	const btn = (action, icon, title, on) => `<button type="button" class="mb-btn${on ? " on" : ""}" data-action="${action}" title="${title}" aria-label="${title}"><i class="fa ${icon}"></i></button>`;
	return `<div class="mb-wrap">${S.music.queueOpen ? musicQueueHtml(st) : ""}<div class="mb">
		<div class="mb-l">${musicPic(musicCover(s), "mb-cover")}
			<div class="mb-t"><b title="${esc(s.name)}">${esc(s.name)}</b><span title="${esc(s.stream_title)}">${esc(s.channel)}${s.stream_title ? " &middot; from " + esc(s.stream_title) : ""}</span></div>
			<button type="button" class="mb-btn heart${liked ? " on" : ""}" data-action="music-like" data-id="${esc(s.id)}" title="${liked ? "Unlike" : "Like"}" aria-label="${liked ? "Unlike" : "Like"}"><i class="fa ${liked ? "fa-heart" : "fa-heart-o"}"></i></button></div>
		<div class="mb-c"><div class="mb-ctl">${btn("music-shuffle", "fa-random", "Shuffle", st.shuffle)}${btn("music-prev", "fa-step-backward", "Previous")}
			<button type="button" class="mb-play" data-action="music-pause" title="${musicStopped(st) ? "Play" : "Pause"}" aria-label="${musicStopped(st) ? "Play" : "Pause"}"><i class="fa ${musicStopped(st) ? "fa-play" : "fa-pause"}"></i></button>
			${btn("music-next", "fa-step-forward", "Next")}${btn("music-repeat", rep === "one" ? "fa-repeat mb-one" : "fa-repeat", rep === "one" ? "Repeat: this song" : rep === "all" ? "Repeat: all" : "Repeat: off", rep !== "off")}</div>
			<div class="mb-prog"><span class="mb-time">${esc(fmtTime(pos))}</span><input type="range" class="mb-seek" min="0" max="${dur}" step="1" value="${pos}" style="--mb-fill:${(100 * pos / dur).toFixed(1)}%" aria-label="Position"><span class="mb-dur">${esc(fmtTime(dur))}</span></div></div>
		<div class="mb-r"><button type="button" class="mb-chip${st.radio ? " on" : ""}" data-action="music-radio" title="Endless shuffle of your oshi's songs"><i class="fa fa-star"></i> Oshi radio</button>
			${btn("music-queue-toggle", "fa-list-ul", "Up next", S.music.queueOpen)}
			<i class="fa ${vol > 0 ? "fa-volume-up" : "fa-volume-off"} mb-vi"></i><input type="range" class="mb-volume" min="0" max="100" step="5" value="${vol}" title="Volume" aria-label="Volume"></div>
	</div></div>`;
}
function updateMusicBar() {
	const box = typeof document !== "undefined" && document.getElementById("music-bar");
	if (!box) return;
	const html = musicBarHtml(false);
	box.classList.toggle("hidden", !html);
	document.body.classList.toggle("mb-on", !!html);
	if (!html) { if (box._html) { box.innerHTML = ""; box._html = ""; } return; }
	if (box._html !== html && !S.mbDrag) {
		const had = box.contains(document.activeElement) && document.activeElement.dataset ? document.activeElement.dataset.action : "";
		box.innerHTML = html; box._html = html;
		bindImages(box);
		const again = had && box.querySelector('[data-action="' + had + '"]');
		if (again) again.focus();
	}
	const st = S.music.st || {}, seek = box.querySelector(".mb-seek"), time = box.querySelector(".mb-time"), vol = box.querySelector(".mb-volume");
	if (seek && !S.mbDrag) {
		const pos = Math.min(+seek.max || 0, Math.max(0, Math.round(st.pos || 0)));
		seek.value = pos;
		if (time) time.textContent = fmtTime(pos);
		seek.style.setProperty("--mb-fill", (seek.max > 0 ? 100 * pos / seek.max : 0) + "%");
	}
	if (vol && !S.mbDrag && st.volume != null) vol.value = st.volume;
}

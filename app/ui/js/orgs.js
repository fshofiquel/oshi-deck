/* Company frames on stream cards: a strip in the company's colours along the top of the thumbnail
 * with its logo on a small label. Uses the Holodex org of the channel (tags.js), so only channels
 * Holodex tracks get one; Independents (and orgs without a logo here) share one simple frame.
 * Logos and their sources: ui/img/orgs/README.md. Setting: Settings > Gui > Company frames. */
"use strict";

// Holodex org name -> logo + strip colours (taken from each logo)
const ORG_STYLES = {
	"Hololive": { logo: "hololive.svg", grad: "#00dcf5, #19beff, #3796f0, #326ed2" },
	"Nijisanji": { logo: "nijisanji.svg", grad: "#db082d, #ef7a03, #009c4e, #4dc1f0, #0365b2" },
	"KAMITSUBAKI": { logo: "kamitsubaki.svg", grad: "#fcfcfc, #fcfcfc", dark: true, square: true },
	".LIVE": { logo: "dotlive.png", grad: "#ffc0cb, #ff0000, #c8b4d8, #add8e6, #00a06b", dark: true },
	"VOMS": { logo: "voms.png", grad: "#5a5a5a, #bdbdbd", square: true },
	"ReAcT": { logo: "react.svg", grad: "#ff3c3c, #ffaa08" },
	"Kizuna Ai Inc.": { logo: "kizunaai.png", grad: "#6a6a6a, #b5b5b5" },
	"FIRST STAGE PRODUCTION": { logo: "fsp.png", grad: "#6ec3f4, #9b72d8, #f06db6, #ffad6b" },
};

S.wiki = {};      // "provider:id" -> {emoji, org, page, logo}: VTuber wiki (core/sources/vtwiki.py)

function channelKeyOf(s) {
	return s.channel_key || (s.channel_id ? `${s.provider}:${s.channel_id}` : null);
}
function orgOf(s, w) {
	// Holodex (YouTube channel - also for a talent's streams on other platforms), then the wiki's
	// affiliation (covers Twitch accounts), then the host's org for guest streams
	const yt = (s.channel_key || "").startsWith("youtube:") || s.provider === "youtube";
	const ch = yt && s.channel_id && S.tags.channels[s.channel_id];
	return (ch && ch.org) || (w && w.org) || s.host_org || null;
}
function avatarOf(s) {
	if (s.avatar) return s.avatar;
	const k = channelKeyOf(s);
	const f = k && S.follows.find(x => `${x.provider}:${x.id}` === k);
	return f && f.avatar;
}
// oshi marks drawn with Twemoji (what Twitter/X shows) instead of Windows' emoji font
S.twemoji = {};
let _twemojiWanted = new Set(), _twemojiTimer = null;
function twemojiName(g) {
	// Twemoji file name: code points in hex; U+FE0F dropped unless it's a joined (ZWJ) sequence
	const s = g.includes("\u200d") ? g : g.replace(/\ufe0f/g, "");
	return [...s].map(c => c.codePointAt(0).toString(16)).join("-");
}
function oshiMarkHtml(emoji) {
	const seg = typeof Intl.Segmenter === "function" ? [...new Intl.Segmenter().segment(emoji)].map(x => x.segment) : [...emoji];
	const parts = seg.filter(g => g.trim()).map(g => {
		const n = twemojiName(g), src = S.twemoji[n];
		if (src) return `<img class="twemoji" src="${src}" alt="${esc(g)}" draggable="false">`;
		if (!(n in S.twemoji)) _twemojiWanted.add(n);
		return `<span class="emoji-fallback">${esc(g)}</span>`;
	});
	if (_twemojiWanted.size && !_twemojiTimer) _twemojiTimer = setTimeout(loadTwemoji, 50);
	return `<span class="oshi-mark" title="Oshi mark ${esc(emoji)}">${parts.join("")}</span>`;
}
async function loadTwemoji() {
	const names = [..._twemojiWanted];
	_twemojiWanted = new Set();
	_twemojiTimer = null;
	names.forEach(n => { S.twemoji[n] = S.twemoji[n] || null; });   // don't ask twice
	const got = await api().twemoji(names);
	Object.assign(S.twemoji, got || {});
	if (Object.keys(got || {}).length) render(false);
}
// platform colours (from each platform's own icon) and icons (ui/img/platforms)
const PROVIDER_GRAD = {
	youtube: "#e62117, #e62117", twitch: "#9146ff, #9146ff", event: "#f0a020, #e8603c",
	twitcasting: "#00a0e0, #00c8b4", niconico: "#3a3a3a, #6a6a6a", bilibili: "#fb7299, #e8506f",
	x: "#14171a, #4a4f55", web: "#4a4a4a, #7a7a7a", kick: "#53fc18, #2fbf00", soop: "#1e6bff, #19c6ff", openrec: "#6a3cf0, #ff4f6b",
	showroom: "#f0a020, #e83f6f, #3fa9f5",
};
const PLATFORM_ICONS = ["twitcasting", "niconico", "bilibili", "x", "kick", "soop", "openrec", "showroom"];

// the talent's group / generation inside the label, between the company logo and the oshi mark:
// its logo (bundled or your own, tags.js groupLogo) or its name; click = show only that group
function groupSegment(s) {
	const g = channelGroup(ytIdOf(s));
	if (!g) return "";
	const logo = groupLogo(g);
	const title = `${g.label}${g.label !== g.value ? " (Holodex: " + g.value + ")" : ""} - click to show only this group`;
	return `<span class="org-group ${logo ? "has-logo" : ""} ${logo && logo.dark ? "dark" : ""}" data-action="tag-filter" data-value="${esc("group:" + g.key)}" title="${esc(title)}">${logo
		? `<img class="group-logo" src="${esc(logo.src)}" alt="${esc(g.label)}">` : `<span class="group-name">${esc(g.label)}</span>`}</span>`;
}
// a stream in a language the talent doesn't usually stream in (core/monitoring/langs.py), e.g. Kyoko's 【EN】 streams
function langPill(s) {
	if (!s.lang_unusual || !LANG_LABELS[s.lang]) return "";
	const p = channelLangs(channelKeyOf(s));
	const usual = p && LANG_NAMES[p.main] ? ` - usually streams in ${LANG_NAMES[p.main]}` : "";
	return `<span class="flag-pill lang" title="${esc(LANG_NAMES[s.lang])} stream${esc(usual)}"><i class="fa fa-language"></i><span class="long">${LANG_LABELS[s.lang]}</span></span>`;
}

// what goes on a card: strip colours + label (logo / profile picture + group + oshi mark)
function orgFrame(s) {
	const w = S.wiki[channelKeyOf(s)] || null;
	const org = orgOf(s, w);
	const mark = groupSegment(s) + (w && w.emoji ? oshiMarkHtml(w.emoji) : "");
	const st = org && ORG_STYLES[org];
	if (st) {                                   // company talent: company logo + oshi mark
		return {
			grad: `linear-gradient(90deg, ${st.grad})`,
			badge: `<span class="org-badge ${st.dark ? "dark" : ""} ${st.square ? "square" : ""}" title="${esc(org)}"><img src="img/orgs/${st.logo}" alt="${esc(org)}">${mark}</span>`,
		};
	}
	const pic = (w && w.logo) || avatarOf(s);
	const picHtml = pic ? `<img class="${w && w.logo ? "own-logo" : "avatar"}" src="${esc(pic)}" alt="" referrerpolicy="no-referrer">` : "";
	if (w || (org && /independent/i.test(org))) {   // VTuber without a company: own logo / picture + oshi mark
		const grad = s.provider !== "youtube" && PROVIDER_GRAD[s.provider] ? PROVIDER_GRAD[s.provider] : "var(--accent), var(--accent)";
		return {
			grad: `linear-gradient(90deg, ${grad})`,
			badge: `<span class="org-badge indie" title="${esc(org && !/independent/i.test(org) ? org : "Independent")}${w ? " - " + esc(w.page) : ""}">${picHtml || `<i class="fa fa-star"></i>`}${org && !/independent/i.test(org) ? `<b>${esc(org)}</b>` : ""}${mark}</span>`,
		};
	}
	if (org) {                                  // a company there's no logo for yet
		return {
			grad: "linear-gradient(90deg, var(--accent), var(--accent))",
			badge: `<span class="org-badge text" title="${esc(org)}"><i class="fa fa-building-o"></i>${esc(org)}${mark}</span>`,
		};
	}
	if (!pic) return null;
	return {                                    // not a VTuber: just their own picture
		grad: `linear-gradient(90deg, ${PROVIDER_GRAD[s.provider] || "var(--accent), var(--accent)"})`,
		badge: `<span class="org-badge plain" title="${esc(s.channel || "")}">${picHtml}${mark}</span>`,
	};
}

// karaoke / big events / unarchived / members-only: computed by the app (core/monitoring/streamflags.py - the
// only copy of the rules) and sent with each stream as "flags"; here only how they look
const BIG_EVENTS = [
	{ id: "graduation", label: "GRADUATION", name: "Graduation", icon: "fa-graduation-cap", color: "#9b59b6" },
	{ id: "debut", label: "DEBUT", name: "Debut", icon: "fa-star", color: "#27ae60" },
	{ id: "3d", label: "3D", name: "3D", icon: "fa-cube", color: "#14b8a6" },
	{ id: "concert", label: "CONCERT", name: "Concert", icon: "fa-music", color: "#7c4dff" },
	{ id: "birthday", label: "BIRTHDAY", name: "Birthday", icon: "fa-birthday-cake", color: "#e6a700" },
	{ id: "anniversary", label: "ANNIVERSARY", name: "Anniversary", icon: "fa-trophy", color: "#ff8f1f" },
	{ id: "milestone", label: "MILESTONE", name: "Milestone", icon: "fa-flag-checkered", color: "#0096e6" },
	{ id: "outfit", label: "NEW OUTFIT", name: "New outfit", icon: "fa-magic", color: "#ff5fa8" },
	{ id: "announce", label: "ANNOUNCEMENT", name: "Announcement", icon: "fa-bullhorn", color: "#5c6bc0" },
	{ id: "endurance", label: "ENDURANCE", name: "Endurance", icon: "fa-hourglass-half", color: "#e67e22" },
];
const KARAOKE_COLOR = "#d6337f";
const NO_FLAGS = { karaoke: false, unarchived: false, members: false, events: [] };
function streamFlags(s) {
	const f = s && s.flags;
	if (!f) return s && s.members_only ? Object.assign({}, NO_FLAGS, { members: true }) : NO_FLAGS;
	return { karaoke: !!f.karaoke, unarchived: !!f.unarchived, members: !!(f.members_only || s.members_only),
		events: (f.events || []).filter(id => BIG_EVENTS.some(e => e.id === id)) };
}
function isBig(fl) { return fl.karaoke || fl.events.length > 0; }
// collabs: who's in each stream (Holodex mentions) and which cards are POVs of the same collab
function collabMembers(s) {
	const m = (s.video_id && S.tags.mentions && S.tags.mentions[s.video_id]) || [];
	return m.filter(x => x[0] !== s.channel_id);
}
const COLLAB_COLORS = ["#ff8c1a", "#1ab0ff", "#b45cff", "#18c48f", "#ff4f9a", "#d4b200"];
let _collabGroups = { at: 0, byKey: {}, members: {} };
function collabGroups() {
	// union of streams that mention each other (or share talents) and start close together
	if (Date.now() - _collabGroups.at < 500) return _collabGroups;
	const list = S.monitor.streams.filter(s => s.provider === "youtube" && s.video_id && ["live", "upcoming"].includes(s.status));
	const parent = {}, find = k => parent[k] === k ? k : (parent[k] = find(parent[k]));
	list.forEach(s => { parent[s.key] = s.key; });
	const people = s => new Set([s.channel_id, ...collabMembers(s).map(x => x[0])]);
	for (let i = 0; i < list.length; i++) {
		const a = list[i], pa = people(a);
		if (pa.size < 2) continue;
		for (let j = i + 1; j < list.length; j++) {
			const b = list[j];
			if (a.status !== b.status) continue;
			const ta = a.started_at || a.scheduled_at || 0, tb = b.started_at || b.scheduled_at || 0;
			if (ta && tb && Math.abs(ta - tb) > 3 * 3600) continue;
			const pb = people(b);
			if (pb.size < 2 || !(pa.has(b.channel_id) || pb.has(a.channel_id))) continue;
			parent[find(a.key)] = find(b.key);
		}
	}
	const groups = {};
	list.forEach(s => { (groups[find(s.key)] = groups[find(s.key)] || []).push(s.key); });
	const byKey = {}, members = {};
	let n = 0;
	Object.values(groups).filter(g => g.length > 1).sort((a, b) => b.length - a.length).forEach(g => {
		n += 1;
		g.forEach(k => { byKey[k] = n; });
		members[n] = g;
	});
	_collabGroups = { at: Date.now(), byKey, members };
	return _collabGroups;
}
function shortName(n) {
	// "Fuma Ch. 夜十神封魔 - UPROAR!! -" -> "Fuma", "白鳥怜奈 / Shiratori Rena" -> "白鳥怜奈"
	const t = String(n || "").split(/\s+\/\s+|／/)[0].replace(/\s*(?:Ch\.|channel\b).*$/i, "").replace(/\s*[【\[(（].*$/, "").replace(/\s+-\s.*$/, "").trim();
	return t || n;
}
// event / announced / likely: small pills for the band
function statusPills(s) {
	let out = "";
	if (s.placeholder === "event") out += `<span class="flag-pill event" title="Event (from Holodex)"><i class="fa fa-calendar-check-o"></i><span class="long">EVENT</span></span>`;
	if (s.placeholder === "scheduled-yt-stream") out += `<span class="flag-pill announced" title="Announced - the stream page doesn't exist yet (click opens the announcement)"><i class="fa fa-bullhorn"></i><span class="long">ANNOUNCED</span></span>`;
	if (s.certainty === "likely") out += `<span class="flag-pill likely" title="Holodex marks this as likely, not confirmed">LIKELY</span>`;
	return out;
}
// the others in a stream: [{name, avatar}] (Holodex mentions, your talents as guests)
function collabPeople(s) {
	const out = [];
	for (const m of collabMembers(s)) {
		const f = S.follows.find(x => x.provider === "youtube" && x.id === m[0]);
		const av = (f && f.avatar) || m[2] || "";
		out.push({ name: (f && f.name) || m[1] || "", avatar: typeof avatarFor === "function" ? avatarFor(f ? `youtube:${m[0]}` : "", av) : av });
	}
	for (const n of s.guests || []) {
		if (out.some(p => p.name === n)) continue;
		const f = S.follows.find(x => x.name === n);
		out.push({ name: n, avatar: (f && f.avatar) || "" });
	}
	return out.filter(p => p.name);
}
// a row of small round avatars (+N), in the collab's colour; names on mouse-over and in the hover card
const STRIP_MAX = 7;
function collabStrip(s) {
	const people = collabPeople(s);
	const g = collabGroups(), num = g.byKey[s.key];
	if (!people.length && !num) return "";
	const color = num ? COLLAB_COLORS[(num - 1) % COLLAB_COLORS.length] : "#5a5a5a";
	const avs = people.slice(0, STRIP_MAX).map(p => p.avatar
		? `<img class="cs-av" src="${esc(p.avatar)}" alt="" title="${esc(p.name)}" referrerpolicy="no-referrer" loading="lazy">`
		: `<span class="cs-av initials" title="${esc(p.name)}">${esc((shortName(p.name) || "?").slice(0, 1))}</span>`).join("");
	const more = people.length > STRIP_MAX ? `<span class="cs-more" title="${esc(people.slice(STRIP_MAX).map(p => p.name).join(", "))}">+${people.length - STRIP_MAX}</span>` : "";
	let pov = "";
	if (num && s.status === "live") {
		const live = (g.members[num] || []).filter(k => { const x = S.monitor.streams.find(y => y.key === k); return x && x.status === "live"; });
		if (live.length > 1) pov = `<button type="button" class="flag-pill btn-pov" data-action="collab-povs" data-group="${num}" title="Watch all ${live.length} POVs together in Multi-stream"><i class="fa fa-object-group"></i>${live.length} POVs</button>`;
	}
	const tip = people.length ? "With " + people.map(p => p.name).join(", ") : "POV of collab " + num;
	return `<div class="collab-strip" style="--collab:${color}" title="${esc(tip + (num ? " - cards with the same colour are POVs of the same collab" : ""))}">
		<i class="fa fa-users"></i>${num ? `<span class="cs-num">${num}</span>` : ""}${avs}${more}${pov}</div>`;
}

// the band's pills: icon-only when they don't fit next to the label, a 2nd line if even that doesn't
// measured in batches (all writes, then all reads) so a long list costs 2-3 layouts, not one per card
function fitBandList(bands) {
	bands = bands.filter(b => b && b.querySelector(".band-pills"));
	bands.forEach(b => b.classList.remove("compact", "wrap"));
	const over = b => b.clientWidth > 0 && b.scrollWidth > b.clientWidth + 1;     // hidden bands: left as they are
	const tight = bands.filter(over);
	tight.forEach(b => b.classList.add("compact"));
	tight.filter(over).forEach(b => b.classList.add("wrap"));
}
function fitBand(band) { fitBandList([band]); }
function fitBands(root) {
	const bands = [...(root || document).querySelectorAll(".stream-item .org-band")];
	fitBandList(bands);
	for (const band of bands) {
		band.querySelectorAll("img").forEach(img => { if (!img.complete) img.addEventListener("load", () => fitBand(band), { once: true }); });
	}
}
const _renderNoFit = render;
render = function (...a) {
	const r = _renderNoFit.apply(this, a);
	fitBands(document.getElementById("content"));
	return r;
};
// also when the content area changes size without a re-render (window, sidebar, card size, fonts)
let _fitTimer = null, _fitWidth = 0;
const _fitLater = () => { clearTimeout(_fitTimer); _fitTimer = setTimeout(() => fitBands(document.getElementById("content")), 120); };
window.addEventListener("resize", _fitLater);
if (typeof ResizeObserver === "function") {
	const ro = new ResizeObserver(entries => {
		const w = Math.round(entries[0].contentRect.width);
		if (w !== _fitWidth) { _fitWidth = w; _fitLater(); }
	});
	const watch = () => { const c = document.getElementById("content"); if (c) ro.observe(c); };
	if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", watch); else watch();
}

function collabPills(s) {
	let out = "";
	if (s.placeholder === "event") out += `<span class="flag-pill event" title="Event (from Holodex)"><i class="fa fa-calendar-check-o"></i><span class="long">EVENT</span></span>`;
	if (s.placeholder === "scheduled-yt-stream") out += `<span class="flag-pill announced" title="Announced - the stream page doesn't exist yet (click opens the announcement)"><i class="fa fa-bullhorn"></i><span class="long">ANNOUNCED</span></span>`;
	if (s.certainty === "likely") out += `<span class="flag-pill likely" title="Holodex marks this as likely, not confirmed">LIKELY</span>`;
	if (s.guests && s.guests.length) {
		out += `<span class="flag-pill guest" title="Your talents in this stream: ${esc(s.guests.join(", "))}"><i class="fa fa-user-plus"></i>WITH ${esc(s.guests.slice(0, 2).map(shortName).join(", "))}${s.guests.length > 2 ? ` +${s.guests.length - 2}` : ""}</span>`;
	}
	const mem = collabMembers(s);
	const g = collabGroups(), num = g.byKey[s.key];
	if (mem.length && !(s.guests && s.guests.length)) {
		const names = mem.map(x => x[1]).filter(Boolean);
		const short = names.map(shortName);
		out += `<span class="flag-pill collab" ${num ? `style="background:${COLLAB_COLORS[(num - 1) % COLLAB_COLORS.length]}"` : ""} title="Collab with: ${esc(names.join(", "))}${num ? ` - cards with the same colour are POVs of this collab` : ""}"><i class="fa fa-users"></i>COLLAB${num ? " " + num : ""} &middot; ${esc(short.slice(0, 2).join(", "))}${short.length > 2 ? ` +${short.length - 2}` : ""}</span>`;
	} else if (num) {
		out += `<span class="flag-pill collab" style="background:${COLLAB_COLORS[(num - 1) % COLLAB_COLORS.length]}" title="POV of collab ${num}"><i class="fa fa-users"></i>COLLAB ${num}</span>`;
	}
	if (num && s.status === "live") {
		const live = (g.members[num] || []).filter(k => { const x = S.monitor.streams.find(y => y.key === k); return x && x.status === "live"; });
		if (live.length > 1) out += `<button type="button" class="flag-pill btn-pov" data-action="collab-povs" data-group="${num}" title="Watch all ${live.length} POVs together in Multi-stream"><i class="fa fa-object-group"></i>${live.length} POVs</button>`;
	}
	return out;
}
ACTIONS["collab-povs"] = el => {
	const g = collabGroups(), keys = (g.members[el.dataset.group] || []).filter(k => { const x = S.monitor.streams.find(y => y.key === k); return x && x.status === "live"; });
	if (keys.length < 2 || typeof openCollabDialog !== "function") return;
	resetCollabSel();
	S.collabSel = { active: false, keys, addTo: null };
	S.collabDlg = null;
	openCollabDialog();
};

function flagPills(fl) {
	return (fl.members ? `<span class="flag-pill members" title="Members only"><span class="long">Members only</span><span class="short">Members</span></span>` : "")
		+ fl.events.map(id => { const e = BIG_EVENTS.find(x => x.id === id); return `<span class="flag-pill big" style="background:${e.color}" title="${esc(e.name)}"><i class="fa ${e.icon}"></i><span class="long">${e.label}</span></span>`; }).join("")
		+ (fl.karaoke ? `<span class="flag-pill karaoke" title="Karaoke / singing stream"><i class="fa fa-microphone"></i><span class="long">KARAOKE</span></span>` : "")
		+ (fl.unarchived ? `<span class="flag-pill unarchived" title="Unarchived: no VOD afterwards"><i class="fa fa-ban"></i><span class="long">UNARCHIVED</span></span>` : "");
}

const _streamItemNoOrg = streamItem;
streamItem = function (s) {
	let html = _streamItemNoOrg(s);
	if (!s || !["youtube", "twitch"].includes(s.provider)) return html;
	const fl = streamFlags(s);
	const f = S.settings.org_frames !== false ? orgFrame(s) : null;
	const pills = langPill(s) + flagPills(fl) + statusPills(s);      // small pills: on the band
	const strip = collabStrip(s);                                       // who's in it: a row below
	if (isBig(fl)) {
		// glow in the colour of the most important event (karaoke last)
		const top = fl.events.length ? BIG_EVENTS.find(e => e.id === fl.events[0]).color : KARAOKE_COLOR;
		html = html.replace('<li class="stream-item', `<li style="--event-color:${top}" class="stream-item big-event ${fl.karaoke ? "karaoke" : ""} ${fl.unarchived ? "unarchived" : ""}`);
	}
	if (!f && !pills && !strip) {
		return PLATFORM_ICONS.includes(s.provider)
			? html.replace(/<i class="fa [^"]* provider"[^>]*><\/i>/, `<img class="provider platform-icon" src="img/platforms/${s.provider}.png" title="${esc(providerName(s.provider))}" alt="">`)
			: html;
	}
	// the band sits between the channel name and the thumbnail, so nothing covers the picture
	// label left, small pills right; fitBands() turns them icon-only when they don't fit next to the
	// label, and lets the band grow a 2nd line only if even that isn't enough - never cut off
	const band = (f || pills ? `<div class="org-band ${f ? "" : "neutral"}" style="--org-grad: ${f ? f.grad : "linear-gradient(90deg, #2c2c2c, #2c2c2c)"}">${f ? f.badge : ""}${pills ? `<div class="band-pills">${pills}</div>` : ""}</div>` : "")
		+ strip;
	html = html.replace(/<\/header>/, m => m + band);          // a function: names with $ stay as they are
	if (PLATFORM_ICONS.includes(s.provider)) {
		html = html.replace(/<i class="fa [^"]* provider"[^>]*><\/i>/, `<img class="provider platform-icon" src="img/platforms/${s.provider}.png" title="${esc(providerName(s.provider))}" alt="">`);
	}
	// members-only is on the band now: no star in the header
	return html.replace(/<i class="fa fa-star members"[^>]*><\/i>/, "");
};

// karaoke first: unarchived karaoke, then karaoke, then the rest (each group keeps its order) - except on
// Upcoming, which stays in start-time order: its big ones get the strip on top instead (bigStrip)
pinStreams = function (list) {
	const noPin = S.route.name === "user.followedUpcoming";
	const rank = s => { if (noPin) return 0; const f = streamFlags(s); return isBig(f) ? (f.unarchived ? 0 : 1) : 2; };
	const ranked = list.map((s, i) => [s, i]).sort((a, b) => rank(a[0]) - rank(b[0]) || a[1] - b[1]).map(x => x[0]);
	// POVs of the same collab next to each other, where the first of them is
	const g = collabGroups(), out = [], done = new Set();
	ranked.forEach(s => {
		if (done.has(s.key)) return;
		const num = g.byKey[s.key];
		const group = num ? ranked.filter(x => g.byKey[x.key] === num) : [s];
		group.forEach(x => { done.add(x.key); out.push(x); });
	});
	return out;
};

// tag filter: "Karaoke" / "Unarchived" entries
const _filteredNoFlags = filtered;
filtered = function (list) {
	const f = S.tagFilter;
	if (!f || !f.startsWith("flag:")) return _filteredNoFlags(list);
	S.tagFilter = "";
	try {
		const base = _filteredNoFlags(list);
		const want = f.slice(5);
		return base.filter(x => {
			if (!x.status) return false;
			const fl = streamFlags(x);
			if (want === "big") return isBig(fl);
			if (want.startsWith("event:")) return fl.events.includes(want.slice(6));
			return fl[want];
		});
	} finally {
		S.tagFilter = f;
	}
};
const _tagFilterControlNoFlags = tagFilterControl;
tagFilterControl = function (source) {
	const fls = source.filter(x => x.status).map(streamFlags);
	const has = { big: fls.some(isBig), karaoke: fls.some(f => f.karaoke), unarchived: fls.some(f => f.unarchived) };
	BIG_EVENTS.forEach(e => { has["event:" + e.id] = fls.some(f => f.events.includes(e.id)); });
	const extra = [["big", "All big events"], ...BIG_EVENTS.map(e => ["event:" + e.id, e.name]), ["karaoke", "Karaoke streams"], ["unarchived", "Unarchived streams"]]
		.filter(([k]) => has[k] || S.tagFilter === "flag:" + k)
		.map(([k, label]) => `<option value="flag:${k}" ${S.tagFilter === "flag:" + k ? "selected" : ""}>${label}</option>`).join("");
	const saved = S.tagFilter;
	if (saved.startsWith("flag:")) S.tagFilter = "";
	let html = _tagFilterControlNoFlags(source);
	S.tagFilter = saved;
	if (!extra) return html;
	if (!html) {
		html = `<select class="tag-select" data-tag-select title="Filter by Holodex tag"><option value="">All tags</option></select><span class="toolbar-gap"></span>`;
	}
	return html.replace(/<option value="">All tags<\/option>/, m => m + extra);
};

// updates from the backend + the wiki lookups in the activity panel
const _evtBeforeOrgs = window.__evt;
window.__evt = (name, data) => {
	if (name === "wiki") {
		S.wiki = data || {};
		if (["user.followedStreams", "user.followedUpcoming"].includes(S.route.name)) render(false);
		return;
	}
	if (name === "wiki-activity") {
		S.wikiActivity = data;
		if (typeof refreshActivity === "function") refreshActivity();
		return;
	}
	_evtBeforeOrgs(name, data);
};
const _holodexRowNoWiki = holodexRow;
holodexRow = function (h) {
	const a = S.wikiActivity;
	let extra = "";
	if (a && S.settings.org_frames !== false) {
		extra = `<li>${stepIcon(a.busy || a.action ? "active" : "done")}<div><b>Oshi marks (VTuber wiki)</b><span class="act-count">${a.done}/${a.total} channels &middot; ${a.found} VTubers found</span>
			<p>Looks each followed channel up on the Virtual YouTuber wiki once (one every ${a.spacing} s), only accepting a page that links to that exact channel. Gives oshi marks, the company of Twitch accounts, and indies' own logos where the wiki has one.</p>
			${a.action ? `<p>Now: ${esc(a.action)}</p>` : ""}${a.error ? `<p class="act-err">${esc(a.error)}</p>` : ""}</div></li>`;
	}
	return _holodexRowNoWiki(h) + extra;
};

// Settings > Gui: switch
const _renderSettingsNoOrg = ROUTES["settings"];
ROUTES["settings"] = function (p) {
	let html = _renderSettingsNoOrg(p);
	if (p.tab === "gui") {
		html += `<fieldset><legend>Stream cards</legend>
			${row("fa-building-o", "Company frames", "A strip along the top of each stream with a label: the company's logo and the talent's oshi mark, an indie's own logo (or picture) and oshi mark, or just the channel's picture for non-VTubers. Companies come from Holodex (needs its key in Settings &rsaquo; Main) and the Virtual YouTuber wiki, oshi marks from the wiki. Takes effect after a restart.",
			chk("org_frames", "Show company frames and logos"))}
		</fieldset>`;
	}
	return html;
};

ACTIONS["x-login"] = () => { api().x_login(); toast("Sign in to X in the window that opened"); };
ACTIONS["x-logout"] = async () => { await api().x_logout(); };
const _evtBeforeX = window.__evt;
window.__evt = (name, data) => {
	if (name === "x-account") {
		S.xSignedIn = !!data;
		if (S.route.name === "settings") render(false);
		if (data) toast("Signed in to X - Spaces can play now");
		return;
	}
	_evtBeforeX(name, data);
};

// blocking channels (right-click a card > Block channel; Settings > Channels to unblock)
async function blockChannel(key, name) {
	S.settings.blocked_channels = await api().block_channel(key, name || "");
	if (S.draft) S.draft.blocked_channels = S.settings.blocked_channels;
	toast(`Blocked ${name || key} - unblock in Settings > Channels`);
	render(false);
}
ACTIONS["unblock-channel"] = async el => {
	S.settings.blocked_channels = await api().unblock_channel(el.dataset.key);
	if (S.draft) S.draft.blocked_channels = S.settings.blocked_channels;
	render(false);
};

// yt-dlp updates: from the stream error dialog ("yt-dlp needs an update") and Settings > Streaming
ACTIONS["ytdlp-update-restart"] = async el => {
	const body = document.querySelector("#modal-service .modal-body");
	el.disabled = true;
	el.innerHTML = '<span class="spinner"></span> Updating yt-dlp...';
	const r = await api().ytdlp_update();
	if (body) body.insertAdjacentHTML("beforeend", `<br><br><b>${esc(r.message || "")}</b>`);
	if (r.ok && S.modalSession) ACTIONS["restart-session"](el);
	else el.disabled = false;
};


// Settings > Streaming > Updates
const UPDATE_COMPONENTS = [["ytdlp", "yt-dlp"], ["streamlink", "Streamlink"], ["deno", "deno"], ["mpv", "mpv"], ["livetl", "LiveTL"], ["ubol", "uBlock Origin Lite"]];
const UPDATE_PAGES = { streamlink: "https://github.com/streamlink/windows-builds/releases/latest" };
async function checkComponent(id) {
	const out = $("#upd-" + id);
	if (!out) return;
	out.className = "result"; out.innerHTML = '<span class="spinner"></span>';
	const r = await api().component_check(id);
	if (!r.ok) { out.className = "result err"; out.textContent = r.message || "Check failed"; return; }
	const note = r.note ? ` <small>${esc(r.note)}</small>` : "";
	if (id === "deno" && r.meets_minimum === false) {
		out.className = "result err";
	} else if (!r.outdated) {
		out.className = "result ok"; out.innerHTML = `${esc(r.current || "")} - up to date${note}`; return;
	} else out.className = "result";
	const page = r.page || UPDATE_PAGES[id];
	const canUpdate = id !== "streamlink" && !(id === "mpv" && !r.can_update);
	out.innerHTML = `${esc(r.current || "?")} &rarr; ${esc(r.latest || "?")}${note} ` + (canUpdate
		? `<button type="button" class="btn btn-primary small" data-action="component-update" data-name="${id}">Update</button>`
		: `<button type="button" class="btn btn-primary small" data-action="open-url" data-url="${esc(page || "")}">Open release page</button>`);
}
ACTIONS["component-check"] = el => checkComponent(el.dataset.name);
ACTIONS["component-check-all"] = () => UPDATE_COMPONENTS.forEach(([id]) => checkComponent(id));
ACTIONS["component-update"] = async el => {
	const id = el.dataset.name, out = $("#upd-" + id);
	out.className = "result"; out.innerHTML = `<span class="spinner"></span> Updating${id === "mpv" ? " (mpv's updater opens in its own window)" : ""}...`;
	const r = await api().component_update(id);
	out.className = "result " + (r.ok ? "ok" : "err");
	out.textContent = r.message || "";
};

/* Upcoming: big events / karaoke as a compact strip of small tiles on top (scrolls sideways); the list
 * below stays in start-time order with them in their place. A tile jumps to its card. */
function bigStripIn(ts) {
	const m = Math.round(((ts || 0) - Date.now() / 1000) / 60);
	if (!ts) return "";
	if (m <= 0) return "starting";
	if (m < 60) return `in ${m} min`;
	if (m < 24 * 60) return `in ${Math.floor(m / 60)}h${m % 60 ? " " + (m % 60) + "m" : ""}`;
	return fmtDate(ts);
}
function bigStrip(list) {
	const big = list.filter(s => isBig(streamFlags(s)));
	if (!big.length) return "";
	const tiles = big.map(s => {
		const fl = streamFlags(s);
		const ev = fl.events.length ? BIG_EVENTS.find(e => e.id === fl.events[0]) : null;
		const color = ev ? ev.color : KARAOKE_COLOR, label = ev ? ev.name : "Karaoke";
		return `<li class="big-tile" style="--ev:${color}" data-action="big-jump" data-key="${esc(s.key)}" data-context="stream" title="${esc((s.channel || "") + " - " + (s.title || ""))}">
			<div class="bt-thumb">${s.thumbnail ? `<img src="${esc(s.thumbnail)}" alt="" loading="lazy">` : ""}<span class="bt-label"><i class="fa ${ev ? ev.icon : "fa-microphone"}"></i> ${esc(label)}</span></div>
			<div class="bt-info"><b>${esc(s.channel || "")}</b><span>${esc(bigStripIn(s.scheduled_at))}</span></div></li>`;
	}).join("");
	return `<section class="big-strip"><h3><i class="fa fa-star"></i> Big events <small>${big.length}</small></h3><ul>${tiles}</ul></section>`;
}
const _renderUpcomingNoStrip = ROUTES["user.followedUpcoming"];
ROUTES["user.followedUpcoming"] = function (p) {
	const html = _renderUpcomingNoStrip(p);
	const list = filtered(S.monitor.streams.filter(s => s.status === "upcoming")).sort((a, b) => (a.scheduled_at || 0) - (b.scheduled_at || 0));
	const strip = bigStrip(list);
	const at = html.indexOf('<ul class="content-list streams">');
	return strip && at >= 0 ? html.slice(0, at) + strip + html.slice(at) : html;
};
ACTIONS["big-jump"] = el => {
	const card = $$("#content .content-list.streams [data-key]").find(x => x.dataset.key === el.dataset.key);
	if (!card) return;
	card.scrollIntoView({ behavior: "smooth", block: "center" });
	card.classList.remove("big-flash"); void card.offsetWidth; card.classList.add("big-flash");
};

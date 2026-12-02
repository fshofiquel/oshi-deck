/* Small helpers shared by every page: DOM shortcuts, the Python API, formatting (times, viewers,
 * providers), localStorage, quality names. Loaded first. */
"use strict";


const $ = (sel, root = document) => root.querySelector(sel);
const $$ = (sel, root = document) => Array.from(root.querySelectorAll(sel));
const api = () => window.pywebview.api;

/* -------------------------------------------------------------------- hooks */
// Features change what a shared function returns with addHook(name, (result, ...args) => result) instead of
// wrapping the function. Hooks run in load order (index.html); each gets the previous one's result.
// Names: streamItem, channelItem, filtered, pinStreams, tagFilterControl, providerFilterButtons, holodexRow,
// sessionPresentation, collabButton, feedFilters, talentMenuItems, showHoverCard, boot, "page:<route>".
const HOOKS = {};
function addHook(name, fn) { (HOOKS[name] = HOOKS[name] || []).push(fn); }
function runHooks(name, result, ...args) {
	for (const fn of HOOKS[name] || []) result = fn(result, ...args);
	return result;
}

/* ------------------------------------------------------------------ helpers */
function esc(s) {
	return String(s == null ? "" : s).replace(/[&<>"']/g, c => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
}
function fmtViewers(n) {
	if (n == null) return "?";
	if (n >= 1e6) return (n / 1e6).toFixed(n >= 1e7 ? 0 : 1).replace(/\.0$/, "") + "m";
	if (n >= 1e4) return Math.round(n / 1e3) + "k";
	if (n >= 1e3) return (n / 1e3).toFixed(1).replace(/\.0$/, "") + "k";
	return String(n);
}
function pad2(n) { return String(n).padStart(2, "0"); }
function dayKey(d) { return `${d.getFullYear()}-${pad2(d.getMonth() + 1)}-${pad2(d.getDate())}`; }      // "2026-03-07", local time
// "provider:id" key -> [provider, id]. Split at the FIRST ":" (ids can hold ":" too, e.g. "x:space:1ABC")
function splitKey(key) {
	const k = key || "", i = k.indexOf(":");
	return i < 0 ? ["", k] : [k.slice(0, i), k.slice(i + 1)];
}
function hmText(m) { const h = Math.floor(m / 60); return h ? `${h}h${pad2(m % 60)}m` : `${m}m`; }      // minutes -> "8h50m" / "12m"
function hoursFromNow(ts) {               // Twitch GUI's hours-from-now helper: "8h50m"
	if (!ts) return "?";
	return hmText(Math.max(0, Math.floor((Date.now() / 1000 - ts) / 60)));
}
function timeUntil(ts) {
	if (!ts) return "";
	const d = Math.round((ts - Date.now() / 1000) / 60);
	if (d <= 0) return "starting soon";
	if (d >= 48 * 60) return `in ${Math.round(d / 1440)}d`;
	return "in " + hmText(d);
}
function fmtDate(ts, withDate = true) {
	if (!ts) return "";
	const d = new Date(ts * 1000), now = new Date();
	const time = d.toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" });
	if (!withDate) return time;
	const tomorrow = new Date(now); tomorrow.setDate(now.getDate() + 1);
	if (d.toDateString() === now.toDateString()) return "Today " + time;
	if (d.toDateString() === tomorrow.toDateString()) return "Tomorrow " + time;
	return d.toLocaleDateString([], { weekday: "short", month: "short", day: "numeric" }) + " " + time;
}
function fmtTime(sec) {
	if (sec == null || isNaN(sec)) return "--:--";
	sec = Math.floor(sec);
	const h = Math.floor(sec / 3600), m = Math.floor(sec % 3600 / 60), s = sec % 60;
	return (h ? `${h}:${String(m).padStart(2, "0")}` : `${m}`) + `:${String(s).padStart(2, "0")}`;
}
function fmtFullDate(ts) {
	return ts ? new Date(ts * 1000).toLocaleDateString([], { weekday: "long", year: "numeric", month: "long", day: "numeric" }) : "";
}
// the optional logo images (company / group / platform logos aren't in the repository): unknown = assume present
function hasLogo(kind, file) { const f = S.logoFiles; return !f || ((f[kind] || []).includes(file)); }
function providerIcon(p) { return p === "twitch" ? "fa-twitch" : p === "x" ? "fa-twitter" : p === "event" ? "fa-calendar-check-o" : p === "web" ? "fa-external-link" : !p || p === "youtube" ? "fa-youtube-play" : "fa-television"; }
const PROVIDER_NAMES = { youtube: "YouTube", twitch: "Twitch", event: "Event", twitcasting: "TwitCasting", niconico: "niconico",
	bilibili: "bilibili", x: "X Spaces", web: "Elsewhere (opens in the browser)", kick: "Kick", soop: "SOOP", openrec: "OPENREC", showroom: "SHOWROOM" };
function providerName(p) { return PROVIDER_NAMES[p] || "YouTube"; }
function channelUrl(provider, id, handle) {
	if (provider === "twitch") return `https://www.twitch.tv/${handle || id}`;
	if (provider && provider !== "youtube") {          // Kick, TwitCasting, bilibili...: the follow's own account URL
		const f = S.follows.find(x => x.provider === provider && x.id === id);
		return (f && f.url) || "";
	}
	return `https://www.youtube.com/channel/${id}`;
}
function toast(text) {
	const el = document.createElement("div");
	el.className = "app-toast";
	el.textContent = text;
	document.body.appendChild(el);
	setTimeout(() => el.remove(), 1800);
}
function lsGet(k, d) { try { const v = localStorage.getItem(k); return v ? JSON.parse(v) : d; } catch (e) { return d; } }
function lsSet(k, v) { try { localStorage.setItem(k, JSON.stringify(v)); } catch (e) { /* ignore */ } }
function deepCopy(o) { return JSON.parse(JSON.stringify(o)); }
function followKey(f) { return `${f.provider}:${f.id}`; }
function isWatchingKey(key) {
	return Object.values(S.sessions).some(s => s.stream.key === key && ["preparing", "choosing", "launching", "watching"].includes(s.state));
}
function qualityLabel(id) {
	const legacy = { source: "best", high: "720p60", medium: "480p", low: "360p" };
	id = legacy[id] || id;
	const preset = (S.qualities || []).find(q => q.id === id);
	if (preset) return preset.label;
	if (/^2160p/.test(id || "")) return `4K (${id})`;
	if (/^audio/.test(id || "")) return "Audio only";
	return id || "Best";
}
function pickDefaultQuality(names, pref) {
	// names sorted best first; the default preset, or the closest lower quality
	if (!names.length) return pref;
	const legacy = { source: "best", high: "720p", medium: "480p", low: "360p" };
	pref = legacy[pref] || pref || "best";
	if (names.includes(pref)) return pref;
	if (pref === "best") return names[0];
	if (pref === "worst") return names[names.length - 1];
	if (pref === "audio") return names.find(n => /^audio/.test(n)) || names[names.length - 1];
	// "1080p" means 1080p at 30fps, "1080p60" allows 60fps (streamHeight: height*1000 + fps)
	const cap = streamHeight(pref) > 0 ? streamHeight(pref) : 99999999;
	const video = names.filter(n => streamHeight(n) > 0);
	return video.find(n => streamHeight(n) <= cap) || video[video.length - 1] || names[0];
}
function streamHeight(name) {
	const m = /^(\d+)p(\d+)?/.exec(name || "");
	return m ? +m[1] * 1000 + (+m[2] || 30) : (name === "audio_only" ? 0 : -1);
}

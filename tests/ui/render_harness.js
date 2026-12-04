// Page render tests: loads the UI scripts (in index.html order) with a tiny stand-in for the browser and
// draws every page with hand-written data (tests/ui/fixtures.js) - including old data formats. A page that
// throws fails. Run by tests/test_ui_render.py:  deno run --allow-read render_harness.js <app/ui> <defaults.json>
// No real browser, no real data files. Timers never fire and the Python side answers nothing, so nothing loops.

const [uiDir, defaultsFile] = Deno.args;

// ---------------------------------------------------------------- the browser stand-in (plain objects only)
function el(tag = "div") {
	const e = {
		tagName: tag.toUpperCase(), innerHTML: "", textContent: "", value: "", className: "", id: "",
		style: {}, dataset: {}, scrollTop: 0, scrollLeft: 0, offsetWidth: 0, offsetHeight: 0, clientWidth: 1280, clientHeight: 720,
		children: [], childNodes: [], parentElement: null, isConnected: false,
		classList: { add() {}, remove() {}, toggle() { return false; }, contains() { return false; } },
		setAttribute() {}, getAttribute() { return null; }, removeAttribute() {}, hasAttribute() { return false; },
		appendChild(c) { return c; }, insertBefore(c) { return c; }, removeChild(c) { return c; }, remove() {}, replaceWith() {},
		addEventListener() {}, removeEventListener() {}, dispatchEvent() { return true; },
		querySelector() { return null; }, querySelectorAll() { return []; }, closest() { return null; }, contains() { return false; },
		getBoundingClientRect() { return { top: 0, left: 0, right: 0, bottom: 0, width: 0, height: 0 }; },
		focus() {}, blur() {}, click() {}, scrollIntoView() {}, select() {}, setSelectionRange() {},
		play() { return Promise.resolve(); }, pause() {}, load() {},
	};
	if (tag === "template") {
		// enough of a parser for js/settings.js: it pulls every <section class="settings-row"> out of the HTML
		e.content = {
			querySelector() { return null; },
			querySelectorAll(sel) {
				if (sel !== "section.settings-row") return [];
				return [...e.innerHTML.matchAll(/<section class="settings-row">[\s\S]*?<\/section>/g)].map(m => ({
					outerHTML: m[0],
					querySelector: s => s === "p" ? { textContent: (m[0].match(/<p>([\s\S]*?)<\/p>/) || [, ""])[1].replace(/<[^>]+>/g, "") } : null,
				}));
			},
		};
	}
	return e;
}
const stub = el();
globalThis.window = globalThis;
globalThis.document = {
	body: el("body"), documentElement: el("html"), activeElement: null, hidden: false, visibilityState: "visible",
	querySelector() { return stub; }, querySelectorAll() { return []; }, getElementById() { return stub; },
	createElement(t) { return el(t); }, createTextNode() { return el("#text"); },
	addEventListener() {}, removeEventListener() {}, write() {}, execCommand() { return true; },
	elementFromPoint() { return null; },
};
globalThis.addEventListener = () => {};
globalThis.removeEventListener = () => {};
globalThis.setTimeout = () => 0; globalThis.clearTimeout = () => {};
globalThis.setInterval = () => 0; globalThis.clearInterval = () => {};
globalThis.requestAnimationFrame = () => 0; globalThis.cancelAnimationFrame = () => {};
globalThis.getSelection = () => ({ toString: () => "" });
globalThis.matchMedia = () => ({ matches: false, addEventListener() {}, removeEventListener() {} });
globalThis.IntersectionObserver = class { observe() {} unobserve() {} disconnect() {} };
globalThis.ResizeObserver = class { observe() {} unobserve() {} disconnect() {} };
globalThis.MutationObserver = class { observe() {} disconnect() {} };
globalThis.Image = class { constructor() { return el("img"); } };
const store = new Map();
globalThis.localStorage = { getItem: k => store.has(k) ? store.get(k) : null, setItem: (k, v) => store.set(k, String(v)), removeItem: k => store.delete(k) };
globalThis.location = { search: "", hash: "", href: "app://index.html" };
globalThis.history = { pushState() {}, replaceState() {} };
// the Python side: every call resolves to "nothing"
const apiObj = new Proxy({}, { get: () => () => Promise.resolve(null) });
globalThis.pywebview = { api: apiObj };

// async work started by a page (loaders) mustn't break the run - but is reported
const asyncErrors = [];
globalThis.addEventListener = (type, fn) => {
	if (type === "unhandledrejection") return;
};
self.onunhandledrejection = e => { e.preventDefault(); asyncErrors.push(String(e.reason && e.reason.stack || e.reason).split("\n").slice(0, 3).join(" | ")); };

// ---------------------------------------------------------------- load the app's scripts
const index = Deno.readTextFileSync(uiDir + "/index.html");
const files = JSON.parse(index.match(/for \(const src of (\[[^\]]*js\/app\.js[^\]]*\])/)[1]);
let code = files.map(f => `// ---- ${f}\n` + Deno.readTextFileSync(uiDir + "/" + f)).join("\n;\n");
const fixtures = Deno.readTextFileSync(new URL("./fixtures.js", import.meta.url));
const defaults = JSON.parse(Deno.readTextFileSync(defaultsFile));

// the test body runs in the same scope as the scripts (their const S / ROUTES / ACTIONS are visible)
code += `
;${fixtures}
;return (function runTests() {
	const results = [];
	const now = Math.floor(Date.now() / 1000);
	fillFixtures(S, now, __defaults);
	if (__nologos) S.logoFiles = { orgs: [], groups: [], platforms: [] };   // screenshots as a fresh checkout looks (no trademark logos)
	const draw = (name, fn) => {
		try {
			const out = fn();
			if (typeof out === "string") __snapshots.push([name, out]);
			if (typeof out !== "string") throw new Error("returned " + typeof out + ", not HTML");
			if (out.includes("undefined") && /[>"]undefined[<"]/.test(out)) results.push({ name, ok: true, warn: "shows 'undefined'" });
			else results.push({ name, ok: true });
		} catch (e) {
			results.push({ name, ok: false, err: String(e && e.stack || e).split("\\n").slice(0, 4).join("\\n   ") });
		}
	};
	const route = (name, params = {}) => draw(name + (Object.keys(params).length ? " " + JSON.stringify(params) : ""), () => {
		S.route = { name, params };
		return typeof drawPage === "function" ? drawPage(name, params) : ROUTES[name](params);   // with the features' page hooks
	});
	// Home (js/home.js): sections, feed item types, filters, since-your-last-visit, empty states
	function homeChecks(expectO, now) {
		const yt1 = "youtube:UCaaaaaaaaaaaaaaaaaaaaaa", yt2 = "youtube:UCbbbbbbbbbbbbbbbbbbbbbb";
		const keep = { oshi: S.oshi, streams: S.monitor.streams, list: S.tweets.list, posts: S.tweets.posts, outfits: S.tweets.outfits, news: S.home.news, up: S.home.uploads, dates: S.myday.dates, filter: S.home.filter, route: S.route };
		const seenAt = now - 150;
		S.route = { name: "myday", params: {} };
		S.oshi = { [yt1]: 1, [yt2]: 3 };
		S.home.filter = ""; S.home.shown = 50;
		S.monitor.streams = keep.streams.map(s => Object.assign({}, s));
		S.monitor.streams.find(s => s.video_id === "vid2").scheduled_at = now + 60;
		S.monitor.streams.push(Object.assign({}, S.monitor.streams[0], { key: "youtube:vidM", video_id: "vidM", viewers: 10, title: "Members only chat stream", flags: { members_only: true } }));
		S.tweets.list = [{ id: "5001", key: yt2, name: "Kronii", handle: "ourokronii", date: now - 20, text: "fresh <b>post</b>", url: "https://x.com/ourokronii/status/5001", counts: { likes: 48200, reposts: 9100 }, media: [] }];
		S.tweets.posts = [{ id: "m1", key: yt1, channel: "Pekora", date: now - 40, text: "Members note", url: "https://www.youtube.com/post/m1", images: null, members_only: true }];
		S.tweets.outfits = [{ key: yt1, talent: "Pekora", time: now - 170, name: "Winter outfit", page: "P", file: "f", url: "https://example.com/o.png", thumb: "", page_url: "" }];
		S.home.news = [{ id: "n1", source: "hololive", title: "Official <b>news</b> one", summary: "Summary one", url: "https://hololivepro.com/n/1", date: now - 30, image: "https://hololivepro.com/i.jpg", official: true },
			{ id: "n2", source: "x", title: "Official X post", summary: "", url: "https://x.com/hololivetv/status/1", date: now - 90, image: "", official: true, account: "hololivetv" }];
		S.home.uploads = [{ key: yt2, video_id: "upl1", title: "Cover <i>song</i>", date: now - 120, thumbnail: "https://i.ytimg.com/vi/upl1/mq.jpg", url: "https://www.youtube.com/watch?v=upl1", channel: "Kronii Ch." }];
		S.myday.dates = [{ key: yt1, name: "Pekora <x>", kind: "birthday", date: dayKey(new Date()), years: 0 }];
		localStorage.setItem("homeSeenAt", String(seenAt)); S.home.seenAt = undefined;
		const pg = drawPage("myday", {});
		draw("Home with every feed item type", () => pg);
		const cards = (pg.match(/class="hm-card /g) || []).length;
		expectO("Home since-chips: fixed last visit, counts of new posts / news / videos, no outfit chip", pg.includes("Since ") && pg.includes("<b>2</b> new posts") && pg.includes("<b>2</b> news") && pg.includes("<b>1</b> new video") && !pg.includes("new outfit"));
		expectO("Home hero: the top live oshi big with Watch / Open chat, small oshi cards", pg.includes('class="hm-big" data-key="youtube:vid1"') && pg.includes("Open chat") && pg.includes('data-action="cal-launch" data-key="youtube:vid1"') && pg.includes('class="hm-oshi'));
		expectO("Home feed: news (official + X) opens its url", pg.includes('hm-card news" data-action="open-url" data-url="https://hololivepro.com/n/1"') && pg.includes("Official post") && pg.includes("@hololivetv") && pg.includes("Official &lt;b&gt;news"));
		expectO("Home feed: a post (counts, escaped), a members post, a members stream, a video (plays), an outfit", pg.includes("fresh &lt;b&gt;post") && pg.includes("48K") && pg.includes("hm-card post members") && pg.includes("members-s") && pg.includes('data-action="tp-play" data-vid="upl1"') && pg.includes("hm-card outfit"));
		expectO("Home feed: the new dot only on items newer than the last visit", (pg.match(/class="hm-new" title/g) || []).length >= 5 && !pg.slice(pg.indexOf("hm-card outfit")).split("</li>")[0].includes('class="hm-new" title'));
		expectO("Home sidebar: Live & later today, Collabs today, Birthdays & events (escaped)", pg.includes("Live &amp; later today") && pg.includes("Collabs today") && pg.includes("Birthdays &amp; events") && pg.includes("Pekora &lt;x&gt;") && pg.includes("BIRTHDAY TODAY"));
		const only = f => { S.home.filter = f; return drawPage("myday", {}); };
		const feedOf = h => h.slice(h.indexOf('class="hm-feed"'), h.indexOf("<aside") > 0 ? h.indexOf("<aside") : h.length);
		const fn = feedOf(only("news")), fv = feedOf(only("video")), fm = feedOf(only("members")), fp = feedOf(only("post"));
		expectO("Home filter chips: News = news + outfits, Videos = uploads only, Members, Posts", fn.includes("hm-card news") && fn.includes("hm-card outfit") && !fn.includes("hm-card post") && !fn.includes("hm-card video")
			&& fv.includes("hm-card video") && !fv.includes("hm-card news") && !fv.includes("members-s") && fm.includes("hm-card post members") && fm.includes("members-s") && !fm.includes("hm-card news")
			&& fp.includes("hm-card post") && !fp.includes("members") && !fp.includes("hm-card news"));
		S.home.filter = "";
		expectO("Home: the first visit (nothing stored) shows no since-chips and no new dots", (() => { localStorage.removeItem("homeSeenAt"); S.home.seenAt = undefined; const h = drawPage("myday", {}); return !h.includes("Since ") && !h.includes('class="hm-new"') && cards > 0; })());
		localStorage.setItem("homeSeenAt", String(seenAt)); S.home.seenAt = undefined; drawPage("myday", {});
		S.route = { name: "tweets", params: {} }; render(false); S.route = { name: "myday", params: {} };
		const saved = +localStorage.getItem("homeSeenAt");
		expectO("Home: going to another page and back keeps the last visit (saved only when the window hides / closes)", saved === seenAt && homeSeen() === seenAt);
		// the karaoke box: live first, then the next 7 days; nothing past a week; absent with no karaoke
		S.route = { name: "myday", params: {} };
		{
			const base = keep.streams[0];
			const k = (key, extra) => Object.assign({}, base, { key, video_id: key, flags: { karaoke: true } }, extra);
			S.monitor.streams = [k("kL", { status: "live", title: "Utawaku <3", flags: { karaoke: true, unarchived: true } }),
				k("kT", { status: "upcoming", scheduled_at: now + 3 * 86400, title: "Later karaoke" }),
				k("kX", { status: "upcoming", scheduled_at: now + 9 * 86400, title: "Too far karaoke" })];
			const kh = drawPage("myday", {});
			draw("Home with karaoke", () => kh);
			const box = kh.slice(kh.indexOf("hm-box hm-karaoke"), kh.indexOf("</section>", kh.indexOf("hm-box hm-karaoke")));
			expectO("Home karaoke box: live first (escaped, unarchived note), a later one with its weekday, nothing past 7 days", kh.includes("hm-box hm-karaoke")
				&& box.indexOf("Utawaku &lt;3") > 0 && box.indexOf("Utawaku &lt;3") < box.indexOf("Later karaoke") && box.includes(">LIVE<") && box.includes("unarchived")
				&& box.includes("<small>") && !box.includes("Too far karaoke") && box.includes('data-route="live.big"'));
			expectO("Home karaoke: a later karaoke isn't repeated under Birthdays & events", (kh.match(/>Later karaoke</g) || []).length === 1);
			S.monitor.streams = [Object.assign({}, base, { flags: {} })];
			{ const e0 = drawPage("myday", {}); expectO("Home karaoke box: always there, with a quiet line when no karaoke", e0.includes("hm-karaoke") && e0.includes("No karaoke live or coming up this week")); }
		}
		// empty: nobody live, no news / uploads / posts
		S.route = { name: "myday", params: {} };
		S.monitor.streams = []; S.tweets.list = []; S.tweets.posts = []; S.tweets.outfits = []; S.home.news = []; S.home.uploads = []; S.myday.dates = [];
		localStorage.setItem("homeSeenAt", String(seenAt)); S.home.seenAt = undefined;
		const em = drawPage("myday", {});
		expectO("Home empty: nobody live, no news / uploads / posts, quiet sidebar, 'Nothing new'", em.includes("None of your oshi is live") && em.includes("Nothing new today yet") && !em.includes("hm-card ") && em.includes("Nothing live or scheduled today") && em.includes("None this week") && em.includes("Nothing new<"));
		S.oshi = {};
		expectO("Home without oshi: the star hint", drawPage("myday", {}).includes("Star your oshi"));
		localStorage.removeItem("homeSeenAt"); S.home.seenAt = undefined;
		S.oshi = keep.oshi; S.monitor.streams = keep.streams; S.tweets.list = keep.list; S.tweets.posts = keep.posts; S.tweets.outfits = keep.outfits; S.home.news = keep.news; S.home.uploads = keep.up;
		S.myday.dates = keep.dates; S.home.filter = keep.filter; S.route = keep.route;
	}
	for (const name of Object.keys(ROUTES)) {
		if (name === "settings" || name === "channel" || name === "profile" || name === "talent") continue;
		route(name);
	}
	// Settings > About "What's new": one version at a time, picked from a drop-down (newest first)
	{
		const ok = (name, cond) => results.push(cond ? { name, ok: true } : { name, ok: false, err: "not as expected" });
		const keep = [S.changelog, S.changelogPick];
		S.changelog = parseChangelog("# Changelog\\r\\n\\r\\nintro\\r\\n\\r\\n## 2.0.1 - x\\r\\n- fix <b>\\r\\n\\r\\n## 2.0.0 - y\\r\\n### Big\\r\\n- new\\r\\n");
		S.changelogPick = 0;
		let h = changelogHtml();
		ok("changelog: a version drop-down, newest shown, escaped, the older one not shown", S.changelog.length === 2 && h.includes('class="form-control cl-version"')
			&& (h.match(/<option /g) || []).length === 2 && h.includes("fix &lt;b&gt;") && !h.includes("<li>new</li>") && !h.includes("intro"));
		S.changelogPick = 1; h = changelogHtml();
		ok("changelog: picking an older version shows only its notes", h.includes("<h4>Big</h4>") && h.includes("<li>new</li>") && !h.includes("fix &lt;b&gt;") && h.includes('value="1" selected'));
		S.changelogPick = 9; ok("changelog: an out-of-range pick falls back to the oldest", changelogHtml().includes("<li>new</li>"));
		S.changelog = keep[0]; S.changelogPick = keep[1];
	}
	// the thin top bar: every kind of background work (bgJobs), steady refreshes don't count
	{
		const ok = (name, cond) => results.push(cond ? { name, ok: true } : { name, ok: false, err: "not as expected" });
		const keep = { m: S.monitor, h: S.holodex, w: S.wikiActivity, ml: S.music.lib, pa: S.tweets.pactivity, ta: S.tweets.activity, cp: S.checkPct };
		S.monitor = Object.assign({}, keep.m, { checking: false }); S.holodex = {}; S.wikiActivity = null; S.checkPct = 0;
		S.music.lib = { songs: [], status: { busy: false, channels_done: 9, channels_total: 9 } };
		S.tweets.pactivity = { busy: true, done: 95, total: 100 }; S.tweets.activity = { enabled: false, done: 0, total: 50 };
		ok("top bar: nothing running (a steady posts refresh, tweets switched off) -> no jobs", bgJobs().length === 0);
		S.music.lib.status = { busy: true, channels_done: 30, channels_total: 120 };
		S.tweets.pactivity = { busy: true, done: 10, total: 100 };
		let j = bgJobs();
		ok("top bar: music first fill + posts catching up, with their %", j.length === 2 && j[0].name === "Collecting songs" && Math.round(j[0].pct) === 25 && j[1].name === "Reading community posts" && Math.round(j[1].pct) === 10);
		S.monitor = Object.assign({}, keep.m, { checking: true, percent: 40 });
		S.holodex = { enabled: true, busy: true, total: 0 };
		j = bgJobs();
		ok("top bar: the channel check comes first; Holodex tags without a total = no % (sliding stripe)", j[0].name === "Checking followed channels" && j[0].pct === 40 && j.some(x => x.name === "Loading Holodex tags" && x.pct == null));
		S.monitor = keep.m; S.holodex = keep.h; S.wikiActivity = keep.w; S.music.lib = keep.ml; S.tweets.pactivity = keep.pa; S.tweets.activity = keep.ta; S.checkPct = keep.cp;
	}
	// volume sliders: 0-100 % (100 = full slider, like YouTube) everywhere; the sync helper exists
	{
		const ok = (name, cond) => results.push(cond ? { name, ok: true } : { name, ok: false, err: "not as expected" });
		const keep = S.sessions, st = S.monitor.streams[0];
		S.sessions = { v1: { id: "v1", state: "watching", quality: "best", stream: st, vod: false, started: 1, volume: 80, ipc: true, controls: true } };
		const bar = nowPlayingBarHtml();
		ok("volume: the bottom bar's slider runs 0-100", /class="np-volume" min="0" max="100"/.test(bar) && !/max="130"/.test(bar));
		ok("volume: one helper keeps every slider of a session in step", typeof npVolumeSync === "function" && (npVolumeSync("v1", 50, null), true));
		S.sessions = keep;
	}
	// Home: upcoming times carry the day when it isn't today
	{
		const ok = (name, cond) => results.push(cond ? { name, ok: true } : { name, ok: false, err: "not as expected" });
		const day = n => { const d = new Date(); d.setDate(d.getDate() + n); d.setHours(21, 0, 0, 0); return Math.floor(d.getTime() / 1000); };
		ok("Home dates: today = time only, tomorrow, weekday within a week, date after", homeWhen(day(0)) === hhmm(day(0)) && homeWhen(day(1)).startsWith("Tomorrow ")
			&& !homeWhen(day(3)).startsWith("Tomorrow") && homeWhen(day(3)) !== hhmm(day(3)) && homeWhen(day(10)).includes(","));
		ok("Home 'Next:' wording: at / tomorrow / on", homeNextWhen(day(0)).startsWith("at ") && homeNextWhen(day(1)).startsWith("tomorrow ") && homeNextWhen(day(4)).startsWith("on "));
	}
	// the activity popup (title bar button): every running job with its bar and step; escaped; quiet when idle
	{
		const ok = (name, cond) => results.push(cond ? { name, ok: true } : { name, ok: false, err: "not as expected" });
		const h = activityPopHtml([{ name: "Collecting songs", pct: 25, detail: "30 of 120 talents <b>" }, { name: "Loading Holodex tags", pct: null, detail: "" }]);
		draw("activity popup", () => h);
		ok("activity popup: a row per job with % and step (escaped), an unknown % = sliding bar", h.includes("Collecting songs") && h.includes("25%") && h.includes("30 of 120 talents &lt;b&gt;")
			&& h.includes('class="ap-bar indet"') && h.includes("2 running") && h.includes('data-action="activity-health"'));
		ok("activity popup: idle says so", activityPopHtml([]).includes("Nothing running") && activityPopHtml([]).includes("All caught up"));
	}
	// "Copy sign-in link" (Google sign-in in a browser with too many cookies -> private window)
	{
		const ok = (name, cond) => results.push(cond ? { name, ok: true } : { name, ok: false, err: "not as expected" });
		const keep = { l: S.signLinks, a: S.ytAccount };
		S.signLinks = {};
		S.ytAccount = { configured: true, signed_in: false };
		ok("sign-in link: nothing to copy before Sign in", !ytAccountSection().includes("sign-copy"));
		S.signLinks = { yt: "https://accounts.google.com/o/oauth2/v2/auth?x=1" };
		const h = ytAccountSection();
		ok("sign-in link: after Sign in a Copy button (the link itself isn't put in the page)", h.includes('data-action="sign-copy" data-which="yt"') && !h.includes("accounts.google.com"));
		S.ytAccount = { configured: true, signed_in: true };
		ok("sign-in link: gone once signed in", !ytAccountSection().includes("sign-copy"));
		S.signLinks = keep.l; S.ytAccount = keep.a;
	}
	// the link picker (search + follow-and-link) and Talents' "Same talent?" suggestions
	{
		const ok = (name, cond) => results.push(cond ? { name, ok: true } : { name, ok: false, err: "not as expected" });
		const keep = { f: S.follows, tm: S.talentMap, tg: S.talentGroups, st: S.settings, lk: S.linkKey };
		S.follows = keep.f.concat([{ provider: "twitch", id: "711", name: "amanekanata_hololive", handle: "amanekanata_hololive" },
			{ provider: "youtube", id: "UCkanata", name: "Kanata Ch. <b>", handle: "@AmaneKanata" }]);
		S.talentMap = {}; S.talentGroups = {};
		S.linkKey = "twitch:711";
		let h = linkResults("");
		ok("link picker: every other channel, the same-name one first and marked, escaped, avatars", h.indexOf("Kanata Ch. &lt;b&gt;") > 0 && h.indexOf("Kanata Ch. &lt;b&gt;") < h.indexOf("Kronii")
			&& h.includes("same name?") && (h.match(/data-action="link-pick"/g) || []).length === S.follows.length - 1 && !h.includes('data-key="twitch:711"') && h.includes("<img"));
		h = linkResults("kron");
		ok("link picker: typing filters by name / handle", h.includes("Kronii") && !h.includes("Pekora") && !h.includes('data-action="link-follow"'));
		h = linkResults("https://www.twitch.tv/moonahoshinova");
		ok("link picker: a pasted link offers Follow and link (escaped), 'no match' not shown", h.includes('data-action="link-follow"') && h.includes("Follow and link") && !h.includes("No followed channel"));
		ok("link picker: nothing found and not a link -> the hint", linkResults("zzzzqqq").includes("No followed channel matches"));
		const sg = linkSuggestions();
		ok("suggestions: amanekanata_hololive ~ @AmaneKanata (only unlinked non-YouTube channels)", sg.some(x => x.from.id === "711" && x.to.id === "UCkanata") && sg.every(x => x.from.provider !== "youtube"));
		const panel = drawPage("user.followedChannels", {});
		ok("Talents: the Same talent? panel with Link / Not the same", panel.includes("link-suggest") && panel.includes('data-action="ls-link" data-a="twitch:711" data-b="youtube:UCkanata"') && panel.includes("Not the same"));
		S.settings = Object.assign({}, keep.st, { link_suggest_dismissed: ["twitch:711|youtube:UCkanata"] });
		ok("suggestions: a dismissed pair isn't suggested again", !linkSuggestions().some(x => x.from.id === "711"));
		S.settings = keep.st;
		S.talentMap = { "twitch:711": "youtube:UCkanata", "youtube:UCkanata": "youtube:UCkanata" };
		ok("suggestions: a linked channel isn't suggested", !linkSuggestions().some(x => x.from.id === "711"));
		S.follows = keep.f; S.talentMap = keep.tm; S.talentGroups = keep.tg; S.linkKey = keep.lk;
	}
	// the bottom Now playing bar: a chip per single session, one group chip for a multi-stream, and the group panel
	{
		const saveS = S.sessions, saveC = S.collabs, saveG = S.npGroup;
		const ok = (name, cond) => results.push(cond ? { name, ok: true } : { name, ok: false, err: "not as expected" });
		const st = S.monitor.streams[0];
		const mk = (id, extra) => Object.assign({ id, state: "watching", quality: "best", stream: st, vod: false, started: 1 }, extra || {});
		S.collabs = {}; S.npGroup = null;
		S.sessions = { s1: mk("s1"), s2: mk("s2", { state: "launching" }) };
		let h = "";
		draw("now playing bar: two single sessions", () => (h = nowPlayingBarHtml()));
		ok("bar: the newest stream in full with chat + full controls + stop, the other as a chip with +1 playing", h.includes('class="np-main ') && (h.match(/class="np-chip /g) || []).length === 1 && h.includes("+1 playing") && h.includes('data-action="np-focus"') && h.includes('data-action="session-chat"') && h.includes('data-action="open-dialog"') && h.includes('data-action="close-session"'));
		S.sessions = { s1: mk("s1"), s3: mk("s3", { collab: "g1" }), s4: mk("s4", { collab: "g1", muted: true }) };
		S.collabs = { g1: { id: "g1", sessions: ["s3", "s4"], layout: "side", glued: true, follow_click: false } };
		draw("now playing bar: a multi-stream and a single", () => (h = nowPlayingBarHtml()));
		ok("bar: the single stream in full + one group chip", (h.match(/class="np-chip /g) || []).length === 1 && h.includes('class="np-main ') && h.includes("Multi-stream 2") && h.includes('data-action="np-group"'));
		draw("now playing panel: multi-stream group", () => nowPlayingPanelHtml(S.collabs.g1));
		const panel = nowPlayingPanelHtml(S.collabs.g1);
		ok("panel: group head + both members with sound controls", panel.includes("collab-head") && panel.includes('data-action="collab-close"') && (panel.match(/class="stream-presentation"/g) || []).length === 2 && panel.includes("collab-volume"));
		S.collabs = {};
		S.sessions = { l1: mk("l1", { ipc: true, paused: false, volume: 80 }) };
		draw("now playing bar: live stream with controls", () => (h = nowPlayingBarHtml()));
		ok("bar live: play/pause, LIVE marker, mute, volume, no seek bar", h.includes('data-action="np-pause"') && h.includes("np-livemark") && h.includes('data-action="np-mute"') && h.includes('class="np-volume"') && !h.includes("np-seek"));
		S.sessions = { v1: mk("v1", { ipc: true, vod: true, duration: 3725, pos: 61, paused: true }) };
		draw("now playing bar: VOD with seek bar", () => (h = nowPlayingBarHtml()));
		ok("bar VOD: seek bar with the length, times, play icon while paused, no LIVE marker", h.includes('class="np-seek"') && h.includes('max="3725"') && h.includes("1:02:05") && h.includes("fa-play") && !h.includes("np-livemark"));
		ok("bar VOD: the position is not in the markup (updated in place)", !h.includes("1:01") && h.includes('value="0"'));
		S.sessions = { n1: mk("n1", { ipc: false }) };
		draw("now playing bar: non-mpv player", () => (h = nowPlayingBarHtml()));
		ok("bar non-mpv: no player controls, chat + stop stay", !h.includes("np-pause") && !h.includes("np-volume") && !h.includes("np-seek") && h.includes('data-action="session-chat"') && h.includes('data-action="close-session"'));
		S.sessions = {};
		ok("bar: empty with no sessions", nowPlayingBarHtml() === "");
		S.sessions = saveS; S.collabs = saveC; S.npGroup = saveG;
	}
	for (const [id] of SETTINGS_TABS) {
		route("settings", { tab: id });
		const out = (() => { try { S.route = { name: "settings", params: { tab: id } }; return drawPage("settings", { tab: id }); } catch (e) { return ""; } })();
		if (!/settings-row/.test(out) && !["channels", "about"].includes(id)) results.push({ name: "settings tab " + id + " has settings", ok: false, err: "the tab is empty (rows not found)" });
	}
	route("settings", { tab: "main" });                         // an old link still works
	const q = S.qualities; S.qualities = [];                    // opened before the qualities arrived
	route("settings", { tab: "streaming" }); S.qualities = q;
	S.settingsQuery = "key"; route("settings", { tab: "general" }); S.settingsQuery = "";
	// Settings as its own view: category list, rows without boxes, controls restyled, the unsaved-changes bar
	{
		const chkS = (name, cond) => results.push(cond ? { name, ok: true } : { name, ok: false, err: "not as expected" });
		const saveD = S.draft, saveQ = S.settingsQuery;
		S.settingsQuery = "";
		S.draft = deepCopy(S.settings);
		const draw = tab => { S.route = { name: "settings", params: { tab } }; return drawPage("settings", { tab }); };
		const gen = draw("general");
		chkS("settings: category list with every category", SETTINGS_CATS.every(([id]) => gen.includes('data-action="settings-tab" data-tab="' + id + '"')) && gen.includes('class="set-cats"'));
		chkS("settings: Close settings + search box", gen.includes('data-action="settings-close"') && gen.includes('id="settings-search"'));
		chkS("settings: the active category is marked", /set-cat active" data-action="settings-tab" data-tab="general"/.test(gen));
		const boxes = [];
		for (const [id] of SETTINGS_TABS) if (/<fieldset|<legend/.test(draw(id).replace(/<div id="settings-pass"[\\s\\S]*$/, ""))) boxes.push(id);
		chkS("settings: no fieldset / legend boxes in the topic tabs " + boxes.join(","), boxes.length === 0);
		chkS("settings: section headings and rows", gen.includes('class="set-sec-head"') && gen.includes('<section class="settings-row">'));
		chkS("settings: toggles are keyboard-usable (tabindex + role)", /class="check-box[^"]*"[^>]*tabindex="0" role="switch"/.test(draw("notifications")));
		chkS("settings: 2-4 choices are a segmented control", draw("appearance").includes('class="radio-buttons seg"'));
		chkS("settings: the old tab bar is gone", !gen.includes("sub-menu"));
		chkS("settings: Channels / About keep their body in the column", draw("channels").includes('id="settings-pass"') && draw("about").includes('id="settings-pass"') && !draw("about").includes("sub-menu"));
		chkS("settings: unsaved bar hidden while nothing changed", /class="settings-submit faded" id="settings-submit"/.test(gen) && gen.includes("You have unsaved changes"));
		S.draft = Object.assign(deepCopy(S.settings), { notify: !S.settings.notify });
		const dirty = draw("general");
		chkS("settings: unsaved bar shown after an edit, with Discard + Save", /class="settings-submit " id="settings-submit"/.test(dirty) && dirty.includes('data-action="settings-discard"') && dirty.includes('data-action="settings-apply"'));
		S.draft = deepCopy(S.settings);
		S.settingsQuery = "key";
		const found = draw("general");
		chkS("settings: search results grouped under the tab name, same rows", found.includes('class="set-tab-head"') && found.includes('<section class="settings-row">') && !/<fieldset/.test(found));
		S.settingsQuery = saveQ; S.draft = saveD;
	}
	route("channel", { id: "UCaaaaaaaaaaaaaaaaaaaaaa", tab: "streams" });
	route("profile", { key: "youtube:UCaaaaaaaaaaaaaaaaaaaaaa" });
	// the Posts page in every filter, and with an old-format feed only
	S.route = { name: "tweets", params: {} };
	for (const src of ["", "x", "yt", "media", "replies", "quotes", "members"]) { S.tweets.src = src; draw("Posts, filter: " + (src || "all"), () => drawPage("tweets", {})); }
	S.tweets.src = "";
	S.feed.open = Object.fromEntries(Object.keys(S.feedById || {}).map(k => [k, true]));   // every thread opened
	draw("Posts, threads opened", () => drawPage("tweets", {}));
	localStorage.setItem("postsSeenIds", JSON.stringify(["x1001"]));                        // a later visit: some posts are new
	S.feed.active = false; draw("Posts, with new posts since last visit", () => drawPage("tweets", {}));
	// the restore dialog (both steps) - drawn into S.modalOther
	if (typeof rsRender === "function") {
		S.rs = { step: "pick", sources: { folder: "C:/b", local: [{ path: "C:/b/x.zip", name: "x.zip", time: now - 60, size: 2048 }], drive: true },
			drive: [{ id: "abcdefghijk", name: "y.zip", time: now - 86400, size: 3 * 1048576 }], busy: "", error: "" };
		draw("restore dialog: pick", () => { rsRender(); return S.modalOther; });
		S.rs = { step: "what", busy: "", error: "Wrong backup password <x>", info: { ok: true, name: "x.zip", path: "C:/b/x.zip", date: now - 86400,
			groups: [{ id: "follows", label: "Follows & talents", summary: "312 followed channels", available: true }, { id: "logos", label: "Your own logos", summary: "", available: false }],
			keys_encrypted: true, has_keys: false, bad: ["talents.json (damaged)"], ignored: ["../evil"], versions: {} } };
		draw("restore dialog: what to restore", () => { rsRender(); return S.modalOther; });
		S.rs = null;
	}
	// the talent page: full / minimal / graduated / not followed, both tabs; the Posts page's state stays as it was
	if (ROUTES.talent) {
		const yt1 = "youtube:UCaaaaaaaaaaaaaaaaaaaaaa";
		const seenBefore = localStorage.getItem("postsSeenIds"), filtersBefore = JSON.stringify([S.tweets.src, S.tweets.org, S.tweets.talent]);
		const full = { main: yt1, keys: [yt1, "twitch:110059426"], followed: true, follows: [S.follows[0], S.follows[3]], graduated: null,
			profile: { name: "Usada Pekora", name_native: "兎田ぺこら", image: "https://img/art.png", catch: "peko", intro: "Hi peko", birthday: { month: 1, day: 12, src: "official" },
				debut: { date: "2019-07-17", src: "wiki" }, fields: [{ label: "Fan name", value: "Nousagi", src: "wiki" }, { label: "Site", value: "x", url: "https://x" }],
				hashtags: [{ tag: "#ぺこらいぶ", label: "streams" }], links: [{ label: "X", url: "https://x.com/usadapekora" }], official: "https://hololive.tv", wiki: "Usada Pekora" },
			profile_keys: [yt1], accounts: { x: "usadapekora", found: [] }, last_streamed: now - 86400 * 3,
			history: [{ key: "youtube:old1", provider: "youtube", video_id: "old1", channel_key: yt1, channel: "Pekora", title: "old <b>stream</b>", status: "ended", started_at: now - 86400 * 2, ended_at: now - 86400 * 2 + 3600 }] };
		const cases = [["full", full], ["minimal (no profile, no history)", { main: "youtube:UCbbbbbbbbbbbbbbbbbbbbbb", keys: ["youtube:UCbbbbbbbbbbbbbbbbbbbbbb"], followed: true, follows: [S.follows[1]], profile: null, profile_keys: [], graduated: null, accounts: { x: null, found: [] }, history: [], last_streamed: null }],
			["graduated", Object.assign({}, full, { graduated: "Graduated (2025-01-01)" })],
			["not followed any more", { main: "youtube:GONE", keys: ["youtube:GONE"], followed: false, follows: [], profile: null, profile_keys: [], graduated: null, accounts: { x: null, found: [] }, history: [], last_streamed: null }],
			["still loading", null]];
		for (const [label, data] of cases) {
			const key = data ? data.main : yt1;
			for (const tab of ["streams", "posts", "clips", "about"]) {
				S.tp = { key, data, loading: !data, postsAsked: true };
				S.route = { name: "talent", params: { key, tab } };
				draw("talent page (" + label + "), " + tab, () => drawPage("talent", { key, tab }));
			}
		}
		const view = (data, tab) => { S.tp = { key: data.main, data, loading: false, postsAsked: true }; S.route = { name: "talent", params: { key: data.main, tab } }; return drawPage("talent", { key: data.main, tab }); };
		const expect = (name, ok) => results.push(ok ? { name, ok: true } : { name, ok: false, err: "not as expected" });
		full.partners = [{ id: "UCmarine", name: "Marine <3", photo: "m.png", count: 3, key: "youtube:UCbbbbbbbbbbbbbbbbbbbbbb" }, { id: "UCguest", name: "Guest", photo: "", count: 1, key: null }];
		const about = view(full, "about"), streams = view(full, "streams"), grad = view(Object.assign({}, full, { graduated: "Graduated (2025-01-01)" }), "streams");
		expect("talent page shows profile facts + accounts", about.includes("Nousagi") && about.includes("Accounts") && about.includes("@usadapekora") && about.includes("Birthday"));
		expect("about: 'Streams often with' - followed partner opens their talent page, others YouTube, escaped",
			about.includes("Streams often with") && about.includes("Marine &lt;3") && about.includes("3 collabs")
			&& about.includes('data-key="youtube:UCbbbbbbbbbbbbbbbbbbbbbb"') && about.includes("youtube.com/channel/UCguest"));
		expect("header: a small crop of the official art that opens About", streams.includes('class="tp-art"') && streams.includes('data-tab="about"'));
		expect("talent page streams: past streams, escaped", streams.includes("old &lt;b&gt;stream") && !streams.includes("old <b>stream"));
		expect("talent page Now: live card + last streamed hidden while live", streams.includes("Live now"));
		expect("header: banner, round avatar, LIVE badge + Watch live button while live", streams.includes('class="tp-banner"') && streams.includes('class="tp-av"') && streams.includes("tp-livebadge") && streams.includes('class="btn btn-primary icon-and-text tp-watch"'));
		expect("header: org chip, @handle, oshi stars, Videos / Unfollow as buttons", streams.includes("tp-chip tp-group") && streams.includes('class="tp-handle"') && streams.includes("oshi-stars") && streams.includes('data-action="tp-unfollow"') && streams.includes('data-tab="videos"'));
		expect("tabs: underline tab bar with every tab id", ["streams", "videos", "posts", "clips", "about"].every(t => streams.includes('data-action="tp-tab" data-tab="' + t + '"')) && streams.includes('class="sub-menu tp-tabs"'));
		expect("streams tab: Live now is a big stream card, the Recent section is a card grid", streams.includes('class="content-list streams tp-livecard"') && streams.includes('class="content-list streams tp-recent"') && streams.includes("Recent"));
		S.monitor.streams.push({ key: "youtube:upx1", provider: "youtube", status: "upcoming", video_id: "upx1", channel_key: yt1, channel_id: "UCbbbbbbbbbbbbbbbbbbbbbb", channel: "Pekora", title: "Karaoke <i>soon</i>", scheduled_at: now + 7200, thumbnail: "up.jpg" });
		const withUp = view(full, "streams");
		S.monitor.streams.pop();
		expect("streams tab: Upcoming list - thumbnail, escaped title, time", withUp.includes('class="tp-up"') && withUp.includes("Karaoke &lt;i&gt;soon&lt;/i&gt;") && withUp.includes('src="up.jpg"') && withUp.includes("tp-uplist"));
		expect("graduated: the graduation shown, no 'Next stream' countdown", grad.includes("Graduated (2025-01-01)") && !grad.includes("Next stream"));
		// Posts tab: only their posts, plain (no unseen marks / divider even when the Posts page has new ones), own filter
		localStorage.setItem("postsSeenIds", JSON.stringify(["x900"]));          // the Posts page has unseen posts now
		const seenNow = localStorage.getItem("postsSeenIds");
		S.tp = { key: yt1, data: full, loading: false, postsAsked: true, posts: null };
		S.route = { name: "talent", params: { key: yt1, tab: "posts" } };
		let po = drawPage("talent", { key: yt1, tab: "posts" });
		expect("posts tab: only this talent's posts", po.includes('data-id="x1002"') && po.includes('data-id="yp2"') && !po.includes('data-id="x900"') && !po.includes('data-id="yp1"'));
		expect("posts tab: no unseen marks / 'Where you left off'", !po.includes("fd-unseen") && !po.includes("Where you left off"));
		S.tp.posts = { src: "x", shown: 40 };
		po = drawPage("talent", { key: yt1, tab: "posts" });
		expect("posts tab: Tweets filter", po.includes('data-id="x1002"') && !po.includes('data-id="yp2"'));
		expect("posts tab: the Posts page's seen ids untouched", localStorage.getItem("postsSeenIds") === seenNow);
		if (seenBefore === null) localStorage.removeItem("postsSeenIds"); else localStorage.setItem("postsSeenIds", seenBefore);   // the test's own change undone
		// About > Outfits: tiles, New badge, 3D folded, the About-tab dot; a new-outfit card in Posts
		const withOutfits = Object.assign({}, full, { outfits: { page: "Usada Pekora", source: "Hololive Fan Wiki", page_url: "https://hololive.wiki/wiki/Usada_Pekora",
			outfits: [{ file: "a.png", name: "Main full body", artist: "Yuuki Hagure", model3d: false, url: "https://img/a.png", thumb: "https://thumb/a.png", first_seen: now - 86400 * 400 },
				{ file: "b.png", name: "Fifth <b>full</b> body", artist: "", model3d: false, url: "https://img/b.png", thumb: "https://thumb/b.png", first_seen: now - 3600 },
				{ file: "c.png", name: "Main 3D Model", artist: "", model3d: true, url: "https://img/c.png", thumb: "", first_seen: now - 86400 * 400 }] } });
		localStorage.setItem("outfitsSeen", "[]");
		const ab = view(withOutfits, "about"), st2 = view(withOutfits, "streams");
		expect("about: outfits shown, escaped, the new one badged, 3D folded", ab.includes("Outfits") && ab.includes("Fifth &lt;b&gt;full&lt;/b&gt; body")
			&& (ab.match(/tp-new/g) || []).length === 1 && ab.includes("3D model (1)") && ab.includes("Hololive Fan Wiki"));
		expect("a dot on the About tab while there's an unseen new outfit", st2.includes("tp-dot"));
		S.tweets.outfits = [{ page: "Usada Pekora", key: yt1, talent: "Pekora", file: "b.png", name: "Fifth full body", artist: "Yuuki", thumb: "https://thumb/b.png", url: "https://img/b.png", time: now - 60 }];
		S.route = { name: "tweets", params: {} };
		const feedOut = drawPage("tweets", {});
		expect("Posts: a new-outfit card that opens the talent page", feedOut.includes("New outfit") && feedOut.includes('data-action="open-talent"') && feedOut.includes("https://thumb/b.png"));
		S.tweets.outfits = [];
		// getting there (step 5): a followed talent's name -> the talent page; a guest -> as before; right-click
		const seenAtStart5 = localStorage.getItem("postsSeenIds"), activeAtStart5 = S.feed.active;
		S.feed.active = false;                                                  // navigating away from Posts records "seen" (that's the Posts page's job)
		const fakeEl = key => ({ dataset: {}, closest: sel => sel === "[data-key]" ? { dataset: { key } } : null });
		S.monitor.streams.push({ key: "youtube:guest1", provider: "youtube", status: "live", video_id: "guest1", channel_key: "youtube:UCguestguestguestguestgu",
			channel_id: "UCguestguestguestguestgu", channel: "Guest", title: "collab", url: "https://www.youtube.com/watch?v=guest1" });
		S.route = { name: "user.followedStreams", params: {} };
		ACTIONS["open-channel"](fakeEl("youtube:vid1"));
		expect("stream card name (followed talent) -> talent page", S.route.name === "talent" && S.route.params.key === yt1);
		S.route = { name: "user.followedStreams", params: {} };
		ACTIONS["open-channel"](fakeEl("youtube:guest1"));
		expect("stream card name (not followed, a guest) -> their talent page, Videos tab", S.route.name === "talent" && S.route.params.key === "youtube:UCguestguestguestguestgu" && S.route.params.tab === "videos");
		draw("talent page, Videos tab (old channel page link)", () => drawPage("talent", S.route.params));
		S.monitor.streams.pop();
		const menu = talentMenuItems(yt1, "Pekora");
		expect("right-click: 'Open talent page' for a followed talent", menu.some(m => m && m.label === "Open talent page"));
		const keepSeen = localStorage.getItem("postsSeenIds");                 // drawing the Posts page itself may record "seen"
		S.route = { name: "tweets", params: {} };
		const fo = drawPage("tweets", {});
		expect("Posts: author name + avatar open the talent page", /class="fd-name" data-action="open-talent"/.test(fo));
		expect("Posts: source chips are .fchip chips, posts keep li.fd-item[data-id] in ul.fd-list", fo.includes('class="fchip src-') && fo.includes('data-action="tw-src"') && /<ul class="fd-list"[^>]*>[^]*<li class="fd-item[^"]*" data-id=/.test(fo));
		if (seenAtStart5 === null) localStorage.removeItem("postsSeenIds"); else localStorage.setItem("postsSeenIds", seenAtStart5);
		S.feed.active = activeAtStart5;
		// Clips & songs tab: setlists (jump links), fan clips, own clip channel, collabs; no key note
		S.tp = { key: yt1, data: full, loading: false, postsAsked: true, media: { key: yt1, loading: false, data: { holodex: true, error: "",
			setlists: [{ video_id: "k1", title: "Karaoke <b>", date: now - 86400, songs: [{ name: "Song <i>", artist: "Artist", start: 754, end: 900 }] }],
			clips: [{ video_id: "c1", title: "funny [ENG SUB]", channel: "Clipper", duration: 125, date: now - 3600, thumb: "t.jpg" }],
			own: [{ channel_id: "UCv", channel: "Peko VODs", videos: [{ video_id: "v1", title: "VOD 1", date: now - 7200, thumb: "v.jpg" }] }],
			collabs: [{ video_id: "x1", title: "collab", channel: "Marine", date: now - 9000, thumb: "x.jpg" }] } } };
		S.route = { name: "talent", params: { key: yt1, tab: "clips" } };
		const cl = drawPage("talent", { key: yt1, tab: "clips" });
		expect("clips tab: setlist songs jump to their time, escaped", cl.includes('data-start="754"') && cl.includes("12:34") && cl.includes("Song &lt;i&gt;") && cl.includes("Karaoke &lt;b&gt;"));
		expect("clips tab: fan clips, own clip channel, collabs", cl.includes("Fan clips") && cl.includes("Peko VODs") && cl.includes("Collabs") && cl.includes("2:05"));
		S.tp.media = { key: yt1, loading: false, data: { holodex: false, error: "", setlists: [], clips: [], own: [], collabs: [] } };
		const nk = drawPage("talent", { key: yt1, tab: "clips" });
		expect("clips tab without a Holodex key: says where to add it", nk.includes("add your Holodex key"));
		// Streams tab: account chips, filter, 30 at a time, summary, day headers
		const many = Object.assign({}, full, { history: Array.from({ length: 45 }, (_, i) => ({ key: "youtube:h" + i, provider: i % 3 ? "youtube" : "twitch",
			video_id: "h" + i, channel_key: i % 3 ? yt1 : "twitch:110059426", channel: "Pekora", title: "stream " + i, status: "ended",
			started_at: now - 86400 - i * 40000, ended_at: now - 86400 - i * 40000 + 7200 })) });
		S.tp = { key: yt1, data: many, loading: false, postsAsked: true, streams: null };
		S.route = { name: "talent", params: { key: yt1, tab: "streams" } };
		let out = drawPage("talent", { key: yt1, tab: "streams" });
		expect("streams tab: account chips for a multi-account talent", out.includes("All accounts") && out.includes('data-key="twitch:110059426"'));
		expect("streams tab: 30 at first + 'Show 15 more'", (out.match(/data-key="youtube:h[0-9]+"/g) || []).length === 30 && out.includes("Show 15 more"));
		expect("streams tab: summary (count + hours)", out.includes("45 streams in the last 60 days") && out.includes("90 h live"));
		expect("streams tab: day headers", out.includes('class="tp-day"'));
		S.tp.streams = { only: "twitch:110059426", shown: 30 };
		out = drawPage("talent", { key: yt1, tab: "streams" });
		expect("streams tab: filtered to one account", out.includes("15 streams in the last 60 days") && !out.includes('data-key="youtube:h1"'));
		S.tp.streams = { only: "", shown: 60 };
		out = drawPage("talent", { key: yt1, tab: "streams" });
		expect("streams tab: 'Show more' adds the rest", (out.match(/data-key="youtube:h[0-9]+"/g) || []).length === 45 && !out.includes("more</button>"));
		S.tp = { key: "twitch:110059426", data: full, loading: false, postsAsked: true };
		S.route = { name: "talent", params: { key: "twitch:110059426" } };
		const viaAlias = drawPage("talent", { key: "twitch:110059426" });
		expect("opened from another channel of the talent: same talent", viaAlias.includes("Usada Pekora"));
		S.tp = { key: yt1, data: full, loading: false, postsAsked: true };
		draw("old profile link -> talent page", () => { const out = drawPage("profile", { key: yt1 }); if (S.route.name !== "talent") throw new Error("not the talent page"); return out; });
		const same = localStorage.getItem("postsSeenIds") === seenBefore && JSON.stringify([S.tweets.src, S.tweets.org, S.tweets.talent]) === filtersBefore;
		results.push(same ? { name: "the Posts page's seen markers / filters untouched by the talent page", ok: true }
			: { name: "the Posts page's seen markers / filters untouched by the talent page", ok: false, err: "changed" });
	}
	// oshi (js/oshi.js): My day with / without oshi, stars, badges, pinning, filters
	if (ROUTES.myday) {
		const yt1 = "youtube:UCaaaaaaaaaaaaaaaaaaaaaa", yt2 = "youtube:UCbbbbbbbbbbbbbbbbbbbbbb";
		const expectO = (name, ok) => results.push(ok ? { name, ok: true } : { name, ok: false, err: "not as expected" });
		S.oshi = {}; S.myday = { dates: [], at: Date.now() };
		S.route = { name: "myday", params: {} };
		let md = drawPage("myday", {});
		expectO("My day without oshi: a hint to star them", md.includes("Star your oshi") && !md.includes("Live now"));
		S.oshi = { [yt2]: 3, [yt1]: 1 };
		const dk = new Date(); const todayKey = dk.getFullYear() + "-" + String(dk.getMonth() + 1).padStart(2, "0") + "-" + String(dk.getDate()).padStart(2, "0");
		S.myday = { dates: [{ key: yt1, name: "Pekora <x>", kind: "birthday", date: todayKey, years: 0 }], at: Date.now() };
		md = drawPage("myday", {});
			expectO("Home: your oshi (live first), birthdays today (escaped)", md.indexOf("Pekora Ch.") < md.indexOf("Kronii Ch.") && md.includes("Pekora &lt;x&gt;") && md.includes("TODAY"));

			expectO("Home: hero, oshi cards, sidebar boxes, date rows", md.includes('class="hm-hero"') && md.includes("hm-oshis") && md.includes("hm-side") && md.includes("hm-date"));

		draw("My day", () => drawPage("myday", {}));
		// Home (Today) is its own page now - no Live tabs on it
		S.route = { name: "myday", params: {} };
		const homePg = drawPage("myday", {});
			expectO("Home: greeting as the title, no Live tab bar", homePg.includes("<h2>Good ") && !homePg.includes('data-route="user.followedUpcoming"'));
			homeChecks(expectO, now);
		// the Live tabs: one header with a tab bar on the three Live routes, counts after the provider filter
		const cnt = liveCounts();
		for (const [route, label] of [["user.followedStreams", "Live"], ["user.followedUpcoming", "Upcoming"], ["live.big", "Big events"]]) {
			S.route = { name: route, params: {} };
			const pg = drawPage(route, {});
			const tabs = (pg.match(/<li class="[^"]*" data-action="goto" data-route="[^"]+"/g) || []);
			expectO("Live tabs on " + route + ": 3 tabs, this one active", tabs.length === 3 && pg.includes('class="active" data-action="goto" data-route="' + route + '"') && pg.includes("<h2>Live"));
			expectO("Live tabs on " + route + ": counts", pg.includes("Live <small>" + cnt.live + "</small>") && pg.includes("Upcoming <small>" + cnt.up + "</small>") && pg.includes("Big events <small>" + cnt.big + "</small>"));
		}
		S.route = { name: "live.big", params: {} };
		const bigPg = drawPage("live.big", {});
		expectO("Big events tab: big streams as cards (live first), at least one", cnt.big > 0 && (bigPg.match(/<li class="stream/g) || bigPg.match(/data-key="/g) || []).length >= cnt.big);
		expectO("Upcoming has no big strip any more", !drawPage("user.followedUpcoming", {}).includes("big-strip"));
		draw("Big events", () => drawPage("live.big", {}));
		S.route = { name: "myday", params: {} };
		S.tp = { key: yt1, data: null, loading: true, postsAsked: true };
		S.route = { name: "talent", params: { key: yt1 } };
		const head = drawPage("talent", { key: yt1 });
		expectO("talent page header: the star control", head.includes('data-action="oshi-set"') && (head.match(/fa-star"/g) || []).length >= 1);
		const card = streamItem(S.monitor.streams[0]);
		expectO("stream card: oshi star badge", card.includes("oshi-badge"));
		expectO("stream card: oshi stars sit in the meta line slot", card.includes('class="sc-stars"><i class="fa fa-star oshi-badge'));
		expectO("stream card: org chip for a company talent (hololive from the wiki)", card.indexOf("org-chip") > card.indexOf('class="sc-org"') && card.indexOf('class="sc-org"') > card.indexOf('class="sc-meta"'));
		const kcard = streamItem(S.monitor.streams.find(s => s.flags && s.flags.karaoke));
		expectO("stream card: karaoke + big event pills on the thumbnail, glow class", kcard.indexOf("flag-pill karaoke") > kcard.indexOf('class="sc-pills"') && kcard.indexOf("flag-pill karaoke") < kcard.indexOf('class="sc-info"') && kcard.includes("flag-pill big") && kcard.includes("big-event"));
		expectO("stream card: collab people in the extra row", (c2 => c2.indexOf("collab-strip") > c2.indexOf('class="sc-extra"'))(streamItem(S.monitor.streams.find(s => s.video_id === "vid2"))));
		expectO("stream card: no old band / header markup", !card.includes("org-band") && !card.includes("<header>") && card.includes('data-context="stream"') && card.includes('data-action="launch"') && card.includes('data-action="open-channel"'));
		const pickBefore = S.collabSel;
		S.collabSel = { active: true, keys: [S.monitor.streams[0].key], addTo: null };
		const pcard = streamItem(S.monitor.streams[0]);
		expectO("stream card: collab pick mark + picked class", pcard.includes("collab-pick picked") && pcard.includes('class="pick-mark"'));
		S.collabSel = pickBefore;
		S.route = { name: "user.followedStreams", params: {} };
		S.tagFilter = "flag:karaoke";
		const chips = drawPage("user.followedStreams", {});
		S.tagFilter = "";
		expectO("chip row: All + the old select is gone", chips.includes('class="chip-row"') && chips.includes('data-action="chip-all"') && !chips.includes("tag-select"));
		expectO("chip row: the Oshi chip (flag:oshi)", chips.includes('data-value="flag:oshi"'));
		expectO("chip row: the chosen flag is on", chips.includes('fchip tag on" data-action="tag-filter" data-value="flag:karaoke"'));
		expectO("chip row: provider chips", chips.includes('data-action="set-filter" data-value="youtube"'));
		S.route = { name: "user.followedStreams", params: {} };
		const order = pinStreams(S.monitor.streams.filter(s => s.status === "live"));
		expectO("Followed streams: oshi first", order[0].channel_key === yt1);
		const menu = talentMenuItems(yt2, "Kronii");
		expectO("right-click: oshi star choices", menu.some(m => m && m.label === "Oshi ★") && menu.some(m => m && m.label === "Not an oshi"));
		const keepSeen = localStorage.getItem("postsSeenIds"), act = S.feed.active;
		S.route = { name: "tweets", params: {} };
		const fo = drawPage("tweets", {});
		expectO("Posts: an Oshi chip", fo.includes('data-src="oshi"'));
		if (keepSeen === null) localStorage.removeItem("postsSeenIds"); else localStorage.setItem("postsSeenIds", keepSeen);
		S.feed.active = act;
		S.tagFilter = "flag:oshi";
		expectO("stream filter: '★ Oshi' keeps only oshi streams", filtered(S.monitor.streams).every(s => [yt1, yt2].includes(s.channel_key)));
		S.tagFilter = "";
		// multi-stream shortcuts (js/multiview.js)
		if (typeof openMultiview === "function") {
			S.settings.twitch_click = "streamlink";
			S.oshi = { [yt1]: 1, "twitch:110059426": 3 };
			S.route = { name: "user.followedStreams", params: {} };
			expectO("Followed streams: 'Watch my live oshi (2)'", collabButton().includes("Watch my live oshi (2)"));
			S.route = { name: "myday", params: {} };
			const mdBtn = drawPage("myday", {});
				expectO("Home: 'Watch my live oshi' sits in the tools row above the hero", mdBtn.includes("Watch my live oshi (2)") && mdBtn.indexOf("Watch my live oshi (2)") < mdBtn.indexOf('class="hm-hero"'));
			S.route = { name: "user.followedStreams", params: {} };
			S.modalOther = null; S.collabDlg = null;
			ACTIONS["mv-oshi"]();
			expectO("live oshi together: the dialog opens with both, sound on the most-starred", (S.modalOther || "").includes("Watch together")
				&& S.collabSel.keys.length === 2 && S.collabDlg.sound[0] === "twitch:bao");
			localStorage.setItem("multiviewSetup", JSON.stringify({ 2: { layout: "grid", quality: "720p", chat: "none", follow: true, glued: false } }));
			S.collabDlg = null; ACTIONS["mv-oshi"]();
			expectO("remembered setup for 2 streams is the default", S.collabDlg.layout === "grid" && S.collabDlg.quality === "720p" && S.collabDlg.glued === false);
			S.collabDlg.layout = "main_stack";
			ACTIONS["collab-go"]();
			expectO("starting it remembers the setup", (JSON.parse(localStorage.getItem("multiviewSetup") || "{}")[2] || {}).layout === "main_stack");
			localStorage.removeItem("multiviewSetup");
			// a collab: two live POVs that mention each other -> right-click 'Watch all POVs together'
			const pov2 = Object.assign({}, S.monitor.streams[0], { key: "youtube:vidK", video_id: "vidK", channel_key: yt2, channel_id: "UCbbbbbbbbbbbbbbbbbbbbbb", channel: "Kronii Ch.", scheduled_at: S.monitor.streams[0].scheduled_at });
			S.monitor.streams.push(pov2);
			S.tags.mentions = Object.assign({}, S.tags.mentions, { vid1: [["UCbbbbbbbbbbbbbbbbbbbbbb", "Kronii", ""]], vidK: [["UCaaaaaaaaaaaaaaaaaaaaaa", "Pekora", ""]] });
			if (typeof _collabGroups !== "undefined") _collabGroups.at = 0;
			const povMenu = talentMenuItems(yt1, "Pekora");
			expectO("right-click a collab POV: 'Watch all POVs together (2)'", povMenu.some(m => m && (m.label || "").includes("Watch all POVs together (2)")));
			S.monitor.streams.pop();
			S.tp = { key: yt1, data: null, loading: true, postsAsked: true };
			S.route = { name: "talent", params: { key: yt1 } };
			const tpg = drawPage("talent", { key: yt1 });
			expectO("live talent page: 'Watch with...'", tpg.includes('data-action="mv-with"'));
			resetCollabSel(); S.modalOther = null;
		}
		S.oshi = {};
	}
	// right-click menu order (talentMenuItems hooks, in load order): "Watch all POVs" first, then "Open talent page"
	if (typeof mvPovsOf === "function" && typeof talentKeyFor === "function") {
		const povsBefore = mvPovsOf;
		mvPovsOf = () => [{ key: "p1", channel_key: "x:1" }, { key: "p2", channel_key: "x:2" }];
		try {
			const key = S.follows.map(f => f.provider + ":" + f.id).find(k => talentKeyFor(k));
			const labels = key ? talentMenuItems(key, "n").filter(i => i !== "-").map(i => i.label) : [];
			const ok = labels[0] && labels[0].startsWith("Watch all POVs") && labels[1] === "Open talent page";
			results.push(ok ? { name: "right-click menu order", ok: true } : { name: "right-click menu order", ok: false, err: JSON.stringify(labels.slice(0, 3)) });
		} finally { mvPovsOf = povsBefore; }
	}
	// Talents list: oshi stars + "Oshi only"; a settings cog on Live / Upcoming / Talents / Posts / My day
	// many group chips fold behind a 'Groups (N)' toggle; a picked group stays visible (2.8.4)
	{
		const ok = (name, cond) => results.push(cond ? { name, ok: true } : { name, ok: false, err: "not as expected" });
		const keepT = tagFilterControl;
		tagFilterControl = () => '<option value="org:x">Org: Hololive</option>' + [1, 2, 3, 4, 5, 6, 7, 8].map(i => '<option value="group:g' + i + '"' + (i === 3 ? ' selected' : '') + '>Group: Hololive G' + i + '</option>').join("");
		localStorage.removeItem("chipGroupsOpen");
		const shut = filterChipsBase();
		ok("tag wall: 8 groups fold behind 'Groups 8', only the picked one shows", shut.includes('data-action="chips-groups"') && shut.includes("<small>8</small>") && shut.includes('data-value="group:g3"') && !shut.includes('data-value="group:g5"') && shut.includes('data-value="org:x"'));
		ACTIONS["chips-groups"]();
		const open = filterChipsBase();
		ok("tag wall: opened (remembered) shows all groups", open.includes('data-value="group:g5"') && open.includes('aria-expanded="true"') && lsGet("chipGroupsOpen", false) === true);
		localStorage.removeItem("chipGroupsOpen");
		tagFilterControl = () => '<option value="group:a">Group: A</option><option value="group:b">Group: B</option>';
		ok("tag wall: a few groups stay in the row, no toggle", !filterChipsBase().includes("chips-groups") && filterChipsBase().includes('data-value="group:b"'));
		tagFilterControl = keepT;
	}
	// logos are optional (not in the repository): without the files, text names / Font Awesome icons instead
	{
		const ok = (name, cond) => results.push(cond ? { name, ok: true } : { name, ok: false, err: "not as expected" });
		const keep = S.logoFiles;
		S.logoFiles = { orgs: [], groups: [], platforms: [] };
		const live = drawPage("user.followedStreams", {});
		const g = { org: "Hololive", label: "Myth", value: "English -Myth-", key: "x" };
		ok("no logo files: no company / platform images, group name instead of its logo, X gets an icon",
			!live.includes("img/orgs/") && !live.includes("img/platforms/") && groupLogo(g) === null && platIcon("x").includes("fa-twitter") && platIcon("kick").includes("fa-"));
		S.logoFiles = { orgs: ["hololive.svg"], groups: [], platforms: ["kick.png"] };
		ok("logo files present: they're used", hasLogo("orgs", "hololive.svg") && platIcon("kick").includes("img/platforms/kick.png") && !hasLogo("orgs", "voms.png"));
		S.logoFiles = keep;
	}
	// the list pages redraw on a 'monitor' update only when what they show changed (2.8.3)
	{
		const ok = (name, cond) => results.push(cond ? { name, ok: true } : { name, ok: false, err: "not as expected" });
		const m = { streams: [{ key: "a", status: "live", viewers: 10 }], channel_status: { x: "live" }, error: "", mode: "api", checking: false, last_check: 1000, percent: 0, steps: [] };
		const tick = Object.assign({}, m, { percent: 40, steps: [{ id: "feeds" }], progress: [1] });
		const newer = Object.assign({}, m, { streams: [{ key: "a", status: "live", viewers: 12 }] });
		ok("monitor: progress ticks don't count as a change, new data does", monitorSig(m) === monitorSig(tick) && monitorSig(m) !== monitorSig(newer) && monitorSig(m) !== monitorSig(Object.assign({}, m, { last_check: 1000 + 700 })));
	}
	// the Posts feed redraws only when what it shows changed (2.8.2)
	{
		const ok = (name, cond) => results.push(cond ? { name, ok: true } : { name, ok: false, err: "not as expected" });
		const keep = { list: S.tweets.list, posts: S.tweets.posts, sig: S.feed.sig, pending: S.feed.pending, route: S.route };
		S.route = { name: "myday", params: {} };
		const d1 = { list: [{ id: "1" }, { id: "2" }], posts: [{ id: "p" }], activity: {}, pactivity: {}, n: 0 };
		S.feed.sig = null;
		const a = feedData(d1), b = feedData(Object.assign({}, d1)), c = feedData(Object.assign({}, d1, { list: [{ id: "3" }, { id: "1" }, { id: "2" }] }));
		ok("feed: new data -> redraw, the same posts again -> no redraw, a new tweet -> redraw", a === true && b === false && c === true);
		S.tweets.list = keep.list; S.tweets.posts = keep.posts; S.feed.sig = keep.sig; S.feed.pending = keep.pending; S.route = keep.route;
	}
	// the Talents list's search box (2.8.1, backlog 22)
	{
		const ok = (name, cond) => results.push(cond ? { name, ok: true } : { name, ok: false, err: "not as expected" });
		const keepQ = S.talentQuery, keepR = S.route, keepG = S.channelGroups;
		S.route = { name: "user.followedChannels", params: {} };
		S.talentQuery = "";
		const all = drawPage("user.followedChannels", {});
		draw("talents list with the search box", () => all);
		const n = h => (h.match(/class="channel-item/g) || []).length;
		ok("talents search: the box is there, nothing filtered when empty", all.includes('id="talent-search"') && all.includes('id="tl-body"') && !all.includes("tl-matches"));
		const byName = talentsBody(talentsList()), one = (S.talentQuery = "kronii", talentsBody(talentsList()));
		ok("talents search: by name", n(one) === 1 && one.includes("Kronii") && one.includes("tl-matches") && n(one) < n(byName));
		S.talentQuery = "@usadapekora";
		ok("talents search: by @handle (with or without the @)", n(talentsBody(talentsList())) === 1 && (S.talentQuery = "usadapekora", n(talentsBody(talentsList())) === 1));
		S.talentQuery = "ぺこら";
		ok("talents search: Japanese names", n(talentsBody(talentsList())) === 1);
		S.talentQuery = "zzznotthere";
		const none = talentsBody(talentsList());
		ok("talents search: no match says so (escaped)", none.includes("No talent matches") && (S.talentQuery = "<b>", talentsBody(talentsList()).includes("&lt;b&gt;")));
		const pek = S.follows[0], g = channelGroup(pek.id);
		if (g) { S.talentQuery = g.label.split(" ")[0]; ok("talents search: by group / company", n(talentsBody(talentsList())) >= 1); }
		S.channelGroups = true; S.talentQuery = "kronii";
		ok("talents search: works in the grouped view too", n(talentsBody(talentsList())) === 1);
		ok("talents search: group headings can't be folded while searching", talentsBody(talentsList()).includes(" disabled ") && !talentsBody(talentsList()).includes("toggle-talent-group"));
		S.talentQuery = keepQ; S.route = keepR; S.channelGroups = keepG;
	}
	if (typeof talentKeyFor === "function" && typeof settingsCog === "function") {
		const key = S.follows.map(f => f.provider + ":" + f.id).find(k => talentKeyFor(k));
		const oshiBefore = S.oshi;
		S.oshi = key ? { [talentKeyFor(key)]: 2 } : {};
		S.route = { name: "user.followedChannels", params: {} };
		const tl = drawPage("user.followedChannels", {});
		results.push(tl.includes("ci-oshi") && tl.includes('data-action="oshi-only"') ? { name: "talents: oshi stars + Oshi only", ok: true } : { name: "talents: oshi stars + Oshi only", ok: false, err: "missing" });
		S.oshiOnly = true;
		const only = drawPage("user.followedChannels", {});
		S.route = { name: "user.followedStreams", params: {} };
		const streamsAll = filtered(S.monitor.streams).length, streamsBefore = S.monitor.streams.length;
		S.oshiOnly = false;
		results.push(streamsAll === streamsBefore || S.filter !== "all" ? { name: "Oshi only stays on the Talents list", ok: true } : { name: "Oshi only stays on the Talents list", ok: false, err: "Streams filtered too" });
		results.push((only.match(/class="channel-item/g) || []).length < (tl.match(/class="channel-item/g) || []).length || !key
			? { name: "talents: Oshi only filters", ok: true } : { name: "talents: Oshi only filters", ok: false, err: "nothing filtered" });
		// the Talents list as one line per talent: every hook's information in its column, column sort, folding, search keeps the card
		{
			const yt1 = "youtube:UCaaaaaaaaaaaaaaaaaaaaaa", yt2 = "youtube:UCbbbbbbbbbbbbbbbbbbbbbb";
			const keep = { g: S.graduated, l: S.talentLogos, tm: S.talentMap, tg: S.talentGroups, ta: S.talentAccounts, cg: S.channelGroups, cs: S.channelSort, cr: S.channelSortRev, fold: S._tgFolded, on: S.oshiOnly, route: S.route, oshi: S.oshi };
			const T = (name, cond) => results.push(cond ? { name: "talents row: " + name, ok: true } : { name: "talents row: " + name, ok: false, err: "not as expected" });
			const names = html => [...html.matchAll(/<li class="channel-item[^>]*?data-name="([^"]*)"/g)].map(m => m[1]);
			const redraw = () => { S.route = { name: "user.followedChannels", params: {} }; return drawPage("user.followedChannels", {}); };
			try {
				S.route = { name: "user.followedChannels", params: {} };
				S.oshiOnly = false; S.channelGroups = false; S.channelSort = "status"; S.channelSortRev = false; S._tgFolded = new Set();
				S.oshi = { [yt1]: 2 };
				S.graduated = { [yt2]: "Graduated (2025-01-01)" };
				S.talentLogos = { [yt1]: { src: "logo-pekora.png", light: false } };
				S.talentGroups = { [yt1]: [yt1, "twitch:110059426"] }; S.talentMap = { [yt1]: yt1, "twitch:110059426": yt1 };
				S.talentAccounts = { x: { [yt1]: "usadapekora" }, found: [{ provider: "kick", key: "kick:found1", from_key: yt1, handle: "found1", url: "https://kick.com/found1" }] };
				const page = redraw();
				const row = n => (page.split("<li ").find(x => x.includes('data-name="' + n + '"')) || "");
				const pek = row("Pekora Ch. 兎田ぺこら"), kro = row("Kronii Ch."), vod = row("Bao The Whale VODs");
				T("column headers (Name / Company / Status / Followed since) drive the sort", ["name", "company", "status", "added"].every(k => page.includes('data-action="channel-sort" data-sort="' + k + '"')) && !page.includes("cycle-channel-sort"));
				T("one line with the six cells + the context-menu data", ["cr-name", "cr-co", "cr-status", "cr-since", "cr-accs", "cr-oshi"].every(c => pek.includes('class="' + c)) && pek.includes('data-context="channel"') && pek.includes('data-handle="@usadapekora"') && pek.includes('data-action="open-channel"') && pek.includes('tabindex="0"'));
				T("company + generation in the Company column (also with grouping off)", pek.includes("Hololive") && pek.includes("JP 3rd gen"));
				T("live: red ring, LIVE pill, uptime, title", pek.includes("live-ring") && pek.includes("cr-live") && pek.includes("cr-uptime") && pek.includes("Minecraft"));
				T("not checked yet", vod.includes("Not checked yet"));
				T("followed since: month + year, Imported without a date", /cr-since" title="[^"]*">[A-Za-z]{3,}\\.? \\d{4}</.test(pek) && /cr-since"[^>]*>Imported</.test(vod));
				T("talent logo replaces the name text", /<a data-action="open-channel"><img class="talent-logo/.test(pek) && pek.includes("logo-pekora.png"));
				T("graduated: dimmed row + Graduated in the status cell", kro.includes("is-grad") && kro.includes("grad-badge") && !pek.includes("grad-badge"));
				T("linked channel, X account and found account as icons", pek.includes('data-action="tp-open" data-key="twitch:110059426"') && pek.includes("https://x.com/usadapekora") && pek.includes('data-action="nc-follow" data-key="kick:found1"') && !pek.includes("talent-platforms"));
				T("oshi stars sit in the oshi cell", /class="cr-oshi"><span class="ci-oshi/.test(pek) && pek.includes('data-action="oshi-set"'));
				// column sort: a click sorts, the same click again reverses; the arrow follows
				const click = k => { try { ACTIONS["channel-sort"]({ dataset: { sort: k } }); } catch (e) { S.channelSort === k ? S.channelSortRev = !S.channelSortRev : (S.channelSort = k, S.channelSortRev = false); } return redraw(); };
				const byName = click("name"), nameRev = click("name");
				T("sort by name, again = reverse, arrow", S.channelSort === "name" && JSON.stringify(names(byName)) === JSON.stringify(names(byName).slice().sort((a, b) => a.localeCompare(b))) && JSON.stringify(names(nameRev)) === JSON.stringify(names(byName).slice().reverse()) && /ch-name on[^>]*>Name<i class="fa fa-caret-down"/.test(nameRev) && /ch-name on[^>]*>Name<i class="fa fa-caret-up"/.test(byName));
				const byAdded = click("added");
				T("sort by followed since: newest first, arrow down", names(byAdded).indexOf("Kronii Ch.") < names(byAdded).indexOf("Pekora Ch. 兎田ぺこら") && /ch-added on[^>]*>Followed since<i class="fa fa-caret-down"/.test(byAdded));
				const byCo = click("company");
				T("sort by company + status keep the same talents", S.channelSort === "company" && names(byCo).length === names(byAdded).length && names(click("status"))[0] !== undefined);
				// folding
				S.channelGroups = true; S.channelSort = "status"; S.channelSortRev = false;
				const open = redraw(), rows = (open.match(/<li class="channel-item/g) || []).length;
				const id = (open.match(/data-action="toggle-talent-group" data-id="([^"]*)"/) || [])[1];
				T("grouped: one heading per company + generation with a count and a caret", /class="tg-btn"[^>]*aria-expanded="true"/.test(open) && open.includes("fa-caret-down") && /<small>\\d+<\\/small>/.test(open) && rows > 0 && !!id);
				if (id) {
					const idDec = id.replace(/&amp;/g, "&").replace(/&#39;/g, "'").replace(/&quot;/g, '"');
					ACTIONS["toggle-talent-group"]({ dataset: { id: idDec } });
					const shut = redraw(), rowsShut = (shut.match(/<li class="channel-item/g) || []).length;
					T("fold hides that group's rows, keeps the heading + count", rowsShut < rows && /aria-expanded="false"/.test(shut) && shut.includes("fa-caret-right"));
					T("fold is remembered in localStorage talentGroupsFolded", typeof localStorage === "undefined" || (localStorage.getItem("talentGroupsFolded") || "").includes(idDec.split("|")[0]));
					ACTIONS["toggle-talent-group"]({ dataset: { id: idDec } });
					T("unfold shows the rows again", (redraw().match(/<li class="channel-item/g) || []).length === rows);
				}
				const card = channelItem(S.follows[0], { search: true, description: "d" });
				T("search results keep the card layout (header, Follow / Unfollow)", !card.includes("channel-row") && card.includes("<header>") && /data-action="(un)?follow"/.test(card));
			} catch (e) { results.push({ name: "talents row checks", ok: false, err: String(e && e.stack || e).split("\\n").slice(0, 3).join(" | ") }); }
			S.graduated = keep.g; S.talentLogos = keep.l; S.talentMap = keep.tm; S.talentGroups = keep.tg; S.talentAccounts = keep.ta; S.channelGroups = keep.cg; S.channelSort = keep.cs; S.channelSortRev = keep.cr; S._tgFolded = keep.fold; S.oshiOnly = keep.on; S.route = keep.route; S.oshi = keep.oshi;
			try { localStorage.removeItem("talentGroupsFolded"); } catch (e) { /* none */ }
		}
		for (const [route, tab] of [["user.followedStreams", "appearance"], ["user.followedUpcoming", "appearance"], ["user.followedChannels", "channels"], ["tweets", "feeds"], ["myday", "notifications"]]) {
			S.route = { name: route, params: {} };
			let html = "";
			try { html = drawPage(route, {}); } catch (e) { html = ""; }
			const ok = html.includes('data-route="settings" data-tab="' + tab + '"');
			results.push(ok ? { name: "cog: " + route, ok: true } : { name: "cog: " + route, ok: false, err: "no settings button" });
		}
		S.oshi = oshiBefore;
	}
	// Calendar > Export (.ics)
	if (typeof icsDialog === "function") {
		S.route = { name: "calendar", params: {} };
		let cal = "";
		try { cal = drawPage("calendar", {}); } catch (e) { cal = ""; }
		results.push(cal.includes('data-action="ics-open"') ? { name: "calendar: Export button", ok: true } : { name: "calendar: Export button", ok: false, err: "missing" });
		S.modalOther = null; S.icsOpts = null;
		draw("calendar export dialog", () => { icsDialog(); return S.modalOther; });
		results.push((S.modalOther || "").includes("Birthdays and anniversaries") && (S.modalOther || "").includes("14 days")
			? { name: "export dialog: choices + range", ok: true } : { name: "export dialog: choices + range", ok: false, err: "not as expected" });
		S.modalOther = null;
	}
	// events reach every listener (audit A1/A2: Posts / new channels used to stop them before the talent page)
	{
		const yt1 = "youtube:UCaaaaaaaaaaaaaaaaaaaaaa";
		S.route = { name: "talent", params: { key: yt1 } };
		let renders = 0;
		const realRender = render;
		render = function () { renders++; };
		window.__evt("posts", null);
		results.push(renders > 0 ? { name: "'posts' event reaches the talent page", ok: true } : { name: "'posts' event reaches the talent page", ok: false, err: "no redraw" });
		S.tp = { key: yt1, data: null, loading: false, postsAsked: true };
		window.__evt("newchannels", []);
		results.push(S.tp.key === null ? { name: "'newchannels' event reaches the talent page", ok: true } : { name: "'newchannels' event reaches the talent page", ok: false, err: "not reloaded" });
		// several listeners ask for a redraw: drawn once (audit C12)
		renders = 0;
		window.__evt("talents", S.talents || {});
		results.push(renders === 1 ? { name: "one event = one redraw", ok: true } : { name: "one event = one redraw", ok: false, err: renders + " redraws" });
		// a listener that fails doesn't stop the others
		renders = 0;
		onEvt("test-evt", () => { throw new Error("boom"); });
		onEvt("test-evt", () => render(false));
		const ce = console.error; console.error = () => {};
		window.__evt("test-evt", null);
		console.error = ce;
		results.push(renders === 1 ? { name: "a failing listener doesn't stop the others", ok: true } : { name: "a failing listener doesn't stop the others", ok: false, err: renders + " redraws" });
		render = realRender;
	}
	// setup wizard: every step, with and without follows; dots, Back / Skip / Next, the Settings rows, oshi step skipping
	if (typeof wizHtml === "function") {
		const ok = (name, cond) => results.push(cond ? { name, ok: true } : { name, ok: false, err: "not as expected" });
		const saveF = S.follows, saveW = S.wiz, saveM = S.modalOther, saveO = S.oshi;
		const stepHtml = i => { S.wiz = { step: i, q: "", closing: false, drawn: -1 }; return wizHtml(); };
		const last = WIZ_STEPS.length - 1;
		for (const [label, list] of [["with follows", saveF], ["fresh, no follows", []]]) {
			S.follows = list; S.oshi = {};
			for (let i = 0; i <= last; i++) draw("wizard step " + (i + 1) + " " + WIZ_STEPS[i].id + " (" + label + ")", () => stepHtml(i));
		}
		S.follows = saveF; S.oshi = {};
		const h2 = stepHtml(2), d0 = h2.indexOf('<ol class="wiz-dots"'), dots = h2.slice(d0, h2.indexOf("</ol>", d0));
		ok("wizard: 11 progress dots, the 3rd is the current one", WIZ_STEPS.length === 11 && (dots.match(/<li /g) || []).length === 11 && dots.indexOf('<li class="cur') > 0 && dots.split('<li class="cur')[0].split("<li ").length === 3);
		const first = stepHtml(0), mid = stepHtml(1), end = stepHtml(last);
		ok("wizard: first step has Next only", first.includes('data-action="wiz-next"') && !first.includes('data-action="wiz-back"') && !first.includes('data-action="wiz-skip"'));
		ok("wizard: a middle step has Back, Skip and Next", mid.includes('data-action="wiz-back"') && mid.includes('data-action="wiz-skip"') && mid.includes('data-action="wiz-next"'));
		ok("wizard: the last step has Finish and no Next", end.includes('data-action="wiz-finish"') && !end.includes('data-action="wiz-next"'));
		ok("wizard: Close is always there", [first, mid, end].every(h => h.includes('data-action="wiz-close"')));
		const rowOf = (id, titles) => { const h = stepHtml(WIZ_STEPS.findIndex(s => s.id === id)); return titles.every(t => h.includes(">" + t + "</p>") || h.includes("</i>" + t + "</p>")); };
		ok("wizard: Streaming shows the Settings rows (Streamlink, Player executable, Default quality)", rowOf("streaming", ["Streamlink", "Player executable", "Default quality"]));
		ok("wizard: Accounts shows the sign-in, cookies.txt and key rows", rowOf("accounts", ["YouTube sign-in", "cookies.txt", "YouTube API key", "DeepL key", "X sign-in"]));
		ok("wizard: Notifications / Look / Extras / Backups show their Settings rows", rowOf("notifications", ["Notifications", "While in full screen"]) && rowOf("look", ["Background", "Accent color", "Card size"]) && rowOf("extras", ["Ad blocking"]) && rowOf("backups", ["Backup folder", "Backups"]));
		const wc = stepHtml(WIZ_STEPS.findIndex(s => s.id === "chat"));
		ok("wizard: the Chat step offers HyperChat / LiveTL (picked by default) or plain YouTube chat", wc.includes('data-action="wiz-chat" data-on="1"') && wc.includes('data-action="wiz-chat" data-on="0"') && /wiz-choice on" data-action="wiz-chat" data-on="1"/.test(wc) && wc.includes("HyperChat / LiveTL") && wc.includes("Plain YouTube chat"));
		ok("wizard: the Look step has a preview", stepHtml(6).includes('id="wiz-pv"'));
		ok("wizard: the import step offers YouTube subscriptions + a backup, no Livestream Monitor by default", !stepHtml(3).includes('id="lsm-path"') && stepHtml(3).includes('data-action="wiz-import-subs"') && stepHtml(3).includes('data-action="wiz-restore"'));
		S.settings.lsm_import = true;
		ok("wizard + Settings: the Livestream Monitor import only with the hidden lsm_import setting", stepHtml(3).includes('id="lsm-path"') && (S.route = { name: "settings", params: { tab: "channels" } }, drawPage("settings", { tab: "channels" }).includes('data-action="import-lsm"')));
		S.settings.lsm_import = false;
		ok("Settings: no Livestream Monitor import without it", !drawPage("settings", { tab: "channels" }).includes('data-action="import-lsm"'));
		ok("wizard: the oshi step lists the follows with stars", stepHtml(4).includes('data-action="oshi-set"'));
		ok("wizard: oshi step is skipped with no follows (both ways)", (S.follows = [], wizNext(3, 1) === 5 && wizNext(5, -1) === 3) && (S.follows = saveF, wizNext(3, 1) === 4 && wizNext(5, -1) === 4));
		ok("wizard: Done shows a summary", /followed channel/.test(end) && end.includes("Backups:") && end.includes("Finish takes you"));
		// Escape / Close: the question first, then back
		S.wiz = { step: 1, q: "", closing: false, drawn: -1 };
		S.modalOther = wizHtml();
		ok("wizard: open and active", wizActive());
		wizEscape();
		ok("wizard: Escape asks 'Skip the rest of the setup?'", S.wiz.closing && S.modalOther.includes("Skip the rest of the setup?") && S.modalOther.includes('data-action="wiz-close-yes"'));
		ok("wizard: Enter does nothing in the question or on a button", wizEnter({ target: { tagName: "INPUT" } }) === false);
		wizEscape();
		ok("wizard: Escape again goes back to the step", !S.wiz.closing && S.modalOther.includes('data-action="wiz-next"'));
		ok("wizard: Enter on a button is left to the button", wizEnter({ target: { tagName: "BUTTON" } }) === false);
		// Settings > General has the button
		S.route = { name: "settings", params: { tab: "general" } };
		ok("Settings > General: Run the setup wizard", drawPage("settings", { tab: "general" }).includes('data-action="wiz-open"'));
		S.follows = saveF; S.wiz = saveW; S.modalOther = saveM; S.oshi = saveO;
	}
	// What's new in 2.0: once for existing users, never on a fresh install, also from Settings > About
	if (typeof whatsNewHtml === "function") {
		const ok = (name, cond) => results.push(cond ? { name, ok: true } : { name, ok: false, err: "not as expected" });
		const saveSet = S.settings, saveFr = S.fresh, saveM2 = S.modalOther, saveDr = S.draft;
		S.settings = Object.assign({}, saveSet, { whats_new_2_0_seen: false });
		S.fresh = true;
		ok("what's new: never on a fresh install (the wizard opens)", wnShouldShow() === false);
		S.fresh = false;
		ok("what's new: shown to an existing user who hasn't seen it", wnShouldShow() === true);
		draw("what's new dialog", () => whatsNewHtml());
		const wn = whatsNewHtml();
		ok("what's new: the new name, Open the setup wizard and Close", wn.includes("Oshi Deck") && wn.includes('data-action="wn-wizard"') && wn.includes('data-action="wn-close"'));
		wnOpen(true);
		ok("what's new: opens in the modal service", (S.modalOther || "").includes('id="whats-new"'));
		ok("what's new: shown once (marked seen when it opens)", S.settings.whats_new_2_0_seen === true && wnShouldShow() === false);
		S.route = { name: "settings", params: { tab: "about" } };
		ok("Settings > About: What's new button", drawPage("settings", { tab: "about" }).includes('data-action="wn-open"'));
		S.settings = saveSet; S.fresh = saveFr; S.modalOther = saveM2; S.draft = saveDr;
	}
	// the stream dialog (2.7.2): a launch shows a small corner card while it starts and closes once it plays
	{
		const ok = (name, cond) => results.push(cond ? { name, ok: true } : { name, ok: false, err: "not as expected" });
		const cls = new Set(), svc = { innerHTML: "", querySelector() { return null; } };
		svc.classList = { add: c => cls.add(c), remove: c => cls.delete(c), contains: c => cls.has(c),
			toggle: (c, on) => { if (on === undefined ? !cls.has(c) : on) cls.add(c); else cls.delete(c); return cls.has(c); } };
		const saveQ = document.querySelector, saveSess = S.sessions;
		document.querySelector = sel => sel === "#modal-service" ? svc : saveQ.call(document, sel);
		const sess = { id: "s1", state: "launching", vod: false, log: [{ level: "info", line: "Opening stream: 1080p60 (hls)" }],
			stream: { channel: "Usada Pekora", title: "Minecraft", provider: "youtube" }, quality: "best" };
		S.sessions = { s1: sess };
		openSessionModal("s1", true);
		ok("launch: small corner card, not the big dialog", cls.has("active") && cls.has("mini") && svc.innerHTML.includes("Starting Usada Pekora")
			&& svc.innerHTML.includes("Opening stream: 1080p60") && !svc.innerHTML.includes("modal-dialog"));
		sess.state = "watching"; renderModal();
		ok("launch: the card closes once the stream plays", !cls.has("active") && S.modalSession === null);
		sess.state = "launching"; openSessionModal("s1", true); sess.state = "error"; sess.error = { kind: "timeout", message: "x" }; renderModal();
		ok("launch: an error still shows the full dialog", cls.has("active") && !cls.has("mini") && svc.innerHTML.includes("Error: Timeout"));
		sess.state = "watching"; openSessionModal("s1");
		ok("opened by the user while watching: the full dialog stays", cls.has("active") && !cls.has("mini") && svc.innerHTML.includes("Watching:"));
		closeModal();
		sess.state = "watching"; openSessionModal("s1", true);
		ok("notification click for a stream that already plays: the full dialog", cls.has("active") && !cls.has("mini") && svc.innerHTML.includes("Watching:"));
		closeModal();
		sess.state = "launching"; openSessionModal("s1", true);
		S.modalOther = "<div>confirm</div>"; renderModal();
		ok("another dialog while the launch card shows: a normal centred dialog", cls.has("active") && !cls.has("mini") && svc.innerHTML.includes("confirm"));
		S.modalOther = null; closeModal();
		document.querySelector = saveQ; S.sessions = saveSess;
	}
	// the frame (2.1.0): oshi avatars on the rail, the Followed list, the active states
	{
		const saveO = S.oshi, saveR = S.route;
		const ok = (name, cond) => results.push(cond ? { name, ok: true } : { name, ok: false, err: "not as expected" });
		const k0 = canonicalKey(followKey(S.follows[0])), k1 = canonicalKey(followKey(S.follows[1]));
		S.oshi = {}; S.oshi[k0] = 3; S.oshi[k1] = 1;
		S.route = { name: "talent", params: { key: k0 } };
		const ts = railTalents();
		ok("rail: one entry per talent", ts.length === mergeTalents(S.follows).length && ts.every(t => t.key && t.name));
		let rh = "", fh = "";
		draw("rail: oshi avatars", () => (rh = railOshiHtml(ts)));
		draw("followed list", () => (fh = followedListHtml(ts)));
		ok("rail: oshi only, most stars first, live ring on the live one", (rh.match(/rail-av/g) || []).length === 2 && rh.indexOf(esc(k0)) < rh.indexOf(esc(k1)) && rh.includes("rail-av live") && rh.includes("rail-dot"));
		ok("rail: tooltip name + click opens the talent page", rh.includes('title="') && rh.includes('data-action="open-talent"') && rh.includes("active"));
		ok("followed (default): only who's live / starting soon, + Show everyone", fh.includes("fl-st live") && !fh.includes('<span class="fl-st">Offline') && fh.includes('data-action="followed-all"'));
		S.followedAll = true;
		const fhAll = followedListHtml(ts);
		S.followedAll = false;
		ok("followed (everyone): live first, offline ones say Offline, one entry per talent", fhAll.indexOf("fl-st live") < fhAll.indexOf('<span class="fl-st">Offline') && (fhAll.match(/class="fl-item/g) || []).length === ts.length);
		S.oshi = {};
		ok("rail: no oshi, no avatars", railOshiHtml() === "");
		S.oshi = saveO; S.route = saveR;
		ok("frame: updateRail runs on the stand-in DOM", (() => { try { updateRail(); updateChrome(); return true; } catch (e) { return false; } })());
	}
	// Music (js/music.js): home, search, all songs, setlist + playlist views, states, the music bar, escaping
	{
		const ok = (name, cond) => results.push(cond ? { name, ok: true } : { name, ok: false, err: "not as expected" });
		const m = S.music, keep = { lib: m.lib, st: m.st, pl: m.pl, byId: m.byId, q: m.q, route: S.route, oshi: S.oshi, talent: m.talent };
		const A = "youtube:UCaaaaaaaaaaaaaaaaaaaaaa", B = "youtube:UCbbbbbbbbbbbbbbbbbbbbbb";
		const song = (id, name, artist, ck, ch, vid, start, date, extra) => Object.assign({ id, video_id: vid, start, end: start + 200, name, artist, art: "", channel_key: ck, channel: ch, stream_title: "Karaoke " + vid, date }, extra || {});
		const songs = [song("s1", "Stellar <b>Stellar</b>", "Suisei", A, "Pekora", "vidA", 60, now - 3600),
			song("s2", "Idol", "YOASOBI", A, "Pekora", "vidA", 400, now - 3600),
			song("s3", "Idol", "YOASOBI", B, "Kronii", "vidB", 30, now - 86400 * 2, { art: "https://example.com/a.jpg" }),
			song("s4", "KING", "Kanaria", B, "Kronii", "vidB", 900, now - 86400 * 2, { stream_title: "Stream <i>title</i>" })];
		const lib = (extra) => Object.assign({ songs, status: { busy: false, channels_done: 2, channels_total: 2 }, holodex: true }, extra || {});
		const set = (l) => { musicSetLib(l); };
		const page = (view, id) => { S.route = { name: "music", params: { view, id: id || "" } }; return drawPage("music", S.route.params); };
		const rows = (html) => (html.match(/class="ms-row/g) || []).length;
		S.oshi = { [A]: 3 };
		m.pl = { playlists: [{ id: "p1", name: "Night <b>drive</b>", songs: ["s1", "gone"] }], liked: ["s2"] };
		m.st = null; m.q = ""; m.talent = "";
		set(lib());
		let h = "";
		draw("music home", () => (h = page("home")));
		ok("music home: header counts, radio, setlists, playlists, most sung, credit", h.includes("4 songs from 2 talents") && h.includes("Oshi radio") && h.includes('data-action="music-radio"') && h.includes("New setlists")
			&& h.includes('data-action="music-open" data-view="setlist" data-id="vidA"') && h.includes("2 songs") && h.includes("Your playlists") && h.includes("Liked songs") && h.includes('data-action="music-pl-new"')
			&& h.includes("Most sung") && h.includes("&times;2") && h.includes("All songs (4)") && h.includes('data-url="https://holodex.net"') && h.includes("Song data from"));
		ok("music home: rows are keyboard-reachable and carry their list + index", h.includes('class="ms-row" data-action="music-row" data-list="most" data-i="0"') && h.includes('tabindex="0"'));
		ok("music home: the song name is escaped", h.includes("Stellar &lt;b&gt;Stellar&lt;/b&gt;") && !h.includes("Stellar <b>") && h.includes("Night &lt;b&gt;drive&lt;/b&gt;") && h.includes("Stream &lt;i&gt;title&lt;/i&gt;"));
		ok("music home: a row's list is remembered for play-from-here", m.lists.most.length === 3 && m.lists.most[0] === "s2");
		draw("music all songs", () => (h = page("all")));
		ok("music all songs: sortable heads, talent filter, every song", h.includes('data-action="music-sort" data-col="name"') && h.includes('class="ms-talent"') && rows(h) === 4 && h.includes('value="' + B + '"'));
		m.talent = B; h = page("all");
		ok("music all songs: the talent filter narrows the table", rows(h) === 2 && !h.includes("Stellar"));
		m.talent = ""; m.sort = { col: "name", dir: 1 }; h = page("all");
		ok("music all songs: sorted by name ascending, caret on the column", h.indexOf("Idol") < h.indexOf("KING") && h.includes("fa-caret-up"));
		m.sort = { col: "date", dir: -1 };
		draw("music setlist", () => (h = page("setlist", "vidA")));
		ok("music setlist: title, Play all, open the stream, songs in stream order", h.includes("Karaoke vidA") && h.includes('data-action="music-play-list" data-list="setlist"') && h.includes('data-action="music-stream-open" data-id="vidA"') && h.indexOf("Stellar") < h.indexOf("Idol") && m.lists.setlist.join() === "s1,s2");
		draw("music setlist (unknown)", () => page("setlist", "nope"));
		draw("music playlist", () => (h = page("playlist", "p1")));
		ok("music playlist: rename, delete, play, remove; a missing song is greyed", h.includes('data-action="music-pl-rename"') && h.includes('data-action="music-pl-delete"') && h.includes('data-action="music-pl-remove" data-i="0"') && h.includes("Not available") && h.includes("2 songs") && m.lists.playlist.join() === "s1");
		draw("music liked", () => (h = page("playlist", "liked")));
		ok("music liked: no rename / delete", h.includes("Liked songs") && !h.includes('data-action="music-pl-rename"') && h.includes("fa-heart"));
		draw("music playlist (unknown)", () => page("playlist", "nope"));
		m.q = "idol"; draw("music search", () => (h = page("home")));
		ok("music search: results table with matches only", h.includes("Results") && rows(h) === 2 && !h.includes("Oshi radio"));
		m.q = "<b>x"; h = page("home");
		ok("music search: no match note, the query is escaped", h.includes("No songs found") && h.includes("&lt;b&gt;x") && !h.includes("<b>x"));
		m.q = "pekora"; h = page("home");
		ok("music search: matches the talent name too", rows(h) === 2);
		m.q = "";
		set({ songs: [], status: { busy: true, channels_done: 12, channels_total: 140 }, holodex: true });
		draw("music loading", () => (h = page("home")));
		ok("music loading: Collecting songs... X of Y talents", h.includes("Collecting songs...") && h.includes("12 of 140 talents"));
		set(lib({ status: { busy: true, channels_done: 1, channels_total: 4 } })); h = page("home");
		ok("music loading with songs: a line under the title, the page still shows", h.includes("ms-busy") && h.includes("1 of 4 talents") && h.includes("New setlists"));
		set({ songs: [], status: {}, holodex: false });
		draw("music no key", () => (h = page("home")));
		ok("music no key: says how to add one and links to Settings > Accounts", h.includes("Holodex key") && h.includes("Accounts") && h.includes('data-route="settings" data-tab="accounts"') && !h.includes("New setlists"));
		set({ songs: [], status: { busy: false }, holodex: true });
		draw("music empty", () => (h = page("home")));
		ok("music empty: explains where songs come from", h.includes("No songs yet") && h.includes("Follow"));
		set(lib());
		// the music bar
		m.st = { queue: [], index: -1 };
		ok("music bar: hidden while nothing is queued", musicBarHtml() === "");
		m.st = { queue: ["s1", "s4", "gone"], index: 0, paused: false, pos: 75, duration: 200, volume: 80, shuffle: true, repeat: "all", radio: true };
		let bar = "";
		draw("music bar playing", () => (bar = musicBarHtml()));
		ok("music bar playing: song, talent from stream, pause icon, heart, shuffle on, repeat all, radio chip on, seek + time, volume",
			bar.includes("Stellar &lt;b&gt;Stellar&lt;/b&gt;") && !bar.includes("Stellar <b>") && bar.includes("Pekora") && bar.includes("from Karaoke vidA") && bar.includes("fa-pause") && bar.includes('data-action="music-like"') && bar.includes("fa-heart-o")
			&& bar.includes('data-action="music-shuffle"') && bar.includes("mb-btn on") && bar.includes("Repeat: all") && bar.includes("mb-chip on") && bar.includes('class="mb-seek" min="0" max="200" step="1" value="75"') && bar.includes("1:15") && bar.includes('class="mb-volume"') && bar.includes('value="80"')
			&& bar.includes("i.ytimg.com/vi/vidA/mqdefault.jpg") && !bar.includes("mb-queue"));
		ok("music bar: the position is left out of the drawn-in-place version", musicBarHtml(false).includes('value="0"') && musicBarHtml(false).includes("0:00"));
		m.st = Object.assign({}, m.st, { paused: true, index: 1, repeat: "one" });
		draw("music bar paused", () => (bar = musicBarHtml()));
		ok("music bar paused: play icon, stream title escaped, repeat one, the stream thumbnail as cover", bar.includes("fa-play") && !bar.includes("fa-pause") && bar.includes("Stream &lt;i&gt;title&lt;/i&gt;") && bar.includes("Repeat: this song") && bar.includes("i.ytimg.com/vi/vidB/mqdefault.jpg"));
		m.st = Object.assign({}, m.st, { index: 0 });
		m.pl = Object.assign({}, m.pl, { liked: ["s1"] });
		ok("music bar: a liked song shows the filled heart", musicBarHtml().includes("mb-btn heart on") && musicBarHtml().includes("fa-heart"));
		m.pl = Object.assign({}, m.pl, { liked: ["s2"] });
		m.queueOpen = true;
		draw("music bar queue", () => (bar = musicBarHtml()));
		ok("music bar: the Up next panel lists the queue with remove + clear, a missing song says so", bar.includes("mb-queue") && bar.includes("Up next") && bar.includes("3 songs") && (bar.match(/data-action="music-q-remove"/g) || []).length === 3 && bar.includes('data-action="music-q-clear"') && bar.includes("Not available"));
		m.queueOpen = false;
		ok("music bar: updateMusicBar runs on the stand-in DOM", (() => { try { updateMusicBar(); return true; } catch (e) { return false; } })());
		m.lib = keep.lib; m.st = keep.st; m.pl = keep.pl; m.byId = keep.byId; m.q = keep.q; m.talent = keep.talent; S.route = keep.route; S.oshi = keep.oshi;
	}
	// In-app video page (js/video.js): VOD / live, signed in / not, comments + replies (escaped), disabled comments, the mini player, the toggles
	{
		const ok = (name, cond) => results.push(cond ? { name, ok: true } : { name, ok: false, err: "not as expected" });
		const keep = { sessions: S.sessions, video: S.video, route: S.route, oshi: S.oshi, draft: S.draft, tpc: S.tpVideos.cache };
		const A = "youtube:UCaaaaaaaaaaaaaaaaaaaaaa";
		const stream = (extra) => Object.assign({ key: "youtube:vdvid1", provider: "youtube", status: "video", video_id: "vdvid1", channel_key: A, channel_id: "UCaaaaaaaaaaaaaaaaaaaaaa", channel: "Pekora <b>Ch.</b>", title: "Castle <i>walls</i>", url: "https://www.youtube.com/watch?v=vdvid1", thumbnail: "https://i.ytimg.com/vi/vdvid1/mq.jpg" }, extra || {});
		const sess = (extra, st) => Object.assign({ id: "vd1", state: "watching", embed: true, vod: true, quality: "best", stream: stream(st), pos: 75, duration: 6730, paused: false, volume: 80, muted: false, log: [] }, extra || {});
		const chatOk = { key: "youtube:vdvid1", state: "ok", url: "https://www.youtube.com/live_chat_replay?v=vdvid1&dark_theme=1&embed_domain=127.0.0.1", nonce: 1 };
		const fresh = (extra) => Object.assign({ sid: "vd1", vid: "vdvid1", seen: {}, auto: {}, acct: { signed_in: true, configured: true, error: "" }, acctAsked: true,
			info: { ok: true, title: "Castle <i>walls</i> (details)", description: "Walls done at 22:40 and 1:02:15!\\nSee https://example.com/a?b=1, <b>ok</b> 99:99", published: now - 2 * 86400, views: 412000, likes: 48000, comments: 1284, channel: "Pekora <b>Ch.</b>", subscribers: 2600000, rating: "like" },
			infoState: "ok", cm: { order: "relevance", items: [], next: null, loading: false, err: "", done: true }, rep: {}, draft: {}, descOpen: false, stream: null, quality: null, lastSid: null, chat: chatOk, tab: "", fs: false, reply: null, posting: false, rating: "like", likeBusy: false, err: "" }, extra || {});
		const cm = (id, extra) => Object.assign({ id, author: "<b>Mallory</b>", author_avatar: "", text: "at 1:02:15 <script>x()</script> wow", likes: 2100, published: now - 86400, reply_count: 2 }, extra || {});
		const page = (tab) => { if (tab) S.video.tab = tab; S.route = { name: "video", params: { sid: "vd1" } }; return drawPage("video", S.route.params); };
		S.oshi = { [A]: 3 };
		S.sessions = { vd1: sess() };
		S.tpVideos.cache = { "UCaaaaaaaaaaaaaaaaaaaaaa|videos": { loading: false, ok: true, continuation: null, items: [
			{ video_id: "vdvid1", title: "same one", channel: "Pekora", thumbnail: "", duration_text: "1:52:10" },
			{ video_id: "more1", title: "Karaoke <b>peko</b>", channel: "Pekora", thumbnail: "https://i.ytimg.com/vi/more1/mq.jpg", duration_text: "2:01:44", published_text: "4 days ago" }] } };
		S.video = fresh({ cm: { order: "relevance", items: [cm("c1"), cm("c2", { reply_count: 0, text: "plain" })], next: "tok", loading: false, err: "", done: true },
			rep: { c1: { open: true, items: [{ id: "c1r1", author: "<i>Reply guy</i>", text: "reply <b>text</b>", likes: 3, published: now - 100, reply_count: 0 }], next: null, loading: false, err: "", done: true } } });
		let h = "";
		draw("video page signed in", () => (h = page()));
		const hd = h, hc = page("comments"), hm = page("more"); S.video.tab = "";
		ok("video page: title (details), channel + oshi stars + stats, escaped", h.includes("Castle &lt;i&gt;walls&lt;/i&gt; (details)") && h.includes("Pekora &lt;b&gt;Ch.&lt;/b&gt;") && h.includes("oshi-stars") && h.includes("2,600,000 subscribers") && h.includes("412,000 views") && h.includes("2 days ago") && !h.includes("<i>walls"));
		ok("video page: player box, NO control row under it (the overlay inside the video has it), no theater class by default", h.includes('id="vd-box"') && !h.includes("vd-ctl") && !h.includes('data-action="np-pause"') && !h.includes("np-volume") && !h.includes("np-seek") && !h.includes('data-action="vd-fs"') && !h.includes("vd-theater"));
		S.video.theater = true; const ht = page(); S.video.theater = false;
		ok("video page: theater layout class (video full width, chat below it)", /class="vd +vd-theater[ "]/.test(ht) && !/class="vd +vd-theater[ "]/.test(h));
		ok("video page: Like on with count, Chat replay, Open on YouTube", h.includes('class="vd-like on"') && h.includes("48K") && h.includes('data-action="vd-chat"') && h.includes("Chat replay") && h.includes('data-action="vd-yt"'));
		ok("video page: description folded, timestamps seek, links open-url, text escaped", hd.includes('class="vd-desc ') && !hd.includes("vd-desc open") && hd.includes('data-action="vd-seek" data-t="1360"') && hd.includes('data-t="3735"') && hd.includes('data-url="https://example.com/a?b=1"') && hd.includes("&lt;b&gt;ok&lt;/b&gt;") && hd.includes("99:99") && !hd.includes('data-t="5999"') && hd.includes("...more"));
		ok("video page: comments - count, Top / Newest, add box, names and text escaped, timestamp in a comment seeks", hc.includes("1,284 comments") && hc.includes('data-order="relevance"') && hc.includes('data-order="time"') && hc.includes('data-vd-draft="new"') && hc.includes("&lt;b&gt;Mallory&lt;/b&gt;") && !hc.includes("<b>Mallory") && hc.includes("&lt;script&gt;x()") && !hc.includes("<script>x()") && hc.includes("2.1K") && hc.includes("1 day ago"));
		ok("video page: replies - count toggle, the opened ones (escaped), Reply link, Load more", hc.includes("2 replies") && hc.includes('data-action="vd-replies" data-id="c1"') && hc.includes("&lt;i&gt;Reply guy&lt;/i&gt;") && hc.includes("reply &lt;b&gt;text&lt;/b&gt;") && hc.includes('data-action="vd-reply-open" data-id="c1"') && hc.includes('data-action="vd-cm-more"') && !hc.includes('data-action="vd-replies" data-id="c2"'));
		ok("video page: tabs below the video - Description / Comments / More from; More from the talent (not the playing video, plays on click, escaped)", hm.includes("vd-tab on") && hm.includes("More from Pekora Ch.") && hm.includes('data-action="tp-play" data-vid="more1"') && hm.includes("Karaoke &lt;b&gt;peko") && !hm.includes('data-vid="vdvid1"') && hm.includes("2:01:44") && hm.includes('data-action="vd-tab" data-tab="comments"') && hm.includes('data-action="vd-tab" data-tab="desc"') && !hm.includes("vd-desc"));
		ok("video page: clickable rows are keyboard-reachable", (hm.match(/class="vd-it" tabindex="0"/g) || []).length === 1 && hm.includes('role="tab" tabindex="0"'));
		S.video.descOpen = true; S.video.reply = "c2"; S.video.draft["r:c2"] = "my <b>reply</b>";
		h = page("desc"); const hc2 = page("comments");
		ok("video page: description opened, reply box with its draft", h.includes("vd-desc open") && h.includes("Show less") && hc2.includes('data-vd-draft="r:c2"') && hc2.includes("my &lt;b&gt;reply&lt;/b&gt;") && hc2.includes('data-action="vd-reply-send" data-id="c2"') && !hc2.includes('data-vid="more1"'));
		// layout B: the chat column beside the video (VOD = chat replay), channel row buttons, pop-out states
		ok("video page B: video + chat column side by side, then title and channel row", hd.indexOf('class="vd-top"') > 0 && hd.indexOf('id="vd-box"') < hd.indexOf('id="vd-chatcol"') && hd.indexOf('id="vd-chatcol"') < hd.indexOf('class="vd-title"') && hd.indexOf('class="vd-title"') < hd.indexOf('class="vd-row"'));
		ok("video page B (VOD): Chat replay header, the iframe box with the chat URL, no HyperChat | YouTube switch (it's in Settings), pop-chat-out button", hd.includes("Chat replay") && hd.includes('id="vd-chat-body" data-src="https://www.youtube.com/live_chat_replay?v=vdvid1&amp;dark_theme=1&amp;embed_domain=127.0.0.1"') && !hd.includes("vd-chat-mode") && !hd.includes("vd-sw") && hd.includes('data-action="vd-chat"') && !hd.includes("opens in its own window"));
		ok("video page B: channel row has Like, Pop out, Open on YouTube, Share; company > group chip", hd.includes("vd-like") && hd.includes('data-action="vd-popout"') && hd.includes("Pop out") && hd.includes('data-action="vd-yt"') && hd.includes('data-action="vd-share"') && typeof tpGroupLinks === "function");
		S.video.chat = { key: "youtube:vdvid1", state: "none", url: "", nonce: 2 };
		ok("video page B: no chat -> a short message, no iframe box", page().includes("There is no chat replay for this video.") && !page().includes('id="vd-chat-body"'));
		S.video.chat = { key: "youtube:vdvid1", state: "loading", url: "", nonce: 3 };
		ok("video page B: chat still loading -> spinner, no iframe box", !page().includes('id="vd-chat-body"') && page().includes("vd-chat-msg"));
		{ const c = { state: "loading", url: "" };
			ok("video chat answer: a URL -> ok, null / empty / error -> none", vdChatApply(c, "https://x/y") === "ok" && c.url === "https://x/y" && vdChatApply(c, null) === "none" && vdChatApply(c, { ok: false, message: "x" }) === "none" && vdChatApply(c, "") === "none"); }
		S.video.chat = chatOk;
		// 2.10.1: popped out = the normal mpv window (a non-embedded session of this stream); the chat stays on the page
		{ const keep = S.sessions; S.sessions = { vd1: sess({ embed: false }) };
			const hw = page();
			ok("video page: playing in the mpv window -> message + Play here instead (box + channel row), chat still there, no Pop out",
				hw.includes("Playing in the mpv window") && hw.includes('data-action="vd-popin" data-session="vd1"') && hw.includes("Play here instead")
				&& hw.includes('id="vd-chat-body"') && !hw.includes('data-action="vd-popout"'));
			S.sessions = { vd1: sess({ embed: false, state: "ended" }) };
			ok("video page: the mpv window was closed -> Play here (not Finished / Replay)", page().includes("The mpv window was closed") && page().includes('data-action="vd-popin"') && !page().includes('data-action="vd-replay"'));
			S.sessions = { vd1: sess({ state: "choosing" }) };
			ok("video page: no Pop out before the player runs (it would skip the quality question)", page().includes('data-action="vd-popout" disabled'));
			S.sessions = keep; }
		ok("native panel only while the video plays: preparing / choosing / launching / error / windowed -> hidden",
			vdPanelReady(sess()) && !vdPanelReady(sess({ state: "launching" })) && !vdPanelReady(sess({ state: "choosing" })) && !vdPanelReady(sess({ state: "preparing" }))
			&& !vdPanelReady(sess({ state: "error" })) && !vdPanelReady(sess({ embed: false })) && !vdPanelReady(null));
		{ const keepR = S.route, keepS = S.sessions; S.route = { name: "myday", params: {} }; S.sessions = { vd1: sess() };
			S.video.sid = "vd1"; S.video.lastSid = null;
			const nw = sess({ id: "w2", embed: false });
			ok("reopened: the page follows the new session (old sid -> new), marks it seen", vdPlayerAction({ sid: "vd1", action: "reopened", session: nw }) === "reopened" && S.video.sid === "w2" && S.sessions.w2 === nw && S.video.seen.w2 === true);
			ok("reopened: twice (button answer + event) is harmless", vdAdopt("vd1", nw) === true && S.video.sid === "w2");
			S.video.sid = "other"; S.video.lastSid = "x";
			ok("reopened for a session this page no longer shows: ignored", vdAdopt("vd1", sess({ id: "w3" })) === false && S.video.sid === "other");
			S.video.sid = null; S.video.lastSid = "vd1";
			ok("reopened after the old session's removed event (sid cleared): still followed", vdAdopt("vd1", sess({ id: "w4" })) === true && S.video.sid === "w4");
			{ const keepGo = go, keepToast = toast; let went = 0, toasted = ""; go = () => { went++; }; toast = m => { toasted = m; };
				const vp = id => { S.route = { name: "video", params: { sid: id } }; return drawPage("video", S.route.params); };
				S.video.sid = "w4"; S.sessions = { w4: sess({ id: "w4", embed: false }) };
				ok("switch on its way: remembered, its new session marked as this page's", vdPlayerAction({ sid: "w4", action: "reopening", to: "w5", embed: true }) === "reopening"
					&& S.video.switching && S.video.switching.to === "w5" && S.video.seen.w5 === true);
				vdOpenFor(sess({ id: "w5" }));
				ok("Play here: the new in-app session doesn't open a 2nd page", went === 0);
				S.route = { name: "video", params: { sid: "w4" } };
				const sw = vp("w4");
				ok("...the page shows it's moving (spinner, no 2nd click)", sw.includes("Moving it into the app...") && sw.includes("Moving it here...") && !sw.includes('data-action="vd-popin"'));
				ok("...failed: the old one plays on, a message, the buttons back", vdPlayerAction({ sid: "w4", action: "reopen-failed", to: "w5", message: "mpv exited" }) === "reopen-failed"
					&& S.video.switching === null && toasted.includes("mpv exited") && vp("w4").includes('data-action="vd-popin"'));
				vdPlayerAction({ sid: "w4", action: "reopening", to: "w6", embed: true });
				ok("...done: the page follows the new session, the switch is over", vdPlayerAction({ sid: "w4", action: "reopened", session: sess({ id: "w6" }) }) === "reopened" && S.video.sid === "w6" && S.video.switching === null);
				S.sessions = { w7: sess({ id: "w7", embed: false, state: "launching" }) }; S.video.sid = "w7"; S.route = { name: "video", params: { sid: "w7" } };
				ok("launched into the mpv window: 'Opening the mpv window...' while it starts", vp("w7").includes("Opening the mpv window..."));
				S.sessions = { w7: sess({ id: "w7", embed: false, state: "choosing", available: ["720p60", "480p"] }) };
				ok("...with confirm-quality on: the quality pick in the box", vp("w7").includes('data-action="confirm-launch"'));
				S.sessions = { w7: sess({ id: "w7", embed: false }) };
				ok("the chat follows the page's session in the mpv window too", vdPageSession() === S.sessions.w7 && vdSession() === null);
				S.sessions = { w8: sess({ id: "w8", state: "error", error: { kind: "processing", message: "YouTube is still processing this stream..." } }) }; S.video.sid = "w8"; S.route = { name: "video", params: { sid: "w8" } };
				const pe = vp("w8");
				ok("a stream YouTube is still processing: its own message + Open on YouTube, no 'separate window'", pe.includes("YouTube is still processing this stream") && pe.includes('data-action="vd-yt"') && !pe.includes('data-action="vd-window"'));
				S.video.switching = { from: "w8", to: "w9", embed: false };
				ok("a switch whose player was removed is forgotten (buttons back)", ((EVT.session || []).forEach(fn => fn({ id: "w9", removed: true }, "session")), S.video.switching === null));
				S.video.switching = { from: "zz", to: "w9", embed: false }; S.video.sid = "w8";
				ok("a switch that ends while another stream is shown: forgotten too", vdPlayerAction({ sid: "zz", action: "reopen-failed" }) === "" && S.video.switching === null);
				go = keepGo; toast = keepToast; S.video.switching = null; }
			S.route = keepR; S.sessions = keepS; S.video.sid = "vd1"; S.video.lastSid = null; }
		{ const keepS = S.sessions; S.sessions = {}; S.video.stream = stream({ key: "youtube:LIVE9", status: "live", video_id: "LIVE9" });
			S.video.lastSid = "gone";
			const r = vdStreamFor({ sid: "gone" });
			ok("player closed on a {sid} route: the page still knows its stream (Play again starts that one)", !r.sess && r.st.key === "youtube:LIVE9" && r.st.status === "live");
			ok("...an older {sid} route (another stream's) doesn't get it", vdStreamFor({ sid: "older" }).st.key !== "youtube:LIVE9");
			S.video.lastSid = null;
			ok("...a key route for another stream doesn't get the remembered one", vdStreamFor({ key: "youtube:zzz" }).st.key === "youtube:zzz");
			S.video.stream = null; S.sessions = keepS; }
		{ const f = vdChatPlace(true, "https://x/chat", 1, { left: 700, top: 100, right: 1040, bottom: 460, width: 340, height: 360 }, { top: 40, bottom: 700 });
			ok("chat iframe: one fixed iframe gets the URL and the column's rect, never over the video", !!f && f.src === "https://x/chat" && f.style.display === "block" && f.style.left === "700px" && f.style.width === "340px" && f.style.height === "360px" && f.style.clipPath === "none");
			vdChatPlace(true, "https://x/chat", 1, { left: 700, top: 20, right: 1040, bottom: 380, width: 340, height: 360 }, { top: 40, bottom: 700 });
			ok("chat iframe: clipped to the content area when scrolled partly out, hidden when asked", f.style.clipPath === "inset(20px 0 0px 0)" && (vdChatPlace(false), f.style.display === "none")); }
		// not signed in: details from what we have, a hint to Settings > Accounts, no comments, Like points to sign-in
		S.video = fresh({ acct: { signed_in: false, configured: true, error: "" }, rating: "", info: null, infoState: "error", tab: "comments" });
		draw("video page not signed in", () => (h = page()));
		ok("video page not signed in: stream's own title / channel, hint linking to Settings > Accounts, no comment box, Like asks to sign in", h.includes("Castle &lt;i&gt;walls&lt;/i&gt;") && h.includes("Sign in with Google") && h.includes('data-route="settings" data-tab="accounts"') && !h.includes("data-vd-draft") && h.includes("Sign in with Google (Settings") && !h.includes("vd-like on"));
		S.video = fresh({ acct: { signed_in: false, configured: false, error: "" }, info: null, infoState: "error", tab: "comments" });
		ok("video page not set up: says to set the sign-in up first", page().includes("set up the YouTube sign-in first"));
		S.video = fresh({ acct: null, info: null, infoState: "loading", tab: "comments" });
		draw("video page account unknown yet", () => page());
		// comments disabled / empty / loading
		S.video = fresh({ cm: { order: "relevance", items: [], next: null, loading: false, err: "Comments are turned off for this <b>video</b>.", done: true }, tab: "comments" });
		draw("video page comments disabled", () => (h = page()));
		ok("video page: comments disabled -> the message (escaped), no add box", h.includes("Comments are turned off for this &lt;b&gt;video&lt;/b&gt;.") && !h.includes("data-vd-draft"));
		S.video = fresh({ cm: { order: "time", items: [], next: null, loading: false, err: "", done: true }, tab: "comments" });
		ok("video page: no comments yet, Newest picked", page().includes("No comments yet.") && /tw-chip on" data-action="vd-order" data-order="time"/.test(page()));
		S.video = fresh({ cm: { order: "relevance", items: [], next: null, loading: true, err: "", done: false }, tab: "comments" });
		draw("video page comments loading", () => page());
		// live variant: chat tab first, no seek bar, LIVE marks
		S.sessions = { vd1: sess({ vod: false, duration: null, pos: null }, { status: "live", key: "youtube:vdlive", video_id: "vdlive" }) };
		S.video = fresh({ vid: "vdlive", info: { ok: true, title: "Live <b>now</b>", description: "", published: now - 600, views: 5321, likes: 90, comments: 12, channel: "Pekora" }, rating: "" });
		draw("video page live", () => (h = page()));
		ok("video page live: live layout, no seek bar, Live chat tab first, watching count", h.includes("vd-live") && !h.includes("np-seek") && h.includes("Live chat") && !h.includes("opens in its own window") && h.includes("5,321 watching") && h.includes('id="vd-chatcol"') && h.includes("Live &lt;b&gt;now&lt;/b&gt;"));
		// Twitch: chat embed in the column, no HyperChat switch (YouTube only)
		S.sessions = { vd1: sess({ vod: false, duration: null, pos: null }, { provider: "twitch", status: "live", key: "twitch:bao", video_id: "", channel_key: "twitch:110059426", channel_id: "", channel: "bao", url: "https://www.twitch.tv/bao" }) };
		S.video = fresh({ vid: "", info: null, infoState: "error", chat: { key: "twitch:bao", state: "ok", url: "https://www.twitch.tv/embed/bao/chat?parent=127.0.0.1&darkpopout", nonce: 1 } });
		draw("video page twitch", () => (h = page()));
		ok("video page twitch: Live chat column with the Twitch chat URL, no HyperChat / YouTube switch", h.includes("Live chat") && h.includes('data-src="https://www.twitch.tv/embed/bao/chat?parent=127.0.0.1&amp;darkpopout"') && !h.includes("vd-sw-b") && h.includes('data-action="vd-popout"'));
		// slim navigation on the watch page (class on the body while the route is video)
		{ const cls = []; const keepCL = document.body.classList; document.body.classList = { add() {}, remove() {}, contains() { return false; }, toggle(c, on) { cls.push([c, !!on]); return !!on; } };
			S.route = { name: "video", params: { sid: "vd1" } }; render(false); S.route = { name: "myday", params: {} }; render(false);
			document.body.classList = keepCL;
			ok("watch page: the body gets watch-slim on the video route and loses it elsewhere", cls.some(x => x[0] === "watch-slim" && x[1] === true) && cls.some(x => x[0] === "watch-slim" && x[1] === false)); }
		// session states + no session
		S.video = fresh(); S.sessions = { vd1: sess({ state: "error", error: { kind: "internal", message: "mpv <b>died</b>" } }) };
		draw("video page error", () => (h = page()));
		ok("video page error: message escaped, Try again + Open on YouTube", h.includes("Couldn't play it in the app") && h.includes("mpv &lt;b&gt;died&lt;/b&gt;") && h.includes('data-action="vd-retry"') && h.includes('data-action="vd-yt"'));
		S.sessions = { vd1: sess({ state: "ended" }) };
		ok("video page ended: Replay button inside the video box", page().includes('data-action="vd-replay"') && !page().includes('data-action="np-pause"'));
		S.sessions = { vd1: sess({ state: "launching" }) };
		ok("video page launching: Starting the player", page().includes("Starting the player..."));
		// 2.9.1: "confirm quality" -> the pick is drawn in the video box (the dialog is closed on this page)
		S.choice = null; S.sessions = { vd1: sess({ state: "choosing", quality: "720p", available: ["360p", "1080p", "720p"] }) };
		draw("video page choosing quality", () => (h = page()));
		ok("video page choosing: quality buttons (highest first, default checked) + Launch / Cancel in the box, no spinner",
			h.includes("vd-pick") && h.indexOf("1080p") < h.indexOf("360p") && /class="btn checked"[^>]*data-value="720p"/.test(h)
			&& h.includes('data-action="confirm-launch"') && h.includes('data-action="close-session"') && h.includes('data-session="vd1"')
			&& !h.includes("Starting the player...") && S.choice && S.choice.sid === "vd1" && S.choice.chat === false);
		ACTIONS["choose-quality"]({ dataset: { value: "1080p" } });
		ok("video page choosing: picking a quality redraws the box with it checked", S.choice.quality === "1080p" && /class="btn checked"[^>]*data-value="1080p"/.test(page()));
		S.sessions = { vd1: sess({ state: "choosing", available: [] }) };
		ok("video page choosing without a list: still the spinner", page().includes("Starting the player..."));
		{ const keepM = S.modalSession; S.modalSession = null; S.sessions = { vd1: sess({ state: "choosing", embed: true, available: ["720p"] }) };
			openSessionModal("vd1", true); const autoSkipped = S.modalSession === null;
			openSessionModal("vd1"); const byHand = S.modalSession === "vd1";
			closeModal(); S.modalSession = keepM;
			ok("in-page session: no automatic streaming dialog (the page shows it), opening it by hand still works", autoSkipped && byHand); }
		S.choice = null;
		S.sessions = {}; S.video = fresh({ vid: "vdvid1" });
		S.route = { name: "video", params: { key: "youtube:vdvid1" } };
		draw("video page closed player (key)", () => drawPage("video", S.route.params));
		ok("video page closed: Play again", drawPage("video", S.route.params).includes('data-action="vd-reopen"'));
		draw("video page without anything", () => drawPage("video", {}));
		// the panel: what is reported for the box (pure), and the mini player's frame
		const box = { left: 100, top: 80, right: 740, bottom: 440, width: 640, height: 360 }, area = { left: 60, top: 40, right: 1260, bottom: 700 };
		const pl = vdPayload(box, area, false, 1.5);
		ok("video rect: CSS px + dpr, visible when it fits the content area", pl.x === 100 && pl.y === 80 && pl.w === 640 && pl.h === 360 && pl.dpr === 1.5 && pl.visible === true);
		ok("video rect: hidden while a modal / menu is open, when scrolled partly out, or when under a bottom bar", vdPayload(box, area, true, 1).visible === false && vdPayload({ left: 100, top: 10, right: 740, bottom: 370 }, area, false, 1).visible === false && vdPayload(box, { left: 60, top: 40, right: 1260, bottom: 400 }, false, 1).visible === false);
		ok("video rect: the 320x180 mini box", vdPayload({ left: 924, top: 500, right: 1244, bottom: 680 }, { left: 0, top: 0, right: 1280, bottom: 720 }, false, 1).visible === true);
		S.sessions = { vd1: sess() };
		vdMini(S.sessions.vd1, 600);
		const mh = document.getElementById("vd-mini").innerHTML;
		ok("mini player: bar with the title (escaped), click-to-return, x, and the 320x180 hole", mh.includes('data-action="vd-return"') && mh.includes('data-action="vd-close"') && mh.includes("Castle &lt;i&gt;walls") && mh.includes('class="vm-hole"') && mh.includes('title="Stop and close"'));
		document.getElementById("vd-mini").innerHTML = "";
		// Settings > Player: the old "open in the app" toggles are gone (everything opens on the watch page)
		S.route = { name: "settings", params: { tab: "player" } };
		draw("settings player (no video page toggles)", () => (h = drawPage("settings", { tab: "player" })));
		ok("settings: no Videos / Live streams in the app rows any more", !h.includes('data-key="video_in_app"') && !h.includes('data-key="live_in_app"') && !h.includes("Live streams in the app"));
		// the overlay's player-actions (pure state changes; vcall / render are stubs here)
		S.video = fresh({ sid: "vd1", theater: false, fs: false }); S.route = { name: "video", params: { sid: "vd1" } };
		ok("player-action theater: toggles the wide layout (twice = back), remembered", vdPlayerAction({ sid: "vd1", action: "theater" }) === "theater" && S.video.theater === true && (vdPlayerAction({ sid: "vd1", action: "theater" }), S.video.theater === false));
		ok("player-action fullscreen: the page's state follows on / off", vdPlayerAction({ sid: "vd1", action: "fullscreen", on: true }) === "fullscreen" && S.video.fs === true && (vdPlayerAction({ sid: "vd1", action: "fullscreen", on: false }), S.video.fs === false));
		ok("player-action: another session's action is ignored, next is a no-op, unknown ignored", vdPlayerAction({ sid: "other", action: "theater" }) === "" && S.video.theater === false && vdPlayerAction({ sid: "vd1", action: "next" }) === "next" && vdPlayerAction({ sid: "vd1", action: "zzz" }) === "" && vdPlayerAction(null) === "");
		S.video.theater = false;
		ok("video: comment / timestamp helpers", vdRich("a 5:07 b").includes('data-t="307"') && !vdRich("12:99").includes("vd-ts") && vdRich("<x>\\n&").includes("&lt;x&gt;<br>&amp;"));
		S.sessions = keep.sessions; S.video = keep.video; S.route = keep.route; S.oshi = keep.oshi; S.draft = keep.draft; S.tpVideos.cache = keep.tpc;
	}
	// company / branch / group pages (js/orgpage.js) and the talent page's linked chip
	{
		const ok = (name, cond) => results.push(cond ? { name, ok: true } : { name, ok: false, err: "not as expected" });
		const keep = { data: S.op.data, route: S.route, paths: S.orgPaths, sum: S.op.sum, tp: S.tp };
		const page = (kind, params, org) => { S.op.data = { [org || "Hololive"]: { loading: false, d: fakeOrgPage(kind, now) } }; S.op.sum = {}; S.route = { name: "org", params }; return drawPage("org", params); };
		const pekora = S.follows[0].id;
		const co = page("hololive", { org: "Hololive" });
		draw("org page, company", () => co);
		ok("org company: header, parent, links, stats, logo", co.includes("hololive production") && co.includes("by COVER Corp.") && co.includes('data-url="https://x.com/hololivetv"') && co.includes("<b>3</b> branches") && co.includes("you follow") && co.includes('src="img/orgs/hololive.svg"'));
		ok("org company: branch chips (All + each), branch page links, group links, official channels", co.includes('data-action="op-branch" data-branch="HOLOSTARS English"') && co.includes('data-org="Hololive" data-branch="hololive">branch page') && co.includes('data-group="Myth"') && co.includes("Official channels"));
		ok("org company: Following for followed, + Follow for the rest with the follow data, escaped", co.includes(">Following<") && co.includes("+ Follow") && co.includes('data-provider="youtube" data-id="UCgigi0000000000000000" data-name="Gigi &lt;Murin&gt;"') && co.includes("Ouro Kronii") && !co.includes("Gigi <Murin>"));
		ok("org company: LIVE badge, live + upcoming of the talents (max 4)", co.includes("op-live") && co.includes("Live &amp; upcoming") && co.includes('data-action="cal-launch"') && (co.match(/class="op-lv /g) || []).length <= 4);
		ok("org company: alumni folded by default, opens on click", co.includes("Alumni &middot; 1") && !co.includes("Old &lt;Talent&gt;") && (() => { ACTIONS["op-alumni"]({ dataset: { key: "Hololive||" } }); const h = drawPage("org", { org: "Hololive" }); ACTIONS["op-alumni"]({ dataset: { key: "Hololive||" } }); return h.includes("Old &lt;Talent&gt;"); })());
		ok("org company: branch filter shows only that branch", (() => { ACTIONS["op-branch"]({ dataset: { branch: "HOLOSTARS" } }); const h = drawPage("org", { org: "Hololive" }); ACTIONS["op-branch"]({ dataset: { branch: "" } }); return h.includes("UPROAR!!") && !h.includes("Myth</a>") && !h.includes("Official channels"); })());
		S.op.sum = { "Hololive||": { v: { text: "A <b>summary</b>.", url: "https://wiki.example/x" } } };
		const withSum = drawPage("org", { org: "Hololive" });
		ok("org: summary escaped + wiki link; nothing when null", withSum.includes("A &lt;b&gt;summary&lt;/b&gt;.") && withSum.includes("more on the VTuber wiki") && !co.includes("op-sum"));
		const br = page("hololive", { org: "Hololive", branch: "hololive" });
		draw("org page, branch", () => br);
		ok("org branch: breadcrumb company > branch, its groups only", br.includes("op-crumbs") && br.includes('data-org="Hololive">hololive production') && br.includes("Gen 3") && !br.includes("UPROAR!!") && !br.includes("branches</span>"));
		const gr = page("hololive", { org: "Hololive", branch: "hololive", group: "Myth" });
		draw("org page, group", () => gr);
		ok("org group: breadcrumb company > branch > group, big grid, subscribers, only its alumni", gr.includes('data-branch="hololive">hololive</a>') && gr.includes('op-cur">Myth') && gr.includes('class="op-grid big"') && gr.includes("subscribers") && gr.includes("Alumni &middot; 1") && !gr.includes("Gen 3"));
		const gr3 = page("hololive", { org: "Hololive", branch: "hololive", group: "Gen 3" });
		ok("org group without alumni: no Alumni section", !gr3.includes("Alumni"));
		const flat = page("flat", { org: "VOMS" }, "VOMS");
		draw("org page, flat org", () => flat);
		ok("org flat: no branch level (no chips, no branches stat, no branch page links)", !flat.includes("op-chips") && !flat.includes("branches</span>") && !flat.includes("branch page") && flat.includes("Project") && flat.includes("Voms One"));
		const flatG = page("flat", { org: "VOMS", group: "Project" }, "VOMS");
		ok("org flat group: breadcrumb has company and group only", flatG.includes('data-org="VOMS">VOMS</a>') && flatG.includes('op-cur">Project') && !flatG.includes('data-branch="VOMS"'));
		const ind = page("indie", { org: "Independents", group: "Requiem" }, "Independents");
		draw("org page, independent group", () => ind);
		ok("org independent: only the group, no company link", ind.includes('op-cur">Requiem') && !ind.includes('data-org="Independents">Independents') && ind.includes("Req One"));
		const lo = page("loading", { org: "Hololive" });
		draw("org page, loading with no talents", () => lo);
		ok("org loading: spinner", lo.includes("spinner") && !lo.includes("No talents found"));
		S.op.data = { Hololive: { loading: true, d: null } };
		ok("org: nothing yet -> spinner", drawPage("org", { org: "Hololive" }).includes("loading-big"));
		const bad = page("bad", { org: "Hololive" });
		draw("org page, not ok", () => bad);
		ok("org not ok: Holodex key hint", bad.includes("Add a Holodex API key"));
		ok("org missing group: says so", page("hololive", { org: "Hololive", group: "Nope" }).includes("wasn't found"));
		// review fixes (2.8.0): branch pages show only their own alumni; a raw Holodex group name still finds its group;
		// no Holodex key -> the hint instead of "No talents found"
		const brHs = page("hololive", { org: "Hololive", branch: "HOLOSTARS" });
		ok("org branch: only that branch's alumni", !brHs.includes("Alumni") && page("hololive", { org: "Hololive", branch: "hololive" }).includes("Alumni &middot; 1"));
		ok("org group: a raw Holodex group name (link made before org_paths) finds the group", page("hololive", { org: "Hololive", group: "English -Myth-" }).includes('op-cur">Myth'));
		S.op.data = { Hololive: { loading: false, d: Object.assign(fakeOrgPage("loading", now), { loading: false, no_key: true }), t: Date.now() } };
		ok("org without a Holodex key and no talents: the key hint", drawPage("org", { org: "Hololive" }).includes("Add a Holodex API key"));
		// the talent page chip: company > branch > group links (with the app's group names), raw names without a mapping
		const view = (tab) => { const data = { main: "youtube:" + pekora, keys: ["youtube:" + pekora], followed: true, follows: [S.follows[0]], profile: null, profile_keys: [], graduated: null, accounts: { x: null, found: [] }, history: [], last_streamed: null };
			S.tp = { key: data.main, data, loading: false, postsAsked: true }; S.route = { name: "talent", params: { key: data.main, tab } }; return drawPage("talent", { key: data.main, tab }); };
		S.orgPaths = {};
		const raw = view("streams");
		ok("talent chip without a mapping: company link + raw group link", raw.includes('data-action="op-go" data-org="Hololive">Hololive</a>') && raw.includes("JP 3rd gen</a>") && !raw.includes("data-branch="));
		S.orgPaths = { Hololive: { "JP 3rd gen": { branch: "hololive", group: "Gen 3" } } };
		const mapped = view("streams");
		ok("talent chip: company > branch > group, each a link to its page", mapped.includes('data-org="Hololive">Hololive</a>') && mapped.includes('data-org="Hololive" data-branch="hololive">hololive</a>') && mapped.includes('data-org="Hololive" data-branch="hololive" data-group="Gen 3">Gen 3</a>') && mapped.includes("tp-chip tp-group"));
		S.orgPaths = { Hololive: { "JP 3rd gen": { branch: null, group: "Gen 3" } } };
		const nob = view("streams");
		ok("talent chip: no branch when the mapping has none", !nob.includes("data-branch=") && nob.includes('data-group="Gen 3"'));
		S.op.data = keep.data; S.route = keep.route; S.orgPaths = keep.paths; S.op.sum = keep.sum; S.tp = keep.tp;
	}
	// pieces drawn outside the routes
	for (const s of S.monitor.streams) draw("stream card " + s.key, () => streamItem(s));
	if (typeof hoverTalentHtml === "function") draw("hover talent", () => hoverTalentHtml("youtube:UCaaaaaaaaaaaaaaaaaaaaaa", S.profiles && S.profiles["youtube:UCaaaaaaaaaaaaaaaaaaaaaa"]));
	return results;
})();
`;

let results;
const __snapshots = [];          // optional: the drawn HTML of every page (3rd argument: a folder) for reviews
try {
	results = new Function("__defaults", "__snapshots", "__nologos", code)(defaults, __snapshots, Deno.args.includes("--no-logos"));
} catch (e) {
	console.log("FAIL loading the UI scripts: " + String(e && e.stack || e).split("\n").slice(0, 5).join("\n   "));
	Deno.exit(1);
}
await new Promise(r => queueMicrotask(r));          // let the first wave of async loaders settle
let failed = 0;
for (const r of results) {
	if (!r.ok) failed++;
	console.log((r.ok ? (r.warn ? "warn " : "ok   ") : "FAIL ") + r.name + (r.ok ? (r.warn ? " - " + r.warn : "") : "\n   " + r.err));
}
for (const a of asyncErrors) console.log("note async: " + a);
if (Deno.args[2]) {
	const dir = Deno.args[2];
	const css = [...index.matchAll(/"(css\/[^"]+\.css)"/g)].map(m => m[1]);
	const base = "file:///" + new URL(".", "file:///" + Deno.realPathSync(uiDir).split(String.fromCharCode(92)).join("/") + "/").pathname.replace(/^\//, "");
	const head = css.map(c => `<link rel="stylesheet" href="${base}${c}">`).join("");
	let i = 0;
	for (const [name, html] of __snapshots) {
		const file = `${dir}/${String(++i).padStart(3, "0")}-${name.replace(/[^a-z0-9]+/gi, "-").slice(0, 60)}.html`;
		Deno.writeTextFileSync(file, `<!doctype html><html><head><meta charset="utf-8">${head}</head><body class="accent-purple theme-black"><div id="content" class="content">${html}</div></body></html>`);
	}
	console.log(`snapshots: ${i} pages written to ${dir}`);
}
console.log(failed ? `SOME FAILED (${failed} of ${results.length})` : `ALL OK (${results.length} drawn)`);
Deno.exit(failed ? 1 : 0);

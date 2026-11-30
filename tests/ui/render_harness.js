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
	const draw = (name, fn) => {
		try {
			const out = fn();
			if (typeof out !== "string") throw new Error("returned " + typeof out + ", not HTML");
			if (out.includes("undefined") && /[>"]undefined[<"]/.test(out)) results.push({ name, ok: true, warn: "shows 'undefined'" });
			else results.push({ name, ok: true });
		} catch (e) {
			results.push({ name, ok: false, err: String(e && e.stack || e).split("\\n").slice(0, 4).join("\\n   ") });
		}
	};
	const route = (name, params = {}) => draw(name + (Object.keys(params).length ? " " + JSON.stringify(params) : ""), () => {
		S.route = { name, params };
		return ROUTES[name](params);
	});
	for (const name of Object.keys(ROUTES)) {
		if (name === "settings" || name === "channel" || name === "browse.game" || name === "profile") continue;
		route(name);
	}
	for (const [id] of SETTINGS_TABS) {
		route("settings", { tab: id });
		const out = (() => { try { S.route = { name: "settings", params: { tab: id } }; return ROUTES.settings({ tab: id }); } catch (e) { return ""; } })();
		if (!/settings-row/.test(out) && !["channels", "about"].includes(id)) results.push({ name: "settings tab " + id + " has settings", ok: false, err: "the tab is empty (rows not found)" });
	}
	route("settings", { tab: "main" });                         // an old link still works
	const q = S.qualities; S.qualities = [];                    // opened before the qualities arrived
	route("settings", { tab: "streaming" }); S.qualities = q;
	S.settingsQuery = "key"; route("settings", { tab: "general" }); S.settingsQuery = "";
	route("channel", { id: "UCaaaaaaaaaaaaaaaaaaaaaa", tab: "streams" });
	route("browse.game", { id: "minecraft", name: "Minecraft" });
	route("profile", { key: "youtube:UCaaaaaaaaaaaaaaaaaaaaaa" });
	// the Posts page in every filter, and with an old-format feed only
	S.route = { name: "tweets", params: {} };
	for (const src of ["", "x", "yt", "media", "replies", "quotes", "members"]) { S.tweets.src = src; draw("Posts, filter: " + (src || "all"), () => ROUTES.tweets({})); }
	S.tweets.src = "";
	S.feed.open = Object.fromEntries(Object.keys(S.feedById || {}).map(k => [k, true]));   // every thread opened
	draw("Posts, threads opened", () => ROUTES.tweets({}));
	localStorage.setItem("postsSeenIds", JSON.stringify(["x1001"]));                        // a later visit: some posts are new
	S.feed.active = false; draw("Posts, with new posts since last visit", () => ROUTES.tweets({}));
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
	// pieces drawn outside the routes
	for (const s of S.monitor.streams) draw("stream card " + s.key, () => streamItem(s));
	if (typeof hoverTalentHtml === "function") draw("hover talent", () => hoverTalentHtml("youtube:UCaaaaaaaaaaaaaaaaaaaaaa", S.profiles && S.profiles["youtube:UCaaaaaaaaaaaaaaaaaaaaaa"]));
	return results;
})();
`;

let results;
try {
	results = new Function("__defaults", code)(defaults);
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
console.log(failed ? `SOME FAILED (${failed} of ${results.length})` : `ALL OK (${results.length} drawn)`);
Deno.exit(failed ? 1 : 0);

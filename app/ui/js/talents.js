/* Talent name logos (e.g. Usada Pekora's 兎田ぺこら logo) instead of the plain name: on stream cards,
 * in the channel list, the hover card and the profile header.
 * From the Hololive Fan Wiki (core/sources/talentlogos.py) - the VTuber wiki's "own logos"
 * (core/sources/vtwiki.py) aren't used here: they're often emblems, not name logos. Setting: Settings > Gui > Talent logos. */
"use strict";

S.talentLogos = {};          // "provider:id" -> {src: blob: URL, light: needs a light backing, w, h}

// the backend sends data: URLs; each becomes a short blob: URL once, so the page HTML stays small and
// the browser decodes every logo only once. Width / height come from the PNG header (no layout jumps).
function pngSize(dataUrl) {
	try {
		const b = atob(dataUrl.split(",")[1].slice(0, 44));
		if (b.slice(1, 4) !== "PNG") return null;
		const n = i => ((b.charCodeAt(i) << 24) | (b.charCodeAt(i + 1) << 16) | (b.charCodeAt(i + 2) << 8) | b.charCodeAt(i + 3)) >>> 0;
		return { w: n(16), h: n(20) };
	} catch (e) { return null; }
}
function addTalentLogos(map) {
	for (const [key, v] of Object.entries(map || {})) {
		if (!v || !v.src) continue;
		let src = v.src;
		try {
			const [head, b64] = v.src.split(",");
			const bin = atob(b64), bytes = new Uint8Array(bin.length);
			for (let i = 0; i < bin.length; i++) bytes[i] = bin.charCodeAt(i);
			src = URL.createObjectURL(new Blob([bytes], { type: (head.match(/data:([^;]+)/) || [])[1] || "image/png" }));
		} catch (e) { /* keep the data: URL */ }
		const old = S.talentLogos[key];
		if (old && old.src.startsWith("blob:")) URL.revokeObjectURL(old.src);
		const size = pngSize(v.src) || {};
		S.talentLogos[key] = { src, light: !!v.light, w: size.w, h: size.h };
	}
}

function talentLogo(key) {
	if (!key || S.settings.talent_logos === false) return null;
	const t = S.talentLogos[key];
	return t && t.src ? t : null;
}
function talentLogoImg(key, name, cls = "") {
	const t = talentLogo(key);
	if (!t) return "";
	const ratio = t.w && t.h ? ` style="aspect-ratio:${t.w}/${t.h}"` : "";
	return `<img class="talent-logo ${cls} ${t.light ? "light" : ""}" src="${esc(t.src)}"${ratio} alt="${esc(name || "")}" title="${esc(name || "")}" decoding="async" draggable="false">`;
}

// stream cards: the name link shows the logo (the name stays in the tooltip)
const _streamItemNoTalent = streamItem;
streamItem = function (s) {
	const html = _streamItemNoTalent(s);
	const img = s && talentLogoImg(channelKeyOf(s), s.channel || s.handle);
	if (!img) return html;
	return html.replace(/(<a data-action="open-channel" title="[^"]*">)[\s\S]*?(<\/a>)/, (m, a, b) => a + img + b);
};

// channel list
const _channelItemNoTalent = channelItem;
channelItem = function (c, opts) {
	const html = _channelItemNoTalent(c, opts);
	const img = c && talentLogoImg(`${c.provider}:${c.id}`, c.name || c.handle);
	if (!img) return html;
	return html.replace(/(<a data-action="open-channel">)[\s\S]*?(<\/a>)/, (m, a, b) => a + img + b);
};

// hover card: the logo above the name
const _showHoverCardNoTalent = showHoverCard;
showHoverCard = function (li) {
	_showHoverCardNoTalent(li);
	const card = document.getElementById("hover-card");
	const s = streamFromEl(li);
	const img = s && talentLogoImg(channelKeyOf(s), s.channel, "hover");
	if (card && img) {
		card.insertAdjacentHTML("afterbegin", `<div class="hover-logo">${img}</div>`);
		// the card grew: keep it inside the window (it was placed before the logo was added)
		const top = parseFloat(card.style.top) || 8;
		card.style.top = Math.max(8, Math.min(window.innerHeight - card.offsetHeight - 8, top)) + "px";
	}
};

// profile page: the logo as the heading (the name stays as text next to it, smaller)
const _renderProfileNoTalent = ROUTES["profile"];
ROUTES["profile"] = function (p) {
	const html = _renderProfileNoTalent(p);
	const d = S.profile.key === p.key ? S.profile.data : null, f = followOf(p.key) || {};
	const img = talentLogoImg(p.key, (d && d.name) || f.name, "profile");
	return img ? html.replace(/<h2>/, () => `<h2 class="with-logo">${img}`) : html;
};

// Settings > Gui
const _renderSettingsNoTalent = ROUTES["settings"];
ROUTES["settings"] = function (p) {
	let html = _renderSettingsNoTalent(p);
	if (p.tab === "gui") {
		const r = row("fa-font", "Talent logos", "Show each talent's name logo (e.g. Pekora's) instead of their name on stream cards, in the channel list, the hover card and their profile. From the Hololive Fan Wiki and the Virtual YouTuber wiki, only for channels the wikis confirm.",
			chk("talent_logos", "Show talent logos instead of names"));
		// into the "Stream cards" box (orgs.js) when it ends the page, else a box of its own
		html = /<\/fieldset>\s*$/.test(html) ? html.replace(/<\/fieldset>\s*$/, () => r + "</fieldset>")
			: html + `<fieldset><legend>Talent logos</legend>${r}</fieldset>`;
	}
	return html;
};

async function loadTalentLogos() {
	try {
		addTalentLogos(await api().talent_logos());
		render(false);
	} catch (e) { /* backend not ready yet */ }
}
const _evtBeforeTalents = window.__evt;
window.__evt = (name, data) => {
	if (name === "talent-logos") {          // only the new / changed ones
		addTalentLogos(data);
		render(false);
		return;
	}
	_evtBeforeTalents(name, data);
	if (name === "monitor" && !S._talentLogosAsked) { S._talentLogosAsked = true; loadTalentLogos(); }
};

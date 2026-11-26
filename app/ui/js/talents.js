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
		if (!v || !v.src) {                       // removed (Reset logo)
			const old = S.talentLogos[key];
			if (old && old.src.startsWith("blob:")) URL.revokeObjectURL(old.src);
			delete S.talentLogos[key];
			continue;
		}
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
		S.talentLogos[key] = { src, light: !!v.light, w: size.w, h: size.h, own: v.own || false };
	}
}

function talentLogo(key) {
	if (!key || S.settings.talent_logos === false) return null;
	const t = S.talentLogos[key] || (typeof canonicalKey === "function" ? S.talentLogos[canonicalKey(key)] : null);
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

// right-click > Set logo... / Reset logo (followed channels; app.js adds these to its menus)
function talentMenuItems(key, name) {
	if (!key || !followOf(key)) return [];
	const own = S.talentLogos[key] && S.talentLogos[key].own === "set";      // a drop-in file isn't Reset here
	return ["-", { icon: "fa-picture-o", label: "Set logo...", run: () => openLogoDialog(key, name) },
		...(own ? [{ icon: "fa-undo", label: "Reset logo", run: async () => { const r = await api().reset_talent_logo(key); toast(r.message); } }] : [])];
}
function openLogoDialog(key, name) {
	S.logoKey = key;
	confirmModal(`Logo for ${esc(name || key)}`,
		`<p>Choose an image file or paste a link to an image (PNG, JPG or WebP). Empty space around it is trimmed; <i>Reset logo</i> in the same menu undoes it.</p>
		<div class="input-group"><input type="text" id="logo-src" placeholder="https://... or a file"><button type="button" class="btn btn-default" data-action="logo-browse" title="Choose an image file"><i class="fa fa-folder-open"></i></button></div>
		<div class="result" id="logo-result"></div>`,
		`<button type="button" class="btn btn-primary icon-and-text" data-action="logo-apply"><i class="fa fa-check"></i>Set logo</button>
		 <button type="button" class="btn btn-default icon-and-text" data-action="modal-dismiss"><i class="fa fa-times"></i>Cancel</button>`);
}
ACTIONS["logo-browse"] = async () => {
	const path = await api().browse_file("image", "");
	const input = document.getElementById("logo-src");
	if (path && input) input.value = path;
};
ACTIONS["logo-apply"] = async () => {
	const input = document.getElementById("logo-src"), out = document.getElementById("logo-result");
	if (!input) return;
	if (out) out.textContent = "Working...";
	const r = await api().set_talent_logo(S.logoKey, input.value);
	if (r.ok) { closeModal(); toast(r.message); } else if (out) out.textContent = r.message;
};

// Settings > Gui
const _renderSettingsNoTalent = ROUTES["settings"];
ROUTES["settings"] = function (p) {
	let html = _renderSettingsNoTalent(p);
	if (p.tab === "gui") {
		const r = row("fa-font", "Talent logos", "Show each talent's name logo (e.g. Pekora's) instead of their name on stream cards, in the channel list, the hover card and their profile. From the Hololive Fan Wiki and the Virtual YouTuber wiki (only for channels the wikis confirm), or your own: right-click a channel > Set logo, or put an image named after the channel (name, @handle or channel id) into data\\talent-logos.",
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

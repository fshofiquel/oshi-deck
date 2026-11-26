/* More in the hover card: the stream's tags + language, the talent (fan name, oshi mark, next
 * birthday / anniversary - from their profile), who else is in it (Holodex mentions, other POVs live)
 * and the first lines of the description (fetched on hover: Api.stream_description). */
"use strict";

S.hoverProfiles = {};        // "provider:id" -> profile (or null = none) for the hover card
S.descriptions = {};         // video id -> description text (only what was fetched)
S.descPending = {};          // video id -> the request on its way

function fitHoverCard(card) {
	// keep it inside the window after something was added to it
	const top = parseFloat(card.style.top) || 8;
	card.style.top = Math.max(8, Math.min(window.innerHeight - card.offsetHeight - 8, top)) + "px";
}
function hoverCardFor(key) {
	const card = document.getElementById("hover-card");
	return card && card.dataset.key === key ? card : null;
}

function hoverTalentHtml(key, p) {
	const rows = [];
	const fan = p && (p.fields || []).find(x => /^fan ?name$/i.test(x.label));
	if (fan) rows.push(`<span><i class="fa fa-heart"></i>${esc(fan.value)}</span>`);
	const mark = (S.wiki[key] && S.wiki[key].emoji) || (p && ((p.fields || []).find(x => /fan ?mark|oshi ?mark/i.test(x.label)) || {}).value);
	if (mark) rows.push(`<span class="hover-mark" title="Oshi mark">${typeof oshiMarkHtml === "function" ? oshiMarkHtml(mark) : esc(mark)}</span>`);
	const today = new Date();
	if (p && p.birthday) {
		const n = daysUntil(nextDate(p.birthday.month, p.birthday.day, today));
		rows.push(`<span title="Birthday"><i class="fa fa-birthday-cake"></i>${n <= 0 ? "Birthday today!" : `Birthday ${inDays(n)}`}</span>`);
	}
	if (p && p.debut && p.debut.date) {
		const dd = fromDayKey(p.debut.date), nd = nextDate(dd.getMonth() + 1, dd.getDate(), today), n = daysUntil(nd);
		const years = nd.getFullYear() - dd.getFullYear();
		if (years > 0) rows.push(`<span title="Debut ${esc(p.debut.date)}"><i class="fa fa-star"></i>${ordinal(years)} anniversary ${inDays(n)}</span>`);
	}
	return rows.length ? `<div class="hover-talent">${rows.join("")}</div>` : "";
}

function hoverCollabHtml(s) {
	const parts = [];
	// everyone in it, each with picture + full name (no "+N" here - this is where the names are read)
	const people = typeof collabPeople === "function" ? collabPeople(s) : [];
	if (people.length) {
		parts.push(`<div class="hc-label"><i class="fa fa-users"></i>With ${people.length} ${people.length === 1 ? "talent" : "talents"}</div>
			<div class="hc-people">${people.map(p => `<span class="hc-person">${p.avatar
				? `<img src="${esc(p.avatar)}" alt="" referrerpolicy="no-referrer">` : `<i class="fa fa-user-circle"></i>`}${esc(p.name)}</span>`).join("")}</div>`);
	}
	if (typeof collabGroups === "function") {
		const g = collabGroups(), num = g.byKey[s.key];
		const povs = num ? (g.members[num] || []).filter(k => k !== s.key)
			.map(k => S.monitor.streams.find(x => x.key === k)).filter(x => x && x.status === "live") : [];
		if (povs.length) parts.push(`<div><i class="fa fa-object-group"></i>Other POVs live: ${esc(povs.map(x => x.channel).join(", "))}</div>`);
	}
	return parts.length ? `<div class="hover-collab">${parts.join("")}</div>` : "";
}

const _showHoverCardNoMore = showHoverCard;
showHoverCard = function (li) {
	_showHoverCardNoMore(li);
	const card = document.getElementById("hover-card");
	const s = streamFromEl(li);
	if (!card || !s) return;
	card.dataset.key = s.key;
	const key = typeof canonicalKey === "function" ? canonicalKey(channelKeyOf(s)) : channelKeyOf(s);
	// the stream: language + all its tags, right under the title
	const lang = s.lang && LANG_NAMES[s.lang] ? `<span class="flag-pill lang" title="${esc(LANG_NAMES[s.lang])} stream${s.lang_unusual ? " (not their usual language)" : ""}"><i class="fa fa-language"></i>${LANG_LABELS[s.lang]}</span>` : "";
	// the collab's people are listed in full further down (the card's short "A, B +2" pill isn't repeated)
	const pills = lang + flagPills(streamFlags(s)) + (typeof statusPills === "function" ? statusPills(s) : "");
	const title = card.querySelector(".title");
	if (title && pills) title.insertAdjacentHTML("afterend", `<div class="hover-pills">${pills}</div>`);
	// who else is in it
	const facts = card.querySelector(".facts");
	const collab = hoverCollabHtml(s);
	if (facts && collab) facts.insertAdjacentHTML("afterend", collab);
	// the talent (their profile - fetched once, then from memory)
	if (key && S.profileKeys[key]) {
		const show = p => {
			const c = hoverCardFor(s.key), html = hoverTalentHtml(key, p);
			if (!c || !html || c.querySelector(".hover-talent")) return;
			(c.querySelector(".hover-org") || c.querySelector("header")).insertAdjacentHTML("afterend", html);
			fitHoverCard(c);
		};
		if (S.hoverProfiles[key]) show(S.hoverProfiles[key]);
		else api().profile(key).then(p => { if (p) S.hoverProfiles[key] = p; show(p); }).catch(() => {});      // none yet: asked again next time
	}
	// the description's first lines (YouTube)
	if (s.provider === "youtube" && s.video_id && !card.querySelector(".desc")) {
		const put = text => {
			const c = hoverCardFor(s.key);
			if (!c) return;
			const old = c.querySelector(".hover-desc");
			const lines = String(text || "").split("\n").map(x => x.trim()).filter(Boolean).slice(0, 6).join("\n");
			const short = lines.length > 420 ? lines.slice(0, 420) + "..." : lines;
			const html = short ? `<div class="hover-desc">${esc(short).replace(/\n/g, "<br>")}</div>` : "";
			if (old) old.outerHTML = html; else if (html) c.insertAdjacentHTML("beforeend", html);
			fitHoverCard(c);
		};
		if (s.video_id in S.descriptions) put(S.descriptions[s.video_id]);
		else {
			card.insertAdjacentHTML("beforeend", `<div class="hover-desc loading"><span class="spinner"></span> description...</div>`);
			// one request per video at a time; a failed one (null) isn't remembered, so a later hover asks again
			const req = S.descPending[s.video_id] || (S.descPending[s.video_id] = api().stream_description(s.video_id)
				.then(t => { if (typeof t === "string") S.descriptions[s.video_id] = t; return t; })
				.catch(() => null).finally(() => { delete S.descPending[s.video_id]; }));
			req.then(t => put(t || ""));
		}
	}
	fitHoverCard(card);
};

// a profile that changed (refreshed in the background) is fetched again on the next hover
const _evtBeforeHover = window.__evt;
window.__evt = (name, data) => {
	if (name === "profiles") S.hoverProfiles = {};
	_evtBeforeHover(name, data);
};

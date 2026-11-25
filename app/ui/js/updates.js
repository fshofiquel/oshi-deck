/* Updates of the components the app relies on (backend: core/desktop/updates.py, core/desktop/components.py):
 * a title-bar icon with the number of updates, and a popup on the first start of the day listing
 * the important ones (optional ones - deno - only show in the icon's list). */
"use strict";

S.updates = { items: [], count: 0, popup: false };
S.updatesPopupShown = false;

function renderUpdatesIcon() {
	const btn = $("#btn-updates");
	if (!btn) return;
	const n = S.updates.count || 0;
	btn.classList.toggle("btn-hidden", n === 0);
	$("#updates-count").textContent = n;
	btn.title = n ? `${n} update${n === 1 ? "" : "s"} available - click to see` : "Everything is up to date";
}

function updatesDialog(fromStartup) {
	// optional ones (deno) are listed too, just not ticked
	const items = S.updates.items.filter(i => i.pending);
	S.updatesDlg = { fromStartup, items: items.map(i => i.id) };
	const rows = items.map(i => {
		const page = i.id === "streamlink" || (i.id === "mpv" && !i.can_update);
		return `<li class="upd-item" data-id="${i.id}">
			${page ? `<i class="fa fa-external-link upd-pagemark" title="Opens its release page"></i>`
				: `<div class="check-box ${i.optional ? "" : "checked"}" data-action="upd-toggle" data-id="${i.id}"><i></i></div>`}
			<div class="upd-text"><b>${esc(i.label)}</b>${i.optional ? ' <em class="upd-optional">(optional)</em>' : ""} <span>${esc(i.current || "?")} &rarr; ${esc(i.latest || "?")}</span>
				${i.note ? `<small>${esc(i.note)}</small>` : ""}
				<span class="upd-status" id="upd-status-${i.id}"></span></div>
			${page ? `<button type="button" class="btn btn-default small" data-action="open-url" data-url="${esc(i.page || "https://github.com/streamlink/windows-builds/releases/latest")}">Open release page</button>` : ""}
			<a class="upd-skip" data-action="upd-skip" data-id="${i.id}" data-version="${esc(i.latest || "")}" title="Don't remind me about this version">Skip this version</a>
		</li>`;
	}).join("");
	S.modalOther = `<div class="modal-dialog updates-dialog"><div class="modal-header"><i class="fa fa-arrow-circle-up"></i> ${fromStartup ? "Some components are out of date" : "Updates"}</div>
		<div class="modal-body">
			${items.length ? `<p>${fromStartup ? "These programs the app relies on have newer versions. Update now?" : "Newer versions of the programs the app relies on:"}</p><ul class="upd-list">${rows}</ul>
			<p class="hint">yt-dlp keeps a backup of the old version; mpv runs its own updater (your scripts and uosc aren't touched); the chat extensions load after an app restart.</p>`
			: `<p>Everything is up to date.</p>`}
		</div>
		<div class="modal-footer left">
			${items.length ? `<button type="button" class="btn btn-success icon-and-text" data-action="upd-run"><i class="fa fa-download"></i>Update selected</button>` : ""}
			<button type="button" class="btn btn-default icon-and-text" data-action="${fromStartup ? "upd-later" : "modal-dismiss"}"><i class="fa fa-clock-o"></i>${fromStartup ? "Later" : "Close"}</button>
			${!fromStartup ? `<button type="button" class="btn btn-default icon-and-text" data-action="upd-recheck"><i class="fa fa-refresh"></i>Check again</button>` : ""}
		</div></div>`;
	renderModal();
}

function applyUpdates(summary) {
	S.updates = summary || S.updates;
	renderUpdatesIcon();
	// the startup popup: once per app session, when something important is out of date
	if (S.updates.popup && !S.updatesPopupShown && !S.modalSession && !S.modalOther) {
		S.updatesPopupShown = true;
		updatesDialog(true);
	}
}

Object.assign(ACTIONS, {
	"app-restart": el => {
		el.disabled = true;
		el.innerHTML = '<span class="spinner"></span> Restarting...';
		api().app_restart();
	},
	"updates-open": () => updatesDialog(false),
	"upd-toggle": el => el.classList.toggle("checked"),
	"upd-later": async () => { applyUpdates(await api().updates_later()); closeModal(); },
	"upd-recheck": async el => {
		el.disabled = true;
		el.innerHTML = '<span class="spinner"></span> Checking...';
		applyUpdates(await api().updates_recheck(null));
		updatesDialog(false);
	},
	"upd-skip": async el => {
		applyUpdates(await api().updates_skip(el.dataset.id, el.dataset.version));
		const li = el.closest(".upd-item");
		if (li) li.remove();
	},
	"upd-run": async el => {
		const ids = [...document.querySelectorAll(".updates-dialog .check-box.checked")].map(c => c.dataset.id);
		if (!ids.length) return toast("Tick what to update first");
		el.disabled = true;
		for (const id of ids) {
			const st = $("#upd-status-" + id);
			if (st) { st.className = "upd-status"; st.innerHTML = '<span class="spinner"></span> Updating...'; }
			const r = await api().component_update(id);
			if (st) { st.className = "upd-status " + (r.ok ? "ok" : "err"); st.textContent = r.message || ""; }
		}
		applyUpdates(await api().updates_recheck(ids));
		el.innerHTML = '<i class="fa fa-check"></i>Done';
		// the chat extensions load on the next start: offer it right here
		if (ids.some(id => id === "livetl" || id === "ubol") && !document.querySelector(".updates-dialog [data-action=app-restart]")) {
			el.insertAdjacentHTML("afterend", `<button type="button" class="btn btn-primary icon-and-text" data-action="app-restart"><i class="fa fa-repeat"></i>Restart app now</button>`);
		}
	},
});

const _evtBeforeUpdates = window.__evt;
window.__evt = (name, data) => {
	if (name === "updates") return applyUpdates(data);
	_evtBeforeUpdates(name, data);
};
// results from earlier today come with the app's start data: show them once the app has started
const _bootNoUpdates = boot;
boot = async function () {
	await _bootNoUpdates.apply(this, arguments);
	applyUpdates(S.updates);
};

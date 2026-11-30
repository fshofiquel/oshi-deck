/* Posts feed: the full-window image / video viewer (arrows, zoom with click or wheel, drag to pan). */
"use strict";


/* ------------------------------------------------------------ viewer */
function viewerMedia(m, pid) {
	if (m.type === "photo") return `<img class="fd-vimg" src="${esc(imgSize(m.url, "large"))}" alt="${esc(m.alt)}" draggable="false">`;
	const gif = m.type === "gif";
	return `<video class="fd-vid fd-vvid" src="${esc(m.url)}" ${m.poster ? `poster="${esc(imgSize(m.poster, "large"))}"` : ""} ${gif ? "muted loop" : "controls"} autoplay playsinline data-pid="${esc(pid)}"></video>`;
}
function showViewer() {
	const v = S.feed.view, p = S.feedById[v.pid];
	const m = p.media[v.i], n = p.media.length;
	v.zoom = false; v.x = 0; v.y = 0;
	const label = p.kind === "x" ? "X" : "YouTube";
	v.el.innerHTML = `<div class="fd-stage">${viewerMedia(m, p.id)}</div>
		<div class="fd-vtop"><span class="fd-count">${n > 1 ? `${v.i + 1} / ${n}` : ""}</span>
			<span class="fd-vbtns"><button type="button" data-action="fv-orig"><i class="fa fa-download"></i> Open original</button>
			<button type="button" data-action="fv-open"><i class="fa fa-external-link"></i> Open on ${label}</button>
			<button type="button" class="icon" data-action="fv-close" title="Close (Esc)"><i class="fa fa-times"></i></button></span></div>
		${n > 1 ? `<button type="button" class="fd-nav prev" data-action="fv-prev" title="Previous"><i class="fa fa-chevron-left"></i></button>
			<button type="button" class="fd-nav next" data-action="fv-next" title="Next"><i class="fa fa-chevron-right"></i></button>` : ""}`;
	for (const d of [-1, 1]) {                              // preload the neighbours
		const nb = p.media[(v.i + d + n) % n];
		if (nb && nb.type === "photo") new Image().src = imgSize(nb.url, "large");
	}
}
function openViewer(pid, i) {
	const p = S.feedById[pid];
	if (!p || !p.media[i]) return;
	closeViewer();
	const el = document.createElement("div");
	el.className = "fd-viewer";
	document.body.appendChild(el);
	S.feed.view = { pid, i, zoom: false, x: 0, y: 0, el };
	el.addEventListener("click", e => { if (e.target === el || e.target.classList.contains("fd-stage")) closeViewer(); });
	el.addEventListener("wheel", viewerWheel, { passive: false });
	el.addEventListener("pointerdown", viewerPointer);
	document.addEventListener("keydown", viewerKey, true);
	showViewer();
}
function closeViewer() {
	const v = S.feed.view;
	if (!v) return;
	v.el.remove();
	S.feed.view = null;
	document.removeEventListener("keydown", viewerKey, true);
}
function stepViewer(d) {
	const v = S.feed.view, p = v && S.feedById[v.pid], n = p && p.media ? p.media.length : 0;
	if (n < 2) return;
	v.i = (v.i + d + n) % n;
	showViewer();
}
function viewerKey(e) {
	const act = { Escape: closeViewer, ArrowLeft: () => stepViewer(-1), ArrowRight: () => stepViewer(1) }[e.key];
	if (!act) return;
	e.preventDefault(); e.stopPropagation();
	act();
}
function applyZoom() {
	const v = S.feed.view, img = v && v.el.querySelector(".fd-vimg");
	if (!img) return;
	img.classList.toggle("zoomed", v.zoom);
	img.style.transform = v.zoom ? `translate(${v.x}px, ${v.y}px) scale(2.5)` : "";
}
function setZoom(on) {
	const v = S.feed.view;
	if (!v) return;
	v.zoom = on;
	if (!on) { v.x = 0; v.y = 0; }
	applyZoom();
}
function viewerWheel(e) {
	if (!e.target.classList.contains("fd-vimg") && !e.target.classList.contains("fd-stage")) return;
	e.preventDefault();
	setZoom(e.deltaY < 0);
}
// click on the picture toggles zoom; dragging while zoomed pans
function viewerPointer(e) {
	const v = S.feed.view;
	if (!v || !e.target.classList.contains("fd-vimg")) return;
	e.preventDefault();
	const sx = e.clientX, sy = e.clientY, ox = v.x, oy = v.y;
	let moved = false;
	const move = ev => {
		if (!v.zoom) return;
		const dx = ev.clientX - sx, dy = ev.clientY - sy;
		if (Math.abs(dx) + Math.abs(dy) > 4) moved = true;
		v.x = ox + dx; v.y = oy + dy;
		applyZoom();
	};
	const up = () => {
		window.removeEventListener("pointermove", move);
		window.removeEventListener("pointerup", up);
		if (!moved && S.feed.view === v) setZoom(!v.zoom);
	};
	window.addEventListener("pointermove", move);
	window.addEventListener("pointerup", up);
}
const viewerPost = () => S.feed.view && S.feedById[S.feed.view.pid];

/* The streaming dialog (launching / choosing quality / errors with their help text) and the
 * generic confirm dialog. */
"use strict";


/* ------------------------------------------------------- streaming modal */
const ERROR_HEADERS = {
	log: "Error: Couldn't launch the stream",
	provider: "Error: Streamlink misconfiguration",
	player: "Error: Player misconfiguration",
	"unable-to-open": "Error: Unable to open stream",
	"no-streams-found": "Error: No streams found",
	timeout: "Error: Timeout",
	"ytdlp-outdated": "Error: yt-dlp needs an update",
	internal: "Error",
};
const ERROR_BODIES = {
	provider: "Please check your settings and/or (re)install Streamlink.",
	player: "Please check your player settings.",
	"unable-to-open": "Streamlink was unable to open the stream.",
	"no-streams-found": "Streamlink was unable to find the stream. It may have gone offline, or it is members-only.",
	timeout: "Either the channel has gone offline, or your connection has been interrupted.",
	"ytdlp-outdated": "YouTube changed its player, and this version of yt-dlp can't open it yet. The yt-dlp team usually ships a fix within a day or two - update it below (the current version is kept as a backup).",
};

// auto = opened by a launch (not by the user): small corner card while it starts, gone once it plays;
// the full dialog only when it needs the user (quality pick, error, stream ended) or they open it themselves
function openSessionModal(id, auto = false) {
	// 2.9.1: a stream that plays in the watch page shows its state (quality pick, errors) there - no automatic dialog
	// (the page's session event can come before launch() returns, so the page can't close it reliably afterwards)
	if (auto && S.sessions[id] && S.sessions[id].embed) return;
	const st = S.sessions[id] && S.sessions[id].state;
	S.modalSession = id;
	S.modalAuto = !!auto && st !== "watching";      // e.g. a notification click for a stream that already plays: full dialog
	S.modalOther = null;
	S.modalShowLog = false;
	renderModal();
}
function closeModal() {
	S.modalSession = null;
	S.modalAuto = false;
	S.modalOther = null;
	renderModal();
}
function modalLog(sess, cls = "") {
	const lines = sess.log.filter(l => l.level !== "debug" || cls.includes("tall")).slice(-60);
	return `<div class="modal-log ${cls}" data-selectable><ul>${lines.map(l => `<li class="${l.level}">${esc(l.line)}</li>`).join("")}</ul></div>`;
}
function renderModal() {
	const svc = $("#modal-service");
	if (S.modalOther) {
		svc.classList.remove("mini");               // a confirm / update dialog is never the small launch card
		svc.innerHTML = S.modalOther;
		svc.classList.add("active");
		S.modalRenderedFor = null;
		return;
	}
	let sess = S.modalSession && S.sessions[S.modalSession];
	if (sess && S.modalAuto && sess.state === "watching") {     // it plays: the Now playing bar has it from here
		S.modalSession = null;
		S.modalAuto = false;
		sess = null;
	}
	svc.classList.toggle("mini", !!(sess && S.modalAuto && ["preparing", "launching"].includes(sess.state)));
	if (!sess) {
		svc.classList.remove("active");
		S.modalRenderedFor = null;
		return;
	}
	if (svc.classList.contains("mini")) {
		const s = sess.stream, last = (sess.log || []).filter(l => l.level !== "debug").slice(-1)[0];
		svc.innerHTML = `<div class="modal-mini" data-session="${sess.id}">
			<span class="spinner"></span>
			<div class="mm-text"><div class="mm-name">Starting ${esc(s.channel || s.handle || "stream")}...</div>
				<div class="mm-sub">${esc(last ? last.line : (s.title || ""))}</div></div>
			<button type="button" class="np-btn" data-action="open-dialog" title="Show details"><i class="fa fa-expand"></i></button>
			<button type="button" class="np-btn" data-action="close-session" title="Stop"><i class="fa fa-times"></i></button>
		</div>`;
		svc.classList.add("active");
		S.modalRenderedFor = null;
		return;
	}
	const s = sess.stream;
	const name = esc(s.channel || s.handle || "stream");
	const chan = `<a data-action="open-session-channel">`;
	let html;
	const footerMain = (hideLog) => `<div class="modal-footer">
		<div class="button-list-horizontal-wide">
			<button type="button" class="btn btn-primary" data-action="modal-continue" title="Continue"><i class="fa fa-arrow-left"></i></button>
			<button type="button" class="btn btn-danger" data-action="close-session" title="Close stream"><i class="fa fa-times"></i></button>
			<button type="button" class="btn btn-log ${sess.warning ? "btn-danger" : "btn-info"} ${hideLog ? "invisible" : ""}" data-action="modal-log" title="Toggle Streamlink log"><i class="fa ${sess.warning ? "fa-exclamation" : "fa-ellipsis-v"}"></i></button>
		</div>
		<div class="button-list-horizontal-wide">
			<button type="button" class="btn btn-hint" data-action="session-chat" title="Open chat"><i class="fa fa-comments"></i></button>
			<button type="button" class="btn btn-info" data-action="session-share" title="Copy stream URL to clipboard"><i class="fa fa-share-alt"></i></button>
			<button type="button" class="btn btn-primary" data-action="open-session-channel" title="Open channel in browser"><i class="fa ${providerIcon(s.provider)}"></i></button>
		</div>
		${qualityDropdown(sess)}
	</div>`;
	if (sess.state === "choosing") {
		// pick the quality first; nothing plays until "Launch"
		const names = (sess.available || []).slice().sort((a, b) => streamHeight(b) - streamHeight(a));
		if (!S.choice || S.choice.sid !== sess.id) {
			S.choice = { sid: sess.id, quality: pickDefaultQuality(names, sess.quality), makeDefault: false,
				chat: !!S.settings.chat_on_launch };
		}
		html = `<div class="modal-header">${chan}Launch: ${name}</a></div>
			<div class="modal-body">
				${s.title ? `<section class="content launch-title" data-selectable>${esc(s.title)}</section>` : ""}
				<p class="launch-label">Quality</p>
				<div class="radio-buttons horizontal launch-qualities">${names.map(n =>
					`<button type="button" class="btn ${n === S.choice.quality ? "checked" : ""}" data-action="choose-quality" data-value="${esc(n)}">${esc(qualityLabel(n))}</button>`).join("")}</div>
				<div class="check-box ${S.choice.makeDefault ? "checked" : ""}" data-action="choose-default" style="margin-top:.75em"><i></i><div><div>Make this my default</div></div></div>
				<div class="check-box ${S.choice.chat ? "checked" : ""}" data-action="choose-chat" style="margin-top:.4em;margin-left:1.5em"><i></i><div><div>Open chat${S.settings.chat_docked !== false ? " (docked to the player)" : ""}</div></div></div>
			</div>
			<div class="modal-footer left">
				<button type="button" class="btn btn-success icon-and-text" data-action="confirm-launch" title="Launch (Enter)"><i class="fa fa-play"></i>Launch</button>
				<button type="button" class="btn btn-danger icon-and-text" data-action="close-session"><i class="fa fa-times"></i>Cancel</button>
			</div>`;
	} else if (sess.state === "preparing") {
		html = `<div class="modal-header">Preparing, please wait</div>
			<div class="modal-body loading"><span class="spinner"></span></div>
			<div class="modal-footer left"><button type="button" class="btn btn-danger icon-and-text" data-action="close-session"><i class="fa fa-times"></i>Abort</button></div>`;
	} else if (sess.state === "launching") {
		html = `<div class="modal-header">${chan}Launching: ${name}</a></div>
			<div class="modal-body">Waiting for Streamlink to launch the stream...</div>
			${modalLog(sess, "tall")}${footerMain(true)}`;
	} else if (sess.state === "watching") {
		html = `<div class="modal-header">${chan}Watching: ${name}</a></div>
			<div class="modal-body">
				${s.game ? `<div class="game"><i class="fa fa-gamepad"></i> ${esc(s.game)}</div>` : ""}
				<div class="stats-row">${sess.vod
					? `<span title="Position"><i class="fa fa-play"></i>${fmtTime(sess.pos)} / ${fmtTime(sess.duration)}</span>
					   <span title="Views"><i class="fa fa-eye"></i>${esc((s.views_text || "").replace(/ views?$/, "") || "-")}</span>`
					: `<span title="Online since ${esc(fmtDate(s.started_at))}"><i class="fa fa-clock-o"></i>${hoursFromNow(s.started_at)}</span>
					   <span title="Current viewers"><i class="fa fa-users"></i>${fmtViewers(s.viewers)}</span>`}
					<span title="Quality"><i class="fa fa-sliders"></i>${esc(qualityLabel(sess.quality))}</span>
				</div>
				${S.modalShowLog ? modalLog(sess) : `<section class="content" data-selectable>${esc(s.title || "")}</section>`}
			</div>${footerMain(false)}`;
	} else if (sess.state === "ended") {
		html = sess.vod
			? `<div class="modal-header">${chan}Video closed: ${name}</a></div>
			<div class="modal-body">Stopped at ${fmtTime(sess.pos)}${sess.duration ? ` of ${fmtTime(sess.duration)}` : ""}. Your position has been saved.</div>
			<div class="modal-footer left">
				<button type="button" class="btn btn-danger icon-and-text" data-action="close-session"><i class="fa fa-times"></i>Close</button>
				<button type="button" class="btn btn-success icon-and-text" data-action="restart-session"><i class="fa fa-play"></i>Resume</button>
				<button type="button" class="btn btn-info icon-and-text" data-action="restart-session" data-from-start="1"><i class="fa fa-step-backward"></i>Start over</button>
			</div>`
			: `<div class="modal-header">${chan}Stream ended: ${name}</a></div>
			<div class="modal-body">Do you want to restart the stream now?</div>
			<div class="modal-footer left">
				<button type="button" class="btn btn-danger icon-and-text" data-action="close-session"><i class="fa fa-times"></i>Close</button>
				<button type="button" class="btn btn-success icon-and-text" data-action="restart-session"><i class="fa fa-play"></i>Restart</button>
			</div>`;
	} else {
		const kind = (sess.error && sess.error.kind) || "internal";
		const msg = (sess.error && sess.error.message) || "";
		const extra = ERROR_BODIES[kind] || "";
		html = `<div class="modal-header">${esc(ERROR_HEADERS[kind] || "Error")}</div>
			<div class="modal-body error" data-selectable>${esc(msg)}${extra ? `<br><br>${esc(extra)}` : ""}</div>
			${sess.log.length ? modalLog(sess, "tall") : ""}
			<div class="modal-footer left">
				<button type="button" class="btn btn-danger icon-and-text" data-action="close-session"><i class="fa fa-times"></i>Close</button>
				${kind === "ytdlp-outdated" ? `<button type="button" class="btn btn-primary icon-and-text" data-action="ytdlp-update-restart"><i class="fa fa-download"></i>Update yt-dlp and restart</button>` : ""}
				<button type="button" class="btn btn-success icon-and-text" data-action="restart-session"><i class="fa fa-play"></i>Restart</button>
			</div>`;
	}
	// Streamlink output arrives line by line and re-renders this dialog: only animate it when it opens,
	// and don't touch it while the quality list is open
	const sameDialog = S.modalRenderedFor === sess.id && svc.classList.contains("active");
	if (sameDialog && svc.querySelector(".drop-down.expanded")) return;
	svc.innerHTML = `<div class="modal-dialog streaming modal-streaming ${sameDialog ? "no-anim" : ""}" data-session="${sess.id}">${html}</div>`;
	svc.classList.add("active");
	S.modalRenderedFor = sess.id;
	const log = $(".modal-log", svc);
	if (log) log.scrollTop = log.scrollHeight;
}

function confirmModal(header, body, buttons) {
	S.modalOther = `<div class="modal-dialog"><div class="modal-header">${header}</div><div class="modal-body">${body}</div>
		<div class="modal-footer left">${buttons}</div></div>`;
	renderModal();
}

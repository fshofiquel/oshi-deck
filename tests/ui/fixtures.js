// Hand-written app state for the page render tests (tests/ui/render_harness.js). Shapes as the backend
// sends them - with old formats mixed in on purpose (tweets from before 1.27, quotes without name/media,
// streams without flags...). No real data. Loaded in the scripts' scope: fillFixtures(S, now, defaults).
function fillFixtures(S, now, defaults) {
	const yt1 = "UCaaaaaaaaaaaaaaaaaaaaaa", yt2 = "UCbbbbbbbbbbbbbbbbbbbbbb", yt3 = "UCcccccccccccccccccccccc";
	S.settings = Object.assign({}, defaults, { youtube_api_key: "AIzaFAKE", holodex_key: "FAKE", tweets_enabled: true });
	S.draft = JSON.parse(JSON.stringify(S.settings));
	S.version = "test";
	S.qualities = [{ id: "best", label: "Best" }, { id: "1080p60", label: "1080p60" }, { id: "720p", label: "720p" }];
	S.follows = [
		{ provider: "youtube", id: yt1, name: "Pekora Ch. 兎田ぺこら", handle: "@usadapekora", avatar: "https://yt3.ggpht.com/a", added: now - 86400 * 300 },
		{ provider: "youtube", id: yt2, name: "Kronii Ch.", handle: "@ourokronii", avatar: "", added: now - 86400 * 10 },
		{ provider: "youtube", id: yt3, name: "Bao The Whale VODs", handle: "@BaoTheWhaleVODs" },
		{ provider: "twitch", id: "110059426", name: "bao", handle: "bao", avatar: "https://static-cdn.jtvnw.net/x.png" },
		{ provider: "kick", id: "somekick", name: "Talent (Kick)", handle: "somekick" },
		{ provider: "bilibili", id: "live:123", name: "Talent (bilibili)" },
	];
	const live = { key: `youtube:vid1`, provider: "youtube", status: "live", video_id: "vid1", channel_key: `youtube:${yt1}`, channel_id: yt1,
		channel: "Pekora Ch. 兎田ぺこら", handle: "@usadapekora", avatar: "", title: "【Minecraft】ぺこらの建築 #hololive", viewers: 23456,
		started_at: now - 3600, scheduled_at: now - 3700, premiere: false, thumbnail: "https://i.ytimg.com/vi/vid1/hqdefault_live.jpg", game: "", url: "https://www.youtube.com/watch?v=vid1",
		flags: { karaoke: false, unarchived: false, members_only: false, events: [] }, lang: "ja", lang_unusual: false, tags: ["Minecraft"] };
	const upBig = Object.assign({}, live, { key: "youtube:vid2", video_id: "vid2", status: "upcoming", viewers: null, started_at: null, scheduled_at: now + 7200,
		channel_key: `youtube:${yt2}`, channel_id: yt2, channel: "Kronii Ch.", title: "【3D LIVE】Birthday concert!", flags: { karaoke: true, unarchived: true, members_only: false, events: ["3d", "birthday", "concert"] }, lang: "en" });
	const upPlain = Object.assign({}, live, { key: "youtube:vid3", video_id: "vid3", status: "upcoming", scheduled_at: now + 3 * 86400, started_at: null, flags: undefined, lang: undefined, tags: undefined });
	const twitch = { key: "twitch:bao", provider: "twitch", status: "live", channel_key: "twitch:110059426", channel: "bao", handle: "bao", title: "cooking", viewers: 5000,
		started_at: now - 1200, thumbnail: "https://static-cdn.jtvnw.net/previews-ttv/live_user_bao-{width}x{height}.jpg", game: "Just Chatting", url: "https://www.twitch.tv/bao" };
	const kick = { key: "kick:somekick", provider: "kick", channel_key: "kick:somekick", channel: "Talent (Kick)", handle: "somekick", title: "Talent is live on Kick",
		status: "live", started_at: null, viewers: null, thumbnail: "", url: "https://kick.com/somekick", avatar: "" };
	const space = { key: "x:space:1ABCDEFG", provider: "x", channel_key: `youtube:${yt1}`, channel: "Pekora", handle: "pekora", title: "X Space", status: "live",
		started_at: now - 300, viewers: null, thumbnail: "", url: "https://x.com/i/spaces/1ABCDEFG", avatar: "", space_id: "1ABCDEFG" };
	const placeholder = { key: "holodex:ph1", provider: "web", placeholder: "event", status: "upcoming", channel_key: `youtube:${yt1}`, channel: "hololive", title: "hololive 6th fes.",
		scheduled_at: now + 5 * 86400, url: "https://example.com", thumbnail: "" };
	S.monitor = { streams: [live, upBig, upPlain, twitch, kick, space, placeholder], channel_status: { [`youtube:${yt1}`]: "live", [`youtube:${yt2}`]: "upcoming", "twitch:110059426": "live" },
		last_check: now - 60, checking: false, progress: [10, 10], error: "", mode: "api", percent: 100,
		steps: [{ id: "feeds", label: "New videos", state: "done", done: 3, total: 3 }], channel_langs: { [`youtube:${yt1}`]: ["ja"] } };
	S.tags = { channels: { [yt1]: { org: "Hololive", suborg: "JP 3rd gen", group: "3rd Generation" }, [yt2]: { org: "Hololive", suborg: "EN Promise", group: null } },
		videos: { vid1: "Minecraft" }, mentions: { vid2: [[yt1, "Pekora", "https://yt3.ggpht.com/a"]] } };
	S.wiki = { [`youtube:${yt1}`]: { emoji: "👯", page: "Usada Pekora", org: "hololive", gen: "3rd Generation" } };
	S.holodex = { enabled: true, total: 3, looked_up: 3, tracked: 2, topics: 1, action: "", error: "", busy: false, last_topics: now - 100 };
	S.sessions = { s1: { id: "s1", state: "watching", quality: "best", stream: live, vod: false } };
	S.log = [{ t: now, source: "monitor", level: "info", line: "Checked 3 channels" }, { t: now, source: "tweets", level: "warning", line: "<b>escaped?</b>" }];
	S.account = { name: "Viewer", handle: "@viewer", avatar: "", via: "cookies" };
	S.signedIn = true; S.xSignedIn = true;
	S.backup = { backup: { time: now - 3600, file: "OshiDeck-backup-x.zip", error: "", folder: "C:\\backups" }, drive: { configured: true, signed_in: false, last_upload: 0, error: "" } };
	if (S.tweets) {
		S.tweets.list = [
			// new format (1.27+): media dicts, counts, thread ids, note, quote with media
			{ id: "1002", key: `youtube:${yt1}`, name: "Pekora", handle: "pekora", date: now - 100, text: "続き https://x.com/i/spaces/1ABCDEFG", url: "https://x.com/pekora/status/1002",
				is_reply: true, reply_to: "pekora", conv: "1001", reply_id: "1001", lang: "ja", note: "Readers added context",
				media: [{ type: "video", url: "https://video.twimg.com/v.mp4", poster: "https://pbs.twimg.com/p.jpg?name=orig", w: 1280, h: 720, duration: 31 },
					{ type: "gif", url: "https://video.twimg.com/g.mp4", poster: null, w: null, h: null },
					{ type: "photo", url: "https://pbs.twimg.com/media/A?format=jpg&name=orig", w: 1200, h: 675, alt: "<b>alt</b>" }],
				counts: { likes: 1234, reposts: 0, replies: null, quotes: 2, views: 1500000 },
				quote: { handle: "other", name: "Other", text: "quoted", media: [{ type: "photo", url: "https://pbs.twimg.com/q?format=jpg&name=orig" }], url: "https://x.com/other/status/9" } },
			{ id: "1001", key: `youtube:${yt1}`, name: "Pekora", handle: "pekora", date: now - 200, text: "スレッド 1/2", url: "https://x.com/pekora/status/1001",
				is_reply: false, conv: "1001", lang: "ja", media: [], counts: {} },
			// old format (before 1.27): image URL strings, quote {handle, text}, no counts / lang / conv
			{ id: "900", key: `youtube:${yt2}`, name: "Kronii", handle: "ourokronii", date: now - 90000, text: "Halo semuanya nanti malam jam 8 aku stream ya",
				url: "https://x.com/ourokronii/status/900", media: ["https://pbs.twimg.com/media/B?format=jpg&name=small"], quote: { handle: "x", text: "old quote" }, is_reply: true, reply_to: "someone" },
			{ id: "800", key: `youtube:${yt2}`, name: null, handle: "ourokronii", date: now - 200000, text: null, url: null, media: null, quote: null, is_reply: false },
		];
		S.tweets.posts = [
			{ id: "p1", key: `youtube:${yt2}`, channel: "Kronii Ch.", date: now - 3000, text: "Members post <script>x</script>", url: "https://www.youtube.com/post/p1",
				images: ["https://yt3.ggpht.com/img"], poll: { choices: [{ text: "A < B", percent: null }, { text: "C", percent: 40 }] }, video: { id: "vid1", title: "A video" }, members_only: true },
			{ id: "p2", key: `youtube:${yt1}`, channel: "Pekora", date: now - 5000, text: "", url: "https://www.youtube.com/post/p2", images: null, poll: null, video: null },
		];
		S.tweets.activity = { enabled: true, done: 2, total: 2, busy: false, error: "" };
		S.tweets.pactivity = { done: 2, total: 3, busy: true, signed_in: true };
		S.tweets.loadedAt = Date.now();
	}
	S.spaceStates = { "1ABCDEFG": "live" };
	S.restoreStatus = { result: null, pending: { state: "failed", error: "PermissionError: locked <b>", source: "backup-x.zip" },
		last: { time: now - 3600, source: "StreamlinkYouTubeGUI-backup-2026-11-01-0000.zip", backup_date: now - 86400 * 29, kind: "restore", undo: true } };
	S.translations = { "x1001": { text: "Thread 1/2", source: "ja", by: "DeepL" }, "x900": { error: "DeepL is busy" } };
}

// A fake api().org_page(org) answer (js/orgpage.js): Hololive with three branches (alumni, an official channel), a flat org, an indie group
function fakeOrgPage(kind, now) {
	const t = (id, name, extra) => Object.assign({ id, name, english_name: "", photo: "https://yt3.ggpht.com/" + id, group_raw: "", subscribers: 1200000, inactive: false, twitter: "" }, extra || {});
	const pek = t("UCaaaaaaaaaaaaaaaaaaaaaa", "Usada Pekora Ch.", { english_name: "Usada Pekora" }), kro = t("UCbbbbbbbbbbbbbbbbbbbbbb", "Ouro Kronii Ch.", { english_name: "Ouro Kronii" });
	const gigi = t("UCgigi0000000000000000", "Gigi <Murin>", { english_name: "Gigi Murin", group_raw: "English -Myth-" }), ex = t("UCalum0000000000000000", "Old <Talent>", { group_raw: "English -Myth-", inactive: true });
	const links = [{ kind: "website", url: "https://hololivepro.com/" }, { kind: "x", url: "https://x.com/hololivetv" }, { kind: "youtube", url: "https://www.youtube.com/@hololive" }];
	if (kind === "hololive") return { ok: true, org: "Hololive", company: { name: "hololive production", parent: "COVER Corp.", links, logo: "hololive.svg" }, flat: false, updated: now, loading: false, independent: false,
		branches: [{ name: "hololive", note: "since 2026-09", links: [], groups: [{ name: "Gen 3", raw: ["3rd Generation (Fantasy)"], talents: [pek] }, { name: "Myth", raw: ["English -Myth-"], talents: [kro, gigi] }] },
			{ name: "HOLOSTARS", note: "", links: [], groups: [{ name: "UPROAR!!", raw: ["HOLOSTARS UPROAR!!"], talents: [t("UChs1000000000000000000", "Hs One")] }] },
			{ name: "HOLOSTARS English", note: "", links: [], groups: [{ name: "TEMPUS", raw: ["x"], talents: [t("UChs2000000000000000000", "Hs Two")] }] }],
		official: [t("UCoff0000000000000000", "hololive English")], alumni: [ex] };
	if (kind === "flat") return { ok: true, org: "VOMS", company: { name: "VOMS", parent: "", links: [], logo: null }, flat: true, updated: now, loading: false, independent: false,
		branches: [{ name: "VOMS", note: "", links: [], groups: [{ name: "Project", raw: ["P"], talents: [t("UCvoms000000000000000", "Voms One")] }] }], official: [], alumni: [] };
	if (kind === "indie") return { ok: true, org: "Independents", company: { name: "Independents", parent: "", links: [], logo: null }, flat: true, updated: now, loading: false, independent: true,
		branches: [{ name: "Independents", note: "", links: [], groups: [{ name: "Requiem", raw: ["Requiem"], talents: [t("UCreq0000000000000000", "Req One")] }] }], official: [], alumni: [] };
	if (kind === "loading") return { ok: true, org: "Hololive", company: { name: "Hololive", links: [] }, flat: true, loading: true, updated: 0, independent: false, branches: [], official: [], alumni: [] };
	return { ok: false, org: "Hololive" };
}

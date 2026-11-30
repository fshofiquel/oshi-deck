"""Background checker for followed channels (YouTube + Twitch), modelled on Livestream Monitor.

Twitch:   one GQL request per 100 channels, every check.
YouTube:  * discovery: each channel's RSS feed (~4 KB) every few minutes -> new candidate videos
            (live streams, scheduled streams and premieres all appear there)
          * status: every check, only the candidate videos are checked
              - with a YouTube Data API key: videos.list, 50 per request (like Livestream Monitor)
              - without a key: a ~17 KB InnerTube player call per candidate
          * a "sweep" every 6 hours also catches long-running streams that started long ago.
No account cookies are sent by the monitor.
"""
import threading
import time
import traceback
from concurrent.futures import ThreadPoolExecutor

from core.common.timeutil import parse_time
from core.sources import twitch, youtube, ytcheck

DISCOVERY_SECONDS = 5 * 60
FEED_BACKUP_SECONDS = 60 * 60       # RSS of channels Holodex already covers: hourly backup only
SWEEP_SECONDS = 2 * 3600
NEW_VIDEO_DAYS = 30
SCHEDULE_DAYS = 31                  # upcoming streams beyond the Upcoming window: kept for the calendar


def _iso_to_epoch(s):
    if not s:
        return None
    t = parse_time(s)
    return None if t is None else int(t)


RETRY_SECONDS = 30                  # after no internet / a mostly failed check


def _online():
    """Can we resolve YouTube's address at all? (fails at once when there's no connection)"""
    import socket
    try:
        socket.getaddrinfo("www.youtube.com", 443)
        return True
    except OSError:
        return False


class Monitor:
    def __init__(self, settings, follows, on_update, on_went_live, log, history=None):
        self.settings = settings
        self.follows = follows
        self.on_update = on_update          # fn(state)
        self.on_went_live = on_went_live    # fn([streams]) - everything new in one check
        self.log = log
        self.streams = {}                   # key -> stream dict
        self.schedule = {}                  # key -> upcoming stream beyond the Upcoming window (calendar)
        self.history = history              # core.monitoring.history.History (past streams) or None = off
        self.active_fn = None               # fn(follows) -> the ones to check (graduated talents left out)
        self._hist_live = None              # keys recorded as live at the last check
        self.channel_status = {}            # provider:id -> live|upcoming|offline|gone|error
        self.last_check = 0
        self.checking = False
        self.progress = (0, 0)              # (done, total) over all steps of the current check
        self.steps = []                     # [{id, label, done, total, state}] of the current check
        self.on_progress = None             # fn(progress dict): light, throttled updates while checking
        self._plock = threading.Lock()
        self._last_progress_emit = 0
        self.error = ""
        self.mode = ""
        self._first_done = False
        self._cands = {}                    # video id -> channel id (videos that may be live/upcoming)
        self._done = set()                  # video ids known to be plain uploads / finished
        self._unknown = {}                  # video id -> inconclusive checks in a row
        self._last_asked = {}               # upcoming video id -> when its status was last fetched
        self._sched = {}                    # upcoming video id -> its start time (also ones not listed)
        self._feed_last = {}                # channel id -> last successful RSS fetch
        self.covered_fn = None              # fn(channel id) -> Holodex covers its live/upcoming streams
        self._recent = {}                   # video id -> {key, title, date, channel} from the RSS feeds (Home's new uploads)
        self._was_stream = set()           # video ids once seen live / upcoming: never listed as uploads
        self.on_uploads = None              # fn() - after a check, when the feeds' recent uploads changed
        self._uploads_sent = None
        self._titles = {}                   # video id -> title (from RSS / Live tab)
        self._members = set()               # video ids the Live tab marks "Members only"
        self.extra_fn = None                # fn() -> Holodex placeholder streams (merged into the list)
        self._offline = False               # no internet at the last check
        self._retry_soon = False            # check again in RETRY_SECONDS instead of the interval
        self._last_discovery = 0
        self._last_sweep = 0
        self._meta_tried = set()
        self._wake = threading.Event()
        self._stop = False
        self._lock = threading.Lock()

    # ------------------------------------------------------------------ api
    def start(self):
        from core.common import watchdog
        self.beat = watchdog.register("Stream checks", 900)      # a check takes ~20-60 s
        threading.Thread(target=self._loop, name="monitor", daemon=True).start()

    def stop(self):
        self._stop = True
        self._wake.set()

    def refresh(self):
        self._wake.set()

    def state(self):
        with self._lock:
            streams = list(self.streams.values())
        streams += self.extra_streams(streams)
        blocked = self.blocked_keys()
        if blocked:
            streams = [s for s in streams if s.get("channel_key") not in blocked]
        return {"streams": streams, "channel_status": dict(self.channel_status), "last_check": self.last_check,
                "checking": self.checking, "progress": list(self.progress), "error": self.error, "mode": self.mode,
                **{k: v for k, v in self.progress_state().items() if k in ("steps", "percent")}}

    # ------------------------------------------------------------- progress
    # share of the overall bar per step, roughly how long each takes (item counts differ wildly:
    # 184 feeds vs. thousands of videos checked 50 at a time)
    STEP_WEIGHT = {"twitch": 1, "feeds": 3, "tabs": 6, "status": 8, "viewers": 2}

    def progress_state(self):
        with self._plock:
            weights = [self.STEP_WEIGHT.get(x["id"], 1) for x in self.steps]
            got = sum(w * (1 if x["state"] == "done" else (x["done"] / x["total"] if x["total"] else 0))
                      for w, x in zip(weights, self.steps))
            percent = int(100 * got / sum(weights)) if weights else 0
            return {"checking": self.checking, "progress": list(self.progress), "percent": percent,
                    "steps": [dict(x) for x in self.steps]}

    def _begin_steps(self, steps):
        """steps: [(id, label, total)]; totals can be corrected later."""
        with self._plock:
            self.steps = [{"id": i, "label": label, "done": 0, "total": total, "state": "waiting"} for i, label, total in steps]
            self._sync_progress()
        self._emit_progress(force=True)

    def _start_step(self, sid, total=None):
        with self._plock:
            for x in self.steps:
                if x["state"] == "active":
                    x["state"], x["done"] = "done", x["total"]
                if x["id"] == sid:
                    x["state"] = "active"
                    if total is not None:
                        x["total"] = total
            self._sync_progress()
        self._emit_progress(force=True)

    def _add_total(self, sid, n):
        with self._plock:
            for x in self.steps:
                if x["id"] == sid:
                    x["total"] += n
            self._sync_progress()

    def _finish_steps(self):
        with self._plock:
            for x in self.steps:
                x["state"], x["done"] = "done", x["total"]
            self._sync_progress()

    def _sync_progress(self):
        self.progress = (sum(x["done"] for x in self.steps), sum(x["total"] for x in self.steps))

    def _emit_progress(self, force=False):
        now = time.time()
        if not force and now - self._last_progress_emit < 0.2:
            return
        self._last_progress_emit = now
        if self.on_progress:
            try:
                self.on_progress(self.progress_state())
            except Exception:
                pass

    def stream_for(self, key):
        with self._lock:
            if key in self.streams:
                return dict(self.streams[key])
        x = next((x for x in self.extra_streams() if x["key"] == key), None)
        return dict(x) if x else None

    def add_candidates(self, items):
        """Live / upcoming streams found elsewhere (the Holodex sweep): [(video id, channel id, title)].
        They're checked like RSS finds (through the YouTube API), so the list stays authoritative."""
        followed = {f["id"] for f in self.follows.all() if f.get("provider") == "youtube"}
        with self._lock:
            for vid, cid, title in items:
                if cid in followed and vid not in self._cands:
                    self._cands[vid] = cid
                    self._done.discard(vid)
                    if title:
                        self._titles.setdefault(vid, title)

    def forget_videos(self, vids):
        """Streams that ended: drop what was kept about them (the "finished" list stays, so they
        aren't checked again)."""
        with self._lock:
            for vid in vids:
                self._titles.pop(vid, None)
                self._members.discard(vid)
                self._unknown.pop(vid, None)
                self._last_asked.pop(vid, None)
                self._sched.pop(vid, None)

    def calendar_streams(self):
        """Live + upcoming (as in state()) + upcoming beyond the Upcoming window ("far": True)."""
        with self._lock:
            streams = list(self.streams.values())
            far = [s for k, s in self.schedule.items() if k not in self.streams]
        horizon = time.time() + float(self.settings.get("upcoming_hours") or 24) * 3600
        out = [dict(s, far=False) for s in streams]
        out += [dict(s, far=True) for s in far]
        # Holodex extras aren't cut at the Upcoming window by the monitor (the page does that)
        out += [dict(x, far=x.get("status") == "upcoming" and (x.get("scheduled_at") or 0) > horizon)
                for x in self.extra_streams(streams + far)]
        blocked = self.blocked_keys()
        return [s for s in out if s.get("channel_key") not in blocked] if blocked else out

    def blocked_keys(self):
        return {b.get("key") for b in (self.settings.get("blocked_channels") or []) if isinstance(b, dict)}

    def extra_streams(self, streams=None):
        """Holodex placeholders (events, other platforms, announced streams), without the ones the
        monitor already has: the same Twitch channel live, or the real YouTube stream announced."""
        if not self.extra_fn:
            return []
        if streams is None:
            with self._lock:
                streams = list(self.streams.values())
        urls = {(s.get("url") or "").lower().rstrip("/").replace("https://www.", "https://") for s in streams}
        out = []
        for x in self.extra_fn():
            u = (x.get("url") or "").lower().rstrip("/").replace("https://www.", "https://")
            if u and u in urls:
                continue
            if x.get("placeholder") == "scheduled-yt-stream" and any(
                    s.get("provider") == "youtube" and s.get("channel_id") == x.get("channel_id")
                    and s.get("scheduled_at") and x.get("scheduled_at")
                    and abs(s["scheduled_at"] - x["scheduled_at"]) < 3 * 3600 for s in streams):
                continue
            out.append(x)
        return out

    # ----------------------------------------------------------------- loop
    def _loop(self):
        while not self._stop:
            self.beat.tick("checking followed channels")
            try:
                self._check()
            except Exception as e:
                self.error = str(e)
                self.checking = False
                self.log("monitor", "error", traceback.format_exc())
                self._emit()
            interval = max(1, float(self.settings.get("check_interval") or 2)) * 60
            if self._retry_soon:
                self._retry_soon = False
                interval = RETRY_SECONDS
            self.beat.waiting(interval)
            self._wake.wait(interval)
            self._wake.clear()

    def _emit(self):
        try:
            self.on_update(self.state())
        except Exception:
            pass

    def _horizon_ok(self, sched):
        horizon = time.time() + float(self.settings.get("upcoming_hours") or 24) * 3600
        return bool(sched) and time.time() - 12 * 3600 < sched <= horizon

    def _far_ok(self, sched):
        """Beyond the Upcoming window, but within SCHEDULE_DAYS: kept in self.schedule (calendar)."""
        return bool(sched) and not self._horizon_ok(sched) and time.time() < sched <= time.time() + SCHEDULE_DAYS * 86400

    # ---------------------------------------------------------------- check
    def _check(self):
        follows = self.follows.all()
        if self.active_fn is not None:                  # graduated talents: not checked at all
            try:
                follows = self.active_fn(follows)
            except Exception as e:
                self.log("monitor", "warning", f"Graduation filter failed, checking everyone: {e}")
        yt = [f for f in follows if f["provider"] == "youtube"]
        tw = [f for f in follows if f["provider"] == "twitch"]
        key = (self.settings.get("youtube_api_key") or "").strip()
        started = time.time()
        now = time.time()
        discovery = now - self._last_discovery >= DISCOVERY_SECONDS
        sweep = now - self._last_sweep >= SWEEP_SECONDS
        if not _online():
            # no internet (e.g. just after waking up / starting with Windows): a check now would
            # only fail and wipe the list - keep what we have and try again shortly
            if not self._offline:
                self.log("monitor", "warning", "No internet connection - keeping the current list, retrying every 30 s")
            self._offline = True
            self._retry_soon = True
            self.error = "No internet connection - retrying..."
            self.checking = False
            self._emit()
            return
        if self._offline:
            self._offline = False
            self.log("monitor", "info", "Internet connection is back")
        self.checking = True
        self.error = ""
        self.mode = "api" if key else "light"
        steps = []
        if tw:
            steps.append(("twitch", "Twitch channels", 1))
        if yt and discovery:
            steps.append(("feeds", "New videos (channel feeds)", len(yt)))
            if sweep:
                steps.append(("tabs", "Live tabs (24/7 and long-scheduled streams)", len(yt)))
        if yt:
            steps.append(("status", "Live status of new videos", len(self._cands)))
            if not key:
                steps.append(("viewers", "Viewer counts", 0))
        self._begin_steps(steps)
        self._emit()
        new_streams, status, errors = {}, {}, []
        new_schedule = {}

        # ---- Twitch
        if tw:
            self._start_step("twitch")
            self._check_twitch(tw, new_streams, status, errors)
            self._tick()

        # ---- YouTube
        if yt:
            by_id = {f["id"]: f for f in yt}
            if discovery:
                self._start_step("feeds")
                feeds_ok, sweep_ok = self._discover(yt, sweep, errors, status)
                # only count them as done when they mostly worked; otherwise retry soon
                if feeds_ok:
                    self._last_discovery = now
                if sweep and sweep_ok:
                    self._last_sweep = now
                if not feeds_ok or (sweep and not sweep_ok):
                    self._retry_soon = True
            # upcoming streams are only asked about around their start time (see _due_for_check);
            # the rest keep what the last check said
            with self._lock:
                cands = list(self._cands)             # snapshot: the Holodex thread adds candidates
            due = [v for v in cands if self._due_for_check(v, now)]
            with self._lock:
                carried = {v: self.streams[f"youtube:{v}"] for v in cands
                           if v not in due and f"youtube:{v}" in self.streams}
                for v in cands:
                    old = self.schedule.get(f"youtube:{v}")
                    if v not in due and v not in carried and old:
                        if self._horizon_ok(old.get("scheduled_at")):
                            carried[v] = old                    # its time came into the Upcoming window
                        elif self._far_ok(old.get("scheduled_at")):
                            new_schedule[old["key"]] = old
            self._start_step("status", len(due))
            results = self._status(due, key, errors)
            for vid, r in results.items():
                if r.get("status") == "upcoming" and r.get("scheduled_at"):
                    self._sched[vid] = r["scheduled_at"]
                else:
                    self._sched.pop(vid, None)
                cid = self._cands.get(vid) or r.get("channel_id")
                if r.get("status") == "none":
                    if r.get("unknown"):
                        # e.g. members-only without a key: keep checking for a while, then give up
                        self._unknown[vid] = self._unknown.get(vid, 0) + 1
                        if self._unknown[vid] >= 20:
                            self._cands.pop(vid, None)
                            self._unknown.pop(vid, None)
                            self._done.add(vid)
                        continue
                    self._unknown.pop(vid, None)
                    self._cands.pop(vid, None)
                    self._done.add(vid)
                    continue
                f = by_id.get(cid)
                if not f:
                    continue
                far = r["status"] == "upcoming" and not self._horizon_ok(r.get("scheduled_at"))
                if far and not self._far_ok(r.get("scheduled_at")):
                    continue
                ck = f"youtube:{cid}"
                s = {
                    "key": f"youtube:{vid}", "provider": "youtube", "status": r["status"],
                    "video_id": vid, "channel_key": ck, "channel_id": cid,
                    "channel": f.get("name") if not f.get("name", "").startswith("@") else (r.get("channel") or f["name"]),
                    "handle": f.get("handle"), "avatar": f.get("avatar"),
                    "title": r.get("title") or "", "viewers": r.get("viewers"),
                    "started_at": r.get("started_at"), "scheduled_at": r.get("scheduled_at"),
                    "premiere": bool(r.get("premiere")),
                    "thumbnail": youtube.live_thumb(vid, r["status"] == "live"), "game": "",
                    "url": youtube.watch_url(vid),
                }
                if far:
                    new_schedule[s["key"]] = s          # calendar only, not the Upcoming page
                    continue
                new_streams[s["key"]] = s
                if r["status"] == "live" or status.get(ck) != "live":
                    status[ck] = r["status"]
            for v, old in carried.items():
                new_streams[old["key"]] = old
                if status.get(old["channel_key"]) != "live":
                    status[old["channel_key"]] = old["status"]
            for f in yt:
                status.setdefault(f"youtube:{f['id']}", "offline")
            # without an API key, viewer counts come from a small extra call for live streams only
            if not key:
                live = [s for s in new_streams.values() if s["provider"] == "youtube" and s["status"] == "live"]
                self._start_step("viewers", len(live))
                if live:
                    with ThreadPoolExecutor(8) as pool:
                        for s, v in zip(live, pool.map(self._safe_viewers, [s["video_id"] for s in live])):
                            s["viewers"] = v

        # karaoke / unarchived / members-only from the titles (+ what the Live tab said)
        from core.monitoring.streamflags import flags
        for s in list(new_streams.values()) + list(new_schedule.values()):
            s.update(flags(s.get("title"), members=s.get("video_id") in self._members))
        self._finish_steps()
        self._commit(new_streams, status, errors, len(follows), time.time() - started, discovery, new_schedule)

    def _due_for_check(self, vid, now):
        """Upcoming streams are looked up less the further away their start time is (only to catch a
        changed / cancelled schedule or an early start): >24 h away every 12 h, 1-24 h every 3 h,
        <1 h every 15 min, from 5 min before to 15 min after the start every check, up to 2 h late
        every 5 min, later every 30 min (an abandoned frame). Live streams and anything not known
        yet are checked every time. (Lookups never notify - see shell/notify.py _soon_loop.)"""
        sched = self._sched.get(vid)        # known even when it's outside the Upcoming window
        if not sched:
            return True
        delta = now - sched                             # < 0: still before the start time
        if -5 * 60 <= delta <= 15 * 60:
            return True
        if delta < 0:
            away = -delta
            every = 12 * 3600 if away > 24 * 3600 else 3 * 3600 if away > 3600 else 15 * 60
        else:
            every = 5 * 60 if delta <= 2 * 3600 else 30 * 60
        if now - self._last_asked.get(vid, 0) >= every:
            self._last_asked[vid] = now
            return True
        return False

    def _tick(self, n=1):
        """One more item of the active step done (called from worker threads too)."""
        with self._plock:
            for x in self.steps:
                if x["state"] == "active":
                    x["done"] += n
                    x["total"] = max(x["total"], x["done"])
            self._sync_progress()
        self._emit_progress()

    def _safe_viewers(self, vid):
        try:
            return ytcheck.live_viewers(vid)
        except Exception:
            return None
        finally:
            self._tick()

    def _check_twitch(self, tw, new_streams, status, errors):
        try:
            for u in twitch.users_by_id([f["id"] for f in tw]):
                k = f"twitch:{u['id']}"
                self.follows.update_meta("twitch", u["id"], name=u["name"], handle=u["login"], avatar=u["avatar"])
                s = u["stream"]
                if s:
                    status[k] = "live"
                    new_streams[k] = {
                        "key": k, "provider": "twitch", "status": "live",
                        "channel_key": k, "channel_id": u["id"], "channel": u["name"], "handle": u["login"],
                        "avatar": u["avatar"], "title": s["title"], "viewers": s["viewers"],
                        "started_at": _iso_to_epoch(s["started_at"]), "scheduled_at": None,
                        "thumbnail": s["thumbnail"], "game": s["game"], "description": u["description"],
                        "url": twitch.channel_url(u["login"]),
                    }
                else:
                    status[k] = "offline"
        except Exception as e:
            errors.append(f"Twitch: {e}")
            for f in tw:
                k = f"twitch:{f['id']}"
                status[k] = self.channel_status.get(k, "error")
                if k in self.streams:
                    new_streams[k] = self.streams[k]

    def _discover(self, yt, sweep, errors, status):
        """RSS feeds -> candidate videos. On a sweep every feed entry is a candidate once."""
        has_key = bool((self.settings.get("youtube_api_key") or "").strip())
        # with a key, checking is cheap (50 videos per request): sweep every feed entry.
        # without a key every video is its own request, so only recent uploads become candidates
        # and the sweep uses one /live check per channel instead.
        cutoff = time.time() - (NEW_VIDEO_DAYS if has_key else 4) * 86400
        full = sweep and has_key
        seen_now = set()

        def feed(f):
            try:
                return f, ytcheck.rss(f["id"]), None
            except Exception as e:
                return f, None, e
            finally:
                self._tick()

        # channels Holodex already covers (its sweep lists their live / upcoming streams): their RSS is
        # only an hourly backup; the rest every time. ~90% fewer requests for a Holodex-heavy list.
        now = time.time()
        feeds = [f for f in yt if now - self._feed_last.get(f["id"], 0) >=
                 (FEED_BACKUP_SECONDS if self.covered_fn and self.covered_fn(f["id"]) else 0)]
        self._start_step("feeds", len(feeds))
        self._feeds_fetched = (len(feeds), len(yt))
        with ThreadPoolExecutor(12) as pool:
            results = list(pool.map(feed, feeds))
        feeds_ok = sum(1 for _, _, ex in results if ex is not None) <= len(feeds) // 2
        for f, res, ex in results:
            if ex is None:
                self._feed_last[f["id"]] = now
        sweep_ok = True
        missing_meta = []
        for f, res, ex in results:
            ck = f"youtube:{f['id']}"
            if ex is not None:
                errors.append(f"{f.get('name') or f['id']}: {ex}")
                continue
            name, entries = res
            if name is None and not entries:
                status[ck] = "gone"
                if ck not in self._meta_tried:
                    self._meta_tried.add(ck)
                    self.log("monitor", "warning", f"{f.get('name') or f['id']}: channel no longer exists")
                continue
            if name and (f.get("name", "").startswith("@") or not f.get("name")):
                self.follows.update_meta("youtube", f["id"], name=name)
            if not f.get("avatar") and f["id"] not in self._meta_tried:
                missing_meta.append(f["id"])
            # which language(s) the channel streams in, from its recent titles (core/monitoring/langs.py)
            from core.monitoring.langs import PROFILES
            PROFILES.learn(ck, [e["title"] for e in entries])
            for e in entries:
                vid = e["video_id"]
                seen_now.add(vid)
                if e["published"]:
                    with self._lock:            # recent_uploads reads it from the API thread
                        self._recent[vid] = {"key": ck, "title": e["title"], "date": e["published"],
                                             "channel": f.get("name") or name or ""}
                self._titles[vid] = e["title"]
                if vid in self._cands:
                    continue
                if vid in self._done and not full:
                    continue
                if full or (e["published"] or 0) >= cutoff:
                    self._cands[vid] = f["id"]
        # forget finished videos that dropped out of the feeds (but keep ones the sweep found)
        if len(feeds) == len(yt):      # only a full round knows which finished videos dropped out
            with self._lock:
                self._done &= seen_now | set(self._cands)
        # sweep: each channel's Live tab, for streams the RSS feed doesn't list
        # (24/7 streams, streams scheduled long ago); this request isn't affected by the bot checks
        if sweep:
            from core.sources.innertube import InnerTube
            it = InnerTube()
            self._start_step("tabs")

            def tab(f):
                try:
                    return f, it.channel(f["id"], "streams")["items"]
                except Exception:
                    return f, None                       # failed (counted below)
                finally:
                    self._tick()
            found = tab_failed = 0
            with ThreadPoolExecutor(8) as pool:
                for f, items in pool.map(tab, yt):
                    if items is None:
                        tab_failed += 1
                        continue
                    for i in items:
                        if i["status"] in ("live", "upcoming"):
                            vid = i["video_id"]
                            self._titles[vid] = i["title"]
                            if i.get("members_only"):
                                self._members.add(vid)
                            if vid not in self._cands:
                                found += 1
                            self._cands.setdefault(vid, f["id"])
                            self._done.discard(vid)
            self.log("monitor", "info", f"Live-tab sweep: {found} new live/scheduled videos"
                                        + (f" ({tab_failed} channels failed - trying again soon)" if tab_failed else ""))
            sweep_ok = tab_failed <= len(yt) // 2
        # channels still missing a name / picture: the light InnerTube channel call (not yt-dlp,
        # which would load ~22 MB just for this)
        if missing_meta:
            from core.sources.innertube import InnerTube
            it = InnerTube()
            for cid in missing_meta[:20]:
                self._meta_tried.add(cid)
                try:
                    m = it.channel(cid, "streams")["info"]
                    self.follows.update_meta("youtube", cid, name=m.get("name"), handle=m.get("handle"), avatar=m.get("avatar"))
                except Exception as e:
                    self.log("monitor", "warning", f"Channel info for {cid} failed: {e}")
        return feeds_ok, sweep_ok

    def _status(self, vids, key, errors):
        if not vids:
            return {}
        if key:
            try:
                return ytcheck.api_status(vids, key, on_chunk=self._tick)
            except ytcheck.ApiKeyError as e:
                errors.append(f"{e} - using the light check instead")
            except Exception as e:
                errors.append(f"YouTube API: {e} - using the light check instead")

        def one(vid):
            try:
                return vid, ytcheck.player_status(vid)
            except Exception:
                return vid, {"status": "none", "unknown": True}
            finally:
                self._tick()
        out = {}
        with ThreadPoolExecutor(12) as pool:
            for vid, r in pool.map(one, vids):
                out[vid] = r
        # inconclusive answers (bot check, members-only...): ask the small viewership call instead
        unknown = [v for v, r in out.items() if r.get("unknown")]
        if unknown:
            self._add_total("status", len(unknown))        # a second, smaller check for these

            def second(vid):
                try:
                    return vid, ytcheck.viewership(vid)
                except Exception:
                    return vid, (None, None)
                finally:
                    self._tick()
            blocked = sum(1 for v in unknown if out[v].get("blocked"))
            if blocked:
                self.log("monitor", "warning", f"YouTube bot-checked {blocked} status requests - using the fallback check"
                                               " (a YouTube API key avoids this)")
            with ThreadPoolExecutor(8) as pool:
                for vid, (kind, viewers) in pool.map(second, unknown):
                    prev = self.streams.get(f"youtube:{vid}") or self.schedule.get(f"youtube:{vid}") or {}
                    if kind == "live":
                        out[vid] = {"status": "live", "title": prev.get("title") or self._titles.get(vid, ""),
                                    "viewers": viewers, "started_at": prev.get("started_at"),
                                    "scheduled_at": None, "premiere": prev.get("premiere", False)}
                    elif kind == "upcoming" and prev:
                        out[vid] = dict(prev, status="upcoming")
                    elif kind == "none":
                        out[vid] = {"status": "none"}
                    elif prev:
                        out[vid] = dict(prev, keep=True)       # still no answer: keep what we had
        return out

    # --------------------------------------------------------------- commit
    def _commit(self, new_streams, status, errors, nfollows, took, discovery, schedule=None):
        went_live = []
        with self._lock:
            old_live = {k for k, v in self.streams.items() if v["status"] == "live"}
            old_up = {k for k, v in self.streams.items() if v["status"] == "upcoming"}
            for k, v in new_streams.items():
                if v["status"] == "live" and k not in old_live:
                    went_live.append(v)
                elif v["status"] == "upcoming" and k not in old_up and k not in old_live:
                    if self.settings.get("notify_upcoming"):
                        went_live.append(v)
            for ck, st in self.channel_status.items():
                if st == "gone" and ck not in status:
                    status[ck] = "gone"
            self.streams = new_streams
            self.channel_status = status
            if schedule is not None:
                self.schedule = schedule
        self.last_check = int(time.time())
        self.checking = False
        for e in errors[:10]:
            self.log("monitor", "warning", e)
        if errors:
            self.error = f"{len(errors)} problem(s) during the last check, see Log"
        nlive = sum(1 for v in new_streams.values() if v["status"] == "live")
        self.log("monitor", "info",
                 f"Checked {nfollows} channels in {took:.1f}s ("
                 f"{'RSS %d/%d + ' % getattr(self, '_feeds_fetched', (0, 0)) if discovery else ''}"
                 f"{'YouTube API' if self.mode == 'api' else 'light check'}, {len(self._cands)} candidate videos): "
                 f"{nlive} live, {len(new_streams) - nlive} upcoming")
        if self.history is not None:
            self._record_history(new_streams)
        self._emit()
        self._notify_uploads()
        if self._first_done and went_live:
            try:
                # everything that went live since the last check at once, so collabs can share one notification
                self.on_went_live(list(went_live))
            except Exception:
                self.log("monitor", "error", traceback.format_exc())
        self._first_done = True

    def recent_uploads(self, hours=48):
        """Uploads of the last `hours` from the RSS feeds already read (no requests): newest first, without
        videos that are live / upcoming streams (or still being checked as candidates)."""
        cut = time.time() - hours * 3600
        with self._lock:
            busy = set(self._cands)
            # a stream stays out after it ends too (its feed entry looks like a fresh upload): remember every id
            # seen live / upcoming - this runs after every check, so a stream is always seen while it exists
            self._was_stream |= {k.split(":", 1)[1] for k in list(self.streams) + list(self.schedule) if k.startswith("youtube:")}
            for v in [v for v, r in self._recent.items() if r["date"] < cut - 86400]:
                del self._recent[v]
            self._was_stream &= set(self._recent) | {k.split(":", 1)[1] for k in list(self.streams) + list(self.schedule) if k.startswith("youtube:")}
            rows = [(v, dict(r)) for v, r in self._recent.items() if r["date"] >= cut and v not in self._was_stream and v not in busy]
        rows.sort(key=lambda x: x[1]["date"], reverse=True)
        return [{"key": r["key"], "video_id": v, "title": r["title"], "date": r["date"],
                 "thumbnail": f"https://i.ytimg.com/vi/{v}/mqdefault.jpg", "url": f"https://www.youtube.com/watch?v={v}",
                 "channel": r["channel"]} for v, r in rows]

    def _notify_uploads(self):
        if not self.on_uploads:
            return
        try:
            ids = [u["video_id"] for u in self.recent_uploads()]
            if ids != self._uploads_sent:
                self._uploads_sent = ids
                self.on_uploads()
        except Exception:
            self.log("monitor", "warning", "uploads: " + traceback.format_exc(limit=1))

    def _record_history(self, new_streams):
        """Past streams for the calendar: everything live now (incl. Holodex extras) is recorded,
        what was live at the last check and isn't any more has ended."""
        try:
            live = {k: v for k, v in new_streams.items() if v.get("status") == "live"}
            for x in self.extra_streams(list(new_streams.values())):
                if x.get("status") == "live" and x.get("key"):
                    live.setdefault(x["key"], x)
            for s in live.values():
                self.history.seen_live(s)
            now = time.time()
            if self._hist_live is None:
                # first check: streams still open from the last run that aren't live now ended
                # when they were last seen
                for k in set(self.history.open_keys()) - set(live):
                    self.history.ended(k)
            else:
                for k in self._hist_live - set(live):
                    self.history.ended(k, now)
            self._hist_live = set(live)
        except Exception:
            self.log("monitor", "error", traceback.format_exc())

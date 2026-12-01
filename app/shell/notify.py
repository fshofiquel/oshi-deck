"""App, notifications: which streams notify (oshi tiers, YouTube / Twitch switches), going-live and
starting-soon notifications, the notified list."""
import json
import os
import threading
import time
from urllib.parse import quote

from core.common.store import write_json
from core.desktop import system
from core.desktop.settings import DATA_DIR


class NotifyMixin:
    """Notifications and oshi tiers."""

    # ---------------------------------------------------- notifications
    def _load_notified(self):
        try:
            with open(os.path.join(DATA_DIR, "notified.json"), "r", encoding="utf-8") as f:
                d = json.load(f)
            cutoff = time.time() - 14 * 86400
            return {k: t for k, t in d.items() if t > cutoff}
        except (OSError, ValueError):
            return {}

    _notified_lock = threading.Lock()      # several threads mark (going live, starting soon, birthdays)

    def _mark_notified(self, keys):
        keys = list(keys)
        now = time.time()
        err = None
        with self._notified_lock:                # change + write together, so an older copy never lands last
            for k in keys:
                self._notified[k] = now
            try:
                write_json(os.path.join(DATA_DIR, "notified.json"), dict(self._notified), ensure_ascii=True)
            except OSError as e:
                err = e
        if err:                                  # logged outside the lock (logging reaches the window)
            self.log("app", "warning", f"Couldn't save the notified list: {err}")

    def _main_key(self, channel_key):
        """The talent's main channel key (talent links / groups) - the channel itself when it has none."""
        memo = getattr(self, "_talent_map_memo", None)
        if memo is None or time.time() - memo[0] > 3:      # the grouping is rebuilt on each call: reuse it briefly
            try:
                memo = (time.time(), self.talents.mapping())
            except Exception:
                memo = (time.time(), {})
            self._talent_map_memo = memo
        return memo[1].get(channel_key, channel_key)

    def oshi_tier(self, channel_key):
        """The star tier (0-3) of the talent a channel belongs to (core/desktop/oshi.py)."""
        if not channel_key:
            return 0
        return max(self.oshi.tier(self._main_key(channel_key)), self.oshi.tier(channel_key))

    def _by_talent(self, streams):
        """One entry per talent: streams of the same talent starting together (a simulcast on YouTube + Twitch,
        two channels at once) become one notification. The YouTube one leads; the rest ride along in "_also"."""
        groups = {}
        for s in streams:
            k = s.get("channel_key")
            groups.setdefault(self._main_key(k) if k else s["key"], []).append(s)
        out = []
        for g in groups.values():
            out += self._bundle(g)
        return out

    def _bundle(self, streams):
        """One talent's streams -> notification entries. Only a simulcast merges: each channel once, and all alike
        (a karaoke / event stream is never folded under a plain one; two streams on one channel stay two)."""
        bundles = []
        for s in sorted(streams, key=lambda x: x.get("provider") != "youtube"):
            f = self._karaoke(s)
            kind = (bool(f["karaoke"]), tuple(f["events"]), bool(s.get("guests")), s.get("placeholder"), bool(s.get("premiere")))
            ch = s.get("channel_key") or s["key"]
            b = next((b for b in bundles if b[0] == kind and ch not in b[2]), None)
            if b:
                b[1].append(s)
                b[2].add(ch)
            else:
                bundles.append((kind, [s], {ch}))
        return [dict(b[0], _also=b[1:]) if len(b) > 1 else b[0] for _, b, _ in bundles]

    def _notifiable(self, streams):
        """Followed / not blocked / provider switched on (2+ star oshi come through the provider switches)."""
        blocked = self.monitor.blocked_keys()
        return [s for s in streams if s.get("channel_key") not in blocked
                and (self.oshi_tier(s.get("channel_key")) >= 2 or (
                    not (s["provider"] == "youtube" and not self.settings.get("notify_youtube"))
                    and not (s["provider"] == "twitch" and not self.settings.get("notify_twitch"))))]

    def _on_went_live(self, streams):
        """Streams that went live since the last check. Upcoming streams aren't announced when they're
        scheduled but shortly before they start (_soon_loop). No notification for a stream that's
        been live longer than notify_max_age_days, or that was already announced (also across
        restarts). Several at once - e.g. a collab - get one combined notification."""
        if not self.settings.get("notify"):
            return
        max_age = float(self.settings.get("notify_max_age_days") or 1) * 86400
        now = time.time()
        group = [s for s in self._notifiable(streams) if s.get("status") == "live"
                 and f"live:{s['key']}" not in self._notified
                 and not (s.get("started_at") and now - s["started_at"] > max_age)]
        if not group:
            return
        self._mark_notified(f"live:{s['key']}" for s in group)
        group = self._by_talent(group)
        if len(group) == 1:
            self._notify_one(group[0])
        else:
            self._notify_group(group, "user.followedStreams")

    def _soon_loop(self):
        """Upcoming streams: one notification notify_soon_minutes before they start."""
        from core.common import watchdog
        beat = watchdog.register("Upcoming notifications", 600)
        while not self.quitting:
            beat.waiting(30)
            time.sleep(30)
            beat.tick("checking upcoming streams")
            try:
                self._soon_tick()
            except Exception as e:
                self.log("app", "warning", f"Upcoming notifications: {e}")

    def _soon_tick(self, streams=None):
        if not (self.settings.get("notify") and self.settings.get("notify_upcoming")):
            return
        lead = float(self.settings.get("notify_soon_minutes") or 10) * 60
        now = time.time()
        if streams is None:
            streams = self.ui_state().get("streams") or []
        due = [s for s in self._notifiable(streams)
               if s.get("status") == "upcoming" and s.get("scheduled_at")
               and 0 <= s["scheduled_at"] - now <= lead and f"soon:{s['key']}" not in self._notified]
        if not due:
            return
        self._mark_notified(f"soon:{s['key']}" for s in due)
        for s in self._by_talent(due):
            self._notify_one(s, soon=max(1, round((s["scheduled_at"] - now) / 60)))

    def _notify_group(self, group, route):
        # karaoke streams get their own notification even when several go live at once
        singing = [x for x in group if self._karaoke(x)["karaoke"] or self._karaoke(x)["events"]]
        for x in singing:
            self._notify_one(x)
        group = [x for x in group if x not in singing]
        if len(group) == 1:
            return self._notify_one(group[0])
        if not group:
            return
        names = [s.get("channel") or s.get("handle") or "?" for s in group]
        shown = ", ".join(names[:5]) + (f" and {len(names) - 5} more" if len(names) > 5 else "")
        title = f"{len(group)} channels went live"
        icon = system.cache_avatar(group[0].get("avatar"), group[0].get("channel_key") or group[0]["key"])
        prio = max((self.oshi_tier(x.get("channel_key")) for x in group), default=0)
        system.notify(title, shown, icon, f"{system.PROTOCOL}://open/{route}", priority=prio)
        for s in group:
            self._emit_notified(s)

    def _emit_notified(self, s):
        """Tell the window about every stream a notification covered (the lead and any that rode along)."""
        for x in [s] + list(s.get("_also") or []):
            self.emit("notification", {k: v for k, v in x.items() if k != "_also"})

    def _where(self, s):
        """ "" (YouTube only), " on Twitch", " on YouTube and Twitch" - every platform this talent is live on."""
        from core.sources import platforms
        names = []
        for x in [s] + list(s.get("_also") or []):
            n = platforms.name(x["provider"]) if x["provider"] != "youtube" else "YouTube"
            if n not in names:
                names.append(n)
        if names == ["YouTube"]:
            return ""
        return " on " + (" and ".join(names) if len(names) <= 2 else ", ".join(names[:-1]) + " and " + names[-1])

    def _karaoke(self, s):
        """Karaoke / big event / unarchived flags, including the Holodex topic if it's known by now."""
        from core.monitoring.streamflags import flags
        topic = (self.holodex.tags().get("videos") or {}).get(s.get("video_id") or "")
        return flags(s.get("title"), topic, s.get("members_only"))

    def _notify_one(self, s, soon=None):
        """soon: minutes until an upcoming stream starts (the "about to go live" notification)."""
        icon = system.cache_avatar(s.get("avatar"), s.get("channel_key") or s["key"])
        tier = self.oshi_tier(s.get("channel_key"))
        prio = tier if s.get("status") == "live" else min(tier, 2)          # tier 3's on-screen alert: going live
        when = f" (in {soon} min)" if soon else ""
        f = self._karaoke(s)
        if f["karaoke"] or f["events"]:
            # big events and karaoke stand out - unarchived ones most of all (no VOD later)
            from core.monitoring.streamflags import EVENT_LABELS
            labels = [EVENT_LABELS[e] for e in f["events"]] + (["Karaoke"] if f["karaoke"] else [])
            kind = " ".join(labels[:2]) + (" stream" if f["events"] and f["events"][0] in ("birthday", "anniversary", "graduation", "debut") else "")
            kind = ("Unarchived " + kind[0].lower() + kind[1:]) if f["unarchived"] else kind
            title = (f"{kind} about to start: {s['channel']}{when}" if s["status"] == "upcoming" else f"{kind}: {s['channel']}")
            system.notify(title, s.get("title") or "", icon, f"{system.PROTOCOL}://launch/{quote(s['key'], safe='')}", priority=prio)
            self._emit_notified(s)
            return
        if s.get("guests"):
            who = ", ".join(s["guests"][:3]) + (" and more" if len(s["guests"]) > 3 else "")
            title = (f"{who}: guest on {s['channel']}'s stream" + (f" - about to start{when}" if s["status"] == "upcoming" else ""))
            system.notify(title, s.get("title") or "", icon, f"{system.PROTOCOL}://launch/{quote(s['key'], safe='')}", priority=prio)
            self._emit_notified(s)
            return
        if s.get("placeholder") == "event":
            title = (f"{s['channel']}: event about to start{when}" if s["status"] == "upcoming" else f"{s['channel']}: event now")
            system.notify(title, s.get("title") or "", icon, f"{system.PROTOCOL}://launch/{quote(s['key'], safe='')}", priority=prio)
            self._emit_notified(s)
            return
        where = self._where(s)
        if s["status"] == "upcoming":
            title = f"{s['channel']} is about to go live{where}{when}" if not s.get("premiere") else f"{s['channel']}: premiere about to start{when}"
        elif s.get("premiere"):
            title = f"{s['channel']}: premiere is live"
        else:
            title = f"{s['channel']} is live{where}"
        system.notify(title, s.get("title") or "", icon, f"{system.PROTOCOL}://launch/{quote(s['key'], safe='')}", priority=prio)
        self._emit_notified(s)

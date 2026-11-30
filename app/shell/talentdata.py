"""App, talent data for the UI: the calendar, the talent page and its media, birthdays / anniversaries,
the .ics export."""
import time
from urllib.parse import quote

from core.desktop import system


def _ordinal(n):
    return f"{n}{'th' if 10 <= n % 100 <= 20 else {1: 'st', 2: 'nd', 3: 'rd'}.get(n % 10, 'th')}"


class TalentDataMixin:
    """Calendar, talent page, dates, .ics."""

    # ---------------------------------------------------- calendar
    def calendar(self, start, end):
        """Everything for the calendar between two epoch times: streams (past from the history, live,
        upcoming incl. the ones beyond the Upcoming window) and talent dates (birthdays, debut
        anniversaries from the profiles)."""
        start, end = float(start), float(end)
        blocked = self.monitor.blocked_keys()
        now_list = self.monitor.calendar_streams()
        current = {s.get("key") for s in now_list}

        def when(s):
            return s.get("started_at") or s.get("scheduled_at") or 0
        streams = [s for s in now_list if start <= when(s) < end]
        for h in self.history.range(start, end):
            if h.get("key") in current or h.get("channel_key") in blocked:
                continue
            streams.append(dict(h, status="ended"))
        return {"streams": self.flagged(streams), "dates": self.talent_dates(start, end)}

    def profiles_index(self):
        """{key: True} for channels with a profile (the UI opens their profile page on a click)."""
        keys = (f"{f['provider']}:{f['id']}" for f in self.follows.all())
        return {k: True for k in keys if self.profiles.get(k)}

    def channel_history(self, key, days=60):
        """A channel's past streams (newest first) for its profile page."""
        now = time.time()
        past = [dict(h, status="ended") for h in self.history.range(now - days * 86400, now) if h.get("channel_key") == key]
        return self.flagged(sorted(past, key=lambda h: h.get("started_at") or 0, reverse=True)[:30])

    def talent_page(self, key):
        """Everything for the talent page (docs/plan-step4-talent-page.md), for the whole talent (all linked
        channels): {main, keys, followed, follows, profile (merged), profile_keys, graduated, accounts,
        history (60 days, newest first, max 150), last_streamed}. Live / upcoming streams and posts come
        from what the UI already has."""
        from core.sources import talentpage
        try:
            groups = self.talents.groups()                    # once per request (it may save)
        except Exception:
            groups = {}
        t = talentpage.resolve(groups, str(key or ""))
        keys = t["keys"]
        follows = [f for f in self.follows.all() if f"{f.get('provider')}:{f.get('id')}" in keys]
        follows.sort(key=lambda f: keys.index(f"{f['provider']}:{f['id']}"))
        profile, profile_keys = talentpage.merge_profiles([(k, self.profiles.get(k)) for k in keys])
        try:
            grad = self.graduation.all()
        except Exception:
            grad = {}
        graduated = next((grad[k] for k in keys if k in grad), None)
        try:
            xh = self.newchannels.x_handles() or {}
            found = [c for c in self.newchannels.candidates() if c.get("from_key") in keys]
        except Exception:
            xh, found = {}, []
        now = time.time()
        year = self.history.range(now - 365 * 86400, now)
        history, last = talentpage.history_for(year, keys, now)
        own_ids = {k.split(":", 1)[1] for k in keys}
        followed = {f["id"]: f"{f['provider']}:{f['id']}" for f in self.follows.all() if f.get("provider") == "youtube"}
        partners = talentpage.collab_partners(year, keys, own_ids, followed)
        try:
            outfits = self.outfits.page_for(keys)
        except Exception:
            outfits = None
        return {"main": t["main"], "keys": keys, "followed": bool(follows), "follows": follows, "outfits": outfits,
                "profile": profile, "profile_keys": profile_keys, "graduated": graduated,
                "accounts": {"x": next((xh[k] for k in keys if xh.get(k)), None), "found": found},
                "history": self.flagged(history), "last_streamed": last, "partners": partners}

    def _on_new_outfits(self, news):
        """New outfits found (core/sources/outfits.py): a notification (Settings > Notifications), the UI updates."""
        self.emit("outfits", {"news": self.outfits.news()})
        if not (self.settings.get("notify") and self.settings.get("notify_outfits", True)):
            return
        for n in news[:3]:
            key = n.get("key") or ""
            system.notify(f"New outfit: {n.get('talent') or ''}", n.get("name") or "", None,
                          f"{system.PROTOCOL}://open/talent/{quote(key, safe='')}")
        if len(news) > 3:
            system.notify(f"{len(news)} new outfits", ", ".join(sorted({n.get('talent') or '' for n in news}))[:180], None,
                          f"{system.PROTOCOL}://open/tweets")

    def talent_media(self, key, force=False):
        """Clips & songs tab of the talent page (core/sources/clips.py) for the talent with this key."""
        from core.sources import talentpage
        try:
            groups = self.talents.groups()
        except Exception:
            groups = {}
        t = talentpage.resolve(groups, str(key or ""))
        followed = {f"{f.get('provider')}:{f.get('id')}" for f in self.follows.all()}
        yt = [k.split(":", 1)[1] for k in t["keys"] if k.startswith("youtube:") and k in followed]
        main_yt = t["main"].split(":", 1)[1] if t["main"].startswith("youtube:") else (yt[0] if yt else None)
        ordered = ([main_yt] if main_yt else []) + [x for x in yt if x != main_yt]
        own = [x for x in yt if x != main_yt]                 # their other channels: clips / VODs
        return self.talent_media_src.get(t["main"], ordered, own, force=bool(force))

    def ics_events(self, opts):
        """What a calendar export holds (core/desktop/icsexport.py). opts: {all, oshi, big, dates, days}."""
        from core.monitoring.streamflags import EVENT_LABELS
        days = max(1, min(60, int(opts.get("days") or 14)))
        now = time.time()
        cal = self.calendar(now, now + days * 86400)
        picked = []
        for s in cal.get("streams") or []:
            if s.get("status") != "upcoming" or not s.get("scheduled_at"):
                continue
            fl = s.get("flags") or {}
            big = bool(fl.get("karaoke") or fl.get("events"))
            if opts.get("all") or (opts.get("oshi") and self.oshi_tier(s.get("channel_key"))) or (opts.get("big") and big):
                labels = [EVENT_LABELS.get(e, e) for e in fl.get("events") or []] + (["Karaoke"] if fl.get("karaoke") else [])
                picked.append(dict(s, _labels=labels))
        dates = (cal.get("dates") or []) if opts.get("dates") else []
        return picked, dates

    def talent_dates(self, start, end):
        """[{key, name, kind: birthday|anniversary|debut, date: "YYYY-MM-DD", years}] in [start, end)."""
        import datetime
        profiles = getattr(self, "profiles", None)
        if not profiles:
            return []
        followed = {f"{f['provider']}:{f['id']}": f for f in self.follows.all()}
        blocked = self.monitor.blocked_keys()
        d0 = datetime.date.fromtimestamp(start)
        d1 = datetime.date.fromtimestamp(max(start, end - 1))
        out = []
        for key, p in (profiles.dates() or {}).items():
            if key not in followed or key in blocked:
                continue
            name = p.get("name") or followed[key].get("name") or key
            debut = None
            try:
                if (p.get("debut") or {}).get("date"):
                    debut = datetime.date.fromisoformat(p["debut"]["date"])
            except ValueError:
                pass
            for year in range(d0.year, d1.year + 1):
                b = p.get("birthday") or {}
                if b.get("month") and b.get("day"):
                    try:
                        d = datetime.date(year, int(b["month"]), int(b["day"]))
                    except ValueError:              # 29 Feb in a normal year: 28 Feb
                        d = datetime.date(year, 2, 28)
                    if d0 <= d <= d1:
                        out.append({"key": key, "name": name, "kind": "birthday", "date": d.isoformat()})
                if debut and year >= debut.year:
                    try:
                        d = debut.replace(year=year)
                    except ValueError:
                        d = datetime.date(year, 2, 28)
                    if d0 <= d <= d1:
                        n = year - debut.year
                        out.append({"key": key, "name": name, "kind": "anniversary" if n else "debut",
                                    "date": d.isoformat(), "years": n})
        return sorted(out, key=lambda x: (x["date"], x["name"].lower()))

    def _check_dates(self):
        """Birthday / debut-anniversary notifications: once per talent and day (Settings toggle)."""
        import datetime
        if not self.settings.get("notify") or not self.settings.get("notify_dates", True):
            return
        today = datetime.date.today()
        start = time.mktime(today.timetuple())
        end = time.mktime((today + datetime.timedelta(days=1)).timetuple())     # 23 / 25 h on DST days
        due = [d for d in self.talent_dates(start, end) if f"date:{d['key']}:{d['kind']}:{d['date']}" not in self._notified]
        if not due:
            return
        def line(d):
            if d["kind"] == "birthday":
                return f"{d['name']}'s birthday"
            if d["kind"] == "debut":
                return f"{d['name']} debuts today"
            return f"{d['name']}'s {_ordinal(d['years'])} debut anniversary"
        if len(due) == 1:
            title, text = "Today: " + line(due[0]), "🎂" if due[0]["kind"] == "birthday" else "🎉"
        else:
            title, text = f"{len(due)} talent dates today", ", ".join(line(d) for d in due[:4]) + (" ..." if len(due) > 4 else "")
        icon = None
        try:
            f = next((x for x in self.follows.all() if f"{x['provider']}:{x['id']}" == due[0]["key"]), None)
            icon = system.cache_avatar(f.get("avatar"), due[0]["key"]) if f else None
        except Exception:
            pass
        system.notify(title, text, icon, f"{system.PROTOCOL}://open/calendar")
        self._mark_notified(f"date:{d['key']}:{d['kind']}:{d['date']}" for d in due)

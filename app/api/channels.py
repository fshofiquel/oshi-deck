"""Followed channels: follow / unfollow, imports, blocked channels."""
import json

from appinfo import LIVESTREAM_MONITOR_FILE
from core.sources import twitch, youtube


def _other_platform_account(text):
    """A Kick / TwitCasting / bilibili / OPENREC / SHOWROOM / SOOP / niconico account link -> a follow
    entry {provider, id, name, handle, url} (checked for going live through Streamlink: core/sources/otherlive.py)."""
    from core.sources import newchannels, platforms
    n = newchannels.normalise(text)
    if not n or n[0] in ("youtube", "twitch", "x") or n[0] not in platforms.PLATFORMS:
        return None
    pid, kind, value = n
    cid = f"{kind}:{value}" if pid == "bilibili" else value          # bilibili: "room:N" / "uid:N"
    return {"provider": pid, "id": cid, "name": value, "handle": value, "avatar": "",
            "url": newchannels.account_url(pid, cid)}


class ChannelsApi:

    # ---- follows
    def follows(self):
        return self._app.follows.all()


    def add_channel(self, text):
        text = (text or "").strip()
        if not text:
            return {"ok": False, "message": "Enter a channel"}
        try:
            other = _other_platform_account(text)
            if other:
                entry = other
            elif "twitch.tv" in text.lower() or text.lower().startswith("twitch:"):
                entry = twitch.resolve_channel(text)
            else:
                entry = youtube.resolve_channel(text)
        except Exception as e:
            return {"ok": False, "message": str(e).replace("ERROR: ", "")}
        added = self._app.follows.add_many([entry])
        self._app.monitor.refresh()
        return {"ok": True, "added": added, "entry": entry, "follows": self._app.follows.all()}


    def follow(self, entry):
        self._app.follows.add_many([entry])
        self._app.monitor.refresh()
        if entry.get("provider") and entry.get("id"):
            self._app.profiles.poke(f"{entry['provider']}:{entry['id']}")      # its profile right away
        return self._app.follows.all()


    def unfollow(self, provider, cid):
        self._app.follows.remove(provider, cid)
        return self._app.follows.all()


    def import_livestream_monitor(self, path=""):
        path = path or LIVESTREAM_MONITOR_FILE
        if not path:
            return {"ok": False, "message": "Choose your Livestream Monitor livestreams.json file first."}
        try:
            with open(path, "r", encoding="utf-8-sig") as f:
                data = json.load(f)
        except Exception as e:
            return {"ok": False, "message": f"Could not read {path}: {e}"}
        entries, twitch_ids = [], []
        for x in data.get("LivestreamFileEntries") or []:
            raw = (x.get("LivestreamId") or "").strip().strip("/?").strip()
            prov = (x.get("StreamProvider") or "").lower()
            name = (x.get("DisplayName") or "").strip()
            if prov == "youtube":
                cid = youtube.clean_channel_id(raw)
                if cid:
                    entries.append({"provider": "youtube", "id": cid, "name": name,
                                    "handle": name if name.startswith("@") else ""})
            elif prov.startswith("twitch") and raw.isdigit():
                twitch_ids.append(raw)
                entries.append({"provider": "twitch", "id": raw, "name": name})
        # fill in Twitch logins / avatars (2 requests for ~140 channels)
        try:
            info = {u["id"]: u for u in twitch.users_by_id(twitch_ids)}
            for e in entries:
                u = info.get(e["id"]) if e["provider"] == "twitch" else None
                if u:
                    e.update(name=u["name"], handle=u["login"], avatar=u["avatar"])
        except Exception as e:
            self._app.log("import", "warning", f"Twitch lookup failed: {e}")
        added = self._app.follows.add_many(entries)
        self._app.monitor.refresh()
        yt = sum(1 for e in entries if e["provider"] == "youtube")
        return {"ok": True, "added": added, "total": len(entries), "youtube": yt,
                "twitch": len(entries) - yt, "follows": self._app.follows.all()}


    def import_subscriptions(self):
        try:
            entries = youtube.subscriptions(self._app.cookies_path())
        except Exception as e:
            return {"ok": False, "message": str(e).replace("ERROR: ", "")}
        added = self._app.follows.add_many(entries)
        self._app.monitor.refresh()
        return {"ok": True, "added": added, "total": len(entries), "follows": self._app.follows.all()}


    # ---- blocked channels (never shown in the lists or notified - e.g. hosts of guest/collab streams)
    def block_channel(self, key, name=""):
        a = self._app
        lst = [b for b in (a.settings.get("blocked_channels") or []) if b.get("key") != key]
        if key:
            lst.append({"key": key, "name": name or key})
        a.settings.data["blocked_channels"] = lst
        a.settings.save()
        a.emit("monitor", a.ui_state())
        return lst


    def unblock_channel(self, key):
        a = self._app
        lst = [b for b in (a.settings.get("blocked_channels") or []) if b.get("key") != key]
        a.settings.data["blocked_channels"] = lst
        a.settings.save()
        a.emit("monitor", a.ui_state())
        return lst

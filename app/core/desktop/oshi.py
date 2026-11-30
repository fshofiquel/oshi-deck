"""Your oshi: 1-3 stars per talent (data/oshi.json: {"tiers": {talent main key: 1..3}}).

1 star: pinned first in Followed streams, "Oshi" filters (streams, Posts), first on My day.
2 stars: + their notifications come even when a filter would drop them (e.g. notify_youtube off) and use
         a distinct sound.
3 stars: + their "live" notification stays on screen until clicked (with a Watch button) and isn't held
         back in full screen (core/desktop/system.py notify(priority=3)).
Keys are the talent's main key (core/sources/talents.py); shell/notify.py (oshi_tier) resolves a channel to its talent.
"""
import json
import os
import threading

from core.desktop.settings import DATA_DIR

OSHI_FILE = os.path.join(DATA_DIR, "oshi.json")


class Oshi:
    def __init__(self, path=None):
        self.path = path or OSHI_FILE
        self._lock = threading.Lock()
        try:
            with open(self.path, encoding="utf-8") as f:
                d = json.load(f)
            t = d.get("tiers") if isinstance(d, dict) else None
            self.tiers = {k: int(v) for k, v in (t or {}).items() if isinstance(v, int) and 1 <= v <= 3}
        except (OSError, ValueError, TypeError):
            self.tiers = {}

    def all(self):
        with self._lock:
            return dict(self.tiers)

    def tier(self, key):
        with self._lock:
            return self.tiers.get(key, 0)

    def set(self, key, tier):
        """tier 0 removes the star. -> all tiers"""
        tier = max(0, min(3, int(tier or 0)))
        with self._lock:
            if tier:
                self.tiers[key] = tier
            else:
                self.tiers.pop(key, None)
            data = json.dumps({"tiers": self.tiers}, ensure_ascii=False, indent=1)
            with open(self.path + ".tmp", "w", encoding="utf-8") as f:
                f.write(data)
            os.replace(self.path + ".tmp", self.path)
            return dict(self.tiers)

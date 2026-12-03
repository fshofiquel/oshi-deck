"""Settings and followed-channel storage (JSON files in <project>/data)."""
import json
import os
import shutil
import threading

import sys

from core.common.store import read_json, write_json

if getattr(sys, "frozen", False):
    # packaged .exe: bundled files live in _MEIPASS; data stays next to the project
    APP_DIR = getattr(sys, "_MEIPASS", os.path.dirname(sys.executable))
    _exe_dir = os.path.dirname(os.path.abspath(sys.executable))
    PROJECT_DIR = _exe_dir
    if not os.path.isdir(os.path.join(_exe_dir, "data")) and os.path.isdir(os.path.join(_exe_dir, "..", "data")):
        PROJECT_DIR = os.path.abspath(os.path.join(_exe_dir, ".."))
else:
    # this file is app/core/desktop/settings.py: three levels up is app/
    APP_DIR = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
    PROJECT_DIR = os.path.dirname(APP_DIR)
DATA_DIR = os.path.join(PROJECT_DIR, "data")
SETTINGS_FILE = os.path.join(DATA_DIR, "settings.json")
FOLLOWS_FILE = os.path.join(DATA_DIR, "follows.json")
TMP_DIR = os.path.join(DATA_DIR, "tmp")

CACHE_DIR = os.path.join(DATA_DIR, "cache")

os.makedirs(DATA_DIR, exist_ok=True)
os.makedirs(TMP_DIR, exist_ok=True)
os.makedirs(CACHE_DIR, exist_ok=True)

# Everything stays on the app's own drive, nothing piles up on C:. Temp files of the app and of
# every program it starts (the WebView2 browser, Streamlink, yt-dlp, mpv - they inherit this
# environment) go to data/tmp; yt-dlp's cache (XDG_CACHE_HOME) to data/cache.
os.environ["TEMP"] = os.environ["TMP"] = TMP_DIR
os.environ["XDG_CACHE_HOME"] = CACHE_DIR
import tempfile  # noqa: E402
tempfile.tempdir = TMP_DIR


def clean_tmp(max_age=86400):
    """Leftovers in data/tmp older than a day (files still in use are skipped)."""
    import shutil
    import time
    now = time.time()
    for name in os.listdir(TMP_DIR):
        p = os.path.join(TMP_DIR, name)
        try:
            if now - os.path.getmtime(p) < max_age:
                continue
            if os.path.isdir(p):
                shutil.rmtree(p)
            else:
                os.remove(p)
        except OSError:
            pass

def _first_existing(*paths):
    for p in paths:
        if p and os.path.isfile(p):
            return p
    return ""


def _defaults():
    return {
        # streaming (mirrors Streamlink Twitch GUI's Streaming / Player settings)
        # found on PATH, else where the official Windows installer puts it
        "streamlink_path": _first_existing(shutil.which("streamlink") or "",
                                           os.path.join(os.environ.get("ProgramFiles") or r"C:\Program Files",
                                                        "Streamlink", "bin", "streamlink.exe")),
        "quality": "best",            # best | 2160p | 1440p | 1080p | 720p | 480p | 360p | worst | audio
        "confirm_quality": True,      # pick the quality in the launch dialog before the stream starts
        "player_path": "",            # empty = "Default" player (the one from streamlink's config)
        "player_args": "",
        "player_input": "stdin",      # stdin | fifo | http | passthrough
        "player_no_close": False,
        "advanced": False,
        "custom_params": "",
        "hls_live_edge": 3,
        "stream_segment_threads": 1,
        "retry_open": 1,
        "retry_streams": 1,
        "chat_on_launch": False,
        "chat_mode": "window",        # window | browser
        "chat_on_top": False,
        "chat_docked": True,          # dock the chat to the left of the stream's player window
        "chat_dock": {"width": 380},
        "collab_layout": "side",      # side | grid | main_stack | main_row | free
        "collab_chat": "none",        # none | separate | docked (main stream only)
        "collab_follow_click": False, # clicking a collab window gives it the sound
        "collab_glued": True,         # multi-stream windows move / resize together
        "chat_window": {"width": 400, "height": 700},
        "chat_livetl": True,          # LiveTL (+ its built-in HyperChat) in the chat window
        "adblock": True,              # uBlock Origin Lite in the app's windows
        "video_window": {"width": 1280, "height": 800},
        "show_modal": True,
        "wizard_done": False,         # the first-run setup wizard was finished or closed (js/wizard.js)
        "wizard_started": False,      # it opened by itself on a new setup: it comes back until finished
        "renamed_2_0": False,         # the 2.0 rename (Oshi Deck) moved autostart + shortcuts (system.migrate_rename)
        "whats_new_2_0_seen": False,  # the "What's new in 2.0" note was shown (js/wizard.js); never on a fresh install
        # YouTube handover: yt-dlp + cookies -> direct HLS URL -> streamlink.
        # Needed for members-only streams; also marks the video as watched.
        "ytdlp_handover": True,
        "ytdlp_path": _first_existing(shutil.which("yt-dlp") or ""),
        "mark_watched": True,
        # play inside the app's video page instead of a separate mpv window (YouTube videos / live streams)
        "video_in_app": True,
        "live_in_app": False,
        # a cookies.txt in your user folder is picked up by itself; otherwise set one in Settings
        "cookies_path": _first_existing(os.path.join(os.path.expanduser("~"), "cookies.txt")),
        "lsm_import": False,          # hidden: show the Livestream Monitor import (wizard + Settings) - for setups that use it
        # monitoring / notifications
        "check_interval": 2,          # minutes
        "youtube_api_key": "",        # optional YouTube Data API v3 key: faster, cheaper live checks
        "holodex_key": "",            # optional Holodex API key: tags, collabs, company pages, songs
        "notify": True,
        "notify_youtube": True,
        "notify_twitch": True,
        "notify_upcoming": False,     # notify shortly before scheduled streams start
        "notify_soon_minutes": 10,    # ...this many minutes before
        "notify_max_age_days": 1,     # no "is live" notification for streams live longer than this
        "notify_outfits": True,       # a followed talent got a new outfit (core/sources/outfits.py)
        "notify_dates": True,         # birthdays / debut anniversaries of followed talents (once a day each)
        "notify_new_channels": True,  # a followed talent has a channel you don't follow (e.g. a new Twitch)
        "tweets_enabled": False,      # tweet feed through your X sign-in (Tweets page; off until switched on)
        "tweets_replies": False,      # also their replies to other people
        "official_x": ["hololivetv", "hololive_En", "hololive_Id", "holostars_EN"],   # official X accounts for Home's news (not in Posts)
        "notify_posts": True,         # new YouTube community posts (grouped per check)
        "notify_members_posts": True, # members-only posts of channels you're a member of
        "backup_dir": "",             # backups: "" = data/backups/full (core/desktop/backup.py)
        "backup_keys": True,          # API keys in the backup's settings.json
        "gdrive_client_id": "",       # your own Google "Desktop app" OAuth client (Settings > Backups)
        "gdrive_client_secret": "",
        "notify_fullscreen": "hold",   # while something is full screen: hold (show after) | skip | show
        "x_auto_like": False,          # Like clicks X's Like button for you (automation on X: off by default)
        "deepl_key": "",               # DeepL API key (Posts > Translate); "" = open Google Translate in the browser
        "notify_click": "launch",     # launch | browser | window
        "upcoming_hours": 24,
        # gui
        "close_to_tray": True,
        "mini_strip": True,           # the mini player strip above the tray (core/desktop/strip.py)
        "start_minimized": False,
        "run_at_startup": False,      # start with Windows, minimized to the tray
        "accent": "purple",           # purple | red
        "theme": "black",             # black (pitch black) | grey
        "homepage": "myday",
        "show_info": "title",         # title | none
        "card_size": "medium",        # small | medium | large | xlarge
        "hover_card": True,
        "blocked_channels": [],       # [{key: "youtube:UC..." | "twitch:123", name}] never shown / notified
        "link_suggest_dismissed": [],  # ["twitch:1|youtube:UC..."] Talents' "Same talent?" pairs you said aren't the same
        "org_frames": True,           # company colour strip + logo on stream cards (Holodex org)
        "talent_logos": True,         # talents' name logos instead of their names (Hololive Fan Wiki / VTuber wiki)
        "twitch_click": "browser",    # browser | streamlink
        "sort": "viewers",            # viewers | uptime | name
        "window": {"width": 1200, "height": 720, "maximized": False},
    }


def _merge(base, over):
    out = dict(base)
    for k, v in (over or {}).items():
        if k in out and isinstance(out[k], dict) and isinstance(v, dict):
            out[k] = _merge(out[k], v)
        else:
            out[k] = v
    return out


def _load_json(path, default):
    return read_json(path, default)


def _save_json(path, data):
    write_json(path, data, indent=2)          # settings / follows: readable, atomic


class Settings:
    def __init__(self):
        self._lock = threading.Lock()
        self.fresh = not os.path.isfile(SETTINGS_FILE)       # no settings.json yet = a fresh install
        self.data = _merge(_defaults(), _load_json(SETTINGS_FILE, {}))
        if self.fresh:                                        # nothing to move over, nothing "new" to tell
            self.data["renamed_2_0"] = self.data["whats_new_2_0_seen"] = True
        # quality presets were renamed from Source/High/Medium/Low to resolutions
        legacy = {"source": "best", "high": "720p", "medium": "480p", "low": "360p"}
        self.data["quality"] = legacy.get(self.data.get("quality"), self.data.get("quality") or "best")
        self.data.pop("qualities", None)
        # presets got separate 60fps/30fps variants; plain "720p" used to allow 60fps, so keep that meaning
        if not self.data.get("quality_fps_v2"):
            q = self.data.get("quality") or ""
            if q in ("2160p", "1440p", "1080p", "720p"):
                self.data["quality"] = q + "60"
            self.data["quality_fps_v2"] = True
        # 2.3.3: Home became the start page - setups that still start on Live (saved before Home existed) move once;
        # choosing Live again afterwards sticks (the flag is set either way)
        if not self.data.get("homepage_home_v1"):
            if self.data.get("homepage") == "user.followedStreams":
                self.data["homepage"] = "myday"
            self.data["homepage_home_v1"] = True
        self.save()

    def get(self, key, default=None):
        return self.data.get(key, default)

    def needs_wizard(self, follow_count):
        """True until the wizard is finished / closed, while nobody is followed yet - or once it opened by itself
        (a new setup that imported follows and then quit halfway). An existing setup has follows and never started it."""
        return bool(not self.data.get("wizard_done") and (not follow_count or self.data.get("wizard_started")))

    def update(self, values):
        with self._lock:
            self.data = _merge(self.data, values or {})
            _save_json(SETTINGS_FILE, self.data)
        return self.data

    def save(self):
        with self._lock:
            _save_json(SETTINGS_FILE, self.data)


BACKUP_DIR = os.path.join(DATA_DIR, "backups")
BACKUP_KEEP = 14          # daily copies of follows.json kept in data/backups
GUARD_MIN = 10            # the size guard only matters for lists at least this long


def _count(path):
    """Number of entries in a JSON list file, or None if it can't be read."""
    d = _load_json(path, None)
    return len(d) if isinstance(d, list) else None


def _shrunk(new, old):
    """True if a list of `new` entries would replace a much longer one (`old`)."""
    return old is not None and old >= GUARD_MIN and new < old / 2


def _days_ago(today, n):
    """'YYYYMMDD' n days before the 'YYYYMMDD' date `today`."""
    import datetime
    d = datetime.datetime.strptime(today, "%Y%m%d") - datetime.timedelta(days=n)
    return d.strftime("%Y%m%d")


def backup_follows(today=None):
    """Once a day: copy follows.json to data/backups/follows-YYYYMMDD.json, keep the newest
    BACKUP_KEEP. Skipped when the file is much smaller than the newest backup (then the newest
    good copy stays the newest). Returns the backup path or None."""
    import re
    import time
    try:
        if not os.path.isfile(FOLLOWS_FILE):
            return None
        today = today or time.strftime("%Y%m%d")
        os.makedirs(BACKUP_DIR, exist_ok=True)
        dated = sorted(n for n in os.listdir(BACKUP_DIR) if re.fullmatch(r"follows-\d{8}\.json", n))
        dst = os.path.join(BACKUP_DIR, f"follows-{today}.json")
        if os.path.basename(dst) in dated:
            return None
        cur = _count(FOLLOWS_FILE)
        if cur is None:
            return None
        # a much smaller list than the newest backup is held back for a few days (a glitch shouldn't
        # push good copies out); if it's still that small after that, it was meant - back it up
        newest = os.path.join(BACKUP_DIR, dated[-1]) if dated else ""
        if newest and _shrunk(cur, _count(newest)) and dated[-1][8:16] >= _days_ago(today, 3):
            return None
        shutil.copy2(FOLLOWS_FILE, dst)
        dated.append(os.path.basename(dst))
        for old in sorted(dated)[:-BACKUP_KEEP]:
            try:
                os.remove(os.path.join(BACKUP_DIR, old))
            except OSError:
                pass
        return dst
    except OSError:
        return None


class Follows:
    """Followed channels. Each entry:
    {provider: youtube|twitch, id, name, handle, avatar, added}
    YouTube id = UC... channel id, Twitch id = numeric user id (login kept in handle).
    """

    def __init__(self):
        self._lock = threading.Lock()
        self.items = []
        self._read_only = False   # the file exists but couldn't be read: never write over it
        self.unfollowed = None    # core/desktop/prune.py Unfollowed: notes unfollow dates (set by the app)
        if os.path.isfile(FOLLOWS_FILE):
            import time
            data = err = None
            for _ in range(3):          # e.g. a virus scanner holding the file for a moment
                try:
                    with open(FOLLOWS_FILE, "r", encoding="utf-8") as f:
                        data, err = json.load(f), None
                    break
                except OSError as e:
                    err = e
                    time.sleep(0.5)
                except ValueError as e:
                    err = e
                    break
            if isinstance(data, list):
                self.items = data
            elif isinstance(err, OSError):
                self._read_only = True
                print(f"[follows] could not read {FOLLOWS_FILE}: {err} - changes won't be saved", file=sys.stderr)
            else:
                # damaged / not a list: keep a copy in backups, then start from an empty list
                try:
                    os.makedirs(BACKUP_DIR, exist_ok=True)
                    shutil.copy2(FOLLOWS_FILE, os.path.join(
                        BACKUP_DIR, time.strftime("follows-unreadable-%Y%m%d-%H%M%S.json")))
                except OSError:
                    self._read_only = True
        backup_follows()

    def _save(self):
        """Writes follows.json (lock held). Refuses to replace a long list with a much shorter one,
        and to write at all when the file couldn't be read at startup."""
        if self._read_only:
            return False
        on_disk = _count(FOLLOWS_FILE)
        if _shrunk(len(self.items), on_disk):
            print(f"[follows] not saved: {len(self.items)} channels would replace {on_disk}", file=sys.stderr)
            return False
        backup_follows()
        try:
            _save_json(FOLLOWS_FILE, self.items)
        except OSError as e:
            print(f"[follows] not saved: {e}", file=sys.stderr)
            return False
        return True

    @staticmethod
    def key(provider, cid):
        return f"{provider}:{cid}"

    def all(self):
        with self._lock:
            return [dict(x) for x in self.items]

    def has(self, provider, cid):
        with self._lock:
            return any(x["provider"] == provider and x["id"] == cid for x in self.items)

    def add_many(self, entries):
        """Adds entries that are not followed yet. Returns number added."""
        import time
        added = 0
        new = []
        with self._lock:
            known = {self.key(x["provider"], x["id"]) for x in self.items}
            for e in entries:
                if not e.get("provider") or not e.get("id"):
                    continue
                k = self.key(e["provider"], e["id"])
                if k in known:
                    continue
                known.add(k)
                self.items.append({
                    "provider": e["provider"],
                    "id": e["id"],
                    "name": e.get("name") or e.get("handle") or e["id"],
                    "handle": e.get("handle") or "",
                    "avatar": e.get("avatar") or "",
                    "added": e.get("added") or int(time.time()),
                })
                added += 1
                new.append(k)
            if added and not self._save():
                new = []
        self._tell_unfollowed(followed=new)
        return added

    def remove(self, provider, cid):
        with self._lock:
            n = len(self.items)
            self.items = [x for x in self.items if not (x["provider"] == provider and x["id"] == cid)]
            changed = len(self.items) != n
            saved = changed and self._save()
        if saved:
            self._tell_unfollowed(gone=[self.key(provider, cid)])
        return changed

    def _tell_unfollowed(self, followed=(), gone=()):
        """Note / clear unfollow dates - after the lock is released (another component's file)."""
        u = self.unfollowed
        if u is None or not (followed or gone):
            return
        try:
            if gone:
                u.note(gone)
            if followed:
                u.clear(followed)
        except Exception as e:
            print(f"[follows] unfollowed.json not updated: {e}", file=sys.stderr)

    def update_meta(self, provider, cid, **meta):
        changed = False
        with self._lock:
            for x in self.items:
                if x["provider"] == provider and x["id"] == cid:
                    for k, v in meta.items():
                        if v and x.get(k) != v:
                            x[k] = v
                            changed = True
            if changed:
                self._save()
        return changed

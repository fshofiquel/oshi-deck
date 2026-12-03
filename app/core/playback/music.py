"""The music player: one hidden, audio-only mpv (no window) controlled over its JSON IPC pipe.

* Queue / shuffle / repeat / Oshi radio live in Python (Queue, pick_radio) - pure, testable without mpv.
* Songs are slices of YouTube streams: loadfile <url> replace -1 "start=S,end=E". The next song is appended to
  mpv's playlist ahead of time so yt-dlp resolves it early; mpv then moves on by itself (gapless-ish).
* MpvLink: one reading thread (observes time-pos / duration / pause / volume, passes events on) and one sender
  thread (each command opens the pipe briefly - a synchronous Windows pipe handle can't read and write at once).
* MusicPlayer.state() / the "music" event: {state, song, index, queue (song ids), pos, duration, paused, volume,
  shuffle, repeat, radio, error}.  state: idle | loading | playing | paused | ended | error.
"""
import json
import os
import queue as _queue
import random
import shutil
import subprocess
import threading
import time
import uuid

CREATE_NO_WINDOW = 0x08000000
RADIO_AHEAD = 10                 # radio keeps this many songs queued after the current one
RADIO_RECENT = 30                # ...and doesn't repeat any of the last 30
RADIO_KEEP_BEHIND = 40           # played radio songs kept behind the current one (for "previous")
PREV_RESTART_AFTER = 3.0         # previous: past this many seconds into a song = restart it
POS_EMIT_EVERY = 1.0
MAX_FAILS = 3                    # songs in a row that failed to load before the player gives up
REPEATS = ("off", "all", "one")
MPV_MISSING = "mpv was not found. Set it in Settings > Player."


def watch_url(video_id):
    return f"https://www.youtube.com/watch?v={video_id}"


def load_options(song):
    """mpv per-file options for a song's slice of the stream."""
    start, end = int(song.get("start") or 0), int(song.get("end") or 0)
    opts = f"start={start}"
    if end > start:
        opts += f",end={end}"
    return opts


def loadfile(song, mode, url=None):
    """The IPC command that loads a song: mode "replace" (play now) or "append" (play after the current one).
    url: the stream's direct audio address when it's known (starts at once), else the watch page (mpv's ytdl hook
    looks it up first - ~10 s)."""
    return ["loadfile", url or watch_url(song["video_id"]), mode, -1, load_options(song)]


class AudioUrls:
    """Direct audio addresses of streams, looked up with yt-dlp ahead of time and kept a few hours (YouTube's links
    expire after ~6 h). All songs of one setlist share one lookup. Lookups run in background threads."""
    TTL = 4 * 3600

    def __init__(self, ytdlp_fn, cookies_fn, tmp_dir_fn, run=None, clock=time.time, threaded=True):
        self.ytdlp_fn, self.cookies_fn, self.tmp_dir_fn = ytdlp_fn, cookies_fn, tmp_dir_fn
        self._run = run or self._run_real
        self.clock, self.threaded = clock, threaded
        self._cache = {}             # video_id -> (url, time)
        self._busy = {}             # video_id -> callbacks waiting for its lookup
        self._lock = threading.Lock()

    def get(self, vid):
        with self._lock:
            hit = self._cache.get(vid)
            if hit and self.clock() - hit[1] < self.TTL:
                return hit[0]
            return None

    def forget(self, vid):
        with self._lock:
            self._cache.pop(vid, None)

    def prefetch(self, vid, on_done=None):
        """Look the address up unless it's known / being looked up; on_done(vid) after a successful lookup."""
        if not vid or self.get(vid):
            return
        with self._lock:
            waiting = self._busy.get(vid)
            if waiting is not None:                  # already being looked up: just wait for it too
                if on_done:
                    waiting.append(on_done)
                return
            self._busy[vid] = [on_done] if on_done else []
        if self.threaded:
            threading.Thread(target=self._lookup, args=(vid,), daemon=True, name="music-url").start()
        else:
            self._lookup(vid)

    def _lookup(self, vid):
        url = None
        try:
            url = self._run(vid)
        except Exception:
            url = None
        with self._lock:
            waiting = self._busy.pop(vid, None) or []
            if url:
                self._cache[vid] = (url, self.clock())
        if url:
            for fn in waiting:
                fn(vid)

    def _run_real(self, vid):
        ytdlp = self.ytdlp_fn() or ""
        if not (ytdlp and os.path.isfile(ytdlp)):
            return None
        cmd = [ytdlp, "-f", "bestaudio/best", "-g", "--no-warnings", "--no-playlist"]
        copy = None
        cookies = self.cookies_fn() or ""
        if cookies and os.path.isfile(cookies):            # a copy: yt-dlp rewrites the file it's given
            copy = os.path.join(self.tmp_dir_fn(), f"music-cookies-{vid}-{threading.get_ident()}.txt")
            shutil.copyfile(cookies, copy)
            cmd += ["--cookies", copy]
        try:
            out = subprocess.run(cmd + [watch_url(vid)], capture_output=True, text=True, timeout=60,
                                 creationflags=CREATE_NO_WINDOW).stdout
        finally:
            if copy:
                try:
                    os.remove(copy)
                except OSError:
                    pass
        return next((line.strip() for line in out.splitlines() if line.startswith("http")), None)


def song_length(song):
    return max(0, int(song.get("end") or 0) - int(song.get("start") or 0))


# --------------------------------------------------------------------- radio
def pick_radio(pool, tier_fn, recent_ids, rng=random):
    """One song for the Oshi radio, or None. Songs of your oshi only (weight = stars: 3 -> x3, 2 -> x2, 1 -> x1);
    songs of the others only when you have no oshi song at all. Songs in recent_ids are skipped (when that leaves
    nothing, any song but the very last one)."""
    pool = list(pool)
    if not pool:
        return None
    tiers = {}
    for s in pool:
        k = s["channel_key"]
        if k not in tiers:
            tiers[k] = max(0, min(3, int(tier_fn(k) or 0)))
    oshi = [s for s in pool if tiers[s["channel_key"]] > 0]
    cands = oshi or pool
    recent_ids = list(recent_ids)
    seen = set(recent_ids)
    fresh = [s for s in cands if s["id"] not in seen]
    if not fresh:
        last = recent_ids[-1] if recent_ids else None
        fresh = [s for s in cands if s["id"] != last] or cands
    weights = [tiers[s["channel_key"]] or 1 for s in fresh]
    return rng.choices(fresh, weights=weights, k=1)[0]


# --------------------------------------------------------------------- queue
class Queue:
    """The play queue: `items` in play order (what the UI shows), `index` of the current song, shuffle + repeat.
    Entries are song dicts (the same song can be in it twice)."""

    def __init__(self, rng=random):
        self.rng = rng
        self.base = []              # the order the songs were added in (for switching shuffle off again)
        self.items = []
        self.index = -1
        self.shuffle = False
        self.repeat = "off"

    def current(self):
        return self.items[self.index] if 0 <= self.index < len(self.items) else None

    def set(self, songs, index=0):
        self.base = [dict(s) for s in songs]
        self.items = list(self.base)
        self.index = index if 0 <= index < len(self.items) else (0 if self.items else -1)
        if self.shuffle and self.items:
            self._shuffle_keep_current()

    def _shuffle_keep_current(self):
        cur = self.items[self.index]
        rest = [s for s in self.items if s is not cur]
        self.rng.shuffle(rest)
        self.items = [cur] + rest
        self.index = 0

    def set_shuffle(self, on):
        on = bool(on)
        if on == self.shuffle:
            return
        self.shuffle = on
        if not self.items:
            return
        cur = self.current()
        if on:
            self._shuffle_keep_current()
        else:
            self.items = list(self.base)
            self.index = next((i for i, s in enumerate(self.items) if s is cur), 0)

    def set_repeat(self, mode):
        self.repeat = mode if mode in REPEATS else "off"

    def peek_next(self, auto=True, radio=False):
        """Index of the song after the current one, or None (end of the queue with repeat off).
        repeat "one" only repeats on its own (auto) - a manual next moves on."""
        if not self.items:
            return None
        if auto and self.repeat == "one" and not radio:
            return self.index
        if self.index + 1 < len(self.items):
            return self.index + 1
        if self.repeat != "off" and not radio:
            return 0
        return None

    def prev_index(self):
        """Index to go back to (the first song restarts itself; repeat all wraps to the last)."""
        if self.index > 0:
            return self.index - 1
        if self.repeat == "all" and len(self.items) > 1:
            return len(self.items) - 1
        return self.index

    def enqueue(self, songs, next_up=False):
        songs = [dict(s) for s in songs]
        if not self.items:
            self.set(songs, 0)
            return
        if next_up:
            at = self.index + 1
            self.items[at:at] = songs
            cur = self.current()
            bi = next((i for i, s in enumerate(self.base) if s is cur), len(self.base) - 1)
            self.base[bi + 1:bi + 1] = songs
        else:
            self.items.extend(songs)
            self.base.extend(songs)

    def remove(self, i):
        """Take the song at queue position i out. -> True when it was the current one (the caller loads the new one)."""
        if not 0 <= i < len(self.items):
            return False
        gone = self.items.pop(i)
        self.base = [s for s in self.base if s is not gone]
        if i < self.index:
            self.index -= 1
            return False
        if i == self.index:
            if self.index >= len(self.items):
                self.index = len(self.items) - 1
            return True
        return False

    def clear(self, keep_current=False):
        cur = self.current() if keep_current else None
        self.items = [cur] if cur else []
        self.base = list(self.items)
        self.index = 0 if cur else -1

    def trim_behind(self, keep):
        """Radio: forget played songs beyond `keep` behind the current one."""
        extra = self.index - keep
        if extra > 0:
            del self.items[:extra]
            self.index -= extra
            self.base = list(self.items)


# ----------------------------------------------------------------- mpv link
class MpvLink:
    """Talks to one mpv over its IPC pipe. on_event(dict) for every mpv event / property change (reader thread);
    on_close() when the pipe ends (mpv quit / died). send() never blocks the caller."""

    PROPS = (("time-pos", 1), ("duration", 2), ("pause", 3), ("volume", 4))

    def __init__(self, pipe, on_event, on_close, opener=None, sleep=time.sleep, tries=150):
        self.pipe, self.on_event, self.on_close = pipe, on_event, on_close
        self._open = opener or (lambda p: open(p, "r+b", buffering=0))
        self._sleep, self._tries = sleep, tries
        self._q = _queue.Queue()
        self._closed = False
        threading.Thread(target=self._read, name="music-ipc-read", daemon=True).start()
        threading.Thread(target=self._write, name="music-ipc-write", daemon=True).start()

    def send(self, *command):
        if not self._closed:
            self._q.put(list(command))

    def close(self):
        self._closed = True
        self._q.put(None)

    def _connect(self, writer=False):
        for _ in range(self._tries if not (writer and self._closed) else 5):
            if self._closed and not writer:
                return None
            try:
                return self._open(self.pipe)
            except OSError:
                self._sleep(0.2)
        return None

    def _write(self):
        while True:
            cmd = self._q.get()
            if cmd is None:
                return
            f = self._connect(writer=True)
            if f is None:
                return
            try:
                f.write(json.dumps({"command": cmd}).encode() + b"\n")
            except (OSError, ValueError):
                pass
            finally:
                try:
                    f.close()
                except (OSError, ValueError):
                    pass

    def _read(self):
        f = self._connect()
        try:
            if f is not None:
                f.write("".join(json.dumps({"command": ["observe_property", i, n]}) + "\n"
                                for n, i in self.PROPS).encode())
                self._pump(f)
        except (OSError, ValueError):
            pass
        finally:
            if f is not None:
                try:
                    f.close()
                except (OSError, ValueError):
                    pass
            was_closed, self._closed = self._closed, True
            self._q.put(None)
            if not was_closed:
                try:
                    self.on_close()
                except Exception:
                    pass

    def _pump(self, f):
        buf = b""
        while not self._closed:
            chunk = f.read(4096)
            if not chunk:
                return
            buf += chunk
            lines = buf.split(b"\n")
            buf = lines.pop()
            for line in lines:
                try:
                    ev = json.loads(line)
                except ValueError:
                    continue
                if isinstance(ev, dict) and ev.get("event"):
                    try:
                        self.on_event(ev)
                    except Exception:
                        pass


# -------------------------------------------------------------------- player
class MusicPlayer:
    def __init__(self, settings, log, emit, cookies_path=None, pool_fn=None, tier_fn=None, rng=random,
                 clock=time.monotonic, find_mpv=None, spawn=None, link_factory=None, tmp_dir=None, urls=None):
        """emit(name, payload) -> the window. pool_fn() -> the library's songs (Oshi radio). tier_fn(channel_key) -> 0..3.
        find_mpv / spawn / link_factory are replaceable for tests (no mpv, no pipe)."""
        self.settings, self.log, self._emit_fn = settings, log, emit
        self.cookies_path = cookies_path or (lambda: "")
        self.pool_fn = pool_fn or (lambda: [])
        self.tier_fn = tier_fn or (lambda k: 0)
        self.rng, self.clock = rng, clock
        self._find_mpv = find_mpv
        self._spawn = spawn or self._spawn_real
        self._link_factory = link_factory or (lambda pipe, on_event, on_close: MpvLink(pipe, on_event, on_close))
        self.tmp_dir = tmp_dir
        self._lock = threading.RLock()
        self._link_lock = threading.Lock()
        self._send_lock = threading.RLock()      # outermost: decide + send commands as one step (keeps mpv in order)
        self._awaiting_start = False           # a song was just loaded "replace": an eof from the old one is stale
        self.q = Queue(rng)
        self.radio = False
        self.state_name = "idle"
        self.error = ""
        self.pos = 0.0
        self.mpv_duration = 0.0
        self.paused = False
        self.volume = self._saved_volume()
        self._next_idx = None        # queue index of the song appended to mpv's playlist
        self._fails = 0
        self._link = None
        self._link_token = None
        self._proc = None
        self._cookie_copy = None
        self._stopping = False
        self._last_pos_emit = 0.0
        self._died_once = False
        self.urls = urls or AudioUrls(lambda: self.settings.get("ytdlp_path"), self.cookies_path, self._tmp)
        self._next_url = None        # the address the appended next song was queued with (None = watch page)
        from core.common import watchdog
        self._beat = watchdog.register("Music player", 120)     # Settings > General > Health
        self._beat.waiting(None)

    def _tmp(self):
        if self.tmp_dir is not None:
            return self.tmp_dir
        from core.desktop.settings import TMP_DIR
        return TMP_DIR

    def _url_ready(self, vid):
        """A stream's direct address arrived: if the queued next song still points at the slow watch page, queue it again."""
        def go(cmds):
            nxt = self._next_idx
            if nxt is None or not (0 <= nxt < len(self.q.items)) or not self.q.items[nxt]:
                return
            if self.q.items[nxt].get("video_id") == vid and not self._next_url and self.state_name in ("loading", "playing", "paused"):
                self._sync_next(cmds)
        self._act(go, quiet=True)

    # --------------------------------------------------------------- state
    def _saved_volume(self):
        try:
            return max(0, min(100, int(self.settings.get("music_volume", 100))))
        except (TypeError, ValueError, AttributeError):
            return 100

    def _payload(self):
        """The state for the window. Under the lock - so the Health row below is updated in order, too."""
        self._health(self.state_name)
        song = self.q.current()
        dur = song_length(song) if song else 0
        if song and not dur:
            dur = max(0, self.mpv_duration - int(song.get("start") or 0))
        return {"state": self.state_name, "song": dict(song) if song else None,
                "index": self.q.index if self.q.items else -1, "queue": [s["id"] for s in self.q.items],
                "pos": round(self.pos, 1), "duration": dur, "paused": self.paused, "volume": self.volume,
                "shuffle": self.q.shuffle, "repeat": self.q.repeat, "radio": self.radio, "error": self.error}

    def state(self):
        with self._lock:
            return self._payload()

    def _act(self, fn, quiet=False):
        """Run fn(cmds) under the lock, then send its mpv commands and emit the state outside it."""
        cmds = []
        with self._send_lock:
            with self._lock:
                fn(cmds)
                payload = self._payload()
            self._send_all(cmds)
        if cmds:
            payload = self.state()                  # sending may have failed (no mpv): tell the newest state
        if not quiet:
            self._emit(payload)
        return payload

    def _emit(self, payload):
        try:
            self._emit_fn("music", payload)
        except Exception:
            pass

    def _health(self, st):
        """Settings > General > Health row: working while a song loads / plays (stuck = loading over the limit),
        a planned wait while paused / idle / ended. Called under the lock (from _payload)."""
        beat = self._beat
        if st == "loading":
            if beat.doing != "loading a song":
                beat.tick("loading a song")
        elif st == "playing":
            beat.tick("playing")
        else:
            beat.waiting(None)

    def _fail(self, message):
        """Called under the lock."""
        self.state_name, self.error = "error", message
        self.log("music", "warning", message)

    # ------------------------------------------------------------ commands
    def play(self, songs, index=0):
        songs = [s for s in songs or [] if s.get("video_id")]

        def go(cmds):
            self.radio = False
            self.q.set(songs, index)
            self._fails = 0
            if self.q.items:
                self._start_current(cmds)
            else:
                self._to_idle()
        return self._act(go)

    def start_radio(self):
        def go(cmds):
            self.radio = True
            self.q.set([], 0)
            self._fails = 0
            self._top_up()
            if self.q.items:
                self._start_current(cmds)
            else:
                self.radio = False
                self._fail("No songs in the library yet.")
        return self._act(go)

    def toggle_pause(self, value=None):
        def go(cmds):
            if not self.q.items:
                return
            self.paused = (not self.paused) if value is None else bool(value)
            if self.state_name in ("playing", "paused"):
                self.state_name = "paused" if self.paused else "playing"
            elif self.state_name == "ended" and not self.paused:
                self._start_current(cmds)
                return
            cmds.append(["set_property", "pause", self.paused])
        return self._act(go)

    def next(self):
        def go(cmds):
            nxt = self.q.peek_next(auto=False, radio=self.radio)
            if self.radio:
                self._top_up(1)
                nxt = self.q.peek_next(auto=False, radio=True)
            if nxt is None:
                return
            self.q.index = nxt
            self._start_current(cmds)
        return self._act(go)

    def prev(self):
        def go(cmds):
            if not self.q.items:
                return
            if self.pos > PREV_RESTART_AFTER:
                self._seek(0, cmds)
                return
            self.q.index = self.q.prev_index()
            self._start_current(cmds)
        return self._act(go)

    def seek(self, sec):
        def go(cmds):
            if self.q.current():
                self._seek(sec, cmds)
        return self._act(go)

    def _seek(self, sec, cmds):
        song = self.q.current()
        length = song_length(song)
        sec = max(0.0, float(sec or 0))
        if length:
            sec = min(sec, max(0.0, length - 0.5))
        self.pos = sec
        cmds.append(["seek", int(song.get("start") or 0) + sec, "absolute"])

    def set_volume(self, v):
        def go(cmds):
            self.volume = max(0, min(100, int(float(v))))
            cmds.append(["set_property", "volume", self.volume])
        payload = self._act(go)
        try:
            self.settings.update({"music_volume": payload["volume"]})
        except Exception:
            pass
        return payload

    def set_shuffle(self, on):
        def go(cmds):
            if self.radio:
                self.q.shuffle = bool(on)          # the radio is random anyway
            else:
                self.q.set_shuffle(on)
            self._sync_next(cmds)
        return self._act(go)

    def set_repeat(self, mode):
        def go(cmds):
            self.q.set_repeat(mode)
            self._sync_next(cmds)
        return self._act(go)

    def enqueue(self, songs, next_up=False):
        songs = [s for s in songs or [] if s.get("video_id")]

        def go(cmds):
            if not songs:
                return
            had = bool(self.q.items)
            self.q.enqueue(songs, next_up)
            if not had:
                self.radio = False
                self._fails = 0
                self._start_current(cmds)
            else:
                self._sync_next(cmds)
        return self._act(go)

    def jump(self, i):
        """Play queue position i now (a click in Up next)."""
        def go(cmds):
            i2 = int(i)
            if not 0 <= i2 < len(self.q.items):
                return
            self.q.index = i2
            self._fails = 0
            self.paused = False
            self._start_current(cmds)
        return self._act(go)

    def remove(self, i):
        def go(cmds):
            last = int(i) == len(self.q.items) - 1
            was_current = self.q.remove(int(i))
            if was_current and last and self.q.items and not self.radio and self.q.repeat != "all":
                self.state_name, self.pos, self.paused, self._next_idx = "ended", 0.0, True, None
                cmds.append(["stop"])
                return
            if not self.q.items:
                self._to_idle()
                cmds.append(["stop"])
            elif was_current:
                self._start_current(cmds)
            else:
                self._sync_next(cmds)
        return self._act(go)

    def clear(self):
        """Empty the queue after the current song (the current song keeps playing)."""
        def go(cmds):
            self.q.clear(keep_current=True)
            self.radio = False
            self._sync_next(cmds)
        return self._act(go)

    def stop(self):
        """Stop and empty the queue; quits the hidden mpv."""
        with self._lock:
            self._stopping = True
            self.q.clear()
            self.radio = False
            self._to_idle()
            payload = self._payload()
        self._shutdown_mpv()
        self._emit(payload)
        return payload

    def shutdown(self):
        """The app quits."""
        try:
            self.stop()
        except Exception:
            pass

    # ------------------------------------------------------------ internals
    def _to_idle(self):
        self.state_name, self.error = "idle", ""
        self.pos, self.mpv_duration, self.paused = 0.0, 0.0, False
        self._next_idx = None

    def _start_current(self, cmds):
        """Load the current queue song into mpv now (replace) and queue the next one behind it. Under the lock."""
        song = self.q.current()
        if not song:
            self._to_idle()
            return
        self.state_name, self.error = "loading", ""
        self.pos, self.mpv_duration, self.paused = 0.0, 0.0, False
        self._stopping = False
        self._awaiting_start = True
        self._cur_direct = self.urls.get(song["video_id"])
        cmds.append(loadfile(song, "replace", self._cur_direct))
        self.urls.prefetch(song["video_id"])          # the rest of this setlist starts at once
        cmds.append(["set_property", "pause", False])
        self._next_idx = None
        self._sync_next(cmds, clear=False)

    def _top_up(self, extra=0):
        """Radio: keep RADIO_AHEAD songs queued after the current one (+extra)."""
        if not self.radio:
            return
        pool = None
        if not self.q.items:
            self.q.index = 0                       # the first pick becomes the current song
            self.q.items.append(None)
        while len(self.q.items) - 1 - self.q.index < RADIO_AHEAD + extra:
            if pool is None:
                try:
                    pool = list(self.pool_fn() or [])
                except Exception:
                    pool = []
            start = max(0, self.q.index - RADIO_RECENT + 1)
            recent = [s["id"] for s in self.q.items[start:] if s]
            s = pick_radio(pool, self.tier_fn, recent, self.rng)
            if s is None:
                break
            if self.q.items[-1] is None:
                self.q.items[-1] = dict(s)
            else:
                self.q.items.append(dict(s))
        if self.q.items and self.q.items[-1] is None:      # an empty pool: nothing to play
            self.q.items.clear()
            self.q.index = -1
            return
        self.q.trim_behind(RADIO_KEEP_BEHIND)

    def _sync_next(self, cmds, clear=True):
        """Make mpv's playlist = [current, next song]. Under the lock. Only while a song is loaded / playing: mpv
        would start an appended song by itself when it's idle (after the queue ended)."""
        if self.state_name not in ("loading", "playing", "paused"):
            self._next_idx, self._next_url = None, None
            return
        if self.radio:
            self._top_up()
        if clear:
            cmds.append(["playlist-clear"])         # drops everything but the playing entry
        nxt = self.q.peek_next(auto=True, radio=self.radio)
        if self.q.repeat == "one" and not self.radio:
            nxt = None                              # repeat one reloads the same song itself (see _advance)
        self._next_idx = nxt
        self._next_url = None
        if nxt is not None and self.q.items and self.q.items[nxt]:
            vid = self.q.items[nxt]["video_id"]
            self._next_url = self.urls.get(vid)
            cmds.append(loadfile(self.q.items[nxt], "append", self._next_url))
            if not self._next_url:
                self.urls.prefetch(vid, self._url_ready)

    # --------------------------------------------------------- mpv events
    def on_mpv_event(self, ev):
        """One event / property change from mpv's pipe (reader thread)."""
        cmds = []
        self._send_lock.acquire()
        try:
            payload = self._on_mpv_event_locked(ev, cmds)
            self._send_all(cmds)
        finally:
            self._send_lock.release()
        if payload is not None:
            self._emit(payload)

    def _on_mpv_event_locked(self, ev, cmds):
        emit_now = False
        with self._lock:
            name = ev.get("event")
            if name == "property-change":
                emit_now = self._on_prop(ev.get("name"), ev.get("data"))
            elif name == "file-loaded":
                self._fails = 0
                self._died_once = False
                if self.state_name in ("loading", "playing"):
                    self.state_name = "paused" if self.paused else "playing"
                emit_now = True
            elif name == "start-file":
                self._awaiting_start = False
            elif name == "end-file":
                reason = ev.get("reason")
                # 3: the old song ending just as another was loaded (next / jump): its eof is stale - ignore it
                if reason in ("eof", "error") and not (self._awaiting_start and reason == "eof"):
                    self._advance(reason == "error", cmds)
                    emit_now = True
            return self._payload() if emit_now else None

    def _on_prop(self, prop, data):
        """-> True when the UI should hear about it now. Under the lock."""
        if prop == "time-pos" and data is not None:
            song = self.q.current()
            if not song or self.state_name == "loading":
                return False
            self.pos = max(0.0, float(data) - int(song.get("start") or 0))
            now = self.clock()
            if now - self._last_pos_emit >= POS_EMIT_EVERY:
                self._last_pos_emit = now
                return True
        elif prop == "duration" and data and self.state_name != "loading":
            self.mpv_duration = float(data)
            return True
        elif prop == "pause" and data is not None:
            self.paused = bool(data)
            if self.state_name in ("playing", "paused"):
                self.state_name = "paused" if self.paused else "playing"
            return True
        elif prop == "volume" and data is not None:
            self.volume = int(round(float(data)))
            return True
        return False

    def _advance(self, failed, cmds):
        """The current song ended (or failed to load). mpv itself moves on to the appended next song. Under the lock."""
        cur = self.q.current()
        if failed:
            if cur:
                self.urls.forget(cur.get("video_id"))     # an expired direct address: look it up again next time
            self._fails += 1
            self.log("music", "warning", f"Couldn't play \"{(cur or {}).get('name', '?')}\" - skipping it")
            if self._fails > MAX_FAILS:
                self._fail("Songs keep failing to load - is yt-dlp up to date? (Settings > Components)")
                self.q.clear()
                cmds.append(["stop"])
                return
        elif self.q.repeat == "one" and not self.radio and cur:
            self._start_current(cmds)
            return
        nxt = self._next_idx
        if nxt is None:
            alt = self.q.peek_next(auto=False, radio=self.radio) if failed else None
            if alt is not None and alt != self.q.index:       # nothing was queued behind it: load the next one now
                self.q.index = alt
                self._start_current(cmds)
            elif failed:
                self._fail(f"Couldn't play \"{(cur or {}).get('name', '?')}\".")
            else:
                self.state_name, self.pos, self.paused = "ended", 0.0, True
            return
        self.q.index = nxt
        self.state_name, self.pos, self.mpv_duration = "loading", 0.0, 0.0
        self._sync_next(cmds)                         # mpv already plays `nxt`: queue the one after it

    def _on_closed(self, token=None):
        """mpv's pipe ended: it quit or died."""
        with self._lock:
            if token is not None and token is not self._link_token:
                return                                # an old mpv that we replaced / stopped
            self._link = None
            if self._stopping:
                return
            self._cleanup_proc()
            cur = self.q.current()
            if not cur or self.state_name in ("idle", "ended"):
                return
            if self._died_once:
                self._fail("The music player (mpv) stopped.")
                payload = self._payload()
                cmds = None
            else:
                self._died_once = True
                self.log("music", "warning", "mpv stopped - restarting it once")
                cmds = []
                nxt = self.q.peek_next(auto=False, radio=self.radio)
                if nxt is not None:
                    self.q.index = nxt
                self._start_current(cmds)
                payload = self._payload()
        if cmds:
            self._send_all(cmds)
        self._emit(payload)

    # -------------------------------------------------------- mpv process
    def _send_all(self, cmds):
        if not cmds:
            return
        link = self._ensure_link()
        if link is None:
            return
        for c in cmds:
            link.send(*c)

    def _ensure_link(self):
        with self._link_lock:
            if self._link is not None:
                return self._link
            mpv = self._mpv_path()
            if not mpv:
                with self._lock:
                    self._fail(MPV_MISSING)
                    payload = self._payload()
                self._emit(payload)
                return None
            name = f"ytslgui-music-{uuid.uuid4().hex[:8]}"
            try:
                cmd = self._build_cmd(mpv, name)
                self._proc = self._spawn(cmd)
            except OSError as e:
                if self._cookie_copy:
                    try:
                        os.remove(self._cookie_copy)
                    except OSError:
                        pass
                    self._cookie_copy = None
                with self._lock:
                    self._fail(f"Couldn't start mpv: {e}")
                    payload = self._payload()
                self._emit(payload)
                return None
            token = self._link_token = object()
            self._link = self._link_factory(rf"\\.\pipe\{name}", self.on_mpv_event, lambda: self._on_closed(token))
            return self._link

    def _mpv_path(self):
        if self._find_mpv:
            return self._find_mpv(self.settings)
        from core.playback.player import find_mpv
        return find_mpv(self.settings)

    def _build_cmd(self, mpv, name):
        # --no-config: your own mpv.conf / scripts (keep-open, resume, clip scripts...) stay out of the hidden player
        cmd = [mpv, "--no-config", "--idle=yes", "--no-video", "--force-window=no", "--no-terminal", f"--input-ipc-server={name}",
               "--ytdl=yes", "--ytdl-format=bestaudio/best", "--prefetch-playlist=yes", "--keep-open=no",
               "--resume-playback=no", "--save-position-on-quit=no", "--audio-display=no", f"--volume={self.volume}"]
        from core.playback.embed import media_controls_ok
        if media_controls_ok(mpv):
            cmd.append("--media-controls=yes")   # Windows' media card / media keys (mpv 0.38+; --no-config left it at the default)
        ytdlp = self.settings.get("ytdlp_path")
        if ytdlp and os.path.isfile(ytdlp):
            cmd.append(f"--script-opts-append=ytdl_hook-ytdl_path={ytdlp}")
        cookies = self.cookies_path()
        if cookies and os.path.isfile(cookies):
            tmp = self.tmp_dir
            if tmp is None:
                from core.desktop.settings import TMP_DIR
                tmp = TMP_DIR
            self._cookie_copy = os.path.join(tmp, f"mpv-cookies-music-{name[-8:]}.txt")
            shutil.copyfile(cookies, self._cookie_copy)
            cmd.append(f"--ytdl-raw-options-append=cookies={self._cookie_copy}")
        return cmd

    @staticmethod
    def _spawn_real(cmd):
        return subprocess.Popen(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, stdin=subprocess.DEVNULL,
                                creationflags=CREATE_NO_WINDOW)

    def _cleanup_proc(self):
        proc, self._proc = self._proc, None
        if proc is not None:
            _kill(proc)
        cc, self._cookie_copy = self._cookie_copy, None
        if cc:
            try:
                os.remove(cc)
            except OSError:
                pass

    def _shutdown_mpv(self):
        with self._link_lock:
            link, self._link = self._link, None
            self._link_token = None
        if link is not None:
            link.send("quit")
            link.close()
        with self._lock:
            self._cleanup_proc()


def _kill(proc):
    try:
        if isinstance(proc, subprocess.Popen):
            if proc.poll() is None:
                subprocess.run(["taskkill", "/PID", str(proc.pid), "/T", "/F"], stdout=subprocess.DEVNULL,
                               stderr=subprocess.DEVNULL, creationflags=CREATE_NO_WINDOW)
        else:
            proc.kill()
    except Exception:
        pass

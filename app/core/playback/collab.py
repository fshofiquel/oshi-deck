"""Multi-stream (called "collab" in the code): several streams, each in its own mpv (their
latency differs), optionally stuck together.

* The windows are arranged with a layout preset over the screen's work area.
* Glued (the default): dragging any of them moves the whole block, resizing one scales the block,
  minimizing / bringing one to the front does the same to the others.
* Not glued: after the first arrangement every window is on its own; sound controls still work.
* Sound per stream (mute / volume through each mpv's control pipe); optionally clicking a
  window gives it the sound and mutes the others.
* A window that closes leaves the collab; with one left the collab ends.
"""
import ctypes
import json
import math
import threading
import time
from ctypes import wintypes

from core.playback.chatdock import _dpi_aware_thread, _frame, _monitor, _window_rect, find_main_window, raise_above

_u = ctypes.windll.user32
SWP_NOSIZE, SWP_NOMOVE, SWP_NOZORDER, SWP_NOACTIVATE, SWP_ASYNC = 0x1, 0x2, 0x4, 0x10, 0x4000
SW_MINIMIZE, SW_RESTORE = 6, 9

LAYOUTS = {
    "side": "Side by side",
    "grid": "Grid",
    "main_stack": "Main + stack",
    "main_row": "Main + row",
    "free": "Free (place them yourself)",
}


def mpv_command(pipe, *command):
    """Send one JSON IPC command to an mpv control pipe."""
    try:
        with open(pipe, "r+b", buffering=0) as f:
            f.write(json.dumps({"command": list(command)}).encode() + b"\n")
        return True
    except OSError:
        return False


def _fit(w, h, ratio=16 / 9):
    """Largest 16:9 rectangle inside w x h."""
    if w / max(h, 1) > ratio:
        return int(h * ratio), int(h)
    return int(w), int(w / ratio)


def layout_rects(layout, n, work, main_index=0):
    """Frames (left, top, width, height) for n windows; index main_index gets the main slot."""
    wl, wt, wr, wb = work
    W, H = wr - wl, wb - wt
    rects = []
    if n <= 1:
        w, h = _fit(W, H)
        rects = [(0, 0, w, h)]
    elif layout in ("main_stack", "main_row") and n >= 2:
        k = n - 1
        if layout == "main_stack":
            # main on the left, the others stacked on the right; total width W, height <= H
            # partners are at most half the main stream's height, so the main one stays clearly bigger
            parts = max(k, 2)
            mw = min(W / (1 + 1 / parts), H * 16 / 9)
            mh = mw * 9 / 16
            sh = mh / parts
            sw = sh * 16 / 9
            rects = [(0, 0, int(mw), int(mh))] + [(int(mw), int(i * sh), int(sw), int(sh)) for i in range(k)]
        else:
            # main on top, the others in a row underneath
            parts = max(k, 2)
            mw = min(W, H / ((9 / 16) * (1 + 1 / parts)))
            mh = mw * 9 / 16
            sw = mw / parts
            sh = sw * 9 / 16
            rects = [(0, 0, int(mw), int(mh))] + [(int(i * sw), int(mh), int(sw), int(sh)) for i in range(k)]
        # main slot first in the list -> put it at main_index
        main = rects.pop(0)
        rects.insert(main_index, main)
    else:
        if layout == "grid" or n >= 4:
            cols = math.ceil(math.sqrt(n))
        else:
            cols = n                                  # side by side: one row
        rows = math.ceil(n / cols)
        cw, ch = _fit(W / cols, H / rows)
        rects = [((i % cols) * cw, (i // cols) * ch, cw, ch) for i in range(n)]
    # centre the block in the work area
    bw = max(x + w for x, y, w, h in rects)
    bh = max(y + h for x, y, w, h in rects)
    ox, oy = wl + (W - bw) // 2, wt + (H - bh) // 2
    return [(ox + x, oy + y, w, h) for x, y, w, h in rects]


def _place(hwnd, left, top, width, height):
    """Position a window by its visible frame (Windows 10/11 add invisible borders)."""
    f, r = _frame(hwnd), _window_rect(hwnd)
    l, t = f[0] - r[0], f[1] - r[1]
    rr, b = r[2] - f[2], r[3] - f[3]
    _u.SetWindowPos(wintypes.HWND(hwnd), None, int(left - l), int(top - t), int(width + l + rr), int(height + t + b),
                    SWP_NOZORDER | SWP_NOACTIVATE | SWP_ASYNC)


class CollabGroup:
    def __init__(self, app, group_id, session_ids, layout, main_sid, follow_click=False, glued=True):
        self.app = app
        self.id = group_id
        self.sids = list(session_ids)
        self.layout = layout if layout in LAYOUTS else "side"
        self.main_sid = main_sid             # gets the big slot in "Main + ..." layouts
        self.follow_click = bool(follow_click)   # clicking a window gives it the sound (and mutes the rest)
        self.glued = bool(glued)             # windows move / resize / minimize / raise together
        self.windows = {}             # sid -> hwnd
        self.stop = False
        self._relayout = True
        self._lock = threading.Lock()

    # ------------------------------------------------------------------ api
    def start(self):
        threading.Thread(target=self._run, name=f"collab-{self.id}", daemon=True).start()

    def sessions(self):
        return [s for s in (self.app.streams.sessions.get(sid) for sid in self.sids) if s is not None]

    def to_dict(self):
        return {"id": self.id, "sessions": self.sids, "layout": self.layout, "main": self.main_sid,
                "follow_click": self.follow_click, "glued": self.glued, "layouts": LAYOUTS}

    def add(self, sid):
        with self._lock:
            if sid not in self.sids:
                self.sids.append(sid)
            self._relayout = True

    def set_layout(self, layout):
        if layout in LAYOUTS:
            self.layout = layout
            self._relayout = True

    def set_mute(self, sid, mute):
        """Sound on/off for one stream; the others are left as they are."""
        sess = self.app.streams.sessions.get(sid)
        if sess is None or sid not in self.sids:
            return
        if mpv_command(sess.ipc_pipe, "set_property", "mute", bool(mute)):
            sess.muted = bool(mute)
            self.app.streams.changed(sess)

    def set_volume(self, sid, volume):
        sess = self.app.streams.sessions.get(sid)
        if sess is None or sid not in self.sids:
            return
        volume = max(0, min(130, int(volume)))
        if mpv_command(sess.ipc_pipe, "set_property", "volume", volume):
            sess.volume = volume
            self.app.streams.changed(sess)

    def set_audio(self, sid):
        """Only this stream has sound (used when the sound follows the clicked window)."""
        if sid not in self.sids:
            return
        for sess in self.sessions():
            self.set_mute(sess.id, sess.id != sid)

    def set_follow_click(self, on):
        self.follow_click = bool(on)
        self.app.emit("collab", self.to_dict())

    def set_glued(self, on):
        self.glued = bool(on)
        self._unglued_changed = True
        self.app.emit("collab", self.to_dict())

    def close_all(self):
        for sid in list(self.sids):
            self.app.streams.close(sid)

    def _scale_block(self, hwnds, base, h0, new_frame):
        """Window h0 was resized from base[h0] to new_frame: scale the whole layout by the same
        factor, anchored on h0, and re-place every window in its slot."""
        b0 = base[h0]
        ow, oh = b0[2] - b0[0], b0[3] - b0[1]
        nw, nh = new_frame[2] - new_frame[0], new_frame[3] - new_frame[1]
        if ow <= 0 or oh <= 0:
            return
        # whichever side changed more decides the scale (mpv keeps the aspect ratio anyway)
        s = nw / ow if abs(nw - ow) / ow >= abs(nh - oh) / oh else nh / oh
        s = max(0.25, min(4.0, s))
        bx0 = min(base[h][0] for h in hwnds if h in base)
        by0 = min(base[h][1] for h in hwnds if h in base)
        bx1 = max(base[h][2] for h in hwnds if h in base)
        by1 = max(base[h][3] for h in hwnds if h in base)
        x = new_frame[0] - (b0[0] - bx0) * s
        y = new_frame[1] - (b0[1] - by0) * s
        area = (int(x), int(y), int(x + (bx1 - bx0) * s), int(y + (by1 - by0) * s))
        placed = [sid for sid in self.sids if sid in self.windows]
        main_index = placed.index(self.main_sid) if self.main_sid in placed else 0
        for h, (rx, ry, rw, rh) in zip(hwnds, layout_rects(self.layout, len(hwnds), area, main_index)):
            _place(h, rx, ry, rw, rh)

    # ----------------------------------------------------------------- loop
    def _run(self):
        _dpi_aware_thread()          # real pixels, like the window frames DWM reports
        last = {}                    # hwnd -> frame we expect
        resize_base = None           # (resized hwnd, frames before the resize) while an edge is dragged
        last_fg = None
        deadline = time.time() + 120
        minimized = False
        while not self.stop:
            time.sleep(0.033)
            sessions = self.sessions()
            self.sids = [s.id for s in sessions]
            if len(self.windows) >= 2:
                self._had_two = True
            if not sessions or (len(sessions) == 1 and getattr(self, "_had_two", False)):
                break                # collab is over (one or no stream left)
            # find each player's window
            for sess in sessions:
                h = self.windows.get(sess.id)
                if h and not _u.IsWindow(wintypes.HWND(h)):
                    self.windows.pop(sess.id, None)
                    self._relayout = self.layout != "free"
                    h = None
                if not h:
                    pid = sess.player_pid() if hasattr(sess, "player_pid") else None
                    h = find_main_window(pid) if pid else None
                    if h:
                        self.windows[sess.id] = h
                        if _u.IsIconic(wintypes.HWND(h)):
                            _u.ShowWindow(wintypes.HWND(h), SW_RESTORE)
                        self._relayout = True
            for sid in list(self.windows):
                if sid not in self.sids:
                    self.windows.pop(sid, None)
            if self.main_sid not in self.sids and self.sids:
                self.main_sid = self.sids[0]
            hwnds = [self.windows[sid] for sid in self.sids if sid in self.windows]
            if not hwnds:
                if time.time() > deadline:
                    break
                continue
            try:
                # minimize / restore together
                iconic = [bool(_u.IsIconic(wintypes.HWND(h))) for h in hwnds]
                if getattr(self, "_unglued_changed", False):
                    self._unglued_changed = False
                    last = {h: _frame(h) for h in hwnds}   # gluing again: start from where they are now
                    resize_base, minimized = None, False
                if not self.glued:
                    minimized = False
                if self.glued and any(iconic) and not minimized:
                    minimized = True
                    for h, ic in zip(hwnds, iconic):
                        if not ic:
                            _u.ShowWindowAsync(wintypes.HWND(h), SW_MINIMIZE)
                    continue
                if minimized:
                    if all(iconic):
                        continue
                    minimized = False
                    for h, ic in zip(hwnds, iconic):
                        if ic:
                            _u.ShowWindowAsync(wintypes.HWND(h), SW_RESTORE)
                    last = {}
                    time.sleep(0.3)
                    continue
                # arrange with the preset (when the collab starts, a stream joins/leaves, or the preset changes)
                if self._relayout and len(hwnds) == len([s for s in sessions if s.state == "watching"]):
                    self._relayout = False
                    if self.layout != "free" or not last:
                        placed = [sid for sid in self.sids if sid in self.windows]
                        main_index = placed.index(self.main_sid) if self.main_sid in placed else 0
                        _, work = _monitor(hwnds[0])
                        for h, (x, y, w, hh) in zip(hwnds, layout_rects(self.layout if self.layout != "free" else "side",
                                                                        len(hwnds), work, main_index)):
                            _place(h, x, y, w, hh)
                        time.sleep(0.25)
                    last = {h: _frame(h) for h in hwnds}
                    continue
                fg = _u.GetForegroundWindow()
                if not self.glued:
                    # every window on its own; only the "sound follows the click" option applies
                    if fg in hwnds and fg != last_fg and self.follow_click:
                        self.set_audio(next(s for s, h in self.windows.items() if h == fg))
                    last_fg = fg
                    last = {h: _frame(h) for h in hwnds}
                    continue
                # stuck together: one was dragged -> move the others by the same amount
                frames = {h: _frame(h) for h in hwnds}
                moved = [h for h in hwnds if h in last and frames[h] != last[h]
                         and (frames[h][2] - frames[h][0], frames[h][3] - frames[h][1]) ==
                         (last[h][2] - last[h][0], last[h][3] - last[h][1])]
                if moved:
                    h0 = moved[0]
                    dx, dy = frames[h0][0] - last[h0][0], frames[h0][1] - last[h0][1]
                    for h in hwnds:
                        if h != h0 and h in last:
                            f = last[h]
                            _place(h, f[0] + dx, f[1] + dy, f[2] - f[0], f[3] - f[1])
                            frames[h] = (f[0] + dx, f[1] + dy, f[2] + dx, f[3] + dy)
                # one was resized: once the mouse is released, scale the whole block with it
                resized = [h for h in hwnds if h in last and h not in moved and
                           (frames[h][2] - frames[h][0], frames[h][3] - frames[h][1]) !=
                           (last[h][2] - last[h][0], last[h][3] - last[h][1])]
                if resized and self.layout != "free" and resize_base is None:
                    resize_base = (resized[0], dict(last))     # the block as it was before the resize
                if resize_base is not None:
                    if _u.GetAsyncKeyState(1) & 0x8000:
                        continue                               # still dragging the edge: wait
                    h0, base = resize_base
                    resize_base = None
                    if h0 in frames and h0 in base:
                        self._scale_block(hwnds, base, h0, frames[h0])
                        time.sleep(0.25)
                        frames = {h: _frame(h) for h in hwnds}
                last = frames
                # clicking a window brings the others to the front with it (and, if that option is
                # on, gives it the sound)
                if fg in hwnds and fg != last_fg:
                    sid = next(s for s, h in self.windows.items() if h == fg)
                    if self.follow_click:
                        self.set_audio(sid)
                    for h in hwnds:
                        if h != fg:
                            raise_above(h)
                last_fg = fg
            except Exception as e:
                if not getattr(self, "_logged", False):
                    self._logged = True
                    self.app.log("collab", "warning", f"collab: {e!r}")
        self.app.collabs.pop(self.id, None)
        for sess in self.sessions():
            sess.collab = None
            self.app.streams.changed(sess)
        self.app.emit("collab-ended", self.id)

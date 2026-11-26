"""YouTube lookups through the yt-dlp Python library.

Everything here runs with yt-dlp's defaults and no config files, so background
checks never mark anything as watched (your yt-dlp.conf has --mark-watched).
Only the actual playback in streaming.py uses your yt-dlp.exe + config + cookies.
"""
import os
import re
import shutil
import uuid


from core.desktop.settings import TMP_DIR

_BASE = {"quiet": True, "no_warnings": True, "skip_download": True, "noprogress": True,
         "ignore_no_formats_error": True, "socket_timeout": 20}


_CHANNEL_ID_RE = re.compile(r"(UC[0-9A-Za-z_-]{22})")
_VIDEO_ID_RE = re.compile(r"(?:v=|youtu\.be/|/live/|/shorts/|/embed/)([0-9A-Za-z_-]{11})")


class _Silent:
    # yt-dlp's logger interface: its messages are deliberately dropped (errors come back as exceptions)
    def debug(self, msg): pass
    def info(self, msg): pass
    def warning(self, msg): pass
    def error(self, msg): pass


def _ydl(**extra):
    import yt_dlp            # loaded on first use: ~22 MB and 0.4 s the app usually never needs
    opts = dict(_BASE, logger=_Silent())
    opts.update(extra)
    return yt_dlp.YoutubeDL(opts)


def _fix_url(u):
    if u and u.startswith("//"):
        return "https:" + u
    return u or ""


def _avatar(thumbs):
    """Pick the channel avatar out of a channel-tab thumbnail list."""
    best = ""
    for t in thumbs or []:
        if t.get("id") == "avatar_uncropped":
            best = t.get("url")
            break
    if not best:
        sq = [t for t in thumbs or [] if t.get("width") and t.get("width") == t.get("height")]
        if sq:
            best = sq[0].get("url")
    best = _fix_url(best)
    # yt3 avatar urls accept a size suffix
    if best and "=s" in best:
        best = re.sub(r"=s\d+.*$", "=s176-c-k-c0x00ffffff-no-rj", best)
    return best


def live_thumb(video_id, live=True):
    return f"https://i.ytimg.com/vi/{video_id}/{'mqdefault_live' if live else 'mqdefault'}.jpg"


def watch_url(video_id):
    return f"https://www.youtube.com/watch?v={video_id}"


def chat_url(video_id):
    return f"https://www.youtube.com/live_chat?is_popout=1&v={video_id}"


def channel_url(cid):
    return f"https://www.youtube.com/channel/{cid}"


def clean_channel_id(text):
    m = _CHANNEL_ID_RE.search(text or "")
    return m.group(1) if m else ""


def video_id_from(text):
    text = (text or "").strip()
    if re.fullmatch(r"[0-9A-Za-z_-]{11}", text):
        return text
    m = _VIDEO_ID_RE.search(text)
    return m.group(1) if m else ""



def video_details(video_id):
    """Full metadata of one video (no format processing, nothing downloaded)."""
    with _ydl() as y:
        i = y.extract_info(watch_url(video_id), download=False, process=False)
    return {
        "id": i.get("id") or video_id,
        "title": i.get("title") or "",
        "description": (i.get("description") or "")[:600],
        "live_status": i.get("live_status"),
        "viewers": i.get("concurrent_view_count"),
        "started_at": i.get("release_timestamp") if i.get("live_status") == "is_live" else None,
        "scheduled_at": i.get("release_timestamp") if i.get("live_status") == "is_upcoming" else None,
        "channel": i.get("channel") or i.get("uploader") or "",
        "channel_id": i.get("channel_id") or "",
        "handle": i.get("uploader_id") or "",
    }


def resolve_channel(text):
    """@handle / channel URL / UC id / video URL -> {id, name, handle, avatar}"""
    text = (text or "").strip()
    cid = clean_channel_id(text)
    vid = "" if cid else video_id_from(text)
    if vid:
        d = video_details(vid)
        cid = d["channel_id"]
    if cid:
        url = f"https://www.youtube.com/channel/{cid}"
    elif text.startswith("@"):
        url = f"https://www.youtube.com/{text}"
    elif text.startswith("http"):
        url = text
    else:
        url = f"https://www.youtube.com/@{text}"
    with _ydl(extract_flat=True, playlist_items="0") as y:
        r = y.extract_info(url, download=False)
    cid = r.get("channel_id") or clean_channel_id(r.get("id") or "") or cid
    if not cid:
        raise ValueError("Could not find that YouTube channel")
    return {"provider": "youtube", "id": cid, "name": r.get("channel") or r.get("uploader") or "",
            "handle": r.get("uploader_id") or "", "avatar": _avatar(r.get("thumbnails"))}



def subscriptions(cookies_path):
    """Channels your account is subscribed to (needs a logged-in cookies.txt)."""
    if not cookies_path or not os.path.isfile(cookies_path):
        raise ValueError("Set a cookies.txt file in Settings first")
    # yt-dlp rewrites the cookie file it is given, so hand it a throwaway copy
    tmp = os.path.join(TMP_DIR, f"cookies-{uuid.uuid4().hex}.txt")
    shutil.copyfile(cookies_path, tmp)
    try:
        errors = []
        for url in ("https://www.youtube.com/feed/channels", ":ytsubs"):
            try:
                with _ydl(extract_flat=True, cookiefile=tmp, playlist_items="1:2000") as y:
                    r = y.extract_info(url, download=False)
            except Exception as e:
                errors.append(str(e))
                continue
            found = {}
            for e in r.get("entries") or []:
                if not e:
                    continue
                cid = e.get("channel_id") or clean_channel_id(e.get("id") or "") or clean_channel_id(e.get("url") or "")
                if not cid or cid in found:
                    continue
                thumbs = e.get("thumbnails") or []
                found[cid] = {"provider": "youtube", "id": cid,
                              "name": e.get("channel") or e.get("uploader") or e.get("title") or "",
                              "handle": e.get("uploader_id") or "",
                              "avatar": _fix_url(thumbs[-1]["url"]) if (thumbs and url != ":ytsubs") else ""}
            if found:
                return list(found.values())
        msg = " / ".join(errors) or "No subscriptions found"
        if "Login details are needed" in msg or "Failed to resolve" in msg:
            msg = ("YouTube says these cookies are not logged in. Export a fresh cookies.txt "
                   "from your browser while signed in to YouTube, then try again.")
        raise ValueError(msg)
    finally:
        try:
            os.remove(tmp)
        except OSError:
            pass

"""Streaming platforms besides YouTube and Twitch (from Holodex placeholders: a talent streaming on
TwitCasting, niconico, X Spaces...) - which one a link is, and how it gets played.

* Streamlink has a plugin: played like Twitch (Streamlink -> mpv).
* No Streamlink plugin, but yt-dlp can resolve it (niconico live, X Spaces): yt-dlp gets the HLS
  URL, Streamlink plays it as generic HLS (same handover as YouTube). X needs the X sign-in.
Checked against Streamlink 8.6.3 / yt-dlp 2026.08.19.
"""
import re

PLATFORMS = {
    # id: (name, url pattern, how it's played)
    "twitch": ("Twitch", r"(?:^|\.)twitch\.tv/", "streamlink"),
    "youtube": ("YouTube", r"(?:^|\.)(?:youtube\.com|youtu\.be)/", "streamlink"),
    "twitcasting": ("TwitCasting", r"(?:^|\.)twitcasting\.tv/", "streamlink"),
    "bilibili": ("bilibili", r"(?:^|\.)bilibili\.com/", "streamlink"),
    "kick": ("Kick", r"(?:^|\.)kick\.com/", "streamlink"),
    "soop": ("SOOP", r"(?:^|\.)(?:sooplive\.(?:co\.kr|com)|afreecatv\.com)/", "streamlink"),
    "openrec": ("OPENREC", r"(?:^|\.)openrec\.tv/", "streamlink"),
    "showroom": ("SHOWROOM", r"(?:^|\.)showroom-live\.com/", "streamlink"),
    "niconico": ("niconico", r"(?:^|\.)(?:nicovideo\.jp|nico\.ms)/", "ytdlp"),
    "x": ("X Spaces", r"(?:^|\.)(?:x|twitter)\.com/i/spaces/", "ytdlp"),
}


def from_url(url):
    """Platform id for a link, or None."""
    host_path = re.sub(r"^https?://(?:www\.|m\.)?", "", url or "", flags=re.I)
    for pid, (_, pat, _) in PLATFORMS.items():
        if re.search(pat, host_path, re.I):
            return pid
    return None


def name(pid):
    return PLATFORMS.get(pid, (pid or "?",))[0]


def via_ytdlp(pid):
    return PLATFORMS.get(pid, ("", "", ""))[2] == "ytdlp"

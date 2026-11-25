# Streamlink YouTube GUI

A Streamlink Twitch GUI-style desktop app for YouTube (plus monitoring of Twitch channels).

**Start it:** double-click `Streamlink YouTube GUI.exe` (keep the `_internal` folder next to it).

- **Browse** - YouTube's live streams and top live games.
- **YouTube** - your Home, Subscriptions and History (sign in via the user icon, top right).
- **Followed** - live/upcoming streams of your followed YouTube + Twitch channels, with desktop notifications.
- Live streams play through Streamlink (members-only works via the yt-dlp handover); videos/VODs play in mpv and resume where you left off.

Your settings, followed channels, watch progress and YouTube session are stored in `data\`.

## Rebuilding the exe after code changes

    pip install -r requirements.txt pyinstaller
    python build.py

During development you can also run `python app\main.py`.

## Code layout

    app/main.py          the App (wires everything together) and startup
    app/appinfo.py       version, file locations
    app/api/             what the UI can call, one file per feature (streams, channels, calendar...)
    app/core/sources/    where information comes from: YouTube, Twitch, Holodex, VTuber wiki, official sites
    app/core/monitoring/ what's live / upcoming / past and what it is (monitor, history, flags, languages)
    app/core/playback/   playing streams: Streamlink / mpv sessions, multi-stream windows, docked chat
    app/core/desktop/    the app itself: settings + data folder, Windows integration, tool updates
    app/core/common/     shared building blocks: JSON files (store.py), background lookup jobs (job.py)
    app/ui/              the interface (HTML / CSS / JS)
    tests/               python tests/test_*.py (no network, scratch folders only)

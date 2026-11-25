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

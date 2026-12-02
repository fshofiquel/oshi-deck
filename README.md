# Oshi Deck

**A Windows desktop hub for following VTubers** - who's live, what's coming up, their posts, schedules, songs and
company pages in one app, with streams playing in mpv (inside the app or in their own window).

![Home](docs/screenshots/home.png)

| | |
|---|---|
| ![Live](docs/screenshots/live.png) **Live** - streams of the channels you follow, with filters | ![Talent page](docs/screenshots/talent-page.png) **Talent page** - streams, videos, posts, clips & songs |
| ![Company page](docs/screenshots/company-page.png) **Company page** - every talent, with Follow buttons | ![Group page](docs/screenshots/group-page.png) **Group page** - a unit's talents, live streams and wiki summary |
| ![Talents](docs/screenshots/talents.png) **Talents** - search, filters, oshi tiers | ![Posts](docs/screenshots/posts.png) **Posts** - YouTube community posts |
| ![Calendar](docs/screenshots/calendar.png) **Calendar** - schedules, birthdays, .ics export | ![Music](docs/screenshots/music.png) **Music** - your talents' karaoke songs |

<sub>Screenshots show company / group logos the author added locally - they aren't part of the repository (see Logos below).</sub>

## Features

- **Home** - a daily briefing: who of your oshi is live or streaming soon, karaoke streams, official news, new
  posts and uploads since your last visit.
- **Live, Upcoming and Big events** - live and scheduled streams of the channels you follow (YouTube + Twitch, plus
  TwitCasting, niconico, Kick, X Spaces... through Holodex), with collab detection, topics, languages and filters.
- **Notifications** - one per talent when they go live (even on several platforms at once), reminders for streams
  you marked.
- **Talent pages** - streams, videos, posts, clips & songs and a profile for each talent; several channels of one
  talent (YouTube, Twitch, sub channels) are linked into one.
- **Company / branch / group pages** - e.g. hololive production > hololive > Myth: every talent (followed or not,
  with a Follow button), who's live, official links and a summary from the VTuber wiki. Kept up to date with
  hololive's September 2026 structure.
- **Talents list** with search (name, @handle, company, group), oshi tiers and graduation tracking.
- **Posts** - YouTube community posts of your channels (and, optional and off by default, tweets through your own
  signed-in X session).
- **Calendar** with export to `.ics` (Google / Outlook / Apple calendars).
- **Playback** - live streams through Streamlink (members-only streams via a yt-dlp handover), videos in mpv with
  resume; an in-app player with a YouTube-style overlay (an mpv Lua script: chapters, previews, quality, speed,
  theater / mini / fullscreen, YouTube keyboard shortcuts); multi-stream windows for collabs; chat with LiveTL /
  HyperChat.
- **Music** - the songs your talents sang in karaoke streams (Holodex setlists), played audio-only in the background.
- **Backups** - local and Google Drive, with your API keys encrypted by a backup password; staged restore.
- **First-run setup wizard**, a health panel for every background job, and a log.

## How it works

- **UI** - plain HTML / CSS / JavaScript in a WebView2 window ([pywebview](https://pywebview.flowrl.com/)). The UI
  talks to Python only through `api().<call>()` and pushed events.
- **Backend** - Python: a monitor that checks the followed channels (YouTube RSS + Data API, Twitch, Holodex),
  background jobs for the other sources (each paced, with back-off on rate limits and a watchdog), JSON files in
  `data/` written atomically.
- **Playback** - Streamlink and mpv as separate programs; mpv is embedded in the window (`--wid`) for the in-app
  player and controlled over its IPC pipe.

Data comes from official APIs and pages: the YouTube Data API and YouTube's public feeds, Twitch, the
[Holodex](https://holodex.net) API, the Virtual YouTuber Fandom wiki and the Hololive Fan Wiki.

## Requirements

- Windows 10 / 11 with the [WebView2 Runtime](https://developer.microsoft.com/microsoft-edge/webview2/)
  (preinstalled on current Windows)
- Python 3.12
- [Streamlink](https://streamlink.github.io/), [mpv](https://mpv.io/), [yt-dlp](https://github.com/yt-dlp/yt-dlp)
  (+ [deno](https://deno.com/), which yt-dlp uses for YouTube) - the setup wizard and Settings > Streaming point the
  app at them
- Optional: a [YouTube Data API](https://developers.google.com/youtube/v3) key (faster, cheaper live checks), a
  [Holodex API key](https://docs.holodex.net/) (tags, collabs, company pages, songs), a Google OAuth client (Drive
  backups, likes / comments)

## Getting started

```bash
git clone https://github.com/fshofiquel/oshi-deck.git
cd oshi-deck
pip install -r requirements.txt
python tools/fetch_extensions.py      # downloads uBlock Origin Lite + LiveTL (see app/extpatch/README.md)
python app/main.py
```

The first start opens a setup wizard. Your settings, followed channels and caches live in `data/` (next to the
app, not in the repository).

### Building the exe

```bash
pip install pyinstaller
python build.py                       # -> "Oshi Deck.exe" + _internal/ in the project folder
```

`build.py` fetches the browser extensions if they're missing.

### Logos

Company, group and platform logos are trademarks and are **not** in this repository - the app shows names and
icons instead. To show logos, add the image files listed in `app/ui/img/*/README.md` (with their sources).

## Tests

```bash
python tests/test_orgdir.py           # any tests/test_*.py runs on its own and ends with "ALL OK"
python tests/test_ui_render.py        # draws every page with test data (needs deno)
```

43 test files: unit tests for the sources, monitor, playback and data safety (temporary folders and fake network
responses - never your real data), a headless render harness that draws every UI page and state with fixture data,
and headless mpv tests for the player overlay (`OSHI_MPV` / `OSHI_FFMPEG`, or mpv and ffmpeg on `PATH`).

## Project layout

```
app/main.py          the App (wires everything together) and startup
app/api/             what the UI can call, one file per feature
app/core/sources/    where information comes from: YouTube, Twitch, Holodex, wikis, official sites
app/core/monitoring/ what's live / upcoming / past and what it is (monitor, history, flags, languages)
app/core/playback/   playing streams: Streamlink / mpv sessions, the embedded player, multi-stream, chat
app/core/desktop/    settings + data folder, backups, Windows integration, tool updates
app/core/common/     shared building blocks: JSON store, background jobs, watchdog
app/ui/              the interface: index.html, js/ (one file per page / feature), css/
app/mpv/oshi-osc/    the in-app player overlay (mpv Lua script)
app/extpatch/        this project's additions to the downloaded browser extensions
tests/               tests (tests/ui: the render harness and its fixtures)
tools/               fetch_extensions.py
docs/                plans and design mock-ups (docs/README.md)
```

## How it was made

Oshi Deck was built through **AI-assisted development** with [Claude Code](https://claude.com/claude-code): I
directed the project - features, priorities, design choices, testing in daily use and bug reports - and the AI
wrote the code. It was run like a software project: a written plan per feature (`docs/`), full-screen mock-ups to
choose from before visual changes, separate review passes on every change, automated tests, and a version number +
changelog entry for every build (`app/ui/CHANGELOG.md`, 100+ versions).

## Disclaimer

Oshi Deck is an unofficial fan project. It is not affiliated with or endorsed by YouTube, Twitch, X, Holodex, COVER
Corp. (hololive production), ANYCOLOR (NIJISANJI) or any other company or talent. The optional tweet feed reads X
through your own signed-in session, which X's terms may not allow - it is off by default; use it at your own risk.

## Licence

[MIT](LICENSE) © 2026 Fazlur Shofiquel. Third-party components keep their own licences - see
[THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md).

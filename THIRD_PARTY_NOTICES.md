# Third-party notices

Oshi Deck's own code is MIT-licensed (see `LICENSE`). It builds on the projects below, which keep their own licences.

## Included in this repository

| Component | Where | Licence |
|---|---|---|
| Font Awesome 4.7.0 | `app/ui/vendor/font-awesome` | Font: SIL OFL 1.1 · CSS: MIT (`LICENSE.txt` there) |
| Roboto (via Fontsource) | `app/ui/vendor/roboto` | SIL OFL 1.1 (`LICENSE.txt` there) |

## Downloaded when you build (not in this repository)

`tools/fetch_extensions.py` downloads these official releases into `app/extensions` and applies this project's small
additions from `app/extpatch` (see its README). A build of the app (`build.py`) bundles them.

| Component | Licence | Source |
|---|---|---|
| uBlock Origin Lite | GPL-3.0 | https://github.com/uBlockOrigin/uBOL-home |
| LiveTL (incl. HyperChat) | AGPL-3.0 | https://github.com/LiveTL/LiveTL |

## Python packages (installed with `pip install -r requirements.txt`)

| Package | Licence |
|---|---|
| pywebview (+ pythonnet) | BSD-3-Clause (pythonnet: MIT) |
| yt-dlp | Unlicense |
| requests | Apache-2.0 |
| pystray | LGPL-3.0 |
| Pillow | MIT-CMU (HPND) |
| winotify | MIT |
| gallery-dl | GPL-2.0 |
| pycryptodomex | BSD-2-Clause / public domain |
| PyInstaller (build only) | GPL-2.0 with a bootloader exception |

**Distributing a built exe:** it bundles the GPL / AGPL / LGPL components above (gallery-dl, pystray, uBlock Origin Lite,
LiveTL), so anyone who passes the built app on must follow those licences (e.g. offer their source). The source code
in this repository itself is MIT.

## External programs the app runs (installed separately, not bundled)

Streamlink (BSD-2-Clause), mpv (GPL-2.0+ / LGPL-2.1+), yt-dlp, deno (MIT), ffmpeg (LGPL / GPL) - each under its own licence.

## Test data

- `tests/fixtures/wiki_*.txt` - wikitext of two talent pages from the Virtual YouTuber Fandom wiki
  (https://virtualyoutuber.fandom.com), CC BY-SA 3.0.
- `tests/fixtures/hololive_*.html`, `holostars_*.html` - page extracts from the Hololive Fan Wiki
  (https://hololive.wiki), CC BY-SA 4.0.
- `tests/holodex_titles.json` - stream titles with the topics Holodex's editors gave them, from the Holodex API
  (https://holodex.net), used to test topic / karaoke detection.

## Services and trademarks

Data comes from official APIs and pages: the YouTube Data API, YouTube's public feeds, Twitch, Holodex
(https://holodex.net - API key required, attribution requested), the Virtual YouTuber Fandom wiki and the Hololive
Fan Wiki (CC BY-SA text, linked as the source). YouTube, Twitch, X, hololive, NIJISANJI and all other company, group
and platform names are trademarks of their owners. Oshi Deck is an unofficial fan project and is not affiliated with
or endorsed by any of them; their logos are not included (see `app/ui/img/*/README.md`).

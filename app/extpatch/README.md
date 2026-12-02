# Browser extension patches

The app loads two browser extensions into its WebView2 window. They are **not stored in this repository**:
`tools/fetch_extensions.py` downloads the official releases (pinned versions below) into `app/extensions/`,
and `build.py` runs it automatically when they are missing.

| Extension | Version | Source | Licence |
|---|---|---|---|
| uBlock Origin Lite (Edge build) | 2026.1116.1650 | https://github.com/uBlockOrigin/uBOL-home | GPL-3.0 |
| LiveTL (includes HyperChat) | 10.0.2 | https://github.com/LiveTL/LiveTL | AGPL-3.0 |

This folder holds only what this project adds to them:

- `keys.json` - a fixed manifest `"key"` per extension, so the extension id stays the same whichever folder it is
  loaded from (source `app/extensions` or the built exe's `_internal/extensions`). Without it the id depends on the
  folder path, and switching folders loses LiveTL's settings.
- `ytsl-open.js` + `livetl-content-script.json` - WebView2 has no `chrome.windows.create`, which LiveTL uses for
  "Open LiveTL" / "TL Popout". The patch (applied in `core/desktop/components.py`, `_patch_livetl`) makes LiveTL's
  background send the popup URL back to the chat page, where `ytsl-open.js` opens it with `window.open`; the app
  turns that into an app window.

The in-app updater (Settings > Updates) uses the same patch when it installs a newer release into `data/extensions`.

"""App-wide constants: version, file locations, sign-in URL (used by main.py and api/)."""
import os

from core.desktop.components import extension_dir
from core.desktop.settings import APP_DIR, DATA_DIR

VERSION = "2.10.1"            # what changed: ui/CHANGELOG.md (Settings > About)
UI_INDEX = os.path.join(APP_DIR, "ui", "index.html")
LIVESTREAM_MONITOR_FILE = ""     # Livestream Monitor's livestreams.json: picked in Settings > Channels > Import
ACCOUNT_COOKIES = os.path.join(DATA_DIR, "youtube-cookies.txt")
X_COOKIES = os.path.join(DATA_DIR, "x-cookies.txt")          # X sign-in, for X Spaces via yt-dlp
WEBVIEW_DIR = os.path.join(DATA_DIR, "webview")
# extensions: an updated copy in data/extensions (Settings > Updates) wins over the bundled one
LIVETL_DIR = extension_dir("LiveTL")
UBOL_DIR = extension_dir("uBOLite")
SIGNIN_URL = ("https://accounts.google.com/ServiceLogin?service=youtube&uilel=3&passive=true"
              "&continue=https%3A%2F%2Fwww.youtube.com%2Fsignin%3Faction_handle_signin%3Dtrue"
              "%26app%3Ddesktop%26hl%3Den%26next%3D%252F&hl=en")

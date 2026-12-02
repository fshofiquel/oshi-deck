"""The functions the UI calls (window.pywebview.api.<name>), one file per feature.
pywebview finds them with dir(), so the methods of all the parts below are exposed.
Everything callable from the UI as `pywebview.api.<name>(...)`.
"""
import os

from appinfo import ACCOUNT_COOKIES, LIVESTREAM_MONITOR_FILE, VERSION, X_COOKIES
from core.playback.player import find_mpv
from core.playback.streaming import QUALITIES

from api.pages import PagesApi
from api.channels import ChannelsApi
from api.streams import StreamsApi
from api.collab import CollabApi
from api.window import WindowApi
from api.settings import SettingsApi
from api.updates import UpdatesApi
from api.vtuber import VTuberApi
from api.music import MusicApi
from api.video import VideoApi
from api.video_yt import YouTubeApi


def _logo_files():
    """Which optional logo images are present in ui/img (company, group, platform logos are not in the repository -
    they are trademarks; see ui/img/*/README.md). The UI shows text / icons for the missing ones."""
    from core.desktop.settings import APP_DIR
    out = {}
    for kind in ("orgs", "groups", "platforms"):
        try:
            out[kind] = sorted(n for n in os.listdir(os.path.join(APP_DIR, "ui", "img", kind)) if not n.lower().endswith(".md"))
        except OSError:
            out[kind] = []
    return out


class Api(PagesApi, ChannelsApi, StreamsApi, CollabApi, WindowApi, SettingsApi, UpdatesApi, VTuberApi, MusicApi, VideoApi, YouTubeApi):
    def __init__(self, app):
        self._app = app


    # ---- bootstrap
    def init(self):
        a = self._app
        a.ready = True
        for s in a.pending_launch:
            a.launch_stream(s)
        a.pending_launch.clear()
        return {
            "version": VERSION,
            "settings": a.settings.data,
            "fresh_install": a.settings.needs_wizard(len(a.follows.all())),
            "follows": a.follows.all(),
            "monitor": a.ui_state(),
            "sessions": a.streams.all(),
            "qualities": QUALITIES,
            "log": list(a.logbuf)[-500:],
            "lsm_file": LIVESTREAM_MONITOR_FILE if os.path.isfile(LIVESTREAM_MONITOR_FILE) else "",
            "account": a.account,
            # signed in = a cookies file is in use: the app's own sign-in OR a cookies.txt you set (Settings > Accounts)
            "signed_in": bool(a.cookies_path()) and os.path.isfile(a.cookies_path()),
            "cookies_via": "" if not (a.cookies_path() and os.path.isfile(a.cookies_path()))
                           else ("app" if a.cookies_path() == ACCOUNT_COOKIES else "cookies"),
            "x_signed_in": os.path.isfile(X_COOKIES),
            "updates": a.updates.summary(),
            "progress": a.progress.percentages(),
            "mpv": find_mpv(a.settings),
            "tags": a.holodex.tags(),
            "holodex": a.holodex.activity(),
            "wiki": a.vtwiki.info(),
            "logo_files": _logo_files(),
        }

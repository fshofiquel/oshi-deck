"""Download the browser extensions the app loads (uBlock Origin Lite, LiveTL) into app/extensions.

They are not stored in the repository: this fetches the official releases at the pinned versions
(core/desktop/components.py PINNED) and applies this project's additions from app/extpatch
(fixed extension ids, LiveTL's WebView2 popup patch). build.py runs it when app/extensions is missing.

Usage:  python tools/fetch_extensions.py [--dest DIR] [--force]
"""
import argparse
import os
import shutil
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "app"))

from core.desktop import components  # noqa: E402

DEFAULT_DEST = os.path.join(ROOT, "app", "extensions")


def have(dest, name):
    return os.path.isfile(os.path.join(dest, name, "manifest.json"))


def fetch(dest=DEFAULT_DEST, force=False, log=print):
    """Fetch whatever is missing (or everything with force). -> list of the names fetched."""
    os.makedirs(dest, exist_ok=True)
    done = []
    for name, prepare in (("uBOLite", components.prepare_ubol), ("LiveTL", components.prepare_livetl)):
        if have(dest, name) and not force:
            continue
        tag = components.PINNED[name]
        log(f"Downloading {name} {tag}...")
        new = prepare(tag)
        target = os.path.join(dest, name)
        if os.path.isdir(target):
            shutil.rmtree(target)
        shutil.move(new, target)
        done.append(name)
    return done


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--dest", default=DEFAULT_DEST, help="folder to put the extensions in (default: app/extensions)")
    ap.add_argument("--force", action="store_true", help="download again even if they are there")
    a = ap.parse_args()
    got = fetch(a.dest, a.force)
    print("Fetched: " + ", ".join(got) if got else "Extensions already present.")


if __name__ == "__main__":
    main()

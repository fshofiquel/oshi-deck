"""Page render tests: every page of the UI drawn with hand-written data (tests/ui/fixtures.js) in deno with a
tiny stand-in for the browser (tests/ui/render_harness.js). A page that throws on real-shaped data - the
kind of bug that once froze the stream list - fails here instead of in the app.

Run:  python tests/test_ui_render.py      (needs deno; ~5-10 s; no real data files, no network)
"""
import json
import os
import shutil
import subprocess
import sys
import tempfile

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, os.path.join(ROOT, "app"))

deno = shutil.which("deno")
if not deno:
    print("SKIPPED: deno not found")
    sys.exit(0)

from core.desktop import settings as app_settings  # noqa: E402

tmp = tempfile.mkdtemp(prefix="ui-render-", dir=os.path.join(ROOT, "data", "tmp"))
try:
    defaults = os.path.join(tmp, "defaults.json")
    with open(defaults, "w", encoding="utf-8") as f:
        json.dump(app_settings._defaults(), f)
    env = dict(os.environ, DENO_DIR=os.path.join(tmp, "deno"), NO_COLOR="1")   # deno's cache on F:, removed after
    try:
        r = subprocess.run([deno, "run", "--allow-read", os.path.join(HERE, "ui", "render_harness.js"),
                            os.path.join(ROOT, "app", "ui"), defaults],
                           capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=90, env=env)
    except subprocess.TimeoutExpired:
        print("FAIL the render test hung (over 90 s) - something loops while drawing")
        sys.exit(1)
    print(r.stdout.rstrip())
    if r.stderr.strip():
        print(r.stderr.strip()[-2000:])
    sys.exit(r.returncode)
finally:
    shutil.rmtree(tmp, ignore_errors=True)

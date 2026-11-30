"""Checks the first-run setup wizard's fresh-install flag (core/desktop/settings.py): a fresh install is "no
settings.json when the app starts" and "no follows"; the wizard stays away once it was finished / closed.

Run:  python tests/test_wizard.py      (no network; everything happens in a scratch folder - the settings
file path is pointed there before Settings() is made; the real data folder is never touched)
"""
import os
import shutil
import sys
import tempfile

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "app"))
from core.desktop import settings  # noqa: E402

ok = True


def check(cond, msg):
    global ok
    print(("ok   " if cond else "FAIL ") + msg)
    ok &= bool(cond)


scratch = tempfile.mkdtemp(prefix="wizard-test-")
REAL = os.path.abspath(settings.SETTINGS_FILE)
settings.SETTINGS_FILE = os.path.join(scratch, "settings.json")
assert os.path.abspath(settings.SETTINGS_FILE) != REAL
try:
    first = settings.Settings()                       # no settings.json yet
    check(first.fresh, "no settings.json -> fresh install")
    check(os.path.isfile(settings.SETTINGS_FILE), "the settings file is created by that first start")
    check(first.get("wizard_done") is False, "wizard_done starts false")
    check(first.needs_wizard(0), "fresh and no follows -> the wizard opens")
    check(not first.needs_wizard(3), "fresh but with follows -> no wizard")
    first.update({"wizard_done": True})
    check(not first.needs_wizard(0), "wizard_done stops it from opening again")

    second = settings.Settings()                      # the next start: the file exists
    check(not second.fresh, "settings.json exists -> not fresh")
    check(not second.needs_wizard(0), "finished once: no wizard on the next start")
    second.update({"wizard_done": False})
    check(settings.Settings().needs_wizard(0), "quit halfway (not finished, still no follows): opens again")
    check(not settings.Settings().needs_wizard(5), "an existing setup with follows never gets it")
    third = settings.Settings()
    third.update({"wizard_started": True})
    check(settings.Settings().needs_wizard(5), "opened by itself, follows imported, quit halfway: opens again")
    third.update({"wizard_done": True})
    check(not settings.Settings().needs_wizard(5), "...until it is finished")
finally:
    shutil.rmtree(scratch, ignore_errors=True)

print("ALL OK" if ok else "SOME FAILED")
sys.exit(0 if ok else 1)

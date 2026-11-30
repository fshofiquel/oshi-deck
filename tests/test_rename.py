"""Checks the 2.0 rename to Oshi Deck: autostart (Run key), both link protocols, notification links with either
prefix, moving shortcuts over to the new exe, both backup name prefixes, the Google Drive folder lookup, the
one-time migration and the new icon.

Run:  python tests/test_rename.py      (no registry, no real shortcuts, no data/ files: fakes and temp folders only)
"""
import json
import os
import shutil
import sys
import tempfile
import time

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "app"))
from core.desktop import system  # noqa: E402

ok = True


def check(cond, msg):
    global ok
    print(("ok   " if cond else "FAIL ") + msg)
    ok &= bool(cond)


# ------------------------------------------------------- the fakes (set before anything runs)
class FakeRunKey:
    def __init__(self):
        self.values = {}

    def get(self, name):
        return self.values.get(name)

    def set(self, name, value):
        self.values[name] = value

    def delete(self, name):
        return self.values.pop(name, None) is not None


protocols = {}
fail_protocol = set()


def fake_write_protocol(name, cmd):
    if name in fail_protocol:
        raise OSError("access denied")
    protocols[name] = cmd


class FakeShortcuts:
    """A fake .lnk holds its target path as plain text; a name with "fail" can't be written."""

    def __init__(self):
        self.retargeted = []

    def targets(self, paths, hint=None):
        out = {}
        for p in paths:
            with open(p, encoding="utf-8") as f:
                out[p] = f.read()
        return out

    def retarget(self, path, target, workdir):
        if "fail" in os.path.basename(path):
            raise OSError("the file is locked")
        self.retargeted.append((path, target, workdir))
        with open(path, "w", encoding="utf-8") as f:
            f.write(target)


real = (system.run_key, system._write_protocol, system.shortcut_io, system.shortcut_folders,
        system.ICON_PNG, system.ICON_ICO)
system.run_key = FakeRunKey()
system._write_protocol = fake_write_protocol
system.shortcut_io = FakeShortcuts()
system.shortcut_folders = lambda: []          # never the real folders, even by mistake
scratch = tempfile.mkdtemp(prefix="rename-test-")


def write(path, text):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        f.write(text)


def read(path):
    with open(path, encoding="utf-8") as f:
        return f.read()


try:
    app_dir = os.path.join(scratch, "App Folder")
    os.makedirs(app_dir)
    new_exe = os.path.join(app_dir, "Oshi Deck.exe")
    old_exe = os.path.join(app_dir, "Streamlink YouTube GUI.exe")
    rk = system.run_key
    quiet = lambda msg: None  # noqa: E731

    # --- autostart (Run key)
    rk.values = {"StreamlinkYouTubeGUI": '"x" --minimized'}
    lines = system.migrate_rename(app_dir, False, quiet, exe=new_exe, folders=[])
    check(rk.values == {"OshiDeck": f'"{new_exe}" --minimized'}, "old entry there -> moved to OshiDeck (whatever the setting)")
    check(any("moved from" in ln for ln in lines) and lines.ok, "the move is logged, all ok")
    rk.values = {}
    system.migrate_rename(app_dir, True, quiet, exe=new_exe, folders=[])
    check(rk.values == {}, "no old entry (e.g. off in Task Manager) -> nothing added")
    rk.values = {"StreamlinkYouTubeGUI": "old"}
    system.migrate_rename("", True, quiet, exe=None)          # a source run: autostart only
    check("StreamlinkYouTubeGUI" not in rk.values and "main.py" in rk.values.get("OshiDeck", ""), "source run: old moved, new = python main.py")
    check(system.set_autostart(True) and rk.values.get("OshiDeck") == system._start_command(), "set_autostart(True) writes OshiDeck")
    rk.values["StreamlinkYouTubeGUI"] = "old"
    check(system.set_autostart(False) and rk.values == {}, "set_autostart(False) removes both names")
    check(system.autostart_command() is None, "autostart_command reads the new name")

    class BrokenRunKey(FakeRunKey):
        def get(self, name):
            raise OSError("registry says no")
    system.run_key = BrokenRunKey()
    lines = system.migrate_rename(app_dir, True, quiet, exe=new_exe, folders=[])
    check(any("Autostart couldn't" in ln for ln in lines) and any("Links registered" in ln for ln in lines),
          "a Run-key failure is logged and the rest continues")
    check(not lines.ok, "...and the result says not ok (build.py keeps the old exe)")
    system.run_key = rk

    # --- link protocols
    protocols.clear()
    done = system.register_protocol(new_exe)
    check(done == ["oshideck", "ytslgui"], "both protocols registered")
    check(protocols == {"oshideck": f'"{new_exe}" "%1"', "ytslgui": f'"{new_exe}" "%1"'}, "both point to the new exe")
    protocols.clear()
    fail_protocol.add("oshideck")
    check(system.register_protocol(new_exe) == ["ytslgui"] and "ytslgui" in protocols, "one failing, the other still registered")
    fail_protocol.clear()
    check(system.PROTOCOL == "oshideck" and system.APP_ID == "Oshi Deck", "new notifications use oshideck:// and the new app id")

    # --- notification links with either prefix
    from shell.window import WindowMixin

    class Win(WindowMixin):
        def __init__(self):
            self.clicks, self.shown, self.emitted = [], 0, []

        def on_notification_click(self, key):
            self.clicks.append(key)

        def show_window(self):
            self.shown += 1

        def emit(self, *a):
            self.emitted.append(a)

    w = Win()
    w.handle_command("ytslgui://launch/youtube%3Aabc")
    w.handle_command("oshideck://launch/twitch%3Axyz/")
    check(w.clicks == ["youtube:abc", "twitch:xyz"], "launch links: old and new prefix")
    w.handle_command("ytslgui://open/calendar")
    w.handle_command("oshideck://open/talent/youtube%3AUC1")
    check(w.emitted == [("goto", "calendar"), ("goto-talent", "youtube:UC1")], "open links: old and new prefix")
    w.handle_command("ytslgui://show")
    check(w.shown == 3 and len(w.clicks) == 2, "anything else just shows the window")

    # --- shortcuts
    desk = os.path.join(scratch, "Desktop")
    start = os.path.join(scratch, "Start Menu", "Programs")
    pins = os.path.join(scratch, "TaskBar")
    other = os.path.join(scratch, "Somewhere else")
    write(os.path.join(desk, "Streamlink YouTube GUI.lnk"), old_exe.upper())        # case differs: still a match
    write(os.path.join(desk, "other app.lnk"), os.path.join(app_dir, "streamlink.exe"))
    write(os.path.join(desk, "elsewhere copy.lnk"), os.path.join(scratch, "copy", "Streamlink YouTube GUI.exe"))
    write(os.path.join(desk, "notes.txt"), old_exe)
    write(os.path.join(start, "Games", "My stream app.lnk"), app_dir + "\\.\\Streamlink YouTube GUI.exe")
    write(os.path.join(start, "Games", "fail me.lnk"), old_exe)
    write(os.path.join(start, "Games", "zz after.lnk"), old_exe)
    write(os.path.join(pins, "Streamlink YouTube GUI.lnk"), old_exe)
    write(os.path.join(other, "Streamlink YouTube GUI.lnk"), old_exe)
    folders = [(desk, False, False), (start, True, False), (pins, False, True)]
    found = system.old_exe_shortcuts(app_dir, folders, system.shortcut_io)
    check(sorted(os.path.basename(p) for p, _ in found) == ["My stream app.lnk", "Streamlink YouTube GUI.lnk", "Streamlink YouTube GUI.lnk",
                                                         "fail me.lnk", "zz after.lnk"], "matcher: only exact old-exe targets")
    logs = []
    lines = system.migrate_rename(app_dir, False, logs.append, exe=new_exe, folders=folders)
    check(not os.path.exists(os.path.join(desk, "Streamlink YouTube GUI.lnk")) and read(os.path.join(desk, "Oshi Deck.lnk")) == new_exe,
          "desktop link retargeted and renamed to Oshi Deck.lnk")
    check(read(os.path.join(start, "Games", "My stream app.lnk")) == new_exe, "Start Menu sub-folder link retargeted, name kept")
    check(read(os.path.join(pins, "Streamlink YouTube GUI.lnk")) == new_exe and not os.path.exists(os.path.join(pins, "Oshi Deck.lnk")),
          "taskbar pin retargeted, file name kept")
    check(read(os.path.join(desk, "other app.lnk")).endswith("streamlink.exe") and "copy" in read(os.path.join(desk, "elsewhere copy.lnk"))
          and read(os.path.join(desk, "notes.txt")) == old_exe and read(os.path.join(other, "Streamlink YouTube GUI.lnk")) == old_exe,
          "other targets, other files and other folders untouched")
    check(read(os.path.join(start, "Games", "fail me.lnk")) == old_exe and any("couldn't be updated" in ln and "fail me" in ln for ln in lines)
          and read(os.path.join(start, "Games", "zz after.lnk")) == new_exe, "a failing shortcut is logged, the next one still done")
    check(all(t == new_exe and wd == app_dir for _, t, wd in system.shortcut_io.retargeted), "retarget: new exe + app folder as working folder")
    check(logs == lines, "every step goes to the log")
    n = len(system.shortcut_io.retargeted)
    again = system.migrate_rename(app_dir, False, quiet, exe=new_exe, folders=folders)
    check(len(system.shortcut_io.retargeted) == n and os.path.exists(os.path.join(desk, "Oshi Deck.lnk")), "running it again changes nothing new")
    check(any("couldn't be updated" in ln for ln in again), "(the locked one is tried again)")
    # the real reader's first look: only files that mention the old exe name are opened
    lnk = os.path.join(scratch, "probe.lnk")
    with open(lnk, "wb") as f:
        f.write(b"\x4c\x00\x00\x00" + "C:\\x\\Streamlink YouTube GUI.exe".encode("utf-16-le"))
    check(system._mentions(lnk, "streamlink youtube gui.exe") and not system._mentions(lnk, "Oshi Deck.exe"), "pre-check finds the name (UTF-16)")
    check(real[2].targets([os.path.join(desk, "other app.lnk")], hint="Streamlink YouTube GUI.exe") == {},
          "real reader skips links that don't mention the old exe (no PowerShell)")

    # --- backup name prefixes
    from core.desktop import backup, gdrive
    check(backup.PREFIX == "OshiDeck-backup-" and gdrive.BACKUP_RX is backup.BACKUP_RX, "new prefix; Drive uses the same pattern")
    check(backup.BACKUP_RX.match("OshiDeck-backup-2026-12-01-1200.zip") and backup.BACKUP_RX.match("StreamlinkYouTubeGUI-backup-2026-01-01-0900.zip")
          and not backup.BACKUP_RX.match("other-backup-2026-01-01-0900.zip"), "both prefixes match, nothing else")
    bdir = os.path.join(scratch, "backups")
    os.makedirs(bdir)
    old_t = time.time() - 40 * 86400
    for name in ("OshiDeck-backup-2026-01-01-0900.zip", "StreamlinkYouTubeGUI-backup-2026-01-01-0900.zip",
                 "StreamlinkYouTubeGUI-backup-2026-11-29-0900.zip", "my-notes.zip"):
        write(os.path.join(bdir, name), "PK")
        if "11-29" not in name:
            os.utime(os.path.join(bdir, name), (old_t, old_t))
    b = backup.Backup({"backup_dir": bdir}, quiet, data_dir=os.path.join(scratch, "data"))
    b._prune(bdir, time.time())
    check(sorted(os.listdir(bdir)) == ["StreamlinkYouTubeGUI-backup-2026-11-29-0900.zip", "my-notes.zip"], "age clean-up: old ones of both prefixes")
    os.makedirs(os.path.join(scratch, "data"), exist_ok=True)
    r = b.run("test")
    check(r.get("ok") and os.path.basename(r.get("file") or b.last.get("file") or "").startswith("OshiDeck-backup-")
          or any(n.startswith("OshiDeck-backup-") for n in os.listdir(bdir)), "a new backup uses the new prefix")
    from api.settings import SettingsApi

    class Gd:
        def is_configured(self):
            return False

    fake = type("A", (), {})()
    fake._app = type("App", (), {"backup": b, "gdrive": Gd()})()
    names = [x["name"] for x in SettingsApi.restore_sources(fake)["local"]]
    check("StreamlinkYouTubeGUI-backup-2026-11-29-0900.zip" in names and any(n.startswith("OshiDeck-backup-") for n in names)
          and "my-notes.zip" not in names, "Restore lists both prefixes")

    # --- Google Drive folder: stored id -> old name -> new name -> create
    class FakeDrive:
        def __init__(self, folders):
            self.folders = dict(folders)          # id -> name
            self.searched, self.created = [], []

        def __call__(self, method, url, params=None, json=None, **kw):
            class R:
                def __init__(self, code, body):
                    self.status_code, self._b = code, body

                def json(self):
                    return self._b
            if method == "GET" and url.endswith("/files"):
                name = params["q"].split("name='", 1)[1].split("'", 1)[0]
                self.searched.append(name)
                return R(200, {"files": [{"id": i, "name": n} for i, n in self.folders.items() if n == name]})
            if method == "GET":
                fid = url.rsplit("/", 1)[1]
                return R(200, {"id": fid}) if fid in self.folders else R(404, {"error": {"message": "nf"}})
            if method == "POST":
                self.created.append(json["name"])
                self.folders["new1"] = json["name"]
                return R(200, {"id": "new1"})
            return R(500, {})

    gdrive.TOKEN_FILE = os.path.join(scratch, "gdrive-token.json")
    g = gdrive.GDrive({}, quiet)
    OLD, NEW = "Streamlink YouTube GUI backups", "Oshi Deck backups"
    for label, folders_, stored, want, want_search, want_name in [
        ("stored id used first", {"s1": OLD, "o1": OLD}, "s1", "s1", [], OLD),
        ("id gone -> old name before new name", {"o1": OLD, "n1": NEW}, "gone", "o1", [OLD], OLD),
        ("no old folder -> new name", {"n1": NEW}, "", "n1", [OLD, NEW], NEW),
        ("none -> a new 'Oshi Deck backups'", {}, "", "new1", [OLD, NEW], NEW),
    ]:
        write(gdrive.TOKEN_FILE, json.dumps({"folder_id": stored}))
        d = FakeDrive(folders_)
        g._call = d
        fid = g._ensure_folder()
        check(fid == want and d.searched == want_search and g.status()["folder_name"] == want_name
              and (d.created == ([NEW] if want == "new1" else [])), "Drive folder: " + label)

    # --- the one-time migration on the first 2.0 start
    from core.desktop import settings as settings_mod
    real_sf = settings_mod.SETTINGS_FILE
    try:
        settings_mod.SETTINGS_FILE = os.path.join(scratch, "settings-fresh.json")
        s_new = settings_mod.Settings()
        check(s_new.get("renamed_2_0") is True and s_new.get("whats_new_2_0_seen") is True, "fresh install: nothing to migrate, no 2.0 note")
        settings_mod.SETTINGS_FILE = os.path.join(scratch, "settings-old.json")
        write(settings_mod.SETTINGS_FILE, json.dumps({"run_at_startup": True, "follows_note": 1}))
        s_old = settings_mod.Settings()
        check(s_old.get("renamed_2_0") is False and s_old.get("whats_new_2_0_seen") is False, "existing install: migration + note pending")
        import main as main_mod
        src = open(main_mod.__file__, encoding="utf-8").read()
        check('if not app.settings.get("renamed_2_0")' in src, "main runs it only while renamed_2_0 is unset")

        class FakeBackup:
            def __init__(self):
                self.runs = 0

            def run(self, reason):
                self.runs += 1
                return {"ok": True, "message": "Backup written"}

        app_logs = []
        fake_app = type("App", (), {})()
        fake_app.settings, fake_app.backup = s_old, FakeBackup()
        fake_app.log = lambda src_, lvl, msg: app_logs.append(msg)
        rk.values = {"StreamlinkYouTubeGUI": "old"}
        main_mod._rename_2_0(fake_app)
        check(fake_app.backup.runs == 1 and s_old.get("renamed_2_0") is True, "first start: a backup, then the migration, then marked done")
        check("StreamlinkYouTubeGUI" not in rk.values and "OshiDeck" in rk.values, "first start: autostart moved over")
        check(json.load(open(settings_mod.SETTINGS_FILE, encoding="utf-8")).get("renamed_2_0") is True, "renamed_2_0 saved")
        main_mod._rename_2_0(fake_app)
        check(rk.values.get("OshiDeck") and s_old.get("renamed_2_0") is True, "safe to repeat")
    finally:
        settings_mod.SETTINGS_FILE = real_sf

    # --- the icon (candidate C), into the scratch folder
    system.ICON_PNG, system.ICON_ICO = os.path.join(scratch, "icon.png"), os.path.join(scratch, "icon.ico")
    im = system.make_icon((204, 0, 0))
    check(im.size == (256, 256) and os.path.isfile(system.ICON_PNG) and os.path.isfile(system.ICON_ICO), "icon.png + icon.ico written")
    check(im.getpixel((2, 2))[3] == 0 and im.getpixel((30, 230))[:3] == (204, 0, 0), "transparent corner, accent tile")
    check(im.getpixel((136, 124))[:3] == (204, 0, 0) and im.getpixel((150, 175))[:3] == (255, 255, 255), "accent play mark on the white front card")
finally:
    (system.run_key, system._write_protocol, system.shortcut_io, system.shortcut_folders,
     system.ICON_PNG, system.ICON_ICO) = real
    shutil.rmtree(scratch, ignore_errors=True)

print("\nALL OK" if ok else "\nSOME CHECKS FAILED")
sys.exit(0 if ok else 1)

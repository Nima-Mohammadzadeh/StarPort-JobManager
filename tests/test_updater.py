"""Updates: finding a new version in the Updates folder, installing it, and going back when it fails.
The install tests run a real copy of the app in a temp folder on its own port."""
import importlib
import json
import os
import re
import shutil
import socket
import sqlite3
import subprocess
import sys
import threading
import time
import zipfile

import pytest

SRC = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, SRC)
import updater as U          # noqa: E402
import updates as UP         # noqa: E402
sys.path.remove(SRC)

LEAVE_OUT = shutil.ignore_patterns("tests", ".git", "__pycache__", ".pytest_cache", "local.db*", "serial_registry", "backups",
                                   "template_thumbnails", "config.ini", "site", "screenshots", "docs", "update_backups")


def write(path, text):
    with open(path, "w", encoding="utf-8") as fh:
        fh.write(text)


def read(path):
    with open(path, encoding="utf-8") as fh:
        return fh.read()


def make_zip(folder, version, top="StarPort-JobManager-main/", edit=None, extra=None, name=None):
    """A release zip of this source tree with another version number. edit: {file: fn(text)}, extra: {file: text}."""
    os.makedirs(folder, exist_ok=True)
    path = os.path.join(folder, name or f"JobManager-{version}.zip")
    edit = edit or {}
    with zipfile.ZipFile(path, "w") as z:
        for d, dirs, files in os.walk(SRC):
            skip = LEAVE_OUT(d, dirs + files)
            dirs[:] = [x for x in dirs if x not in skip]
            for f in files:
                if f in skip:
                    continue
                full = os.path.join(d, f)
                rel = os.path.relpath(full, SRC).replace(os.sep, "/")
                with open(full, "rb") as fh:
                    data = fh.read()
                if rel == "app.py":
                    data = re.sub(rb'^APP_VERSION = "[^"]+"', f'APP_VERSION = "{version}"'.encode(), data, flags=re.M)
                if rel == "VERSION":
                    data = version.encode()
                if rel in edit:
                    data = edit[rel](data.decode()).encode()
                z.writestr(top + rel, data)
        for rel, text in (extra or {}).items():
            z.writestr(top + rel, text)
    return path


# ── finding the update ────────────────────────────────────────────────────────
def small_zip(folder, name, version, notes="", top=""):
    os.makedirs(folder, exist_ok=True)
    with zipfile.ZipFile(os.path.join(folder, name), "w") as z:
        z.writestr(top + "app.py", f'APP_VERSION = "{version}"\n')
        z.writestr(top + "VERSION", version + "\n")
        z.writestr(top + "CHANGELOG.md", notes)


@pytest.fixture
def root(tmp_path):
    r = tmp_path / "jm"
    r.mkdir()
    write(r / "config.ini", f"[updates]\nfolder = {tmp_path / 'share'}\n")
    write(r / "app.py", 'APP_VERSION = "3.11.0"\n')
    return str(r)


def test_highest_newer_version_wins_whatever_the_file_name(root, tmp_path):
    share = str(tmp_path / "share")
    small_zip(share, "zzz.zip", "3.9.0")
    small_zip(share, "a.zip", "3.12.0", top="StarPort-JobManager-main/")
    small_zip(share, "b.zip", "3.2.0")
    assert UP.newest("3.11.0", root)[0]["version"] == "3.12.0"
    assert UP.newest("3.12.0", root)[0] is None           # the same version again is not an update


def test_half_copied_and_foreign_zips_are_ignored_until_they_change(root, tmp_path):
    share = tmp_path / "share"
    small_zip(str(share), "new.zip", "3.12.0")
    whole = (share / "new.zip").read_bytes()
    (share / "new.zip").write_bytes(whole[:len(whole) // 2])
    with zipfile.ZipFile(share / "photos.zip", "w") as z:
        z.writestr("a.txt", "x")
    assert UP.newest("3.11.0", root) == (None, str(share))
    (share / "new.zip").write_bytes(whole)
    assert UP.newest("3.11.0", root)[0]["version"] == "3.12.0"


def test_notes_cover_every_version_in_between(root, tmp_path):
    log = ("## [Unreleased]\n- later\n## [3.13.0] - 2027-01-02\n### Added\n- **Three** `x`\n"
           "## [3.12.0] - 2027-01-01\n- Two\n## [3.11.0]\n- One\n")
    small_zip(str(tmp_path / "share"), "n.zip", "3.13.0", notes=log)
    assert UP.newest("3.11.0", root)[0]["notes"] == ["Three x", "Two"]


def test_default_folder_and_the_network_path_beside_it(tmp_path):
    write(tmp_path / "config.ini", "[paths]\nz_drive_base = \\\\10.0.0.1\\Share\\3 Files\\Customers Encoding Files\n")
    assert UP.folders(str(tmp_path)) == [UP.DEFAULT_FOLDER, r"\\10.0.0.1\Share\3 Files\Operations\Updates"]


def test_unreachable_folder_is_not_no_update(root):
    assert UP.newest("3.11.0", root) == (None, None)


def test_main_screen_is_told(jm):
    share = os.path.join(jm.root, "updates")
    ups = importlib.import_module("updates")
    c = jm.app.app.test_client()
    assert c.get("/api/stamp").get_json()["update"] is None
    small_zip(share, "n.zip", "99.0.0", notes="## [99.0.0]\n- New thing\n")
    ups.check(jm.app.APP_VERSION)
    d = c.get("/api/stamp").get_json()
    assert d["update"] == {"version": "99.0.0", "notes": ["New thing"]} and d["version"] == jm.app.APP_VERSION
    shutil.rmtree(share)
    ups.check(jm.app.APP_VERSION)                         # the share dropped: the alert stays
    assert ups.available()["version"] == "99.0.0"


# ── what may be written ───────────────────────────────────────────────────────
def test_host_data_is_never_written():
    names = ["J/app.py", "J/templates/index.html", "J/config.ini", "J/Config.ini", "J/local.db", "J/local.db-wal", "J/demo.db",
             "J/serial_registry/1.txt", "J/backups/a.zip", "J/label_fonts/a.otf", "J/update_backups/x", "J/tests/a.py",
             "J/config.ini.example", "J/templates/"]
    assert sorted(U.app_files(names, "J/")) == ["app.py", "config.ini.example", "templates/index.html"]


@pytest.mark.parametrize("bad", ["J/../evil.py", "J/a\\..\\evil.py", "J/C:/evil.py", "J//evil.py"])
def test_paths_outside_the_folder_are_refused(bad):
    with pytest.raises(U.UpdateError, match="unsafe"):
        U.app_files(["J/app.py", bad], "J/")


# ── closing the app when it is idle ───────────────────────────────────────────
def test_close_waits_for_the_request_and_the_serial_lock(jm):
    a = jm.app
    done = []
    a._closing["busy"] = 1                                # a save is being answered
    jm.SS._lock.acquire()                                 # and serials are being written
    t = threading.Thread(target=lambda: done.append(a._close_when_idle(20)))
    t.start()
    time.sleep(0.3)
    assert not done
    r = a.app.test_client().get("/api/version")
    assert r.status_code == 503 and "updated" in r.get_json()["error"]
    a._closing["busy"] = 0
    time.sleep(0.3)
    assert not done
    jm.SS._lock.release()
    t.join(5)
    assert done == [True] and jm.SS._lock.locked()        # kept, so no serial can be given out any more


def test_too_busy_to_close_lets_everything_go_again(jm):
    with jm.SS._lock:
        assert jm.app._close_when_idle(0.3) is False
    assert not jm.app._backup_lock.locked()


# ── whole installs ────────────────────────────────────────────────────────────
class Host:
    def __init__(self, tmp_path):
        self.root, self.share = str(tmp_path / "host"), str(tmp_path / "share")
        shutil.copytree(SRC, self.root, ignore=LEAVE_OUT)
        with socket.socket() as s:
            s.bind(("127.0.0.1", 0))
            self.port = s.getsockname()[1]
        os.makedirs(tmp_path / "customers")
        write(os.path.join(self.root, "config.ini"),
              f"[paths]\ndatabase =\nserial_registry =\nz_drive_base = {tmp_path / 'customers'}\n"
              f"[server]\nhost = 127.0.0.1\nport = {self.port}\n[proofs]\nregistry = {tmp_path / 'none.xlsx'}\nauto_print = 0\n"
              f"[printing]\nroll_sheet = browser\n[updates]\nfolder = {self.share}\n")
        self.env = dict(os.environ, JM_NO_BROWSER="1", PYTHONIOENCODING="utf-8")
        self.have = UP.installed_version(self.root)
        self.db = os.path.join(self.root, "local.db")
        subprocess.run([sys.executable, "app.py", "--create-database"], cwd=self.root, env=self.env, check=True, capture_output=True)
        self.started = []

    def start(self):
        p = subprocess.Popen([sys.executable, "app.py"], cwd=self.root, env=self.env, stdout=subprocess.DEVNULL)
        self.started.append(p)
        assert U.wait_for(self.root, self.have, p)
        return p

    def update(self):
        return U.main(["--once", "--yes"], self.root)

    def add_job(self):
        c = sqlite3.connect(self.db)
        c.execute("INSERT INTO jobs (job_number, title, customer, created_at, updated_at) VALUES ('JOB-1','t','c','x','x')")
        c.commit(); c.close()

    def jobs(self):
        c = sqlite3.connect(self.db)
        try:
            return c.execute("SELECT COUNT(*) FROM jobs").fetchone()[0], c.execute("PRAGMA user_version").fetchone()[0]
        finally:
            c.close()


@pytest.fixture
def host(tmp_path, monkeypatch):
    h = Host(tmp_path)
    real = U.start_app
    monkeypatch.setattr(U, "start_app", lambda root: h.started.append(real(root)) or h.started[-1])
    yield h
    for p in h.started:
        if p.poll() is None:
            p.kill()
        p.wait()


def test_update_installs_restarts_and_keeps_host_data(host):
    p = host.start()
    host.add_job()
    config = read(os.path.join(host.root, "config.ini"))
    make_zip(host.share, "99.0.0", extra={"brand_new.py": "X = 1\n", "config.ini": "[server]\nport = 1\n"})
    assert host.update() == 0
    assert p.wait(5) == UP.STOP_CODE                      # it closed itself; it was not killed
    assert U.running_version(host.root) == "99.0.0"
    assert read(os.path.join(host.root, "config.ini")) == config
    assert os.path.exists(os.path.join(host.root, "brand_new.py"))
    assert host.jobs()[0] == 1
    saved = [d for d in os.listdir(os.path.join(host.root, U.BACKUPS))]
    assert len(saved) == 1 and saved[0].endswith(f"{host.have}_to_99.0.0")
    assert not os.path.exists(os.path.join(host.root, UP.STOP_FILE))
    assert host.update() == 0 and U.running_version(host.root) == "99.0.0"      # nothing newer: left alone


BROKEN = {"app.py": lambda t: t.replace("    serial_startup()\n", "    raise SystemExit('broken')\n", 1)}


def test_version_that_does_not_start_is_undone(host):
    host.start()
    make_zip(host.share, "99.0.0", edit=BROKEN, extra={"brand_new.py": "X = 1\n"})
    assert host.update() == 1
    assert U.wait_for(host.root, host.have, host.started[-1])
    assert not os.path.exists(os.path.join(host.root, "brand_new.py"))
    assert not os.path.exists(U._marker(host.root))


def upgrade_db(text):
    return text.replace("]\nLATEST =", "    (len(_OLD) + 1, 'next', lambda c: c.execute('CREATE TABLE next_thing (x)')),\n]\nLATEST =") \
               .replace("# (version, what it does, function).", "_OLD = range(%d)\n# (version, what it does, function)." % _latest())


def _latest():
    return max(int(n) for n in re.findall(r"^    \((\d+), \"", read(os.path.join(SRC, "migrations.py")), re.M))


def test_database_upgrade_is_undone_when_the_new_version_fails(host):
    host.start()
    host.add_job()
    before = host.jobs()
    make_zip(host.share, "99.0.0", edit={**BROKEN, "migrations.py": upgrade_db})
    assert host.update() == 1
    assert host.jobs() == before
    assert U.wait_for(host.root, host.have, host.started[-1])
    folder = os.path.join(host.root, U.BACKUPS, os.listdir(os.path.join(host.root, U.BACKUPS))[0])
    assert U.look(os.path.join(folder, "database_after_failed_update.db"))[0] == before[1] + 1      # it did upgrade


def test_going_back_never_drops_work_saved_after_the_upgrade(host):
    folder = U.save_current(host.root, ["app.py"], host.have, "99.0.0")
    c = sqlite3.connect(host.db)
    c.execute("PRAGMA user_version=999"); c.commit(); c.close()
    host.add_job()
    with pytest.raises(U.UpdateError, match="would lose it"):
        U.put_back(host.root, folder)
    assert host.jobs() == (1, 999)


def test_damaged_or_wrong_zip_changes_nothing(host):
    p = host.start()
    make_zip(host.share, "99.0.0", edit={"ribbon.py": lambda t: "def broken(:\n"})
    assert host.update() == 1
    os.remove(os.path.join(host.share, "JobManager-99.0.0.zip"))
    make_zip(host.share, "99.0.0", edit={"app.py": lambda t: t.replace('"99.0.0"', '"98.0.0"')})
    assert host.update() == 1
    assert p.poll() is None and U.running_version(host.root) == host.have       # it was never closed
    assert not os.path.exists(os.path.join(host.root, U.BACKUPS))


def test_update_cut_off_half_way_is_put_right_next_time(host):
    folder = U.save_current(host.root, ["app.py", "VERSION", "half.py"], host.have, "99.0.0")
    write(U._marker(host.root), json.dumps({"folder": os.path.basename(folder), "to": "99.0.0"}))
    write(os.path.join(host.root, "app.py"), 'APP_VERSION = "99.0.0"\n')
    write(os.path.join(host.root, "half.py"), "")
    os.makedirs(host.share)
    assert host.update() == 0
    assert UP.installed_version(host.root) == host.have and not os.path.exists(os.path.join(host.root, "half.py"))
    assert U.wait_for(host.root, host.have, host.started[-1])


def test_older_app_is_closed_by_hand(host, monkeypatch):
    """3.11.0 has no stop switch: the updater asks, and goes on once the window is closed."""
    path = os.path.join(host.root, "app.py")
    write(path, read(path).replace("UPDATES.STOP_FILE", "'nothing'"))
    p = host.start()
    make_zip(host.share, "99.0.0")
    threading.Timer(2, p.kill).start()
    assert host.update() == 0
    assert U.running_version(host.root) == "99.0.0"


def test_second_updater_window_is_refused(host):
    held = U.lock(host.root)
    try:
        assert host.update() == 1
    finally:
        held.close()


def test_updater_needs_an_installed_app(tmp_path):
    assert U.main(["--once"], str(tmp_path)) == 1

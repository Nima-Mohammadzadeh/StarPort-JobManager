"""update.py: one-click update and revert. Temporary folders and fake releases only: no network, no real install."""
import hashlib
import importlib.util
import io
import json
import os
import socket
import sqlite3
import urllib.error
import zipfile

import pytest

SRC = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


@pytest.fixture
def U():
    spec = importlib.util.spec_from_file_location("jm_update", os.path.join(SRC, "update.py"))
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


def write(root, files):
    for name, text in files.items():
        p = os.path.join(str(root), *name.split("/"))
        os.makedirs(os.path.dirname(p), exist_ok=True)
        with open(p, "w", encoding="utf-8", newline="\n") as fh:
            fh.write(text)


def tree(root, skip=("backups", "local.db", ".update.json", "docs", "screenshots")):
    out = {}
    for d, _, names in os.walk(str(root)):
        for n in names:
            rel = os.path.relpath(os.path.join(d, n), str(root)).replace("\\", "/")
            if rel.split("/")[0] not in skip and "__pycache__" not in rel:
                with open(os.path.join(d, n), "rb") as fh:
                    out[rel] = hashlib.sha256(fh.read()).hexdigest()
    return out


def app_files(version, **extra):
    return {"VERSION": version + "\n", "app.py": f'APP_VERSION = "{version}"\n', "config.py": "", "run.bat": "rem run " + version,
            "requirements.txt": "", "CHANGELOG.md": f"# Changelog\n\n## [Unreleased]\n\n## [{version}] - x\n- news {version}\n", **extra}


def make_zip(path, files, top="owner-repo-abc/"):
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as z:
        for name, text in files.items():
            z.writestr(top + name, text)
    return str(path)


def make_db(path, version=1):
    conn = sqlite3.connect(path)
    conn.executescript("CREATE TABLE jobs (id INTEGER PRIMARY KEY, title TEXT);"
                       "CREATE TABLE btw_templates (id INTEGER PRIMARY KEY, name TEXT);"
                       f"INSERT INTO jobs VALUES (1, 'first'); PRAGMA user_version={version};")
    conn.close()


def sql(path, *statements):
    conn = sqlite3.connect(path)
    rows = [conn.execute(s).fetchall() for s in statements]
    conn.commit(); conn.close()
    return rows[-1]


@pytest.fixture
def site(U, tmp_path, monkeypatch):
    """A small install at 1.0.0, a release 1.1.0 to install, and every outside step replaced by a recorder."""
    root = tmp_path / "Job Manager"
    write(root, app_files("1.0.0", **{"templates/a.html": "old", "gone.py": "old", "mine.txt": "mine",
                                      "config.ini": "[paths]", "serial_registry/1.csv": "serials"}))
    db = str(root / "local.db")
    make_db(db)

    class Site:
        calls, answer, new_db_version = [], "y", 2
    s = Site()
    s.root, s.db, s.calls = str(root), db, []
    s.release = app_files("1.1.0", **{"templates/a.html": "new", "templates/b.html": "added"})

    def step(name, result=None):
        def f(*a, **k):
            s.calls.append(name)
            return result
        return f

    def download(tag, dest):
        s.calls.append("download")
        return make_zip(os.path.join(dest, "r.zip"), s.release)

    def upgrade(root):
        s.calls.append("upgrade")
        sql(db, f"PRAGMA user_version={s.new_db_version}")

    monkeypatch.setattr(U, "latest_release", lambda: ("1.1.0", "1.1.0"))
    monkeypatch.setattr(U, "download", download)
    monkeypatch.setattr(U, "app_paths", lambda r: {"db": db, "registry": os.path.join(r, "serial_registry"), "host": "127.0.0.1", "port": 1})
    monkeypatch.setattr(U, "hold_port", lambda h, p: s.calls.append("closed") or io.BytesIO())
    monkeypatch.setattr(U, "backup", step("backup"))
    monkeypatch.setattr(U, "install_requirements", step("requirements"))
    monkeypatch.setattr(U, "upgrade_database", upgrade)
    monkeypatch.setattr(U, "start", step("start", True))
    monkeypatch.setattr("builtins.input", lambda *_: s.answer)
    return s


# ── Finding and checking a release ────────────────────────────────────────────

def test_highest_tag_wins(U, monkeypatch):
    names = ("3.9.0", "v3.10.0", "3.6.0", "3.11.0-beta", "nightly")
    monkeypatch.setattr(U, "get_json", lambda url: [{"name": n} for n in names])
    assert U.latest_release() == ("v3.10.0", "3.10.0")


def test_no_version_tags(U, monkeypatch):
    monkeypatch.setattr(U, "get_json", lambda url: [{"name": "nightly"}])
    with pytest.raises(U.UpdateError):
        U.latest_release()


@pytest.mark.parametrize("error", [urllib.error.URLError("no network"), urllib.error.HTTPError("u", 403, "limit", {}, None),
                                   TimeoutError(), ConnectionResetError()])
def test_no_connection_is_a_plain_message(U, monkeypatch, error):
    def fail(*a, **k):
        raise error
    monkeypatch.setattr(U.urllib.request, "urlopen", fail)
    with pytest.raises(U.UpdateError, match="GitHub"):
        U.latest_release()


def test_unpack_strips_the_top_folder(U, tmp_path):
    z = make_zip(tmp_path / "r.zip", app_files("1.1.0", **{"templates/a.html": "x"}))
    files = U.unpack(z, str(tmp_path / "out"), "1.1.0", set())
    assert "templates/a.html" in files and (tmp_path / "out" / "templates" / "a.html").read_text() == "x"


@pytest.mark.parametrize("bad", ["../x.py", "a/../../x.py", "C:/x.py", "/x.py", "Config.INI", "local.db-wal", "backups/a.zip",
                                 "serial_registry/1.csv", "label_fonts/a.otf", "data/x"])
def test_unpack_refuses(U, tmp_path, bad):
    z = make_zip(tmp_path / "r.zip", app_files("1.1.0", **{bad: "x"}))
    with pytest.raises(U.UpdateError):
        U.unpack(z, str(tmp_path / "out"), "1.1.0", {"data"})
    assert not (tmp_path / "out").exists()


def test_unpack_refuses_damaged_wrong_and_partial(U, tmp_path):
    good = make_zip(tmp_path / "r.zip", app_files("1.1.0", big="x" * 5000))
    with open(good, "rb") as fh:
        data = fh.read()
    (tmp_path / "cut.zip").write_bytes(data[:len(data) // 2])
    part = app_files("1.1.0"); del part["app.py"]
    cases = [(str(tmp_path / "cut.zip"), "1.1.0"), (good, "1.2.0"), (make_zip(tmp_path / "p.zip", part), "1.1.0")]
    for path, version in cases:
        with pytest.raises(U.UpdateError):
            U.unpack(path, str(tmp_path / "out"), version, set())


def test_changes_between(U):
    text = "# C\n## [Unreleased]\n- no\n## [1.2.0] - d\n- two\n## [1.1.0] - d\n- one\n## [1.0.0] - d\n- old\n"
    got = U.changes_between(text, "1.0.0", "1.2.0")
    assert "two" in got and "one" in got and "old" not in got and "- no" not in got


# ── Update ────────────────────────────────────────────────────────────────────

def test_update(U, site):
    before = tree(site.root)
    assert U.update(site.root) == 0
    assert site.calls == ["download", "closed", "backup", "requirements", "upgrade", "start"]
    after = tree(site.root)
    for name, text in site.release.items():
        assert after[name] == hashlib.sha256(text.encode()).hexdigest(), name
    for name in ("config.ini", "serial_registry/1.csv", "mine.txt", "gone.py"):      # the first update removes nothing
        assert after[name] == before[name]


def test_second_update_removes_files_the_release_dropped(U, site, monkeypatch):
    assert U.update(site.root) == 0
    site.release = app_files("1.2.0", **{"templates/a.html": "newer"})
    monkeypatch.setattr(U, "latest_release", lambda: ("v1.2.0", "1.2.0"))
    assert U.update(site.root) == 0
    after = tree(site.root)
    assert "templates/b.html" not in after and "gone.py" in after and "mine.txt" in after


@pytest.mark.parametrize("latest", ["1.0.0", "0.9.0"])
def test_already_latest(U, site, monkeypatch, latest):
    monkeypatch.setattr(U, "latest_release", lambda: (latest, latest))
    assert U.update(site.root) == 0
    assert site.calls == []


def test_answer_no(U, site):
    before, site.answer = tree(site.root), "n"
    assert U.update(site.root) == 0
    assert site.calls == ["download"] and tree(site.root) == before


@pytest.mark.parametrize("step", ["backup", "install_requirements"])
def test_failure_before_replacing_changes_nothing(U, site, monkeypatch, step):
    def fail(*a):
        raise U.UpdateError("no")
    before = tree(site.root)
    monkeypatch.setattr(U, step, fail)
    assert U.update(site.root) == 1
    assert tree(site.root) == before and site.calls[-1] == "start"        # the old version is running again


def test_failed_upgrade_goes_back(U, site, monkeypatch):
    def fail(root):
        sql(site.db, "PRAGMA user_version=2", "UPDATE jobs SET title='changed'")
        raise U.UpdateError("no")
    before = tree(site.root)
    monkeypatch.setattr(U, "upgrade_database", fail)
    assert U.update(site.root) == 1
    assert tree(site.root) == before and not os.path.exists(os.path.join(site.root, ".update.json"))
    assert sql(site.db, "PRAGMA user_version") == [(1,)] and sql(site.db, "SELECT title FROM jobs") == [("first",)]
    assert site.calls[-1] == "start"


@pytest.mark.parametrize("n", [1, 3])
def test_file_in_use_goes_back(U, site, monkeypatch, n):
    before, real, count = tree(site.root), U.place, []

    def place(src, dest):
        count.append(dest)
        if len(count) == n:
            raise PermissionError("in use")
        real(src, dest)
    monkeypatch.setattr(U, "place", place)
    assert U.update(site.root) == 1
    assert tree(site.root) == before


@pytest.mark.parametrize("spoil", ["git", "noconfig", "nodb", "emptydb"])
def test_refuses_the_wrong_folder(U, site, spoil):
    if spoil == "git":
        os.makedirs(os.path.join(site.root, ".git"))
    elif spoil == "noconfig":
        os.remove(os.path.join(site.root, "config.ini"))
    else:
        os.remove(site.db)
        if spoil == "emptydb":
            open(site.db, "w").close()
    assert U.update(site.root) == 1
    assert site.calls == []
    assert spoil != "nodb" or not os.path.exists(site.db)


# ── Revert ────────────────────────────────────────────────────────────────────

def test_revert_same_database_version_keeps_new_work(U, site):
    before, site.new_db_version = tree(site.root), 1
    U.update(site.root)
    sql(site.db, "INSERT INTO jobs VALUES (2, 'after the update')")
    assert U.revert(site.root) == 0
    assert tree(site.root) == before
    assert sql(site.db, "SELECT COUNT(*) FROM jobs") == [(2,)]


def test_revert_puts_the_database_back_when_nothing_was_entered(U, site):
    before = tree(site.root)
    U.update(site.root)
    sql(site.db, "INSERT INTO btw_templates VALUES (1, 'found by the folder scan')")
    assert U.revert(site.root) == 0
    assert tree(site.root) == before and sql(site.db, "PRAGMA user_version") == [(1,)]


@pytest.mark.parametrize("change", ["INSERT INTO jobs VALUES (2, 'new')", "UPDATE jobs SET title='edited'", "DELETE FROM jobs",
                                    "CREATE TABLE extra (x)"])
def test_revert_stops_when_work_would_be_lost(U, site, change, capsys):
    U.update(site.root)
    after, site.calls[:] = tree(site.root), []
    sql(site.db, change)
    assert U.revert(site.root) == 1
    assert tree(site.root) == after and sql(site.db, "PRAGMA user_version") == [(2,)]
    assert site.calls[-1] == "start" and "lose" in capsys.readouterr().out


def test_revert_stops_when_it_cannot_tell(U, site, capsys):
    U.update(site.root)
    with open(os.path.join(site.root, ".update.json"), encoding="utf-8") as fh:
        saved = json.load(fh)["saved"]
    os.remove(os.path.join(site.root, saved, "after.db"))
    capsys.readouterr()
    assert U.revert(site.root) == 1
    assert "can't tell" in capsys.readouterr().out
    assert sql(site.db, "PRAGMA user_version") == [(2,)]


def test_revert_works_when_the_new_app_cannot_back_up(U, site, monkeypatch):
    before = tree(site.root)
    U.update(site.root)

    def fail(*a):
        raise U.UpdateError("broken app")
    monkeypatch.setattr(U, "backup", fail)
    assert U.revert(site.root) == 0
    assert tree(site.root) == before


def test_revert_with_nothing_to_go_back_to(U, site):
    assert U.revert(site.root) == 1
    assert site.calls == []


def test_revert_twice_goes_back_two_versions(U, site, monkeypatch):
    site.new_db_version = 1
    start = tree(site.root)
    U.update(site.root)
    middle = tree(site.root)
    site.release = app_files("1.2.0")
    monkeypatch.setattr(U, "latest_release", lambda: ("1.2.0", "1.2.0"))
    U.update(site.root)
    assert U.revert(site.root) == 0 and tree(site.root) == middle
    assert U.revert(site.root) == 0 and tree(site.root) == start
    assert U.revert(site.root) == 1


def test_update_again_after_a_revert(U, site):
    U.update(site.root); U.revert(site.root)
    assert U.update(site.root) == 0
    assert open(os.path.join(site.root, "VERSION")).read().strip() == "1.1.0"


class Killed(BaseException):
    """The window was closed or the power went."""


@pytest.mark.parametrize("n", [1, 5, 8])
def test_interrupted_update_asks_for_revert_first(U, site, monkeypatch, capsys, n):
    before, real, count = tree(site.root), U.place, []

    def place(src, dest):
        count.append(dest)
        if os.path.basename(os.path.dirname(dest)) != "files" and os.path.exists(os.path.join(site.root, ".update.json")):
            site.calls.append("placed")
            if site.calls.count("placed") == n:
                raise Killed()
        real(src, dest)
    site.release = {**site.release, **{f"m{i}.py": "x" for i in range(8)}}
    monkeypatch.setattr(U, "place", place)
    with pytest.raises(Killed):
        U.update(site.root)
    monkeypatch.setattr(U, "place", real)
    assert U.update(site.root) == 1 and "revert.bat" in capsys.readouterr().out
    assert U.revert(site.root) == 0 and tree(site.root) == before


def test_interrupted_revert_asks_for_revert_again(U, site, monkeypatch, capsys):
    before, real, site.new_db_version = tree(site.root), U.place, 1
    U.update(site.root)

    def place(src, dest):
        if dest.endswith("run.bat"):
            raise Killed()
        real(src, dest)
    monkeypatch.setattr(U, "place", place)
    with pytest.raises(Killed):
        U.revert(site.root)
    monkeypatch.setattr(U, "place", real)
    assert U.update(site.root) == 1 and "revert.bat" in capsys.readouterr().out
    assert U.revert(site.root) == 0 and tree(site.root) == before


@pytest.mark.parametrize("action", ["update", "revert"])
def test_second_window_stops_when_the_first_one_finished(U, site, monkeypatch, action):
    """Both windows were answered and waited for the app to close; the other one did its work first."""
    if action == "revert":
        U.update(site.root)
    hold, seen = U.hold_port, {}

    def other_window_first(host, port):
        monkeypatch.setattr(U, "hold_port", hold)
        assert getattr(U, action)(site.root) == 0
        seen["tree"], seen["state"] = tree(site.root), U.read_state(site.root)
        return hold(host, port)
    monkeypatch.setattr(U, "hold_port", other_window_first)
    assert getattr(U, action)(site.root) == 1
    assert tree(site.root) == seen["tree"] and U.read_state(site.root) == seen["state"]


def test_revert_refuses_after_an_update_by_hand(U, site):
    U.update(site.root)
    write(site.root, app_files("1.2.0"))
    after = tree(site.root)
    assert U.revert(site.root) == 1 and tree(site.root) == after


def test_a_locked_file_that_never_changed_does_not_block_going_back(U, site, monkeypatch, capsys):
    before, real = tree(site.root), U.place

    def place(src, dest):
        if dest == os.path.join(site.root, "app.py"):
            raise PermissionError("in use")
        real(src, dest)
    monkeypatch.setattr(U, "place", place)
    assert U.update(site.root) == 1
    assert tree(site.root) == before and site.calls[-1] == "start"
    assert "did not finish" not in capsys.readouterr().out


def test_dropped_download_is_a_plain_message(U, monkeypatch, tmp_path):
    import http.client

    class Dropped(io.BytesIO):
        def read(self, *a):
            raise http.client.IncompleteRead(b"x")
    monkeypatch.setattr(U.urllib.request, "urlopen", lambda *a, **k: Dropped())
    with pytest.raises(U.UpdateError, match="GitHub"):
        U.download("1.0.0", str(tmp_path))


# ── Against the real app ──────────────────────────────────────────────────────

def test_port_is_held_until_released(U):
    with socket.socket() as busy:
        busy.bind(("127.0.0.1", 0)); busy.listen()
        port = busy.getsockname()[1]
        with pytest.raises(U.UpdateError):
            U.hold_port("127.0.0.1", port, wait=0.3)
    held = U.hold_port("127.0.0.1", port, wait=5)
    with pytest.raises(U.UpdateError):                    # a second updater, or the app, can't have it
        U.hold_port("127.0.0.1", port, wait=0.3)
    held.close()


def test_real_paths_backup_and_upgrade(U, jm):
    jm.SS.reserve(jm.upc(1), "J1", 100)                  # not a job: jobs print a roll sheet
    paths = U.app_paths(jm.root)
    assert os.path.samefile(paths["db"], jm.config.DB_PATH) and paths["port"] == 5999
    U.backup(jm.root, "before-update")
    zips = [f for f in os.listdir(jm.backups) if f.endswith("_before-update.zip")]
    assert len(zips) == 1
    check = jm.app.verify_backup(os.path.join(jm.backups, zips[0]))
    assert check["ok"], check
    with zipfile.ZipFile(os.path.join(jm.backups, zips[0])) as z:
        assert any("journal" in n for n in z.namelist())
    U.upgrade_database(jm.root)


def test_failed_backup_is_reported(U, jm):
    conn = jm.app.get_db()
    blocker = os.path.join(jm.root, "a-file"); open(blocker, "w").close()
    conn.execute("INSERT OR REPLACE INTO app_settings (key, value) VALUES ('backup_dir', ?)", (os.path.join(blocker, "x"),))
    conn.commit(); conn.close()
    with pytest.raises(U.UpdateError):
        U.backup(jm.root, "before-update")


def test_next_serial_is_the_same_after_going_back(U, jm, monkeypatch):
    """A failed upgrade restores the database; the next job still starts after the last serial used."""
    upc = jm.upc(7)
    jm.SS.reserve(upc, "J1", 100)
    nxt = jm.SS.next_start(upc)
    release = app_files("99.0.0")

    def fail(root):
        sql(jm.config.DB_PATH, "PRAGMA user_version=999")
        raise U.UpdateError("no")
    monkeypatch.setattr(U, "latest_release", lambda: ("99.0.0", "99.0.0"))
    monkeypatch.setattr(U, "download", lambda tag, dest: make_zip(os.path.join(dest, "r.zip"), release))
    monkeypatch.setattr(U, "install_requirements", lambda *a: None)
    monkeypatch.setattr(U, "upgrade_database", fail)
    monkeypatch.setattr(U, "start", lambda *a: True)
    monkeypatch.setattr("builtins.input", lambda *_: "y")
    before = tree(jm.root)
    assert U.update(jm.root) == 1
    assert {k: v for k, v in tree(jm.root).items() if k in before} == before
    jm.load(); jm.set_backup_dir()
    assert jm.SS.next_start(upc) == nxt


# ── Closing the running app ───────────────────────────────────────────────────
@pytest.fixture
def running(U, tmp_path):
    """A stand-in for the running app, answering with .code; it closes itself after a 200."""
    from http.server import BaseHTTPRequestHandler, HTTPServer
    import threading

    class H(BaseHTTPRequestHandler):
        def do_POST(self):
            app.asked.append((self.path, self.headers.get("X-Stop-Token")))
            self.send_response(app.code)
            self.end_headers()
            if app.code == 200:
                threading.Thread(target=lambda: (app.shutdown(), app.server_close())).start()

        def log_message(self, *a):
            pass

    app = HTTPServer(("127.0.0.1", 0), H)
    app.code, app.asked = 200, []
    write(tmp_path, {".stop-token": "secret\n"})
    threading.Thread(target=app.serve_forever, daemon=True).start()
    yield app
    app.shutdown()
    app.server_close()


def stop_of(U, tmp_path, app, host="0.0.0.0"):
    return U.request_stop(str(tmp_path), host, app.server_address[1])


def test_asks_the_app_to_stop(U, tmp_path, running):
    assert stop_of(U, tmp_path, running) is True
    assert running.asked == [("/api/host/stop", "secret")]


def test_busy_app_stops_the_update(U, tmp_path, running):
    running.code = 409
    with pytest.raises(U.UpdateError, match="still busy"):
        stop_of(U, tmp_path, running)


@pytest.mark.parametrize("code", [403, 404, 500])
def test_app_that_cannot_be_asked_is_closed_by_hand(U, tmp_path, running, code):
    running.code = code
    assert stop_of(U, tmp_path, running) is False


def test_no_app_or_no_token(U, tmp_path, running):
    os.remove(tmp_path / ".stop-token")
    assert stop_of(U, tmp_path, running) is False and running.asked == []
    write(tmp_path, {".stop-token": "secret\n"})
    assert U.request_stop(str(tmp_path), "127.0.0.1", 1) is False


@pytest.mark.parametrize("action", ["update", "revert"])
def test_update_and_revert_ask_before_holding_the_port(U, site, monkeypatch, action):
    if action == "revert":
        U.update(site.root)
    site.calls.clear()
    monkeypatch.setattr(U, "request_stop", lambda *a: site.calls.append("asked to stop") or True)
    getattr(U, action)(site.root)
    assert site.calls.index("asked to stop") < site.calls.index("closed")


def test_answer_no_leaves_the_app_running(U, site, monkeypatch):
    monkeypatch.setattr(U, "request_stop", lambda *a: site.calls.append("asked to stop"))
    site.answer = "n"
    U.update(site.root)
    assert "asked to stop" not in site.calls


@pytest.mark.parametrize("action", ["update", "revert"])
def test_a_late_second_window_leaves_the_app_running(U, site, monkeypatch, action):
    if action == "revert":
        U.update(site.root)
    monkeypatch.setattr(U, "request_stop", lambda *a: site.calls.append("asked to stop"))

    def answer(*_):                              # another window finishes while this question is open
        write(site.root, {"VERSION": "9.9.9\n"})
        return "y"
    monkeypatch.setattr("builtins.input", answer)
    assert getattr(U, action)(site.root) == 1
    assert "asked to stop" not in site.calls


@pytest.mark.parametrize("action", ["update", "revert"])
@pytest.mark.parametrize("stopped_by", [KeyboardInterrupt, "another window"])
def test_app_is_reopened_when_closing_leads_nowhere(U, site, monkeypatch, action, stopped_by):
    if action == "revert":
        U.update(site.root)
    site.calls.clear()
    monkeypatch.setattr(U, "request_stop", lambda *a: True)
    monkeypatch.setattr(U, "port_free", lambda h, p: True)

    def hold(h, p):
        if stopped_by is KeyboardInterrupt:
            raise KeyboardInterrupt
        write(site.root, {"VERSION": "9.9.9\n"})
        return io.BytesIO()
    monkeypatch.setattr(U, "hold_port", hold)
    if stopped_by is KeyboardInterrupt:
        with pytest.raises(KeyboardInterrupt):
            getattr(U, action)(site.root)
    else:
        assert getattr(U, action)(site.root) == 1
    assert site.calls[-1] == "start"


def test_port_free(U):
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0)); s.listen()
        port = s.getsockname()[1]
        assert not U.port_free("0.0.0.0", port)
    assert U.port_free("0.0.0.0", port)


def test_confirmed_in_the_browser_does_not_ask_again(U, site, monkeypatch):
    monkeypatch.setattr("builtins.input", lambda *_: pytest.fail("nobody is at the host PC to answer"))
    assert U.update(site.root, confirmed=True) == 0
    assert U.installed_version(site.root) == "1.1.0"

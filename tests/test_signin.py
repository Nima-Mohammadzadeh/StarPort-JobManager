"""Optional sign-in: accounts made on the host PC, a cookie sign-in, and nothing else in the app needing one."""
import hashlib
import importlib
import os
import sqlite3
import sys

import pytest

PASSWORD, OTHER = "correct-horse", "battery-staple"


def mod(jm, name):
    sys.path.insert(0, jm.root)
    try:
        return importlib.import_module(name)
    finally:
        sys.path.remove(jm.root)


@pytest.fixture
def S(jm):
    return mod(jm, "jobmanager.signin")


def add(jm, S, name="Kim", password=PASSWORD):
    with jm.db.connect() as conn:
        S.set_password(conn, name, password)
        conn.commit()


def sql(jm, text, *args):
    c = sqlite3.connect(jm.config.DB_PATH)
    try:
        out = c.execute(text, args).fetchall()
        c.commit()
        return out
    finally:
        c.close()


def browser(jm, ip="127.0.0.1"):
    c = jm.app.app.test_client()
    c.environ_base["REMOTE_ADDR"] = ip
    return c


def sign_in(c, name="Kim", password=PASSWORD, keep=False):
    return c.post("/api/signin", json={"name": name, "password": password, "keep": keep})


def me(c):
    return c.get("/api/me").get_json()["user"]


def cookie_name(jm):
    return f"jm_signin_{jm.config.PORT}"       # per port: the sandbox and the app on one PC keep their own sign-ins


def cookie(jm, r):
    return next(h for h in r.headers.getlist("Set-Cookie") if h.startswith(cookie_name(jm) + "="))


def test_signin_and_out(jm, S):
    add(jm, S)
    c = browser(jm)
    assert me(c) is None
    r = sign_in(c, "  kim ")
    assert r.status_code == 200 and r.get_json() == {"user": "Kim"}       # as the account is written
    set_cookie = cookie(jm, r)
    assert "HttpOnly" in set_cookie and "SameSite=Strict" in set_cookie
    assert "Max-Age" not in set_cookie and "Expires" not in set_cookie     # gone when the browser closes
    token = c.get_cookie(cookie_name(jm)).value
    assert sql(jm, "SELECT token_hash FROM signin_sessions") == [(hashlib.sha256(token.encode()).hexdigest(),)]
    assert PASSWORD not in sql(jm, "SELECT password_hash FROM signin_users")[0][0]
    assert me(c) == "Kim" and me(browser(jm)) is None
    assert c.post("/api/signout").status_code == 200
    assert me(c) is None and c.get_cookie(cookie_name(jm)) is None
    c.set_cookie(cookie_name(jm), token)                                      # a copy of the old cookie is no good
    assert me(c) is None


def test_keep_me_signed_in_lasts_90_days(jm, S):
    add(jm, S)
    c = browser(jm)
    assert "Max-Age=7776000" in cookie(jm, sign_in(c, keep=True))
    days = sql(jm, "SELECT julianday(expires_at) - julianday(created_at) FROM signin_sessions")[0][0]
    assert round(days) == 90
    sign_in(c, keep=False)                                                # signing in again drops the old sign-in
    hours = sql(jm, "SELECT (julianday(expires_at) - julianday(created_at)) * 24 FROM signin_sessions")
    assert [round(h) for h, in hours] == [12]


def test_wrong_password_and_unknown_name_look_alike(jm, S):
    add(jm, S)
    a, b = sign_in(browser(jm), password="not-the-password"), sign_in(browser(jm), name="Nobody")
    assert (a.status_code, a.get_json()) == (b.status_code, b.get_json()) == (401, {"error": "Wrong name or password."})
    assert not a.headers.getlist("Set-Cookie") and sql(jm, "SELECT COUNT(*) FROM signin_sessions") == [(0,)]


def test_a_sign_in_before_any_account_makes_no_tables(jm):
    r = sign_in(browser(jm))
    assert r.status_code == 401
    assert not sql(jm, "SELECT name FROM sqlite_master WHERE name LIKE 'signin%'")


def test_five_wrong_tries_pause(jm, S, monkeypatch):
    add(jm, S)
    add(jm, S, "Lee")
    clock = [1000.0]
    monkeypatch.setattr(S.time, "monotonic", lambda: clock[0])
    c = browser(jm)
    for _ in range(5):
        assert sign_in(c, password="wrong-wrong").status_code == 401
    r = sign_in(c, "KIM")                                                 # right password, still paused
    assert r.status_code == 429 and "5 minutes" in r.get_json()["error"]
    assert sign_in(c, "Lee").status_code == 200                           # another name from here
    assert sign_in(browser(jm, "10.0.0.9")).status_code == 200            # the same name from another PC
    clock[0] += 299
    assert sign_in(c).status_code == 429
    clock[0] += 2
    assert sign_in(c).status_code == 200
    for _ in range(4):
        sign_in(c, password="wrong-wrong")
    assert sign_in(c).status_code == 200                                  # signing in starts the count again
    for _ in range(4):
        assert sign_in(c, password="wrong-wrong").status_code == 401


def test_reset_or_remove_ends_sessions(jm, S):
    add(jm, S)
    add(jm, S, "Lee")
    kim, lee = browser(jm), browser(jm)
    sign_in(kim, keep=True), sign_in(lee, "Lee")
    add(jm, S, "kim", OTHER)                                              # a reset, however the name is typed
    assert (me(kim), me(lee)) == (None, "Lee")
    assert sign_in(browser(jm)).status_code == 401
    assert sign_in(kim, password=OTHER).status_code == 200
    with jm.db.connect() as conn:
        assert S.users(conn) == ["Kim", "Lee"]
        assert S.remove(conn, "KIM") and not S.remove(conn, "KIM")
        conn.commit()
        assert S.users(conn) == ["Lee"]
    assert (me(kim), me(lee)) == (None, "Lee")
    assert sign_in(browser(jm), password=OTHER).status_code == 401


@pytest.mark.parametrize("change", ["reset", "removed"])
def test_an_account_changed_while_its_password_is_checked_gets_no_session(jm, S, monkeypatch, change):
    add(jm, S)
    real = S.check

    def check_then_change(conn, name, password):
        user = real(conn, name, password)
        if change == "reset":
            add(jm, S, "Kim", OTHER)
        else:
            with jm.db.connect() as other:
                S.remove(other, "Kim")
                other.commit()
        return user

    monkeypatch.setattr(S, "check", check_then_change)
    c = browser(jm)
    r = sign_in(c)
    assert r.status_code == 401 and not r.headers.getlist("Set-Cookie")
    assert sql(jm, "SELECT COUNT(*) FROM signin_sessions") == [(0,)]


@pytest.mark.parametrize("name,password", [("Kim\ud800", PASSWORD), ("Kim", "\ud800" * 8), ("\udfff", "\udfff")])
def test_text_that_is_not_text_is_just_wrong(jm, S, name, password):
    add(jm, S)
    r = sign_in(browser(jm), name, password)
    assert (r.status_code, r.get_json()) == (401, {"error": "Wrong name or password."})


def test_expired_session(jm, S):
    add(jm, S)
    c = browser(jm)
    sign_in(c, keep=True)
    sql(jm, "UPDATE signin_sessions SET expires_at='2020-01-01 00:00:00'")
    assert me(c) is None


def test_short_passwords_and_blank_names_are_refused(jm, S):
    with jm.db.connect() as conn:
        for name, password in (("Kim", "seven77"), ("  ", PASSWORD), ("x" * 41, PASSWORD)):
            with pytest.raises(ValueError):
                S.set_password(conn, name, password)


def test_require_signin(jm, S):
    add(jm, S)
    guarded = jm.app.require_signin(lambda: "in")
    with jm.app.app.test_request_context("/"):
        response, code = guarded()
        assert code == 401 and response.get_json() == {"error": "Sign in first."} and jm.app.signed_in() is None
    c = browser(jm)
    sign_in(c)
    token = c.get_cookie(cookie_name(jm)).value
    with jm.app.app.test_request_context("/", headers={"Cookie": f"{cookie_name(jm)}={token}"}):
        assert jm.app.signed_in() == "Kim" and guarded() == "in"


def test_nothing_else_needs_signin(jm, S):
    add(jm, S)
    job = jm.job(1)["job"]["id"]
    c = browser(jm)
    for url in ("/", "/floor", "/rewind", "/api/meta", "/api/jobs", f"/api/jobs/{job}", "/api/activity", "/api/stamp", "/api/me"):
        assert c.get(url).status_code == 200, url
    assert c.patch(f"/api/jobs/{job}", json={"notes": "no sign-in"}).status_code == 200


def test_restore_keeps_current_accounts(jm, S):
    add(jm, S, "Kim")
    add(jm, S, "Lee")
    c = browser(jm)
    sign_in(c, keep=True)
    backup = jm.app.make_backup()
    assert backup["success"], backup
    add(jm, S, "Kim", OTHER)                                              # reset, removed and added since
    with jm.db.connect() as conn:
        S.remove(conn, "Lee")
        conn.commit()
    add(jm, S, "Ash")
    RB = jm.restore()
    RB.app_is_running = lambda: False
    RB.apply_restore(os.path.join(jm.backups, backup["file"]), keep=False)
    with jm.db.connect() as conn:
        assert S.users(conn) == ["Ash", "Kim"]
        assert S.check(conn, "Kim", OTHER) == "Kim" and S.check(conn, "Kim", PASSWORD) is None
    assert sql(jm, "SELECT COUNT(*) FROM signin_sessions") == [(0,)] and me(c) is None


def test_restore_onto_a_new_pc_brings_the_accounts_but_no_sessions(jm, S):
    add(jm, S)
    c = browser(jm)
    sign_in(c, keep=True)
    backup = jm.app.make_backup()
    for end in ("", "-wal", "-shm"):
        if os.path.exists(jm.config.DB_PATH + end):
            os.remove(jm.config.DB_PATH + end)
    jm.app.init_db(create=True)
    RB = jm.restore()
    RB.app_is_running = lambda: False
    RB.apply_restore(os.path.join(jm.backups, backup["file"]), allow_unverified=True)
    with jm.db.connect() as conn:
        assert S.users(conn) == ["Kim"]
    assert me(c) is None


def test_the_users_tool(jm, S, capsys):
    U = mod(jm, "tools.users")

    def typed(*answers):
        left = list(answers)
        return lambda prompt="": left.pop(0)

    assert U.main(["add", "Kim"], ask=typed(PASSWORD, PASSWORD)) == 0
    assert U.main(["add", "Lee"], ask=typed(PASSWORD, OTHER)) == 1        # typed differently the second time
    assert U.main(["add", "Lee"], ask=typed("short", "short")) == 1
    capsys.readouterr()
    assert U.main(["list"]) == 0
    assert capsys.readouterr().out.split() == ["Kim"]
    assert U.main([], reply=typed("add", "Lee"), ask=typed(OTHER, OTHER)) == 0      # what users.bat does
    assert U.main(["remove", "kim"]) == 0 and U.main(["remove", "kim"]) == 1
    with jm.db.connect() as conn:
        assert S.users(conn) == ["Lee"]
    assert U.main(["rename", "Lee"]) == 1


def test_the_users_tool_never_makes_a_database(jm):
    U = mod(jm, "tools.users")
    for end in ("", "-wal", "-shm"):
        if os.path.exists(jm.config.DB_PATH + end):
            os.remove(jm.config.DB_PATH + end)
    assert U.main(["list"]) == 1 and not os.path.exists(jm.config.DB_PATH)


# ── backup files are never served (they hold the database) ──────────────────
def backup_folder(jm, path):
    sql(jm, "INSERT OR REPLACE INTO app_settings (key, value) VALUES ('backup_dir', ?)", str(path))


def test_backups_put_in_a_job_folder_cannot_be_downloaded(jm, tmp_path):
    c, job = browser(jm), jm.job(1)["job"]["id"]
    folder = tmp_path / "older job root" / "T1"            # a job folder outside today's job folders
    folder.mkdir(parents=True)
    sql(jm, "UPDATE jobs SET folder_path=? WHERE id=?", str(folder), job)
    assert c.post("/api/settings", json={"backup_dir": str(folder)}).status_code == 200
    r = c.post("/api/backups")
    assert r.status_code == 200, r.get_json()
    name = r.get_json()["file"]
    assert (folder / name).is_file()
    assert c.get(f"/api/jobs/{job}/file/{name}").status_code == 404
    for other in ("BACKUP_x.ZIP", "Failed_Backup_x.Zip", "failed_backup_x.zip", ".backup_x.zip.part"):
        (folder / other).write_bytes(b"PK")
        assert c.get(f"/api/jobs/{job}/file/{other}").status_code == 404, other
    (folder / "art.zip").write_bytes(b"PK")
    with c.get(f"/api/jobs/{job}/file/art.zip") as r:      # any other zip still downloads
        assert r.status_code == 200


def test_backup_folder_cannot_be_inside_the_job_folders(jm):
    c, job = browser(jm), jm.job(1)["job"]["id"]
    folder = sql(jm, "SELECT folder_path FROM jobs WHERE id=?", job)[0][0]
    for inside in (jm.customers, folder, os.path.join(folder, "new", "..", "Proof")):
        r = c.post("/api/settings", json={"backup_dir": str(inside)})
        assert r.status_code == 400 and "job folders" in r.get_json()["error"], inside
    stored = sql(jm, "SELECT value FROM app_settings WHERE key='backup_dir'")
    assert stored and "customers" not in os.path.relpath(stored[0][0], jm.root)       # nothing was saved
    assert c.post("/api/settings", json={"backup_dir": str(jm.customers) + " backups"}).status_code == 200   # beside it is fine
    backup_folder(jm, folder)                              # set before this was refused: other settings still save
    assert c.post("/api/settings", json={"backup_dir": folder, "default_overage_pct": 3}).status_code == 200


def test_backups_put_in_static_cannot_be_downloaded(jm):
    c = browser(jm)
    static = jm.app.app.static_folder
    assert os.path.realpath(static).startswith(os.path.realpath(jm.root))
    assert c.post("/api/settings", json={"backup_dir": static}).status_code == 200
    name = c.post("/api/backups").get_json()["file"]
    assert os.path.isfile(os.path.join(static, name))
    assert c.get(f"/static/{name}").status_code == 404

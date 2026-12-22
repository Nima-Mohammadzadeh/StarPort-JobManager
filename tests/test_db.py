"""db.py: the one way to open the app database. A connection opened with db.connect()
is always closed, and an error rolls back whatever was not committed."""
import sqlite3

import pytest


def _closed(conn):
    try:
        conn.execute("SELECT 1")
    except sqlite3.ProgrammingError:
        return True
    return False


def test_connection_is_closed_after_a_normal_exit(jm):
    with jm.db.connect() as conn:
        assert conn.execute("SELECT 1").fetchone()[0] == 1
    assert _closed(conn)


def test_connection_is_closed_after_an_early_return(jm):
    seen = []

    def handler():
        with jm.db.connect() as conn:
            seen.append(conn)
            return "early"

    assert handler() == "early"
    assert _closed(seen[0])


def test_error_closes_the_connection_and_rolls_back(jm):
    seen = []
    with pytest.raises(RuntimeError):
        with jm.db.connect() as conn:
            seen.append(conn)
            conn.execute("INSERT INTO app_settings (key, value) VALUES ('probe', 'x')")
            raise RuntimeError("boom")
    assert _closed(seen[0])
    with jm.db.connect() as conn:
        assert conn.execute("SELECT 1 FROM app_settings WHERE key='probe'").fetchone() is None


def test_a_damaged_database_does_not_leave_a_connection_open(jm, monkeypatch):
    with open(jm.config.DB_PATH, "r+b") as fh:
        fh.write(b"this is not sqlite" * 50)
    seen, real = [], sqlite3.connect
    monkeypatch.setattr(sqlite3, "connect", lambda *a, **k: seen.append(real(*a, **k)) or seen[-1])
    with pytest.raises(sqlite3.DatabaseError):
        jm.db.open()
    assert len(seen) == 1 and _closed(seen[0])


def test_nothing_is_saved_without_an_explicit_commit(jm):
    with jm.db.connect() as conn:
        conn.execute("INSERT INTO app_settings (key, value) VALUES ('probe', 'x')")
    with jm.db.connect() as conn:
        assert conn.execute("SELECT 1 FROM app_settings WHERE key='probe'").fetchone() is None


def test_committed_work_is_kept(jm):
    with jm.db.connect() as conn:
        conn.execute("INSERT INTO app_settings (key, value) VALUES ('probe', 'x')")
        conn.commit()
    with jm.db.connect() as conn:
        assert conn.execute("SELECT value FROM app_settings WHERE key='probe'").fetchone()[0] == "x"


def test_every_module_gets_the_same_kind_of_connection(jm):
    """Rows by name, foreign keys enforced, WAL: the same for the app and the serial modules."""
    for opener in (jm.db.open, jm.app.get_db):
        conn = opener()
        try:
            assert conn.row_factory is sqlite3.Row
            assert conn.execute("PRAGMA foreign_keys").fetchone()[0] == 1
            assert conn.execute("PRAGMA journal_mode").fetchone()[0] == "wal"
        finally:
            conn.close()


def test_no_private_copies_of_the_opener_remain(jm):
    assert not hasattr(jm.SS, "_db")
    assert not hasattr(jm.SHEETS, "_db")


def test_app_code_never_opens_a_connection_it_has_to_close_by_hand(jm):
    """Guard for new code: use `with DB.connect() as conn:`. get_db() is only for tests and scripts."""
    import os
    import re
    src = open(os.path.join(jm.root, "app.py"), encoding="utf-8").read()
    assert not re.findall(r"=\s*get_db\(\)", src)
    assert "sqlite3.connect(" not in src

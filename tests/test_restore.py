"""T3: restore tool. Serial numbers and job numbers never go backwards; keep/drop is asked
only when there is work since the backup."""
import os
import shutil
import sqlite3

import pytest


def _zip(jm):
    r = jm.app.make_backup()
    assert r["success"], r
    return os.path.join(jm.backups, r["file"])


def _jobs(jm):
    c = sqlite3.connect(jm.config.DB_PATH)
    try:
        return {r[0] for r in c.execute("SELECT job_number FROM jobs")}
    finally:
        c.close()


def _all_next(jm, RB):
    c = sqlite3.connect(jm.config.DB_PATH)
    try:
        return RB.next_starts(RB._all_upcs(c))
    finally:
        c.close()                                # left open, it locks the database file on Windows


@pytest.fixture
def RB(jm):
    rb = jm.restore()
    rb.app_is_running = lambda: False
    return rb


def test_no_question_when_nothing_changed(jm, RB):
    jm.job(1); jm.ranges(count=5)
    z = _zip(jm)
    plan = RB.plan_restore(z)
    assert plan["check"]["ok"] and not plan["conflict"]
    asked = []
    r = RB.apply_restore(z, ask=lambda p: asked.append(1) or True)
    assert asked == [] and r["serials_went_back"] == {}


def test_work_since_backup_requires_a_choice(jm, RB):
    jm.job(1)
    z = _zip(jm)
    jm.job(2)
    plan = RB.plan_restore(z)
    assert plan["conflict"] and [j["job_number"] for j in plan["new_jobs"]] == ["JOB-0002"]
    with pytest.raises(RB.RestoreError, match="keep-new-work"):
        RB.apply_restore(z)                       # no answer given, no terminal: refuse, change nothing
    assert _jobs(jm) == {"JOB-0001", "JOB-0002"}
    assert not any(d.startswith("restore_safety_") for d in os.listdir(jm.root))


def test_drop_old_backup_never_lowers_any_serial(jm, RB):
    jm.job(1); jm.ranges(count=40)
    z = _zip(jm)
    jm.job(2, upc=jm.upc(1)); jm.ranges(count=40)          # more serials after the backup
    before = _all_next(jm, RB)
    lines_before = {u: jm.R.read_records(u) for u in before}
    r = RB.apply_restore(z, keep=False)
    after = _all_next(jm, RB)
    for u, recs in lines_before.items():                     # no registry line is ever lost
        now = {(x["job_number"], x["start"]) for x in jm.R.read_records(u)}
        assert {(x["job_number"], x["start"]) for x in recs} <= now, u
    assert all(after[u] >= before[u] for u in before)
    assert r["serials_went_back"] == {}
    assert _jobs(jm) == {"JOB-0001"}                         # the new job was dropped...
    c = sqlite3.connect(jm.config.DB_PATH)
    assert c.execute("SELECT COUNT(*) FROM serial_allocations WHERE job_number='JOB-0002'").fetchone()[0] == 1
    c.close()                                                # ...but its serials stay used
    jm.load()
    new = jm.job(3)
    assert new["job_number"] == "JOB-0003"                   # and its job number is never reused


def test_keep_brings_new_and_changed_work_into_the_restored_database(jm, RB):
    a = jm.job(1)
    z = _zip(jm)
    with jm.app.app.test_request_context():
        jm.app._set_rolls(a["job"]["id"], [1, 2], "complete", "Nima")   # change after the backup
    jm.job(2)
    r = RB.apply_restore(z, keep=True)
    assert set(r["kept_jobs"]) == {"JOB-0001", "JOB-0002"}
    c = sqlite3.connect(jm.config.DB_PATH)
    done = c.execute("SELECT COUNT(*) FROM job_rolls r JOIN jobs j ON j.id=r.job_id "
                     "WHERE j.job_number='JOB-0001' AND r.status='complete'").fetchone()[0]
    rolls2 = c.execute("SELECT COUNT(*) FROM job_rolls r JOIN jobs j ON j.id=r.job_id "
                       "WHERE j.job_number='JOB-0002'").fetchone()[0]
    c.close()
    assert done == 2 and rolls2 == 3


def test_lost_registry_and_database_come_back_from_the_zip(jm, RB):
    jm.job(1); jm.ranges(count=25)
    z = _zip(jm)
    expected = _all_next(jm, RB)
    shutil.rmtree(jm.config.SERIAL_REGISTRY_DIR)
    for ext in ("", "-wal", "-shm"):
        if os.path.exists(jm.config.DB_PATH + ext):
            os.remove(jm.config.DB_PATH + ext)
    r = RB.apply_restore(z)
    assert r["registry"]["copied"] == 26
    assert _all_next(jm, RB) == expected
    assert _jobs(jm) == {"JOB-0001"}


def test_damaged_database_is_replaced(jm, RB):
    jm.job(1)
    z = _zip(jm)
    with open(jm.config.DB_PATH, "r+b") as fh:
        fh.seek(0); fh.write(b"this is not sqlite" * 50)
    for ext in ("-wal", "-shm"):
        if os.path.exists(jm.config.DB_PATH + ext):
            os.remove(jm.config.DB_PATH + ext)
    plan = RB.plan_restore(z)
    assert not plan["current_readable"] and not plan["conflict"]
    RB.apply_restore(z)
    assert _jobs(jm) == {"JOB-0001"}


@pytest.fixture
def opened(monkeypatch):
    """Every connection opened during the test."""
    seen, real = [], sqlite3.connect

    def connect(*a, **k):
        seen.append(real(*a, **k))
        return seen[-1]
    monkeypatch.setattr(sqlite3, "connect", connect)
    return seen


def _open(conns):
    def is_open(c):
        try:
            c.total_changes
            return True
        except sqlite3.ProgrammingError:
            return False
    return [c for c in conns if is_open(c)]


def _damage(jm, at):
    """Leave the database as a crash would: part of the file overwritten, and the newest work only in local.db-wal."""
    db = jm.config.DB_PATH
    c = sqlite3.connect(db)
    c.execute("PRAGMA wal_checkpoint(TRUNCATE)")
    c.execute("INSERT INTO app_settings (key, value) VALUES ('probe', 'only in the wal')")
    c.commit()
    with open(db, "rb") as fh:
        main = bytearray(fh.read())
    with open(db + "-wal", "rb") as fh:
        wal = fh.read()
    c.close()
    assert wal
    junk = b"this is not sqlite" * 300
    main[at:at + len(junk)] = junk
    for ext, data in (("", bytes(main)), ("-wal", wal)):
        with open(db + ext, "wb") as fh:
            fh.write(data)
    return bytes(main), wal


def _files(folder):
    out = []
    for ext in ("", "-wal"):
        with open(os.path.join(folder, "local.db" + ext), "rb") as fh:
            out.append(fh.read())
    return tuple(out)


@pytest.mark.parametrize("at", [0, 4096], ids=["header", "inside"])
def test_a_damaged_database_is_saved_untouched_and_nothing_stays_open(jm, RB, opened, at):
    """An open connection locks the file on Windows. Closing a normal one is no better: SQLite then folds
    local.db-wal into the damaged file and deletes it, before the safety copy is made."""
    jm.job(1)
    z = _zip(jm)
    damaged = _damage(jm, at)
    opened.clear()
    assert not RB.plan_restore(z)["current_readable"]
    assert _open(opened) == []
    assert _files(jm.root) == damaged                        # the preview changes nothing
    r = RB.apply_restore(z)
    assert _open(opened) == []
    assert _files(r["safety_copy"]) == damaged
    assert _jobs(jm) == {"JOB-0001"}


def test_a_failed_restore_leaves_nothing_open(jm, RB, opened, monkeypatch):
    jm.job(1)
    z = _zip(jm)

    def boom(conn):
        raise sqlite3.OperationalError("boom")
    monkeypatch.setattr(RB.HOLDS, "init_schema", boom)
    opened.clear()
    with pytest.raises(sqlite3.OperationalError, match="boom"):
        RB.apply_restore(z)
    assert _open(opened) == []


def test_a_database_with_a_write_cut_short_is_not_called_damaged(jm, RB, tmp_path):
    live, crashed = str(tmp_path / "live.db"), str(tmp_path / "crashed.db")
    c = sqlite3.connect(live)
    c.execute("CREATE TABLE jobs (id INTEGER PRIMARY KEY, x)")
    c.executemany("INSERT INTO jobs (x) VALUES (?)", [("old" * 100,)] * 500)
    c.commit()
    c.execute("PRAGMA cache_size=5")                         # so the unfinished write reaches the file
    c.execute("UPDATE jobs SET x = ?", ("new" * 100,))
    for ext in ("", "-journal"):
        shutil.copy2(live + ext, crashed + ext)
    c.rollback(); c.close()
    assert RB._db_readable(crashed)


def test_looking_at_a_database_works_for_any_folder_name(jm, RB, tmp_path):
    folder = tmp_path / "50% off #1 & more"
    folder.mkdir()
    db = str(folder / "local.db")
    shutil.copy2(jm.config.DB_PATH, db)
    assert RB._db_readable(db)


def test_refuses_while_app_is_running(jm, RB):
    jm.job(1)
    z = _zip(jm)
    RB.app_is_running = lambda: True
    with pytest.raises(RB.RestoreError, match="running"):
        RB.apply_restore(z)


def test_refuses_a_backup_that_fails_its_check(jm, RB, tmp_path):
    jm.ranges(count=3)
    z = _zip(jm)
    import zipfile
    bad = str(tmp_path / "bad.zip")
    with zipfile.ZipFile(z) as zin, zipfile.ZipFile(bad, "w") as zout:
        for n in zin.namelist():
            if n != f"serial_registry/{jm.upc(1000)}.txt":
                zout.writestr(n, zin.read(n))
    with pytest.raises(RB.RestoreError, match="failed its check"):
        RB.apply_restore(bad)


def test_safety_copy_and_log_are_written(jm, RB):
    jm.job(1)
    z = _zip(jm)
    jm.job(2)
    r = RB.apply_restore(z, keep=False)
    s = r["safety_copy"]
    assert os.path.isfile(os.path.join(s, "local.db"))
    assert os.path.isdir(os.path.join(s, "serial_registry"))
    log = open(os.path.join(s, "restore_log.txt")).read()
    assert "JOB-0002" in log


def test_running_twice_is_safe(jm, RB):
    jm.job(1); jm.ranges(count=5)
    z = _zip(jm)
    RB.apply_restore(z)
    first = _all_next(jm, RB)
    r = RB.apply_restore(z)
    assert _all_next(jm, RB) == first and r["registry"]["merged"] == 0


def test_preview_changes_nothing(jm, RB, capsys):
    jm.job(1)
    z = _zip(jm)
    jm.job(2)
    assert RB.main([z]) == 0
    assert "Preview only" in capsys.readouterr().out
    assert _jobs(jm) == {"JOB-0001", "JOB-0002"}


def test_restore_keeps_reprints(jm, RB):
    job = jm.job(1)["job"]
    with jm.db.connect() as c:
        rid = c.execute("INSERT INTO reprint_requests (job_id, seq, status, created_by, created_at, sent_by) "
                        "VALUES (?, 1, 'ready', 'Dana', '2026-12-22 10:00:00', 'Dana')", (job["id"],)).lastrowid
        c.execute("INSERT INTO reprint_items (request_id, uid, roll_number, serial_from, serial_to, marked_by, marked_at) "
                  "VALUES (?, 'u1', 1, 5, 7, 'Dana', '2026-12-22 10:00:00')", (rid,))
        c.execute("UPDATE job_rolls SET rewound_at='2026-12-22 11:00:00', rewound_by='Dana' WHERE roll_number=1")
        c.commit()
    z = _zip(jm)
    with jm.db.connect() as c:
        c.execute("DELETE FROM reprint_requests")
        c.execute("UPDATE job_rolls SET rewound_at=NULL, rewound_by=NULL")
        c.commit()
    RB.apply_restore(z, keep=False)
    with jm.db.connect() as c:
        assert [tuple(r) for r in c.execute("SELECT job_id, seq, status, sent_by FROM reprint_requests")] == \
            [(job["id"], 1, "ready", "Dana")]
        assert [tuple(r) for r in c.execute("SELECT uid, serial_from, serial_to FROM reprint_items")] == [("u1", 5, 7)]
        assert tuple(c.execute("SELECT rewound_at, rewound_by FROM job_rolls WHERE roll_number=1").fetchone()) == \
            ("2026-12-22 11:00:00", "Dana")


def test_restoring_a_version_12_backup_adds_the_reprint_tables(jm, RB):
    jm.job(1)
    with jm.db.connect() as c:
        for s in ("DROP TABLE reprint_items", "DROP TABLE reprint_requests",
                  "ALTER TABLE job_rolls DROP COLUMN rewound_at", "ALTER TABLE job_rolls DROP COLUMN rewound_by",
                  "DELETE FROM _meta WHERE key='db_id'", "PRAGMA user_version=12"):
            c.execute(s)
        c.commit()
    z = _zip(jm)
    RB.apply_restore(z)
    with jm.db.connect() as c:           # before the app's own upgrade: the restore tool added them
        assert c.execute("SELECT COUNT(*) FROM reprint_requests").fetchone()[0] == 0
        assert c.execute("SELECT COUNT(*) FROM reprint_items").fetchone()[0] == 0
        assert {"rewound_at", "rewound_by"} <= {r[1] for r in c.execute("PRAGMA table_info(job_rolls)")}
        assert c.execute("SELECT value FROM _meta WHERE key='db_id'").fetchone()
    jm.app.init_db()
    assert _jobs(jm) == {"JOB-0001"}

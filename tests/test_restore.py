"""T3: restore tool. Serial numbers and job numbers never go backwards; keep/drop is asked
only when there is work since the backup."""
import os
import shutil
import sqlite3

import pytest

from test_reprints import Desk, _db_id, _on_disk, _sent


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


def _rewind_state(jm):
    """Every job's rewind data, without the row IDs: they may change in a restore, the rest may not."""
    def rows(sql, *a):
        return [{k: v for k, v in dict(r).items() if k not in ("id", "job_id", "request_id")} for r in c.execute(sql, a)]

    with jm.db.connect() as c:
        assert c.execute("PRAGMA foreign_key_check").fetchall() == []       # every item still has its request
        return {number: {
            "rolls": rows("SELECT roll_number, rewound_at, rewound_by, resets FROM job_rolls WHERE job_id=? ORDER BY roll_number", jid),
            "requests": [rows("SELECT * FROM reprint_requests WHERE id=?", rid)
                         + rows("SELECT * FROM reprint_items WHERE request_id=? ORDER BY id", rid)
                         for rid, in c.execute("SELECT id FROM reprint_requests WHERE job_id=? ORDER BY id", (jid,)).fetchall()],
            "dropped": rows("SELECT * FROM reprint_dropped WHERE job_id=? ORDER BY uid", jid),
        } for jid, number in c.execute("SELECT id, job_number FROM jobs").fetchall()}


def _database_id(jm):
    with jm.db.connect() as c:
        return _db_id(c)


def _to_version_12(d):
    for s in ("DROP TABLE reprint_dropped", "DROP TABLE reprint_items", "DROP TABLE reprint_requests",
              "ALTER TABLE job_rolls DROP COLUMN rewound_at", "ALTER TABLE job_rolls DROP COLUMN rewound_by",
              "ALTER TABLE job_rolls DROP COLUMN resets", "DELETE FROM _meta WHERE key='db_id'", "PRAGMA user_version=12"):
        d.sql(s)


def _to_first_13(d):
    """Version 13 as it was before removed marks and resets were kept."""
    d.sql("DROP TABLE reprint_dropped")
    d.sql("ALTER TABLE job_rolls DROP COLUMN resets")


def _upgrade(jm):
    with jm.db.connect() as c:
        jm.app.REPRINTS.init_schema(c)
        c.commit()


def test_rewind_work_counts_as_new_work(jm, RB):
    d = Desk(jm)
    jm.job(2)
    sent = _sent(d, (1, 1), (1, 2))["id"]
    d.mark("draft", 5)
    d.mark("gone", 6)
    assert d.remove("gone").status_code == 200
    z = _zip(jm)
    # Straight into the database, one thing at a time: the app also touches the job's updated_at.
    changes = {
        "finished": ("UPDATE job_rolls SET rewound_at='2026-12-22 11:00:00' WHERE job_id=1 AND roll_number=1",
                     "UPDATE job_rolls SET rewound_at=NULL"),
        "finished by": ("UPDATE job_rolls SET rewound_by='Dana' WHERE job_id=1 AND roll_number=1",
                        "UPDATE job_rolls SET rewound_by=NULL"),
        "reset": ("UPDATE job_rolls SET resets=1 WHERE job_id=1 AND roll_number=1", "UPDATE job_rolls SET resets=0"),
        "marked": ("INSERT INTO reprint_items (request_id, uid, roll_number, serial_from, serial_to, marked_by, marked_at) "
                   "SELECT id, 'new', 1, 5, 5, 'Dana', '2026-12-22 10:00:00' FROM reprint_requests WHERE status='draft'",
                   "DELETE FROM reprint_items WHERE uid='new'"),
        "reason": ("UPDATE reprint_items SET reason='Damaged' WHERE uid='draft'", "UPDATE reprint_items SET reason=NULL"),
        "sent": ("UPDATE reprint_requests SET seq=2, status='building' WHERE status='draft'",
                 "UPDATE reprint_requests SET seq=NULL, status='draft' WHERE seq=2"),
        "ready": (f"UPDATE reprint_requests SET files='[\"a.xlsx\"]' WHERE id={sent}", "UPDATE reprint_requests SET files=NULL"),
        "printed": (f"UPDATE reprint_requests SET printed_by='Pat' WHERE id={sent}", "UPDATE reprint_requests SET printed_by=NULL"),
        "removed": ("INSERT INTO reprint_dropped VALUES ('other', 1, 1, 'removed', '2026-12-22 10:00:00')",
                    "DELETE FROM reprint_dropped WHERE uid='other'"),
    }
    listed = {}
    for what, (change, undo) in changes.items():
        d.sql(change)
        listed[what] = [j["job_number"] for j in RB.plan_restore(z)["changed_jobs"]]
        d.sql(undo)
    assert listed == {what: ["JOB-0001"] for what in changes}
    c = sqlite3.connect(jm.config.DB_PATH)                    # a plain connection: foreign keys aren't checked between the steps
    c.execute("UPDATE reprint_items SET id=100-id, request_id=100-request_id")
    c.execute("UPDATE reprint_requests SET id=100-id")
    c.commit(); c.close()
    assert not RB.plan_restore(z)["conflict"]                 # other row IDs and another order: the same work


def test_keep_new_work_keeps_reprints(jm, RB):
    d, same = Desk(jm), Desk(jm, 2)                           # nothing happens to job 2 after the backup
    _sent(same, (1, 1), (2, 3), who="Pat")
    assert jm.app.build_reprints() == 1
    same.mark("same", 9, who="Pat")
    same.mark("same-gone", 10, who="Pat")
    assert same.remove("same-gone", who="Pat").status_code == 200
    untouched = lambda: (same.requests(), _on_disk(same), d.sql("SELECT * FROM reprint_dropped WHERE job_id=?", same.id))
    unchanged = untouched()
    first = _sent(d, (1, 1), (2, 1))["id"]
    second = _sent(d, (1, 3), (3, 2))["id"]
    d.mark("u1", 5)
    z = _zip(jm)
    d.sql("UPDATE _meta SET value='the-current-one' WHERE key='db_id'")
    d.db_id = "the-current-one"

    new = Desk(jm, 3)
    assert jm.app.build_reprints() == 2
    assert d.client.post(f"/api/reprints/{first}/printed", json={"operator": "Pat"}).status_code == 200
    d.sql("UPDATE reprint_requests SET status='failed', error='No.' WHERE id=?", second)
    d.mark("u2", 7, to=9, reason="Damaged")
    d.mark("lee", 8, roll=2, who="Lee")
    assert d.remove("u1").status_code == 200
    for roll, body in ((4, {"status": "running"}), (4, {"status": "pending"})):
        assert d.client.post(f"/api/jobs/{d.id}/rolls/{roll}", json={**body, "operator": "Sam"}).status_code == 200
    for who, roll in (("Dana", 1), ("Lee", 2)):
        r = d.client.post(f"/api/jobs/{d.id}/rolls/{roll}/rewound", json={"operator": who, "not_done_ok": True})
        assert r.status_code == 200, r.get_json()
    _sent(new, (1, 4), who="Ana")
    assert jm.app.build_reprints() == 1
    building = _sent(new, (2, 4), (2, 6), who="Ana")
    new.mark("n1", 1)
    new.mark("n2", 2)
    assert new.remove("n1").status_code == 200

    before, files = _rewind_state(jm), (_on_disk(d), _on_disk(new))
    statuses = lambda job: [r[0]["status"] for r in before[job]["requests"]]
    assert (statuses("JOB-0001"), statuses("JOB-0003")) == (["printed", "failed", "draft", "draft"], ["ready", "building", "draft"])
    assert set(RB.apply_restore(z, keep=True)["kept_jobs"]) == {"JOB-0001", "JOB-0003"}
    old_row, new.id = new.id, d.sql("SELECT id FROM jobs WHERE job_number='JOB-0003'")[0][0]
    assert new.id != old_row
    assert _rewind_state(jm) == before and (_on_disk(d), _on_disk(new)) == files
    assert untouched() == unchanged                           # its row IDs too
    assert _database_id(jm) == "the-current-one"
    assert jm.app.build_reprints() == 1                       # what was still building is built
    assert d.sql("SELECT status FROM reprint_requests WHERE seq=? AND created_by='Ana'", building["seq"]) == [("ready",)]


def _owners(jm):
    """What each request ID and each job ID stands for."""
    with jm.db.connect() as c:
        return (dict(c.execute("SELECT q.id, j.job_number || ' reprint ' || q.seq FROM reprint_requests q "
                               "JOIN jobs j ON j.id=q.job_id").fetchall()),
                dict(c.execute("SELECT id, job_number FROM jobs").fetchall()))


def test_keep_never_gives_an_id_to_something_else(jm, RB):
    """A page opened before the restore still has the old IDs: they may be gone, but never mean something else."""
    one, two = Desk(jm), Desk(jm, 2)
    ids = [_sent(one, (1, 1))["id"], _sent(two, (1, 1), who="Lee")["id"], _sent(two, (1, 2), who="Lee")["id"]]
    z = _zip(jm)
    ids += [_sent(two, (1, 3), who="Lee")["id"], _sent(one, (1, 2))["id"]]
    assert ids == [1, 2, 3, 4, 5]
    gone = jm.job(3)["job"]["id"]
    jm.job(4)
    requests, jobs = _owners(jm)
    assert one.client.delete(f"/api/jobs/{gone}").status_code == 200
    RB.apply_restore(z, keep=True)
    requests_now, jobs_now = _owners(jm)
    assert sorted(requests_now.values()) == sorted(requests.values())
    assert {i: requests_now[i] for i in requests if i in requests_now}.items() <= requests.items()
    assert {i: jobs_now[i] for i in jobs if i in jobs_now}.items() <= jobs.items()


@pytest.mark.parametrize("had_one", [True, False], ids=["requests in the backup", "never had a request"])
def test_drop_never_gives_out_a_dropped_id_again(jm, RB, had_one):
    d = Desk(jm)
    if had_one:
        _sent(d, (1, 1))
    z = _zip(jm)
    request, job = _sent(d, (1, 2))["id"], jm.job(2)["job"]["id"]
    RB.apply_restore(z, keep=False)
    d.db_id = _database_id(jm)
    assert _sent(d, (1, 3))["id"] > request
    assert jm.job(3)["job"]["id"] > job


def test_a_mark_is_never_doubled_by_a_restore(jm, RB):
    """The backup can have a mark ID on another job than the current database has it on."""
    d, other, deleted = Desk(jm), Desk(jm, 2), Desk(jm, 3)
    d.mark("a", 1)
    other.mark("b", 1)
    other.mark("c", 2)
    deleted.mark("e", 1)
    deleted.mark("f", 2)
    z = _zip(jm)
    assert d.client.delete(f"/api/jobs/{deleted.id}").status_code == 200
    d.sql("UPDATE reprint_items SET request_id=(SELECT request_id FROM reprint_items WHERE uid='a') WHERE uid='b'")
    d.mark("e", 3)
    d.sql("INSERT INTO reprint_dropped VALUES ('f', ?, 1, 'removed', '2026-12-22 10:00:00')", d.id)
    before = _rewind_state(jm)
    RB.apply_restore(z, keep=True)
    after = _rewind_state(jm)
    assert {n: after[n] for n in before} == before
    assert after["JOB-0003"]["requests"][0][1:] == []         # both its marks are on job 1 now


def test_drop_new_work_drops_reprints(jm, RB):
    d = Desk(jm)
    ready = _sent(d, (1, 1))["id"]
    assert jm.app.build_reprints() == 1
    d.mark("u1", 5)
    d.mark("u2", 6)
    assert d.remove("u2").status_code == 200
    at_backup, old_id = _rewind_state(jm), _database_id(jm)
    z = _zip(jm)
    assert d.client.post(f"/api/reprints/{ready}/printed", json={"operator": "Pat"}).status_code == 200
    assert d.remove("u1").status_code == 200
    d.mark("u3", 7, who="Lee")
    d.sql("UPDATE job_rolls SET rewound_at='2026-12-22 11:00:00', rewound_by='Dana', resets=2 WHERE roll_number=1")
    files = _on_disk(d)
    RB.apply_restore(z, keep=False)
    assert _rewind_state(jm) == at_backup and _on_disk(d) == files
    # A device may still hold a mark made on the dropped work: it must not match.
    assert _database_id(jm) != old_id
    r = d.post(d.body("u4", 9))
    assert r.status_code == 409 and "different Job Manager database" in r.get_json()["error"]


def test_restoring_a_version_12_backup(jm, RB):
    d = Desk(jm)
    _to_version_12(d)
    z = _zip(jm)
    _upgrade(jm)
    current = _database_id(jm)
    assert not RB.plan_restore(z)["conflict"]                 # the new columns and tables alone are not a change
    RB.apply_restore(z)
    assert _database_id(jm) == current
    d.sql("SELECT rewound_at, rewound_by, resets FROM job_rolls")      # before the app's own upgrade: the tool added them
    assert d.rows() == (0, 0) and d.sql("PRAGMA user_version") == [(12,)]
    jm.app.init_db()
    assert d.sql("PRAGMA user_version") == [(13,)] and _database_id(jm) == current
    assert _jobs(jm) == {"JOB-0001"}


def test_a_database_without_an_id_gets_a_new_one(jm, RB):
    d = Desk(jm)
    with_id, old_id = _zip(jm), _database_id(jm)
    _to_version_12(d)
    v12 = _zip(jm)
    RB.apply_restore(v12)                                     # version 12 on both sides
    made = _database_id(jm)
    assert made and made != old_id
    _to_version_12(d)
    RB.apply_restore(with_id)                                 # not the backup's: marks made after it may still be waiting
    assert _database_id(jm) not in (None, old_id, made)


def test_no_database_here_gives_a_new_database_id(jm, RB):
    """Marks made after the backup may still be on a device, and the work they belong to is gone."""
    jm.job(1)
    z, old_id = _zip(jm), _database_id(jm)
    for ext in ("", "-wal", "-shm"):
        if os.path.exists(jm.config.DB_PATH + ext):
            os.remove(jm.config.DB_PATH + ext)
    RB.apply_restore(z)
    assert _database_id(jm) not in (None, old_id)


def test_keep_new_work_with_older_databases(jm, RB):
    d = Desk(jm)
    jm.job(2)
    _to_first_13(d)
    first_13 = _zip(jm)
    _upgrade(jm)
    assert not RB.plan_restore(first_13)["conflict"]
    _to_version_12(d)
    v12 = _zip(jm)
    _upgrade(jm)
    d.db_id = _database_id(jm)
    _sent(d, (1, 1), (2, 1))
    d.sql("UPDATE job_rolls SET rewound_at='2026-12-22 11:00:00', rewound_by='Dana' WHERE job_id=? AND roll_number=1", d.id)
    expected = _rewind_state(jm)
    _to_first_13(d)                                           # the current database is the older one now
    for z in (first_13, v12):
        assert [j["job_number"] for j in RB.plan_restore(z)["changed_jobs"]] == ["JOB-0001"], z
    RB.apply_restore(v12, keep=True)
    assert _rewind_state(jm) == expected and _database_id(jm) == d.db_id

"""Rewound rolls (Finish on the rewind page), resetting a roll with marks, and what holds back archiving."""
import json
import os
import sqlite3
from datetime import datetime, timedelta

from test_reprints import Desk, _epcs, _folder, _now, _on_disk, _sent


def _finish(d, roll, who="Dana", job=None, **kw):
    return d.client.post(f"/api/jobs/{job or d.id}/rolls/{roll}/rewound", json={"operator": who, **kw})


def _roll(d, n, job=None):
    return next(r for r in d.client.get(f"/api/rewind/jobs/{job or d.id}").get_json()["rolls"]
                if r["roll_number"] == n)


def _set(d, roll, status, **kw):
    return d.client.post(f"/api/jobs/{d.id}/rolls/{roll}", json={"status": status, "operator": "Sam", **kw})


def _bulk(d, rolls, status, **kw):
    return d.client.post(f"/api/jobs/{d.id}/rolls/bulk",
                         json={"roll_numbers": rolls, "status": status, "operator": "Sam", **kw})


def _lines(d, kind="rewind"):
    return [m for m, in d.sql("SELECT message FROM activity WHERE job_id=? AND kind=? ORDER BY id", d.id, kind)]


def _stamp(d):
    return d.client.get("/api/stamp").get_json()["stamp"]


def test_finish_and_undo(jm):
    d = Desk(jm)
    assert _set(d, 1, "complete").status_code == 200
    for who in ("", "   "):
        assert _finish(d, 1, who).status_code == 400
    assert _finish(d, 99).status_code == 404
    before = _stamp(d)
    r = _finish(d, 1, "  Dana " + "x" * 60)
    assert r.status_code == 200, r.get_json()
    saved = _roll(d, 1)
    assert saved["rewound_by"] == ("Dana " + "x" * 60)[:40] and saved["rewound_at"]
    assert saved["status"] == "complete" and _stamp(d) != before
    d.sql("UPDATE job_rolls SET rewound_at='2026-01-01 08:00:00' WHERE job_id=? AND roll_number=1", d.id)
    assert _finish(d, 1, "Lee").status_code == 200                    # the first name and time are kept
    again = _roll(d, 1)
    assert (again["rewound_at"], again["rewound_by"]) == ("2026-01-01 08:00:00", saved["rewound_by"])
    assert len(_lines(d)) == 1
    for url in ("/api/jobs", "/api/floor", "/api/rewind/jobs"):
        (job,) = d.client.get(url).get_json()["jobs"]
        assert job["roll_rewound"] == 1, url
    assert d.client.get(f"/api/jobs/{d.id}").get_json()["rolls"][0]["rewound_by"] == saved["rewound_by"]

    before = _stamp(d)
    assert _finish(d, 1, "Lee", undo=True).status_code == 200
    undone = _roll(d, 1)
    assert (undone["rewound_at"], undone["rewound_by"], undone["status"]) == (None, None, "complete")
    assert len(_lines(d)) == 2 and _stamp(d) != before
    before = _stamp(d)
    assert _finish(d, 1, "Lee", undo=True).status_code == 200         # nothing to undo
    assert len(_lines(d)) == 2 and _stamp(d) == before

    d.sql("UPDATE jobs SET status='On Hold' WHERE id=?", d.id)
    assert _finish(d, 1).status_code == 200
    d.sql("UPDATE jobs SET status='Cancelled' WHERE id=?", d.id)
    r = _finish(d, 1, undo=True)
    assert r.status_code == 409 and "cancelled" in r.get_json()["error"]
    d.sql("UPDATE jobs SET status='In Progress' WHERE id=?", d.id)
    assert d.client.post(f"/api/jobs/{d.id}/archive", json={}).status_code == 200
    r = _finish(d, 2, not_done_ok=True)
    assert r.status_code == 409 and "archived" in r.get_json()["error"]
    (job,) = d.client.get("/api/archive").get_json()["jobs"]
    assert job["roll_rewound"] == 1


def test_finish_before_encoding_done(jm):
    d = Desk(jm)
    for n, status in ((1, None), (2, "running"), (3, "paused")):
        if status:
            assert _set(d, n, status).status_code == 200
        r = _finish(d, n)
        assert r.status_code == 409 and r.get_json()["not_done"] is True
        assert _roll(d, n)["rewound_at"] is None
        assert _finish(d, n, not_done_ok=True).status_code == 200
        assert _roll(d, n)["rewound_at"] and _roll(d, n)["status"] == (status or "pending")


def test_finish_any_job_type(jm):
    d = Desk(jm)
    for n, (customer, sheet) in enumerate((("GO2", "go2_rand"), ("CDO", "cdo_seq"))):
        res, code = jm.app.create_job({"customer": customer, "title": "Tag", "job_ticket": f"S{n}",
                                       "job_type": "special", "data_sheet": sheet, "quantity": 5, "lpr": 5})
        assert code == 201, res
        job = res["job"]["id"]
        assert _finish(d, 1, job=job, not_done_ok=True).status_code == 200
        assert _roll(d, 1, job=job)["rewound_by"] == "Dana"


def test_reopen(jm):
    d = Desk(jm)
    d.mark("u1", 4)
    for n in (1, 2, 3):
        assert _set(d, n, "complete").status_code == 200
        assert _finish(d, n).status_code == 200
    assert d.client.patch(f"/api/jobs/{d.id}", json={"status": "Complete", "finish_rolls": False}).status_code == 200
    assert _set(d, 1, "running").status_code == 200                   # no question: the marks stay
    assert _roll(d, 1)["rewound_at"] is None and _roll(d, 1)["rewound_by"] is None
    assert d.rows() == (1, 1) and _roll(d, 1)["bad_labels"] == 1
    cleared = _lines(d)[3:]
    assert len(cleared) == 1 and "roll 1" in cleared[0] and "cleared" in cleared[0]
    assert _bulk(d, [2, 3], "paused").status_code == 200              # any move off done, one line for both
    assert [_roll(d, n)["rewound_at"] for n in (2, 3)] == [None, None]
    cleared = _lines(d)[4:]
    assert len(cleared) == 1 and "rolls 2–3" in cleared[0]

    # A roll finished before encoding marked it done keeps the mark until it is reset.
    assert _finish(d, 4, not_done_ok=True).status_code == 200
    for status in ("running", "paused", "complete"):
        assert _set(d, 4, status).status_code == 200
        assert _roll(d, 4)["rewound_at"], status
    assert _finish(d, 5, not_done_ok=True).status_code == 200
    assert _set(d, 5, "pending").status_code == 200                   # reset while already not started
    assert _roll(d, 5)["rewound_at"] is None and "roll 5" in _lines(d)[-1]


def test_reset_asks(jm, monkeypatch, capsys):
    d = Desk(jm)
    ready_both = _sent(d, (1, 1), (1, 2), (2, 1))["id"]
    ready_one = _sent(d, (1, 2), who="Lee")["id"]
    printed = _sent(d, (1, 4), who="Pat")["id"]
    failed = _sent(d, (1, 3), (3, 1), who="Ana")["id"]
    assert jm.app.build_reprints() == 4
    d.sql("UPDATE reprint_requests SET status='printed' WHERE id=?", printed)
    d.sql("UPDATE reprint_requests SET status='failed', error='No.' WHERE id=?", failed)
    d.mark("sam1", 1, who="Sam")                                      # a second copy of a label counts once
    d.mark("sam2", 3, who="Sam")
    d.mark("sam3", 2, roll=2, who="Sam")
    d.mark("kim1", 3, who="Kim")
    assert (_roll(d, 1)["bad_labels"], _roll(d, 2)["bad_labels"]) == (4, 2)
    assert d.client.get(f"/api/jobs/{d.id}").get_json()["rolls"][0]["bad_labels"] == 4
    assert _set(d, 1, "running").status_code == 200
    assert _finish(d, 1, not_done_ok=True).status_code == 200

    def state():
        return (d.sql("SELECT * FROM reprint_requests ORDER BY id"), d.sql("SELECT * FROM reprint_items ORDER BY id"),
                d.sql("SELECT status, rewound_at FROM job_rolls ORDER BY roll_number"), _on_disk(d))

    before = state()
    for response, labels in ((_set(d, 1, "pending"), 3), (_bulk(d, [1, 2], "pending"), 5),
                             (_set(d, 2, "pending"), 2)):            # roll 2 is not started, and still asks
        assert response.status_code == 409 and response.get_json()["reprint_labels"] == labels
        assert state() == before

    for not_the_number in (True, 2, "3"):                             # only the number that was confirmed counts
        response = _set(d, 1, "pending", reprints_ok=not_the_number)
        assert response.status_code == 409 and response.get_json()["reprint_labels"] == 3, not_the_number
        assert state() == before

    both_files, (one_file,) = _now(d, ready_both)["files"], _now(d, ready_one)["files"]
    printed_before = _now(d, printed)
    stuck, real_remove, unlocked = one_file, os.remove, []

    def locked(path, *a, **kw):
        if os.path.normcase(path) == os.path.normcase(stuck):
            with jm.db.connect() as c:                               # the database must not be locked meanwhile
                c.execute("PRAGMA busy_timeout=0")
                c.execute("BEGIN IMMEDIATE")
                c.rollback()
            unlocked.append(path)
            raise PermissionError(13, "in use")
        real_remove(path, *a, **kw)

    monkeypatch.setattr(os, "remove", locked)
    jm.app._reprint_wake.clear()
    stamp = _stamp(d)
    assert _set(d, 1, "pending", reprints_ok=3).status_code == 200
    assert jm.app._reprint_wake.is_set() and _stamp(d) != stamp and unlocked
    assert stuck in capsys.readouterr().out
    assert _lines(d, "roll_undo")[-1].endswith("3 labels taken off reprints")
    monkeypatch.setattr(os, "remove", real_remove)

    by_id = {r["id"]: r for r in d.requests()}
    assert (by_id[ready_both]["status"], by_id[ready_both]["files"], by_id[ready_both]["rolls"]) == ("building", [], [2])
    assert by_id[failed]["status"] == "building" and by_id[failed]["rolls"] == [3]
    assert (by_id[ready_one]["status"], by_id[ready_one]["files"], by_id[ready_one]["labels"]) == ("cancelled", [], 0)
    assert d.sql("SELECT files FROM reprint_requests WHERE id=?", ready_one) == [(json.dumps([stuck]),)]
    assert by_id[printed] == printed_before
    drafts = {r["created_by"]: (r["status"], r["labels"]) for r in d.requests() if r["status"] == "draft"}
    assert drafts == {"Sam": ("draft", 1), "Kim": ("draft", 0)}
    assert (_roll(d, 1)["status"], _roll(d, 1)["rewound_at"], _roll(d, 1)["bad_labels"]) == ("pending", None, 1)
    assert jm.app.build_reprints() == 2
    assert _epcs(_now(d, ready_both)["files"][0]) == [d.epc(2, 1)]
    assert not set(both_files) & set(_on_disk(d))

    # The bulk route, while the file of what is left is being built. The finished file must not hold the reset roll.
    d.sql("UPDATE reprint_requests SET status='building', rev=rev+1 WHERE id=?", failed)
    d.sql("INSERT INTO reprint_items (request_id, uid, roll_number, serial_from, serial_to, marked_by, marked_at) "
          "VALUES (?, 'ana2', 2, ?, ?, 'Ana', '2026-12-22 10:00:00')",
          failed, d.rolls[2]["serial_start"] + 5, d.rolls[2]["serial_start"] + 5)
    real_build, made = jm.app.REPRINT_FILE.build, []

    def then_roll_2_is_reset(*a):
        made.append(real_build(*a))
        if len(made) == 1:
            assert _bulk(d, [2], "pending").get_json()["reprint_labels"] == 3
            assert _bulk(d, [2], "pending", reprints_ok=3).status_code == 200
        return made[-1]

    monkeypatch.setattr(jm.app.REPRINT_FILE, "build", then_roll_2_is_reset)
    jm.app.build_reprints()
    assert _now(d, failed)["status"] == "ready" and _epcs(_now(d, failed)["files"][0]) == [d.epc(3, 1)]
    assert _now(d, ready_both)["status"] == "cancelled" and _roll(d, 2)["bad_labels"] == 0
    # Its own locked file from before goes too, now that it can.
    assert _on_disk(d) == sorted(_now(d, printed)["files"] + _now(d, failed)["files"])
    assert d.sql("SELECT files FROM reprint_requests WHERE id=?", ready_one) == [("[]",)]


def _gone(response, message):
    body = response.get_json()
    assert response.status_code == 409 and body == {"error": message, "dropped": True}, body


def test_removed_mark_stays_removed(jm):
    d = Desk(jm)
    by_reset, by_hand = d.body("u1", 4), d.body("u2", 7, roll=2)
    for body in (by_reset, by_hand):
        assert d.post(body).status_code == 200
    assert _set(d, 1, "pending", reprints_ok=1).status_code == 200
    _gone(d.post(by_reset), "Roll 1 was reset, so this mark was removed.")
    assert d.remove("u2").status_code == 200
    _gone(d.post(by_hand), "This mark was removed.")
    before = (d.rows(), _stamp(d))
    for uid in ("u1", "u2"):                                          # removing it again is fine
        assert d.remove(uid).status_code == 200, uid
    assert (d.rows(), _stamp(d)) == before == ((1, 0), before[1])
    assert d.remove("never-seen").status_code == 200                  # its add may still be on the way
    other = Desk(jm, 2)
    assert other.remove("u1").status_code == 409                      # not this job's mark
    _gone(other.post(other.body("u2", 7)), "This mark was removed.")
    assert (d.rows(), other.requests()) == ((1, 0), [])
    assert d.client.delete(f"/api/jobs/{d.id}").status_code == 200
    assert d.sql("SELECT COUNT(*) FROM reprint_dropped") == [(0,)]


def test_removed_while_its_retry_is_looked_up(jm, monkeypatch):
    d = Desk(jm)
    body, real = d.body("u1", 4), jm.app._lookup

    def then_the_first_one_lands_and_is_removed(*a, **kw):
        hit = real(*a, **kw)
        monkeypatch.setattr(jm.app, "_lookup", real)
        assert d.post(body).status_code == 200 and d.remove("u1").status_code == 200
        return hit

    monkeypatch.setattr(jm.app, "_lookup", then_the_first_one_lands_and_is_removed)
    _gone(d.post(body), "This mark was removed.")
    assert d.rows() == (1, 0)


def test_marked_before_a_reset(jm):
    d = Desk(jm)
    assert [_roll(d, n)["resets"] for n in (1, 2)] == [0, 0]
    assert _set(d, 1, "running").status_code == 200
    assert _set(d, 1, "pending").status_code == 200                   # no marks, and it still counts
    assert [_roll(d, n)["resets"] for n in (1, 2)] == [1, 0]
    _gone(d.post(d.body("u1", 4, resets=0)), "Roll 1 was reset since this was marked.")
    assert d.rows() == (0, 0)
    for not_a_count in ("0", True):                                   # True would otherwise count as 1
        r = d.post(d.body("u1", 4, resets=not_a_count))
        assert r.status_code == 400 and d.rows() == (0, 0), not_a_count
    d.mark("u1", 4, resets=1)
    d.mark("u2", 5)                                                   # a page that doesn't send it works as before
    assert _bulk(d, [1, 2], "running").status_code == 200
    assert _bulk(d, [1, 2], "pending", reprints_ok=2).status_code == 200
    assert [_roll(d, n)["resets"] for n in (1, 2)] == [2, 1]


def test_schema_added_to_an_earlier_13(jm):
    with jm.db.connect() as c:
        c.execute("DROP TABLE reprint_dropped")
        c.execute("ALTER TABLE job_rolls DROP COLUMN resets")
        for _ in range(2):
            jm.app.REPRINTS.init_schema(c)
        assert "resets" in {r[1] for r in c.execute("PRAGMA table_info(job_rolls)")}
        assert c.execute("SELECT COUNT(*) FROM reprint_dropped").fetchone()[0] == 0


def test_cancelled_while_building(jm, monkeypatch, capsys):
    d = Desk(jm)
    rid = _sent(d, (1, 4))["id"]
    real_build, real_remove, made = jm.app.REPRINT_FILE.build, os.remove, []

    def locked(path, *a, **kw):
        if made and os.path.normcase(path) == os.path.normcase(made[0]):
            raise PermissionError(13, "in use")
        real_remove(path, *a, **kw)

    def then_the_roll_is_reset(*a):
        made.extend(real_build(*a))
        assert _set(d, 1, "pending", reprints_ok=1).status_code == 200
        return list(made)

    monkeypatch.setattr(jm.app.REPRINT_FILE, "build", then_the_roll_is_reset)
    monkeypatch.setattr(os, "remove", locked)
    assert jm.app.build_reprints() == 0
    assert d.sql("SELECT status, files FROM reprint_requests WHERE id=?", rid) == [("cancelled", json.dumps(made))]
    assert made[0] in capsys.readouterr().out and _now(d, rid)["files"] == []


def test_reset_succeeds_when_file_cleanup_fails(jm, monkeypatch, capsys):
    d = Desk(jm)
    d.mark("u1", 4)

    def broken(*a):
        raise sqlite3.OperationalError("database is locked")

    monkeypatch.setattr(jm.app.REPRINTS, "cancelled_files", broken)
    assert _set(d, 1, "pending", reprints_ok=1).status_code == 200
    assert d.rows() == (1, 0) and "database is locked" in capsys.readouterr().out


def test_replace_rolls_refused(jm):
    from openpyxl import Workbook
    d = Desk(jm)
    wb = Workbook()
    wb.active.append(["EPC"])
    for n in range(10):
        wb.active.append([f"AB{n:022d}"])
    wb.save(os.path.join(_folder(d), "Data", "d.xlsx"))
    for status in ("running", "pending", "running", "pending"):
        assert _set(d, 2, status).status_code == 200

    def rebuild():
        return d.client.post(f"/api/jobs/{d.id}/rolls/from-data",
                             json={"files": ["d.xlsx"], "epc_column": 0, "lpr": 5, "apply": True})

    d.mark("u1", 1)
    r = rebuild()
    assert r.status_code == 409 and "marked" in r.get_json()["error"]
    assert d.remove("u1").status_code == 200
    assert _finish(d, 1, not_done_ok=True).status_code == 200
    r = rebuild()
    assert r.status_code == 409 and "rewound" in r.get_json()["error"]
    assert len(d.client.get(f"/api/jobs/{d.id}").get_json()["rolls"]) == len(d.rolls)
    assert _finish(d, 1, undo=True).status_code == 200
    assert rebuild().status_code == 200                               # an empty draft doesn't hold it up
    assert [_roll(d, n)["resets"] for n in (1, 2)] == [3, 3]          # above every count the old rolls had


# ── archiving ────────────────────────────────────────────────────────────────
def _ago(hours):
    return f"{datetime.now() - timedelta(hours=hours):%Y-%m-%d %H:%M:%S}"


def _done_job(c, name, hours, rewound=True, rolls=2, updated=None):
    """A Complete job straight into the database, with every roll encoded."""
    jid = c.execute("""INSERT INTO jobs (job_number, title, customer, status, completed_at, created_at, updated_at)
                       VALUES (?, 'x', 'Acme', 'Complete', ?, ?, ?)""",
                    (name, _ago(hours), _ago(hours), updated or _ago(hours))).lastrowid
    for n in range(1, rolls + 1):
        done = rewound or n < rolls                                   # not rewound: all but the last roll are
        c.execute("""INSERT INTO job_rolls (job_id, roll_number, quantity, status, created_at, rewound_at, rewound_by)
                     VALUES (?, ?, 50, 'complete', ?, ?, ?)""",
                  (jid, n, _ago(hours), _ago(1) if done else None, "Dana" if done else None))
    return jid


def _request(c, jid, status, items=1):
    rid = c.execute("INSERT INTO reprint_requests (job_id, status, created_by, created_at) VALUES (?, ?, 'Dana', ?)",
                    (jid, status, _ago(1))).lastrowid
    for n in range(items):
        c.execute("""INSERT INTO reprint_items (request_id, uid, roll_number, serial_from, serial_to, marked_by, marked_at)
                     VALUES (?, ?, 1, 5, 5, 'Dana', ?)""", (rid, f"{rid}-{n}", _ago(1)))


def test_auto_archive(jm):
    def hours_setting(h):
        with jm.db.connect() as c:
            c.execute("INSERT OR REPLACE INTO app_settings (key, value) VALUES ('auto_archive_hours', ?)", (str(h),))
            c.commit()

    def archived():
        with jm.db.connect() as c:
            return {r[0] for r in c.execute("SELECT job_number FROM jobs WHERE archived_at IS NOT NULL")}

    with jm.db.connect() as c:
        _done_job(c, "rewound-33", 33)
        _done_job(c, "not-rewound-33", 33, rewound=False)
        _done_job(c, "not-rewound-169", 169, rewound=False)
        _done_job(c, "no-rolls-33", 33, rolls=0)
        _done_job(c, "no-rolls-169", 169, rolls=0)
        for status in ("draft", "building", "ready", "failed"):
            _request(c, _done_job(c, status, 169), status)
        _request(c, _done_job(c, "empty-draft", 33), "draft", items=0)
        _request(c, _done_job(c, "printed", 33), "printed")
        _request(c, _done_job(c, "cancelled", 33), "cancelled", items=0)
        c.commit()
    hours_setting(0)
    assert jm.app.auto_archive_completed() == 0 and archived() == set()
    hours_setting(32)
    done = {"rewound-33", "not-rewound-169", "no-rolls-169", "empty-draft", "printed", "cancelled"}
    assert jm.app.auto_archive_completed() == len(done) and archived() == done
    with jm.db.connect() as c:
        said = dict(c.execute("""SELECT j.job_number, a.message FROM activity a JOIN jobs j ON j.id=a.job_id
                                 WHERE a.kind='archived'"""))
        _done_job(c, "not-rewound-199", 199, rewound=False)
        _done_job(c, "not-rewound-201", 201, rewound=False)
        _done_job(c, "rewound-199", 199)
        c.commit()
    assert "(32 h after" in said["rewound-33"] and "(168 h after" in said["not-rewound-169"]
    hours_setting(200)                                                # longer than 168, so it is the wait for all
    assert jm.app.auto_archive_completed() == 1 and archived() == done | {"not-rewound-201"}


def test_completed_list(jm):
    with jm.db.connect() as c:
        waiting = {_done_job(c, f"w{n}", 100, rewound=False, updated=_ago(100)) for n in range(44)}
        waiting.add(_done_job(c, "no-rolls", 100, rolls=0, updated=_ago(100)))
        older = {_done_job(c, f"o{n}", 200, rewound=False, rolls=1, updated=_ago(2)) for n in range(45)}
        rewound = _done_job(c, "rewound", 100, updated=_ago(100))
        c.commit()
    got = jm.app.app.test_client().get("/api/rewind/jobs?view=done").get_json()["jobs"]
    ids = {j["id"] for j in got}
    assert waiting <= ids and len(ids & older) == 40 and rewound not in ids and len(got) == 85
    assert {j["roll_rewound"] for j in got if j["id"] in waiting} == {0, 1}

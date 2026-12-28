"""Hold asks why (holds.py): every hold has a reason and someone it is waiting on."""
import os
import sqlite3
from datetime import datetime

import pytest

HOLD = {"reason": "Proof", "waiting_on": "Dana", "note": "New artwork"}


@pytest.fixture
def cl(jm):
    return jm.app.app.test_client()


def _job(jm, cl, n=1):
    return jm.job(n)["job"]["id"]


def _patch(cl, jid, status, hold=None, who="Sam"):
    body = {"status": status, "operator": who}
    if hold is not None:
        body["hold"] = hold
    return cl.patch(f"/api/jobs/{jid}", json=body)


def _get(cl, jid):
    return cl.get(f"/api/jobs/{jid}").get_json()["job"]


def _rows(jm, q, args=()):
    c = jm.app.get_db()
    try:
        return [dict(r) for r in c.execute(q, args)]
    finally:
        c.close()


def _sql(jm, q, args=()):
    c = jm.app.get_db(); c.execute(q, args); c.commit(); c.close()


def _log(jm, jid):
    return [r["message"] for r in _rows(jm, "SELECT message FROM activity WHERE job_id=? ORDER BY id", (jid,))]


def _held(jm, cl, n=1):
    jid = _job(jm, cl, n)
    assert _patch(cl, jid, "On Hold", HOLD).status_code == 200
    return jid


# ---------------------------------------------------------------- putting on hold
@pytest.mark.parametrize("hold", [None, {}, {"reason": "Proof"}, {"waiting_on": "Dana"}, {"reason": "Proof", "waiting_on": "  "},
                                  {"reason": "Lunch", "waiting_on": "Dana"}, "Proof", {"reason": ["Proof"], "waiting_on": "Dana"}])
def test_hold_needs_reason_and_who(jm, cl, hold):
    jid = _job(jm, cl)
    r = _patch(cl, jid, "On Hold", hold)
    assert r.status_code == 400 and "who the job is waiting on" in r.get_json()["error"]
    assert _get(cl, jid)["status"] == "Pending"
    assert _rows(jm, "SELECT * FROM job_holds") == []


def test_hold_from_pending_is_saved_shown_and_logged(jm, cl):
    jid = _held(jm, cl)
    job = _get(cl, jid)
    assert job["status"] == "On Hold" and job["resume_to"] == "Pending"
    assert {k: job["hold"][k] for k in ("reason", "waiting_on", "note", "held_by")} == {**HOLD, "held_by": "Sam"}
    assert _log(jm, jid)[-1].endswith("set to On Hold: Proof, waiting on Dana")
    row = _rows(jm, "SELECT * FROM job_holds")[0]
    assert row["from_status"] == "Pending" and row["ended_at"] is None


def test_lists_carry_the_hold(jm, cl):
    a, b = _held(jm, cl, 1), _job(jm, cl, 2)
    for url in ("/api/jobs", "/api/floor", "/api/rewind/jobs?view=open"):
        got = {j["id"]: j.get("hold") for j in cl.get(url).get_json()["jobs"]}
        assert got[a]["waiting_on"] == "Dana" and got[b] is None, url
    assert cl.get(f"/api/rewind/jobs/{a}").get_json()["job"]["hold"]["reason"] == "Proof"
    assert cl.get("/api/meta").get_json()["hold_reasons"][0] == "Material"


def test_long_text_is_cut(jm, cl):
    jid = _job(jm, cl)
    assert _patch(cl, jid, "On Hold", {"reason": "Quality", "waiting_on": "x" * 99, "note": "y" * 999}).status_code == 200
    h = _get(cl, jid)["hold"]
    assert len(h["waiting_on"]) == 60 and len(h["note"]) == 500


def test_change_keeps_the_start_time(jm, cl):
    jid = _held(jm, cl)
    _sql(jm, "UPDATE job_holds SET held_at='2026-12-01 08:00:00'")
    assert _patch(cl, jid, "On Hold", {"reason": "Material", "waiting_on": "Purchasing"}, "Priya").status_code == 200
    rows = _rows(jm, "SELECT * FROM job_holds")
    assert len(rows) == 1 and rows[0]["held_at"] == "2026-12-01 08:00:00" and rows[0]["held_by"] == "Sam"
    assert rows[0]["reason"] == "Material" and rows[0]["note"] is None
    assert "hold changed: Material, waiting on Purchasing" in _log(jm, jid)[-1]
    n = len(_log(jm, jid))
    _patch(cl, jid, "On Hold", {"reason": "Material", "waiting_on": "Purchasing"})
    assert len(_log(jm, jid)) == n                       # saving the same answers logs nothing


def test_old_hold_without_a_record(jm, cl):
    jid = _job(jm, cl)
    _sql(jm, "UPDATE jobs SET status='On Hold' WHERE id=?", (jid,))
    _sql(jm, "INSERT INTO activity (ts, job_id, kind, actor, message) VALUES ('2026-12-01 08:00:00',?,'status','Dana','Acme T1 set to On Hold')", (jid,))
    job = _get(cl, jid)
    assert job["hold"] == {"reason": None, "waiting_on": None, "note": None, "held_at": "2026-12-01 08:00:00", "held_by": "Dana"}
    assert job["resume_to"] == "In Progress"
    assert _patch(cl, jid, "On Hold", HOLD).status_code == 200
    assert _get(cl, jid)["hold"]["held_at"] == "2026-12-01 08:00:00"
    assert _get(cl, jid)["resume_to"] == "In Progress"


def test_only_one_open_record(jm, cl):
    jid = _held(jm, cl)
    with pytest.raises(sqlite3.IntegrityError):
        _sql(jm, "INSERT INTO job_holds (job_id, reason, waiting_on, held_at) VALUES (?,'Proof','x','2026-12-01 08:00:00')", (jid,))


def test_editing_other_fields_leaves_the_hold(jm, cl):
    jid = _held(jm, cl)
    assert cl.patch(f"/api/jobs/{jid}", json={"title": "New name"}).status_code == 200
    assert _get(cl, jid)["hold"]["reason"] == "Proof"


# ---------------------------------------------------------------- ending
def test_resume_to_pending_or_in_progress(jm, cl):
    a = _held(jm, cl, 1)
    assert _patch(cl, a, _get(cl, a)["resume_to"], who="Priya").status_code == 200
    job = _get(cl, a)
    assert job["status"] == "Pending" and job["hold"] is None
    row = _rows(jm, "SELECT * FROM job_holds")[0]
    assert row["ended_at"] and row["ended_by"] == "Priya"
    assert "set to Pending. Hold ended after" in _log(jm, a)[-1]
    b = _job(jm, cl, 2)
    _patch(cl, b, "In Progress"); _patch(cl, b, "On Hold", HOLD)
    assert _get(cl, b)["resume_to"] == "In Progress"


def test_resume_after_a_roll_started(jm, cl):
    jid = _held(jm, cl)
    assert cl.post(f"/api/jobs/{jid}/rolls/1", json={"status": "running", "hold_ok": True}).status_code == 200
    assert _get(cl, jid)["resume_to"] == "In Progress"


@pytest.mark.parametrize("status", ["Complete", "Cancelled"])
def test_other_statuses_end_it_and_a_second_hold_is_a_second_record(jm, cl, status):
    jid = _held(jm, cl)
    assert cl.patch(f"/api/jobs/{jid}", json={"status": status, "operator": "Sam", "finish_rolls": True}).status_code == 200
    assert _get(cl, jid)["hold"] is None
    assert _patch(cl, jid, "On Hold", HOLD).status_code == 200
    rows = _rows(jm, "SELECT ended_at FROM job_holds ORDER BY id")
    assert len(rows) == 2 and rows[0]["ended_at"] and rows[1]["ended_at"] is None


def test_deleting_a_job_deletes_its_holds(jm, cl):
    jid = _held(jm, cl)
    assert cl.delete(f"/api/jobs/{jid}").status_code == 200
    assert _rows(jm, "SELECT * FROM job_holds") == []


# ---------------------------------------------------------------- starting a roll on a held job
def _ask(cl, jid, url, body):
    r = cl.post(f"/api/jobs/{jid}/{url}", json=body)
    assert r.status_code == 409, r.get_json()
    d = r.get_json()
    assert d["hold"]["waiting_on"] == "Dana" and "is on hold: Proof, waiting on Dana" in d["error"]
    r = cl.post(f"/api/jobs/{jid}/{url}", json={**body, "hold_ok": True})
    assert r.status_code == 200, r.get_json()


@pytest.mark.parametrize("url,body", [("rolls/1", {"status": "running"}), ("rolls/1/printer", {"printer": "Printer 1"}),
                                      ("rolls/bulk", {"roll_numbers": [1, 2], "status": "running"})])
def test_start_asks_first_and_the_job_stays_on_hold(jm, cl, url, body):
    jid = _held(jm, cl)
    _ask(cl, jid, url, {**body, "operator": "Priya"})
    job = _get(cl, jid)
    assert job["status"] == "On Hold" and job["hold"]["reason"] == "Proof"
    row = _rows(jm, "SELECT actor, message FROM activity WHERE job_id=? ORDER BY id DESC LIMIT 1", (jid,))[0]
    assert "started while on hold" in row["message"] and row["actor"] == "Priya"


def test_a_refused_start_changes_nothing(jm, cl):
    jid = _held(jm, cl)
    cl.post(f"/api/jobs/{jid}/rolls/1/printer", json={"printer": "Printer 1"})
    assert _rows(jm, "SELECT status, printer FROM job_rolls WHERE job_id=? AND roll_number=1", (jid,)) == [{"status": "pending", "printer": None}]


def test_resume_and_reopen_of_a_roll_ask_too(jm, cl):
    jid = _job(jm, cl)
    cl.post(f"/api/jobs/{jid}/rolls/1", json={"status": "running"})
    cl.post(f"/api/jobs/{jid}/rolls/1", json={"status": "paused"})
    cl.post(f"/api/jobs/{jid}/rolls/2", json={"status": "complete"})
    _patch(cl, jid, "On Hold", HOLD)
    _ask(cl, jid, "rolls/1", {"status": "running"})
    _ask(cl, jid, "rolls/2", {"status": "running"})


def test_pause_done_reset_and_moving_never_ask(jm, cl):
    jid = _job(jm, cl)
    cl.post(f"/api/jobs/{jid}/rolls/1/printer", json={"printer": "Printer 1"})
    _patch(cl, jid, "On Hold", HOLD)
    for url, body in (("rolls/1/printer", {"printer": "Printer 2"}), ("rolls/1", {"status": "running"}), ("rolls/1", {"status": "paused"}),
                      ("rolls/1/printer", {"printer": "Printer 1"}), ("rolls/1", {"status": "complete"}), ("rolls/1", {"status": "pending"}),
                      ("rolls/1/printer", {"printer": ""}), ("rolls/done-through", {"roll_number": 2})):
        assert cl.post(f"/api/jobs/{jid}/{url}", json=body).status_code == 200, (url, body)


# ---------------------------------------------------------------- working days
@pytest.mark.parametrize("start,now,days", [
    ("2026-12-14 14:00:00", "2026-12-15 13:59:59", 0), ("2026-12-14 14:00:00", "2026-12-15 14:00:00", 1),   # Monday to Tuesday
    ("2026-12-18 14:00:00", "2026-12-21 13:59:00", 0), ("2026-12-18 14:00:00", "2026-12-21 14:00:00", 1),   # Friday to Monday
    ("2026-12-19 10:00:00", "2026-12-21 09:00:00", 0), ("2026-12-19 10:00:00", "2026-12-21 10:00:00", 1),   # Saturday to Monday
    ("2026-12-14 09:00:00", "2026-12-21 09:00:00", 5), ("2026-12-21 09:00:00", "2026-12-20 09:00:00", 0)])
def test_working_days(jm, start, now, days):
    from jobmanager import holds
    assert holds.working_days(datetime.fromisoformat(start), datetime.fromisoformat(now)) == days


# ---------------------------------------------------------------- database and restore
def test_migration_adds_job_holds(jm):
    cols = [r["name"] for r in _rows(jm, "PRAGMA table_info(job_holds)")]
    assert cols == ["id", "job_id", "reason", "waiting_on", "note", "held_at", "held_by", "from_status", "ended_at", "ended_by"]


def _restore(jm):
    rb = jm.restore(); rb.app_is_running = lambda: False
    return rb


def _zip(jm):
    r = jm.app.make_backup(); assert r["success"], r
    return os.path.join(jm.backups, r["file"])


def test_a_changed_reason_counts_as_work_since_the_backup(jm, cl):
    jid = _held(jm, cl)
    z = _zip(jm)
    _sql(jm, "UPDATE job_holds SET waiting_on='Prepress' WHERE job_id=?", (jid,))
    plan = _restore(jm).plan_restore(z)
    assert [j["job_number"] for j in plan["changed_jobs"]] == ["JOB-0001"]


def test_restore_keeps_holds_from_an_older_backup(jm, cl):
    jid = _job(jm, cl)
    _sql(jm, "DROP TABLE job_holds")
    z = _zip(jm)
    c = jm.app.get_db()
    from jobmanager import holds
    holds.init_schema(c); c.commit(); c.close()
    assert _patch(cl, jid, "On Hold", HOLD).status_code == 200
    rb = _restore(jm)
    rb.apply_restore(z, ask=lambda p: True)
    c = sqlite3.connect(jm.config.DB_PATH)
    try:
        assert c.execute("SELECT reason, waiting_on FROM job_holds").fetchall() == [("Proof", "Dana")]
    finally:
        c.close()

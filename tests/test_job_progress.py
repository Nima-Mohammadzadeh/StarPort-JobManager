"""The job's progress line (job_progress.py): the stage a job is in, worked out from the job itself."""
import pytest


def _new(jm, n=1, **extra):
    """A job of 3 rolls."""
    res, code = jm.app.create_job({"customer": "Acme", "title": "Tag", "job_ticket": f"T{n}", "upc": jm.upc(n), "quantity": 150, "lpr": 50, **extra})
    assert code == 201, res
    return res["job"]["id"]


def _get(jm, jid):
    return jm.app.app.test_client().get(f"/api/jobs/{jid}").get_json()["job"]["progress"]


def _states(p):
    return {s["key"]: s["state"] for s in p["stages"]}


def _stage(p, key):
    return next(s for s in p["stages"] if s["key"] == key)


def _roll(jm, jid, n, status):
    r = jm.app.app.test_client().post(f"/api/jobs/{jid}/rolls/{n}", json={"status": status, "operator": "Sam", "hold_ok": True})
    assert r.status_code == 200, r.get_json()


def _patch(jm, jid, status, code=200, **kw):
    r = jm.app.app.test_client().patch(f"/api/jobs/{jid}", json={"status": status, "operator": "Dana", **kw})
    assert r.status_code == code, r.get_json()


HOLD = {"reason": "Material", "waiting_on": "Purchasing"}


def _sql(jm, q, *a):
    conn = jm.app.get_db(); conn.execute(q, a); conn.commit(); conn.close()


def test_a_job_from_created_to_archived(jm):
    jid = _new(jm)
    p = _get(jm, jid)
    assert _states(p) == {"created": "done", "started": "active", "encoding": "pending", "check": "pending", "complete": "pending", "archived": "pending"}
    assert p["next"]["text"] == "Press Start job" and p["outstanding"] == []
    assert _stage(p, "created")["at"] and _stage(p, "started")["at"] is None

    _patch(jm, jid, "In Progress")
    p = _get(jm, jid)
    assert p["now"] == "encoding" and _stage(p, "started")["at"]
    assert _stage(p, "encoding")["detail"] == "0 of 3 rolls done" and p["next"] == {"text": "Start roll 1", "go": "rolls"}

    _roll(jm, jid, 1, "complete"); _roll(jm, jid, 2, "running")
    p = _get(jm, jid)
    assert _stage(p, "encoding")["detail"] == "1 of 3 rolls done, 1 running" and p["next"]["text"] == "Finish roll 2"
    assert p["rolls"]["labels_done"] == 50 and p["rolls"]["left"] == 2 and p["outstanding"] == ["2 rolls not done"]
    _roll(jm, jid, 2, "paused")
    assert _get(jm, jid)["next"]["text"] == "Finish roll 2, left in progress"

    _roll(jm, jid, 2, "complete"); _roll(jm, jid, 3, "complete")
    p = _get(jm, jid)
    assert p["now"] == "check" and _states(p)["complete"] == "pending"          # every roll done isn't a complete job
    assert _stage(p, "encoding")["by"] == "Sam" and p["next"]["go"] == "rewind"

    _patch(jm, jid, "Complete")
    p = _get(jm, jid)
    assert (p["now"], p["next"], p["label"], p["outstanding"]) == (None, None, "Complete", [])
    assert _states(p)["check"] == "skipped"                                      # nothing recorded a check, so it isn't ticked
    assert _states(p)["complete"] == "done" and _states(p)["archived"] == "pending"
    assert _stage(p, "archived")["detail"].startswith("Moves to the Archive by itself after")

    jm.app.app.test_client().post(f"/api/jobs/{jid}/archive", json={})
    p = _get(jm, jid)
    assert p["label"] == "Archived" and _states(p)["archived"] == "done" and _stage(p, "archived")["at"]


def test_reopening_a_roll_takes_the_line_back(jm):
    jid = _new(jm)
    for n in (1, 2, 3):
        _roll(jm, jid, n, "complete")
    _patch(jm, jid, "Complete")
    first = _stage(_get(jm, jid), "started")["at"]
    _sql(jm, "UPDATE activity SET ts='2026-01-02 08:00:00' WHERE job_id=? AND kind='roll'", jid)
    _roll(jm, jid, 2, "running")
    p = _get(jm, jid)
    assert p["now"] == "encoding" and _states(p)["complete"] == "pending" and _stage(p, "complete")["at"] is None
    assert first and _stage(p, "started")["at"] == "2026-01-02 08:00:00"        # the first start, not the reopened roll's


def test_checklist_stage_only_on_jobs_that_have_one(jm):
    jid = _new(jm)
    assert "ready" not in _states(_get(jm, jid))
    _sql(jm, "UPDATE jobs SET ready_state='open' WHERE id=?", jid)
    p = _get(jm, jid)
    assert p["now"] == "ready" and _states(p)["started"] == "pending"
    assert p["next"]["go"] == "ready" and "Material counted" in p["outstanding"]
    assert "Material counted" in p["next"]["text"]
    for line in ("material", "location", "proof", "layout", "encoding", "template"):
        _sql(jm, "INSERT INTO job_ready (job_id, line, done_by, done_at) VALUES (?,?,'Dana','2026-12-20 09:00:00')", jid, line)
    p = _get(jm, jid)
    assert p["now"] == "started" and _stage(p, "ready")["at"] == "2026-12-20 09:00:00"


@pytest.mark.parametrize("start_first,now", [(False, "started"), (True, "encoding")])
def test_on_hold_blocks_the_step_it_stopped_at(jm, start_first, now):
    jid = _new(jm)
    if start_first:
        _patch(jm, jid, "In Progress")
    _patch(jm, jid, "On Hold", hold=HOLD)
    p = _get(jm, jid)
    assert p["now"] == now and _states(p)[now] == "blocked" and p["label"] == "On Hold"
    assert p["next"]["text"].startswith("Waiting on Purchasing.") and p["outstanding"][0] == "On hold: Material, waiting on Purchasing"
    assert "active" not in _states(p).values()


def test_an_old_hold_without_a_reason(jm):
    jid = _new(jm)
    _sql(jm, "UPDATE jobs SET status='On Hold' WHERE id=?", jid)
    p = _get(jm, jid)
    assert p["now"] == "started" and p["next"]["text"].startswith("Add why it's on hold")


def test_cancelled(jm):
    jid = _new(jm)
    _patch(jm, jid, "In Progress"); _patch(jm, jid, "Cancelled")
    p = _get(jm, jid)
    assert p["label"] == "Cancelled" and _states(p)["started"] == "done" and _states(p)["encoding"] == "blocked"
    assert p["outstanding"] == []


def test_set_back_to_pending_forgets_the_undone_start(jm):
    jid = _new(jm)
    _patch(jm, jid, "In Progress"); _patch(jm, jid, "Pending")
    p = _get(jm, jid)
    assert p["now"] == "started" and _stage(p, "started")["at"] is None


def test_completed_with_rolls_left_says_so(jm):
    jid = _new(jm)
    _roll(jm, jid, 1, "complete")
    _patch(jm, jid, "Complete", finish_rolls=False)
    p = _get(jm, jid)
    assert _states(p)["encoding"] == "skipped" and "Completed with 2 not done" in _stage(p, "encoding")["detail"]
    assert p["outstanding"] == ["2 rolls not done, so it won't move to the Archive by itself"]
    assert _stage(p, "archived")["detail"] == ""


def test_a_job_without_rolls_has_no_roll_steps(jm):
    res, code = jm.app.create_job({"job_type": "special", "customer": "Initech", "title": "Sample", "job_ticket": "S1"})
    assert code == 201, res
    jid = res["job"]["id"]
    assert list(_states(_get(jm, jid))) == ["created", "started", "complete", "archived"]
    _patch(jm, jid, "In Progress")
    p = _get(jm, jid)
    assert p["now"] == "complete" and "once the work is finished" in p["next"]["text"]


def test_an_imported_job_with_no_times(jm):
    jid = _new(jm)
    _sql(jm, "DELETE FROM activity"); _sql(jm, "UPDATE job_rolls SET status='verified' WHERE job_id=?", jid)
    _sql(jm, "UPDATE jobs SET status='Complete', completed_at=NULL WHERE id=?", jid)
    p = _get(jm, jid)
    assert _states(p) == {"created": "done", "started": "done", "encoding": "done", "check": "done", "complete": "done", "archived": "pending"}
    assert _stage(p, "started")["at"] is None and _stage(p, "archived")["detail"] == ""


def test_the_rewind_page_gets_the_same_line_and_reading_changes_nothing(jm):
    jid = _new(jm)
    _roll(jm, jid, 1, "complete")
    dump = lambda: list(jm.app.get_db().iterdump())
    before = dump()
    assert jm.app.app.test_client().get(f"/api/rewind/jobs/{jid}").get_json()["job"]["progress"] == _get(jm, jid)
    assert dump() == before

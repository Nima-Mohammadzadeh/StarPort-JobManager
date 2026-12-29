"""Why a roll was stopped partway: saved with Stop, closed when the roll moves on, added up by month."""
import os
import sqlite3

import pytest


def _sql(jm, text, *args):
    c = sqlite3.connect(jm.config.DB_PATH); c.row_factory = sqlite3.Row
    try:
        out = [dict(r) for r in c.execute(text, args).fetchall()]
        c.commit()
        return out
    finally:
        c.close()


@pytest.fixture
def cl(jm):
    return jm.app.app.test_client()


@pytest.fixture
def jid(jm, cl):
    j = jm.job(1)["job"]["id"]
    _roll(cl, j, 1, "running")
    return j


def _roll(cl, j, n, status, code=200, **more):
    r = cl.post(f"/api/jobs/{j}/rolls/{n}", json={"status": status, "operator": "Sam", **more})
    assert r.status_code == code, r.get_json()
    return r.get_json()


def _stops(jm):
    return _sql(jm, "SELECT * FROM roll_stops ORDER BY id")


def test_stop_saves_the_reason_and_shows_it_on_the_roll(jm, cl, jid):
    cl.post(f"/api/jobs/{jid}/rolls/1/printer", json={"printer": "P1"})
    _roll(cl, jid, 1, "paused", reason="Label jam", damaged="12", note="label 180")
    s, = _stops(jm)
    assert (s["roll_number"], s["reason"], s["damaged"], s["printer"], s["stopped_by"], s["ended_at"]) == (1, "Label jam", 12, "P1", "Sam", None)
    d = cl.get(f"/api/jobs/{jid}").get_json()
    assert d["rolls"][0]["stop"] == {"reason": "Label jam", "damaged": 12}
    assert d["notes"][0]["body"] == "label 180"
    assert "paused (Label jam, 12 damaged) — label 180" in _sql(jm, "SELECT message FROM activity ORDER BY id DESC LIMIT 1")[0]["message"]


@pytest.mark.parametrize("after", ["running", "complete", "pending"])
def test_the_stop_ends_when_the_roll_moves_on(jm, cl, jid, after):
    _roll(cl, jid, 1, "paused", reason="Bad tags")
    _roll(cl, jid, 1, after)
    s, = _stops(jm)
    assert s["ended_at"] and s["ended_by"] == "Sam"
    assert cl.get(f"/api/jobs/{jid}").get_json()["rolls"][0]["stop"] is None


def test_completing_the_job_ends_its_open_stops(jm, cl, jid):
    _roll(cl, jid, 1, "paused", reason="End of day")
    r = cl.patch(f"/api/jobs/{jid}", json={"status": "Complete", "finish_rolls": True})
    assert r.status_code == 200, r.get_json()
    assert _stops(jm)[0]["ended_at"]


def test_stopping_twice_makes_two_stops_and_pressing_stop_again_makes_none(jm, cl, jid):
    _roll(cl, jid, 1, "paused", reason="Label jam")
    _roll(cl, jid, 1, "paused", reason="Bad tags")          # already stopped: nothing changes
    _roll(cl, jid, 1, "running")
    _roll(cl, jid, 1, "paused", reason="Wrong data")
    assert [s["reason"] for s in _stops(jm)] == ["Label jam", "Wrong data"]


def test_a_call_with_no_reason_still_stops_the_roll(jm, cl, jid):
    _roll(cl, jid, 1, "paused")
    assert _stops(jm)[0]["reason"] is None
    assert cl.get("/api/roll-stops").get_json()["reasons"][0]["reason"] == "No reason given"


@pytest.mark.parametrize("bad", [{"reason": "Lunch"}, {"reason": ["Label jam"]}, {"damaged": -1}, {"damaged": "x"}, {"damaged": 1.5},
                                 {"damaged": True}, {"damaged": "²"}, {"damaged": 10 ** 30}, {"damaged": 999_999_999}])
def test_a_bad_answer_is_refused_and_the_roll_keeps_running(jm, cl, jid, bad):
    _roll(cl, jid, 1, "paused", 400, **bad)
    assert _stops(jm) == []
    assert _sql(jm, "SELECT status FROM job_rolls WHERE job_id=? AND roll_number=1", jid) == [{"status": "running"}]


def _add(jm, jid, reason, start, end, damaged=None):
    _sql(jm, "INSERT INTO roll_stops (job_id, roll_number, reason, damaged, stopped_at, ended_at) VALUES (?,1,?,?,?,?)",
         jid, reason, damaged, start, end)


def test_month_adds_up_by_reason_with_the_most_time_first(jm, cl, jid):
    _add(jm, jid, "Ribbon ran out", "2026-11-03 09:00:00", "2026-11-03 09:10:00")
    _add(jm, jid, "Ribbon ran out", "2026-11-04 09:00:00", "2026-11-04 09:05:00")
    _add(jm, jid, "Label jam", "2026-11-30 23:00:00", "2026-11-30 23:59:00", 12)
    _add(jm, jid, "End of day", "2026-11-05 17:00:00", "2026-11-06 07:00:00", 3)     # overnight: no time
    _add(jm, jid, "Bad tags", "2026-12-01 00:00:00", "2026-12-01 01:00:00")
    d = cl.get("/api/roll-stops?month=2026-11").get_json()
    assert [(r["reason"], r["stops"], r["minutes"], r["untimed"], r["damaged"]) for r in d["reasons"]] == [
        ("Label jam", 1, 59, 0, 12), ("Ribbon ran out", 2, 15, 0, 0), ("End of day", 1, 0, 1, 3)]
    assert d["total"] == 4 and d["stops"][0]["reason"] == "Label jam"
    assert {"2026-12", "2026-11"} <= set(d["months"])


@pytest.mark.parametrize("month", ["2026", "2026-13", "x", "2026-1"])
def test_a_bad_month_is_refused(cl, month):
    assert cl.get("/api/roll-stops?month=" + month).status_code == 400


def test_deleting_a_job_removes_its_stops(jm, cl, jid):
    _roll(cl, jid, 1, "paused", reason="Label jam")
    assert cl.delete(f"/api/jobs/{jid}").status_code == 200
    assert _stops(jm) == []


def test_restore_keeps_stops_from_an_older_backup(jm, cl, jid):
    _sql(jm, "DROP TABLE roll_stops")
    r = jm.app.make_backup(); assert r["success"], r
    z = os.path.join(jm.backups, r["file"])
    from jobmanager import roll_stops
    c = jm.app.get_db(); roll_stops.init_schema(c); c.commit(); c.close()
    _roll(cl, jid, 1, "paused", reason="Label jam", damaged=2)
    rb = jm.restore(); rb.app_is_running = lambda: False
    assert len(rb.plan_restore(z)["changed_jobs"]) == 1
    rb.apply_restore(z, ask=lambda p: True)
    assert [(s["reason"], s["damaged"]) for s in _stops(jm)] == [("Label jam", 2)]

"""Something's wrong at the printer: the steps tried are kept, a roll that needs the Encoding Lead stops, and it can't go on unseen."""
import sqlite3

import pytest


def _sql(jm, text, *args):
    c = sqlite3.connect(jm.config.DB_PATH); c.row_factory = sqlite3.Row
    try:
        return [dict(r) for r in c.execute(text, args)]
    finally:
        c.close()


@pytest.fixture
def cl(jm):
    return jm.app.app.test_client()


@pytest.fixture
def jid(jm, cl):
    j = jm.job(1)["job"]["id"]
    roll(cl, j, 1, "running")
    return j


def roll(cl, j, n, status, code=200, **more):
    r = cl.post(f"/api/jobs/{j}/rolls/{n}", json={"status": status, "operator": "Sam", **more})
    assert r.status_code == code, r.get_json()
    return r.get_json()


def say(cl, j, do, n=1, code=200, **more):
    r = cl.post(f"/api/jobs/{j}/rolls/{n}/problem", json={"do": do, "operator": "Sam", "id": None, "fault": "void", **more})
    assert r.status_code == code, r.get_json()
    return r.get_json()["problems"][0] if code == 200 else r.get_json()


def state(cl, j, n=1):
    return next(r for r in cl.get(f"/api/jobs/{j}").get_json()["rolls"] if r["roll_number"] == n)


def serials(jm):
    return _sql(jm, "SELECT * FROM serial_allocations"), _sql(jm, "SELECT roll_number, serial_start, serial_end, quantity FROM job_rolls")


def test_the_operator_fixes_it(jm, cl, jid):
    p = say(cl, jid, "check", step=0, message="RFID MAX RETRY")
    p = say(cl, jid, "check", step=1, id=p["id"], message="RFID MAX RETRY")
    p = say(cl, jid, "check", step=1, id=p["id"], message="RFID MAX RETRY")                  # pressed twice: kept once
    assert (p["result"], p["message"], len(p["checks"])) == ("open", "RFID MAX RETRY", 2)
    assert state(cl, jid)["status"] == "running"
    p = say(cl, jid, "fixed", id=p["id"], fix="Wrong inlay lot", damaged=3)
    assert (p["result"], p["fix"], p["set_aside"], p["approved_by"], p["ended_by"]) == ("fixed", "Wrong inlay lot", 3, None, "Sam")
    roll(cl, jid, 1, "complete")
    assert "Wrong inlay lot" in _sql(jm, "SELECT message FROM activity WHERE kind='problem'")[0]["message"]


def test_the_lead_is_needed_and_the_roll_waits(jm, cl, jid):
    before = serials(jm)
    p = say(cl, jid, "check", step=0)
    p = say(cl, jid, "lead", id=p["id"], damaged="8")
    assert (p["result"], p["set_aside"], p["lead_by"]) == ("lead", 8, "Sam")
    r = state(cl, jid)
    assert (r["status"], r["stop"]) == ("paused", {"reason": "Bad tags", "damaged": 8})      # not asked again by Stop
    for status in ("running", "complete"):
        assert roll(cl, jid, 1, status, 409)["problem"]["id"] == p["id"]
        assert "approved" in roll(cl, jid, 1, status, 409, problem={"id": p["id"], "fix": "New antenna position"})["error"]
    assert state(cl, jid)["status"] == "paused"
    roll(cl, jid, 1, "running", problem={"id": p["id"], "fix": "New antenna position", "approved_by": "Dana"})
    assert state(cl, jid)["status"] == "running"
    done = cl.get(f"/api/jobs/{jid}").get_json()["problems"][0]
    assert (done["result"], done["approved_by"], done["set_aside"]) == ("fixed", "Dana", 8)
    assert serials(jm) == before


def test_reset_does_not_get_round_the_lead(cl, jid):
    p = say(cl, jid, "lead", fault="mid_run")
    roll(cl, jid, 1, "pending")
    start = {"printer": "P1", "operator": "Sam", "checks": {"skip": "No scanner here"}}
    r = cl.post(f"/api/jobs/{jid}/rolls/1/printer", json=start)
    assert r.status_code == 409 and r.get_json()["problem"]["id"] == p["id"]
    end = {"id": p["id"], "fix": "Restart approved", "approved_by": "Dana"}
    assert cl.post(f"/api/jobs/{jid}/rolls/1/printer", json={**start, "problem": end}).status_code == 200


def test_an_open_problem_is_ended_before_the_roll_is_done(cl, jid):
    p = say(cl, jid, "check", step=0)
    roll(cl, jid, 1, "paused", reason="End of day")
    roll(cl, jid, 1, "running")                                                              # the operator's own: free to go on
    assert roll(cl, jid, 1, "complete", 409)["problem"]["id"] == p["id"]
    assert "what fixed it" in roll(cl, jid, 1, "complete", 409, problem={"id": p["id"], "fix": " "})["error"]
    roll(cl, jid, 1, "complete", problem={"id": p["id"], "fix": "Calibrated"})


@pytest.mark.parametrize("more, code", [
    ({"fault": "nope"}, 400), ({"fault": ["void"]}, 400), ({"fault": "other"}, 400), ({"step": 99}, 400), ({"step": -1}, 400), ({"step": True}, 400),
    ({"step": "0"}, 400), ({"damaged": "x"}, 400), ({"damaged": 10**8}, 400), ({"id": 99}, 409), ({"n": 2}, 409), ({"n": 999}, 404), ({"do": "drop"}, 400)])
def test_refused_and_nothing_is_kept(jm, cl, jid, more, code):
    do = more.pop("do", "lead") if "do" in more else "lead"
    say(cl, jid, do, code=code, **more)
    assert _sql(jm, "SELECT * FROM printer_problems") == [] and state(cl, jid)["status"] == "running"


def test_two_pcs_on_one_problem(cl, jid):
    p = say(cl, jid, "check", step=0)
    say(cl, jid, "check", step=1, code=409)                                                  # the other PC doesn't know about it
    say(cl, jid, "fixed", id=p["id"], fix="Calibrated")
    say(cl, jid, "fixed", id=p["id"], fix="Again", code=409)
    say(cl, jid, "check", step=1, id=p["id"], code=409)


def test_archived_and_cancelled_jobs_are_left_alone(cl, jid):
    assert cl.patch(f"/api/jobs/{jid}", json={"status": "Cancelled"}).status_code == 200
    say(cl, jid, "lead", code=409)


def test_the_list_never_gives_a_leads_job_to_an_operator():
    from source import load
    m = load("jobmanager.printer_problems")
    assert len({f["key"] for f in m.FAULTS}) == len(m.FAULTS) and "Printer problem" in load("jobmanager.roll_stops").REASONS
    assert all(m.stop_reason(f["key"]) in load("jobmanager.roll_stops").REASONS for f in m.FAULTS)
    for f in m.FAULTS:
        assert f["steps"] and f["lead"] and len(set(f["steps"])) == len(f["steps"]), f["key"]
        for s in f["steps"]:
            assert not any(w in s.lower() for w in ("rfid power", "raise", "lower the", "serial", "resend", "firmware")), s

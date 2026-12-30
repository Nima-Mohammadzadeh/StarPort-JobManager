"""What others changed while a PC was not in use (jobmanager/changes.py, GET /api/changes)."""
import pytest

HOLD = {"reason": "Material", "waiting_on": "Purchasing", "note": ""}


@pytest.fixture
def web(jm):
    c = jm.app.app.test_client()

    def newest():
        return int(c.get("/api/stamp").get_json()["stamp"].split("|")[2])

    def patch(job, name="Dana", **body):
        r = c.patch(f"/api/jobs/{job}", json=body, headers={"X-Operator": name})
        assert r.status_code == 200, r.get_json()

    def changes(*spans, **headers):
        r = c.get("/api/changes?between=" + ",".join(f"{a}-{b}" for a, b in spans), headers=headers)
        assert r.status_code == 200, r.get_json()
        return r.get_json()["items"]
    c.newest, c.edit, c.changes = newest, patch, changes
    return c


def _job(jm, n):
    return jm.job(n)["job"]["id"]


def _finish(jm, web, job):
    conn = jm.app.get_db()
    conn.execute("UPDATE jobs SET status='In Progress' WHERE id=?", (job,))
    conn.execute("DELETE FROM job_rolls WHERE job_id=?", (job,))
    conn.commit(); conn.close()
    conn = jm.app.get_db()
    from jobmanager import ready
    from datetime import datetime
    ready.passed(conn, dict(conn.execute("SELECT * FROM jobs WHERE id=?", (job,)).fetchone()), datetime.now())
    conn.commit(); conn.close()
    web.edit(job, status="Complete")


def test_the_four_sorts_of_change_are_listed(jm, web):
    held, moved, done = _job(jm, 1), _job(jm, 2), _job(jm, 3)
    left = web.newest()
    _job(jm, 4); _job(jm, 5)
    web.edit(held, status="On Hold", hold=HOLD)
    web.edit(moved, due_date="2027-01-15", notes="call first")
    _finish(jm, web, done)
    got = web.changes((left, web.newest()))
    assert [(i["kind"], [j["ticket"] for j in i["jobs"]]) for i in got] == [
        ("new", ["T4", "T5"]), ("hold", ["T1"]), ("due", ["T2"]), ("done", ["T3"])]
    assert got[1]["hold"] == "Material, waiting on Purchasing" and got[1]["who"] == "Dana"
    assert got[2]["due"] == "2027-01-15"


def test_only_what_is_still_true(jm, web):
    a, b, c = _job(jm, 1), _job(jm, 2), _job(jm, 3)
    left = web.newest()
    web.edit(a, status="On Hold", hold=HOLD); web.edit(a, status="Pending")
    _finish(jm, web, b); web.edit(b, status="Pending")
    web.edit(c, due_date="2027-01-15"); web.edit(c, status="Cancelled")
    gone = _job(jm, 4); web.delete(f"/api/jobs/{gone}")
    assert web.changes((left, web.newest())) == []


def test_other_edits_are_not_a_moved_due_date(jm, web):
    a = _job(jm, 1); left = web.newest()
    web.edit(a, notes="due date, maybe", po_number="77")
    assert web.changes((left, web.newest())) == []


def test_only_the_times_away_count(jm, web):
    a, b, c = _job(jm, 1), _job(jm, 2), _job(jm, 3)
    marks = [web.newest()]
    for j in (a, b, c):
        web.edit(j, due_date="2027-01-15"); marks.append(web.newest())
    got = web.changes((marks[0], marks[1]), (marks[2], marks[3]))
    assert [i["jobs"][0]["ticket"] for i in got] == ["T1", "T3"]


def test_own_changes_are_left_out(jm, web):
    a, b = _job(jm, 1), _job(jm, 2); left = web.newest()
    web.edit(a, name="Dana", due_date="2027-01-15"); web.edit(b, name="Sam", due_date="2027-01-15")
    now = web.newest()
    assert [i["who"] for i in web.changes((left, now), **{"X-Operator": "dana"})] == ["Sam"]
    web.patch(f"/api/jobs/{a}", json={"due_date": "2027-02-01"}, headers={"X-Client": "tab-a"})
    assert web.changes((now, web.newest()), **{"X-Client": "tab-a"}) == []
    assert len(web.changes((now, web.newest()), **{"X-Client": "tab-b"})) == 1


@pytest.mark.parametrize("bad", ["", "5", "a-b", "1-2,", "-1-4", "1-2;DROP", "٣-٤", ",".join(["1-2"] * 51)])
def test_unreadable_spans_are_refused(web, bad):
    r = web.get("/api/changes", query_string={"between": bad})
    assert r.status_code == 400 and r.get_json()["error"]

"""A job's history keeps the old and new value of each changed detail, and Put back returns the old one."""
import sqlite3

import pytest


@pytest.fixture
def cl(jm):
    return jm.app.app.test_client()


def _items(cl, jid):
    return cl.get(f"/api/activity?job_id={jid}&limit=200").get_json()["items"]


def _job(cl, jid):
    return cl.get(f"/api/jobs/{jid}").get_json()["job"]


def _edit(cl, jid, who="Sam", **fields):
    r = cl.patch(f"/api/jobs/{jid}", json=fields, headers={"X-Operator": who})
    assert r.status_code == 200, r.get_json()
    return _items(cl, jid)[0]


def _back(cl, jid, line, field, who="Dana"):
    return cl.post(f"/api/jobs/{jid}/put-back", json={"activity_id": line["id"], "field": field, "operator": who})


def _values(line):
    return {c["field"]: (c["old"], c["new"], c.get("put_back")) for c in line["changes"]}


def test_an_edit_keeps_old_and_new_values(jm, cl):
    jid = jm.job(1)["job"]["id"]
    assert all(i["changes"] == [] for i in _items(cl, jid))
    line = _edit(cl, jid, due_date="2027-01-08", po_number="88213", customer="Acme")
    assert _values(line) == {"due_date": (None, "2027-01-08", True), "po_number": (None, "88213", True)}
    assert line["actor"] == "Sam" and "changed due date, po number" in line["message"]
    everyone = next(i for i in cl.get("/api/activity").get_json()["items"] if i["id"] == line["id"])
    assert [c["label"] for c in everyone["changes"]] == ["Due date", "PO"]


def test_put_back_returns_the_value_and_is_logged(jm, cl):
    jid = jm.job(1)["job"]["id"]
    _edit(cl, jid, due_date="2027-01-08")
    line = _edit(cl, jid, due_date="2027-01-15", notes="x")
    assert _back(cl, jid, line, "due_date").status_code == 200
    job = _job(cl, jid)
    assert job["due_date"] == "2027-01-08" and job["notes"] == "x"
    new = _items(cl, jid)[0]
    assert new["actor"] == "Dana" and new["message"].endswith("put back due date")
    assert _values(new) == {"due_date": ("2027-01-15", "2027-01-08", True)}
    assert _values(_items(cl, jid)[1])["due_date"][2] is False      # done once
    assert _back(cl, jid, line, "due_date").status_code == 409


def test_put_back_to_empty(jm, cl):
    jid = jm.job(1)["job"]["id"]
    assert _back(cl, jid, _edit(cl, jid, po_number="88213"), "po_number").status_code == 200
    assert _job(cl, jid)["po_number"] is None


def test_only_the_latest_change_of_a_detail_can_be_put_back(jm, cl):
    jid = jm.job(1)["job"]["id"]
    first = _edit(cl, jid, inlay_type="EOS-241")
    _edit(cl, jid, inlay_type="Monza R6")
    _edit(cl, jid, inlay_type="EOS-241")                      # the same value again: still not the first change
    lines = [i for i in _items(cl, jid) if i["changes"]]
    assert [_values(i)["inlay_type"][2] for i in lines] == [True, False, False]
    r = _back(cl, jid, first, "inlay_type")
    assert r.status_code == 409 and "changed again" in r.get_json()["error"]
    assert _job(cl, jid)["inlay_type"] == "EOS-241"


def test_a_value_changed_without_a_line_is_not_overwritten(jm, cl):
    jid = jm.job(1)["job"]["id"]
    line = _edit(cl, jid, po_number="1")
    with jm.db.connect() as c:
        c.execute("UPDATE jobs SET po_number='2' WHERE id=?", (jid,)); c.commit()
    assert _back(cl, jid, line, "po_number").status_code == 409 and _job(cl, jid)["po_number"] == "2"


def test_put_back_has_the_checks_of_an_edit(jm, cl):
    jid = jm.job(1, ticket="T1")["job"]["id"]
    line = _edit(cl, jid, job_ticket="T9")
    jm.job(2, ticket="T1")                                    # someone else has the old ticket now
    r = _back(cl, jid, line, "job_ticket")
    assert r.status_code == 409 and "T1 already belongs" in r.get_json()["error"] and _job(cl, jid)["job_ticket"] == "T9"


def test_serials_rolls_and_quantity_are_never_changed(jm, cl):
    jid = jm.job(1, qty=100)["job"]["id"]
    r = cl.post(f"/api/jobs/{jid}/additions", json={"quantity": 30, "operator": "Sam"})
    assert r.status_code in (200, 201), r.get_json()
    line = next(i for i in _items(cl, jid) if i["kind"] == "data_added")
    assert _values(line) == {"total": (102, 132, False)}
    before = cl.get(f"/api/jobs/{jid}").get_json()
    r = _back(cl, jid, line, "total")
    assert r.status_code == 400 and "can't be put back" in r.get_json()["error"]
    _back(cl, jid, _edit(cl, jid, label_size="9 x 9"), "label_size")
    after = cl.get(f"/api/jobs/{jid}").get_json()
    for k in ("rolls", "serial_ranges", "total_qty", "additions"):
        assert after[k] == before[k]


def test_bad_requests(jm, cl):
    one, two = jm.job(1)["job"]["id"], jm.job(2)["job"]["id"]
    line = _edit(cl, one, po_number="1")
    assert _back(cl, two, line, "po_number").status_code == 404          # another job's line
    assert _back(cl, one, line, "status").status_code == 404
    assert _back(cl, 999, line, "po_number").status_code == 404
    for body in ({}, {"activity_id": "x", "field": "po_number"}, {"activity_id": line["id"], "field": ["po_number"]}, []):
        assert cl.post(f"/api/jobs/{one}/put-back", json=body).status_code in (400, 404)
    assert _job(cl, one)["po_number"] == "1"


def test_lines_from_before_this_have_no_values(jm, cl):
    """An older database gets the column at the next start, with no new database version."""
    jid = jm.job(1)["job"]["id"]
    _edit(cl, jid, po_number="1")
    with jm.db.connect() as c:
        v = c.execute("PRAGMA user_version").fetchone()[0]
        c.execute("ALTER TABLE activity DROP COLUMN changes"); c.commit()
    jm.app.init_db(); jm.app.init_db()
    assert _items(cl, jid)[0]["changes"] == [] and _values(_edit(cl, jid, po_number="2")) == {"po_number": ("1", "2", True)}
    with jm.db.connect() as c:
        assert c.execute("PRAGMA user_version").fetchone()[0] == v


def test_the_restore_tool_keeps_the_values(jm):
    RB = jm.restore()
    def db(with_col):
        c = sqlite3.connect(":memory:"); c.row_factory = sqlite3.Row
        c.execute("CREATE TABLE activity (id INTEGER PRIMARY KEY, ts, job_id, kind, actor, message" + (", changes)" if with_col else ")"))
        return c
    for with_col in (True, False):
        cur, new = db(with_col), db(True)
        cur.execute("INSERT INTO activity (ts, job_id, kind, message) VALUES ('t', 1, 'edited', 'm')")
        if with_col:
            cur.execute("UPDATE activity SET changes='[1]'")
        RB._restore_activity(cur, new, {1: 5}, True)
        assert [tuple(r) for r in new.execute("SELECT job_id, changes FROM activity")] == [(5, "[1]" if with_col else None)]

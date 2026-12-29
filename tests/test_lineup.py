"""Printer line-up (jobmanager/lineup.py): which printer each waiting roll goes to, and in what order."""
import sqlite3
import threading

import pytest


@pytest.fixture
def cl(jm):
    return jm.app.app.test_client()


@pytest.fixture
def ids(jm):
    """Two jobs of three rolls each."""
    return [jm.job(n, qty=140)["job"]["id"] for n in (1, 2)]


def move(cl, job_id, rolls, printer, before=None, code=200):
    r = cl.post("/api/lineup", json={"rolls": [{"job_id": job_id, "roll_number": n} for n in rolls], "printer": printer,
                                     "before": before and {"job_id": before[0], "roll_number": before[1]}})
    assert r.status_code == code, r.get_json()
    return r.get_json()


def line(cl, name):
    p = next((p for p in cl.get("/api/lineup").get_json()["printers"] if p["name"] == name), None)
    return p and [(r["job_id"], r["roll_number"]) for r in p["next"]]


def free(cl):
    return {f["job_id"]: f["rolls"] for f in cl.get("/api/lineup").get_json()["free"]}


def start(cl, job_id, n, printer):
    assert cl.post(f"/api/jobs/{job_id}/rolls/{n}/printer", json={"printer": printer, "operator": "Sam"}).status_code == 200


def test_order_and_moves(cl, ids):
    a, b = ids
    assert free(cl) == {a: [1, 2, 3], b: [1, 2, 3]}
    move(cl, a, [1, 2, 3], "Printer 1")
    move(cl, b, [1], "printer 1", before=(a, 2))
    assert line(cl, "Printer 1") == [(a, 1), (b, 1), (a, 2), (a, 3)]
    assert free(cl) == {b: [2, 3]}
    move(cl, a, [3], "Printer 1", before=(a, 1))                      # a new place in the same line
    assert line(cl, "Printer 1") == [(a, 3), (a, 1), (b, 1), (a, 2)]
    move(cl, a, [1, 2], "Printer 1", before=(a, 2))                   # dropped on one of the rolls being moved
    assert line(cl, "Printer 1") == [(a, 3), (b, 1), (a, 1), (a, 2)]
    move(cl, a, [3], "Printer 2")
    assert (line(cl, "Printer 1"), line(cl, "Printer 2")) == ([(b, 1), (a, 1), (a, 2)], [(a, 3)])
    move(cl, a, [1, 2, 3], "")
    assert line(cl, "Printer 1") == [(b, 1)] and free(cl)[a] == [1, 2, 3]


def test_lining_up_starts_nothing_and_takes_no_serials(jm, cl, ids):
    look = lambda: [[tuple(r) for r in sqlite3.connect(jm.config.DB_PATH).execute(q)]
                    for q in ("SELECT * FROM job_rolls ORDER BY id", "SELECT * FROM serial_allocations", "SELECT id, status FROM jobs")]
    before = look()
    move(cl, ids[0], [1, 2], "Printer 1")
    assert look() == before


def test_a_started_roll_leaves_the_line_and_reset_puts_it_back(cl, ids):
    a = ids[0]
    move(cl, a, [1, 2, 3], "Printer 1")
    rolls = lambda: [r["lined_up"] for r in cl.get(f"/api/jobs/{a}").get_json()["rolls"]]
    assert rolls() == ["Printer 1"] * 3
    start(cl, a, 1, "Printer 2")                                      # on another printer than planned
    assert line(cl, "Printer 1") == [(a, 2), (a, 3)] and rolls() == [None, "Printer 1", "Printer 1"]
    now = [p["now"] for p in cl.get("/api/lineup").get_json()["printers"] if p["name"] == "Printer 2"][0]
    assert [(r["job_id"], r["roll_number"]) for r in now] == [(a, 1)]
    up = cl.get("/api/printers").get_json()["next"]
    assert (up["printer 1"]["job_id"], up["printer 1"]["roll_number"]) == (a, 2)
    move(cl, ids[1], [1], "Printer 1", before=(a, 1))                 # the roll it was dropped on had just started
    assert line(cl, "Printer 1") == [(ids[1], 1), (a, 2), (a, 3)]
    assert cl.post(f"/api/jobs/{a}/rolls/1", json={"status": "pending", "operator": "Sam"}).status_code == 200
    assert (a, 1) in line(cl, "Printer 1")


def test_what_cannot_be_moved(cl, ids):
    a, b = ids
    move(cl, a, [1], "Printer 1")
    start(cl, a, 2, "Printer 2")
    assert "already started" in move(cl, a, [2, 3], "Printer 1", code=409)["error"]
    assert line(cl, "Printer 1") == [(a, 1)]                          # none of them moved
    assert "Settings" in move(cl, a, [1], "Printer 99", code=400)["error"]
    assert "just changed" in move(cl, b, [1], "Printer 2", before=(a, 1), code=409)["error"]
    move(cl, a, [99], "Printer 1", code=404)
    cl.patch(f"/api/jobs/{b}", json={"status": "Cancelled"})
    assert "cancelled" in move(cl, b, [1], "Printer 1", code=409)["error"]
    for bad in ({}, {"rolls": "x"}, {"rolls": [1]}, {"rolls": [{"job_id": True, "roll_number": 1}]}, {"rolls": [{"job_id": 2 ** 70, "roll_number": 1}]},
                {"rolls": [{"job_id": a, "roll_number": 1}], "before": 5, "printer": "Printer 1"}):
        assert cl.post("/api/lineup", json=bad).status_code == 400, bad


def test_closed_and_deleted_jobs_leave_the_line(jm, cl, ids):
    a, b = ids
    move(cl, a, [1], "Printer 1"); move(cl, b, [1], "Printer 1")
    cl.patch(f"/api/jobs/{a}", json={"status": "Cancelled"})
    assert line(cl, "Printer 1") == [(b, 1)] and a not in free(cl)
    assert cl.delete(f"/api/jobs/{b}").status_code == 200
    assert line(cl, "Printer 1") == []
    assert sqlite3.connect(jm.config.DB_PATH).execute("SELECT COUNT(*) FROM roll_lineup WHERE job_id=?", (b,)).fetchone() == (0,)


def test_a_printer_taken_out_of_settings_keeps_its_rolls_in_sight(cl, ids):
    move(cl, ids[0], [1, 2], "Printer 4")
    cl.post("/api/settings", json={"printers": "Printer 1\nPrinter 2"})
    p = [p for p in cl.get("/api/lineup").get_json()["printers"] if p["name"] == "Printer 4"][0]
    assert not p["listed"] and len(p["next"]) == 2
    move(cl, ids[0], [1, 2], "Printer 1")
    assert line(cl, "Printer 4") is None


def test_not_lined_up_is_soonest_first(jm, cl):
    late, soon, none, first = [jm.job(n)["job"]["id"] for n in (1, 2, 3, 4)]
    for j, due in ((late, "2027-03-01"), (soon, "1/5/27")):
        assert cl.patch(f"/api/jobs/{j}", json={"due_date": due}).status_code == 200
    cl.post("/api/priority", json={"action": "add", "job_id": first})
    assert [f["job_id"] for f in cl.get("/api/lineup").get_json()["free"]] == [first, soon, late, none]


def test_activity_and_the_other_pcs(jm, cl, ids):
    items = lambda: [i["message"] for i in cl.get("/api/activity").get_json()["items"] if i["kind"] == "lineup"]
    move(cl, ids[0], [1, 2, 3], "Printer 1")
    assert items() == ["Acme T1: rolls 1–3 lined up for Printer 1"]
    conn = sqlite3.connect(jm.config.DB_PATH)
    conn.execute("UPDATE jobs SET updated_at='2020-01-01 00:00:00'"); conn.commit(); conn.close()
    was = cl.get("/api/stamp").get_json()["stamp"]
    move(cl, ids[0], [3], "Printer 1", before=(ids[0], 1))            # a new order: no activity line, but the others refresh
    assert len(items()) == 1 and cl.get("/api/stamp").get_json()["stamp"] != was
    move(cl, ids[0], [3], "")
    assert items()[0] == "Acme T1: roll 3 taken out of the line-up"


def test_two_people_moving_at_once_lose_nothing(jm, cl, ids):
    codes = []

    def go(job_id, n):
        r = jm.app.app.test_client().post("/api/lineup", json={"rolls": [{"job_id": job_id, "roll_number": n}], "printer": "Printer 1"})
        codes.append(r.status_code)
    ts = [threading.Thread(target=go, args=(j, n)) for j in ids for n in (1, 2, 3)]
    [t.start() for t in ts]; [t.join() for t in ts]
    assert codes == [200] * 6 and len(set(line(cl, "Printer 1"))) == 6
    pos = [r[0] for r in sqlite3.connect(jm.config.DB_PATH).execute("SELECT pos FROM roll_lineup ORDER BY pos")]
    assert pos == [1, 2, 3, 4, 5, 6]

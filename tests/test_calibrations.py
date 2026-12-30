"""The RFID calibration that worked last time (jobmanager/calibrations.py): one shown per printer for a job's inlay."""
import sqlite3

import pytest

from source import load

CAL = load("jobmanager.calibrations")


@pytest.fixture
def cl(jm):
    return jm.app.app.test_client()


def make(jm, cl, n, inlay="Nova M730", size="4 x 2"):
    job = jm.job(n)["job"]["id"]
    r = cl.patch(f"/api/jobs/{job}", json={"inlay_type": inlay, "label_size": size})
    assert r.status_code == 200, r.get_json()
    return job


def save(cl, job, code=200, **data):
    body = {"job_id": job, "printer": "Printer 1", "result": "pass", "antenna": "Internal", "slide": "3", "operator": "Sam", **data}
    r = cl.post("/api/calibrations", json=body)
    assert r.status_code == code, r.get_json()
    return r.get_json()


def seen(cl, job):
    v = cl.get(f"/api/jobs/{job}").get_json()["calibrations"]
    return v and {p["printer"]: p for p in v["printers"]}


def test_the_next_job_with_the_inlay_shows_what_worked(jm, cl):
    a, b, other = make(jm, cl, 1), make(jm, cl, 2, "NOVA-m730"), make(jm, cl, 3, "Dogbone")
    assert seen(cl, b) == {}
    save(cl, a, printer="printer 1", position="1.25 in", settings="NOVA730", note="Loop up")
    got = seen(cl, b)["Printer 1"]
    c = got["passed"]
    assert (c["antenna"], c["slide"], c["position"], c["settings"], c["note"], c["made_by"]) == ("Internal", "3", "1.25 in", "NOVA730", "Loop up", "Sam")
    assert c["ticket"] and c["other_size"] is False and got["failed"] is None
    assert seen(cl, other) == {}


def test_the_latest_pass_shows_and_a_later_fail_is_said(jm, cl):
    job = make(jm, cl, 1)
    save(cl, job, slide="1"); save(cl, job, slide="2")
    save(cl, job, result="fail", slide="6")
    p = seen(cl, job)["Printer 1"]
    assert (p["passed"]["slide"], p["failed"]["slide"]) == ("2", "6")
    save(cl, job, slide="4")
    p = seen(cl, job)["Printer 1"]
    assert (p["passed"]["slide"], p["failed"]) == ("4", None)


def test_the_same_label_size_comes_first(jm, cl):
    small, large, third = make(jm, cl, 1, size="4 x 2"), make(jm, cl, 2, size='4" x 6"'), make(jm, cl, 3, size="2 x 1")
    save(cl, small, slide="1"); save(cl, large, slide="2")
    assert seen(cl, small)["Printer 1"]["passed"]["slide"] == "1"
    assert seen(cl, large)["Printer 1"]["passed"]["slide"] == "2"
    c = seen(cl, third)["Printer 1"]["passed"]
    assert (c["slide"], c["other_size"]) == ("2", True)


def test_a_fail_on_another_size_is_not_said(jm, cl):
    a, b = make(jm, cl, 1, size="4 x 2"), make(jm, cl, 2, size="4 x 6")
    save(cl, a, result="fail")
    assert seen(cl, b) == {} and seen(cl, a)["Printer 1"]["failed"]


def test_removing_a_mistake_brings_back_the_one_before(jm, cl):
    job = make(jm, cl, 1)
    save(cl, job, slide="1"); wrong = save(cl, job, slide="9")["id"]
    assert cl.post(f"/api/calibrations/{wrong}/remove", json={}).status_code == 400          # no name
    assert cl.post(f"/api/calibrations/{wrong}/remove", json={"operator": "Kim"}).status_code == 200
    assert cl.post(f"/api/calibrations/{wrong}/remove", json={"operator": "Kim"}).status_code == 404
    assert seen(cl, job)["Printer 1"]["passed"]["slide"] == "1"


def test_what_is_refused(jm, cl):
    job, bare = make(jm, cl, 1), make(jm, cl, 2, "N/A")
    assert seen(cl, bare) is None
    save(cl, bare, 400)
    for bad in ({"printer": "Toaster"}, {"printer": ""}, {"result": "maybe"}, {"antenna": "Sideways"}, {"operator": ""},
                {"slide": "", "position": "", "settings": ""}, {"position": "x" * 41}, {"slide": "x" * 21}):
        save(cl, job, 400, **bad)
    save(cl, 9999, 404); save(cl, "1", 404); save(cl, True, 404)
    assert seen(cl, job) == {}
    save(cl, job, result="fail", slide="")                                                  # a fail needs no settings


def test_it_is_in_the_jobs_history_and_other_screens_refresh(jm, cl):
    job = make(jm, cl, 1)
    was = cl.get("/api/stamp").get_json()["stamp"]
    one = save(cl, job, position="1.25 in", settings="NOVA730")["id"]
    now = cl.get("/api/stamp").get_json()["stamp"]
    assert now != was
    c = sqlite3.connect(jm.config.DB_PATH)
    who, text = c.execute("SELECT actor, message FROM activity WHERE kind='calibration'").fetchone(); c.close()
    assert who == "Sam" and text.endswith("RFID calibration passed on Printer 1 for Nova M730 — internal antenna, slide 3, tag position 1.25 in, saved as NOVA730")
    cl.post(f"/api/calibrations/{one}/remove", json={"operator": "Kim"})
    assert cl.get("/api/stamp").get_json()["stamp"] != now


def test_records_stay_when_their_job_is_deleted(jm, cl):
    a, b = make(jm, cl, 1), make(jm, cl, 2)
    save(cl, a)
    assert cl.delete(f"/api/jobs/{a}").status_code == 200
    assert seen(cl, b)["Printer 1"]["passed"]["slide"] == "3"


def test_other_pages_can_ask_by_inlay(jm, cl):
    save(cl, make(jm, cl, 1))
    ask = lambda **q: cl.get("/api/calibrations", query_string=q).get_json()["calibrations"]
    assert ask(inlay="nova_m730", size="4x2")["printers"][0]["passed"]["other_size"] is False
    assert ask(inlay="nova m730")["printers"][0]["passed"]["other_size"] is True
    assert ask() is None


def test_restore_keeps_a_removal_and_the_backups_own():
    def db(rows):
        c = sqlite3.connect(":memory:"); c.row_factory = sqlite3.Row
        CAL.init_schema(c)
        c.executemany("INSERT INTO printer_calibrations (printer, inlay, inlay_key, result, slide, made_at, undone) VALUES ('P1','A','a','pass',?,'2026-01-01 00:00:00',?)", rows)
        return c
    new = db([("1", 0), ("2", 0)])
    CAL.restore(db([("1", 1), ("3", 0)]), new)
    assert sorted(tuple(r) for r in new.execute("SELECT slide, undone FROM printer_calibrations")) == [("1", 1), ("2", 0), ("3", 0)]
    CAL.restore(sqlite3.connect(":memory:"), new)                                            # a database from before this existed
    assert new.execute("SELECT COUNT(*) FROM printer_calibrations").fetchone()[0] == 3

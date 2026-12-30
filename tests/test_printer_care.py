"""Printer cleaning reminders (jobmanager/printer_care.py): labels and jams since the last cleaning, and who cleaned it."""
import sqlite3

import pytest

EARLY = "2026-01-01 08:00:00"


def sql(jm, text, *args):
    c = sqlite3.connect(jm.config.DB_PATH)
    out = c.execute(text, args).fetchall()
    c.commit(); c.close()
    return out


@pytest.fixture
def cl(jm):
    """Counting began long ago, so rolls done during a test are after it."""
    sql(jm, "UPDATE printer_cleanings SET cleaned_at=?", EARLY)
    return jm.app.app.test_client()


def care(cl, name="Printer 1"):
    return next(p for p in cl.get("/api/lineup").get_json()["printers"] if p["name"] == name)["care"]


def roll(cl, job, n, **data):
    r = cl.post(f"/api/jobs/{job}/rolls/{n}", json={"operator": "Sam", **data})
    assert r.status_code == 200, r.get_json()


def run(cl, job, n, printer="Printer 1"):
    assert cl.post(f"/api/jobs/{job}/rolls/{n}/printer", json={"printer": printer, "operator": "Sam"}).status_code == 200
    roll(cl, job, n, status="complete")


def cleaned(cl, last, printer="Printer 1", who="Sam", code=200):
    r = cl.post("/api/printers/cleaned", json={"printer": printer, "operator": who, "last": last})
    assert r.status_code == code, r.get_json()
    return r.get_json()


def back(jm, minutes=1):
    """Everything so far happened a little earlier, so what comes next is after it."""
    for t, c in (("printer_cleanings", "cleaned_at"), ("job_rolls", "completed_at"), ("roll_stops", "stopped_at")):
        sql(jm, f"UPDATE {t} SET {c}=datetime({c}, ?) WHERE {c} IS NOT NULL", f"-{minutes} minutes")


def test_labels_count_per_printer_until_it_is_cleaned(jm, cl):
    job = jm.job(1, qty=140)["job"]["id"]                              # rolls of 50, 50 and 40
    q = [r["quantity"] for r in cl.get(f"/api/jobs/{job}").get_json()["rolls"]]
    cl.post("/api/settings", json={"clean_every": q[0] + q[1]})
    run(cl, job, 1, "printer 1"); run(cl, job, 3, "Printer 2")
    c = care(cl)
    assert (c["labels"], c["state"], c["at"], c["id"]) == (q[0], "", None, None)
    assert care(cl, "Printer 2")["labels"] == q[2] and care(cl, "Printer 3")["labels"] == 0
    run(cl, job, 2)
    assert (care(cl)["labels"], care(cl)["state"]) == (q[0] + q[1], "due")
    back(jm)
    cleaned(cl, None)
    c = care(cl)
    assert (c["labels"], c["state"], c["by"], c["undo"]) == (0, "", "Sam", True)
    assert care(cl, "Printer 2")["labels"] == q[2]                     # only the one that was cleaned
    assert cl.get("/api/activity").get_json()["items"][0]["message"] == "Printer 1 cleaned"


def test_soon_comes_before_due(jm, cl):
    job = jm.job(1, qty=100)["job"]["id"]
    run(cl, job, 1)
    n = care(cl)["labels"]
    for every, state in ((n + 1, "soon"), (n, "due"), (n * 10, "")):
        cl.post("/api/settings", json={"clean_every": every})
        assert care(cl)["state"] == state


def test_only_label_jams_count_and_only_since_cleaning(jm, cl):
    job = jm.job(1, qty=140)["job"]["id"]
    cl.post(f"/api/jobs/{job}/rolls/1/printer", json={"printer": "Printer 1", "operator": "Sam"})
    for why in ("Label jam", "Ribbon ran out", "Label jam"):
        roll(cl, job, 1, status="paused", reason=why); roll(cl, job, 1, status="running")
    assert care(cl)["jams"] == 2 and care(cl)["labels"] == 0           # not done yet, so no labels
    back(jm)
    cleaned(cl, None)
    assert care(cl)["jams"] == 0
    back(jm)
    roll(cl, job, 1, status="paused", reason="Label jam")
    assert care(cl)["jams"] == 1


def test_undo_puts_the_count_back(jm, cl):
    job = jm.job(1, qty=100)["job"]["id"]
    run(cl, job, 1)
    was = care(cl)
    back(jm)
    cleaned(cl, None)
    first = care(cl)["id"]
    assert cl.post(f"/api/printers/cleaned/{first}/undo", json={}).status_code == 200
    assert (care(cl)["labels"], care(cl)["at"]) == (was["labels"], None)
    assert cl.post(f"/api/printers/cleaned/{first}/undo", json={}).status_code == 409
    cleaned(cl, None)
    sql(jm, "UPDATE printer_cleanings SET cleaned_at='2026-01-02 08:00:00' WHERE undone=0 AND printer<>''")
    c = care(cl)
    assert not c["undo"] and "today" in cl.post(f"/api/printers/cleaned/{c['id']}/undo", json={}).get_json()["error"]
    start = sql(jm, "SELECT id FROM printer_cleanings WHERE printer=''")[0][0]
    assert cl.post(f"/api/printers/cleaned/{start}/undo", json={}).status_code == 404


def test_two_people_cannot_record_the_same_cleaning(jm, cl):
    cleaned(cl, None)
    assert "just changed" in cleaned(cl, None, who="Priya", code=409)["error"]
    cleaned(cl, care(cl)["id"], who="Priya")
    assert care(cl)["by"] == "Priya"


def test_what_is_refused(jm, cl):
    cleaned(cl, None, printer="Printer 99", code=400)
    cleaned(cl, None, printer="", code=400)
    cleaned(cl, None, who="", code=400)
    cleaned(cl, {"x": 1}, code=409)
    for bad in (-1, "many", True, [1]):
        assert cl.post("/api/settings", json={"clean_every": bad}).status_code == 400, bad


def test_the_setting(jm, cl):
    now = lambda: cl.get("/api/meta").get_json()["settings"]["clean_every"]
    assert now() == 250000
    cl.post("/api/settings", json={"clean_every": 0})
    assert now() == 0 and care(cl) is None                             # off
    cl.post("/api/settings", json={"clean_every": ""})
    assert now() == 250000


def test_work_from_before_the_update_does_not_count(jm):
    cl, job = jm.app.app.test_client(), jm.job(1, qty=100)["job"]["id"]
    run(cl, job, 1)
    sql(jm, "UPDATE job_rolls SET completed_at=?", EARLY)
    sql(jm, "DROP TABLE printer_cleanings")
    jm.app.init_db(); jm.app.init_db()
    assert care(cl)["labels"] == 0
    assert sql(jm, "SELECT COUNT(*) FROM printer_cleanings") == [(1,)]


def test_restore_keeps_cleanings_and_does_not_bring_back_an_undone_one(jm, cl):
    import os
    cleaned(cl, None)
    z = os.path.join(jm.backups, jm.app.make_backup()["file"])
    cl.post(f"/api/printers/cleaned/{care(cl)['id']}/undo", json={})
    cleaned(cl, None, printer="Printer 2", who="Priya")
    rb = jm.restore(); rb.app_is_running = lambda: False
    rb.apply_restore(z)
    jm.app.init_db()
    assert care(cl)["id"] is None and care(cl, "Printer 2")["by"] == "Priya"
    assert sql(jm, "SELECT COUNT(*) FROM printer_cleanings WHERE printer=''") == [(1,)]

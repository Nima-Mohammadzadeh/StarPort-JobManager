"""Database guide: which data file each roll prints from, confirmations before a database change, problem reports."""
import os

import pytest


def make(jm, n=1, qty=980, lpr=200, qty_db=300):
    # 980 x 1.02 overage = 1000 labels: rolls of 200, files of 300 -> DB1 1-300, DB2 301-600, DB3 601-900, DB4 901-1000
    res, code = jm.app.create_job({"customer": "Acme", "title": f"Item {n}", "job_ticket": f"T{n}", "upc": jm.upc(n),
                                   "quantity": qty, "lpr": lpr, "qty_db": qty_db, "overage_pct": 2})
    assert code == 201, res
    return res["job"]["id"]


def guide(cl, jid):
    return cl.get(f"/api/jobs/{jid}").get_json()["db_guide"]


def start(cl, jid, n, printer="P1", ack=None, who="Sam"):
    body = {"printer": printer, "operator": who}
    if ack is not None:
        body["db_ack"] = ack
    return cl.post(f"/api/jobs/{jid}/rolls/{n}/printer", json=body)


def complete(cl, jid, n, ack=None):
    body = {"status": "complete", "operator": "Sam"}
    if ack is not None:
        body["db_ack"] = ack
    return cl.post(f"/api/jobs/{jid}/rolls/{n}", json=body)


def test_plan_files_and_segments(jm):
    cl = jm.app.app.test_client()
    jid = make(jm)
    g = guide(cl, jid)
    assert g["multi"] is True
    assert [f["records"] for f in g["files"]] == [300, 300, 300, 100]
    assert [f["label"] for f in g["files"]] == ["DB 1", "DB 2", "DB 3", "DB 4"]
    assert all(f["name"] and "_DB" in f["name"] and not f["missing"] for f in g["files"])
    # roll 2 = labels 201-400: DB1 records 201-300, then DB2 records 1-100 starting at its label 101
    segs = g["rolls"]["2"]
    assert [(s["key"], s["from"], s["to"], s["at"]) for s in segs] == [("O:1", 201, 300, 1), ("O:2", 1, 100, 101)]
    # serials follow on across the split
    assert segs[1]["serial_from"] == segs[0]["serial_to"] + 1
    assert g["status"] in ("ok", "soon") and g["clear"] is True


def test_single_file_job_never_asks(jm):
    cl = jm.app.app.test_client()
    jid = jm.job(5)["job"]["id"]            # no qty_db: one file
    g = guide(cl, jid)
    assert g["multi"] is False and len(g["files"]) == 1
    assert start(cl, jid, 1).status_code == 200
    assert complete(cl, jid, 1).status_code == 200


def test_start_asks_to_confirm_the_database(jm):
    cl = jm.app.app.test_client()
    jid = make(jm)
    r = start(cl, jid, 1)
    assert r.status_code == 409
    d = r.get_json()
    assert d["problem"] == "db_change" and d["need"][0]["key"] == "O:1"
    assert "DB 1" in d["error"]
    # nothing changed
    rolls = cl.get(f"/api/jobs/{jid}").get_json()["rolls"]
    assert rolls[0]["status"] == "pending" and not rolls[0]["printer"]
    # wrong file refused
    assert start(cl, jid, 1, ack="O:2").status_code == 409
    assert start(cl, jid, 1, ack="O:1").status_code == 200
    g = guide(cl, jid)
    assert g["printer_files"]["p1"] == "O:1"
    assert any(e["kind"] == "loaded" and e["roll_number"] == 1 and e["file_key"] == "O:1" for e in g["events"])


def test_crossing_roll_needs_switch_before_complete(jm):
    cl = jm.app.app.test_client()
    jid = make(jm)
    start(cl, jid, 1, ack="O:1"); complete(cl, jid, 1)
    # roll 2 starts in DB1 again on the same printer: no question
    assert start(cl, jid, 2).status_code == 200
    g = guide(cl, jid)
    assert g["status"] == "action" and g["clear"] is False
    assert g["switches"][0]["roll_number"] == 2 and g["switches"][0]["at"] == 101
    assert "label 101" in g["action"]
    r = complete(cl, jid, 2)
    assert r.status_code == 409 and r.get_json()["problem"] == "db_switch"
    assert cl.get(f"/api/jobs/{jid}").get_json()["rolls"][1]["status"] == "running"
    assert complete(cl, jid, 2, ack=["O:2"]).status_code == 200
    g = guide(cl, jid)
    assert g["printer_files"]["p1"] == "O:2"
    # roll 3 (labels 401-600) is all DB2, already loaded on P1
    assert start(cl, jid, 3).status_code == 200


def test_confirm_switch_early(jm):
    cl = jm.app.app.test_client()
    jid = make(jm)
    start(cl, jid, 2, ack="O:1")
    r = cl.post(f"/api/jobs/{jid}/rolls/2/db-confirm", json={"file_key": "O:2", "operator": "Lan"})
    assert r.status_code == 200
    assert r.get_json()["db_guide"]["switches"] == []
    assert complete(cl, jid, 2).status_code == 200
    assert cl.post(f"/api/jobs/{jid}/rolls/3/db-confirm", json={"file_key": "O:4"}).status_code == 400


def test_other_printer_asks_again(jm):
    cl = jm.app.app.test_client()
    jid = make(jm)
    start(cl, jid, 1, ack="O:1")
    # moving the running roll to another printer: that printer has nothing confirmed yet
    r = cl.post(f"/api/jobs/{jid}/rolls/1/printer", json={"printer": "P2", "operator": "Sam"})
    assert r.status_code == 409
    assert cl.get(f"/api/jobs/{jid}").get_json()["rolls"][0]["printer"] == "P1"


def test_bulk_tools_do_not_ask(jm):
    cl = jm.app.app.test_client()
    jid = make(jm)
    r = cl.post(f"/api/jobs/{jid}/rolls/bulk", json={"roll_numbers": [1, 2, 3], "status": "complete", "operator": "Sam"})
    assert r.status_code == 200 and r.get_json()["changed"] == [1, 2, 3]
    g = guide(cl, jid)
    assert g["files"][0]["state"] == "done" and g["files"][0]["left"] == 0
    assert g["current"]["key"] == "O:3"
    assert g["produced"] == 600


def test_next_change_and_soon(jm):
    cl = jm.app.app.test_client()
    jid = make(jm, qty=2940, lpr=100, qty_db=1000)    # 3000 labels, 30 rolls, 3 files of 1000
    g = guide(cl, jid)
    assert g["next"]["roll_number"] == 11 and g["next"]["inside"] is False
    assert g["next"]["labels_until"] == 1000
    assert g["status"] == "ok"
    cl.post(f"/api/jobs/{jid}/rolls/done-through", json={"roll_number": 9, "operator": "Sam"})
    g = guide(cl, jid)
    assert g["status"] == "soon" and g["next"]["labels_until"] == 100
    assert "DB 2" in g["action"]


def test_missing_file_is_an_error(jm):
    cl = jm.app.app.test_client()
    jid = make(jm)
    job = cl.get(f"/api/jobs/{jid}").get_json()["job"]
    data = os.path.join(job["folder_path"], "Data")
    victim = [f for f in os.listdir(data) if "_DB2" in f][0]
    os.remove(os.path.join(data, victim))
    g = guide(cl, jid)
    assert g["status"] == "error" and g["clear"] is False
    assert g["files"][1]["missing"] is True
    assert "DB 2" in g["action"]


def test_check_files(jm):
    cl = jm.app.app.test_client()
    jid = make(jm)
    r = cl.post(f"/api/jobs/{jid}/db-check", json={"operator": "Sam"}).get_json()
    assert r["ok"] is True and len(r["lines"]) == 4
    # a file with the wrong rows is caught
    job = cl.get(f"/api/jobs/{jid}").get_json()["job"]
    data = os.path.join(job["folder_path"], "Data")
    from openpyxl import load_workbook
    p = os.path.join(data, [f for f in os.listdir(data) if "_DB3" in f][0])
    wb = load_workbook(p); ws = wb.active; ws.delete_rows(ws.max_row); wb.save(p)
    r = cl.post(f"/api/jobs/{jid}/db-check", json={"operator": "Sam"}).get_json()
    assert r["ok"] is False
    assert any(l.startswith("DB 3") and "299 records" in l for l in r["lines"])
    assert r["db_guide"]["status"] == "error"


def test_problem_report(jm):
    cl = jm.app.app.test_client()
    jid = make(jm)
    start(cl, jid, 1, ack="O:1")
    r = cl.post(f"/api/jobs/{jid}/db-issues", json={"issue": "damaged", "roll_number": 1, "count": 3,
                                                   "note": "labels 40-42 torn", "operator": "Sam"})
    assert r.status_code == 200
    d = cl.get(f"/api/jobs/{jid}").get_json()
    e = [x for x in d["db_guide"]["events"] if x["kind"] == "issue"][0]
    assert e["issue"] == "damaged" and e["count"] == 3 and e["file_key"] == "O:1"
    assert any(n["roll_number"] == 1 and "Damaged labels: 3 labels" in n["body"] for n in d["notes"])
    # serials and rolls untouched
    assert d["rolls"][0]["quantity"] == 200
    bad = cl.post(f"/api/jobs/{jid}/db-issues", json={"issue": "damaged", "roll_number": 1, "count": 900})
    assert bad.status_code == 400
    assert cl.post(f"/api/jobs/{jid}/db-issues", json={"issue": "nope"}).status_code == 400
    assert cl.post(f"/api/jobs/{jid}/db-issues", json={"issue": "mismatch"}).status_code == 400


def test_reported_mismatch_stands_until_a_file_check_passes(jm):
    cl = jm.app.app.test_client()
    jid = make(jm)
    start(cl, jid, 1, ack="O:1")
    r = cl.post(f"/api/jobs/{jid}/db-issues", json={"issue": "mismatch", "roll_number": 1, "note": "wrong UPC", "operator": "Sam"})
    assert r.status_code == 200 and guide(cl, jid)["status"] == "error"
    complete(cl, jid, 1)                                 # finishing the roll doesn't make the report go away
    g = guide(cl, jid)
    assert g["status"] == "error" and "wrong UPC" in " ".join(g["problems"])
    data = os.path.join(cl.get(f"/api/jobs/{jid}").get_json()["job"]["folder_path"], "Data")
    name = next(f for f in os.listdir(data) if "_DB4" in f)
    os.rename(os.path.join(data, name), os.path.join(data, "aside.tmp"))
    assert cl.post(f"/api/jobs/{jid}/db-check", json={"operator": "Sam"}).get_json()["ok"] is False
    assert guide(cl, jid)["status"] == "error"           # a failed check doesn't clear it either
    os.rename(os.path.join(data, "aside.tmp"), os.path.join(data, name))
    assert cl.post(f"/api/jobs/{jid}/db-check", json={"operator": "Sam"}).get_json()["ok"] is True
    assert guide(cl, jid)["status"] != "error"


def test_additions_get_their_own_files(jm):
    cl = jm.app.app.test_client()
    jid = make(jm)
    r = cl.post(f"/api/jobs/{jid}/additions", json={"quantity": 400, "operator": "Sam", "reason": "more"})
    assert r.status_code in (200, 201), r.get_json()
    g = guide(cl, jid)
    labels = [f["label"] for f in g["files"]]
    assert labels[-2:] == ["ADD1 DB 1", "ADD1 DB 2"]
    assert all(not f["missing"] for f in g["files"]), [(f["label"], f["name"]) for f in g["files"]]


def test_special_job_has_no_guide(jm):
    cl = jm.app.app.test_client()
    res, code = jm.app.create_job({"customer": "Acme", "title": "Special", "job_ticket": "S1", "quantity": 100,
                                   "lpr": 50, "job_type": "special"})
    assert code == 201, res
    assert guide(cl, res["job"]["id"]) is None


def test_floor_job_carries_the_guide(jm):
    cl = jm.app.app.test_client()
    jid = make(jm)
    d = cl.get(f"/api/rewind/jobs/{jid}").get_json()
    assert d["db_guide"]["multi"] is True


def test_delete_job_removes_events(jm):
    cl = jm.app.app.test_client()
    jid = make(jm)
    start(cl, jid, 1, ack="O:1")
    assert cl.delete(f"/api/jobs/{jid}").status_code == 200
    conn = jm.app.get_db()
    assert conn.execute("SELECT COUNT(*) FROM db_events WHERE job_id=?", (jid,)).fetchone()[0] == 0
    conn.close()


def test_next_roll_on_same_printer_counts_as_confirmed(jm):
    cl = jm.app.app.test_client()
    jid = make(jm, qty=2940, lpr=100, qty_db=1000)
    start(cl, jid, 1, ack="O:1"); complete(cl, jid, 1)
    assert start(cl, jid, 2).status_code == 200        # P1 already has DB 1
    g = guide(cl, jid)
    assert g["unconfirmed"] == [] and g["status"] == "ok"


def test_roll_started_by_catch_up_tool_is_flagged(jm):
    cl = jm.app.app.test_client()
    jid = make(jm)
    cl.post(f"/api/jobs/{jid}/rolls/bulk", json={"roll_numbers": [1], "status": "running", "operator": "Sam"})
    conn = jm.app.get_db()
    conn.execute("UPDATE job_rolls SET printer='P9' WHERE job_id=? AND roll_number=1", (jid,)); conn.commit(); conn.close()
    g = guide(cl, jid)
    assert g["unconfirmed"] == [1] and g["status"] == "action" and g["clear"] is False
    cl.post(f"/api/jobs/{jid}/rolls/1/db-confirm", json={"file_key": "O:1", "operator": "Sam"})
    assert guide(cl, jid)["unconfirmed"] == []

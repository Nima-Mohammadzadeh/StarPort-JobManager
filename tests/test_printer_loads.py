"""Which database to load (printer_loads.py): the file each roll prints from, and asking before it runs on another."""
import os

import pytest


@pytest.fixture
def cl(jm):
    return jm.app.app.test_client()


def make(jm, qty=1000, lpr=300, qty_db=500, n=1):
    """Rolls of 300, 300, 300, 100 over files of 500: roll 2 runs over from DB1 (records 301-500) into DB2 (1-100)."""
    res, code = jm.app.create_job({"customer": "Acme", "title": "T", "job_ticket": f"T{n}", "upc": jm.upc(n), "quantity": qty,
                                   "overage_pct": 0, "lpr": lpr, "qty_db": qty_db})
    assert code == 201, res
    jid = res["job"]["id"]
    with jm.db.connect() as c:                       # the Ready to run checklist is not what is tested here
        c.execute("UPDATE jobs SET ready_state=NULL WHERE id=?", (jid,)); c.commit()
    return jid


def start(cl, jid, n, printer="P1", **kw):
    return cl.post(f"/api/jobs/{jid}/rolls/{n}/printer", json={"printer": printer, "operator": "Sam", **kw})


def set_to(cl, jid, n, status, **kw):
    return cl.post(f"/api/jobs/{jid}/rolls/{n}", json={"status": status, "operator": "Sam", **kw})


def detail(cl, jid):
    return cl.get(f"/api/jobs/{jid}").get_json()


def lines(cl, jid):
    return {x["roll_number"]: x for x in detail(cl, jid)["load"]["lines"]}


def state(cl, jid, n):
    return detail(cl, jid)["rolls"][n - 1]["status"]


def asked(r):
    assert r.status_code == 409, r.get_json()
    return r.get_json()["load"]


def ok(r):
    assert r.status_code == 200, r.get_json()


def log(jm, jid):
    with jm.db.connect() as c:
        return [r[0] for r in c.execute("SELECT message FROM activity WHERE job_id=? ORDER BY id", (jid,))]


def test_a_job_with_one_file_never_asks(jm, cl):
    jid = make(jm, qty_db=None)
    assert detail(cl, jid)["load"] is None
    ok(start(cl, jid, 1)); ok(set_to(cl, jid, 1, "complete")); ok(start(cl, jid, 2))


def test_a_job_with_no_data_has_no_box(jm, cl):
    res, code = jm.app.create_job({"customer": "X", "title": "T", "job_ticket": "S1", "job_type": "special", "quantity": 600, "lpr": 200})
    assert code == 201 and detail(cl, res["job"]["id"])["load"] is None


def test_the_whole_job(jm, cl):
    jid = make(jm)
    d = detail(cl, jid)
    assert [(f["label"], f["records"], f["done"]) for f in d["load"]["files"]] == [("DB1", 500, 0), ("DB2", 500, 0)]
    assert [f["name"] for f in d["load"]["files"]] == [f"{jm.upc(1)}_DB1.xlsx", f"{jm.upc(1)}_DB2.xlsx"]
    assert d["load"]["lines"][0]["state"] == "next" and d["load"]["lines"][0]["file"] == "0:1"

    need = asked(start(cl, jid, 1))
    assert (need["label"], need["from"], need["to"], need["had"]) == ("DB1", 1, 300, "")
    assert state(cl, jid, 1) == "pending"                                    # nothing was changed
    assert asked(start(cl, jid, 1, loaded="0:2"))["file"] == "0:1"           # the wrong file isn't an answer
    ok(start(cl, jid, 1, loaded="0:1"))
    assert "roll 1 on P1, DB1 loaded" in log(jm, jid)[-1]
    one = lines(cl, jid)[1]
    assert one["state"] == "soon" and "roll 2 runs over into DB2" in one["text"]
    ok(set_to(cl, jid, 1, "complete"))

    ok(start(cl, jid, 2))                                                    # P1 still has DB1
    two = lines(cl, jid)[2]
    assert (two["state"], two["confirm"]) == ("switch", "0:2")
    assert "After label 200 of the roll, load DB2 and print records 1–100" in two["text"]
    need = asked(set_to(cl, jid, 2, "complete"))
    assert (need["kind"], need["label"], need["at"]) == ("switch", "DB2", 201) and state(cl, jid, 2) == "running"
    ok(set_to(cl, jid, 2, "complete", loaded="0:2"))
    assert detail(cl, jid)["load"]["files"][0]["done"] == 500

    ok(start(cl, jid, 3))                                                    # P1 now has DB2
    assert lines(cl, jid)[3]["text"] == "No more database changes on this job."


def test_the_switch_can_be_confirmed_during_the_roll(jm, cl):
    jid = make(jm)
    ok(start(cl, jid, 2, loaded="0:1"))
    url = f"/api/jobs/{jid}/rolls/2/loaded"
    for bad in ("0:3", None, ["0:2"], {}):
        assert cl.post(url, json={"file": bad, "operator": "Sam"}).status_code == 409
    assert cl.post(f"/api/jobs/{jid}/rolls/3/loaded", json={"file": "0:2"}).status_code == 409      # not running
    ok(cl.post(url, json={"file": "0:2", "operator": "Sam"}))
    assert log(jm, jid)[-1].endswith("DB2 loaded on P1 for roll 2")
    assert cl.post(url, json={"file": "0:1"}).status_code == 409                                    # no way back
    ok(set_to(cl, jid, 2, "paused")); ok(set_to(cl, jid, 2, "running")); ok(set_to(cl, jid, 2, "complete"))


def test_each_printer_is_asked_by_itself(jm, cl):
    jid = make(jm)
    ok(start(cl, jid, 1, loaded="0:1"))
    assert asked(start(cl, jid, 3, "P2"))["label"] == "DB2"
    ok(start(cl, jid, 3, "P2", loaded="0:2"))
    assert asked(start(cl, jid, 1, "p2"))["had"] == "DB2"                    # moving a running roll; names ignore case
    ok(start(cl, jid, 1, "p2", loaded="0:1"))
    assert lines(cl, jid)[3]["state"] == "check" and "P2 last had DB1" in lines(cl, jid)[3]["text"]


def test_another_job_on_the_printer_asks_again(jm, cl):
    a, b = make(jm), make(jm, n=2, qty_db=None)
    ok(start(cl, a, 1, loaded="0:1")); ok(set_to(cl, a, 1, "paused"))
    ok(start(cl, b, 1))
    need = asked(set_to(cl, a, 1, "running"))
    assert need["had"] == "ticket T2" and state(cl, a, 1) == "paused"
    ok(set_to(cl, a, 1, "running", loaded="0:1"))
    ok(start(cl, b, 2)); assert cl.delete(f"/api/jobs/{b}").status_code == 200
    ok(set_to(cl, a, 1, "paused"))
    assert asked(set_to(cl, a, 1, "running"))["had"] == "another job"


def test_a_reset_roll_forgets_its_switch(jm, cl):
    jid = make(jm)
    ok(start(cl, jid, 2, loaded="0:1"))
    ok(cl.post(f"/api/jobs/{jid}/rolls/2/loaded", json={"file": "0:2"}))
    ok(set_to(cl, jid, 2, "pending"))
    assert asked(start(cl, jid, 2))["label"] == "DB1"
    ok(start(cl, jid, 2, loaded="0:1"))
    assert asked(set_to(cl, jid, 2, "complete"))["label"] == "DB2"


def test_added_data_has_its_own_file(jm, cl):
    jid = make(jm, qty=600, qty_db=None)
    ok(start(cl, jid, 1)); ok(set_to(cl, jid, 1, "complete"))
    assert cl.post(f"/api/jobs/{jid}/additions", json={"quantity": 300}).status_code == 201
    files = detail(cl, jid)["load"]["files"]
    assert [f["label"] for f in files] == ["Original", "ADD1"]
    assert all(f["name"] for f in files) and "_ADD1" in files[1]["name"]
    ok(start(cl, jid, 2))                                                    # P1 still has the original file
    assert asked(start(cl, jid, 3))["label"] == "ADD1"


def test_a_missing_file_is_said(jm, cl):
    jid = make(jm)
    d = detail(cl, jid)
    os.remove(os.path.join(d["job"]["folder_path"], "Data", d["load"]["files"][1]["name"]))
    assert [f["name"] for f in detail(cl, jid)["load"]["files"]] == [d["load"]["files"][0]["name"], ""]


def test_rolls_running_before_the_update_ask_to_be_checked(jm, cl):
    jid = make(jm)
    ok(start(cl, jid, 1, loaded="0:1"))
    with jm.db.connect() as c:
        c.execute("DROP TABLE printer_loads"); c.commit()
    jm.app.init_db()                                                         # the table is made at the next start
    one = lines(cl, jid)[1]
    assert (one["state"], one["confirm"]) == ("check", "0:1")
    ok(cl.post(f"/api/jobs/{jid}/rolls/1/loaded", json={"file": "0:1", "operator": "Sam"}))
    assert lines(cl, jid)[1]["state"] == "soon"


def test_office_tools_do_not_ask(jm, cl):
    jid = make(jm)
    ok(cl.post(f"/api/jobs/{jid}/rolls/bulk", json={"roll_numbers": [1, 2], "status": "running"}))
    ok(cl.post(f"/api/jobs/{jid}/rolls/bulk", json={"roll_numbers": [1, 2], "status": "complete"}))
    ok(cl.post(f"/api/jobs/{jid}/rolls/done-through", json={"roll_number": 4}))


def test_the_split_matches_the_data_files(jm):
    """The records said for each file are the rows really in it."""
    from openpyxl import load_workbook
    jid = make(jm, qty=1050, lpr=400, qty_db=300)                            # one roll over three files
    d = detail(jm.app.app.test_client(), jid)
    for f in d["load"]["files"]:
        ws = load_workbook(os.path.join(d["job"]["folder_path"], "Data", f["name"])).active
        assert ws.max_row - 1 == f["records"], f
    with jm.db.connect() as c:
        parts = jm.app.LOADS.plan(d["job"], d["rolls"], [])[1]
        assert [(p["label"], p["from"], p["to"], p["at"]) for p in parts[2]] == [("DB2", 101, 300, 1), ("DB3", 1, 200, 201)]
        assert [(p["label"], p["at"]) for p in parts[3]] == [("DB3", 1), ("DB4", 101)]

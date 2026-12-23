"""Giving an existing job its customer's data sheet: numbers, data file and roll tracker (app.add_data_sheet)."""
import os
import threading

import pytest
from openpyxl import load_workbook

ACME = {"customer": "Acme Tags", "first_serial": 500, "epc_column": "EPC",
        "columns": [{"header": "Prefix", "type": "text", "value": "AC0FFEE0"},
                    {"header": "Serial", "type": "serial", "digits": 16, "base": "dec"},
                    {"header": "EPC", "type": "combine", "template": "{Prefix}{Serial}"}]}
EPC = "AC0FFEE0{:016d}".format


@pytest.fixture
def cl(jm):
    c = jm.app.app.test_client()
    c.key = c.post("/api/custom-sheets", json=ACME).get_json()["sheet"]["sheet_key"]
    return c


def _job(jm, ticket="J1", customer="acme tags", **kw):
    """A special job made the plain way: rolls without EPCs, no data."""
    if customer.lower() == "acme tags":          # New job would pick the sheet by itself in the browser, not here
        kw.setdefault("lpr", 50)
    res, code = jm.app.create_job({"customer": customer, "title": "T", "job_ticket": ticket, "job_type": "special", "quantity": 120, **kw})
    assert code == 201, res
    return res["job"]


def _detail(cl, jid):
    return cl.get(f"/api/jobs/{jid}").get_json()


def _data(job):
    d = os.path.join(job["folder_path"], "Data")
    return sorted(os.listdir(d))


def _add(cl, jid, **body):
    return cl.post(f"/api/jobs/{jid}/data-sheet", json=body)


def test_preview_takes_nothing_then_the_job_gets_data_and_rolls(jm, cl):
    job = _job(jm)
    assert [r["epc_start"] for r in _detail(cl, job["id"])["rolls"]] == [None] * 3
    p = _add(cl, job["id"], preview=True).get_json()
    assert (p["total"], p["rolls"], p["replaces"], p["serial_start"], p["serial_end"]) == (120, 3, 3, 500, 619)
    assert [r["roll_number"] for r in p["shown"]] == [1, 2, 3] and p["shown"][-1]["epc_end"] == EPC(619)
    assert _data(job) == [] and jm.SHEETS.next_start(cl.key) == 500 and not _detail(cl, job["id"])["job"]["data_sheet"]

    r = _add(cl, job["id"], operator="Dana")
    assert r.status_code == 201 and r.get_json()["warnings"] == []
    d = _detail(cl, job["id"])
    assert d["job"]["data_sheet"] == cl.key and d["job"]["start_serial"] == 500
    assert [(x["quantity"], x["epc_start"], x["epc_end"]) for x in d["rolls"]] == \
        [(50, EPC(500), EPC(549)), (50, EPC(550), EPC(599)), (20, EPC(600), EPC(619))]
    assert _data(job) == ["J1_Serials.xlsx"]
    rows = list(load_workbook(os.path.join(job["folder_path"], "Data", "J1_Serials.xlsx")).active.iter_rows(values_only=True))
    assert len(rows) == 121 and rows[1][2] == EPC(500) and rows[-1][2] == EPC(619)
    sheets = [f for f in os.listdir(job["folder_path"]) if f.lower().endswith(".html")]
    assert any(EPC(619)[-5:] in open(os.path.join(job["folder_path"], f), encoding="utf-8").read() for f in sheets)   # the roll sheet
    with jm.db.connect() as c:
        actor, words = c.execute("SELECT actor, message FROM activity WHERE kind='data_added'").fetchone()
    assert actor == "Dana" and "serials 500–619" in words and "replaced the 3 roll(s)" in words

    # from here it is a data sheet job like any other
    assert cl.post("/api/rewind/lookup", json={"raw": EPC(555)}).get_json()["roll"]["roll_number"] == 2
    assert cl.post(f"/api/jobs/{job['id']}/additions", json={"quantity": 10}).get_json()["addition"]["serial_start"] == 620
    assert "already has a data sheet" in _add(cl, job["id"]).get_json()["error"]


def test_a_job_without_labels_per_roll_or_quantity_can_be_filled_in(jm, cl):
    job = _job(jm, lpr=None, quantity=None)
    assert "Quantity is required" in _add(cl, job["id"], preview=True).get_json()["error"]
    assert "Labels per roll is required" in _add(cl, job["id"], quantity=100, preview=True).get_json()["error"]
    r = _add(cl, job["id"], quantity="100", overage_pct="10", lpr="55", qty_db="60")
    assert r.status_code == 201, r.get_json()
    d = _detail(cl, job["id"])
    assert (d["job"]["quantity"], d["job"]["overage_pct"], d["job"]["lpr"], d["job"]["qty_db"], d["total_qty"]) == (100, 10, 55, 60, 110)
    assert [x["quantity"] for x in d["rolls"]] == [55, 55] and _data(job) == ["J1_DB1_Serials.xlsx", "J1_DB2_Serials.xlsx"]


def test_a_file_already_in_the_data_folder_is_never_written_over(jm, cl):
    job = _job(jm)
    mine = os.path.join(job["folder_path"], "Data", "J1_Serials.xlsx")
    open(mine, "w").write("from the customer")
    assert _add(cl, job["id"]).status_code == 201
    assert open(mine).read() == "from the customer" and _data(job) == ["J1 (2)_Serials.xlsx", "J1_Serials.xlsx"]


def test_refusals_change_nothing(jm, cl):
    upc = jm.job(1)["job"]
    assert "has a UPC" in _add(cl, upc["id"]).get_json()["error"]
    other = _job(jm, "O1", customer="No Sheet Co", lpr=50)
    r = _add(cl, other["id"])
    assert r.status_code == 404 and "Tools > Customer data sheets" in r.get_json()["error"]
    assert _add(cl, 999).status_code == 404
    job = _job(jm)
    for col, value, words in (("status", "Complete", "Reopen"), ("status", "Cancelled", "Reopen"), ("archived_at", "2026-12-01", "archived")):
        with jm.db.connect() as c:
            c.execute(f"UPDATE jobs SET {col}=? WHERE id=?", (value, job["id"])); c.commit()
        assert words in _add(cl, job["id"]).get_json()["error"]
        with jm.db.connect() as c:
            c.execute("UPDATE jobs SET status='Pending', archived_at=NULL WHERE id=?", (job["id"],)); c.commit()
    with jm.db.connect() as c:
        c.execute("UPDATE job_rolls SET status='running' WHERE job_id=? AND roll_number=1", (job["id"],)); c.commit()
    assert "have been started" in _add(cl, job["id"]).get_json()["error"]
    assert jm.SHEETS.next_start(cl.key) == 500 and _data(job) == []


def test_a_roll_started_meanwhile_wins_and_the_numbers_are_not_reused(jm, cl, monkeypatch):
    job = _job(jm)
    real = jm.app._write_job_sheet_files

    def slow(build, s):
        real(build, s)
        with jm.db.connect() as c:
            c.execute("UPDATE job_rolls SET status='running' WHERE job_id=? AND roll_number=1", (job["id"],)); c.commit()
    monkeypatch.setattr(jm.app, "_write_job_sheet_files", slow)
    r = _add(cl, job["id"])
    assert r.status_code == 409 and "started" in r.get_json()["error"]
    d = _detail(cl, job["id"])
    assert not d["job"]["data_sheet"] and len(d["rolls"]) == 3 and _data(job) == []
    assert jm.SHEETS.next_start(cl.key) == 620 and jm.SHEETS.history(cl.key)[0]["note"].startswith("VOID")


def test_a_failed_file_leaves_the_job_as_it_was(jm, cl, monkeypatch):
    job = _job(jm)

    def boom(*a, **k):
        raise OSError("disk full")
    monkeypatch.setattr(jm.app, "generate_seq_files", boom)
    r = _add(cl, job["id"])
    assert r.status_code == 500 and "stay recorded as used" in r.get_json()["error"]
    assert not _detail(cl, job["id"])["job"]["data_sheet"] and jm.SHEETS.next_start(cl.key) == 620


def test_two_clicks_take_one_set_of_numbers(jm, cl):
    job, codes = _job(jm), []
    ts = [threading.Thread(target=lambda: codes.append(_add(jm.app.app.test_client(), job["id"]).status_code)) for _ in range(4)]
    [t.start() for t in ts]; [t.join() for t in ts]
    assert sorted(codes) == [201, 409, 409, 409] and jm.SHEETS.next_start(cl.key) == 620


def test_built_in_sheets_work_too_and_the_sample_check_opens(jm, cl):
    cdo, go2 = _job(jm, "C1", customer="CDO", lpr=50), _job(jm, "G1", customer="GO2", lpr=50)
    with jm.db.connect() as c:
        c.execute("UPDATE jobs SET ready_state='open'"); c.commit()
    line = lambda j: next(l for l in _detail(cl, j["id"])["job"]["ready"]["lines"] if l["key"] == "encoding")
    assert line(cdo)["done"]
    assert _add(cl, cdo["id"]).status_code == 201 and not line(cdo)["done"]            # there are serials to check now
    assert _detail(cl, cdo["id"])["rolls"][0]["epc_start"]
    assert _add(cl, go2["id"], preview=True).get_json()["serial_start"] is None
    assert _add(cl, go2["id"]).status_code == 201 and len(_detail(cl, go2["id"])["rolls"]) == 3 and _data(go2) == ["G1_Serials.xlsx"]


def test_new_job_is_told_what_is_saved_for_each_sheet(jm, cl):
    cols = lambda: {s["key"]: [(c["header"], c["value"], c["kind"]) for c in s["columns"]] for s in cl.get("/api/meta").get_json()["data_sheets"]}
    before = cols()
    assert before[cl.key] == [("Prefix", "AC0FFEE0", "fixed"), ("Serial", f"{500:016d}", "counts"), ("EPC", EPC(500), "epc")]
    assert before["venture_seq"][0] == ("Prefix", "34083328448A2E", "fixed") and before["venture_seq"][2][2] == "epc"
    assert [k for _, _, k in before["excelta_seq"]] == ["fixed", "fixed", "counts", "counts", "epc"]
    assert next(v for k, v in before.items() if k.startswith("go2")) == []                # random: no next number
    assert _add(cl, _job(jm)["id"]).status_code == 201
    after = cols()[cl.key]
    assert after[0] == before[cl.key][0] and after[2] == ("EPC", EPC(620), "epc")         # same prefix, next number


def test_a_roll_sheet_that_cant_be_rewritten_is_a_plain_warning(jm, cl, monkeypatch):
    job = _job(jm)
    monkeypatch.setattr(jm.app, "regenerate_sheets", lambda job_id: ["[Errno 13] secret path"])
    r = _add(cl, job["id"])
    assert r.status_code == 201 and r.get_json()["warnings"] == ["Checklist / roll sheet not rewritten. Open the job and use Rewrite checklist."]


def test_refused_once_a_roll_is_rewound(jm, cl):
    job = _job(jm)
    r = cl.post(f"/api/jobs/{job['id']}/rolls/1/rewound", json={"operator": "Dana", "not_done_ok": True})
    assert r.status_code == 200, r.get_json()
    before = _detail(cl, job["id"])["rolls"]
    for body in ({"preview": True}, {"operator": "Dana"}):
        r = _add(cl, job["id"], **body)
        assert r.status_code == 409 and "rewound" in r.get_json()["error"], r.get_json()
    assert _detail(cl, job["id"])["rolls"] == before and _data(job) == [] and jm.SHEETS.next_start(cl.key) == 500


def test_new_rolls_count_past_the_old_ones_resets(jm, cl):
    job = _job(jm)
    for status in ("running", "pending"):
        r = cl.post(f"/api/jobs/{job['id']}/rolls/2", json={"status": status, "operator": "Sam"})
        assert r.status_code == 200, r.get_json()
    resets = lambda: [r["resets"] for r in cl.get(f"/api/rewind/jobs/{job['id']}").get_json()["rolls"]]
    assert resets() == [0, 1, 0]
    assert _add(cl, job["id"]).status_code == 201
    assert resets() == [2, 2, 2]                              # so no mark from before can match one

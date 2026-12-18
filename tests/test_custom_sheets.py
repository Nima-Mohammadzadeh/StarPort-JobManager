"""Customer data sheets set up in Tools (custom_sheets.py) and roll trackers built from a job's data file."""
import csv
import os

import pytest
from openpyxl import Workbook, load_workbook

ACME = {"customer": "Acme Tags", "first_serial": 500,
        "columns": [{"header": "Prefix", "type": "text", "value": "AC0FFEE0"},
                    {"header": "Serial", "type": "serial", "digits": 16, "base": "dec"},
                    {"header": "Barcode", "type": "combine", "template": "AT-{Serial:first 5}-{Serial:last 5}"},
                    {"header": "EPC", "type": "combine", "template": "{Prefix}{Serial}"}],
        "epc_column": "EPC"}


def _rows(path):
    wb = load_workbook(path, read_only=True)
    try:
        return list(wb.active.iter_rows(values_only=True))
    finally:
        wb.close()


def _files(res):
    d = os.path.join(res["folder_path"], "Data")
    return sorted(os.path.join(d, f) for f in os.listdir(d) if f.endswith(".xlsx"))


def _client(jm):
    return jm.app.app.test_client()


def test_preview_shows_rows(jm):
    r = _client(jm).post("/api/custom-sheets/preview", json=ACME).get_json()
    assert r["header"] == ["Prefix", "Serial", "Barcode", "EPC"]
    assert r["rows"][0] == ["AC0FFEE0", "0000000000000500", "AT-00000-00500", "AC0FFEE00000000000000500"]
    assert r["epc_length"] == 24 and r["max_serial"] == "9999999999999999"


@pytest.mark.parametrize("bad, words", [
    ({**ACME, "columns": []}, "at least one column"),
    ({**ACME, "epc_column": "Nope"}, "EPC"),
    ({**ACME, "columns": ACME["columns"][:1] + [{"header": "E", "type": "combine", "template": "{Prefix}x"}]}, "serial column"),
    ({**ACME, "columns": [{"header": "Serial", "type": "serial"}, {"header": "EPC", "type": "combine", "template": "{Nope}"}]}, "no column"),
    ({**ACME, "epc_column": "Prefix"}, "same on every label"),
    ({**ACME, "first_serial": 10 ** 17}, "doesn't fit"),
    ({**ACME, "columns": [{"header": "Serial", "type": "serial", "digits": 0}, {"header": "EPC", "type": "combine", "template": "AC0FFEE0{Serial}"}]}, "24 characters"),
    ({**ACME, "columns": [{"header": "Serial", "type": "serial", "digits": 16}, {"header": "EPC", "type": "combine", "template": "ACOFFEE0{Serial}"}]}, "hex"),
    ({**ACME, "columns": [{"header": "Serial", "type": "serial", "digits": 16}, {"header": "EPC", "type": "combine", "template": "3034ABCD{Serial}"}]}, "start with 30"),
    ({**ACME, "columns": [{"header": "Serial", "type": "serial", "digits": 16}, {"header": "EPC", "type": "combine", "template": "AC0FFEE0{Serial:last 8}AC0FFEE0"}]}, "count up"),
])
def test_bad_definitions_are_refused(jm, bad, words):
    r = _client(jm).post("/api/custom-sheets", json=bad)
    assert r.status_code == 400 and words in r.get_json()["error"]


def test_saved_sheet_makes_jobs_and_never_repeats(jm):
    cl = _client(jm)
    r = cl.post("/api/custom-sheets", json={**ACME, "operator": "Brett"})
    assert r.status_code == 201, r.get_json()
    key = r.get_json()["sheet"]["sheet_key"]
    meta = cl.get("/api/meta").get_json()
    assert any(d["key"] == key and d["custom"] for d in meta["data_sheets"]) and meta["seq_next"][key] == 500

    res, code = jm.app.create_job({"customer": "acme tags", "title": "Tag", "job_ticket": "A1", "job_type": "special",
                                   "data_sheet": key, "quantity": 120, "lpr": 50})
    assert code == 201, res
    rows = _rows(_files(res)[0])
    assert rows[0] == ("Prefix", "Serial", "Barcode", "EPC") and len(rows) == 121
    assert rows[1] == ("AC0FFEE0", "0000000000000500", "AT-00000-00500", "AC0FFEE00000000000000500")
    assert res["job"]["customer"] == "Acme Tags"
    rolls = cl.get(f"/api/jobs/{res['job']['id']}").get_json()["rolls"]
    assert [r["quantity"] for r in rolls] == [50, 50, 20]
    assert rolls[0]["epc_start"] == "AC0FFEE00000000000000500" and rolls[-1]["epc_end"] == "AC0FFEE00000000000000619"

    add = cl.post(f"/api/jobs/{res['job']['id']}/additions", json={"quantity": 10}).get_json()
    assert add["addition"]["serial_start"] == 620

    # survives a restart (registered again from the database)
    jm.load()
    b, code = jm.app.create_job({"customer": "Acme Tags", "title": "Tag 2", "job_ticket": "A2", "job_type": "special",
                                 "data_sheet": key, "quantity": 5, "lpr": 5})
    assert code == 201 and b["job"]["start_serial"] == 630


def test_one_sheet_per_customer_and_retire(jm):
    cl = _client(jm)
    key = cl.post("/api/custom-sheets", json=ACME).get_json()["sheet"]["sheet_key"]
    assert "already has" in cl.post("/api/custom-sheets", json=ACME).get_json()["error"]
    assert "already has" in cl.post("/api/custom-sheets", json={**ACME, "customer": "cdo"}).get_json()["error"]
    jm.app.create_job({"customer": "Acme Tags", "title": "T", "job_ticket": "R1", "job_type": "special",
                       "data_sheet": key, "quantity": 5, "lpr": 5})
    assert "Retire" in cl.delete(f"/api/custom-sheets/{key}").get_json()["error"]
    assert cl.post(f"/api/custom-sheets/{key}/retire", json={"retired": True}).status_code == 200
    assert key not in [d["key"] for d in cl.get("/api/meta").get_json()["data_sheets"]]
    res, code = jm.app.create_job({"customer": "Acme Tags", "title": "T", "job_ticket": "R2", "job_type": "special",
                                   "data_sheet": key, "quantity": 5, "lpr": 5})
    assert code == 400 and "retired" in res["error"]
    # a new sheet for the customer can start; its series is its own
    k2 = cl.post("/api/custom-sheets", json={**ACME, "first_serial": 1}).get_json()["sheet"]["sheet_key"]
    assert k2 != key


def test_unused_sheet_can_be_deleted(jm):
    cl = _client(jm)
    key = cl.post("/api/custom-sheets", json=ACME).get_json()["sheet"]["sheet_key"]
    assert cl.delete(f"/api/custom-sheets/{key}").status_code == 200
    assert cl.get("/api/custom-sheets").get_json()["sheets"] == []


# ── roll tracker from the data file ──────────────────────────────────────────
def _special(jm, qty=100, lpr=40):
    res, code = jm.app.create_job({"customer": "Zed", "title": "Item", "job_ticket": "Z1", "job_type": "special",
                                   "quantity": qty, "lpr": lpr})
    assert code == 201, res
    return res


def _write_xlsx(path, header, rows):
    wb = Workbook(); ws = wb.active; ws.append(header)
    for r in rows:
        ws.append(r)
    wb.save(path)


def test_rolls_from_customer_file(jm):
    res = _special(jm, qty=100, lpr=40)
    jid = res["job"]["id"]
    data = os.path.join(res["folder_path"], "Data")
    _write_xlsx(os.path.join(data, "cust_DB1.xlsx"), ["Serial Number", "Tag EPC"],
                [[n, f"E280{n:020X}"] for n in range(1000, 1060)])
    with open(os.path.join(data, "cust_DB2.csv"), "w", newline="") as fh:
        w = csv.writer(fh); w.writerow(["Serial Number", "Tag EPC"])
        w.writerows([[n, f"E280{n:020X}"] for n in range(1060, 1105)])
    cl = _client(jm)
    info = cl.get(f"/api/jobs/{jid}/data-files").get_json()
    assert [f["name"] for f in info["files"]] == ["cust_DB1.xlsx", "cust_DB2.csv"]
    assert info["files"][0]["epc"] == 1 and info["files"][0]["serial"] == 0
    body = {"files": ["cust_DB1.xlsx", "cust_DB2.csv"], "epc_column": 1, "serial_column": 0, "lpr": 25}
    pv = cl.post(f"/api/jobs/{jid}/rolls/from-data", json=body).get_json()
    assert pv["preview"] and pv["rows"] == 105 and pv["roll_count"] == 5
    assert any("105 labels" in w for w in pv["warnings"])          # job was for 100
    assert len(cl.get(f"/api/jobs/{jid}").get_json()["rolls"]) == 3  # preview changed nothing
    done = cl.post(f"/api/jobs/{jid}/rolls/from-data", json={**body, "apply": True}).get_json()
    assert done["success"]
    rolls = cl.get(f"/api/jobs/{jid}").get_json()["rolls"]
    assert [r["quantity"] for r in rolls] == [25, 25, 25, 25, 5]
    assert rolls[2]["serial_start"] == 1050 and rolls[2]["serial_end"] == 1074   # crosses the file boundary
    assert rolls[2]["epc_start"] == f"E280{1050:020X}" and rolls[-1]["epc_end"] == f"E280{1104:020X}"
    assert cl.get(f"/api/jobs/{jid}").get_json()["job"]["lpr"] == 25


def test_rolls_from_data_refused_once_started_or_outside_folder(jm):
    res = _special(jm, qty=10, lpr=5)
    jid = res["job"]["id"]
    _write_xlsx(os.path.join(res["folder_path"], "Data", "d.xlsx"), ["EPC"], [[f"AB{n:06d}"] for n in range(10)])
    cl = _client(jm)
    r = cl.post(f"/api/jobs/{jid}/rolls/from-data", json={"files": ["../d.xlsx"], "epc_column": 0, "lpr": 5})
    assert r.status_code == 400
    with jm.db.connect() as c:
        c.execute("UPDATE job_rolls SET status='running' WHERE job_id=? AND roll_number=1", (jid,)); c.commit()
    r = cl.post(f"/api/jobs/{jid}/rolls/from-data", json={"files": ["d.xlsx"], "epc_column": 0, "lpr": 5, "apply": True})
    assert r.status_code == 409


def test_duplicate_epcs_are_flagged(jm):
    res = _special(jm, qty=4, lpr=2)
    _write_xlsx(os.path.join(res["folder_path"], "Data", "d.xlsx"), ["EPC"], [["AA11"], ["AA11"], ["BB22"], [""]])
    # the blank 4th row is skipped, so this is 3 rows
    pv = _client(jm).post(f"/api/jobs/{res['job']['id']}/rolls/from-data",
                          json={"files": ["d.xlsx"], "epc_column": 0, "lpr": 2}).get_json()
    assert pv["rows"] == 3 and any("more than once" in w for w in pv["warnings"])


def test_template_option_and_key_checks(jm):
    cl = _client(jm)
    bad = {**ACME, "columns": ACME["columns"][:2] + [{"header": "EPC", "type": "combine", "template": "{Serial:middle 4}"}]}
    assert "first N or last N" in cl.post("/api/custom-sheets", json=bad).get_json()["error"]
    slow = {**ACME, "columns": ACME["columns"][:2] + [{"header": "EPC", "type": "combine", "template": "{{9" + " " * 50000}]}
    assert cl.post("/api/custom-sheets/preview", json=slow).status_code == 400
    assert cl.delete("/api/custom-sheets/..%2F..%2Fx").status_code in (400, 404)
    assert cl.post("/api/custom-sheets/cdo_seq/retire", json={}).status_code == 400

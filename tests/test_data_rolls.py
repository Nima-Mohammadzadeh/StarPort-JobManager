"""Roll trackers built from a job's data file (data_rolls.py)."""
import csv
import os

from openpyxl import Workbook


def _client(jm):
    return jm.app.app.test_client()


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


def test_data_sheet_job_files_are_listed_with_the_epc_column(jm):
    res, code = jm.app.create_job({"customer": "CDO", "title": "Tag", "job_ticket": "C1", "job_type": "special",
                                   "data_sheet": "cdo_seq", "quantity": 5, "lpr": 5})
    assert code == 201, res
    f = _client(jm).get(f"/api/jobs/{res['job']['id']}/data-files").get_json()["files"][0]
    assert "error" not in f, f
    assert f["header"][f["epc"]].upper().find("EPC") >= 0


def test_rebuilding_rolls_never_frees_serials(jm):
    res = jm.job(1, qty=100)
    jid, start = res["job"]["id"], res["job"]["start_serial"]
    _write_xlsx(os.path.join(res["folder_path"], "Data", "d.xlsx"), ["EPC"], [[f"AB{n:022d}"] for n in range(10)])
    done = _client(jm).post(f"/api/jobs/{jid}/rolls/from-data",
                            json={"files": ["d.xlsx"], "epc_column": 0, "lpr": 5, "apply": True}).get_json()
    assert done["success"]
    again = jm.job(2, qty=10, upc=res["job"]["upc"], ticket="T2")
    assert again["job"]["start_serial"] >= start + 102

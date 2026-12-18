"""Scan lookup for jobs with no UPC: CDO, Venture, Excelta (matched by roll EPC range) and GO2 (by Data sheet)."""
import os

from openpyxl import load_workbook


def _post(jm, raw, job_id=""):
    return jm.app.app.test_client().post("/api/rewind/lookup", json={"raw": raw, "job_id": job_id}).get_json()


def _job(jm, customer, sheet, n, qty=100, **kw):
    res, code = jm.app.create_job({"customer": customer, "title": f"Tag {n}", "job_ticket": f"N{n}",
                                   "job_type": "special", "data_sheet": sheet, "quantity": qty, "lpr": 40, **kw})
    assert code == 201, res
    return res["job"]["id"], res


def _roll(jm, jid, num):
    with jm.db.connect() as c:
        return dict(c.execute("SELECT * FROM job_rolls WHERE job_id=? AND roll_number=?", (jid, num)).fetchone())


def test_venture_tag_finds_its_roll(jm):
    jid, _ = _job(jm, "venture research", "venture_seq", 1, 100)
    r2 = _roll(jm, jid, 2)
    r = _post(jm, r2["epc_start"])
    assert r["result"] == "found" and r["roll"]["roll_number"] == 2 and r["roll"]["label_no"] == 1
    r = _post(jm, r2["epc_end"], jid)
    assert r["result"] == "found" and r["roll"]["roll_number"] == 2 and r["roll"]["position"] == "last"


def test_cdo_eight_hex_tag_finds_its_roll(jm):
    jid, _ = _job(jm, "CDO", "cdo_seq", 2, 100)
    r3 = _roll(jm, jid, 3)
    assert len(r3["epc_start"]) == 8
    r = _post(jm, r3["epc_start"])
    assert r["result"] == "found" and r["roll"]["roll_number"] == 3


def test_excelta_tag_finds_its_roll(jm):
    jid, _ = _job(jm, "Excelta Corporation", "excelta_seq", 3, 100)
    r1 = _roll(jm, jid, 1)
    r = _post(jm, r1["epc_start"])
    assert r["result"] == "found" and r["roll"]["roll_number"] == 1


def test_tag_from_another_job_is_flagged(jm):
    a, _ = _job(jm, "venture research", "venture_seq", 4, 100)
    b, _ = _job(jm, "venture research", "venture_seq", 5, 100)
    r = _post(jm, _roll(jm, a, 1)["epc_start"], b)
    assert r["result"] == "other_job" and r["roll"]["job_id"] == a


def test_unissued_sequential_tag_is_not_found(jm):
    _job(jm, "venture research", "venture_seq", 6, 100)
    r = _post(jm, "34083328448A2E0099999999")
    assert r["result"] != "found"


def test_go2_tag_finds_its_job_not_a_tid_message(jm):
    jid, res = _job(jm, "GO2", "go2_rand", 7, 50)
    d = os.path.join(res["folder_path"], "Data")
    f = next(os.path.join(d, x) for x in os.listdir(d) if x.endswith(".xlsx"))
    wb = load_workbook(f, read_only=True)
    epc = next(v for row in wb.active.iter_rows(min_row=2, values_only=True) for v in row if isinstance(v, str) and len(v) == 24)
    wb.close()
    r = _post(jm, epc)
    assert r["result"] == "job" and r["job_id"] == jid
    assert _post(jm, "E2004" + "0" * 19)["result"] == "tid"    # a GO2-looking tag we never made

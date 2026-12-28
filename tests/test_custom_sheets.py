"""Customer data sheets set up in Tools (custom_sheets.py)."""
import os
import sys

import pytest
from openpyxl import load_workbook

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
    assert r["max_serial"] == 2 ** 53 - 1            # what a browser and the database can both count to


@pytest.mark.parametrize("bad, words", [
    ({**ACME, "columns": []}, "at least one column"),
    ({**ACME, "epc_column": "Nope"}, "EPC"),
    ({**ACME, "columns": ACME["columns"][:1] + [{"header": "E", "type": "combine", "template": "{Prefix}x"}]}, "serial column"),
    ({**ACME, "columns": [{"header": "Serial", "type": "serial"}, {"header": "EPC", "type": "combine", "template": "{Nope}"}]}, "no column"),
    ({**ACME, "epc_column": "Prefix"}, "same on every label"),
    ({**ACME, "first_serial": 10 ** 17}, "doesn't fit"),
    ({**ACME, "first_serial": ""}, "First serial is required"),
    ({**ACME, "first_serial": 0}, "between 1"),
    ({**ACME, "columns": ACME["columns"] + [{"header": "Note", "type": "text", "value": " "}]}, "type the text"),
    ({**ACME, "columns": ACME["columns"] + [{"header": "Note", "type": "text", "value": "=A1"}]}, "formula"),
    ({**ACME, "columns": ACME["columns"] + [{"header": "Note", "type": "text", "value": "a\x07b"}]}, "Excel file"),
    ({**ACME, "columns": ACME["columns"] + [{"header": "Note", "type": "combine", "template": "{Serial:first 0}"}]}, "blank"),
    ({**ACME, "columns": [{"header": "Serial", "type": "serial", "digits": 16}, {"header": "EPC", "type": "combine", "template": "AC0FFE{Serial}E0"}]}, "end with the serial"),
    ({**ACME, "columns": [{"header": "Serial", "type": "serial", "digits": 19}, {"header": "EPC", "type": "combine", "template": "E2004{Serial}"}]}, "GO2"),
    ({**ACME, "columns": [{"header": "Serial", "type": "serial", "digits": 10}, {"header": "EPC", "type": "combine", "template": "34083328448A2E{Serial}"}]}, "Venture Research"),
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
    assert any(d["key"] == key and not d["retired"] for d in meta["data_sheets"]) and meta["seq_next"][key] == 500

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
    assert next(d for d in cl.get("/api/meta").get_json()["data_sheets"] if d["key"] == key)["retired"]
    res, code = jm.app.create_job({"customer": "Acme Tags", "title": "T", "job_ticket": "R2", "job_type": "special",
                                   "data_sheet": key, "quantity": 5, "lpr": 5})
    assert code == 400 and "retired" in res["error"]
    jid = next(j["id"] for j in cl.get("/api/jobs?view=active").get_json()["jobs"] if j["job_ticket"] == "R1")
    assert "retired" in cl.post(f"/api/jobs/{jid}/additions", json={"quantity": 5}).get_json()["error"]
    with pytest.raises(jm.SHEETS.SheetSerialError):
        jm.SHEETS.reserve(key, "JOB-X", 1)
    # a new sheet with the same EPCs has to carry on after the old one's numbers (500 to 504 are on tags)
    for first in (1, 504):
        assert "start at 505" in cl.post("/api/custom-sheets", json={**ACME, "first_serial": first}).get_json()["error"]
    k2 = cl.post("/api/custom-sheets", json={**ACME, "first_serial": 505}).get_json()["sheet"]["sheet_key"]
    assert k2 != key
    # and the old one can't come back beside it, even for another customer
    assert "already has" in cl.post(f"/api/custom-sheets/{key}/retire", json={"retired": False}).get_json()["error"]
    assert "run into the Acme Tags" in cl.post("/api/custom-sheets", json={**ACME, "customer": "Other Co"}).get_json()["error"]


def test_typed_name_finds_the_sheet_in_use_not_the_retired_one(jm):
    cl = _client(jm)
    old = cl.post("/api/custom-sheets", json=ACME).get_json()["sheet"]["sheet_key"]
    cl.post(f"/api/custom-sheets/{old}/retire", json={"retired": True})
    key = cl.post("/api/custom-sheets", json={**ACME, "customer": "ACME TAGS"}).get_json()["sheet"]["sheet_key"]
    row = {"customer": "acme tags", "title": "T", "job_ticket": "B1", "quantity": 5, "lpr": 5}
    res = cl.post("/api/jobs/batch", json={"jobs": [row]}).get_json()
    assert res["results"][0]["ok"], res
    with jm.db.connect() as c:
        assert tuple(c.execute("SELECT data_sheet, customer FROM jobs").fetchone()) == (key, "ACME TAGS")


def test_a_used_sheet_keeps_its_epc_but_other_columns_can_change(jm):
    cl = _client(jm)
    key = cl.post("/api/custom-sheets", json=ACME).get_json()["sheet"]["sheet_key"]
    url = f"/api/custom-sheets/{key}"
    assert cl.put(url, json={**ACME, "first_serial": 700}).status_code == 200           # nothing used yet: anything goes
    _, code = jm.app.create_job({"customer": "Acme Tags", "title": "T", "job_ticket": "E1", "job_type": "special",
                                 "data_sheet": key, "quantity": 5, "lpr": 5})
    assert code == 201
    hexed = [dict(c, base="hex") if c["type"] == "serial" else c for c in ACME["columns"]]   # 1000 in hex is 4096: a repeat
    assert "EPC is built" in cl.put(url, json={**ACME, "columns": hexed}).get_json()["error"]
    assert "customer can't change" in cl.put(url, json={**ACME, "customer": "Someone Else"}).get_json()["error"]
    more = {**ACME, "first_serial": 1, "columns": ACME["columns"] + [{"header": "Brand", "type": "text", "value": "Acme"}]}
    assert cl.put(url, json=more).status_code == 200
    assert jm.SHEETS.next_start(key) == 705                                                  # a lower first serial changes nothing


def test_scan_and_printed_sample_find_the_label(jm):
    cl = _client(jm)
    defn = {"customer": "Hex Co", "first_serial": 0xFFFF0, "epc_column": "EPC",
            "columns": [{"header": "Serial", "type": "serial", "digits": 8, "base": "hex"},
                        {"header": "EPC", "type": "combine", "template": "BEEF000000000000{Serial}"}]}
    key = cl.post("/api/custom-sheets", json=defn).get_json()["sheet"]["sheet_key"]
    res, _ = jm.app.create_job({"customer": "Hex Co", "title": "T", "job_ticket": "H1", "job_type": "special",
                                "data_sheet": key, "quantity": 40, "lpr": 20})
    hit = cl.post("/api/rewind/lookup", json={"raw": "BEEF000000000000000FFFF3"}).get_json()
    assert hit["result"] == "found" and hit["roll"]["label_no"] == 4 and hit["roll"]["roll_number"] == 1
    from jobmanager import epc_sample
    rng = [{"start": 0xFFFF0, "end": 0xFFFF0 + 39}]
    assert epc_sample.find({"data_sheet": key}, rng, "FFFF3") == 0xFFFF3
    assert epc_sample.find({"data_sheet": key}, rng, "00002") == 0x100002
    assert epc_sample.find({"data_sheet": key}, rng, "12345") is None


@pytest.mark.parametrize("digits,first,raised", [(16, 500, 5000), (0, 10 ** 15, 10 ** 15 + 5000)], ids=["padded", "not padded"])
def test_raising_the_first_serial_keeps_older_labels_readable(jm, digits, first, raised):
    cl = _client(jm)
    cols = [{"header": "Serial", "type": "serial", "digits": 16, "base": "dec"},
            {"header": "Number", "type": "serial", "digits": digits, "base": "dec"},
            {"header": "EPC", "type": "combine", "template": "AC0FFEE0{Number}"}]
    defn = {"customer": "Acme Tags", "first_serial": first, "epc_column": "EPC", "columns": cols}
    r = cl.post("/api/custom-sheets", json=defn).get_json()
    key = r["sheet"]["sheet_key"]

    def job(ticket):
        _, code = jm.app.create_job({"customer": "Acme Tags", "title": "T", "job_ticket": ticket, "job_type": "special",
                                     "data_sheet": key, "quantity": 40, "lpr": 20})
        assert code == 201

    def label(serial):
        hit = cl.post("/api/rewind/lookup", json={"raw": f"AC0FFEE0{serial:016d}"}).get_json()
        return hit["result"], hit["roll"]["job_ticket"], hit["roll"].get("serial"), hit["roll"].get("label_no")
    job("F1")
    assert cl.put(f"/api/custom-sheets/{key}", json={**defn, "first_serial": raised}).status_code == 200
    job("F2")
    assert label(first + 5) == ("found", "F1", first + 5, 6)
    assert label(raised + 5) == ("found", "F2", raised + 5, 6)


def test_changes_are_logged_with_the_name(jm):
    cl = _client(jm)
    key = cl.post("/api/custom-sheets", json={**ACME, "operator": "Dana"}).get_json()["sheet"]["sheet_key"]
    cl.post(f"/api/custom-sheets/{key}/retire", json={"retired": True, "operator": "Sam"})
    cl.delete(f"/api/custom-sheets/{key}", json={"operator": "Sam"})
    with jm.db.connect() as c:
        rows = [tuple(r) for r in c.execute("SELECT actor, message FROM activity WHERE kind='data_sheet' ORDER BY id")]
    assert rows == [("Dana", "Acme Tags data sheet added"), ("Sam", "Acme Tags data sheet retired"), ("Sam", "Acme Tags data sheet deleted")]


# ── backup and restore ───────────────────────────────────────────────────────
def _job(jm, key, ticket, qty=10):
    res, code = jm.app.create_job({"customer": "Acme Tags", "title": "T", "job_ticket": ticket, "job_type": "special",
                                   "data_sheet": key, "quantity": qty, "lpr": 5})
    assert code == 201, res
    return res["job"]


def _backup(jm):
    r = jm.app.make_backup()
    assert r["success"], r
    return os.path.join(jm.backups, r["file"])


@pytest.mark.parametrize("keep", [True, False])
def test_restore_keeps_a_sheet_added_after_the_backup(jm, keep):
    cl = _client(jm)
    zip_path = _backup(jm)
    key = cl.post("/api/custom-sheets", json=ACME).get_json()["sheet"]["sheet_key"]
    _job(jm, key, "K1")
    plan = jm.restore().apply_restore(zip_path, keep=keep)["plan"]
    assert plan["sheet_next_before"][key] == 510
    jm.load()
    assert jm.SHEETS.next_start(key) == 510                     # dropped or kept, the numbers stay used
    assert _job(jm, key, "K2")["start_serial"] == 510


def test_restore_brings_a_lost_sheet_back(jm):
    cl = _client(jm)
    key = cl.post("/api/custom-sheets", json=ACME).get_json()["sheet"]["sheet_key"]
    _job(jm, key, "L1")
    zip_path = _backup(jm)
    with jm.db.connect() as c:                                   # nothing here any more: the backup's is used as it was
        c.execute("DELETE FROM custom_sheets"); c.commit()
    jm.restore().apply_restore(zip_path, keep=True)
    jm.load()
    assert [(s["sheet_key"], s["retired"]) for s in _client(jm).get("/api/custom-sheets").get_json()["sheets"]] == [(key, 0)]
    assert _job(jm, key, "L2")["start_serial"] == 510
    with jm.db.connect() as c:                                   # another sheet here now: the backup's comes back retired
        c.execute("DELETE FROM custom_sheets"); c.commit()
        sys.modules["custom_sheets"].load_all(c)
    other = {**ACME, "columns": [{**ACME["columns"][0], "value": "BEEF0000"}] + ACME["columns"][1:]}
    k2 = _client(jm).post("/api/custom-sheets", json=other).get_json()["sheet"]["sheet_key"]
    jm.restore().apply_restore(zip_path, keep=True)
    jm.load()
    assert {s["sheet_key"]: s["retired"] for s in _client(jm).get("/api/custom-sheets").get_json()["sheets"]} == {k2: 0, key: 1}


def test_numbers_of_an_unreadable_sheet_are_still_refused(jm):
    cl = _client(jm)
    key = cl.post("/api/custom-sheets", json=ACME).get_json()["sheet"]["sheet_key"]
    _job(jm, key, "U1")
    with jm.db.connect() as c:
        c.execute("UPDATE custom_sheets SET definition='{broken'"); c.commit()
    jm.load()
    cl = _client(jm)
    assert cl.get("/api/custom-sheets").get_json()["sheets"][0]["broken"]
    assert "already used on" in cl.post("/api/custom-sheets", json=ACME).get_json()["error"]
    assert cl.post("/api/custom-sheets", json={**ACME, "first_serial": 510}).status_code == 201


def test_unused_sheet_can_be_deleted(jm):
    cl = _client(jm)
    key = cl.post("/api/custom-sheets", json=ACME).get_json()["sheet"]["sheet_key"]
    assert cl.delete(f"/api/custom-sheets/{key}").status_code == 200
    assert cl.get("/api/custom-sheets").get_json()["sheets"] == []


def test_template_option_and_key_checks(jm):
    cl = _client(jm)
    bad = {**ACME, "columns": ACME["columns"][:2] + [{"header": "EPC", "type": "combine", "template": "{Serial:middle 4}"}]}
    assert "first N or last N" in cl.post("/api/custom-sheets", json=bad).get_json()["error"]
    slow = {**ACME, "columns": ACME["columns"][:2] + [{"header": "EPC", "type": "combine", "template": "{{9" + " " * 50000}]}
    assert cl.post("/api/custom-sheets/preview", json=slow).status_code == 400
    assert cl.delete("/api/custom-sheets/..%2F..%2Fx").status_code in (400, 404)
    assert cl.post("/api/custom-sheets/cdo_seq/retire", json={}).status_code == 400

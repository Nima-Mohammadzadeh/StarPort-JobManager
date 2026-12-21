"""Batch add: every row is checked the same way before anything is made, and what the check shows is
what Create does (fills from the last job for a UPC, default overage, customer data sheets, due dates)."""
import importlib
from datetime import date


def _check(jm, rows):
    res = jm.app.app.test_client().post("/api/jobs/batch/check", json={"jobs": rows})
    assert res.status_code == 200, res.get_data(as_text=True)[:300]
    return res.get_json()


def _create(jm, rows):
    return jm.app.app.test_client().post("/api/jobs/batch", json={"jobs": rows}).get_json()


def _job(jm, job_id):
    conn = jm.app.get_db()
    try:
        return dict(conn.execute("SELECT * FROM jobs WHERE id=?", (job_id,)).fetchone())
    finally:
        conn.close()


def _set(jm, key, value):
    conn = jm.app.get_db()
    conn.execute("INSERT OR REPLACE INTO app_settings (key, value) VALUES (?, ?)", (key, value))
    conn.commit(); conn.close()


def _full(n, **kw):
    r = {"job_ticket": f"B{n}", "customer": "Acme", "title": f"Item {n}", "label_size": "2 x 1",
         "inlay_type": "M830", "material": "Paper", "upc": "", "quantity": "100", "lpr": "50", "due_date": "2027-01-15"}
    r.update(kw)
    return r


def test_check_takes_nothing(jm):
    out = _check(jm, [_full(1, upc=jm.upc(1))])
    assert out["errors"] == 0
    conn = jm.app.get_db()
    assert conn.execute("SELECT COUNT(*) FROM jobs").fetchone()[0] == 0
    conn.close()
    assert jm.SS.next_start(jm.upc(1)) == jm.SS.DEFAULT_START


def test_required_fields_and_bad_values_are_errors(jm):
    out = _check(jm, [{"job_ticket": "X1", "upc": "123456789013"},
                      _full(2, upc=jm.upc(2), quantity=""),
                      _full(3, lpr="ten", due_date="next week", overage_pct="250")])
    a, b, c = out["rows"]
    assert "Customer is required" in a["errors"] and "Item is required" in a["errors"]
    assert any(e.startswith("UPC:") for e in a["errors"])
    assert any(e.startswith("Quantity is required") for e in b["errors"])
    assert any(e.startswith("Labels per roll") for e in c["errors"])
    assert any(e.startswith("Due date") for e in c["errors"])
    assert any(e.startswith("Over %") for e in c["errors"])
    assert out["errors"] == 3


def test_rows_with_errors_are_not_created(jm):
    out = _create(jm, [_full(1), {"customer": "Acme"}, _full(3)])
    assert [r["ok"] for r in out["results"]] == [True, False, True]
    assert "Item is required" in out["results"][1]["error"]


def test_duplicate_tickets_in_the_batch_and_on_file(jm):
    jm.job(9, ticket="OLD1")
    out = _check(jm, [_full(1, job_ticket="OLD1"), _full(2, job_ticket="N1"), _full(3, job_ticket="n1")])
    assert out["rows"][0]["errors"][0].startswith("Ticket already has JOB-")
    assert out["rows"][1]["errors"] == []
    assert out["rows"][2]["errors"] == ["Same ticket as row 2"]


def test_blank_recommended_fields_are_listed(jm):
    row = {"customer": "Acme", "title": "Thing", "quantity": "100"}
    r = _check(jm, [row])["rows"][0]
    assert r["errors"] == []
    assert r["missing"][:5] == ["Item code", "Ticket", "Material", "LPR", "Due date"]
    assert _check(jm, [{"customer": "Acme", "title": "Thing"}])["rows"][0]["missing"][:4] == \
        ["Item code", "Ticket", "Material", "Due date"]          # no quantity: no rolls, so LPR isn't asked for
    assert _check(jm, [_full(1)])["rows"][0]["missing"] == ["Template"]


def test_blanks_filled_from_the_last_job_for_the_upc(jm):
    upc = jm.upc(5)
    first = _create(jm, [_full(1, upc=upc, customer="Tops", title="Shirt", label_size="4 x 2", inlay_type="M781",
                                part_number="106-STK007E", lpr="250")])
    assert first["created"] == 1
    row = {"job_ticket": "B2", "upc": upc, "quantity": "1000", "due_date": "1/15/2027"}
    r = _check(jm, [row])["rows"][0]
    assert r["errors"] == []
    assert {k: v["value"] for k, v in r["filled"].items()} == {
        "customer": "Tops", "title": "Shirt", "label_size": "4 x 2", "inlay_type": "M781", "part_number": "106-STK007E", "lpr": "250",
        "material": "Paper"}
    assert "JOB-" in r["filled"]["customer"]["from"]
    out = _create(jm, [row])
    assert out["created"] == 1
    j = _job(jm, out["results"][0]["job_id"])
    assert (j["customer"], j["title"], j["label_size"], j["inlay_type"], j["part_number"], j["lpr"], j["due_date"]) == \
        ("Tops", "Shirt", "4 x 2", "M781", "106-STK007E", 250, "2027-01-15")
    assert out["results"][0]["rolls"] >= 4


def test_typed_values_win_over_the_last_job(jm):
    upc = jm.upc(6)
    _create(jm, [_full(1, upc=upc, lpr="250")])
    r = _check(jm, [_full(2, upc=upc, lpr="500")])["rows"][0]
    assert "lpr" not in r["filled"]


def test_blank_overage_takes_the_settings_default(jm):
    _set(jm, "default_overage_pct", "3")
    r = _check(jm, [_full(1)])["rows"][0]
    assert r["filled"]["overage_pct"]["value"] == "3"
    out = _create(jm, [_full(1, upc=jm.upc(7)), _full(2, upc=jm.upc(8), overage_pct="0")])
    a, b = (_job(jm, x["job_id"]) for x in out["results"])
    assert a["overage_pct"] == 3 and b["overage_pct"] == 0


def test_data_sheet_customer_without_upc_gets_its_sheet(jm):
    r = _check(jm, [_full(1, customer="cdo")])["rows"][0]
    assert r["filled"]["data_sheet"]["value"] == "cdo_seq" and r["data_sheet"].startswith("CDO")
    assert any("data sheet" in e for e in _check(jm, [_full(2, customer="CDO", quantity="")])["rows"][0]["errors"])
    out = _create(jm, [_full(3, customer="CDO", quantity="10")])
    assert out["created"] == 1 and out["results"][0]["data_sheet"].startswith("CDO")
    assert _job(jm, out["results"][0]["job_id"])["data_sheet"] == "cdo_seq"
    assert jm.SHEETS.history("cdo_seq")


def test_start_serial_means_manual_serials(jm):
    upc = jm.upc(11)
    start = jm.SS.DEFAULT_START + 5000
    out = _create(jm, [_full(1, upc=upc, start_serial=f"{start:,}")])
    assert out["created"] == 1, out
    assert jm.SS.history(upc)["rows"][0]["start"] == start
    assert _check(jm, [_full(2, start_serial="5")])["rows"][0]["errors"] == ["A start serial needs a UPC"]


def test_numbers_pasted_with_commas(jm):
    out = _create(jm, [_full(1, upc=jm.upc(12), quantity="10,000", lpr="2,500", overage_pct="2%")])
    assert out["created"] == 1, out
    j = _job(jm, out["results"][0]["job_id"])
    assert (j["quantity"], j["lpr"]) == (10000, 2500)


def test_due_dates_in_the_usual_forms(jm):
    due = importlib.import_module("services.batch")._batch_due
    today = date(2026, 12, 18)
    assert due("2027-01-05", today) == "2027-01-05"
    assert due("1/5/2027", today) == "2027-01-05"
    assert due("1/5/27", today) == "2027-01-05"
    assert due("01.05.27", today) == "2027-01-05"
    assert due("1/5", today) == "2027-01-05"          # no year: the next 5 January
    assert due("12/20", today) == "2026-12-20"
    assert due("12/1", today) == "2026-12-01"         # a little late is still this year
    assert due("", today) is None
    for bad in ("2/30/2027", "soon", "13/1/2027"):
        try:
            due(bad, today)
        except ValueError:
            continue
        raise AssertionError(bad)


def test_check_limits(jm):
    c = jm.app.app.test_client()
    assert c.post("/api/jobs/batch/check", json={"jobs": []}).status_code == 400
    assert c.post("/api/jobs/batch/check", json={"jobs": [{}] * 101}).status_code == 400
    assert _check(jm, ["junk"])["rows"][0]["errors"] == ["This row isn't a job"]


def test_type_column_upc_item_needs_a_upc(jm):
    r = _check(jm, [_full(1, kind="UPC item")])["rows"][0]
    assert "A UPC item needs a UPC" in r["errors"]
    out = _create(jm, [_full(2, kind="upc", upc=jm.upc(20))])
    assert out["created"] == 1 and _job(jm, out["results"][0]["job_id"])["job_type"] == "standard"


def test_type_column_picks_a_customer_database(jm):
    r = _check(jm, [{"kind": "cdo_seq", "title": "Asset tags", "quantity": "10"}])["rows"][0]
    assert r["errors"] == [] and r["filled"]["customer"]["value"] == "CDO" and r["data_sheet"].startswith("CDO")
    assert _check(jm, [_full(1, kind="CDO database", customer="Acme")])["rows"][0]["errors"] == \
        ["The CDO database is only for customer CDO"]
    assert "This type has no UPC. Clear the UPC, or choose UPC item" in \
        _check(jm, [_full(2, kind="go2_rand", customer="GO2", upc=jm.upc(21))])["rows"][0]["errors"]
    out = _create(jm, [{"kind": "Venture Research", "title": "Tags", "quantity": "10", "job_ticket": "V1"}])
    assert out["created"] == 1, out
    j = _job(jm, out["results"][0]["job_id"])
    assert (j["customer"], j["data_sheet"]) == ("Venture Research", "venture_seq")


def test_type_column_special_skips_the_customer_database(jm):
    out = _create(jm, [_full(1, kind="special", customer="CDO")])
    assert out["created"] == 1, out
    assert _job(jm, out["results"][0]["job_id"])["data_sheet"] is None
    assert _check(jm, [_full(2, kind="banana")])["rows"][0]["errors"] == ["Type isn't one of the choices"]


def test_type_auto_still_decides_from_upc_and_customer(jm):
    a, b = _check(jm, [_full(1, kind="", upc=jm.upc(22)), _full(2, kind="Auto", customer="GO2")])["rows"]
    assert a["errors"] == [] and a["data_sheet"] is None
    assert b["data_sheet"].startswith("GO2")


def test_stock_number_fills_size_inlay_and_material(jm):
    row = {"job_ticket": "S1", "customer": "Acme", "title": "Tag", "part_number": "stk018cwe", "upc": jm.upc(30),
           "quantity": "100", "lpr": "50", "due_date": "1/15/27"}
    r = _check(jm, [row])["rows"][0]
    assert r["errors"] == [], r
    assert {k: v["value"] for k, v in r["filled"].items()} == \
        {"label_size": "2.126 x 1.339", "inlay_type": "EOS-300-M730", "material": "Clear Wet"}
    assert "stock list" in r["filled"]["label_size"]["from"]
    out = _create(jm, [row])
    assert out["created"] == 1, out
    j = _job(jm, out["results"][0]["job_id"])
    assert (j["label_size"], j["inlay_type"], j["material"]) == ("2.126 x 1.339", "EOS-300-M730", "Clear Wet")


def test_typed_values_beat_the_stock_list(jm):
    r = _check(jm, [_full(1, part_number="106-STK006E", label_size="9 x 9", inlay_type="", material="BOPP")])["rows"][0]
    assert r["errors"] == []
    assert set(r["filled"]) == {"inlay_type"} and r["filled"]["inlay_type"]["value"] == "EOS-241-M730"


def test_unknown_item_code_is_kept_with_a_note_and_bad_material_is_an_error(jm):
    r = _check(jm, [_full(1, part_number="106-STK999E")])["rows"][0]     # any code can be typed, as in New job
    assert r["errors"] == []
    assert r["warns"] == ["Item code 106-STK999E isn't on the stock list, so its label size and inlay aren't filled in"]
    assert _check(jm, [_full(2, material="Cardboard")])["rows"][0]["errors"][0].startswith("Material must be one of")


def test_stock_number_from_the_last_job_also_fills(jm):
    upc = jm.upc(31)
    assert _create(jm, [{"job_ticket": "S2", "customer": "Acme", "title": "Tag", "part_number": "106-STK012E",
                         "upc": upc, "quantity": "100", "lpr": "50"}])["created"] == 1
    r = _check(jm, [{"job_ticket": "S3", "upc": upc, "quantity": "100"}])["rows"][0]
    assert r["filled"]["part_number"]["value"] == "106-STK012E"
    assert r["filled"]["label_size"]["value"] == "3.81 x 0.5"


def test_ribbon_column_is_saved_with_the_job(jm):
    out = _create(jm, [_full(40, ribbon="AXR7+"), _full(41)])
    a, b = out["results"]
    assert _job(jm, a["job_id"])["ribbon"] == "AXR7+"
    assert not _job(jm, b["job_id"])["ribbon"]

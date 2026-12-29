"""Stock list: a stock (STK) part number gives the job its label size and inlay (stock_parts.py)."""
import io

import openpyxl
import pytest


def _client(jm):
    return jm.app.app.test_client()


def test_a_new_database_starts_with_the_teams_stock_sheet(jm):
    cl = _client(jm)
    d = cl.get("/api/stock").get_json()
    assert d["counts"] == {"registered": 23, "pending": 0}
    p = cl.get("/api/stock/lookup?part=106-STK018E").get_json()["part"]
    assert (p["label_size"], p["inlay"]) == ("2.126 x 1.339", "EOS-300-M730")      # "2.126 X 1.339" in the sheet
    assert "106-STK018E" in cl.get("/api/meta").get_json()["stock_parts"]


@pytest.mark.parametrize("typed, part", [
    ("106-STK006E", "106-STK006E"), ("106-stk006e", "106-STK006E"), (" 106 STK006E ", "106-STK006E"),
    ("STK006E", "106-STK006E"), ("106STK006E", "106-STK006E"),
    ("106-STK032E", "106-STK032E"), ("106-SKT032E", "106-STK032E"),   # the sheet's SKT slip still matches STK
    ("106-STK046E", "106-STK046E"),              # trailing space in the sheet
])
def test_part_numbers_match_the_way_the_shop_writes_them(jm, typed, part):
    assert _client(jm).get("/api/stock/lookup", query_string={"part": typed}).get_json()["part"]["part_number"] == part


def test_sizes_are_written_like_the_rest_of_the_app(jm):
    cl = _client(jm)
    look = lambda p: cl.get("/api/stock/lookup", query_string={"part": p}).get_json()["part"]["label_size"]
    assert look("106-STK055E") == "4 x 6" and look("106-STK012E") == "3.81 x 0.5" and look("106-STK006E") == "1.764 x 0.7188"


def test_an_unknown_part_is_not_found_and_close_ones_are_suggested(jm):
    d = _client(jm).get("/api/stock/lookup?part=STK05").get_json()
    assert d["part"] is None and {"106-STK051E", "106-STK052E"} <= {s["part_number"] for s in d["suggestions"]}


def test_add_with_size_and_inlay_is_registered_and_found_next_time(jm):
    cl = _client(jm)
    r = cl.post("/api/stock", json={"part_number": "106-stk060e", "label_size": "3.00 X 1.00", "inlay": "TX 7010 U9"},
                headers={"X-Operator": "Dana"})
    assert r.status_code == 201
    p = r.get_json()["part"]
    assert p["part_number"] == "106-STK060E" and p["status"] == "registered" and p["label_size"] == "3 x 1" and p["created_by"] == "Dana"
    assert cl.get("/api/stock/lookup?part=STK060E").get_json()["part"]["inlay"] == "TX 7010 U9"
    assert "Stock list: added 106-STK060E" in cl.get("/api/activity").get_json()["items"][0]["message"]


def test_a_part_without_details_is_saved_as_waiting_and_filled_in_later(jm):
    cl = _client(jm)
    p = cl.post("/api/stock", json={"part_number": "106-STK070E"}).get_json()["part"]
    assert p["status"] == "pending" and p["label_size"] is None
    assert cl.get("/api/stock?status=pending").get_json()["counts"]["pending"] == 1
    p = cl.patch(f"/api/stock/{p['id']}", json={"label_size": "2 x 1"}).get_json()["part"]
    assert p["status"] == "pending"                         # still no inlay
    p = cl.patch(f"/api/stock/{p['id']}", json={"inlay": "EOS-241-M830"}).get_json()["part"]
    assert p["status"] == "registered" and p["label_size"] == "2 x 1"


def test_the_same_part_cant_be_added_twice_however_it_is_written(jm):
    cl = _client(jm)
    r = cl.post("/api/stock", json={"part_number": "stk006e", "label_size": "1 x 1", "inlay": "X"})
    assert r.status_code == 409 and "106-STK006E is already" in r.get_json()["error"]
    assert cl.post("/api/stock", json={"part_number": " - "}).status_code == 400


def test_renaming_onto_another_part_is_refused_and_remove_works(jm):
    cl = _client(jm)
    p = cl.post("/api/stock", json={"part_number": "106-STK080E"}).get_json()["part"]
    assert cl.patch(f"/api/stock/{p['id']}", json={"part_number": "106-STK006E"}).status_code == 409
    assert cl.delete(f"/api/stock/{p['id']}").status_code == 200
    assert cl.get("/api/stock/lookup?part=106-STK080E").get_json()["part"] is None
    assert cl.delete(f"/api/stock/{p['id']}").status_code == 404


def _xlsx(rows):
    wb = openpyxl.Workbook()
    for r in rows:
        wb.active.append(r)
    buf = io.BytesIO()
    wb.save(buf)
    buf.seek(0)
    return buf


def test_import_adds_new_fills_waiting_and_never_overwrites_the_list(jm):
    cl = _client(jm)
    cl.post("/api/stock", json={"part_number": "106-STK090E"})                       # waiting for details
    book = _xlsx([["Stock parts"], ["Inlay", "Part #", "Size"],                    # header not on row 1, any column order
                  ["EOS-500-M830", "106-STK091E", "3.82 X 1.065"],
                  ["Nova M730", "106-STK090E", "4.00 X 6.00"],
                  ["EOS-999", "106-STK006E", "9 X 9"],                               # differs: reported, not changed
                  ["EOS-241-M730", "106-STK006E ", "1.764 x 0.7188"], [None, None, None]])
    d = cl.post("/api/stock/import", data={"file": (book, "Encoding Stock Radius.xlsx")},
                content_type="multipart/form-data").get_json()
    assert d["added"] == ["106-STK091E"] and d["filled"] == ["106-STK090E"] and d["unchanged"] == 1
    assert d["different"][0]["part_number"] == "106-STK006E"
    assert cl.get("/api/stock/lookup?part=106-STK006E").get_json()["part"]["inlay"] == "EOS-241-M730"
    assert cl.get("/api/stock/lookup?part=106-STK090E").get_json()["part"]["label_size"] == "4 x 6"


def test_import_refuses_a_sheet_without_a_part_column(jm):
    r = _client(jm).post("/api/stock/import", data={"file": (_xlsx([["A", "B"], [1, 2]]), "x.xlsx")},
                         content_type="multipart/form-data")
    assert r.status_code == 400 and "Part #" in r.get_json()["error"]


def test_an_older_database_gets_the_stock_list_once(jm):
    import sqlite3
    with sqlite3.connect(jm.config.DB_PATH) as c:
        c.execute("DROP TABLE stock_parts")
        c.execute("PRAGMA user_version=1")
    jm.load()
    assert _client(jm).get("/api/stock").get_json()["counts"]["registered"] == 23


def test_a_damaged_workbook_gets_a_plain_message_not_the_error_text(jm):
    r = _client(jm).post("/api/stock/import", data={"file": (io.BytesIO(b"not a workbook"), "x.xlsx")},
                         content_type="multipart/form-data")
    assert r.status_code == 400 and r.get_json()["error"].startswith("Couldn't read that file. Check it opens in Excel")


@pytest.mark.parametrize("part, material, removable", [
    ("106-STK006E", None, False), ("106-STK018CWE", "Clear Wet", False), ("106-STK052CEW", "Clear Wet", False),
    ("106-STK051WWRE", "White Wet", True), ("106-STK52WWRE", "White Wet", True)])
def test_the_letters_after_the_number_say_material_and_removable(jm, part, material, removable):
    p = _client(jm).get("/api/stock/lookup", query_string={"part": part}).get_json()["part"]
    assert (p["material"], p["removable"]) == (material, removable)


def test_white_wet_runs_as_paper_and_clear_wet_as_clear_wet(jm):
    cl = _client(jm)
    look = lambda p: cl.get("/api/stock/lookup", query_string={"part": p}).get_json()["part"]["ribbon_material"]
    assert look("106-STK051WWRE") == "Paper" and look("106-STK037CWE") == "Clear Wet" and look("106-STK006E") is None


def test_the_item_code_list_puts_the_most_used_codes_first(jm):
    cl = _client(jm)
    for part in ("106-STK018CWRE", "106-STK018"):
        assert cl.post("/api/stock", json={"part_number": part}, headers={"X-Operator": "Dana"}).status_code == 201
    listed = lambda: [s["part"] for s in cl.get("/api/meta").get_json()["stock"]]
    usual = ["106-STK052E", "106-STK051E", "106-STK018CWRE", "106-STK018"]
    start = listed()
    assert start[:4] == usual and start[4:] == sorted(start[4:]) and len(start) == 25      # no jobs yet: the team's order

    def job(n, part):
        r = cl.post("/api/jobs", json={"customer": "Acme", "title": f"Tag {n}", "job_ticket": f"U{n}", "job_type": "special",
                                       "quantity": 10, "part_number": part, "created_by": "Dana"})
        assert r.status_code == 201, r.get_json()
        return r.get_json()["job"]["id"]
    job(1, "106-STK006E"), job(2, "stk006e"), job(3, "106-STK057E")                       # written two ways, one code
    for n in (4, 5, 6):
        jid = job(n, "106-STK012E")
        with jm.app.DB.connect() as conn:
            conn.execute("UPDATE jobs SET status='Cancelled' WHERE id=?", (jid,))
            conn.commit()
    assert listed()[:6] == ["106-STK006E", "106-STK057E", *usual]
    assert sorted(listed()) == sorted(start)

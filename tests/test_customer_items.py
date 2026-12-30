"""Customers' item lists (jobmanager/customer_items.py): the import, what New job and Batch add get from a list, and restore."""
import io
import os
import sqlite3
from datetime import datetime

import openpyxl
import pytest

WHO = "Northwind Retail"


@pytest.fixture
def cl(jm):
    return jm.app.app.test_client()


def xlsx(*rows):
    wb = openpyxl.Workbook()
    for r in rows:
        wb.active.append(r)
    out = io.BytesIO(); wb.save(out)
    return out.getvalue()


def read(cl, data, customer=WHO, name="items.xlsx"):
    r = cl.post("/api/customer-items/read", data={"file": (io.BytesIO(data), name), "customer": customer})
    return r.status_code, r.get_json()


def check(cl, rows, customer=WHO):
    r = cl.post("/api/customer-items/check", json={"customer": customer, "rows": rows})
    return r.get_json()


def save(cl, rows, customer=WHO, code=200, **more):
    r = cl.post("/api/customer-items/import", json={"customer": customer, "rows": rows, "operator": "Dana", **more})
    assert r.status_code == code, r.get_json()
    return r.get_json()


def listed(cl, customer=WHO):
    d = cl.get("/api/customer-items", query_string={"customer": customer}).get_json()["list"]
    return {i["upc"]: i for i in d["items"]} if d else None


def template(jm, name):
    folder = os.path.join(jm.root, "Master Templates")
    os.makedirs(folder, exist_ok=True)
    path = os.path.join(folder, name)
    with open(path, "wb") as fh:
        fh.write(b"btw " + name.encode())
    c = jm.app.get_db()
    c.execute("INSERT INTO btw_templates (name, file_path, active, created_at, updated_at) VALUES (?,?,1,'2026-01-01 00:00:00','2026-01-01 00:00:00')", (name[:-4], path))
    c.commit(); c.close()


def proof(jm, customer, item):
    from jobmanager.proofs import proof_library as PLIB
    c = jm.app.get_db()
    try:
        p = PLIB.add_proof(c, {"customer": customer, "item": item, "description": "x"}, b"%PDF-1.4 " + item.encode(), "Dana", datetime.now())
        c.commit()
        return dict(c.execute("SELECT proof_id, pf_number FROM proof_versions ORDER BY id DESC LIMIT 1").fetchone())
    finally:
        c.close()


# ── the file ──
def test_a_workbook_with_a_title_above_the_headings(jm, cl):
    data = xlsx(["Item list 2026"], [], ["UPC Code", "Item Description", "Tag size", "Colour"], [614141007349, "Hang tag, blue", "2 X 3", "Blue"])
    code, d = read(cl, data)
    assert code == 200 and d["header"] == 1 and not d["known"]
    assert d["columns"] == {"upc": 0, "description": 1, "label_size": 2}
    assert d["table"][2][0] == "614141007349"


def test_the_choice_of_columns_is_kept_for_this_customer_only(jm, cl):
    data = b"Number,What,Notes\n614141007349,Hang tag,a\n"
    assert read(cl, data, name="a.csv")[1]["columns"] == {}
    save(cl, [{"upc": "614141007349", "description": "Hang tag"}], columns={"upc": "Number", "description": "What", "junk": "Notes"}, file_name="a.csv")
    d = read(cl, b"Notes,What,Number\na,Hang tag,614141007349\n", name="b.csv")[1]
    assert d["known"] and d["columns"] == {"upc": 2, "description": 1}
    assert not read(cl, data, "Contoso", "a.csv")[1]["known"]


@pytest.mark.parametrize("data,words", [(b"%PDF-1.4", "PDF"), (b"\xd0\xcf\x11\xe0old", "Save As"), (b"PK\x03\x04broken", "Couldn't read"), (b"", "No table")])
def test_a_file_that_cannot_be_read_says_so(jm, cl, data, words):
    code, d = read(cl, data)
    assert code == 400 and words in d["error"]


# ── the lines ──
def test_a_very_long_cell_is_refused_quickly(cl):
    d = check(cl, [{"upc": "9" * 200_000 + "x"}, {"upc": "614141007349"}])
    assert len(d["add"]) == 1 and "is not a UPC" in d["problems"][0]["why"]


def test_check_saves_nothing_and_explains_every_line_left_out(jm, cl):
    d = check(cl, [{"upc": "614141007349", "description": "Hang tag"}, {"upc": "36000291452", "description": "Zero dropped"},
                   {"description": "Total"}, {"upc": "6.14141E+11"}, {"upc": "614141007340"},
                   {"upc": "012345678905", "inlay": "A"}, {"upc": "0012345678905", "inlay": "B"}])
    assert [i["upc"] for i in d["add"]] == ["614141007349", "036000291452"] and d["zeros"] == 1
    why = [p["why"] for p in d["problems"]]
    assert len(why) == 4 and why[0] == "No UPC" and "Excel shortened" in why[1] and "Check digit" in why[2] and "different details" in why[3]
    assert listed(cl) is None


def test_eleven_digits_are_not_guessed_when_the_list_leaves_off_check_digits(jm, cl):
    d = check(cl, [{"upc": "36000291452"}, {"upc": "61414100734"}])
    assert not d["add"] and len(d["problems"]) == 2 and d["zeros"] == 0


def test_the_same_line_twice_counts_once(jm, cl):
    row = {"upc": "614141007349", "description": "Hang tag"}
    d = check(cl, [row, dict(row)])
    assert len(d["add"]) == 1 and not d["problems"]


def test_importing_again_changes_adds_and_keeps_blanks(jm, cl):
    a, b, c = "614141007349", "036000291452", "012345678905"
    save(cl, [{"upc": a, "description": "Hang tag", "inlay": "Dogbone"}, {"upc": b, "description": "Old"}])
    d = check(cl, [{"upc": a, "description": "Hang tag, blue"}, {"upc": c, "description": "New"}], "northwind retail, Inc.")
    assert d["customer"] == WHO and d["change"][0]["was"] == {"description": "Hang tag"} and [x["upc"] for x in d["absent"]] == [b]
    save(cl, [{"upc": a, "description": "Hang tag, blue"}, {"upc": c, "description": "New"}])
    assert set(listed(cl)) == {a, b, c} and listed(cl)[a]["inlay"] == "Dogbone" and listed(cl)[a]["description"] == "Hang tag, blue"
    assert save(cl, [{"upc": a}], remove_absent=True)["removed"] == 2
    assert set(listed(cl)) == {a}
    log = cl.get("/api/activity").get_data(as_text=True)
    assert "item list imported: 1 added, 1 changed, 0 removed" in log


def test_what_an_import_refuses(jm, cl):
    assert "customer" in save(cl, [{"upc": "614141007349"}], customer=" ", code=400)["error"]
    assert "UPC column" in save(cl, [{"upc": "x"}], code=400)["error"]
    assert "name" in save(cl, [{"upc": "614141007349"}], operator="", code=400)["error"]
    for rows in (None, [], ["x"], {"a": 1}):
        save(cl, rows, code=400)
    assert listed(cl) is None


# ── one item ──
def test_items_can_be_added_changed_and_removed(jm, cl):
    a, b = "614141007349", "036000291452"
    r = cl.post("/api/customer-items", json={"customer": WHO, "upc": a, "operator": "Dana"})
    assert r.status_code == 409 and "no item list" in r.get_json()["error"]
    save(cl, [{"upc": a, "description": "Hang tag"}])
    assert cl.post("/api/customer-items", json={"customer": WHO, "upc": b, "label_size": '2" X 1.0"', "operator": "Dana"}).status_code == 200
    assert cl.post("/api/customer-items", json={"customer": WHO, "upc": b, "operator": "Dana"}).status_code == 409
    row = listed(cl)[b]
    assert row["label_size"] == "2 x 1"
    assert cl.patch(f"/api/customer-items/{row['id']}", json={"upc": a, "operator": "Dana"}).status_code == 409
    assert cl.patch(f"/api/customer-items/{row['id']}", json={"upc": b, "description": "Shelf", "operator": "Dana"}).status_code == 200
    assert listed(cl)[b]["label_size"] == "" and listed(cl)[b]["description"] == "Shelf"
    for i in listed(cl).values():
        assert cl.delete(f"/api/customer-items/{i['id']}", json={"operator": "Dana"}).status_code == 200
    assert listed(cl) is None and cl.get("/api/customer-items").get_json()["lists"] == []
    assert cl.delete("/api/customer-items/999", json={"operator": "Dana"}).status_code == 404


def test_only_the_customer_with_a_list_gets_it(jm, cl):
    save(cl, [{"upc": "614141007349"}])
    assert listed(cl, "NORTHWIND RETAIL LLC") and listed(cl, "Northwind") is None and listed(cl, "") is None


# ── template and proof ──
def test_the_template_on_the_list_comes_before_the_upc_match(jm, cl):
    upc = jm.upc(1)
    template(jm, f"{WHO} - {upc}.btw"); template(jm, "Shared hang tag.btw")
    ask = lambda who: cl.get("/api/templates/match", query_string={"upc": upc, "customer": who}).get_json()
    assert ask(WHO)["confidence"] == "upc"
    save(cl, [{"upc": upc, "template": r"Z:\Master Templates\shared HANG tag.btw"}])
    m = ask(WHO)
    assert m["confidence"] == "list" and m["candidates"][0]["file_name"] == "Shared hang tag.btw" == next(c["file_name"] for c in m["candidates"] if c["id"] == m["auto_id"])
    assert ask("Contoso")["confidence"] == "upc"
    r = cl.post("/api/jobs/batch", json={"jobs": [{"customer": WHO, "title": "Tag", "upc": upc, "quantity": 100}]}).get_json()
    assert r["results"][0]["template"] == "Shared hang tag.btw"


def test_a_named_proof_is_used_only_when_the_upc_does_not_lead_to_it(jm, cl):
    upc, other = jm.upc(1), jm.upc(2)
    own, shared = proof(jm, WHO, upc), proof(jm, WHO, "GROUP-7")
    ask = lambda **more: cl.get("/api/proofs/for-job", query_string={"upc": upc, "customer": WHO, **more}).get_json()
    save(cl, [{"upc": upc, "proof": own["pf_number"]}, {"upc": other, "proof": "PF-0000"}])
    assert ask()["listed"] is False and ask()["proof_id"] == own["proof_id"]
    save(cl, [{"upc": upc, "proof": shared["pf_number"].lower()}])
    assert ask()["listed"] is True and ask()["proof_id"] == shared["proof_id"]
    assert ask(skip_list=1)["proof_id"] == own["proof_id"]
    batch = cl.post("/api/jobs/batch", json={"jobs": [{"customer": WHO, "title": "Tag", "upc": upc, "quantity": 100}]}).get_json()
    assert batch["created"] == 1
    c = jm.app.get_db()
    assert c.execute("SELECT proof_id FROM jobs").fetchone()[0] == shared["proof_id"]
    c.close()


def test_each_item_says_what_it_still_needs(jm, cl):
    a, b, c = jm.upc(1), jm.upc(2), jm.upc(3)
    template(jm, f"{WHO}_{a}_2x1.btw")
    proof(jm, WHO, a)
    save(cl, [{"upc": a}, {"upc": b, "template": "gone.btw", "proof": "PF-0000"}, {"upc": c}])
    got = listed(cl)
    assert got[a]["missing"] == ["Proof not approved yet"]
    assert got[b]["missing"] == ["Proof PF-0000 not found", "No proof", "Template not found"]
    assert got[c]["missing"] == ["No proof", "No template"]


def test_an_import_takes_no_serials_and_makes_no_job(jm, cl):
    upc = jm.upc(1)
    before = jm.SS.next_start(upc)
    save(cl, [{"upc": upc}])
    assert jm.SS.next_start(upc) == before and cl.get("/api/jobs?view=active").get_json()["jobs"] == []


# ── restore ──
def test_restore_keeps_the_lists_here_and_adds_the_backups(jm, cl):
    a, b = jm.upc(1), jm.upc(2)
    for who in (WHO, "Contoso", "Initech"):
        save(cl, [{"upc": a, "description": "old"}, {"upc": b}], customer=who)
    z = os.path.join(jm.backups, jm.app.make_backup()["file"])
    save(cl, [{"upc": a, "description": "new"}], remove_absent=True)
    assert cl.delete("/api/customer-items", json={"customer": "Contoso", "operator": "Dana"}).status_code == 200
    c = sqlite3.connect(jm.config.DB_PATH)                       # a list this database never had
    c.execute("DELETE FROM customer_items WHERE customer='Initech'"); c.execute("DELETE FROM customer_item_lists WHERE customer='Initech'")
    c.commit(); c.close()
    rb = jm.restore(); rb.app_is_running = lambda: False
    rb.apply_restore(z, allow_unverified=True)
    assert {k: v["description"] for k, v in listed(cl).items()} == {a: "new"}
    assert listed(cl, "Contoso") is None and set(listed(cl, "Initech")) == {a, b}

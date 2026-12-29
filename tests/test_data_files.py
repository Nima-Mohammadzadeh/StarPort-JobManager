"""A data file that was changed after it was made is caught before a roll starts, and put back without taking a serial (data_files.py)."""
import csv
import os
import shutil

import pytest
from openpyxl import Workbook, load_workbook


@pytest.fixture
def cl(jm):
    return jm.app.app.test_client()


def make(jm, qty=100, lpr=25, qty_db=50, **more):
    res, code = jm.app.create_job({"customer": "Acme", "title": "Item", "job_ticket": "T1", "upc": jm.upc(1),
                                   "quantity": qty, "lpr": lpr, "qty_db": qty_db, **more})
    assert code == 201 and not [w for w in res["warnings"] if "copy" in w], res
    return res["job"]["id"], res["folder_path"]


def sheet_job(jm, customer, sheet, **more):
    return make(jm, customer=customer, data_sheet=sheet, job_type="special", upc=None, **more)


def files(folder, sub="Data"):
    d = os.path.join(folder, sub)
    return sorted(os.listdir(d)) if os.path.isdir(d) else []


def edit(folder, name, change=None):
    """Open in Excel, change something (or nothing) and save."""
    path = os.path.join(folder, "Data", name)
    wb = load_workbook(path)
    if change:
        change(wb.active)
    wb.save(path)


def cells(folder, name):
    wb = load_workbook(os.path.join(folder, "Data", name))
    return [list(r) for r in wb.active.iter_rows(values_only=True)]


def lose_zeros(ws):
    ws["B3"] = int(ws["B3"].value)


def start(cl, jid, n, **more):
    body = {"printer": "P1", "operator": "Sam", **more}
    r = cl.post(f"/api/jobs/{jid}/rolls/{n}/printer", json=body)
    asks = (r.get_json() or {}).get("load")                 # "is this data file loaded?" (printer_loads.py): yes
    return cl.post(f"/api/jobs/{jid}/rolls/{n}/printer", json={**body, "loaded": asks["file"]}) if asks else r


def fix(cl, jid, name, action="put_back", **more):
    return cl.post(f"/api/jobs/{jid}/data-files/fix", json={"name": name, "action": action, "operator": "Sam", **more})


def roll(cl, jid, n):
    return next(r for r in cl.get(f"/api/jobs/{jid}").get_json()["rolls"] if r["roll_number"] == n)


def sql(jm, text, *args):
    with jm.db.connect() as c:
        out = [tuple(r) for r in c.execute(text, args)]
        c.commit()
    return out


def numbers_given_out(jm):
    reg = {}
    for d, _, names in os.walk(jm.config.SERIAL_REGISTRY_DIR):
        for n in names:
            if n.endswith((".txt", ".csv", ".log", ".json", ".jsonl")):
                with open(os.path.join(d, n), "rb") as fh:
                    reg[n] = fh.read()
    return (reg, sql(jm, "SELECT upc, job_number, start, qty FROM serial_allocations ORDER BY id"),
            sql(jm, "SELECT * FROM sheet_serials ORDER BY id"), jm.SS.next_start(jm.upc(1)))


# ── what stops a roll ────────────────────────────────────────────────────────
def test_an_unchanged_file_starts(jm, cl):
    jid, folder = make(jm)
    assert start(cl, jid, 1).status_code == 200
    assert roll(cl, jid, 1)["status"] == "running"
    assert len(files(folder, "Original data")) == 2


def test_a_lost_zero_stops_start_and_says_where(jm, cl):
    jid, folder = make(jm)
    name = files(folder)[0]
    edit(folder, name, lose_zeros)
    r = start(cl, jid, 1)
    d = r.get_json()["data_file"]
    assert r.status_code == 409 and d["state"] == "changed" and d["can_put_back"] and d["label"] == "DB1"
    upc = jm.upc(1)
    assert d["examples"] == [{"row": 3, "column": "UPC", "was": upc, "now": str(int(upc)), "kind": ""}]
    assert "1 of 50 rows is different" in d["text"] and "today at" in d["text"]
    assert roll(cl, jid, 1)["status"] == "pending" and roll(cl, jid, 1)["printer"] is None


def test_text_saved_as_a_number_is_a_change_even_when_it_looks_the_same(jm, cl):
    upc = next(jm.upc(n) for n in range(1, 50) if not jm.upc(n).startswith("0")) if not jm.upc(1).startswith("0") else "812345678901"
    upc = upc[:-1] + str(jm.app.validate_upc(upc).get("corrected_upc", upc))[-1]
    jid, folder = make(jm, upc=upc)
    edit(folder, files(folder)[0], lose_zeros)
    ex = start(cl, jid, 1).get_json()["data_file"]["examples"]
    assert ex[0]["was"] == ex[0]["now"] and ex[0]["kind"] == "number"


@pytest.mark.parametrize("change, said", [
    (lambda ws: ws.delete_rows(5), "It has 49 rows and should have 50."),
    (lambda ws: ws.append([9, "x", "y"]), "It has 51 rows and should have 50."),
    (lambda ws: ws.insert_rows(4), "It has 51 rows and should have 50."),
    (lambda ws: ws.insert_cols(1), "different"),
    (lambda ws: ws.__setitem__("C4", '="A"&B4'), "1 of 50 rows is different."),
    (lambda ws: ws.__setitem__("A1", "Serial"), "1 of 50 rows is different."),
    (lambda ws: setattr(ws, "title", "Sheet9"), "now called Sheet9"),
])
def test_other_changes_that_stop_a_roll(jm, cl, change, said):
    jid, folder = make(jm)
    edit(folder, files(folder)[0], change)
    r = start(cl, jid, 1)
    assert r.status_code == 409 and said in r.get_json()["data_file"]["text"], r.get_json()


def test_saving_without_a_change_does_not_stop_it(jm, cl):
    jid, folder = make(jm)
    name = files(folder)[0]
    before = jm.app.DFILES.fingerprint(os.path.join(folder, "Data", name))
    edit(folder, name)
    edit(folder, name, lambda ws: setattr(ws.column_dimensions["A"], "width", 40))
    assert jm.app.DFILES.fingerprint(os.path.join(folder, "Data", name)) != before
    assert start(cl, jid, 1).status_code == 200
    edit(folder, name, lose_zeros)                              # and a real change after that is still caught
    assert start(cl, jid, 2).status_code == 409


def test_only_the_files_the_roll_prints_from_count(jm, cl):
    jid, folder = make(jm, qty=100, lpr=30, qty_db=50)          # roll 2 is records 31-60: it runs from DB1 into DB2
    edit(folder, files(folder)[1], lose_zeros)
    assert start(cl, jid, 1).status_code == 200
    assert start(cl, jid, 2).get_json()["data_file"]["label"] == "DB2"
    assert start(cl, jid, 3).status_code == 409


def test_resume_and_several_rolls_at_once_are_checked_and_finishing_is_not(jm, cl):
    jid, folder = make(jm)
    assert start(cl, jid, 1).status_code == 200
    assert cl.post(f"/api/jobs/{jid}/rolls/1", json={"status": "paused", "operator": "Sam"}).status_code == 200
    edit(folder, files(folder)[0], lose_zeros)
    assert cl.post(f"/api/jobs/{jid}/rolls/1", json={"status": "running", "operator": "Sam"}).status_code == 409
    r = cl.post(f"/api/jobs/{jid}/rolls/bulk", json={"roll_numbers": [2, 3], "status": "running", "operator": "Sam"})
    assert r.status_code == 409 and "Don't print" in r.get_json()["error"]
    assert roll(cl, jid, 1)["status"] == "paused" and roll(cl, jid, 3)["status"] == "pending"
    assert cl.post(f"/api/jobs/{jid}/rolls/1", json={"status": "complete", "operator": "Sam"}).status_code == 200


def test_a_held_job_asks_about_the_hold_first(jm, cl):
    jid, folder = make(jm)
    edit(folder, files(folder)[0], lose_zeros)
    cl.patch(f"/api/jobs/{jid}", json={"status": "On Hold", "hold": {"reason": "Proof", "waiting_on": "Dana"}})
    assert "hold" in start(cl, jid, 1).get_json()
    assert "data_file" in start(cl, jid, 1, hold_ok=True).get_json()


def test_a_damaged_file_and_a_missing_one(jm, cl):
    jid, folder = make(jm)
    a, b = files(folder)
    with open(os.path.join(folder, "Data", a), "wb") as fh:
        fh.write(b"not a workbook")
    os.remove(os.path.join(folder, "Data", b))
    assert "can't be opened" in start(cl, jid, 1).get_json()["data_file"]["text"]
    assert start(cl, jid, 3).get_json()["data_file"]["state"] == "missing"
    for n, name in ((1, a), (3, b)):
        assert fix(cl, jid, name).status_code == 200
        assert start(cl, jid, n).status_code == 200


# ── making it again ──────────────────────────────────────────────────────────
@pytest.mark.parametrize("kind", ["upc", "cdo", "go2", "tools sheet"])
def test_made_again_is_the_same_file_and_takes_no_numbers(jm, cl, kind):
    if kind == "upc":
        jid, folder = make(jm, epc_filter=2)
    elif kind == "tools sheet":
        key = cl.post("/api/custom-sheets", json={"customer": "Northline", "first_serial": 1201, "epc_column": "EPC", "operator": "Dana", "columns": [
            {"header": "Serial", "type": "serial", "digits": 10, "base": "dec"},
            {"header": "EPC", "type": "combine", "template": "4E4C5200000000{Serial}"}]}).get_json()["sheet"]["sheet_key"]
        jid, folder = sheet_job(jm, "Northline", key)
    else:
        jid, folder = sheet_job(jm, kind.upper(), {"cdo": "cdo_seq", "go2": "go2_rand"}[kind])
    name = files(folder)[0]
    before, given = cells(folder, name), numbers_given_out(jm)
    with open(os.path.join(folder, "Data", name), "rb") as fh:
        as_made = fh.read()

    edit(folder, name, lambda ws: ws.delete_rows(2, 10))
    assert start(cl, jid, 1).status_code == 409
    assert fix(cl, jid, name).status_code == 200

    assert cells(folder, name) == before
    with open(os.path.join(folder, "Data", name), "rb") as fh:
        assert fh.read() == as_made
    assert numbers_given_out(jm) == given
    assert len(files(folder)) == 2 and len(files(folder, "Changed data")) == 1       # the changed one is kept, out of Data
    assert start(cl, jid, 1).status_code == 200
    said = sql(jm, "SELECT actor, message FROM activity WHERE kind='data_file'")
    assert len(said) == 1 and said[0][0] == "Sam" and "made again with the same serials" in said[0][1]


def test_a_changed_copy_is_never_used(jm, cl):
    """Someone edited the copy too: it isn't the original any more, so it can't be put back."""
    jid, folder = make(jm)
    name = files(folder)[0]
    copy = next(f for f in files(folder, "Original data") if "_DB1 " in f)
    with open(os.path.join(folder, "Original data", copy), "ab") as fh:
        fh.write(b"x")
    edit(folder, name, lose_zeros)
    d = start(cl, jid, 1).get_json()["data_file"]
    assert not d["can_put_back"] and "no copy to compare" in d["text"]
    assert fix(cl, jid, name).status_code == 409
    assert files(folder, "Changed data") == []                                       # nothing was moved
    assert fix(cl, jid, name, "keep", sha=d["sha"]).status_code == 200               # the floor isn't stuck
    assert start(cl, jid, 1).status_code == 200


def test_a_file_that_is_open_stays_as_it_was(jm, cl, monkeypatch):
    jid, folder = make(jm)
    name = files(folder)[0]
    edit(folder, name, lose_zeros)
    changed = cells(folder, name)

    def in_use(*a):
        raise PermissionError(13, "in use")
    monkeypatch.setattr(jm.app.DFILES.os, "replace", in_use)
    r = fix(cl, jid, name)
    monkeypatch.undo()
    assert r.status_code == 409 and "Close it in Excel" in r.get_json()["error"]
    assert cells(folder, name) == changed and len(files(folder)) == 2 and files(folder, "Changed data") == []


def test_the_apps_own_file_can_only_be_made_again(jm, cl):
    jid, folder = make(jm)
    name = files(folder)[0]
    edit(folder, name, lose_zeros)
    sha = start(cl, jid, 1).get_json()["data_file"]["sha"]
    assert fix(cl, jid, name, "keep", sha=sha).status_code == 409
    assert start(cl, jid, 1).status_code == 409


def test_what_the_fix_call_refuses(jm, cl):
    jid, folder = make(jm)
    name = files(folder)[0]
    assert fix(cl, jid, "../" + name).status_code == 404
    assert fix(cl, jid, name, "delete").status_code == 400
    assert cl.post(f"/api/jobs/{jid}/data-files/fix", json={"name": name, "action": "put_back"}).status_code == 400
    assert fix(cl, 999, name).status_code == 404
    cl.patch(f"/api/jobs/{jid}", json={"status": "Cancelled"})
    assert fix(cl, jid, name).status_code == 409


# ── files that change on purpose, and jobs without a record ──────────────────
def test_added_data_is_watched_too(jm, cl):
    jid, folder = make(jm)
    r = cl.post(f"/api/jobs/{jid}/additions", json={"quantity": 50, "added_by": "Sam"})
    assert r.status_code == 201, r.get_json()
    assert start(cl, jid, 1).status_code == 200 and start(cl, jid, 5).status_code == 200
    name = next(f for f in files(folder) if "_ADD1" in f)
    given = numbers_given_out(jm)
    edit(folder, name, lose_zeros)
    assert start(cl, jid, 2).status_code == 200                 # the original order's files are fine
    assert start(cl, jid, 6).get_json()["data_file"]["label"] == "Added data #1"
    assert fix(cl, jid, name).status_code == 200 and start(cl, jid, 6).status_code == 200
    assert numbers_given_out(jm) == given


def test_a_data_sheet_added_later_is_watched(jm, cl):
    res, _ = jm.app.create_job({"customer": "CDO", "title": "x", "job_ticket": "C1", "job_type": "special", "quantity": 50, "lpr": 25})
    jid, folder = res["job"]["id"], res["folder_path"]
    assert cl.post(f"/api/jobs/{jid}/data-sheet", json={"operator": "Sam"}).status_code == 201
    edit(folder, files(folder)[0], lambda ws: ws.delete_rows(3))
    assert start(cl, jid, 1).status_code == 409


def test_a_job_made_before_this_starts_as_before(jm, cl):
    jid, folder = make(jm)
    sql(jm, "DROP TABLE data_files")
    shutil.rmtree(os.path.join(folder, "Original data"))
    jm.app.init_db()                                            # the first start after the update
    edit(folder, files(folder)[0], lose_zeros)
    assert start(cl, jid, 1).status_code == 200
    assert cl.post(f"/api/jobs/{jid}/additions", json={"quantity": 25, "added_by": "Sam"}).status_code == 201
    assert start(cl, jid, 5).status_code == 200


def customer_job(jm, cl, ext="xlsx"):
    res, _ = jm.app.create_job({"customer": "Zed", "title": "Item", "job_ticket": "Z1", "job_type": "special", "quantity": 40, "lpr": 20})
    jid, folder = res["job"]["id"], res["folder_path"]
    path = os.path.join(folder, "Data", f"cust.{ext}")
    rows = [["Serial", "EPC"]] + [[f"{n:06d}", f"E280{n:020X}"] for n in range(40)]
    if ext == "xlsx":
        wb = Workbook()
        for r in rows:
            wb.active.append(r)
        wb.save(path)
    else:
        with open(path, "w", newline="") as fh:
            csv.writer(fh).writerows(rows)
    return jid, folder, path


def build(cl, jid, name, **more):
    r = cl.post(f"/api/jobs/{jid}/rolls/from-data", json={"files": [name], "epc_column": 1, "serial_column": 0, "lpr": 20, "apply": True, **more})
    assert r.status_code == 200, r.get_json()
    return r.get_json()


@pytest.mark.parametrize("ext", ["xlsx", "csv"])
def test_a_customers_file_is_watched_once_the_rolls_are_made_from_it(jm, cl, ext):
    jid, folder, path = customer_job(jm, cl, ext)
    with open(path, "ab") as fh:
        fh.write(b"")
    build(cl, jid, os.path.basename(path))
    with open(path, "rb") as fh:
        as_sent = fh.read()

    def change():
        if ext == "xlsx":
            edit(folder, "cust.xlsx", lambda ws: ws.__setitem__("A2", 0))
        else:
            with open(path, "wb") as fh:
                fh.write(as_sent.replace(b"000003", b"3"))
    change()
    d = start(cl, jid, 1).get_json()["data_file"]
    assert d["source"] == "file" and d["can_put_back"] and "roll tracker was made from it" in d["text"] and len(d["examples"]) == 1
    assert fix(cl, jid, d["name"]).status_code == 200
    with open(path, "rb") as fh:
        assert fh.read() == as_sent
    assert start(cl, jid, 1).status_code == 200

    change()                                                    # the customer's new file is the right one
    sha = start(cl, jid, 2).get_json()["data_file"]["sha"]
    assert fix(cl, jid, d["name"], "keep", sha="another").status_code == 409
    assert fix(cl, jid, d["name"], "keep", sha=sha).status_code == 200
    assert start(cl, jid, 2).status_code == 200
    assert "chose to use it as it is" in sql(jm, "SELECT message FROM activity WHERE kind='data_file' ORDER BY id DESC")[0][0]


def test_a_customers_file_nobody_built_from_is_not_checked(jm, cl):
    jid, folder, path = customer_job(jm, cl)
    edit(folder, "cust.xlsx", lambda ws: ws.delete_rows(2))
    assert start(cl, jid, 1).status_code == 200


def test_rebuilding_from_a_changed_file_warns_and_then_watches_it_as_it_is(jm, cl):
    jid, folder = make(jm, qty=50, qty_db=None)
    name = files(folder)[0]
    edit(folder, name, lambda ws: ws.delete_rows(2))
    body = {"epc_column": 2, "lpr": 25}
    pv = build(cl, jid, name, **body, apply=False)
    assert any("is not as it was" in w for w in pv["warnings"])
    build(cl, jid, name, **body)
    assert start(cl, jid, 1).status_code == 200
    edit(folder, name, lose_zeros)
    assert start(cl, jid, 2).get_json()["data_file"]["source"] == "file"


def test_rebuilding_from_the_unchanged_file_keeps_it_the_apps_own(jm, cl):
    jid, folder = make(jm)
    a, b = files(folder)
    edit(folder, a)                                             # saved, nothing changed
    r = cl.post(f"/api/jobs/{jid}/rolls/from-data", json={"files": [a], "epc_column": 2, "serial_column": 0, "lpr": 10, "apply": True})
    assert r.status_code == 200
    assert sql(jm, "SELECT name, seq, source FROM data_files ORDER BY name") == [(a, 0, "app"), (b, None, "app")]
    edit(folder, b, lose_zeros)                                 # no roll prints from it any more
    assert start(cl, jid, 5).status_code == 200


# ── when it can't look ───────────────────────────────────────────────────────
def test_a_share_that_is_away_does_not_stop_the_floor_and_is_written_down(jm, cl):
    jid, folder = make(jm)
    os.rename(folder, folder + " away")
    assert start(cl, jid, 1).status_code == 200
    os.rename(folder + " away", folder)
    assert "started without checking" in sql(jm, "SELECT message FROM activity WHERE kind='data_file'")[0][0]


def test_a_copy_that_cannot_be_saved_does_not_stop_the_job(jm, cl, monkeypatch):
    def full(*a, **k):
        raise OSError(28, "disk full")
    monkeypatch.setattr(jm.app.DFILES.shutil, "copyfile", full)
    res, code = jm.app.create_job({"customer": "Acme", "title": "Item", "job_ticket": "T1", "upc": jm.upc(1), "quantity": 50, "lpr": 25})
    monkeypatch.undo()
    assert code == 201 and any("No copy could be saved" in w for w in res["warnings"])
    jid, folder = res["job"]["id"], res["folder_path"]
    assert start(cl, jid, 1).status_code == 200
    edit(folder, files(folder)[0], lose_zeros)
    d = start(cl, jid, 2).get_json()["data_file"]
    assert not d["can_put_back"]


def test_a_failed_addition_leaves_no_copy(jm, cl, monkeypatch):
    jid, folder = make(jm)
    had = files(folder, "Original data")

    def fail(*a, **k):
        raise RuntimeError("no")
    monkeypatch.setattr(jm.app, "_insert_rolls", fail)
    assert cl.post(f"/api/jobs/{jid}/additions", json={"quantity": 25, "added_by": "Sam"}).status_code == 500
    monkeypatch.undo()
    assert files(folder, "Original data") == had and len(files(folder)) == 2


def test_deleting_the_job_drops_the_record(jm, cl):
    jid, _ = make(jm)
    assert cl.delete(f"/api/jobs/{jid}").status_code == 200
    assert sql(jm, "SELECT COUNT(*) FROM data_files") == [(0,)]

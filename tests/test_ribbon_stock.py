"""Ribbon estimate per job, and the Inventory page (ribbon_stock.py)."""
import importlib
import io
import os
import sys
from datetime import date

import pytest
from openpyxl import load_workbook
from source import load

R = load("jobmanager.ribbon")

AWXFH = {"code": "AWXFH", "width": '4.33"', "operator": "Somebody else"}
PASSWORD = "correct-horse"


@pytest.fixture
def api(jm):
    """A browser signed in as Dana."""
    sys.path.insert(0, jm.root)
    try:
        signin = importlib.import_module("jobmanager.signin")
    finally:
        sys.path.remove(jm.root)
    with jm.db.connect() as conn:
        signin.set_password(conn, "Dana", PASSWORD)
        conn.commit()
    c = jm.app.app.test_client()
    assert c.post("/api/signin", json={"name": "Dana", "password": PASSWORD}).status_code == 200
    assert c.post("/api/settings", json={"ribbon_waste_pct": 0}).status_code == 200
    return c


def _job(jm, n, **extra):
    body, code = jm.app.create_job({"customer": "Acme", "title": "Care label", "job_ticket": f"T{n}", "upc": jm.upc(n),
                                    "material": "Paper", "label_size": "4 x 2", "quantity": 1000, "lpr": 500, **extra})
    assert code == 201, body
    return body["job"]["id"]


def _row(api, code="AWXFH", width='4.33"'):
    rows = [r for r in api.get("/api/ribbon/inventory").get_json()["ribbons"] if (r["code"], r["width"]) == (code, width)]
    assert len(rows) == 1
    return rows[0]


# ── the estimate ──────────────────────────────────────────────────────────────
def test_estimate_is_label_length_plus_gap_over_the_roll_length():
    e = R.estimate(R.callout("Paper", "4 x 2"), "4 x 2", 10000, waste_pct=0)
    assert (e["metres"], e["rolls"], e["pull"], e["roll_m"]) == (539.8, 1.2, 2, 450)     # 10,000 x 2.125 in
    assert R.estimate(R.callout("Paper", "4 x 2"), "4 x 2", 10000, gap_in=0, waste_pct=10)["metres"] == 558.8


@pytest.mark.parametrize("name", [c["name"] for c in R.COLORED])
def test_every_colored_ribbon_is_a_300_m_roll(name):
    assert R.estimate(R.callout("Paper", "2 x 1", name), "2 x 1", 1000)["roll_m"] == 300


def test_no_estimate_without_a_ribbon_a_label_length_or_labels():
    r = R.callout("BOPP", "2 x 1")
    assert R.estimate(None, "2 x 1", 1000) is None
    assert R.estimate(r, "2", 1000) is None
    assert R.estimate(r, "2 x 1", 0) is None and R.estimate(r, "2 x 1", None) is None


@pytest.mark.parametrize("title", ["Hang tag RFID", "hangtags", "HANG-TAG"])
def test_hang_tags_have_no_gap(jm, api, title):
    hang, care = _job(jm, 1, title=title), _job(jm, 2)
    use = lambda jid: api.get(f"/api/jobs/{jid}").get_json()["job"]["ribbon_use"]
    assert use(hang)["metres"] == 50.8 and use(care)["metres"] == 54.0


def test_job_without_a_ribbon_has_no_estimate(jm, api):
    jid = _job(jm, 1, material="")
    assert api.get(f"/api/jobs/{jid}").get_json()["job"]["ribbon_use"] is None


# ── settings ──────────────────────────────────────────────────────────────────
@pytest.mark.parametrize("key, value", [("ribbon_roll_m", 0), ("ribbon_roll_m", "long"), ("ribbon_gap_in", -1),
                                        ("ribbon_gap_in", "nan"), ("ribbon_waste_pct", 101), ("ribbon_waste_pct", True), ("ribbon_waste_pct", [])])
def test_bad_ribbon_settings_are_refused(api, key, value):
    assert api.post("/api/settings", json={key: value}).status_code == 400


def test_ribbon_settings_are_used_and_blank_is_the_default(jm, api):
    jid = _job(jm, 1)
    assert api.post("/api/settings", json={"ribbon_roll_m": "600", "ribbon_gap_in": 0}).status_code == 200
    use = api.get(f"/api/jobs/{jid}").get_json()["job"]["ribbon_use"]
    assert use["roll_m"] == 600 and use["metres"] == 50.8
    s = api.post("/api/settings", json={"ribbon_roll_m": "", "ribbon_gap_in": ""}).get_json()["settings"]
    assert s["ribbon_roll_m"] == 450 and s["ribbon_gap_in"] == 0.125


# ── the inventory ─────────────────────────────────────────────────────────────
def test_every_stocked_ribbon_is_listed_once(api):
    rows = [(r["code"], r["width"]) for r in api.get("/api/ribbon/inventory").get_json()["ribbons"]]
    assert rows[:2] == [("AWXFH", '2.56"'), ("AWXFH", '4.33"')] and len(rows) == len(set(rows)) == 11


def test_open_jobs_need_ribbon_only_for_labels_not_done(jm, api):
    jid = _job(jm, 1)
    assert _row(api)["jobs"][0]["labels_left"] == 1000
    api.post(f"/api/jobs/{jid}/rolls/1", json={"status": "complete", "operator": "Dana"})
    assert _row(api)["jobs"][0]["labels_left"] == 500
    api.patch(f"/api/jobs/{jid}", json={"status": "Cancelled", "operator": "Dana"})
    assert _row(api)["jobs"] == [] and _row(api)["needed"] == 0


def test_a_job_that_cant_be_counted_is_named(jm, api):
    _job(jm, 1, material="")
    _job(jm, 2, label_size="")
    assert [m["why"] for m in api.get("/api/ribbon/inventory").get_json()["missing"]] == ["no material", "no label size"]


def test_a_stocked_ribbon_typed_by_hand_counts_on_its_own_row(jm, api):
    _job(jm, 1, ribbon="h-gld-80-z", label_size="2 x 1")
    _job(jm, 2, ribbon="axr1", label_size="2 x 1")
    assert len(_row(api, "H-GLD-80-Z", '3.15"')["jobs"]) == 1 and len(_row(api, "AXR1", '2.56"')["jobs"]) == 1
    assert len(api.get("/api/ribbon/inventory").get_json()["ribbons"]) == 11


def test_count_receive_use_and_the_states(jm, api):
    _job(jm, 1, quantity=20000, lpr=5000)                            # 2.4 rolls
    post = lambda **b: api.post("/api/ribbon/inventory", json={**AWXFH, **b})
    assert (_row(api)["needed"], _row(api)["state"]) == (2.4, "short")
    assert post(on_hand=2).get_json()["on_hand"] == 2
    assert post(add=3).get_json()["on_hand"] == 5
    assert post(add=-1).get_json()["on_hand"] == 4
    assert post(add=-10).status_code == 400
    assert (_row(api)["reorder_at"], _row(api)["after"], _row(api)["state"]) == (12, 1.6, "low")
    assert post(reorder_at=1.6).status_code == 200                   # 1.6 left is not fewer than 1.6
    assert (_row(api)["on_hand"], _row(api)["state"]) == (4, "ok")
    assert post(reorder_at="").status_code == 200 and _row(api)["reorder_at"] == 12
    log = api.get("/api/ribbon/inventory").get_json()["log"]
    assert [(e["change"], e["note"], e["who"]) for e in log] == [(-1, "used", "Dana"), (3, "received", "Dana"), (2, "counted", "Dana")]


@pytest.mark.parametrize("body", [{}, {"on_hand": "lots"}, {"on_hand": -1}, {"on_hand": "nan"}, {"add": True}, {"add": [1]},
                                  {"reorder_at": -1}, {"on_hand": 1, "code": ""}])
def test_bad_counts_are_refused(api, body):
    assert api.post("/api/ribbon/inventory", json={**AWXFH, **body}).status_code == 400
    assert api.get("/api/ribbon/inventory").get_json()["log"] == []


# ── who may see the counts ───────────────────────────────────────────────────
def test_inventory_needs_signin(jm, api):
    assert api.post("/api/ribbon/inventory", json={**AWXFH, "on_hand": 5}).status_code == 200
    out = jm.app.app.test_client()                                        # never signed in
    api.post("/api/signout")                                              # ...and one that has signed out
    for c in (out, api):
        for r in (c.get("/api/ribbon/inventory"), c.get("/api/ribbon/inventory/export"),
                  c.post("/api/ribbon/inventory", json={**AWXFH, "add": 1})):
            assert r.status_code == 401 and set(r.get_json()) == {"error"}
    with jm.db.connect() as conn:
        assert [r["on_hand"] for r in conn.execute("SELECT on_hand FROM ribbon_stock")] == [5]


def test_no_counts_outside_inventory(jm, api):
    jid = _job(jm, 1)
    before = api.get("/api/activity?limit=200").get_json()["items"]
    assert api.post("/api/ribbon/inventory", json={**AWXFH, "on_hand": 7391}).status_code == 200
    assert api.post("/api/ribbon/inventory", json={**AWXFH, "add": -3, "reorder_at": 6173}).status_code == 200
    assert api.get("/api/activity?limit=200").get_json()["items"] == before   # the stock log is the only history
    out = jm.app.app.test_client()
    for url in (f"/api/jobs/{jid}", "/api/activity?limit=200", "/api/meta", "/api/stamp", "/api/jobs", "/api/me", "/"):
        text = out.get(url).get_data(as_text=True)
        keys = () if url == "/" else ('"on_hand"', '"reorder_at"')     # the page's own script names these fields
        assert not any(n in text for n in ("7391", "7388", "6173", *keys)), url
    assert out.get(f"/api/jobs/{jid}").get_json()["job"]["ribbon_use"]["pull"] == 1    # how many to pull is for everyone


def test_the_name_kept_is_the_signed_in_one(api):
    api.post("/api/ribbon/inventory", json={**AWXFH, "on_hand": 4}, headers={"X-Operator": "Somebody else"})
    assert [e["who"] for e in api.get("/api/ribbon/inventory").get_json()["log"]] == ["Dana"]


def test_answers_with_counts_are_not_kept_by_the_browser(api):
    for url in ("/api/ribbon/inventory", "/api/ribbon/inventory/export"):
        assert api.get(url).headers["Cache-Control"] == "no-store", url


# ── the export ───────────────────────────────────────────────────────────────
def _export(api):
    r = api.get("/api/ribbon/inventory/export")
    assert r.status_code == 200
    assert f'ribbon-inventory-{date.today():%Y-%m-%d}.xlsx' in r.headers["Content-Disposition"]
    return load_workbook(io.BytesIO(r.data))


def test_export_has_both_sheets(jm, api):
    _job(jm, 1, quantity=20000, lpr=5000)                                  # 2.4 rolls
    for n in range(35):                                                    # more than the page lists
        api.post("/api/ribbon/inventory", json={**AWXFH, "on_hand": n + 1})
    api.post("/api/ribbon/inventory", json={"code": "=1+1", "width": "\x01", "on_hand": 2})
    wb = _export(api)
    assert wb.sheetnames == ["Stock", "History"]
    stock, history = wb["Stock"], wb["History"]
    assert [c.value for c in stock[1]] == ["Ribbon", "Width", "Color", "On hand", "Needed", "Left", "Reorder at", "Status"]
    assert [c.value for c in history[1]] == ["Date", "Ribbon", "Width", "Change", "On hand", "Who", "Why"]
    for sheet in (stock, history):
        assert sheet.freeze_panes == "A2" and all(c.font.bold for c in sheet[1])
        assert sheet.column_dimensions["A"].width >= 10
    row = next(r for r in stock.iter_rows(min_row=2, values_only=True) if r[:2] == ("AWXFH", '4.33"'))
    assert row == ("AWXFH", '4.33"', None, 35, 2.4, 32.6, 12, "OK")
    assert history.max_row == 37 and history["D2"].value == 2 and history["F2"].value == "Dana"
    assert history["A2"].is_date and history["G2"].value == "counted"
    typed = [c for sheet in (stock, history) for r in sheet.iter_rows() for c in r if c.value == "=1+1"]
    assert len(typed) == 2 and all(c.data_type == "s" for c in typed)      # text, never a formula


def test_export_of_an_empty_inventory(api):
    wb = _export(api)
    assert wb["Stock"].max_row == 12 and wb["History"].max_row == 1


def test_a_ribbon_name_that_is_not_text_is_refused(api):
    body = '{"code": "\\ud800", "width": "", "on_hand": 1}'
    assert api.post("/api/ribbon/inventory", data=body, content_type="application/json").status_code == 400


# ── restore ──────────────────────────────────────────────────────────────────
def _restore(jm, backup):
    RB = jm.restore()
    RB.app_is_running = lambda: False
    RB.apply_restore(os.path.join(jm.backups, backup["file"]), keep=False, allow_unverified=True)


def test_restore_keeps_ribbon_count(jm, api):
    api.post("/api/ribbon/inventory", json={**AWXFH, "on_hand": 9})
    backup = jm.app.make_backup()
    assert backup["success"], backup
    api.post("/api/ribbon/inventory", json={**AWXFH, "add": -4})            # counted since
    api.post("/api/ribbon/inventory", json={"code": "AXR1", "width": '4.33"', "on_hand": 3})
    _restore(jm, backup)
    with jm.db.connect() as conn:
        assert [(r["code"], r["on_hand"]) for r in conn.execute("SELECT * FROM ribbon_stock ORDER BY code")] == [("AWXFH", 5), ("AXR1", 3)]
        assert [r["on_hand"] for r in conn.execute("SELECT on_hand FROM ribbon_stock_log ORDER BY id")] == [9, 5, 3]


@pytest.mark.parametrize("opened", [False, True])
def test_restore_brings_the_count_back_where_there_is_none(jm, api, opened):
    api.post("/api/ribbon/inventory", json={**AWXFH, "on_hand": 9})
    backup = jm.app.make_backup()
    with jm.db.connect() as conn:
        conn.execute("DROP TABLE ribbon_stock")
        conn.execute("DROP TABLE ribbon_stock_log")
        conn.commit()
    if opened:                                                              # the page was opened: empty tables
        api.get("/api/ribbon/inventory")
    _restore(jm, backup)
    with jm.db.connect() as conn:
        assert [r["on_hand"] for r in conn.execute("SELECT on_hand FROM ribbon_stock")] == [9]


@pytest.mark.parametrize("counted_at_backup_time", [True, False])
def test_restore_with_only_reorder_points_here_brings_the_counts_back(jm, api, counted_at_backup_time):
    if counted_at_backup_time:
        api.post("/api/ribbon/inventory", json={**AWXFH, "on_hand": 9, "reorder_at": 4})
    api.post("/api/ribbon/inventory", json={"code": "AWR1", "width": '4.33"', "reorder_at": 7})
    backup = jm.app.make_backup()
    with jm.db.connect() as conn:
        conn.execute("DELETE FROM ribbon_stock")
        conn.execute("DELETE FROM ribbon_stock_log")
        conn.commit()
    api.post("/api/ribbon/inventory", json={**AWXFH, "reorder_at": 2})       # set here, nothing counted
    api.post("/api/ribbon/inventory", json={"code": "AXR1", "width": '4.33"', "reorder_at": 3})
    _restore(jm, backup)
    with jm.db.connect() as conn:
        rows = {r["code"]: (r["on_hand"], r["reorder_at"]) for r in conn.execute("SELECT * FROM ribbon_stock")}
        log = [r["on_hand"] for r in conn.execute("SELECT on_hand FROM ribbon_stock_log")]
    assert rows == {"AWXFH": (9 if counted_at_backup_time else 0, 2), "AXR1": (0, 3), "AWR1": (0, 7)}
    assert log == ([9] if counted_at_backup_time else [])

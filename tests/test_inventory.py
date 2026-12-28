"""The Inventory page (jobmanager/inventory.py): ribbon and inlay rolls on hand, for everyone."""
import io
import os
from datetime import date

import pytest
from openpyxl import load_workbook

AWXFH = {"item": "AWXFH", "width": '4.33"'}
DOG = {"item": "Dogbone"}


@pytest.fixture
def api(jm):
    """A browser on a PC where Dana is the name set in Settings."""
    c = jm.app.app.test_client()
    c.environ_base["HTTP_X_OPERATOR"] = "Dana"
    return c


def _all(api):
    return {s["key"]: s for s in api.get("/api/inventory").get_json()["sections"]}


def _rows(api, section):
    return _all(api)[section]["rows"]


def _row(api, section="ribbon", item="AWXFH", width='4.33"'):
    rows = [r for r in _rows(api, section) if (r["item"], r["width"]) == (item, width if section == "ribbon" else "")]
    assert len(rows) == 1, rows
    return rows[0]


def _post(api, section="ribbon", **body):
    return api.post(f"/api/inventory/{section}", json={**(AWXFH if section == "ribbon" else DOG), **body})


def _inlay(api, name):
    assert api.post("/api/inlays", json={"name": name}).status_code == 200


def _stock_part(api, part, inlay):
    assert api.post("/api/stock", json={"part_number": part, "label_size": "2 x 1", "inlay": inlay}).status_code in (200, 201)


# ── the lists ─────────────────────────────────────────────────────────────────
def test_there_are_two_sections(api):
    d = api.get("/api/inventory").get_json()["sections"]
    assert [(s["key"], s["title"], s["item_label"], s["has_width"]) for s in d] == [
        ("ribbon", "Ribbon", "Ribbon", True), ("inlays", "Inlays", "Inlay", False)]


def test_every_stocked_ribbon_is_listed_once(api):
    rows = [(r["item"], r["width"]) for r in _rows(api, "ribbon")]
    assert rows[:2] == [("AWXFH", '2.56"'), ("AWXFH", '4.33"')] and len(rows) == len(set(rows)) == 11
    assert {r["color"] for r in _rows(api, "ribbon")} >= {None, "Gold"}


def test_inlays_are_the_apps_inlay_names_once_each(api):
    before = {r["item"].lower() for r in _rows(api, "inlays")}
    _inlay(api, "Zeta 9")
    _stock_part(api, "106STK1", "zeta 9")                     # the same inlay, typed differently
    _stock_part(api, "106STK2", "Alpha 1")                    # only on the stock list
    names = [r["item"] for r in _rows(api, "inlays")]
    assert {n.lower() for n in names} == before | {"zeta 9", "alpha 1"} and len(names) == len(before) + 2
    assert "Zeta 9" in names and names == sorted(names, key=str.lower)


def test_a_counted_inlay_stays_when_it_leaves_the_lists(api):
    _inlay(api, "Gone Soon")
    assert _post(api, "inlays", item="Gone Soon", on_hand=3).status_code == 200
    assert api.delete("/api/inlays/Gone%20Soon").status_code == 200
    assert _row(api, "inlays", "Gone Soon")["on_hand"] == 3


def test_an_inlay_keeps_one_count_however_it_is_typed(api):
    _inlay(api, "Dogbone")
    _post(api, "inlays", item="DOGBONE", add=2)
    _post(api, "inlays", item="dogbone", add=3)
    assert _row(api, "inlays", "Dogbone")["on_hand"] == 5


def test_a_count_of_zero_is_a_count(api):
    _inlay(api, "Dogbone")
    row = lambda: _row(api, "inlays", "Dogbone")
    assert row()["counted"] is False
    _post(api, "inlays", reorder_at=2)
    assert row()["counted"] is False                           # a reorder point is not a count
    assert _post(api, "inlays", item="DOGBONE", on_hand=0).status_code == 200
    assert (row()["counted"], row()["on_hand"]) == (True, 0)
    assert [(e["change"], e["on_hand"], e["note"]) for e in _all(api)["inlays"]["log"]] == [(0, 0, "counted")]


@pytest.mark.parametrize("left, stays", [({}, False), ({"on_hand": 2}, True), ({"reorder_at": 3}, True), ({"reorder_at": 0}, True)])
def test_a_removed_inlay_at_zero_is_no_longer_listed(api, left, stays):
    _inlay(api, "Old Name")
    _post(api, "inlays", item="Old Name", on_hand=5)
    _post(api, "inlays", item="Old Name", add=-5)
    if left:
        _post(api, "inlays", item="Old Name", **left)
    assert api.delete("/api/inlays/Old%20Name").status_code == 200
    assert ("Old Name" in [r["item"] for r in _rows(api, "inlays")]) == stays
    assert "Old Name" in [e["item"] for e in _all(api)["inlays"]["log"]]      # the history stays


# ── counting ──────────────────────────────────────────────────────────────────
def test_count_receive_use_and_the_ribbon_states(api):
    assert (_row(api)["reorder_at"], _row(api)["state"]) == (12, "low")
    assert _post(api, on_hand=12).get_json()["on_hand"] == 12
    assert _row(api)["state"] == "ok"                          # 12 is not fewer than 12
    assert _post(api, add=-1).get_json()["on_hand"] == 11 and _row(api)["state"] == "low"
    assert _post(api, add=3).get_json()["on_hand"] == 14
    assert _post(api, add=-20).status_code == 400
    assert _post(api, reorder_at=20).status_code == 200 and (_row(api)["on_hand"], _row(api)["state"]) == (14, "low")
    assert _post(api, reorder_at="").status_code == 200 and _row(api)["reorder_at"] == 12
    assert [(e["change"], e["note"], e["who"]) for e in _all(api)["ribbon"]["log"]] == [
        (3, "received", "Dana"), (-1, "used", "Dana"), (12, "counted", "Dana")]


def test_an_inlay_has_no_reorder_point_until_one_is_set(api):
    _inlay(api, "Dogbone")
    row = lambda: _row(api, "inlays", "Dogbone")
    assert (row()["reorder_at"], row()["state"]) == (None, None)
    _post(api, "inlays", on_hand=2)
    assert row()["state"] is None
    _post(api, "inlays", reorder_at=3)
    assert row()["state"] == "low"
    _post(api, "inlays", add=1)
    assert row()["state"] == "ok"
    _post(api, "inlays", reorder_at="")
    assert (row()["reorder_at"], row()["state"]) == (None, None)


def test_the_sections_are_kept_apart(api):
    _post(api, on_hand=4)
    api.post("/api/inventory/inlays", json={"item": "AWXFH", "on_hand": 9})
    assert _row(api)["on_hand"] == 4 and _row(api, "inlays", "AWXFH")["on_hand"] == 9
    assert [len(s["log"]) for s in _all(api).values()] == [1, 1]


def test_two_pcs_adding_at_once_both_count(jm, api):
    import threading
    def add():
        c = jm.app.app.test_client()
        for _ in range(10):
            assert c.post("/api/inventory/inlays", json={**DOG, "add": 1}).status_code == 200
    threads = [threading.Thread(target=add) for _ in range(4)]
    [t.start() for t in threads]
    [t.join() for t in threads]
    assert _row(api, "inlays", "Dogbone")["on_hand"] == 40


def test_the_name_is_the_one_the_browser_sends(jm, api):
    jm.app.app.test_client().post("/api/inventory/ribbon", json={**AWXFH, "on_hand": 4})       # no name set on that PC
    _post(api, add=1)
    assert [e["who"] for e in _all(api)["ribbon"]["log"]] == ["Dana", None]


@pytest.mark.parametrize("body", [{}, {"on_hand": "lots"}, {"on_hand": -1}, {"on_hand": "nan"}, {"add": True}, {"add": [1]},
                                  {"reorder_at": -1}, {"on_hand": 1, "item": ""}, {"on_hand": 1, "item": "   "}])
def test_bad_counts_are_refused(api, body):
    for section in ("ribbon", "inlays"):
        assert _post(api, section, **body).status_code == 400
    assert [s["log"] for s in _all(api).values()] == [[], []]


def test_a_name_that_is_not_text_is_refused(api):
    body = '{"item": "\\ud800", "width": "", "on_hand": 1}'
    assert api.post("/api/inventory/ribbon", data=body, content_type="application/json").status_code == 400


def test_an_unknown_section_is_not_found(api):
    assert api.post("/api/inventory/glue", json={"item": "x", "on_hand": 1}).status_code == 404


def test_stock_changes_are_not_in_the_activity_log(api):
    before = api.get("/api/activity?limit=200").get_json()["items"]
    _post(api, on_hand=7)
    _post(api, "inlays", on_hand=7)
    assert api.get("/api/activity?limit=200").get_json()["items"] == before


def test_jobs_say_nothing_about_ribbon_use(jm, api):
    jid = jm.job(1)["job"]["id"]
    assert api.patch(f"/api/jobs/{jid}", json={"material": "Paper", "label_size": "4 x 2", "operator": "Dana"}).status_code == 200
    job = api.get(f"/api/jobs/{jid}").get_json()["job"]
    assert job["ribbon"]["code"] == "AWXFH" and "ribbon_use" not in job
    assert not [k for k in api.get("/api/meta").get_json()["settings"] if k.startswith("ribbon_")]
    assert not {"needed", "after", "jobs"} & set(_row(api))


# ── the export ───────────────────────────────────────────────────────────────
def _export(api):
    r = api.get("/api/inventory/export")
    assert r.status_code == 200
    assert f'inventory-{date.today():%Y-%m-%d}.xlsx' in r.headers["Content-Disposition"]
    return load_workbook(io.BytesIO(r.data))


def test_export_has_a_stock_and_a_history_sheet_for_each_section(api):
    _inlay(api, "Dogbone")
    for n in range(35):                                                    # more than the page lists
        _post(api, on_hand=n + 1)
    _post(api, "inlays", on_hand=2, reorder_at=3)
    api.post("/api/inventory/ribbon", json={"item": "=1+1", "width": "\x01", "on_hand": 2})
    api.post("/api/inventory/inlays", json={"item": "=2+2", "on_hand": 1})
    wb = _export(api)
    assert wb.sheetnames == ["Ribbon", "Ribbon history", "Inlays", "Inlay history"]
    ribbon, history, inlays, inlay_history = wb.worksheets
    head = lambda s: [c.value for c in s[1]]
    assert head(ribbon) == ["Ribbon", "Width", "Color", "On hand", "Reorder at", "Status"]
    assert head(history) == ["Date", "Ribbon", "Width", "Change", "On hand", "Who", "Why"]
    assert head(inlays) == ["Inlay", "On hand", "Reorder at", "Status"]
    assert head(inlay_history) == ["Date", "Inlay", "Change", "On hand", "Who", "Why"]
    for sheet in wb.worksheets:
        assert sheet.freeze_panes == "A2" and all(c.font.bold for c in sheet[1])
        assert sheet.column_dimensions["A"].width >= 10
    find = lambda sheet, *key: next(r for r in sheet.iter_rows(min_row=2, values_only=True) if r[:len(key)] == key)
    assert find(ribbon, "AWXFH", '4.33"') == ("AWXFH", '4.33"', None, 35, 12, "OK")
    assert find(inlays, "Dogbone") == ("Dogbone", 2, 3, "Reorder")
    assert find(inlays, "=2+2") == ("=2+2", 1, None, None)
    assert history.max_row == 37 and history["D2"].value == 2 and history["F2"].value == "Dana"
    assert history["A2"].is_date and history["G2"].value == "counted" and inlay_history.max_row == 3
    typed = [c for s in wb.worksheets for r in s.iter_rows() for c in r if c.value in ("=1+1", "=2+2")]
    assert len(typed) == 4 and all(c.data_type == "s" for c in typed)      # text, never a formula


def test_export_of_an_empty_inventory(api):
    wb = _export(api)
    assert wb["Ribbon"].max_row == 12 and wb["Ribbon history"].max_row == 1 and wb["Inlay history"].max_row == 1


# ── restore ──────────────────────────────────────────────────────────────────
def _restore(jm, backup):
    RB = jm.restore()
    RB.app_is_running = lambda: False
    RB.apply_restore(os.path.join(jm.backups, backup["file"]), keep=False, allow_unverified=True)


def _backup(jm):
    backup = jm.app.make_backup()
    assert backup["success"], backup
    return backup


def _wipe(jm, drop=False):
    with jm.db.connect() as conn:
        for t in ("inventory_stock", "inventory_log"):
            conn.execute(f"DROP TABLE {t}" if drop else f"DELETE FROM {t}")
        conn.commit()


def _counts(jm):
    with jm.db.connect() as conn:
        return {(r["section"], r["item"]): (r["on_hand"], r["reorder_at"]) for r in conn.execute("SELECT * FROM inventory_stock")}


def _history(jm, section):
    with jm.db.connect() as conn:
        return [r[0] for r in conn.execute("SELECT on_hand FROM inventory_log WHERE section=? ORDER BY id", (section,))]


@pytest.mark.parametrize("section", ["ribbon", "inlays"])
def test_restore_keeps_the_count_here(jm, api, section):
    item = AWXFH["item"] if section == "ribbon" else DOG["item"]
    _post(api, section, on_hand=9)
    backup = _backup(jm)
    _post(api, section, add=-4)                                            # counted since
    api.post(f"/api/inventory/{section}", json={"item": "New", "on_hand": 3})
    _restore(jm, backup)
    assert _counts(jm) == {(section, item): (5, None), (section, "New"): (3, None)}
    assert _history(jm, section) == [9, 5, 3]


@pytest.mark.parametrize("here, other", [("ribbon", "inlays"), ("inlays", "ribbon")])
def test_restore_decides_each_section_by_itself(jm, api, here, other):
    _post(api, other, on_hand=9)
    _post(api, other, add=1)
    backup = _backup(jm)
    _wipe(jm)
    _post(api, here, on_hand=2)                                            # only this one was counted here since
    _restore(jm, backup)
    assert _history(jm, here) == [2] and _history(jm, other) == [9, 10]
    assert sorted(on for on, _ in _counts(jm).values()) == [2, 10]


@pytest.mark.parametrize("opened", [False, True])
def test_restore_brings_the_counts_back_where_there_are_none(jm, api, opened):
    _post(api, on_hand=9)
    _post(api, "inlays", on_hand=8)
    backup = _backup(jm)
    _wipe(jm, drop=True)
    if opened:                                                             # the page was opened: empty tables
        api.get("/api/inventory")
    _restore(jm, backup)
    assert sorted(on for on, _ in _counts(jm).values()) == [8, 9]


@pytest.mark.parametrize("counted_at_backup_time", [True, False])
def test_restore_with_only_reorder_points_here_brings_the_counts_back(jm, api, counted_at_backup_time):
    if counted_at_backup_time:
        _post(api, "inlays", on_hand=9, reorder_at=4)
    api.post("/api/inventory/inlays", json={"item": "Old", "reorder_at": 7})
    backup = _backup(jm)
    _wipe(jm)
    _post(api, "inlays", reorder_at=2)                                     # set here, nothing counted
    api.post("/api/inventory/inlays", json={"item": "Here", "reorder_at": 3})
    _restore(jm, backup)
    assert _counts(jm) == {("inlays", "Dogbone"): (9 if counted_at_backup_time else 0, 2), ("inlays", "Here"): (0, 3),
                           ("inlays", "Old"): (0, 7)}
    assert _history(jm, "inlays") == ([9] if counted_at_backup_time else [])


def test_restore_keeps_a_count_of_zero(jm, api):
    _post(api, "inlays", on_hand=9, reorder_at=4)
    backup = _backup(jm)
    _wipe(jm)
    _post(api, "inlays", on_hand=0)                                        # "we have none", never counted here before
    _restore(jm, backup)
    assert _counts(jm) == {("inlays", "Dogbone"): (0, None)} and _history(jm, "inlays") == [0]


def test_restore_keeps_the_backups_reorder_point_over_a_blank_one_here(jm, api):
    _post(api, "inlays", on_hand=9, reorder_at=4)
    backup = _backup(jm)
    _wipe(jm)
    _post(api, "inlays", reorder_at=2)
    _post(api, "inlays", reorder_at="")                                    # set and cleared again, nothing counted
    _restore(jm, backup)
    assert _counts(jm) == {("inlays", "Dogbone"): (9, 4)}


@pytest.mark.parametrize("counted", [(), ("ribbon",), ("inlays",)])
def test_the_preview_says_where_the_counts_come_from(jm, api, capsys, counted):
    backup = _backup(jm)
    for section in counted:
        _post(api, section, on_hand=1)
    RB = jm.restore()
    RB.print_plan(RB.plan_restore(os.path.join(jm.backups, backup["file"])))
    out = capsys.readouterr().out
    for section, label in (("ribbon", "Ribbon count    :"), ("inlays", "Inlay count     :")):
        line = next(l for l in out.splitlines() if label in l)
        assert ("the count here is kept" in line) == (section in counted), line
        assert ("comes from the backup" in line) != (section in counted), line

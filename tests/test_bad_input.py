"""Input of the wrong kind gets a plain message, never a server error."""
import os

import pytest

BODIES = [None, [], [1], "text", 5, True, {}]
VALUES = [5, True, [1], {"a": 1}, "abc", "", None, -1, 1e999]
FIELDS = """added addition answer approved_by asked_by base by complete corrected_upc customer data_sheet direction done drawing
due_date end epc_column finish folder from hid history_id hold hold_ok hours id ids important inlay inlay_type item item_code job_id
job_ticket jobs key kind label label_size last_used line lpr material mode name names new_name next_date note notes offline_confirm offline_start
on operator order overage_pct owner part_number path po_number printer priority proof_id qty qty_db quantity reason reference request rev
ribbon ribbon_color roll_number rolls serial serial_column serial_mode sheet size size_key source spec start start_serial status
template_id text ticket title to tracked_id undo upc value waiting_on who btw_template_dir default_overage_pct auto_archive_hours ask_above_labels confirm_quantity backup_dir
backup_interval_hours backup_keep created_by parent printers encoders
as asks hidden height width description date proof_files_look replaces page2 confirm_same_order""".split()
SKIP = {"/static/<path:filename>"}


@pytest.fixture
def app(jm, monkeypatch):
    """The app with everything that would open a window, a dialog or start real work switched off."""
    monkeypatch.setattr(jm.app.subprocess, "Popen", lambda *a, **k: None)
    monkeypatch.setattr(jm.app, "READY_NEW_JOBS", False)
    monkeypatch.chdir(jm.root)               # a folder setting of "abc" must not land in the repo
    jm.job(1)
    return jm.app.app


def _routes(app, *methods):
    for r in app.url_map.iter_rules():
        if str(r) in SKIP:
            continue
        url = str(r)
        for a in r.arguments:
            url = url.replace(f"<int:{a}>", "1").replace(f"<path:{a}>", "x").replace(f"<{a}>", "x")
        for m in sorted(r.methods & set(methods)):
            yield m, url


def _server_errors(app, calls):
    c, bad = app.test_client(), {}
    for m, url, kw, what in calls:
        r = c.open(url, method=m, **kw)
        if r.status_code >= 500 and r.status_code not in (502, 503):
            bad.setdefault(f"{m} {url}", []).append(f"{what}: {(r.get_json(silent=True) or {}).get('error')}")
    return bad


def test_a_body_that_is_not_an_object(app):
    assert _server_errors(app, ((m, u, {"json": b}, repr(b)) for m, u in _routes(app, "POST", "PUT", "PATCH", "DELETE") for b in BODIES)) == {}


@pytest.mark.parametrize("value", VALUES, ids=repr)
def test_fields_of_the_wrong_kind(app, value):
    assert _server_errors(app, ((m, u, {"json": {f: value for f in FIELDS}}, "all") for m, u in _routes(app, "POST", "PUT", "PATCH"))) == {}


def test_query_values_that_are_not_numbers(app):
    names = "limit page per size start end qty upc customer ticket q folder sort dir state kind view name job_id quantity lpr overage_pct scope renewal first part proof_id".split()
    assert _server_errors(app, ((m, u, {"query_string": {n: v for n in names}}, v) for m, u in _routes(app, "GET") for v in ("abc", "-1", "1e999", ""))) == {}


@pytest.mark.parametrize("key", ["backup_interval_hours", "backup_keep", "auto_archive_hours", "ask_above_labels", "default_overage_pct"])
def test_a_bad_number_already_saved_does_not_break_the_app(jm, key):
    with jm.db.connect() as conn:
        conn.execute("INSERT OR REPLACE INTO app_settings (key, value) VALUES (?, 'abc')", (key,))
        conn.commit()
    c = jm.app.app.test_client()
    for url in ("/api/meta", "/api/stamp", "/api/jobs"):
        assert c.get(url).status_code == 200, url
    assert c.post("/api/settings", json={key: 7}).status_code == 200


def test_settings_refuse_a_bad_number_and_keep_the_old_one(jm):
    c = jm.app.app.test_client()
    assert c.post("/api/settings", json={"backup_keep": 30}).status_code == 200
    for bad in ("abc", -1, True):
        r = c.post("/api/settings", json={"backup_keep": bad, "printers": "New one"})
        assert r.status_code == 400 and "Backups to keep" in r.get_json()["error"]
    assert c.get("/api/meta").get_json()["settings"]["backup_keep"] == 30


def test_a_bad_overage_in_tools_takes_no_serials(jm):
    c = jm.app.app.test_client()
    before = jm.SS.next_start(jm.upc(9))
    r = c.post("/api/tools/database", json={"upc": jm.upc(9), "quantity": 10, "overage_pct": "abc", "operator": "Sam", "note": "x"})
    assert r.status_code == 400 and "Overage" in r.get_json()["error"] and jm.SS.next_start(jm.upc(9)) == before


@pytest.mark.parametrize("as_sent", [int, str])
def test_tools_database_finds_a_job_by_number_or_text(jm, as_sent):
    jid = jm.job(1)["job"]["id"]
    r = jm.app.app.test_client().post("/api/tools/database", json={"mode": "job", "job_id": as_sent(jid)})
    assert r.status_code == 200 and r.data[:2] == b"PK"


# One wrong value at a time, on top of a body that would otherwise work: the tests above send every
# field wrong at once, so the first refusal hides what the fields after it would do.
HUGE = 2 ** 70
ODD = [5, True, [1], {"a": 1}, "abc", "  ", -1, 1e999, HUGE, 1.5, "1e999", [None]]


def _new_job(jm, n, **over):
    return {"customer": "Acme", "title": f"Item {n}", "job_ticket": f"T{n}", "upc": jm.upc(n),
            "quantity": 100, "lpr": 50, "overage_pct": 2, **over}


def _job_count(jm):
    with jm.db.connect() as conn:
        return conn.execute("SELECT COUNT(*) FROM jobs").fetchone()[0]


@pytest.mark.parametrize("field, value", [("template_id", "abc"), ("template_id", [1]), ("template_id", {"a": 1}),
                                          ("template_id", HUGE), ("proof_id", HUGE), ("quantity", HUGE),
                                          ("lpr", HUGE), ("qty_db", HUGE)], ids=repr)
def test_a_new_job_with_a_bad_number_is_refused_before_anything_is_taken(jm, field, value):
    """These used to fail after the job number, the folder and the serials were already taken."""
    before, jobs, folders = jm.SS.next_start(jm.upc(7)), _job_count(jm), os.listdir(jm.customers)
    res, code = jm.app.create_job(_new_job(jm, 7, **{field: value}))
    assert code == 400, res
    assert jm.SS.next_start(jm.upc(7)) == before and _job_count(jm) == jobs and os.listdir(jm.customers) == folders


def test_a_new_job_without_a_template_still_works(jm):
    for n, none in enumerate((None, "", 0, False), start=20):
        res, code = jm.app.create_job(_new_job(jm, n, template_id=none))
        assert code == 201 and not res["job"]["template_path"], res


@pytest.mark.parametrize("field", ["title", "customer", "job_ticket", "due_date", "notes", "inlay_type", "part_number",
                                   "po_number", "label_size", "ribbon"])
def test_editing_a_job_with_a_value_that_is_not_text(jm, field):
    jid = jm.job(1)["job"]["id"]
    c = jm.app.app.test_client()
    for value in ODD:
        before = c.get(f"/api/jobs/{jid}").get_json()["job"][field]
        r = c.patch(f"/api/jobs/{jid}", json={field: value})
        assert r.status_code in (200, 400), (value, r.get_json())
        if isinstance(value, (list, dict, bool)):
            assert r.status_code == 400 and "must be text" in r.get_json()["error"], (value, r.get_json())
            assert c.get(f"/api/jobs/{jid}").get_json()["job"][field] == before      # nothing was wiped


def test_a_ticket_sent_as_a_number_is_saved_and_still_checked_for_doubles(jm):
    a, b = jm.job(1, ticket="40121")["job"]["id"], jm.job(2, ticket="40122")["job"]["id"]
    c = jm.app.app.test_client()
    r = c.patch(f"/api/jobs/{b}", json={"job_ticket": 40121})
    assert r.status_code == 409 and "already belongs" in r.get_json()["error"]
    assert c.patch(f"/api/jobs/{b}", json={"job_ticket": 40123}).get_json()["job"]["job_ticket"] == "40123"
    assert c.get(f"/api/jobs/{a}").get_json()["job"]["job_ticket"] == "40121"


def test_the_priority_list_with_ids_that_are_not_ids(jm):
    a, b = jm.job(1)["job"]["id"], jm.job(2)["job"]["id"]
    c = jm.app.app.test_client()
    for jid in (a, str(b)):                                 # a number, or digits as text, both work
        assert c.post("/api/priority", json={"action": "add", "job_id": jid}).status_code == 200
    order = lambda: [j["id"] for j in c.get("/api/priority").get_json()["jobs"]]
    assert order() == [a, b]
    for value in ODD:
        for body in ({"action": "add", "job_id": value}, {"action": "remove", "job_id": value},
                     {"action": "order", "ids": value}, {"action": "order", "ids": [value, a]},
                     {"action": "order", "ids": [b, a], "moved_id": value}):
            r = c.post("/api/priority", json=body)
            assert r.status_code in (200, 400, 404), (body, r.get_json())
        assert sorted(order()) == [a, b]                    # nothing fell off the list
    assert c.post("/api/priority", json={"action": "order", "ids": [str(b), a], "moved_id": str(b)}).status_code == 200
    assert order() == [b, a]


def test_other_ids_and_columns_that_are_not_numbers(jm):
    jid = jm.job(1)["job"]["id"]
    c = jm.app.app.test_client()
    for value in ODD:
        r = c.post("/api/tools/database", json={"mode": "job", "job_id": value})
        assert r.status_code in (200, 400), (value, r.get_json())
        assert c.post("/api/help/tips/1/restore", json={"history_id": value, "name": "Sam"}).status_code < 500, value
        assert c.post("/api/rewind/lookup", json={"raw": "x", "job_id": value}).status_code < 500, value
        for col in ("epc_column", "serial_column"):
            body = {"files": ["x.xlsx"], "lpr": 50, "epc_column": 0, "serial_column": 1, col: value}
            assert c.post(f"/api/jobs/{jid}/rolls/from-data", json=body).status_code < 500, (col, value)


def test_batch_add_with_a_number_where_text_belongs(jm):
    """One odd row used to stop the whole batch with a server error, hiding the rows already created."""
    rows = [_new_job(jm, 31), _new_job(jm, 32, customer=5), _new_job(jm, 33, label_size=4, part_number=7),
            _new_job(jm, 34, upc=[1]), _new_job(jm, 35)]
    r = jm.app.app.test_client().post("/api/jobs/batch", json={"jobs": rows})
    assert r.status_code == 200, r.get_json()
    assert [x["ok"] for x in r.get_json()["results"]] == [True, True, True, False, True]

"""Input of the wrong kind gets a plain message, never a server error."""
import pytest

BODIES = [None, [], [1], "text", 5, True, {}]
VALUES = [5, True, [1], {"a": 1}, "abc", "", None, -1, 1e999]
FIELDS = """added addition answer approved_by asked_by base by complete corrected_upc customer data_sheet direction done drawing
due_date end epc_column finish folder from hid history_id hold hold_ok hours id ids important inlay inlay_type item item_code job_id
job_ticket jobs key kind label label_size last_used line lpr material mode name names new_name next_date note notes offline_confirm offline_start
on operator order overage_pct owner part_number path po_number printer priority proof_id qty qty_db quantity reason reference request rev
ribbon ribbon_color roll_number rolls serial serial_column serial_mode sheet size size_key source spec start start_serial status
template_id text ticket title to tracked_id undo upc value waiting_on who btw_template_dir default_overage_pct auto_archive_hours backup_dir
backup_interval_hours backup_keep created_by parent rewind_base_url printers encoders replace template_pictures_dir template_pictures_make
as hidden height width description date proof_files_look replaces sign page2""".split()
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


@pytest.mark.parametrize("key", ["backup_interval_hours", "backup_keep", "auto_archive_hours", "default_overage_pct"])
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

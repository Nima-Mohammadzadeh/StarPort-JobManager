"""Who changed a shared setting, what it was before, and Put back (jobmanager/setting_changes.py)."""
import sqlite3

import pytest


@pytest.fixture
def cl(jm):
    return jm.app.app.test_client()


def save(cl, who="Sam", **body):
    r = cl.post("/api/settings", json=body, headers={"X-Operator": who} if who else {})
    assert r.status_code == 200, r.get_json()


def items(cl):
    r = cl.get("/api/settings/changes")
    assert r.status_code == 200, r.get_json()
    return r.get_json()["items"]


def put_back(cl, c, who="Dana", **body):
    return cl.post(f"/api/settings/changes/{c['id']}/put-back", json={"latest": c["latest"], **body}, headers={"X-Operator": who})


def test_a_change_keeps_old_value_new_value_name_and_time(cl):
    save(cl, default_overage_pct=5)
    c, = items(cl)
    assert (c["label"], c["old"], c["new"], c["actor"], c["put_back"], c["undo"]) == ("Default overage %", "0", "5", "Sam", True, False)
    assert c["ts"][:2] == "20"


def test_every_setting_the_app_saves_is_covered_and_has_a_name(jm, cl):
    before = jm.app.get_settings()
    new = {k: not v if isinstance(v, bool) else v + 1 if isinstance(v, int) else "7" for k, v in before.items()}
    new["backup_dir"] = jm.backups + "2"
    new["shift_starts"] = "06:00 / 18:00"
    new.update({k: [{"from": "2027-01-01", "to": "2027-01-01", "kind": "closed", "shift": "both", "name": "New Year"}]
                for k, v in before.items() if isinstance(v, list)})        # closed days (#173)
    save(cl, **new)
    seen = {c["key"]: c for c in items(cl)}
    from jobmanager import setting_changes as LOG
    assert set(seen) == set(before) <= set(LOG.LABELS), "a new setting needs a name in setting_changes.LABELS"
    for k, c in seen.items():
        assert (c["old"], c["new"]) == (before[k], jm.app.get_settings()[k]), k
        assert put_back(cl, c).status_code == 200, k
    assert jm.app.get_settings() == before


def test_saving_the_same_values_adds_no_line(jm, cl):
    s = jm.app.get_settings()
    save(cl, **s)
    assert items(cl) == []


def test_a_refused_save_changes_nothing_and_adds_no_line(jm, cl):
    before = jm.app.get_settings()
    assert cl.post("/api/settings", json={"printers": "X", "default_overage_pct": 500}).status_code == 400
    assert items(cl) == [] and jm.app.get_settings() == before


def test_put_back_is_listed_and_can_be_undone_too(jm, cl):
    save(cl, auto_archive_hours=72)
    assert put_back(cl, items(cl)[0]).status_code == 200
    assert jm.app.get_settings()["auto_archive_hours"] == 32
    undo, first = items(cl)
    assert (undo["old"], undo["new"], undo["actor"], undo["undo"]) == (72, 32, "Dana", True)
    assert not first["put_back"], "it already has that value"
    assert put_back(cl, first).status_code == 409
    assert put_back(cl, undo).status_code == 200
    assert jm.app.get_settings()["auto_archive_hours"] == 72


def test_an_older_value_can_be_put_back(jm, cl):
    save(cl, default_overage_pct=2); save(cl, default_overage_pct=5)
    assert put_back(cl, items(cl)[1]).status_code == 200
    assert jm.app.get_settings()["default_overage_pct"] == "0"


def test_an_older_list_of_names_is_not_put_back_over_newer_names(jm, cl):
    save(cl, encoders="Sam\nAnn"); save(cl, encoders="Sam\nAnn\nLee")
    newest, older = items(cl)
    assert newest["put_back"] and not older["put_back"]
    assert put_back(cl, older).status_code == 409
    assert jm.app.get_settings()["encoders"] == "Sam\nAnn\nLee"
    assert put_back(cl, newest).status_code == 200
    assert jm.app.get_settings()["encoders"] == "Sam\nAnn"


def test_a_list_out_of_date_on_screen_undoes_nothing(jm, cl):
    save(cl, default_overage_pct=2)
    on_screen = items(cl)[0]
    save(cl, default_overage_pct=5)
    r = put_back(cl, on_screen)
    assert r.status_code == 409 and "changed again" in r.get_json()["error"]
    assert jm.app.get_settings()["default_overage_pct"] == "5"


def test_odd_put_back_requests_get_a_plain_answer(cl):
    save(cl, default_overage_pct=2)
    c = items(cl)[0]
    for latest in (None, "x", True, [], {}):
        assert put_back(cl, c, latest=latest).status_code == 400
    assert put_back(cl, {"id": 999, "latest": 1}).status_code == 404
    assert put_back(cl, {"id": 10 ** 30, "latest": 1}).status_code == 400
    assert cl.get("/api/settings/changes?limit=abc").status_code == 200


def test_no_name_is_kept_as_no_name(cl):
    save(cl, who=None, default_overage_pct=2)
    assert items(cl)[0]["actor"] is None


def test_the_limit_says_when_there_is_more(cl):
    for n in (1, 2, 3):
        save(cl, default_overage_pct=n)
    d = cl.get("/api/settings/changes?limit=2").get_json()
    assert [c["new"] for c in d["items"]] == ["3", "2"] and d["more"]
    assert not cl.get("/api/settings/changes?limit=3").get_json()["more"]


def test_a_password_is_never_stored_or_shown(jm):
    from jobmanager import setting_changes as LOG
    with jm.db.connect() as conn:
        keys = {"admin_password", "mail_token", "scanner_pin", "api_key"}
        LOG.record(conn, {k: "hunter2" for k in keys}, {k: "hunter3" for k in keys}, keys, "Sam", "2026-01-01 00:00:00")
        conn.commit()
        assert "hunter" not in str([tuple(r) for r in conn.execute("SELECT * FROM setting_changes")])
        shown = LOG.lines(conn, {k: "hunter3" for k in keys}, 10)
        assert len(shown) == 4 and all(c["hidden"] and not c["put_back"] for c in shown) and "hunter" not in str(shown)
        with pytest.raises(LOG.PutBackError):
            LOG.to_put_back(conn, {k: "hunter3" for k in keys}, shown[0]["id"], shown[0]["latest"])


def test_an_existing_database_gets_the_table_at_the_next_start(jm, cl):
    c = sqlite3.connect(jm.config.DB_PATH)
    v = c.execute("PRAGMA user_version").fetchone()[0]
    c.execute("DROP TABLE setting_changes"); c.commit(); c.close()
    jm.app.init_db()
    save(cl, default_overage_pct=2)
    jm.app.init_db()
    assert len(items(cl)) == 1
    c = sqlite3.connect(jm.config.DB_PATH)
    assert c.execute("PRAGMA user_version").fetchone()[0] == v
    c.close()

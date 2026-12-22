"""Ribbon is saved with the job, and Part # and Ribbon are offered again on later jobs."""


def _make(jm, **extra):
    res, code = jm.app.create_job({"customer": "Tops", "title": "Hang tag", "job_ticket": extra.pop("ticket", "R1"),
                                   "job_type": "special", "created_by": "Priya", **extra})
    assert code == 201, res
    return res["job"]["id"]


def _job(jm, jid):
    r = jm.app.app.test_client().get(f"/api/jobs/{jid}").get_json()
    return r.get("job", r)


def test_ribbon_is_saved_with_the_job(jm):
    jid = _make(jm, ribbon=" AXR7+ ", part_number="106-STK051E")
    assert _job(jm, jid)["ribbon_text"] == "AXR7+"


def test_ribbon_can_be_edited(jm):
    jid = _make(jm)
    r = jm.app.app.test_client().patch(f"/api/jobs/{jid}", json={"ribbon": "Resin", "operator": "Priya"})
    assert r.status_code == 200 and _job(jm, jid)["ribbon_text"] == "Resin"


def test_used_values_are_offered_again(jm):
    _make(jm, ribbon="Resin", part_number="106-STK006E")
    _make(jm, ticket="R2", ribbon="resin", part_number="205-ABC")
    m = jm.app.app.test_client().get("/api/meta").get_json()
    assert m["ribbons"][:4] == ["AWR1", "AWXFH", "AXR1", "AXR7+"] and m["ribbons"].count("Resin") == 1   # built-ins first, then what was typed, once
    assert "205-ABC" in m["parts"] and m["parts"].count("106-STK006E") == 1


def test_older_database_gains_the_column(jm):
    import sqlite3
    c = sqlite3.connect(jm.app.DB_PATH)
    c.executescript("ALTER TABLE jobs DROP COLUMN ribbon; PRAGMA user_version=1"); c.close()
    with jm.app.DB.connect() as conn:
        jm.migrations.run(conn, None, log=lambda *a: None); conn.commit()
        assert "ribbon" in [r[1] for r in conn.execute("PRAGMA table_info(jobs)")]
        assert jm.migrations.version(conn) == jm.migrations.LATEST >= 4


def test_stock_list_is_served_and_leads_the_part_list(jm):
    m = jm.app.app.test_client().get("/api/meta").get_json()
    by_part = {s["part"]: s for s in m["stock"]}
    assert len(m["stock"]) == 23
    assert by_part["106-STK006E"] == {"part": "106-STK006E", "size": "1.764 x 0.7188", "inlay": "EOS-241-M730"}
    assert by_part["106-STK046E"]["size"] == "3.82 x 1.065"            # trimmed, and "X" written the usual way
    assert set(by_part) <= set(m["parts"])


def test_a_database_already_at_version_2_gets_the_stock_list_and_material(jm):
    """Live databases that took the ribbon column (version 2) must still get the later steps."""
    import sqlite3
    c = sqlite3.connect(jm.app.DB_PATH)
    c.executescript("DROP TABLE stock_parts; ALTER TABLE jobs DROP COLUMN material; ALTER TABLE jobs DROP COLUMN ribbon_color; "
                    "PRAGMA user_version=2"); c.close()
    with jm.app.DB.connect() as conn:
        jm.migrations.run(conn, None, log=lambda *a: None); conn.commit()
        cols = [r[1] for r in conn.execute("PRAGMA table_info(jobs)")]
        assert {"ribbon", "material", "ribbon_color"} <= set(cols)
        assert conn.execute("SELECT COUNT(*) FROM stock_parts").fetchone()[0] == 23
        assert jm.migrations.version(conn) == jm.migrations.LATEST >= 4


def test_a_typed_ribbon_replaces_the_automatic_one(jm):
    jid = _make(jm, ribbon="AXR7+", material="Paper", label_size="2 x 1")
    j = _job(jm, jid)
    assert j["ribbon"]["code"] == "AXR7+" and j["ribbon"]["width"] == '2.56"'
    jid2 = _make(jm, ticket="R9", material="Paper", label_size="2 x 1")
    assert _job(jm, jid2)["ribbon"]["code"] == "AWXFH"


def _checklist(jm, jid):
    import glob, os
    path = glob.glob(os.path.join(_job(jm, jid)["folder_path"], "Encoding Checklist*.html"))[0]
    with open(path, encoding="utf-8") as fh:
        return fh.read()


def test_checklist_prints_the_ribbon(jm):
    html = _checklist(jm, _make(jm, ribbon="AXR7+"))
    assert '<span class="wl">Ribbon</span><div class="wl-val">AXR7+</div>' in html


def test_checklist_leaves_a_line_to_write_on_without_a_ribbon(jm):
    html = _checklist(jm, _make(jm))
    assert '<span class="wl">Ribbon</span><div class="wl-rule"></div>' in html

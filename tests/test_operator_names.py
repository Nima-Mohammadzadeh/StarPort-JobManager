"""Operator names: one list (Settings > Operators); names are picked from it, never typed."""


def client(jm, name=None):
    c = jm.app.app.test_client()
    if name is not None:
        c.environ_base["HTTP_X_OPERATOR"] = name
    return c


def use_list(jm, names="Brett\nNima\nLan\nCash\nRam\nSowmya"):
    r = client(jm).post("/api/settings", json={"encoders": names})
    assert r.status_code == 200


def test_new_install_starts_with_brett_s_six_names(jm):
    conn = jm.app.get_db()
    conn.execute("DELETE FROM app_settings WHERE key='encoders'"); conn.commit(); conn.close()
    assert jm.app.operator_names() == ["Brett", "Nima", "Lan", "Cash", "Ram", "Sowmya"]
    cfg = client(jm).get("/api/floor/config").get_json()
    assert cfg["encoders"] == ["Brett", "Nima", "Lan", "Cash", "Ram", "Sowmya"]


def test_saved_list_wins_and_empty_list_turns_it_off(jm):
    use_list(jm, "Sam\nAnn")
    assert jm.app.operator_names() == ["Sam", "Ann"]
    use_list(jm, "")
    assert jm.app.operator_names() == []
    assert jm.app.canon_operator("anyone at all") == ("anyone at all", True)


def test_names_are_spelled_as_on_the_list(jm):
    use_list(jm)
    c = jm.app.canon_operator
    assert c("brett") == ("Brett", True)
    assert c("  SOWMYA ") == ("Sowmya", True)
    assert c("Bret") == ("Bret", False)
    assert c("") == (None, True)


def test_unknown_name_is_refused_and_known_name_is_recorded_with_list_spelling(jm):
    use_list(jm)
    res = jm.job(1)
    jid = res["job"]["id"] if "job" in res else res["id"]
    r = client(jm).patch(f"/api/jobs/{jid}", json={"status": "On Hold", "operator": "bret"})
    assert r.status_code == 400 and "operator list" in r.get_json()["error"]
    r = client(jm).patch(f"/api/jobs/{jid}", json={"status": "On Hold", "operator": "nima"})
    assert r.status_code == 200, r.get_json()
    conn = jm.app.get_db()
    actors = [row[0] for row in conn.execute("SELECT actor FROM activity WHERE job_id=?", (jid,))]
    conn.close()
    assert "Nima" in actors and "nima" not in actors and "bret" not in actors


def test_browser_name_not_on_the_list_is_not_recorded(jm):
    use_list(jm)
    with jm.app.app.test_request_context(headers={"X-Operator": "lan"}):
        assert jm.app.actor() == "Lan"
    with jm.app.app.test_request_context(headers={"X-Operator": "Old Spelling"}):
        assert jm.app.actor() is None


def test_page_has_operator_settings_and_pick_lists(jm):
    html = client(jm).get("/").get_data(as_text=True)
    assert 'data-sec="operators"' in html and "Operator names" in html
    assert "function syncNameFields" in html and "Pick your name..." in html


def test_old_saved_list_is_set_aside_once_and_replaced_by_the_six(jm):
    conn = jm.app.get_db()
    conn.execute("DELETE FROM app_settings WHERE key='operators_seeded'")
    conn.execute("INSERT OR REPLACE INTO app_settings (key, value) VALUES ('encoders', 'Sam\nold name')")
    conn.commit()
    jm.app.seed_operator_list(conn)
    rows = dict(conn.execute("SELECT key, value FROM app_settings").fetchall())
    assert rows["encoders"] == "Brett\nNima\nLan\nCash\nRam\nSowmya"
    assert rows["encoders_before_list"] == "Sam\nold name"
    # runs once: a list edited afterwards is kept
    conn.execute("UPDATE app_settings SET value='Brett\nNima' WHERE key='encoders'"); conn.commit()
    jm.app.seed_operator_list(conn)
    assert conn.execute("SELECT value FROM app_settings WHERE key='encoders'").fetchone()[0] == "Brett\nNima"
    conn.close()


def test_refusal_carries_the_current_list_so_open_pages_recover(jm):
    use_list(jm)
    res = jm.job(2)
    jid = res["job"]["id"] if "job" in res else res["id"]
    d = client(jm).patch(f"/api/jobs/{jid}", json={"status": "On Hold", "operator": "Sam"}).get_json()
    assert d["problem"] == "name_not_on_list"
    assert d["names"] == ["Brett", "Nima", "Lan", "Cash", "Ram", "Sowmya"]


def test_pages_have_the_recovery_code(jm):
    c = client(jm)
    assert "function namesOutOfDate" in c.get("/").get_data(as_text=True)
    floor = c.get("/floor").get_data(as_text=True)
    assert "function namesOutOfDate" in floor and "function checkOperator" in floor

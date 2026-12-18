"""Tools > Suggestions box and the suggestions hub."""


def test_suggestions_box_and_hub_are_on_the_tools_page(jm):
    html = jm.app.app.test_client().get("/").get_data(as_text=True)
    tools = html[html.index('id="v-tools"'):html.index("</section>", html.index('id="v-tools"'))]
    assert 'id="suggest-tool"' in tools and 'id="sg-text"' in tools and "openSuggestHub()" in tools
    assert 'id="ov-suggest"' in html
    # on narrow screens Tools shows one tool at a time: the box has its own entry in the left menu
    assert 'data-tool="suggest" onclick="setToolsSection(\'suggest\')"' in tools
    assert 'id="suggest-tool" data-tool="suggest"' in tools


def test_suggestion_is_recorded_with_or_without_a_name(jm):
    cl = jm.app.app.test_client()
    assert cl.get("/api/suggestions").get_json()["open"] == []
    r = cl.post("/api/suggestions", json={"text": "  Bigger print button  ", "name": "  Brett "})
    assert r.status_code == 200 and r.get_json()["open_count"] == 1
    r = cl.post("/api/suggestions", json={"text": "Line one\r\nLine two"})
    assert r.get_json()["open_count"] == 2
    d = cl.get("/api/suggestions").get_json()
    assert [(s["text"], s["name"]) for s in d["open"]] == [("Line one\nLine two", None), ("Bigger print button", "Brett")]
    assert d["cleared"] == []


def test_empty_or_too_long_suggestions_are_refused(jm):
    cl = jm.app.app.test_client()
    assert cl.post("/api/suggestions", json={"text": "   "}).status_code == 400
    assert cl.post("/api/suggestions", json={"text": "x" * 2001}).status_code == 400
    assert cl.get("/api/suggestions").get_json()["open"] == []


def test_clear_moves_to_cleared_and_can_be_put_back(jm):
    cl = jm.app.app.test_client()
    ids = [cl.post("/api/suggestions", json={"text": f"idea {i}"}).get_json()["id"] for i in range(3)]
    assert cl.post("/api/suggestions/clear", json={}).status_code == 400
    d = cl.post("/api/suggestions/clear", json={"ids": [ids[0]]}, headers={"X-Operator": "Nima"}).get_json()
    assert d["changed"] == 1 and len(d["open"]) == 2
    assert d["cleared"][0]["id"] == ids[0] and d["cleared"][0]["cleared_by"] == "Nima"
    d = cl.post("/api/suggestions/clear", json={"all": True}).get_json()
    assert d["changed"] == 2 and d["open"] == [] and len(d["cleared"]) == 3
    d = cl.post("/api/suggestions/clear", json={"ids": [ids[1]], "restore": True}).get_json()
    assert [s["id"] for s in d["open"]] == [ids[1]] and d["open"][0]["cleared_at"] is None


def test_cleared_suggestions_are_removed_after_the_keep_period(jm):
    cl = jm.app.app.test_client()
    sid = cl.post("/api/suggestions", json={"text": "old"}).get_json()["id"]
    keep = cl.post("/api/suggestions", json={"text": "still open"}).get_json()["id"]
    cl.post("/api/suggestions/clear", json={"ids": [sid]})
    with jm.db.connect() as conn:
        conn.execute("UPDATE suggestions SET cleared_at='2000-01-01 00:00:00' WHERE id=?", (sid,))
        conn.commit()
    d = cl.get("/api/suggestions").get_json()
    assert d["cleared"] == [] and [s["id"] for s in d["open"]] == [keep]


def _names(jm, names):
    with jm.db.connect() as conn:
        conn.execute("INSERT OR REPLACE INTO app_settings (key, value) VALUES ('encoders', ?)", ("\n".join(names),))
        conn.commit()


def test_complete_records_who_and_when_and_moves_to_completed(jm):
    cl = jm.app.app.test_client()
    _names(jm, ["Brett", "Nima", "Lan"])
    sid = cl.post("/api/suggestions", json={"text": "Bigger print button"}).get_json()["id"]
    other = cl.post("/api/suggestions", json={"text": "still open"}).get_json()["id"]
    assert cl.post(f"/api/suggestions/{sid}/complete", json={"on": "2026-12-10"}).status_code == 400   # no name
    r = cl.post(f"/api/suggestions/{sid}/complete", json={"by": "Sam", "on": "2026-12-10"})
    assert r.status_code == 400 and r.get_json()["names"] == ["Brett", "Nima", "Lan"]          # not on the list
    assert cl.post(f"/api/suggestions/{sid}/complete", json={"by": "Nima", "on": "2999-01-01"}).status_code == 400
    assert cl.post(f"/api/suggestions/{sid}/complete", json={"by": "Nima", "on": "12/10/2026"}).status_code == 400
    d = cl.post(f"/api/suggestions/{sid}/complete", json={"by": "nima", "on": "2026-12-10"}).get_json()
    assert [s["id"] for s in d["open"]] == [other]
    done = d["completed"][0]
    assert (done["id"], done["completed_by"], done["completed_on"]) == (sid, "Nima", "2026-12-10")
    # done once: a second complete is refused; Clear all leaves completed ones alone
    assert cl.post(f"/api/suggestions/{sid}/complete", json={"by": "Lan"}).status_code == 409
    d = cl.post("/api/suggestions/clear", json={"all": True}).get_json()
    assert d["changed"] == 1 and [s["id"] for s in d["completed"]] == [sid]
    # reopen puts it back in the open list
    d = cl.post(f"/api/suggestions/{sid}/complete", json={"reopen": True}).get_json()
    assert [s["id"] for s in d["open"]] == [sid] and d["completed"] == []


def test_complete_defaults_to_today_and_takes_any_name_without_a_list(jm):
    from datetime import date
    cl = jm.app.app.test_client()
    _names(jm, [])
    sid = cl.post("/api/suggestions", json={"text": "x"}).get_json()["id"]
    d = cl.post(f"/api/suggestions/{sid}/complete", json={"by": "Sam"}).get_json()
    assert d["completed"][0]["completed_on"] == date.today().isoformat()
    assert cl.post("/api/suggestions/9999/complete", json={"by": "Sam"}).status_code == 404

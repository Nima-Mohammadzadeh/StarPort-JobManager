"""Settings > Suggestions box and the suggestions hub (jobmanager/suggestions.py)."""
import os
from datetime import date

import pytest


@pytest.fixture
def api(jm):
    return jm.app.app.test_client()


def _send(api, text, name=""):
    r = api.post("/api/suggestions", json={"text": text, "name": name})
    assert r.status_code == 200, r.get_json()
    return r.get_json()["result"]


def _ids(api, tab):
    return [s["id"] for s in api.get("/api/suggestions").get_json()[tab]]


def test_recorded_with_or_without_a_name(api):
    _send(api, "  Bigger print button  ", "  Brett ")
    _send(api, "Line one\r\nLine two")
    rows = api.get("/api/suggestions").get_json()["open"]
    assert [(s["text"], s["name"]) for s in rows] == [("Line one\nLine two", None), ("Bigger print button", "Brett")]


@pytest.mark.parametrize("text", ["   ", None, ["x"], "x" * 2001])
def test_blank_or_too_long_is_refused(api, text):
    assert api.post("/api/suggestions", json={"text": text}).status_code == 400
    assert _ids(api, "open") == []


def test_clear_and_put_back(api):
    a, b = _send(api, "a"), _send(api, "b")
    d = api.post("/api/suggestions/clear", json={"ids": [a]}, headers={"X-Operator": "Nima"}).get_json()
    assert d["result"] == 1 and d["cleared"][0]["cleared_by"] == "Nima" and _ids(api, "open") == [b]
    api.post("/api/suggestions/clear", json={"ids": [a], "restore": True})
    assert _ids(api, "open") == [b, a] and _ids(api, "cleared") == []


@pytest.mark.parametrize("ids", [None, [], "1", ["1"], [True], [10 ** 30]])
def test_clear_needs_real_ids(api, ids):
    sid = _send(api, "a")
    assert api.post("/api/suggestions/clear", json={"ids": ids}).status_code == 400
    assert _ids(api, "open") == [sid]


def test_cleared_ones_are_removed_after_30_days(jm, api):
    old, keep = _send(api, "old"), _send(api, "still open")
    api.post("/api/suggestions/clear", json={"ids": [old]})
    with jm.db.connect() as conn:
        conn.execute("UPDATE suggestions SET cleared_at='2000-01-01 00:00:00' WHERE id=?", (old,)); conn.commit()
    assert _ids(api, "cleared") == [] and _ids(api, "open") == [keep]


def test_complete_saves_who_and_when(api):
    api.post("/api/settings", json={"encoders": "Brett\nNima"})
    sid = _send(api, "Bigger print button")
    done = lambda **b: api.post(f"/api/suggestions/{sid}/complete", json=b)
    for bad in ({"on": "2026-01-10"}, {"by": "Sam"}, {"by": "Nima", "on": "2999-01-01"}, {"by": "Nima", "on": "01/10/2026"}):
        assert done(**bad).status_code == 400
    row = done(by="nima", on="2026-01-10").get_json()["completed"][0]
    assert (row["id"], row["completed_by"], row["completed_on"]) == (sid, "Nima", "2026-01-10")
    assert done(by="Brett").status_code == 409                                   # already done on another PC
    assert api.post("/api/suggestions/clear", json={"ids": [sid]}).get_json()["result"] == 0
    assert api.post(f"/api/suggestions/{sid}/reopen", json={}).status_code == 200 and _ids(api, "open") == [sid]
    assert api.post(f"/api/suggestions/{sid}/reopen", json={}).status_code == 409


def test_complete_takes_any_name_and_today_without_a_name_list(api):
    sid = _send(api, "x")
    row = api.post(f"/api/suggestions/{sid}/complete", json={"by": "Sam"}).get_json()["completed"][0]
    assert (row["completed_by"], row["completed_on"]) == ("Sam", date.today().isoformat())


@pytest.mark.parametrize("made_before_the_box", [False, True])
def test_restore_keeps_suggestions(jm, api, made_before_the_box):
    rb = jm.restore()
    rb.app_is_running = lambda: False
    if not made_before_the_box:
        _send(api, "first")
    backup = jm.app.make_backup()
    assert backup["success"], backup
    _send(api, "second")
    want = _ids(api, "open")
    rb.apply_restore(os.path.join(jm.backups, backup["file"]), keep=False)
    assert _ids(api, "open") == want


def test_restore_uses_the_backups_when_there_is_nothing_here(jm, api):
    rb = jm.restore()
    rb.app_is_running = lambda: False
    sid = _send(api, "first")
    backup = jm.app.make_backup()
    assert backup["success"], backup
    with jm.db.connect() as conn:
        conn.execute("DROP TABLE suggestions")
        conn.commit()
    rb.apply_restore(os.path.join(jm.backups, backup["file"]), keep=False)
    assert _ids(api, "open") == [sid]


def test_restore_merges_suggestions_from_both_sides(jm, api):
    rb = jm.restore()
    rb.app_is_running = lambda: False

    def run(sql, *args):
        with jm.db.connect() as conn:
            conn.execute(sql, args)
            conn.commit()

    def sent(text, day, name=""):
        _send(api, text, name)
        run("UPDATE suggestions SET created_at=? WHERE text=?", f"2026-01-0{day} 09:00:00", text)

    sent("on both", 1, "Sam")
    sent("only in the backup", 3)
    backup = jm.app.make_backup()
    assert backup["success"], backup
    run("DELETE FROM suggestions WHERE text='only in the backup'")     # so the next one reuses its id
    sent("only here", 2)
    run("UPDATE suggestions SET completed_at='x', completed_on='2026-01-04', completed_by='Dana' WHERE text='on both'")
    rb.apply_restore(os.path.join(jm.backups, backup["file"]), keep=False)
    d = api.get("/api/suggestions").get_json()
    assert [s["text"] for s in d["open"]] == ["only in the backup", "only here"]      # newest first, whatever the id
    assert [(s["text"], s["completed_by"]) for s in d["completed"]] == [("on both", "Dana")]   # what is here wins


@pytest.mark.parametrize("action", ["complete", "reopen"])
def test_a_huge_id_is_refused(api, action):
    r = api.post(f"/api/suggestions/{10 ** 30}/{action}", json={"by": "Sam"})
    assert r.status_code == 409

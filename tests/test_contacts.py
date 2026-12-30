"""Who do I ask? (jobmanager/contacts.py): the list of people, saving it from two PCs, and whose shift it is."""
import types

import pytest

ANN = {"role": "quality_tech", "name": "Ann", "shift": "day", "phone": "ext. 1", "email": "ann@example.com", "note": ""}


@pytest.fixture
def web(jm):
    return jm.app.app.test_client()


def save(web, was, now):
    return web.post("/api/who-ask/people", json={"was": was, "now": now})


def people(web):
    return web.get("/api/who-ask").get_json()["people"]


def test_starts_empty_and_every_step_is_a_known_role(web):
    d = web.get("/api/who-ask").get_json()
    assert d["people"] == [] and d["now"] is None
    roles = {r["key"] for r in d["roles"]}
    used = {s for t in d["topics"] for s in t["steps"]}
    assert used == roles, "a role nobody is sent to, or a step without a name"


def test_add_change_and_remove(jm, web):
    assert save(web, None, {**ANN, "name": "  Ann  "}).get_json()["people"] == [ANN]
    night = {**ANN, "shift": "night"}
    assert save(web, ANN, night).status_code == 200 and people(web) == [night]
    assert save(web, night, None).status_code == 200 and people(web) == []
    with jm.app.DB.connect() as conn:
        said = [r[0] for r in conn.execute("SELECT message FROM activity")]
    assert said == ["changed who to ask: Quality technician"] * 3       # never the name, phone or email


@pytest.mark.parametrize("bad", [
    {"role": "boss"}, {"role": ["lead"]}, {"name": " "}, {"name": 5}, {"name": "x" * 61}, {"shift": "noon"}, {"shift": ["day"]},
    {"email": "ann"}, {"email": "a@b.com; c@d.com"}, {"email": "a@"}, {"email": "@b.com"}, {"email": "a@b@c"}, {"phone": {"a": 1}}, {"note": "x" * 81}])
def test_a_contact_that_cannot_be_used_is_refused(web, bad):
    assert save(web, None, {**ANN, **bad}).status_code == 400
    assert people(web) == []


@pytest.mark.parametrize("body", [{}, {"was": "Ann"}, {"now": "Ann"}, {"now": []}])
def test_a_save_that_cannot_be_read_is_refused(web, body):
    assert web.post("/api/who-ask/people", json=body).status_code == 400


def test_the_same_person_is_not_listed_twice_for_a_role(web):
    save(web, None, ANN)
    assert "already listed" in save(web, None, {**ANN, "name": "ANN"}).get_json()["error"]
    assert save(web, None, {**ANN, "role": "lead"}).status_code == 200


def test_two_people_editing_do_not_undo_each_other(web):
    save(web, None, ANN)
    save(web, None, {**ANN, "name": "Bo"})
    assert save(web, ANN, {**ANN, "phone": "ext. 2"}).status_code == 200
    assert save(web, ANN, {**ANN, "phone": "ext. 3"}).status_code == 409        # that screen still showed ext. 1
    assert save(web, ANN, None).status_code == 409
    assert [(p["name"], p["phone"]) for p in people(web)] == [("Ann", "ext. 2"), ("Bo", "ext. 1")]


@pytest.mark.parametrize("junk", ["", "{", "5", '[1, {"role": "lead"}]'])
def test_a_damaged_list_does_not_break_the_window(jm, web, junk):
    with jm.app.DB.connect() as conn:
        conn.execute("INSERT OR REPLACE INTO app_settings (key, value) VALUES ('contacts', ?)", (junk,))
        conn.commit()
    assert people(web) == []


def test_the_shift_board_says_whose_shift_it_is(jm, web, monkeypatch):
    C = jm.app.CONTACTS
    monkeypatch.setattr(C, "CREW", types.SimpleNamespace(current=lambda conn, now: ("2027-01-04", "night"),
                                                         lead=lambda conn, day, shift: ["Sam"] if (day, shift) == ("2027-01-04", "night") else []))
    assert web.get("/api/who-ask").get_json()["now"] == {"day": "2027-01-04", "shift": "night", "leads": ["Sam"]}
    monkeypatch.setattr(C, "CREW", types.SimpleNamespace(current=lambda conn, now: None))       # no shift times entered yet
    assert web.get("/api/who-ask").get_json()["now"] is None

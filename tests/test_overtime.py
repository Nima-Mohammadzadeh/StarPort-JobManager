"""The overtime sign-up (jobmanager/overtime.py): who works an overtime shift, and why."""
from datetime import date, datetime, timedelta

import pytest

DAY = (date.today() + timedelta(days=10)).isoformat()
PAST = (date.today() - timedelta(days=3)).isoformat()


@pytest.fixture
def cl(jm):
    c = jm.app.app.test_client()
    _days(c, {"from": DAY, "shift": "day", "name": "Rush for Acme"}, {"from": PAST, "name": "Catch up"})
    return c


def _days(c, *days):
    r = c.post("/api/settings", json={"closed_days": [{"kind": "overtime", **d} for d in days]})
    assert r.status_code == 200, r.get_json()


def _sign(c, name="Sam", day=DAY, shift="day", why="Rush for Acme", pc="Dana"):
    return c.post("/api/overtime", json={"day": day, "shift": shift, "name": name, "why": why}, headers={"X-Operator": pc})


def _names(d, when="coming"):
    return {(x["day"], s["shift"]): [p["name"] for p in s["people"]] for x in d[when] for s in x["shifts"]}


def test_the_list_has_every_overtime_shift_with_its_reason(cl):
    d = cl.get("/api/overtime").get_json()
    assert _names(d) == {(DAY, "day"): []} and _names(d, "past") == {(PAST, "day"): [], (PAST, "night"): []}
    assert d["coming"][0]["shifts"][0]["why"] == "Rush for Acme"


def test_signing_up_keeps_who_why_and_when(jm, cl):
    d = _sign(cl, name="  Sam   Lee ", why="Finish 40133").get_json()
    p = d["coming"][0]["shifts"][0]["people"][0]
    assert (p["name"], p["why"], p["added_by"]) == ("Sam Lee", "Finish 40133", "Dana") and p["added_at"][:10] == date.today().isoformat()
    words = cl.get("/api/activity").get_json()["items"][0]["message"]
    assert words.startswith("Sam Lee signed up for overtime: ") and "Day shift (Finish 40133)" in words
    assert _names(_sign(cl, day=PAST, shift="night").get_json(), "past")[PAST, "night"] == ["Sam"]      # entered afterwards


@pytest.mark.parametrize("change,words", [
    ({"name": " "}, "Pick your name"), ({"why": ""}, "Say why"), ({"shift": "night"}, "isn't on the overtime list"),
    ({"shift": "both"}, "isn't on the overtime list"), ({"day": "2020-01-01"}, "isn't on the overtime list"), ({"day": "x"}, "isn't on"),
    ({"name": "x" * 41}, "too long"), ({"why": "x" * 201}, "too long")])
def test_a_bad_sign_up_is_refused(cl, change, words):
    r = _sign(cl, **change)
    assert r.status_code == 400 and words in r.get_json()["error"]
    assert _names(cl.get("/api/overtime").get_json()) == {(DAY, "day"): []}


def test_the_same_name_only_once_until_it_is_taken_off(cl):
    pid = _sign(cl).get_json()["coming"][0]["shifts"][0]["people"][0]["id"]
    assert "already signed up" in _sign(cl, name="SAM").get_json()["error"]
    for _ in range(2):                                                    # a second press changes nothing
        assert _names(cl.post(f"/api/overtime/{pid}/take-off", headers={"X-Operator": "Kim"}).get_json())[DAY, "day"] == []
    assert _names(_sign(cl).get_json())[DAY, "day"] == ["Sam"]
    assert cl.post("/api/overtime/999/take-off").status_code == 400


def test_the_record_keeps_names_taken_off(cl):
    pid = _sign(cl, why="=1+1").get_json()["coming"][0]["shifts"][0]["people"][0]["id"]
    cl.post(f"/api/overtime/{pid}/take-off", headers={"X-Operator": "Kim"})
    r = cl.get("/api/overtime/export.csv")
    head, row = r.get_data(as_text=True).lstrip("\ufeff").splitlines()
    assert head == "Day,Shift,Name,Why,Signed up,Entered by,Taken off,Taken off by"
    assert row.startswith(f"{DAY},Day shift,Sam,'=1+1,") and row.endswith(",Kim") and ",Dana," in row


def test_a_day_taken_off_the_list_keeps_its_people(cl):
    _sign(cl)
    _days(cl)
    d = cl.get("/api/overtime").get_json()
    assert _names(d) == {(DAY, "day"): ["Sam"]} and d["coming"][0]["shifts"][0]["listed"] is False
    assert d["past"] == [] and _sign(cl, name="Alex").status_code == 400


def test_restore_keeps_what_was_taken_off_since_and_what_only_the_backup_has(jm, cl):
    import os
    pid = _sign(cl).get_json()["coming"][0]["shifts"][0]["people"][0]["id"]
    _sign(cl, name="Alex")
    z = os.path.join(jm.backups, jm.app.make_backup()["file"])
    cl.post(f"/api/overtime/{pid}/take-off")
    with jm.db.connect() as conn:
        conn.execute("DELETE FROM overtime_signups WHERE name='Alex'"); conn.commit()
    _sign(cl, name="Jo")
    rb = jm.restore(); rb.app_is_running = lambda: False
    rb.apply_restore(z, allow_unverified=True)
    assert sorted(_names(cl.get("/api/overtime").get_json())[DAY, "day"]) == ["Alex", "Jo"]

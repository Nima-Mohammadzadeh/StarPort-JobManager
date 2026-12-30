"""Who is on what (jobmanager/crew.py): who works where on each shift."""
from datetime import date, datetime, timedelta

import pytest

TODAY = date.today().isoformat()
PRINTERS = ["Printer 1", "Printer 2"]
P1, P2 = ({"place": "printer", "printer": p} for p in PRINTERS)
REWIND, LEAD = {"place": "rewind"}, {"place": "lead"}
NEEDED = ("ticket", "load", "calibrate", "bartender", "first", "fault")


def _day(n):
    return (date.today() + timedelta(days=n)).isoformat()


@pytest.fixture
def cl(jm):
    c = jm.app.app.test_client()
    assert c.post("/api/settings", json={"printers": "\n".join(PRINTERS)}).status_code == 200
    c.ids = {p["name"]: p["id"] for p in c.post("/api/training/people", json={"names": "Sam\nAlex\nJo"}).get_json()["people"]}
    return c


def _move(c, who, to=None, take=None, day=TODAY, shift="day", ok=200):
    r = c.post("/api/crew", json={"day": day, "shift": shift, "person_id": c.ids.get(who, who), "to": to, "from": take}, headers={"X-Operator": "Dana"})
    assert r.status_code == ok, r.get_json()
    return r.get_json()


def _get(c, day=TODAY, shift="day"):
    r = c.get(f"/api/crew?day={day}&shift={shift}")
    assert r.status_code == 200, r.get_json()
    return r.get_json()


def _on(d):
    return {p["name"]: [x["name"] for x in p["people"]] for p in d["places"]}


def _sign(c, who, *items, passed=True, level=2):
    for item in items:
        r = c.post(f"/api/training/people/{c.ids[who]}/signoffs", json={"item": item, "passed": passed, "level": level, "trainer": "Dana", "done_on": TODAY})
        assert r.status_code == 200, r.get_json()


def _now(jm, *at):
    with jm.app.DB.connect() as conn:
        return jm.app.CREW.current(conn, datetime(*at))


# ── the board ────────────────────────────────────────────────────────────────
def test_every_printer_has_a_place_between_the_lead_and_rewind(cl):
    d = _get(cl)
    assert list(_on(d)) == ["Shift lead", "Printer 1", "Printer 2", "Rewind"] and not any(_on(d).values())
    assert [p["name"] for p in d["people"]] == ["Alex", "Jo", "Sam"]


def test_people_are_put_on_moved_and_taken_off(cl):
    assert _on(_move(cl, "Sam", P1))["Printer 1"] == ["Sam"]
    d = _move(cl, "Sam", P2)                                                     # one person can have two printers
    assert _on(d)["Printer 1"] == _on(d)["Printer 2"] == ["Sam"]
    assert next(p for p in d["people"] if p["name"] == "Sam")["places"] == ["Printer 1", "Printer 2"]
    d = _move(cl, "Sam", REWIND, take=P1)
    assert _on(d) == {"Shift lead": [], "Printer 1": [], "Printer 2": ["Sam"], "Rewind": ["Sam"]}
    assert _on(_move(cl, "Sam", take=P2))["Printer 2"] == []
    assert _on(_get(cl, shift="night"))["Rewind"] == [] == _on(_get(cl, day=_day(1)))["Rewind"]
    log = [x["message"] for x in cl.get("/api/activity").get_json()["items"][:4]]
    assert log[0].startswith("Sam taken off Printer 2, Day shift ") and log[1].startswith("Sam moved from Printer 1 to Rewind, ")
    assert log[3].startswith("Sam put on Printer 1, ")


def test_the_same_press_twice_changes_and_logs_nothing(cl):
    _move(cl, "Sam", P1)
    n = len(cl.get("/api/activity").get_json()["items"])
    _move(cl, "Sam", P1); _move(cl, "Sam", {"place": "printer", "printer": "printer 1"}, take=P1); _move(cl, "Sam", take=P2)
    assert _on(_get(cl))["Printer 1"] == ["Sam"] and len(cl.get("/api/activity").get_json()["items"]) == n


@pytest.mark.parametrize("change,status,words", [
    ({"day": "2026-02-30"}, 400, "Pick a day"), ({"day": None}, 400, "Pick a day"), ({"day": "2020-01-01"}, 400, "Pick a day"),
    ({"shift": "both"}, 400, "Day shift or Night"), ({"shift": ["day"]}, 400, "Day shift or Night"),
    ({"person_id": 999}, 404, "not on the list"), ({"person_id": "1"}, 404, "not on the list"), ({"person_id": True}, 404, "not on the list"), ({"person_id": 2 ** 70}, 404, "not on"),
    ({"to": {"place": "roof"}}, 400, "Pick a place"), ({"to": None}, 400, "Pick a place"), ({"to": "x"}, 400, "Pick a place"),
    ({"to": {"place": ["printer"]}}, 400, "Pick a place"), ({"to": {"place": "printer", "printer": "Printer 9"}}, 400, "not in the printer list"),
    ({"to": {"place": "printer", "printer": 5}}, 400, "not in the printer list"), ({"day": _day(-2)}, 409, "is over")])
def test_a_bad_move_is_refused(cl, change, status, words):
    r = cl.post("/api/crew", json={"day": TODAY, "shift": "day", "person_id": cl.ids["Sam"], "to": P1, "from": None, **change})
    assert r.status_code == status and words in r.get_json()["error"]
    assert not any(_on(_get(cl)).values())


def test_yesterdays_night_shift_can_still_change(cl):
    assert _on(_move(cl, "Sam", P1, day=_day(-1), shift="night"))["Printer 1"] == ["Sam"]


def test_a_printer_taken_out_of_settings_keeps_its_people_in_sight(cl):
    _move(cl, "Sam", P2)
    cl.post("/api/settings", json={"printers": "Printer 1"})
    p = next(p for p in _get(cl)["places"] if p["name"] == "Printer 2")
    assert not p["listed"] and [x["name"] for x in p["people"]] == ["Sam"]
    assert "Printer 2" not in _on(_move(cl, "Sam", P1, take=P2))


def test_someone_who_left_is_off_later_shifts_but_stays_on_earlier_ones(jm, cl):
    _move(cl, "Sam", P1, day=_day(-1)); _move(cl, "Sam", P1, day=_day(3))
    cl.patch(f"/api/training/people/{cl.ids['Sam']}", json={"here": False})
    assert _on(_get(cl, day=_day(-1)))["Printer 1"] == ["Sam"] and _on(_get(cl, day=_day(3)))["Printer 1"] == []
    assert "no longer on the list" in _move(cl, "Sam", P1, ok=409)["error"]


def test_the_board_shows_what_runs_and_what_is_next(cl):
    job = cl.post("/api/jobs", json={"customer": "Acme", "title": "Tag", "job_ticket": "40133", "job_type": "special", "quantity": 200, "lpr": 100, "label_size": "2 x 1"}).get_json()["job"]
    assert cl.post("/api/lineup", json={"rolls": [{"job_id": job["id"], "roll_number": n} for n in (1, 2)], "printer": "Printer 1"}).status_code == 200
    d = _get(cl)
    p = next(p for p in d["places"] if p["name"] == "Printer 1")
    assert [r["roll_number"] for r in p["next"]] == [1, 2] and p["now"] == []
    assert d["jobs"][str(job["id"])]["job_ticket"] == "40133"


# ── sign-offs: a warning, never a stop ───────────────────────────────────────
def test_someone_not_signed_off_gets_a_warning_and_still_goes_on(cl):
    _sign(cl, "Alex", "ticket", "load", "bartender", "first", "fault")
    _sign(cl, "Alex", "calibrate", passed=False)
    _sign(cl, "Sam", *NEEDED)
    for who in ("Alex", "Sam", "Jo"):
        d = _move(cl, who, P1)
    warn = {x["name"]: x["warning"] for x in next(p for p in d["places"] if p["name"] == "Printer 1")["people"]}
    assert warn == {"Alex": "Not signed off: Calibrate", "Sam": "", "Jo": "Not signed off: Job ticket, Load and feed, Calibrate, BarTender, First article, Faults"}
    _sign(cl, "Alex", "calibrate")                                               # the newest record counts
    assert next(p for p in _get(cl)["places"] if p["name"] == "Printer 1")["people"][0]["warning"] == ""
    assert _move(cl, "Jo", REWIND)["places"][-1]["people"][0]["warning"] == ""        # there is no sign-off for rewinding


def test_the_lead_needs_a_level_3_sign_off(cl):
    _sign(cl, "Sam", "ticket", level=3); _sign(cl, "Alex", "ticket", level=2)
    _move(cl, "Sam", LEAD)
    assert [(x["name"], x["warning"]) for x in _move(cl, "Alex", LEAD)["places"][0]["people"]] == [("Sam", ""), ("Alex", "No Lead (level 3) sign-off")]


# ── copy the last shift ──────────────────────────────────────────────────────
def test_an_empty_shift_is_filled_from_the_last_one(jm, cl):
    _move(cl, "Sam", P1, day=_day(1)); _move(cl, "Alex", P2, day=_day(1)); _move(cl, "Jo", REWIND, day=_day(1)); _move(cl, "Jo", P1, day=_day(1), shift="night")
    cl.patch(f"/api/training/people/{cl.ids['Jo']}", json={"here": False})
    cl.post("/api/settings", json={"printers": "Printer 1"})
    assert _get(cl, day=_day(4))["last"] == _day(1)
    r = cl.post("/api/crew/copy", json={"day": _day(4), "shift": "day"})
    assert r.status_code == 200 and _on(r.get_json()) == {"Shift lead": [], "Printer 1": ["Sam"], "Rewind": []}
    r = cl.post("/api/crew/copy", json={"day": _day(4), "shift": "day"})
    assert r.status_code == 409 and "already" in r.get_json()["error"]


def test_nothing_to_copy_says_so(cl):
    r = cl.post("/api/crew/copy", json={"day": TODAY, "shift": "day"})
    assert r.status_code == 409 and "no earlier plan" in r.get_json()["error"]
    assert _get(cl)["last"] is None


# ── closed days and overtime ─────────────────────────────────────────────────
def test_closed_days_overtime_and_who_signed_up(cl):
    sat = date.today() + timedelta(days=(5 - date.today().weekday()) % 7 + 7)
    day, mon = sat.isoformat(), (sat + timedelta(days=2)).isoformat()
    assert _get(cl, day)["calendar"] == {"closed": True, "overtime": False, "why": "Weekend"}
    cl.post("/api/settings", json={"closed_days": [{"from": day, "kind": "overtime", "shift": "day", "name": "Rush"}, {"from": mon, "shift": "night", "name": "Inventory"}]})
    for name in ("sam", "Robin"):
        assert cl.post("/api/overtime", json={"day": day, "shift": "day", "name": name, "why": "Rush"}).status_code == 200
    d = _get(cl, day)
    assert d["calendar"] == {"closed": False, "overtime": True, "why": "Rush"}
    assert [p["name"] for p in d["people"] if p["overtime"]] == ["Sam"] and d["signed_up_only"] == ["Robin"]
    assert _get(cl, day, "night")["calendar"]["closed"] and not _get(cl, mon)["calendar"]["closed"]
    assert _get(cl, mon, "night")["calendar"] == {"closed": True, "overtime": False, "why": "Inventory"}


# ── which shift is on now ────────────────────────────────────────────────────
def test_the_shift_that_is_on_now(jm, cl):
    assert _now(jm, 2026, 12, 30, 10) is None and _get(cl)["now"] is None
    assert cl.post("/api/settings", json={"shift_starts": "06:00/18:00"}).get_json()["settings"]["shift_starts"] == "06:00 / 18:00"
    assert _now(jm, 2026, 12, 30, 6) == ("2026-12-30", "day") and _now(jm, 2026, 12, 30, 17, 59) == ("2026-12-30", "day")
    assert _now(jm, 2026, 12, 30, 18) == ("2026-12-30", "night")
    assert _now(jm, 2027, 1, 1, 5, 59) == ("2026-12-31", "night")                 # after midnight it is still last night's shift
    d = cl.get("/api/crew").get_json()
    assert {"day": d["day"], "shift": d["shift"]} == d["now"] and d["starts"] == {"day": "06:00", "night": "18:00"}


@pytest.mark.parametrize("bad", ["06:00", "06:00 /", "6:00 / 18:00", "06:00 / 24:00", "06:00 / 06:00", 6, ["06:00"]])
def test_bad_start_times_are_refused(cl, bad):
    assert cl.post("/api/settings", json={"shift_starts": bad}).status_code == 400
    assert _get(cl)["starts"] is None


def test_the_start_times_are_in_the_settings_history(cl):
    cl.post("/api/settings", json={"shift_starts": "06:00 / 18:00"})
    line = cl.get("/api/settings/changes").get_json()["items"][0]
    assert line["label"] == "Shift start times (Day / Night)" and line["new"] == "06:00 / 18:00"
    assert cl.post(f"/api/settings/changes/{line['id']}/put-back", json={"latest": line["latest"]}).get_json()["settings"]["shift_starts"] == ""


def test_what_other_screens_ask(jm, cl):
    _move(cl, "Jo", REWIND); _move(cl, "Alex", P2); _move(cl, "Sam", P1); _move(cl, "Sam", LEAD)
    with jm.app.DB.connect() as conn:
        assert [(p["name"], p["places"]) for p in jm.app.CREW.on_shift(conn, TODAY, "day")] == [("Sam", ["Shift lead", "Printer 1"]), ("Alex", ["Printer 2"]), ("Jo", ["Rewind"])]
        assert jm.app.CREW.lead(conn, TODAY, "day") == ["Sam"] and jm.app.CREW.lead(conn, TODAY, "night") == []

"""The days the team is closed (jobmanager/closed_days.py): the list, Needs attention and hold times."""
from datetime import datetime

import pytest

from test_attention import _items, _mk, _reason

NEW_YEAR = {"from": "2027-01-01", "to": "2027-01-01", "kind": "closed", "shift": "both", "name": "New Year's Day"}      # a Friday


def _save(jm, days):
    return jm.app.app.test_client().post("/api/settings", json={"closed_days": days})


def _saved(jm):
    return jm.app.app.test_client().get("/api/meta").get_json()["settings"]["closed_days"]


def _due(jm, now):
    return {i["job_id"]: (i["text"], i["detail"]) for i in _items(jm, datetime.fromisoformat(now)) if i["kind"] == "due"}


def test_list_starts_empty_and_is_kept_in_date_order(jm):
    assert _saved(jm) == []
    r = _save(jm, [{"from": "2027-05-31", "name": "  Memorial   Day "}, {"from": "2026-12-24", "to": "2026-12-28"}])
    assert r.status_code == 200
    assert _saved(jm) == [{"from": "2026-12-24", "to": "2026-12-28", "kind": "closed", "shift": "both", "name": ""},
                          {"from": "2027-05-31", "to": "2027-05-31", "kind": "closed", "shift": "both", "name": "Memorial Day"}]


@pytest.mark.parametrize("days,words", [
    ("2027-01-01", "could not be read"), ([5], "could not be read"), (None, "could not be read"),
    ([{"from": ""}], "Pick the day"), ([{"from": 5}], "Pick the day"), ([{"from": "2027-02-30"}], "isn't a date"),
    ([{"from": "2027-01-02", "to": "2027-01-01"}], "before the first"), ([{"from": "2027-01-01", "to": "2028-01-01"}], "Check the year"),
    ([{"from": "2027-01-01", "kind": "half"}], "Pick Closed or Overtime"),
    ([{"from": "2027-01-02", "kind": "overtime", "name": " "}], "Say why the overtime"),
    ([{"from": "2027-01-02", "kind": "overtime", "name": "Rush"}] * 2, "already on the list as overtime"),
    ([{"from": "2027-01-01", "shift": "swing"}], "Pick Day shift"), ([{"from": "2027-01-01", "shift": ["day"]}], "Pick Day shift"),
    ([{"from": "2027-01-01", "shift": "night"}] * 2, "already on the list for Night shift"),
    ([{"from": "2026-12-28", "to": "2027-01-04", "shift": "day"}, {"from": "2026-12-29", "shift": "night"}, {"from": "2027-01-01", "shift": "day"}],
     "January 1, 2027 is already on the list for Day shift"),
    ([NEW_YEAR, {"from": "2026-12-30", "to": "2027-01-02"}], "January 1, 2027 is already on the list")])
def test_a_bad_list_is_refused_and_the_old_one_kept(jm, days, words):
    _save(jm, [NEW_YEAR])
    r = _save(jm, days)
    assert r.status_code == 400 and words in r.get_json()["error"]
    assert _saved(jm) == [NEW_YEAR]


def test_other_settings_leave_the_list_alone(jm):
    _save(jm, [NEW_YEAR])
    assert jm.app.app.test_client().post("/api/settings", json={"printers": "P1"}).status_code == 200
    assert _saved(jm) == [NEW_YEAR]


@pytest.mark.parametrize("junk", ["abc", "{}", "[1]", '[{"from": "x"}]', ""])
def test_a_damaged_list_counts_as_empty(jm, junk):
    with jm.db.connect() as conn:
        conn.execute("INSERT OR REPLACE INTO app_settings (key, value) VALUES ('closed_days', ?)", (junk,))
        conn.commit()
    assert _saved(jm) == []
    assert jm.app.app.test_client().get("/api/attention").status_code == 200


def test_jobs_due_after_a_long_weekend_show_before_it(jm):
    mon = _mk(jm, 1, [], status="Pending", due_date="2027-01-04")
    tue = _mk(jm, 2, [], status="Pending", due_date="2027-01-05")
    assert _due(jm, "2026-12-31 09:00:00") == {}
    _save(jm, [NEW_YEAR])
    got = _due(jm, "2026-12-31 09:00:00")
    assert got[mon][0] == "Due Monday and no roll has started" and tue not in got


def test_a_job_due_on_a_closed_day_shows_as_early_as_the_last_working_day(jm):
    a = _mk(jm, 1, [], status="Pending", due_date="1/1/27")
    assert _due(jm, "2026-12-30 09:00:00") == {}
    _save(jm, [NEW_YEAR])
    assert _due(jm, "2026-12-29 09:00:00") == {}
    text, detail = _due(jm, "2026-12-30 09:00:00")[a]
    assert text == "Due Friday, a day we are closed, and no roll has started" and "finish it by Thursday" in detail
    text, detail = _due(jm, "2026-12-31 09:00:00")[a]
    assert text == "Due tomorrow, a day we are closed, and no roll has started" and "finish it today" in detail
    assert "finish" not in _due(jm, "2027-01-01 09:00:00")[a][1]          # someone looks on the closed day itself
    assert _due(jm, "2027-01-04 09:00:00") == {}                          # past: the late line has it


def test_a_long_shutdown_names_the_date(jm):
    a = _mk(jm, 1, [], status="Pending", due_date="2027-01-04")
    _save(jm, [{"from": "2026-12-24", "to": "2027-01-01"}])
    assert _due(jm, "2026-12-23 09:00:00")[a][0] == "Due Monday 01/04 and no roll has started"


def test_closed_days_do_not_count_on_a_hold(jm):
    a = _mk(jm, 1, [], status="On Hold")
    _reason(jm, a, "2026-12-31 09:00:00")
    text = lambda now: [i["text"] for i in _items(jm, datetime.fromisoformat(now)) if i["kind"] == "hold"]
    assert text("2027-01-04 09:00:00") == ["Waiting on Dana for 2 working days"]
    _save(jm, [NEW_YEAR])
    assert text("2027-01-04 08:59:00") == []
    assert text("2027-01-04 09:00:00") == ["Waiting on Dana for 1 working day"]
    from jobmanager import holds
    with jm.db.connect() as conn:
        assert "after 1 working day (" in holds.end(conn, a, "Sam", datetime(2027, 1, 4, 10, 0))


def test_a_day_with_one_shift_working_is_a_working_day(jm):
    a = _mk(jm, 1, [], status="Pending", due_date="2027-01-04")
    night, day = ({"from": "2027-01-01", "shift": s} for s in ("night", "day"))
    assert _save(jm, [night]).status_code == 200
    assert a not in _due(jm, "2026-12-31 09:00:00")
    assert _save(jm, [night, day]).status_code == 200                     # listed apart, but nobody works
    assert a in _due(jm, "2026-12-31 09:00:00")


def test_overtime_is_a_day_to_finish_by_but_never_hides_a_reminder(jm):
    a = _mk(jm, 1, [], status="Pending", due_date="2027-01-04")           # Monday, closed; Saturday the 2nd is worked
    assert _save(jm, [{"from": "2027-01-04"}, {"from": "2027-01-02", "kind": "overtime", "shift": "day", "name": "Rush"}]).status_code == 200
    assert a not in _due(jm, "2026-12-30 09:00:00")
    assert "finish it by Saturday" in _due(jm, "2026-12-31 09:00:00")[a][1]
    assert "finish it today" in _due(jm, "2027-01-02 09:00:00")[a][1]
    b = _mk(jm, 2, [], status="Pending", due_date="2027-01-04")
    _save(jm, [{"from": "2027-01-02", "kind": "overtime", "name": "Rush"}])
    assert b in _due(jm, "2027-01-01 09:00:00")                           # still on Friday, not first on Saturday
    h = _mk(jm, 3, [], status="On Hold")
    _reason(jm, h, "2027-01-01 09:00:00")
    assert not [i for i in _items(jm, datetime(2027, 1, 2, 12, 0)) if i["kind"] == "hold"]


def test_overtime_on_a_closed_day_opens_it(jm):
    a = _mk(jm, 1, [], status="Pending", due_date="2027-01-01")
    assert _save(jm, [NEW_YEAR, {"from": "2027-01-01", "kind": "overtime", "shift": "night", "name": "Rush"}]).status_code == 200
    text, detail = _due(jm, "2026-12-31 09:00:00")[a]
    assert text == "Due tomorrow and no roll has started" and "finish" not in detail

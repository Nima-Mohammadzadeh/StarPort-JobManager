"""On-time forecast (forecast.py): pace, production hours, the five states, and that it only reads."""
import json
from datetime import datetime

import pytest

NOW = datetime(2026, 12, 14, 9, 0)              # a Monday
HOURS = {"days": [0, 1, 2, 3, 4], "shifts": [["07:00", "15:00"]], "closed": []}       # 8 hours a day


def _hours(jm, value=HOURS):
    r = jm.app.app.test_client().post("/api/settings", json={"production_hours": value})
    assert r.status_code == 200, r.get_json()
    return r.get_json()["settings"]["production_hours"]


def _mk(jm, n, rolls, qty=1000, **cols):
    """A job with exactly these rolls: (status, started, done[, printer]), numbered from 1, qty labels each."""
    job = jm.job(n)["job"]
    conn = jm.app.get_db()
    conn.execute("DELETE FROM job_rolls WHERE job_id=?", (job["id"],))
    for i, r in enumerate(rolls, 1):
        conn.execute("""INSERT INTO job_rolls (job_id, roll_number, quantity, status, started_at, completed_at, printer, created_at)
                        VALUES (?,?,?,?,?,?,?,?)""", (job["id"], i, qty, r[0], r[1], r[2], r[3] if len(r) > 3 else "P1", "2026-12-01 08:00:00"))
    cols = {"status": "In Progress", "due_date": None, **cols}
    for k, v in cols.items():
        conn.execute(f"UPDATE jobs SET {k}=? WHERE id=?", (v, job["id"]))
    conn.commit(); conn.close()
    return job["id"]


def _all(jm, now=NOW):
    from jobmanager import forecast
    conn = jm.app.get_db()
    try:
        return forecast.all_open(conn, now)
    finally:
        conn.close()


def _one(jm, job_id, now=NOW):
    return _all(jm, now)["jobs"][job_id]


def _sql(jm, q, args=()):
    conn = jm.app.get_db(); conn.execute(q, args); conn.commit(); conn.close()


def _done(day, first_hour, n, printer="P1"):
    """n rolls one after another, an hour each."""
    return [("complete", f"{day} {first_hour + i:02d}:00:00", f"{day} {first_hour + i + 1:02d}:00:00", printer) for i in range(n)]


FRI = "2026-12-11"
WAIT = ("pending", None, None, None)


# ---------------------------------------------------------------- states
def test_ahead_on_track_at_risk_and_behind(jm):
    """4 rolls done at 1,000 an hour, 8 to go: 8 working hours, so Tuesday 09:00."""
    _hours(jm)
    rolls = _done(FRI, 8, 4) + [WAIT] * 8
    ids = {due: _mk(jm, i, rolls, due_date=due) for i, due in enumerate(("12/18/26", "2026-12-15", "12/14/26"), 1)}
    got = _all(jm)["jobs"]
    f = got[ids["2026-12-15"]]
    assert (f["finish"], f["hours_left"], f["pace"], f["confidence"]) == ("2026-12-15 09:00", 8.0, 1000, "high")
    assert f["due_by"] == "2026-12-15 15:00"
    assert f["label"] == "On Track"
    assert got[ids["12/18/26"]]["label"] == "Ahead of Schedule"
    assert got[ids["12/14/26"]]["label"] == "Behind Schedule"
    # 13 hours left ends Tuesday 14:00, an hour before the shift does: 15% slower would miss it.
    tight = _one(jm, _mk(jm, 9, _done(FRI, 8, 4) + [WAIT] * 13, due_date="12/15/26"))
    assert tight["finish"] == "2026-12-15 14:00" and tight["label"] == "At Risk"
    assert "Little time to spare before the due date" in tight["reasons"]


def test_recalculates_as_rolls_finish_and_time_passes(jm):
    _hours(jm)
    j = _mk(jm, 1, _done(FRI, 8, 4) + [WAIT] * 8, due_date="12/15/26")
    assert _one(jm, j)["finish"] == "2026-12-15 09:00"
    assert _one(jm, j, datetime(2026, 12, 15, 9))["state"] == "behind"
    _sql(jm, "UPDATE job_rolls SET status='complete', started_at='2026-12-14 08:00:00', completed_at='2026-12-14 09:00:00' WHERE job_id=? AND roll_number=5", (j,))
    f = _one(jm, j)
    assert (f["hours_left"], f["finish"]) == (7.0, "2026-12-15 08:00")


def test_insufficient_data_says_what_is_missing(jm):
    j = _mk(jm, 1, _done(FRI, 8, 4) + [WAIT], due_date="12/18/26")
    d = _all(jm)
    assert d["hours_set"] is False
    f = d["jobs"][j]
    assert f["label"] == "Insufficient Data" and f["finish"] is None and "Settings, Production hours" in f["missing"][0]
    assert f["hours_left"] == 1.0                               # the time left needs no shifts
    _hours(jm)
    no_pace = _one(jm, _mk(jm, 2, [WAIT] * 3, due_date="12/18/26"))
    assert no_pace["state"] == "insufficient" and "Not enough finished rolls" in no_pace["missing"][0]
    no_due = _one(jm, _mk(jm, 3, _done(FRI, 8, 4) + [WAIT]))
    assert no_due["state"] == "insufficient" and no_due["missing"] == ["The job has no due date."] and no_due["finish"]
    assert "can't be read" in _one(jm, _mk(jm, 4, [WAIT], due_date="ASAP"))["missing"][0]
    assert _one(jm, _mk(jm, 5, [], due_date="12/18/26"))["missing"] == ["This job has no rolls to count."]


def test_past_due_is_behind_even_without_a_pace(jm):
    _hours(jm)
    f = _one(jm, _mk(jm, 1, [WAIT], due_date="12/11/26"))
    assert f["state"] == "behind" and "The due date has passed" in f["reasons"]


def test_only_open_jobs_have_a_forecast(jm):
    _hours(jm)
    ids = [_mk(jm, i, _done(FRI, 8, 3), status=s) for i, s in enumerate(("Complete", "Cancelled"), 1)]
    ids.append(_mk(jm, 3, _done(FRI, 8, 3), archived_at="2026-12-12 08:00:00"))
    assert not set(ids) & set(_all(jm)["jobs"])


def test_all_rolls_done_is_not_called_complete(jm):
    _hours(jm)
    f = _one(jm, _mk(jm, 1, _done(FRI, 8, 3), due_date="12/18/26"))
    assert f["state"] == "on_track" and f["hours_left"] == 0 and "isn't marked complete" in f["reasons"][0]


# ---------------------------------------------------------------- pace
def test_catch_up_rolls_are_not_timed(jm):
    _hours(jm)
    f = _one(jm, _mk(jm, 1, [("complete", f"{FRI} 08:00:00", f"{FRI} 08:00:00")] * 6 + [WAIT], due_date="12/18/26"))
    assert f["state"] == "insufficient" and f["pace"] is None


def test_rolls_started_together_on_one_printer_count_time_once(jm):
    _hours(jm)
    rolls = [("complete", f"{FRI} 08:00:00", f"{FRI} {h:02d}:00:00") for h in (9, 10, 11, 12)] + [WAIT]
    assert _one(jm, _mk(jm, 1, rolls, due_date="12/18/26"))["pace"] == 1000


def test_two_printers_share_the_work(jm):
    _hours(jm)
    busy = [("running", "2026-12-14 09:00:00", None, p) for p in ("P1", "P2")]
    f = _one(jm, _mk(jm, 1, _done(FRI, 8, 2) + _done(FRI, 8, 2, "P2") + busy + [WAIT] * 4, due_date="12/18/26"))
    assert f["pace"] == 1000 and f["hours_left"] == 3.0 and f["assumes"] == "it keeps running on 2 printers"


def test_a_running_roll_counts_what_it_has_likely_done_but_never_all_of_it(jm):
    _hours(jm)
    j = _mk(jm, 1, _done(FRI, 8, 4) + [("running", "2026-12-14 08:30:00", None)], due_date="12/18/26")
    assert _one(jm, j)["labels_left"] == 500
    assert _one(jm, j, datetime(2026, 12, 14, 14))["labels_left"] == 100


def test_nights_and_long_gaps_are_not_working_time(jm):
    """Started an hour before the shift ended, done an hour into the next one: 2 hours, not 18."""
    _hours(jm)
    rolls = [("complete", "2026-12-10 14:00:00", f"{FRI} 08:00:00"), ("complete", f"{FRI} 08:00:00", f"{FRI} 09:00:00"),
             ("complete", f"{FRI} 13:00:00", f"{FRI} 14:00:00"), WAIT]
    assert _one(jm, _mk(jm, 1, rolls, due_date="12/18/26"))["pace"] == 750


def test_similar_finished_jobs_set_the_pace_then_all_jobs(jm):
    _hours(jm)
    size = {"label_size": '2" x 1"', "inlay_type": "Dogbone"}
    old = {"status": "Complete", "completed_at": f"{FRI} 14:00:00"}
    j = _mk(jm, 1, [WAIT] * 2, status="Pending", due_date="12/18/26", label_size='2"x1"', inlay_type="dogbone")
    for i in (2, 3):
        _mk(jm, i, _done(FRI, 8, 2), qty=500, **size, **old)
    f = _one(jm, j)
    assert f["pace"] == 500 and f["confidence"] == "low" and "2 finished jobs with the same label size and inlay" == f["based_on"]
    assert f["state"] == "on_track" and "No roll has started" in f["reasons"]      # never "ahead" before it starts
    other = _mk(jm, 4, [WAIT], due_date="12/18/26", label_size="9 x 9")
    assert _one(jm, other)["pace"] is None
    for i in (5, 6, 7):
        _mk(jm, i, _done(FRI, 8, 2), qty=800, label_size="4 x 4", **old)          # the kept history is read again
    assert _one(jm, other)["pace"] == 800 and "all kinds" in _one(jm, other)["based_on"]


def test_slower_than_similar_jobs_is_a_reason(jm):
    _hours(jm)
    size = {"label_size": "2 x 1", "inlay_type": "Dogbone"}
    for i in (2, 3):
        _mk(jm, i, _done(FRI, 8, 2), qty=2000, status="Complete", completed_at=f"{FRI} 14:00:00", **size)
    f = _one(jm, _mk(jm, 1, _done(FRI, 8, 3) + [WAIT], due_date="12/18/26", **size))
    assert "Running 50% slower than similar jobs" in f["reasons"]


# ---------------------------------------------------------------- downtime
def _clock(jm, monkeypatch, t):
    monkeypatch.setattr(jm.app, "now_str", lambda: t)


def test_pauses_and_resumes_made_in_the_app_are_downtime(jm, monkeypatch):
    """Through the real roll endpoints, so a change to the activity log's wording fails here."""
    _hours(jm)
    j, c = _mk(jm, 1, _done(FRI, 8, 2) + [WAIT] * 3, due_date="12/18/26"), jm.app.app.test_client()
    # Roll 3 took 3 hours, 2 of them paused.
    for t, s in (("08:00", "running"), ("08:30", "paused"), ("10:30", "running"), ("11:00", "complete")):
        _clock(jm, monkeypatch, f"2026-12-14 {t}:00")
        assert c.post(f"/api/jobs/{j}/rolls/3", json={"status": s, "operator": "Sam"}).status_code == 200
    f = _one(jm, j, datetime(2026, 12, 14, 11))
    assert f["pace"] == 1000
    assert "2 working hours lost to pauses and holds so far" in f["reasons"]
    _clock(jm, monkeypatch, "2026-12-14 11:00:00")
    c.post(f"/api/jobs/{j}/rolls/bulk", json={"roll_numbers": [4, 5], "status": "paused", "operator": "Sam"})
    assert "2 rolls paused" in _one(jm, j, datetime(2026, 12, 14, 12))["reasons"]


def test_a_hold_is_downtime_and_never_on_track(jm):
    _hours(jm)
    j = _mk(jm, 1, _done(FRI, 8, 2) + [("complete", "2026-12-14 07:00:00", "2026-12-14 10:00:00"), WAIT], due_date="12/18/26", status="On Hold")
    row = "INSERT INTO job_holds (job_id, reason, waiting_on, held_at, held_by, from_status, ended_at) VALUES (?,?,?,?,?,?,?)"
    _sql(jm, row, (j, "Material", "Purchasing", "2026-12-14 07:30:00", "Sam", "In Progress", "2026-12-14 09:30:00"))
    _sql(jm, row, (j, "Equipment", "Maintenance", "2026-12-14 10:00:00", "Sam", "In Progress", None))
    f = _one(jm, j, datetime(2026, 12, 14, 11))
    assert f["pace"] == 1000 and f["state"] == "at_risk" and f["confidence"] == "low"
    assert "On hold: Equipment, waiting on Maintenance" in f["reasons"] and f["assumes"].startswith("the hold ends now")
    assert "3 working hours lost to pauses and holds so far" in f["reasons"]


# ---------------------------------------------------------------- production hours
def test_night_shift_weekend_and_closed_day(jm):
    from jobmanager import forecast
    h = forecast.Hours({"days": [0, 1, 2, 3, 4], "shifts": [["07:00", "15:00"], ["22:00", "02:00"]], "closed": ["2026-12-14"]})
    fri = datetime(2026, 12, 11, 23)
    assert h.add(fri, 3) == datetime(2026, 12, 12, 2)            # the night shift runs into Saturday
    assert h.add(fri, 4) == datetime(2026, 12, 15, 8)            # weekend and the closed Monday are skipped
    assert h.between(fri, datetime(2026, 12, 15, 8)) == 4
    assert h.end_of(datetime(2026, 12, 13).date()) == datetime(2026, 12, 12, 2)     # due Sunday: the last shift before it


@pytest.mark.parametrize("bad", [
    {"days": [0], "shifts": []}, {"days": [], "shifts": [["07:00", "15:00"]]}, {"days": [7], "shifts": [["07:00", "15:00"]]},
    {"days": [0], "shifts": [["7", "15:00"]]}, {"days": [0], "shifts": [["07:00", "07:00"]]}, {"days": [0], "shifts": [["07:00", ""]]},
    {"days": [0], "shifts": [["07:00", "15:00"], ["14:00", "22:00"]]}, {"days": [0], "shifts": [["07:00", "15:00"], ["22:00", "08:00"]]},
    {"days": [0], "shifts": [["07:00", "15:00"]], "closed": ["Xmas"]}, {"days": "all"}, "9 to 5", [1]])
def test_bad_hours_are_refused_and_the_old_ones_kept(jm, bad):
    _hours(jm)
    r = jm.app.app.test_client().post("/api/settings", json={"production_hours": bad})
    assert r.status_code == 400 and r.get_json()["error"]
    assert jm.app.get_settings()["production_hours"] == HOURS


def test_hours_can_be_cleared_and_other_settings_leave_them_alone(jm):
    got = _hours(jm, {**HOURS, "shifts": HOURS["shifts"] + [["", ""]], "closed": ["12/25/26"]})
    assert got == {**HOURS, "closed": ["2026-12-25"]}
    jm.app.app.test_client().post("/api/settings", json={"printers": "P1"})
    assert jm.app.get_settings()["production_hours"] == got
    assert _hours(jm, {"days": [], "shifts": [], "closed": []}) is None


# ---------------------------------------------------------------- the app
def test_the_forecast_only_reads(jm):
    _hours(jm)
    _mk(jm, 1, _done(FRI, 8, 4) + [("running", "2026-12-14 08:30:00", None), WAIT], due_date="12/14/26", priority_rank=1)
    conn = jm.app.get_db(); before = list(conn.iterdump()); conn.close()
    r = jm.app.app.test_client().get("/api/forecasts")
    assert r.status_code == 200 and r.get_json()["calculated_at"] and len(r.get_json()["jobs"]) == 1
    conn = jm.app.get_db(); after = list(conn.iterdump()); conn.close()
    assert before == after


def test_finished_jobs_are_read_once_and_queries_do_not_grow_with_jobs(jm):
    from jobmanager import forecast
    _hours(jm)
    _mk(jm, 1, _done(FRI, 8, 2), status="Complete", completed_at=f"{FRI} 14:00:00")

    def queries():
        seen = []
        conn = jm.app.get_db(); conn.set_trace_callback(seen.append)
        forecast.all_open(conn, NOW); conn.close()
        return len(seen)
    _mk(jm, 2, [WAIT], due_date="12/18/26")
    first, again = queries(), queries()
    assert again < first
    for i in range(3, 9):
        _mk(jm, i, _done(FRI, 8, 3) + [WAIT], due_date="12/18/26")
    assert queries() == again


def test_needs_attention_lists_jobs_likely_to_be_late(jm):
    from jobmanager import attention
    _hours(jm)
    late = _mk(jm, 1, _done(FRI, 8, 4) + [WAIT] * 30, due_date="12/16/26")
    _mk(jm, 2, _done(FRI, 8, 4) + [WAIT], due_date="12/18/26")                       # ahead
    _mk(jm, 3, _done(FRI, 8, 4) + [WAIT] * 30, due_date="12/16/26", status="On Hold")  # the hold has its own line
    _mk(jm, 4, _done(FRI, 8, 4) + [WAIT] * 30, due_date="12/10/26")                  # already late
    conn = jm.app.get_db()
    items = attention.items(conn, NOW, _all(jm)["jobs"]); conn.close()
    got = [i for i in items if i["kind"] == "forecast"]
    assert [i["job_id"] for i in got] == [late]
    assert got[0]["text"] == "Likely to miss its due date" and "estimated finish 12/17" in got[0]["detail"]
    assert json.loads(got[0]["facts"]) == ["behind", "12/16/26"]

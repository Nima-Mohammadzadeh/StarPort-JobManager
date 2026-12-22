"""Needs attention list on the Jobs screen (attention.py)."""


def test_migration_adds_proof_status_and_hidden_table(jm):
    conn = jm.app.get_db()
    cols = [r[1] for r in conn.execute("PRAGMA table_info(jobs)")]
    assert "proof_status" in cols
    hcols = [r[1] for r in conn.execute("PRAGMA table_info(attention_hidden)")]
    assert hcols == ["key", "until", "facts", "hidden_by", "hidden_at"]
    assert conn.execute("PRAGMA user_version").fetchone()[0] == jm.migrations.LATEST >= 5


# ---------------------------------------------------------------- the six rules
from datetime import datetime

NOW = datetime(2026, 12, 18, 9, 0)          # a Friday


def _mk(jm, n, rolls=(), **cols):
    """A job with exactly these rolls: (number, status, started_at, completed_at[, started_by, printer])."""
    job = jm.job(n)["job"]
    conn = jm.app.get_db()
    conn.execute("DELETE FROM job_rolls WHERE job_id=?", (job["id"],))
    for r in rolls:
        num, st, started, done = r[:4]
        by, printer = (r[4], r[5]) if len(r) > 4 else (None, None)
        conn.execute("""INSERT INTO job_rolls (job_id, roll_number, quantity, status, started_at, completed_at,
                        started_by, printer, created_at) VALUES (?,?,?,?,?,?,?,?,?)""",
                     (job["id"], num, 50, st, started, done, by, printer, "2026-12-01 08:00:00"))
    cols.setdefault("proof_status", None)
    cols.setdefault("due_date", None)
    for k, v in cols.items():
        conn.execute(f"UPDATE jobs SET {k}=? WHERE id=?", (v, job["id"]))
    conn.commit(); conn.close()
    return job["id"]


def _items(jm, now=NOW):
    import attention
    conn = jm.app.get_db()
    try:
        return attention.items(conn, now)
    finally:
        conn.close()


def _kinds(jm, now=NOW):
    return [(i["kind"], i["job_id"]) for i in _items(jm, now)]


def _sql(jm, q, args=()):
    conn = jm.app.get_db(); conn.execute(q, args); conn.commit(); conn.close()


def test_running_overnight_shows_and_today_does_not(jm):
    a = _mk(jm, 1, [(1, "complete", "2026-12-17 08:00:00", "2026-12-17 09:00:00"),
                    (2, "running", "2026-12-17 16:40:00", None, "Priya", "Printer 1")], status="In Progress")
    _mk(jm, 2, [(1, "running", "2026-12-18 07:00:00", None)], status="In Progress")
    got = [i for i in _items(jm) if i["kind"] == "running"]
    assert [i["job_id"] for i in got] == [a]
    assert got[0]["text"] == "Roll 2 has been in progress since yesterday 16:40"
    assert got[0]["action"] == {"type": "roll", "roll": 2}
    assert "Priya" in got[0]["detail"] and "Printer 1" in got[0]["detail"]


def test_running_groups_rolls_per_job(jm):
    a = _mk(jm, 1, [(4, "running", "2026-12-16 10:00:00", None), (5, "paused", "2026-12-17 11:00:00", None)],
            status="In Progress")
    got = [i for i in _items(jm) if i["kind"] == "running"]
    assert len(got) == 1 and got[0]["job_id"] == a
    assert got[0]["text"] == "Rolls 4 and 5 have been in progress since 12/16 10:00"
    assert got[0]["action"]["roll"] == 4


def test_running_skips_roll_resumed_today(jm):
    # Resume keeps the first started_at, so today's roll_start activity is what shows someone is on it.
    a = _mk(jm, 1, [(4, "running", "2026-12-17 16:40:00", None)], status="In Progress")
    b = _mk(jm, 2, [(1, "paused", "2026-12-17 16:40:00", None)], status="In Progress")
    _sql(jm, "INSERT INTO activity (ts, job_id, kind, actor, message) VALUES (?,?,?,?,?)",
         ("2026-12-18 08:00:00", a, "roll_start", "Priya", "roll 4 left in progress"))
    _sql(jm, "INSERT INTO activity (ts, job_id, kind, actor, message) VALUES (?,?,?,?,?)",
         ("2026-12-18 08:00:00", b, "roll_start", "Priya", "roll 2 on Printer 1"))
    _sql(jm, "INSERT INTO activity (ts, job_id, kind, actor, message) VALUES (?,?,?,?,?)",
         ("2026-12-17 23:59:59", a, "roll_start", "Priya", "roll 4 started"))
    assert [i["job_id"] for i in _items(jm) if i["kind"] == "running"] == [b]


def test_odd_timestamps_do_not_break_the_list(jm):
    a = _mk(jm, 1, [(1, "running", "2026-12-17T16:40:00", None)], status="In Progress")
    b = _mk(jm, 2, [(1, "complete", "17/12/2026", "17/12/2026 10:00")], status="In Progress")
    c = _mk(jm, 3, [], status="Pending", due_date="2026-12-18")
    got = {(i["kind"], i["job_id"]): i for i in _items(jm)}
    assert got[("running", a)]["text"] == "Roll 1 has been in progress since yesterday 16:40"
    assert ("due", c) in got
    assert ("complete", b) in got and "last roll" not in got[("complete", b)]["detail"]


def test_complete_counts_verified(jm):
    a = _mk(jm, 1, [(1, "complete", None, "2026-12-17 09:00:00"), (2, "verified", None, "2026-12-17 10:00:00")],
            status="In Progress")
    got = [i for i in _items(jm) if i["kind"] == "complete"]
    assert [i["job_id"] for i in got] == [a]
    assert got[0]["text"] == "All 2 rolls are done but the job is still In Progress"
    assert got[0]["action"] == {"type": "complete"}
    _sql(jm, "UPDATE jobs SET status='Complete' WHERE id=?", (a,))
    assert not [i for i in _items(jm) if i["kind"] == "complete"]


def test_job_without_rolls(jm):
    a = _mk(jm, 1, [], status="Pending", due_date="2026-12-18")
    kinds = [k for k, j in _kinds(jm) if j == a]
    assert kinds == ["due"]


def _hold(jm, job_id, ts, who="Dana"):
    _sql(jm, "INSERT INTO activity (ts, job_id, kind, actor, message) VALUES (?,?,?,?,?)",
         (ts, job_id, "status", who, f"T{job_id} set to On Hold"))


def _note(jm, job_id, ts):
    _sql(jm, "INSERT INTO job_notes (job_id, author, body, created_at) VALUES (?,?,?,?)", (job_id, "Sam", "why", ts))


def _reason(jm, job_id, ts, who="Dana", note="New artwork"):
    _sql(jm, "INSERT INTO job_holds (job_id, reason, waiting_on, note, held_at, held_by) VALUES (?,?,?,?,?,?)",
         (job_id, "Proof", who, note, ts, "Sam"))


def test_hold_shows_after_a_working_day_even_with_a_note(jm):
    a = _mk(jm, 1, [], status="On Hold")
    _reason(jm, a, "2026-12-16 09:00:00")
    _note(jm, a, "2026-12-17 10:00:00")
    b = _mk(jm, 2, [], status="On Hold")
    _reason(jm, b, "2026-12-17 09:01:00")
    got = [i for i in _items(jm) if i["kind"] == "hold"]
    assert [i["job_id"] for i in got] == [a]
    assert got[0]["text"] == "Waiting on Dana for 2 working days"
    assert got[0]["action"] == {"type": "hold"}
    assert "Proof" in got[0]["detail"] and "New artwork" in got[0]["detail"] and "held by Sam 12/16" in got[0]["detail"]


def test_hold_without_a_reason(jm):
    a = _mk(jm, 1, [], status="On Hold")
    _hold(jm, a, "2026-12-17 09:00:00")
    got = [i for i in _items(jm) if i["kind"] == "hold"]
    assert got[0]["text"] == "On hold for 1 working day with no reason"
    assert got[0]["action"] == {"type": "hold_add"} and "held by Dana 12/17" in got[0]["detail"]


def test_hold_later_ignores_the_day_count_but_not_a_new_reason(jm):
    a = _mk(jm, 1, [], status="On Hold")
    _reason(jm, a, "2026-12-16 09:00:00")
    line = lambda now: next(i for i in _items(jm, now) if i["kind"] == "hold")
    monday = datetime(2026, 12, 21, 9, 0)
    assert line(NOW)["text"] != line(monday)["text"] and line(NOW)["facts"] == line(monday)["facts"]
    was = line(NOW)["facts"]
    _sql(jm, "UPDATE job_holds SET waiting_on='Prepress' WHERE job_id=?", (a,))
    assert line(NOW)["facts"] != was


def test_hold_counts_from_latest_hold(jm):
    a = _mk(jm, 1, [], status="On Hold")
    _hold(jm, a, "2026-12-01 09:00:00")
    _note(jm, a, "2026-12-02 09:00:00")
    _hold(jm, a, "2026-12-14 09:00:00")
    assert [i["job_id"] for i in _items(jm) if i["kind"] == "hold"] == [a]


def test_hold_without_log_uses_updated_at(jm):
    a = _mk(jm, 1, [], status="On Hold", updated_at="2026-12-10 09:00:00")
    assert [i["job_id"] for i in _items(jm) if i["kind"] == "hold"] == [a]


def test_due_friday_includes_monday(jm):
    a = _mk(jm, 1, [(1, "pending", None, None)], status="Pending", due_date="2026-12-21")
    _mk(jm, 2, [(1, "pending", None, None)], status="Pending", due_date="2026-12-22")
    _mk(jm, 3, [(1, "running", "2026-12-18 08:00:00", None)], status="In Progress", due_date="2026-12-21")
    got = [i for i in _items(jm) if i["kind"] == "due"]
    assert [i["job_id"] for i in got] == [a]
    assert got[0]["text"] == "Due Monday and no roll has started"


def test_due_today_and_tomorrow_wording(jm):
    a = _mk(jm, 1, [], status="Pending", due_date="2026-12-15")
    b = _mk(jm, 2, [], status="Pending", due_date="2026-12-16")
    tue = datetime(2026, 12, 15, 9, 0)
    got = {i["job_id"]: i["text"] for i in _items(jm, tue) if i["kind"] == "due"}
    assert got == {a: "Due today and no roll has started", b: "Due tomorrow and no roll has started"}


def test_due_on_weekend_shows_on_friday(jm):
    sat = _mk(jm, 1, [], status="Pending", due_date="2026-12-19")
    sun = _mk(jm, 2, [], status="Pending", due_date="12/20/26")
    got = {i["job_id"]: i["text"] for i in _items(jm) if i["kind"] == "due"}
    assert got == {sat: "Due tomorrow and no roll has started", sun: "Due Sunday and no roll has started"}


def test_due_action_depends_on_priority(jm):
    a = _mk(jm, 1, [], status="Pending", due_date="2026-12-18")
    b = _mk(jm, 2, [], status="Pending", due_date="2026-12-18", priority_rank=2)
    got = {i["job_id"]: i["action"] for i in _items(jm) if i["kind"] == "due"}
    assert got == {a: {"type": "priority"}, b: {"type": "open"}}


def test_due_skips_on_hold(jm):
    _mk(jm, 1, [], status="On Hold", due_date="2026-12-18")
    assert not [i for i in _items(jm) if i["kind"] == "due"]


def test_due_dates_in_both_formats(jm):
    a = _mk(jm, 1, [], status="Pending", due_date="12/21/26")
    b = _mk(jm, 2, [], status="Pending", due_date="12/01/26")
    _mk(jm, 3, [], status="Pending", due_date="soon")
    got = _items(jm)
    assert [i["job_id"] for i in got if i["kind"] == "due"] == [a]
    late = [i for i in got if i["kind"] == "late"]
    assert len(late) == 1 and late[0]["text"] == "1 job is past its due date"
    assert late[0]["detail"].startswith("Oldest: T2") and b


def test_proof_missing_only(jm):
    a = _mk(jm, 1, [], status="Pending", proof_status="missing")
    for n, ps in ((2, "added"), (3, "found"), (4, None)):
        _mk(jm, n, [], status="Pending", proof_status=ps)
    got = [i for i in _items(jm) if i["kind"] == "proof"]
    assert [i["job_id"] for i in got] == [a]
    assert got[0]["text"] == "No approved proof was found when the job was made"
    assert got[0]["action"] == {"type": "folder"} and got[0]["folder_path"]


def test_late_single_line(jm):
    for n, d in ((1, "2026-12-10"), (2, "2026-11-30"), (3, "2026-12-17")):
        _mk(jm, n, [], status="In Progress", due_date=d)
    _mk(jm, 4, [], status="Complete", due_date="2026-11-01")
    late = [i for i in _items(jm) if i["kind"] == "late"]
    assert len(late) == 1
    assert late[0]["key"] == "late" and late[0]["job_id"] is None
    assert late[0]["text"] == "3 jobs are past their due date"
    assert late[0]["detail"] == "Oldest: T2, 18 days"
    assert late[0]["action"] == {"type": "late"}


def test_closed_and_archived_never_show(jm):
    rolls = [(1, "running", "2026-12-10 08:00:00", None)]
    for n, st in ((1, "Complete"), (2, "Cancelled")):
        _mk(jm, n, rolls, status=st, due_date="2026-12-01", proof_status="missing")
    _mk(jm, 3, rolls, status="In Progress", due_date="2026-12-01", proof_status="missing",
        archived_at="2026-12-17 10:00:00")
    assert _items(jm) == []


def test_order(jm):
    _mk(jm, 1, [], status="Pending", due_date="2026-12-01")                          # late
    _mk(jm, 2, [], status="Pending", proof_status="missing")                         # proof
    _mk(jm, 3, [], status="Pending", due_date="2026-12-18")                          # due
    h = _mk(jm, 4, [], status="On Hold"); _hold(jm, h, "2026-12-10 09:00:00")       # hold
    _mk(jm, 5, [(1, "complete", None, "2026-12-17 09:00:00")], status="In Progress")  # complete
    _mk(jm, 6, [(1, "running", "2026-12-17 09:00:00", None)], status="In Progress")   # running
    assert [i["kind"] for i in _items(jm)] == ["running", "complete", "hold", "due", "proof", "late"]


def test_items_have_keys_and_facts(jm):
    a = _mk(jm, 1, [], status="Pending", proof_status="missing")
    import json
    it = [i for i in _items(jm) if i["kind"] == "proof"][0]
    assert it["key"] == f"proof:{a}" and it["ticket"] == "T1" and it["customer"] == "Acme"
    assert isinstance(json.loads(it["facts"]), list)


def test_due_iso():
    import importlib, sys, os
    sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
    try:
        attention = importlib.import_module("attention")
    finally:
        sys.path.pop(0)
    for s in ("2026-12-21", "12/21/26", "12/21/2026", "12.21.26", "2026-12-21 00:00"):
        assert attention.due_iso(s) == "2026-12-21", s
    for s in ("soon", "", None, "13/45/26"):
        assert attention.due_iso(s) is None, s


# ---------------------------------------------------------------- Later and the API
from datetime import timedelta


def _split(jm, now):
    import attention
    conn = jm.app.get_db()
    try:
        shown, hidden = attention.split(conn, attention.items(conn, now), now)
        conn.commit()
        return shown, hidden
    finally:
        conn.close()


def _hide(jm, key, mode, now=NOW, who="Dana"):
    import attention
    conn = jm.app.get_db()
    item = [i for i in attention.items(conn, now) if i["key"] == key][0]
    attention.hide(conn, item, mode, who, now)
    conn.commit(); conn.close()


def _keys(lst):
    return [i["key"] for i in lst]


def test_hide_tomorrow_comes_back_after_midnight(jm):
    a = _mk(jm, 1, [], status="Pending", proof_status="missing")
    _hide(jm, f"proof:{a}", "tomorrow")
    shown, hidden = _split(jm, NOW + timedelta(hours=1))
    assert _keys(shown) == [] and _keys(hidden) == [f"proof:{a}"]
    assert hidden[0]["hidden_by"] == "Dana" and hidden[0]["until"] == "2026-12-19 00:00:00"
    shown, hidden = _split(jm, datetime(2026, 12, 19, 0, 0, 1))
    assert _keys(shown) == [f"proof:{a}"] and hidden == []
    conn = jm.app.get_db()
    assert conn.execute("SELECT COUNT(*) FROM attention_hidden").fetchone()[0] == 0
    conn.close()


def test_hide_3days(jm):
    a = _mk(jm, 1, [], status="Pending", proof_status="missing")
    _hide(jm, f"proof:{a}", "3days")
    assert _keys(_split(jm, NOW + timedelta(days=2, hours=23))[1]) == [f"proof:{a}"]
    assert _keys(_split(jm, NOW + timedelta(days=3))[0]) == [f"proof:{a}"]


def test_hide_until_change(jm):
    a = _mk(jm, 1, [], status="Pending", due_date="2026-12-18")
    _hide(jm, f"due:{a}", "change")
    shown, hidden = _split(jm, NOW + timedelta(hours=5))
    assert _keys(hidden) == [f"due:{a}"] and hidden[0]["until"] is None
    _sql(jm, "UPDATE jobs SET priority_rank=1 WHERE id=?", (a,))
    shown, hidden = _split(jm, NOW + timedelta(hours=5))
    assert _keys(shown) == [f"due:{a}"] and hidden == []


def test_cleared_line_drops_its_hide(jm):
    a = _mk(jm, 1, [(1, "complete", None, "2026-12-17 09:00:00")], status="In Progress")
    _hide(jm, f"complete:{a}", "change")
    _sql(jm, "UPDATE jobs SET status='Complete' WHERE id=?", (a,))
    _split(jm, NOW)
    conn = jm.app.get_db()
    assert conn.execute("SELECT COUNT(*) FROM attention_hidden").fetchone()[0] == 0
    conn.close()


def test_api_hide_and_unhide(jm):
    a = _mk(jm, 1, [], status="Pending", proof_status="missing")
    c = jm.app.app.test_client()
    assert f"proof:{a}" in _keys(c.get("/api/attention").get_json()["items"])
    r = c.post("/api/attention/hide", json={"key": f"proof:{a}", "mode": "change", "who": "Dana"})
    assert r.status_code == 200 and r.get_json() == {"success": True}
    d = c.get("/api/attention").get_json()
    assert f"proof:{a}" not in _keys(d["items"])
    assert d["hidden"][0]["key"] == f"proof:{a}" and d["hidden"][0]["hidden_by"] == "Dana"
    assert c.post("/api/attention/unhide", json={"key": f"proof:{a}"}).get_json() == {"success": True}
    assert f"proof:{a}" in _keys(c.get("/api/attention").get_json()["items"])


def test_hide_unknown_key_is_404(jm):
    c = jm.app.app.test_client()
    r = c.post("/api/attention/hide", json={"key": "complete:99999", "mode": "change", "who": "Dana"})
    assert r.status_code == 404 and r.get_json()["error"] == "That line has already cleared."
    conn = jm.app.get_db()
    assert conn.execute("SELECT COUNT(*) FROM attention_hidden").fetchone()[0] == 0
    conn.close()


def test_hide_needs_name_and_mode(jm):
    a = _mk(jm, 1, [], status="Pending", proof_status="missing")
    c = jm.app.app.test_client()
    assert c.post("/api/attention/hide", json={"key": f"proof:{a}", "mode": "change", "who": " "}).status_code == 400
    assert c.post("/api/attention/hide", json={"key": f"proof:{a}", "mode": "forever", "who": "Dana"}).status_code == 400


def test_stamp_changes_on_hide(jm):
    a = _mk(jm, 1, [], status="Pending", proof_status="missing")
    c = jm.app.app.test_client()
    before = c.get("/api/stamp").get_json()["stamp"]
    c.post("/api/attention/hide", json={"key": f"proof:{a}", "mode": "change", "who": "Dana"})
    assert c.get("/api/stamp").get_json()["stamp"] != before

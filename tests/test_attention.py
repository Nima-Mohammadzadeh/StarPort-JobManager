"""Needs attention list on the Jobs screen (attention.py)."""


def test_migration_adds_proof_status_and_hidden_table(jm):
    conn = jm.app.get_db()
    cols = [r[1] for r in conn.execute("PRAGMA table_info(jobs)")]
    assert "proof_status" in cols
    hcols = [r[1] for r in conn.execute("PRAGMA table_info(attention_hidden)")]
    assert hcols == ["key", "until", "facts", "hidden_by", "hidden_at"]
    assert conn.execute("PRAGMA user_version").fetchone()[0] == jm.migrations.LATEST == 5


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


def test_hold_threshold_and_note(jm):
    a = _mk(jm, 1, [], status="On Hold")
    _hold(jm, a, "2026-12-15 09:00:00")
    got = [i for i in _items(jm) if i["kind"] == "hold"]
    assert [i["job_id"] for i in got] == [a]
    assert got[0]["text"] == "On hold for 3 days with no note saying why"
    assert "held by Dana 12/15" in got[0]["detail"]
    _note(jm, a, "2026-12-16 10:00:00")
    assert not [i for i in _items(jm) if i["kind"] == "hold"]
    b = _mk(jm, 2, [], status="On Hold")
    _hold(jm, b, "2026-12-17 09:00:00")
    assert not [i for i in _items(jm) if i["kind"] == "hold"]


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

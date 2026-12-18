"""Concurrent roll updates must be atomic: exactly one simultaneous Start wins."""
import threading


def _race(jm, calls):
    """Run each (path, payload) in its own thread, released together by a barrier."""
    barrier = threading.Barrier(len(calls))
    out = [None] * len(calls)

    def run(i, path, payload):
        c = jm.app.app.test_client()
        barrier.wait()
        r = c.post(path, json=payload)
        out[i] = (r.status_code, r.get_json())

    ts = [threading.Thread(target=run, args=(i, p, d)) for i, (p, d) in enumerate(calls)]
    [t.start() for t in ts]
    [t.join(30) for t in ts]
    return out


def _rows(jm, sql, *a):
    with jm.db.connect() as conn:
        return [dict(r) for r in conn.execute(sql, a)]


def test_simultaneous_start_one_winner(jm):
    for attempt in range(5):
        jid = jm.job(attempt + 1, qty=3000)["job"]["id"]
        users = [f"Enc{i}" for i in range(8)]
        out = _race(jm, [(f"/api/jobs/{jid}/rolls/1", {"status": "running", "operator": u}) for u in users])
        assert all(code == 200 for code, _ in out), out
        winners = [b["changed"] for _, b in out if b["changed"]]
        assert winners == [[1]], out
        roll = _rows(jm, "SELECT started_by FROM job_rolls WHERE job_id=? AND roll_number=1", jid)[0]
        acts = _rows(jm, "SELECT actor FROM activity WHERE job_id=? AND kind='roll_start'", jid)
        assert len(acts) == 1
        assert acts[0]["actor"] == roll["started_by"]


def test_simultaneous_printer_assign_starts_once(jm):
    jid = jm.job(1, qty=3000)["job"]["id"]
    out = _race(jm, [(f"/api/jobs/{jid}/rolls/1/printer", {"printer": f"P{i}", "operator": f"Enc{i}"})
                     for i in range(6)])
    assert all(code == 200 for code, _ in out), out
    roll = _rows(jm, "SELECT status, started_by FROM job_rolls WHERE job_id=? AND roll_number=1", jid)[0]
    assert roll["status"] == "running"
    # the starter is whoever logged the one "on P" start; later assigns only moved the printer
    started = _rows(jm, "SELECT actor FROM activity WHERE job_id=? AND kind='roll_start' ORDER BY id", jid)
    assert started[0]["actor"] == roll["started_by"]


def test_done_through_sets_started_and_is_not_double_counted(jm):
    jid = jm.job(1, qty=3000)["job"]["id"]
    out = _race(jm, [(f"/api/jobs/{jid}/rolls/done-through", {"roll_number": 3, "operator": f"E{i}"})
                     for i in range(4)])
    assert sorted(b["marked"] for _, b in out) == [0, 0, 0, 3]
    rolls = _rows(jm, "SELECT * FROM job_rolls WHERE job_id=? AND roll_number<=3", jid)
    assert all(r["status"] == "complete" and r["started_at"] and r["started_by"] for r in rolls)
    assert len(_rows(jm, "SELECT 1 FROM activity WHERE job_id=? AND kind='roll'", jid)) == 1

"""Black-box regressions for roll handling: job status vs roll state, and atomic Start."""
import threading

import pytest

N_THREADS = 10


def client(jm):
    return jm.app.app.test_client()


def roll_url(jid, n):
    return f"/api/jobs/{jid}/rolls/{n}"


def set_roll(jm, jid, n, status, operator="Sam"):
    return client(jm).post(roll_url(jid, n), json={"status": status, "operator": operator})


def set_job(jm, jid, status):
    r = client(jm).patch(f"/api/jobs/{jid}", json={"status": status})
    assert r.status_code == 200, r.get_json()


def job_status(jm, jid):
    return client(jm).get(f"/api/rewind/jobs/{jid}").get_json()["job"]["status"]


def roll_rows(jm, jid):
    return client(jm).get(f"/api/rewind/jobs/{jid}").get_json()["rolls"]


def floor_ids(jm):
    return {j["id"] for j in client(jm).get("/api/floor").get_json()["jobs"]}


def rewind_open_ids(jm):
    return {j["id"] for j in client(jm).get("/api/rewind/jobs?view=open").get_json()["jobs"]}


def complete_job_with_rolls(jm, n=1, qty=3000):
    """A job whose rolls are all done and whose status is Complete."""
    jid = jm.job(n, qty=qty)["job"]["id"]
    rolls = roll_rows(jm, jid)
    assert len(rolls) >= 2
    for r in rolls:
        assert set_roll(jm, jid, r["roll_number"], "complete").status_code == 200
    set_job(jm, jid, "Complete")
    return jid, len(rolls)


def activity_kinds(jm, jid):
    conn = jm.app.get_db()
    try:
        return [(r["kind"], r["message"]) for r in conn.execute(
            "SELECT kind, message FROM activity WHERE job_id=? ORDER BY id", (jid,))]
    finally:
        conn.close()


# ── 1a. Reopening a roll on a Complete job brings the job back ────────────────
@pytest.mark.xfail(strict=True, reason="_set_rolls only moves Pending -> In Progress; a Complete job stays Complete")
def test_reopen_roll_on_complete_job_makes_it_in_progress(jm):
    jid, _ = complete_job_with_rolls(jm)
    assert job_status(jm, jid) == "Complete"
    assert set_roll(jm, jid, 1, "running").status_code == 200
    assert job_status(jm, jid) == "In Progress"


@pytest.mark.xfail(strict=True, reason="Complete job stays Complete, so it never reappears on /api/floor or rewind open list")
def test_reopened_job_shows_on_floor_and_rewind_open_list(jm):
    jid, _ = complete_job_with_rolls(jm)
    assert jid not in floor_ids(jm)
    assert jid not in rewind_open_ids(jm)
    set_roll(jm, jid, 1, "running")
    assert jid in floor_ids(jm)
    assert jid in rewind_open_ids(jm)


@pytest.mark.xfail(strict=True, reason="starting a pending roll on a Complete job leaves the job Complete")
def test_starting_pending_roll_on_complete_job_makes_it_in_progress(jm):
    jid, _ = complete_job_with_rolls(jm)
    set_roll(jm, jid, 2, "pending")          # reset one roll
    set_roll(jm, jid, 2, "running")          # and start it again
    assert job_status(jm, jid) == "In Progress"
    assert jid in floor_ids(jm)


@pytest.mark.xfail(strict=True, reason="pausing a roll on a Complete job leaves the job Complete")
def test_pausing_roll_on_complete_job_reactivates_job(jm):
    jid, _ = complete_job_with_rolls(jm)
    set_roll(jm, jid, 1, "paused")
    assert job_status(jm, jid) == "In Progress"


@pytest.mark.xfail(strict=True, reason="bulk roll update on a Complete job leaves the job Complete")
def test_bulk_reopen_on_complete_job_makes_it_in_progress(jm):
    jid, _ = complete_job_with_rolls(jm)
    r = client(jm).post(f"/api/jobs/{jid}/rolls/bulk", json={"roll_numbers": [1, 2], "status": "running"})
    assert r.status_code == 200
    assert job_status(jm, jid) == "In Progress"


def test_reopened_complete_job_clears_completed_at(jm):
    """Whatever the status handling, a job that is not Complete must not keep a completion time."""
    jid, _ = complete_job_with_rolls(jm)
    set_roll(jm, jid, 1, "running")
    job = client(jm).get(f"/api/rewind/jobs/{jid}").get_json()["job"]
    if job["status"] != "Complete":
        conn = jm.app.get_db()
        try:
            assert conn.execute("SELECT completed_at FROM jobs WHERE id=?", (jid,)).fetchone()[0] is None
        finally:
            conn.close()


# ── 1b. auto-archive must not archive a Complete job with an open roll ────────
def _enable_auto_archive(jm):
    assert client(jm).post("/api/settings", json={"auto_archive_hours": 1}).status_code == 200


def _age_completion(jm, jid, hours=48):
    conn = jm.app.get_db()
    conn.execute("UPDATE jobs SET completed_at=datetime('now','localtime',?) WHERE id=?", (f"-{hours} hours", jid))
    conn.commit(); conn.close()


def _archived_at(jm, jid):
    conn = jm.app.get_db()
    try:
        return conn.execute("SELECT archived_at FROM jobs WHERE id=?", (jid,)).fetchone()[0]
    finally:
        conn.close()


def test_auto_archive_archives_fully_complete_job(jm):
    """Control: a Complete job with every roll done is archived once old enough."""
    _enable_auto_archive(jm)
    jid, _ = complete_job_with_rolls(jm)
    _age_completion(jm, jid)
    assert jm.app.auto_archive_completed() == 1
    assert _archived_at(jm, jid) is not None


def test_auto_archive_leaves_recent_complete_job_alone(jm):
    _enable_auto_archive(jm)
    jid, _ = complete_job_with_rolls(jm)
    assert jm.app.auto_archive_completed() == 0
    assert _archived_at(jm, jid) is None


@pytest.mark.xfail(strict=True, reason="auto_archive_completed only looks at jobs.status/completed_at, not roll states")
def test_auto_archive_skips_complete_job_with_non_complete_roll(jm):
    """Job still says Complete (status forced), but a roll is running: must not be archived."""
    _enable_auto_archive(jm)
    jid, _ = complete_job_with_rolls(jm)
    set_roll(jm, jid, 1, "running")
    set_job(jm, jid, "Complete")             # force the inconsistent state
    _age_completion(jm, jid)
    jm.app.auto_archive_completed()
    assert _archived_at(jm, jid) is None


@pytest.mark.xfail(strict=True, reason="same as above, with a pending roll")
def test_auto_archive_skips_complete_job_with_pending_roll(jm):
    _enable_auto_archive(jm)
    jid, _ = complete_job_with_rolls(jm)
    set_roll(jm, jid, 2, "pending")
    set_job(jm, jid, "Complete")
    _age_completion(jm, jid)
    jm.app.auto_archive_completed()
    assert _archived_at(jm, jid) is None


# ── 1c. Roll actions on Cancelled / archived jobs are rejected ────────────────
ACTIONS = [
    ("single", lambda c, jid: c.post(roll_url(jid, 1), json={"status": "running", "operator": "Sam"})),
    ("bulk", lambda c, jid: c.post(f"/api/jobs/{jid}/rolls/bulk", json={"roll_numbers": [1], "status": "running"})),
    ("printer", lambda c, jid: c.post(f"{roll_url(jid, 1)}/printer", json={"printer": "Printer 1", "operator": "Sam"})),
    ("done_through", lambda c, jid: c.post(f"/api/jobs/{jid}/rolls/done-through", json={"roll_number": 1})),
]


def _assert_rejected(jm, jid, name, fn):
    r = fn(client(jm), jid)
    assert 400 <= r.status_code < 500, (name, r.status_code, r.get_json())
    body = r.get_json()
    assert body and body.get("error"), (name, body)
    assert all(x["status"] == "pending" for x in roll_rows(jm, jid)), name


@pytest.mark.xfail(strict=True, reason="roll endpoints do not check the job's status")
@pytest.mark.parametrize("name,fn", ACTIONS, ids=[a[0] for a in ACTIONS])
def test_roll_actions_rejected_on_cancelled_job(jm, name, fn):
    jid = jm.job(1, qty=3000)["job"]["id"]
    set_job(jm, jid, "Cancelled")
    _assert_rejected(jm, jid, name, fn)


@pytest.mark.xfail(strict=True, reason="roll endpoints do not check archived_at")
@pytest.mark.parametrize("name,fn", ACTIONS, ids=[a[0] for a in ACTIONS])
def test_roll_actions_rejected_on_archived_job(jm, name, fn):
    jid = jm.job(1, qty=3000)["job"]["id"]
    assert client(jm).post(f"/api/jobs/{jid}/archive", json={}).status_code == 200
    _assert_rejected(jm, jid, name, fn)


def test_roll_action_on_missing_job_is_404(jm):
    assert set_roll(jm, 99999, 1, "running").status_code == 404


def test_roll_actions_still_work_on_normal_job(jm):
    jid = jm.job(1, qty=3000)["job"]["id"]
    assert set_roll(jm, jid, 1, "running").status_code == 200
    assert job_status(jm, jid) == "In Progress"


# ── 1d. All rolls complete: today the job status is NOT changed automatically ─
def test_all_rolls_complete_does_not_change_job_status(jm):
    jid = jm.job(1, qty=3000)["job"]["id"]
    for r in roll_rows(jm, jid):
        set_roll(jm, jid, r["roll_number"], "complete")
    assert all(r["status"] == "complete" for r in roll_rows(jm, jid))
    assert job_status(jm, jid) == "In Progress"       # pending -> in progress on first roll; never auto-Complete


def test_fully_complete_job_leaves_floor_only_when_marked_complete(jm):
    jid = jm.job(1, qty=3000)["job"]["id"]
    for r in roll_rows(jm, jid):
        set_roll(jm, jid, r["roll_number"], "complete")
    assert jid in floor_ids(jm)
    set_job(jm, jid, "Complete")
    assert jid not in floor_ids(jm)
    assert jid not in rewind_open_ids(jm)


# ── 2. Atomic Start ───────────────────────────────────────────────────────────
def test_sequential_second_start_changes_nothing(jm):
    """Discover the existing 'already started' behaviour: second Start is a no-op or an error."""
    jid = jm.job(1, qty=3000)["job"]["id"]
    r1 = set_roll(jm, jid, 1, "running", "Sam")
    assert r1.status_code == 200 and r1.get_json()["changed"] == [1]
    before = roll_rows(jm, jid)[0]
    r2 = set_roll(jm, jid, 1, "running", "Ann")
    assert _is_loser(r2)
    after = roll_rows(jm, jid)[0]
    assert after["started_by"] == "Sam" and after["started_at"] == before["started_at"]


def _is_winner(r):
    if r.status_code != 200:
        return False
    b = r.get_json() or {}
    return b.get("success") is True and b.get("changed") == [1]


def _is_loser(r):
    """Existing rejection: a 4xx error, or success with nothing changed (roll was already running)."""
    b = r.get_json() or {}
    if r.status_code >= 400:
        return 400 <= r.status_code < 500 and bool(b.get("error"))
    return b.get("changed") == []


def _race_start(jm, jid, n_roll=1):
    barrier = threading.Barrier(N_THREADS)
    results = [None] * N_THREADS

    def worker(i):
        c = jm.app.app.test_client()
        barrier.wait()
        try:
            results[i] = c.post(roll_url(jid, n_roll), json={"status": "running", "operator": f"Op{i}"})
        except Exception as e:           # a crash is a failure, surfaced below
            results[i] = e

    threads = [threading.Thread(target=worker, args=(i,)) for i in range(N_THREADS)]
    [t.start() for t in threads]
    [t.join(30) for t in threads]
    return results


@pytest.mark.xfail(strict=False, reason="Start is not atomic: concurrent starts can all win (race, fails most runs; XPASS by luck is OK). Remove marker after fix")
def test_concurrent_start_has_exactly_one_winner(jm):
    jid = jm.job(1, qty=3000)["job"]["id"]
    results = _race_start(jm, jid)
    assert not any(isinstance(r, Exception) for r in results), results
    winners = [i for i, r in enumerate(results) if _is_winner(r)]
    losers = [i for i, r in enumerate(results) if _is_loser(r)]
    assert len(winners) == 1, [(r.status_code, r.get_json()) for r in results]
    assert len(losers) == N_THREADS - 1
    row = roll_rows(jm, jid)[0]
    assert row["status"] == "running"
    assert row["started_by"] == f"Op{winners[0]}"
    assert row["started_at"]


@pytest.mark.xfail(strict=False, reason="Start is not atomic: duplicate start activity rows (race; XPASS by luck is OK). Remove marker after fix")
def test_concurrent_start_logs_exactly_one_start_entry(jm):
    jid = jm.job(1, qty=3000)["job"]["id"]
    _race_start(jm, jid)
    starts = [m for k, m in activity_kinds(jm, jid) if k == "roll_start"]
    assert len(starts) == 1, starts


def test_single_start_logs_one_entry_and_sets_started_fields(jm):
    jid = jm.job(1, qty=3000)["job"]["id"]
    set_roll(jm, jid, 1, "running", "Sam")
    set_roll(jm, jid, 1, "running", "Ann")
    starts = [m for k, m in activity_kinds(jm, jid) if k == "roll_start"]
    assert len(starts) == 1
    row = roll_rows(jm, jid)[0]
    assert row["started_by"] == "Sam" and row["started_at"]


# ── rolls_done_through sets started_at ────────────────────────────────────────
@pytest.mark.xfail(strict=True, reason="done-through sets completed_* but leaves started_at/started_by NULL")
def test_done_through_sets_started_at_and_by(jm):
    jid = jm.job(1, qty=3000)["job"]["id"]
    r = client(jm).post(f"/api/jobs/{jid}/rolls/done-through", json={"roll_number": 2, "operator": "Sam"})
    assert r.status_code == 200 and r.get_json()["marked"] == 2
    rows = roll_rows(jm, jid)
    for row in rows[:2]:
        assert row["status"] == "complete"
        assert row["completed_at"]
        assert row["started_at"] is not None
        assert row["started_by"] == "Sam"
    assert rows[2]["started_at"] is None and rows[2]["status"] == "pending"

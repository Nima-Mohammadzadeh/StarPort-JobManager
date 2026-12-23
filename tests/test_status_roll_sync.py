"""Job status and roll state stay in step; cancelled/archived jobs refuse roll changes."""


def setup(jm, n=1):
    res = jm.job(n)
    return res["job"]["id"], jm.app.app.test_client()


def status(jm, jid):
    c = jm.app.get_db()
    try:
        return dict(c.execute("SELECT status, completed_at, archived_at FROM jobs WHERE id=?", (jid,)).fetchone())
    finally:
        c.close()


def roll(cl, jid, n, st):
    return cl.post(f"/api/jobs/{jid}/rolls/{n}", json={"status": st})


def complete_all(jm, cl, jid):
    nums = [r["roll_number"] for r in cl.get(f"/api/jobs/{jid}").get_json()["rolls"]]
    for n in nums:
        assert roll(cl, jid, n, "complete").status_code == 200
    assert cl.patch(f"/api/jobs/{jid}", json={"status": "Complete"}).status_code == 200
    return nums


def test_reopen_roll_moves_complete_job_back(jm):
    jid, cl = setup(jm)
    nums = complete_all(jm, cl, jid)
    assert status(jm, jid)["status"] == "Complete"
    assert roll(cl, jid, nums[0], "running").status_code == 200
    s = status(jm, jid)
    assert s["status"] == "In Progress" and s["completed_at"] is None
    c = jm.app.get_db()
    assert c.execute("SELECT COUNT(*) FROM activity WHERE job_id=? AND message LIKE '%In Progress (a roll was reopened)'",
                     (jid,)).fetchone()[0] == 1
    c.close()


def test_reset_roll_moves_complete_job_back(jm):
    jid, cl = setup(jm)
    nums = complete_all(jm, cl, jid)
    assert roll(cl, jid, nums[-1], "pending").status_code == 200
    assert status(jm, jid)["status"] == "In Progress"


def test_completing_last_roll_does_not_auto_complete(jm):
    jid, cl = setup(jm)
    nums = [r["roll_number"] for r in cl.get(f"/api/jobs/{jid}").get_json()["rolls"]]
    for n in nums:
        roll(cl, jid, n, "complete")
    assert status(jm, jid)["status"] == "In Progress"       # completion stays the user's call


def test_done_through_keeps_complete_job_complete_when_all_done(jm):
    jid, cl = setup(jm)
    complete_all(jm, cl, jid)
    r = cl.post(f"/api/jobs/{jid}/rolls/done-through", json={"roll_number": 99})
    assert r.status_code == 200 and r.get_json()["marked"] == 0
    assert status(jm, jid)["status"] == "Complete"


def test_done_through_reopens_when_rolls_remain(jm):
    jid, cl = setup(jm)
    nums = complete_all(jm, cl, jid)
    c = jm.app.get_db()
    assert len(nums) >= 2
    c.execute("UPDATE job_rolls SET status='pending' WHERE job_id=? AND roll_number IN (?,?)", (jid, nums[0], nums[-1]))
    c.commit(); c.close()
    assert cl.post(f"/api/jobs/{jid}/rolls/done-through", json={"roll_number": nums[0]}).status_code == 200
    assert status(jm, jid)["status"] == "In Progress"


def test_cancelled_job_rejects_roll_changes(jm):
    jid, cl = setup(jm)
    cl.patch(f"/api/jobs/{jid}", json={"status": "Cancelled"})
    r = roll(cl, jid, 1, "complete")
    assert r.status_code == 409 and "cancelled" in r.get_json()["error"]
    r = cl.post(f"/api/jobs/{jid}/rolls/done-through", json={"roll_number": 1})
    assert r.status_code == 409 and "error" in r.get_json()


def test_archived_job_rejects_roll_changes(jm):
    jid, cl = setup(jm)
    cl.post(f"/api/jobs/{jid}/archive", json={})
    r = roll(cl, jid, 1, "running")
    assert r.status_code == 409 and "archived" in r.get_json()["error"]
    cl.post(f"/api/jobs/{jid}/archive", json={"undo": True})
    assert roll(cl, jid, 1, "running").status_code == 200


def test_auto_archive_skips_jobs_with_unfinished_rolls(jm):
    a, cl = setup(jm, 1)
    b, _ = setup(jm, 2)
    complete_all(jm, cl, a)
    complete_all(jm, cl, b)
    c = jm.app.get_db()
    c.execute("UPDATE job_rolls SET status='pending' WHERE job_id=? AND roll_number=1", (b,))   # legacy drift
    c.execute("UPDATE jobs SET completed_at='2000-01-01 00:00:00' WHERE id IN (?,?)", (a, b))
    c.execute("INSERT OR REPLACE INTO app_settings (key, value) VALUES ('auto_archive_hours', '1')")
    c.commit(); c.close()
    assert jm.app.auto_archive_completed() == 1
    assert status(jm, a)["archived_at"] and not status(jm, b)["archived_at"]


def test_starting_a_left_over_roll_on_a_completed_job_reopens_it(jm):
    """Completed with rolls left as they were, then one is put on a printer from Roll tracking or a handheld."""
    c = jm.app.app.test_client()
    j = c.post("/api/jobs", json={"upc": jm.upc(41), "quantity": 3000, "lpr": 1000, "customer": "A", "title": "T",
                                  "job_ticket": "7001", "created_by": "me"}).json["job"]["id"]
    assert c.patch(f"/api/jobs/{j}", json={"status": "Complete", "finish_rolls": False}).status_code == 200
    assert c.post(f"/api/jobs/{j}/rolls/1/printer", json={"printer": "P1", "operator": "me"}).status_code == 200
    job = c.get(f"/api/jobs/{j}").json["job"]
    assert job["status"] == "In Progress" and not job["completed_at"]

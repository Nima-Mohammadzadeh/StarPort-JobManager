"""Editing and completing a job: only what changed is saved and logged, and open rolls are asked about."""
import threading
import time

import pytest


@pytest.fixture
def cl(jm):
    return jm.app.app.test_client()


def _acts(cl, jid):
    return [a["message"] for a in cl.get(f"/api/activity?job_id={jid}&limit=200").get_json()["items"]]


def _rolls(jm, jid):
    with jm.db.connect() as c:
        return [dict(r) for r in c.execute("SELECT * FROM job_rolls WHERE job_id=? ORDER BY roll_number", (jid,))]


def _status(cl, jid):
    return cl.get(f"/api/jobs/{jid}").get_json()["job"]["status"]


def test_only_real_changes_are_logged(jm, cl):
    jid = jm.job(1)["job"]["id"]
    cl.patch(f"/api/jobs/{jid}", json={"notes": "Keep lots separate"})
    before = _acts(cl, jid)
    cl.patch(f"/api/jobs/{jid}", json={"notes": "  Keep lots separate ", "customer": "Acme ", "po_number": " "})
    assert _acts(cl, jid) == before
    cl.patch(f"/api/jobs/{jid}", json={"notes": "Keep lots apart"})
    assert _acts(cl, jid)[0].endswith("changed notes")


def test_editing_another_field_leaves_an_old_style_due_date(jm, cl):
    jid = jm.job(1)["job"]["id"]
    cl.patch(f"/api/jobs/{jid}", json={"due_date": "10/31/26"})
    cl.patch(f"/api/jobs/{jid}", json={"po_number": "77"})
    assert cl.get(f"/api/jobs/{jid}").get_json()["job"]["due_date"] == "10/31/26"


def test_complete_with_open_rolls_changes_nothing_until_confirmed(jm, cl):
    jid = jm.job(1, qty=200)["job"]["id"]                      # 204 labels at 50 per roll: 5 rolls
    cl.post(f"/api/jobs/{jid}/rolls/1", json={"status": "complete", "operator": "Sam"})
    before = _rolls(jm, jid)
    for body in ({}, {"finish_rolls": None}, {"finish_rolls": "yes"}):
        r = cl.patch(f"/api/jobs/{jid}", json={"status": "Complete", "operator": "Sam", "notes": "x", **body})
        assert r.status_code == 409 and r.get_json()["open_rolls"] == [2, 3, 4, 5]
        assert r.get_json()["running_rolls"] == []
    assert _status(cl, jid) == "In Progress" and _rolls(jm, jid) == before
    assert not cl.get(f"/api/jobs/{jid}").get_json()["job"]["notes"]


def test_confirmed_complete_marks_the_open_rolls_done(jm, cl):
    jid = jm.job(1, qty=200)["job"]["id"]
    cl.post(f"/api/jobs/{jid}/rolls/1", json={"status": "complete", "operator": "Sam"})
    cl.post(f"/api/jobs/{jid}/rolls/2", json={"status": "paused", "operator": "Sam"})
    r = cl.patch(f"/api/jobs/{jid}", json={"status": "Complete", "operator": "Priya", "finish_rolls": True})
    assert r.status_code == 200 and _status(cl, jid) == "Complete"
    rolls = _rolls(jm, jid)
    assert [x["status"] for x in rolls] == ["complete"] * 5 and [x["completed_by"] for x in rolls] == ["Sam"] + ["Priya"] * 4
    assert rolls[1]["paused_at"] is None
    assert any("rolls 2–5 marked done" in m for m in _acts(cl, jid))


def test_complete_can_leave_the_open_rolls_as_they_are(jm, cl):
    jid = jm.job(1, qty=200)["job"]["id"]
    cl.post(f"/api/jobs/{jid}/rolls/1", json={"status": "complete", "operator": "Sam"})
    cl.post(f"/api/jobs/{jid}/rolls/2", json={"status": "running", "operator": "Sam"})
    before = _rolls(jm, jid)
    assert cl.patch(f"/api/jobs/{jid}", json={"status": "Complete"}).get_json()["running_rolls"] == [2]
    r = cl.patch(f"/api/jobs/{jid}", json={"status": "Complete", "operator": "Priya", "finish_rolls": False})
    assert r.status_code == 200 and _status(cl, jid) == "Complete"
    assert _rolls(jm, jid) == before
    assert any("rolls 2–5 left not complete" in m for m in _acts(cl, jid))


def test_no_question_when_every_roll_is_done_or_the_job_is_already_complete(jm, cl):
    jid = jm.job(1, qty=40)["job"]["id"]
    cl.post(f"/api/jobs/{jid}/rolls/1", json={"status": "complete", "operator": "Sam"})
    for _ in range(2):
        assert cl.patch(f"/api/jobs/{jid}", json={"status": "Complete"}).status_code == 200


def test_template_scans_take_turns(jm, monkeypatch):
    now, most = [0], [0]

    def scan():
        now[0] += 1; most[0] = max(most[0], now[0]); time.sleep(.05); now[0] -= 1
        return {"success": True}
    monkeypatch.setattr(jm.app, "_sync_templates", scan)
    ts = [threading.Thread(target=jm.app.sync_templates) for _ in range(4)]
    [t.start() for t in ts]; [t.join() for t in ts]
    assert most == [1]


def test_settings_saved_together_leave_one_backup_timer(jm, monkeypatch):
    monkeypatch.setattr(jm.app, "make_backup", lambda: {"success": True, "file": "x"})
    before = set(threading.enumerate())
    ts = [threading.Thread(target=jm.app.start_backup_scheduler) for _ in range(6)]
    [t.start() for t in ts]; [t.join() for t in ts]
    try:
        assert len([t for t in set(threading.enumerate()) - before if t.name == "backup"]) == 1
    finally:
        jm.app._sched["stop"].set()


@pytest.mark.parametrize("ticket", ["../../out", "..\\..\\out", "12/34", "a:b"])
def test_print_checklist_takes_any_ticket(cl, ticket):
    r = cl.get("/tools/checklist", query_string={"job_ticket": ticket, "quantity": 100, "lpr": 50})
    assert r.status_code == 200, r.get_data(as_text=True)


def test_upc_in_other_digits_is_refused(jm, cl):
    other = "".join(chr(0x0660 + int(c)) for c in jm.upc(3))
    assert cl.get(f"/api/serials/{jm.upc(3)}").status_code == 200
    assert cl.get(f"/api/serials/{other}").status_code == 400


def test_label_sizes_read_the_same_and_quickly(jm):
    P = jm.app.PLIB
    for text, want in {'3" x 1" in': None, "3.00 x1.00": "3.00 x 1.00", '3" X 1 in': "3.00 x 1.00", ".5×.75": "0.50 x 0.75"}.items():
        assert P.shown_size(text) == (want or text)
    assert P.shown_size("Hang tag") == "Hang tag" and P.shown_size(None) is None
    t = time.time()
    P.shown_size("9" * 100_000)
    assert time.time() - t < 1

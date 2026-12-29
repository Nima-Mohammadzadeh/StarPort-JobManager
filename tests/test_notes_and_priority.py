"""Job notes (add, mark important, delete) and the priority list (add, remove, reorder), through the routes the page calls."""
import pytest

def client(jm):
    return jm.app.app.test_client()


def job(jm, n):
    return jm.job(n)["job"]["id"]


def activity(c, jid):
    return [(a["kind"], a["message"], a["actor"]) for a in c.get(f"/api/activity?job_id={jid}").get_json()["items"]]


def priority(c):
    return [(j["priority_rank"], j["id"]) for j in c.get("/api/priority").get_json()["jobs"]]


def change(c, **body):
    r = c.post("/api/priority", json=body)
    return r.status_code, r.get_json()


# ── notes ─────────────────────────────────────────────────────────────────────
def test_a_note_is_saved_with_its_author_and_roll_and_shows_on_the_job(jm):
    c, jid = client(jm), job(jm, 1)
    r = c.post(f"/api/jobs/{jid}/notes", json={"body": "  Jam cleared, resumed after lunch.  ", "author": "Priya", "roll_number": 2})
    assert r.status_code == 200 and r.get_json()["success"] is True
    [note] = r.get_json()["notes"]
    assert (note["body"], note["author"], note["roll_number"], note["important"], note["job_id"]) == \
        ("Jam cleared, resumed after lunch.", "Priya", 2, 0, jid)
    assert c.get(f"/api/jobs/{jid}").get_json()["notes"] == [note]
    assert activity(c, jid)[0] == ("note", "Acme T1 roll 2: Jam cleared, resumed after lunch.", "Priya")


def test_a_note_with_no_author_takes_the_name_this_pc_sends(jm):
    c, jid = client(jm), job(jm, 1)
    r = c.post(f"/api/jobs/{jid}/notes", json={"body": "Lot changed"}, headers={"X-Operator": "Dana"})
    assert [(n["author"], n["roll_number"]) for n in r.get_json()["notes"]] == [("Dana", None)]
    assert activity(c, jid)[0] == ("note", "Acme T1: Lot changed", "Dana")


def test_important_notes_come_first_then_newest(jm):
    c, jid = client(jm), job(jm, 1)
    for body, imp in (("first", False), ("keep lots separate", True), ("last", False)):
        c.post(f"/api/jobs/{jid}/notes", json={"body": body, "important": imp})
    notes = c.get(f"/api/jobs/{jid}").get_json()["notes"]
    assert [(n["body"], n["important"]) for n in notes] == [("keep lots separate", 1), ("last", 0), ("first", 0)]
    assert [k for k, _, _ in activity(c, jid)[:3]] == ["note", "note_important", "note"]


def test_an_empty_note_is_refused_and_nothing_is_saved(jm):
    c, jid = client(jm), job(jm, 1)
    for body in ({}, {"body": ""}, {"body": "   "}, {"body": None}, {"body": ["a"]}, {"body": True}):
        r = c.post(f"/api/jobs/{jid}/notes", json=body)
        assert (r.status_code, r.get_json()) == (400, {"error": "Write a note first"}), body
    assert c.get(f"/api/jobs/{jid}").get_json()["notes"] == []


def test_a_note_for_a_job_that_is_not_there_is_refused(jm):
    c = client(jm)
    r = c.post("/api/jobs/999/notes", json={"body": "hello"})
    assert (r.status_code, r.get_json()) == (404, {"error": "Job not found"})
    with jm.db.connect() as conn:
        assert conn.execute("SELECT COUNT(*) FROM job_notes").fetchone()[0] == 0


def test_a_long_note_is_cut_to_2000_characters_and_shortened_in_the_feed(jm):
    c, jid = client(jm), job(jm, 1)
    [note] = c.post(f"/api/jobs/{jid}/notes", json={"body": "x" * 2500, "author": "A" * 60}).get_json()["notes"]
    assert len(note["body"]) == 2000 and note["author"] == "A" * 40
    assert activity(c, jid)[0][1] == "Acme T1: " + "x" * 87 + "…"


def test_a_note_can_be_marked_important_and_back(jm):
    c, jid = client(jm), job(jm, 1)
    old = c.post(f"/api/jobs/{jid}/notes", json={"body": "old"}).get_json()["notes"][0]["id"]
    c.post(f"/api/jobs/{jid}/notes", json={"body": "new"})
    r = c.patch(f"/api/notes/{old}", json={"important": 1})
    assert r.status_code == 200 and r.get_json()["success"] is True
    assert [(n["body"], n["important"]) for n in r.get_json()["notes"]] == [("old", 1), ("new", 0)]      # moved to the top
    r = c.patch(f"/api/notes/{old}", json={"important": 0})
    assert [(n["body"], n["important"]) for n in r.get_json()["notes"]] == [("new", 0), ("old", 0)]
    assert r.get_json()["notes"] == c.get(f"/api/jobs/{jid}").get_json()["notes"]


def test_deleting_a_note_removes_only_that_note(jm):
    c, a, b = client(jm), job(jm, 1), job(jm, 2)
    keep = c.post(f"/api/jobs/{a}/notes", json={"body": "keep"}).get_json()["notes"][0]["id"]
    gone = c.post(f"/api/jobs/{a}/notes", json={"body": "gone"}).get_json()["notes"][0]["id"]
    c.post(f"/api/jobs/{b}/notes", json={"body": "other job"})
    r = c.delete(f"/api/notes/{gone}")
    assert r.status_code == 200 and [n["id"] for n in r.get_json()["notes"]] == [keep]
    assert [n["body"] for n in c.get(f"/api/jobs/{b}").get_json()["notes"]] == ["other job"]
    assert c.delete(f"/api/notes/{gone}").status_code == 404           # already gone


def test_changing_a_note_that_is_not_there_is_refused(jm):
    c = client(jm)
    for r in (c.patch("/api/notes/999", json={"important": 1}), c.delete("/api/notes/999")):
        assert (r.status_code, r.get_json()) == (404, {"error": "Note not found"})


def test_a_note_marks_the_job_as_changed(jm):
    c, jid = client(jm), job(jm, 1)
    with jm.db.connect() as conn:
        conn.execute("UPDATE jobs SET updated_at='2020-01-01 00:00:00' WHERE id=?", (jid,))
        conn.commit()
    changed = lambda: c.get(f"/api/jobs/{jid}").get_json()["job"]["updated_at"]
    nid = c.post(f"/api/jobs/{jid}/notes", json={"body": "hello"}).get_json()["notes"][0]["id"]
    for call in (lambda: c.patch(f"/api/notes/{nid}", json={"important": 1}), lambda: c.delete(f"/api/notes/{nid}")):
        assert changed() > "2020-01-01 00:00:00"
        with jm.db.connect() as conn:
            conn.execute("UPDATE jobs SET updated_at='2020-01-01 00:00:00' WHERE id=?", (jid,))
            conn.commit()
        assert call().status_code == 200
    assert changed() > "2020-01-01 00:00:00"


# ── priority list ─────────────────────────────────────────────────────────────
def test_the_priority_list_starts_empty(jm):
    c = client(jm)
    job(jm, 1)
    r = c.get("/api/priority")
    assert (r.status_code, r.get_json()) == (200, {"jobs": []})


def test_added_jobs_go_to_the_end_in_order(jm):
    c = client(jm)
    a, b, x = job(jm, 1), job(jm, 2), job(jm, 3)
    assert change(c, action="add", job_id=b)[0] == 200
    code, body = change(c, action="add", job_id=a)
    assert code == 200 and [(j["priority_rank"], j["id"]) for j in body["jobs"]] == [(1, b), (2, a)]
    assert priority(c) == [(1, b), (2, a)]                    # job x was never added
    row = body["jobs"][0]
    assert (row["job_ticket"], row["customer"], row["status"], row["roll_total"], row["roll_done"]) == ("T2", "Acme", "Pending", 3, 0)
    assert activity(c, a)[0][:2] == ("priority", "Acme T1 added to priority list at #2")
    assert c.get(f"/api/jobs/{x}").get_json()["job"]["priority_rank"] is None


def test_a_job_can_be_added_at_the_top(jm):
    c = client(jm)
    a, b, x = job(jm, 1), job(jm, 2), job(jm, 3)
    change(c, action="add", job_id=a)
    change(c, action="add", job_id=b)
    assert change(c, action="add", job_id=x, position="top")[0] == 200
    assert priority(c) == [(1, x), (2, a), (3, b)]
    assert activity(c, x)[0][:2] == ("priority", "Acme T3 added to priority list at #1")


def test_adding_a_job_twice_keeps_its_place(jm):
    c = client(jm)
    a, b = job(jm, 1), job(jm, 2)
    change(c, action="add", job_id=a)
    change(c, action="add", job_id=b)
    assert change(c, action="add", job_id=a, position="top")[0] == 200
    assert priority(c) == [(1, a), (2, b)]
    assert [k for k, _, _ in activity(c, a)].count("priority") == 1


def test_removing_a_job_closes_the_gap(jm):
    c = client(jm)
    a, b, x = job(jm, 1), job(jm, 2), job(jm, 3)
    for jid in (a, b, x):
        change(c, action="add", job_id=jid)
    code, body = change(c, action="remove", job_id=b)
    assert code == 200 and [(j["priority_rank"], j["id"]) for j in body["jobs"]] == [(1, a), (2, x)]
    assert activity(c, b)[0][:2] == ("priority", "Acme T2 removed from priority list")
    assert c.get(f"/api/jobs/{b}").get_json()["job"]["priority_rank"] is None


def test_the_list_can_be_put_in_a_new_order(jm):
    c = client(jm)
    a, b, x = job(jm, 1), job(jm, 2), job(jm, 3)
    for jid in (a, b, x):
        change(c, action="add", job_id=jid)
    code, body = change(c, action="order", ids=[x, a, b], moved_id=x)
    assert code == 200 and [(j["priority_rank"], j["id"]) for j in body["jobs"]] == [(1, x), (2, a), (3, b)]
    assert activity(c, x)[0][:2] == ("priority", "Acme T3 moved to #1 in priority")


def test_a_new_order_keeps_jobs_it_left_out_and_ignores_jobs_not_on_the_list(jm):
    c = client(jm)
    a, b, x, off = job(jm, 1), job(jm, 2), job(jm, 3), job(jm, 4)
    for jid in (a, b, x):
        change(c, action="add", job_id=jid)
    assert change(c, action="order", ids=[x, off, 999])[0] == 200          # a and b left out, off and 999 not on the list
    assert priority(c) == [(1, x), (2, a), (3, b)]
    assert c.get(f"/api/jobs/{off}").get_json()["job"]["priority_rank"] is None


def test_an_archived_job_cannot_be_added_and_archiving_takes_a_job_off_the_list(jm):
    c = client(jm)
    a, b, x = job(jm, 1), job(jm, 2), job(jm, 3)
    for jid in (a, b):
        change(c, action="add", job_id=jid)
    assert c.post(f"/api/jobs/{a}/archive", json={}).status_code == 200
    assert priority(c) == [(1, b)]
    assert c.post(f"/api/jobs/{x}/archive", json={}).status_code == 200
    assert change(c, action="add", job_id=x) == (400, {"error": "Archived jobs can't be prioritized"})
    assert priority(c) == [(1, b)]


def test_a_job_that_is_not_there_is_refused(jm):
    c = client(jm)
    a = job(jm, 1)
    change(c, action="add", job_id=a)
    for body in ({"action": "add", "job_id": 999}, {"action": "remove", "job_id": 999}, {"action": "add"}, {"action": "remove", "job_id": None}):
        assert change(c, **body) == (404, {"error": "Job not found"}), body
    assert priority(c) == [(1, a)]


def test_an_unknown_action_is_refused_and_changes_nothing(jm):
    c = client(jm)
    a = job(jm, 1)
    change(c, action="add", job_id=a)
    for body in ({}, {"action": "bogus", "job_id": a}, {"action": None}, {"job_id": a}):
        assert change(c, **body) == (400, {"error": "Unknown action"}), body
    assert priority(c) == [(1, a)]


def test_every_change_tells_other_screens_the_list_moved(jm):
    """The pages watch priority_version to know when to redraw the list."""
    c = client(jm)
    a, b = job(jm, 1), job(jm, 2)

    def version():
        with jm.db.connect() as conn:
            row = conn.execute("SELECT value FROM app_settings WHERE key='priority_version'").fetchone()
            conn.execute("DELETE FROM app_settings WHERE key='priority_version'")
            conn.commit()
        return row and row[0]

    assert version() is None
    for body in ({"action": "add", "job_id": a}, {"action": "add", "job_id": b}, {"action": "order", "ids": [b, a]}, {"action": "remove", "job_id": a}):
        assert change(c, **body)[0] == 200
        assert version(), body
    assert change(c, action="bogus")[0] == 400
    assert version() is None


def test_deleting_a_job_closes_the_gap_it_leaves_in_the_priority_list(jm):
    c = client(jm)
    a, b, d = job(jm, 1), job(jm, 2), job(jm, 3)
    for jid in (a, b, d):
        assert change(c, action="add", job_id=jid)[0] == 200
    stamp = c.get("/api/stamp").get_json()["stamp"]
    assert c.delete(f"/api/jobs/{b}").status_code == 200
    assert priority(c) == [(1, a), (2, d)]                       # was (1, a), (3, d) until the next change
    assert c.get("/api/stamp").get_json()["stamp"] != stamp      # open pages redraw the list


@pytest.mark.parametrize("ids", [None, 5, "abc", {"a": 1}, ["x"], [None], [True], [1.5]], ids=repr)
def test_a_reorder_that_is_not_a_list_of_jobs_is_refused(jm, ids):
    """These used to succeed and put the list back in the order the jobs were made."""
    c = client(jm)
    a, b, d = job(jm, 1), job(jm, 2), job(jm, 3)
    for jid in (d, b, a):
        assert change(c, action="add", job_id=jid)[0] == 200
    mixed = [a, *ids] if isinstance(ids, list) else ids          # one bad entry spoils the request
    assert change(c, action="order", ids=mixed)[0] == 400
    assert priority(c) == [(1, d), (2, b), (3, a)]


def test_a_reorder_keeps_the_order_of_jobs_it_leaves_out(jm):
    """A page that hasn't redrawn yet, or a repeated id, must not scramble or skip numbers."""
    c = client(jm)
    a, b, d = job(jm, 1), job(jm, 2), job(jm, 3)
    for jid in (d, b, a):
        assert change(c, action="add", job_id=jid)[0] == 200
    assert change(c, action="order", ids=[a])[0] == 200
    assert priority(c) == [(1, a), (2, d), (3, b)]
    assert change(c, action="order", ids=[])[0] == 200
    assert priority(c) == [(1, a), (2, d), (3, b)]
    assert change(c, action="order", ids=[b, b, d, a])[0] == 200
    assert priority(c) == [(1, b), (2, d), (3, a)]

"""The closeout report: written from the job's record, copied by a person, and each copy kept with the job."""
import sqlite3

import pytest

FILL = "(type them here, or None)"


@pytest.fixture
def cl(jm):
    return jm.app.app.test_client()


def make(jm, cl, done=True, **more):
    res, code = jm.app.create_job({"customer": "Acme", "title": "Hang tag", "job_ticket": "40133", "po_number": "88120",
                                   "upc": "036000291452", "quantity": 100, "lpr": 50, "overage_pct": 10, **more})
    assert code == 201, res
    j = res["job"]["id"]
    if done:
        complete(cl, j)
    return j


def complete(cl, j, finish=True):
    r = cl.patch(f"/api/jobs/{j}", json={"status": "Complete", "operator": "Sam", "finish_rolls": finish})
    assert r.status_code == 200, r.get_json()


def report(cl, j):
    r = cl.get(f"/api/jobs/{j}/closeout")
    assert r.status_code == 200, r.get_json()
    return r.get_json()


def keep(cl, j, body, draft):
    return cl.post(f"/api/jobs/{j}/closeout", json={"body": body, "draft": draft}, headers={"X-Operator": "Sam"})


def pane(cl, j):
    return cl.get(f"/api/jobs/{j}").get_json()


def test_it_is_written_from_the_jobs_record(jm, cl):
    j = make(jm, cl)
    cl.post(f"/api/jobs/{j}/notes", json={"body": "New inlay lot\nfrom roll 2", "author": "Priya", "roll_number": 2})
    cl.post(f"/api/jobs/{j}/notes", json={"body": "Boxed", "author": "Sam"})
    start = pane(cl, j)["job"]["start_serial"]
    lines = report(cl, j)["draft"].splitlines()
    for want in ("Closeout report, ticket 40133", "Customer: Acme", "Customer PO: 88120", "Job ticket: 40133", "UPC: 036000291452",
                 "Ordered: 100 labels", "Encoded: 110 labels on 3 rolls", f"Start number: {start}", f"Stop number: {start + 109}",
                 "Added labels: None", f"Replacement labels: {FILL}"):
        assert want in lines, want
    assert not [x for x in lines if x.startswith("Rolls not marked")]
    at = lines.index("Notes:")
    assert lines[at + 1].endswith("Priya, roll 2: New inlay lot") and lines[at + 2] == "  from roll 2" and lines[at + 3].endswith("Sam: Boxed")


def test_added_labels_have_their_own_numbers(jm, cl):
    j = make(jm, cl)
    jm.SS.reserve("036000291452", "OTHER", 500)                     # another job took the next numbers, so there is a gap
    stop = pane(cl, j)["end_serial"]
    r = cl.post(f"/api/jobs/{j}/additions", json={"quantity": 60, "reason": "Customer asked for more"})
    assert r.status_code == 201, r.get_json()
    a = r.get_json()["addition"]
    assert a["serial_start"] > stop + 1
    complete(cl, j)
    text = report(cl, j)["draft"]
    assert f"Stop number: {stop}\n" in text and "Encoded: 170 labels on 5 rolls" in text
    assert f": 60 labels, {a['serial_start']} to {a['serial_end']}, rolls 4 to 5. Customer asked for more" in text


def test_rolls_left_open_are_named_and_not_counted(jm, cl):
    j = make(jm, cl, done=False)
    assert cl.post(f"/api/jobs/{j}/rolls/1", json={"status": "complete", "operator": "Sam"}).status_code == 200
    complete(cl, j, finish=False)
    text = report(cl, j)["draft"]
    assert "Encoded: 50 labels on 1 roll\n" in text and "Rolls not marked complete: 2, 3" in text


def test_a_job_without_numbers_or_po_says_so(jm, cl):
    j = make(jm, cl, upc="", po_number="")
    text = report(cl, j)["draft"]
    assert "Customer PO: none on the job" in text and "Start and stop numbers: none recorded for this job" in text
    assert "Start number" not in text and "UPC" not in text


def test_there_is_none_before_the_job_is_complete(jm, cl):
    j = make(jm, cl, done=False)
    assert pane(cl, j)["closeout"] is None
    assert cl.get(f"/api/jobs/{j}/closeout").status_code == 409
    assert keep(cl, j, "x", "x").status_code == 409
    assert cl.get("/api/jobs/999/closeout").status_code == 404 == keep(cl, 999, "x", "x").status_code


def test_a_copy_is_kept_as_it_was_sent(jm, cl):
    j = make(jm, cl)
    d = report(cl, j)["draft"]
    assert pane(cl, j)["closeout"]["saved_at"] is None
    body = d.replace(FILL, "3 labels, 5 to 7")
    assert keep(cl, j, body, d).get_json()["kept"] is True
    assert keep(cl, j, body, d).get_json()["kept"] is False          # copied again without a change: one copy, one line in the log
    copies = report(cl, j)["copies"]
    assert [(c["body"], c["saved_by"]) for c in copies] == [(body, "Sam")]
    c = pane(cl, j)["closeout"]
    assert c["saved_by"] == "Sam" and c["changed"] is False
    log = [i for i in cl.get(f"/api/activity?job_id={j}").get_json()["items"] if i["kind"] == "closeout"]
    assert len(log) == 1 and log[0]["actor"] == "Sam"


def test_the_job_says_when_it_changed_after_the_copy(jm, cl):
    j = make(jm, cl)
    d = report(cl, j)["draft"]
    first = d.replace(FILL, "None")
    keep(cl, j, first, d)
    assert cl.post(f"/api/jobs/{j}/additions", json={"quantity": 50}).status_code == 201       # reopens the job
    c = pane(cl, j)["closeout"]
    assert c["complete"] is False and c["changed"] is True
    assert keep(cl, j, "late", d).status_code == 409
    complete(cl, j)
    now = report(cl, j)
    assert now["draft"] != d and now["copies"][0]["body"] == first
    keep(cl, j, now["draft"].replace(FILL, "None"), now["draft"])
    assert pane(cl, j)["closeout"]["changed"] is False
    assert [x["body"] for x in report(cl, j)["copies"]][-1] == first  # what was sent first is still there


@pytest.mark.parametrize("body", ["", "  \n", f"Replacement labels: {FILL}", "x" * 20_001, None, ["x"]])
def test_an_unfinished_report_is_not_kept(jm, cl, body):
    j = make(jm, cl)
    r = keep(cl, j, body, "x")
    assert r.status_code == 400 and r.get_json()["error"]
    assert report(cl, j)["copies"] == []


def test_deleting_the_job_removes_its_copies(jm, cl):
    j = make(jm, cl)
    keep(cl, j, "sent", "sent")
    assert cl.delete(f"/api/jobs/{j}").status_code == 200
    c = sqlite3.connect(jm.config.DB_PATH)
    try:
        assert c.execute("SELECT COUNT(*) FROM job_closeouts").fetchone()[0] == 0
    finally:
        c.close()


def test_a_database_from_before_gets_the_table_at_start(jm, cl):
    c = sqlite3.connect(jm.config.DB_PATH)
    c.execute("DROP TABLE job_closeouts"); c.commit(); c.close()
    jm.app.init_db()
    j = make(jm, cl)
    assert keep(cl, j, "sent", "sent").status_code == 200

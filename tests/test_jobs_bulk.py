"""Changing several ticked jobs at once (/api/jobs/bulk) and printing their roll sheets as one page."""

import pytest

from test_archive import client, sql

HOLD = {"reason": "Material", "waiting_on": "Dana", "note": "Ribbon"}


@pytest.fixture
def ids(jm):
    return [jm.job(n, ticket=str(40000 + n), qty=100)["job"]["id"] for n in range(1, 5)]


def bulk(jm, ids, action, **kw):
    r = client(jm).post("/api/jobs/bulk", json={"ids": ids, "action": action, "operator": "Sam", **kw})
    return r.status_code, r.get_json()


def one(jm, jid, cols):
    return tuple(sql(jm, f"SELECT {cols} FROM jobs WHERE id=?", (jid,))[0])


def log(jm, jid, kind):
    return [tuple(r) for r in sql(jm, "SELECT actor, message FROM activity WHERE job_id=? AND kind=? ORDER BY id DESC", (jid, kind))]


def test_hold_gives_each_job_the_reason_and_leaves_held_and_finished_jobs(jm, ids):
    first = {"reason": "Proof", "waiting_on": "Lee"}
    assert client(jm).patch(f"/api/jobs/{ids[1]}", json={"status": "On Hold", "hold": first}).status_code == 200
    sql(jm, "UPDATE jobs SET status='Complete', completed_at='2026-12-01 10:00:00' WHERE id=?", (ids[2],))
    code, d = bulk(jm, ids, "hold", hold=HOLD)
    assert code == 200 and d["changed"] == [ids[0], ids[3]]
    assert d["skipped"] == [{"id": ids[1], "why": "same"}, {"id": ids[2], "why": "finished"}]
    jobs = {j["id"]: j for j in client(jm).get("/api/jobs").get_json()["jobs"]}
    assert jobs[ids[0]]["status"] == "On Hold" and jobs[ids[0]]["hold"]["waiting_on"] == "Dana" and jobs[ids[0]]["hold"]["held_by"] == "Sam"
    assert jobs[ids[1]]["hold"]["reason"] == "Proof"
    assert one(jm, ids[2], "status, completed_at") == ("Complete", "2026-12-01 10:00:00")
    assert log(jm, ids[3], "status")[0] == ("Sam", "Acme 40004 set to On Hold: Material, waiting on Dana")
    # a job held this way resumes like any other
    assert client(jm).get(f"/api/jobs/{ids[0]}").get_json()["job"]["resume_to"] == "Pending"


def test_hold_needs_a_reason_and_then_changes_nothing(jm, ids):
    code, d = bulk(jm, ids, "hold", hold={"reason": "Material"})
    assert code == 400 and "waiting on" in d["error"]
    assert one(jm, ids[0], "status") == ("Pending",)


def test_due_date(jm, ids):
    bulk(jm, ids[:1], "due", due_date="2027-01-15")
    code, d = bulk(jm, ids[:2], "due", due_date="2027-01-15")
    assert code == 200 and d["changed"] == [ids[1]] and d["skipped"] == [{"id": ids[0], "why": "same"}]
    assert one(jm, ids[1], "due_date, status") == ("2027-01-15", "Pending") and one(jm, ids[2], "due_date")[0] != "2027-01-15"
    assert log(jm, ids[1], "edited")[0] == ("Sam", "Acme 40002: changed due date")


@pytest.mark.parametrize("bad", ["", "soon", "2027-02-30", "01/15/27", None, 5])
def test_a_due_date_that_is_no_date(jm, ids, bad):
    assert bulk(jm, ids, "due", due_date=bad)[0] == 400
    assert one(jm, ids[0], "due_date")[0] != bad or not bad


def test_priority_adds_to_the_end_in_the_order_given(jm, ids):
    c = client(jm)
    c.post("/api/priority", json={"action": "add", "job_id": ids[2]})
    stamp = c.get("/api/stamp").get_json()
    code, d = bulk(jm, [ids[3], ids[2], ids[0]], "priority")
    assert code == 200 and d["changed"] == [ids[3], ids[0]] and d["skipped"] == [{"id": ids[2], "why": "same"}]
    assert [j["id"] for j in c.get("/api/priority").get_json()["jobs"]] == [ids[2], ids[3], ids[0]]
    assert c.get("/api/stamp").get_json() != stamp, "other PCs would not notice"


def test_archived_and_deleted_jobs_are_skipped_and_an_id_counts_once(jm, ids):
    client(jm).post(f"/api/jobs/{ids[0]}/archive", json={})
    code, d = bulk(jm, [ids[0], 999999, ids[1], ids[1]], "due", due_date="2027-01-15")
    assert code == 200 and d["changed"] == [ids[1]]
    assert d["skipped"] == [{"id": ids[0], "why": "gone"}, {"id": 999999, "why": "gone"}]


def test_serials_and_rolls_are_not_touched(jm, ids):
    look = lambda: ([tuple(r) for r in sql(jm, "SELECT id, upc, start_serial, quantity, folder_path FROM jobs ORDER BY id")],
                    [tuple(r) for r in sql(jm, "SELECT * FROM job_rolls ORDER BY id")])
    before = look()
    bulk(jm, ids, "priority"); bulk(jm, ids, "due", due_date="2027-01-15"); bulk(jm, ids, "hold", hold=HOLD)
    assert look() == before


@pytest.mark.parametrize("bad", [None, [], ["1"], [True], [0], [2**63], "1", list(range(1, 502))])
def test_bad_ids(jm, bad):
    assert bulk(jm, bad, "priority")[0] == 400


def test_unknown_action(jm, ids):
    assert bulk(jm, ids, "complete")[0] == 400


def test_roll_sheets_print_as_one_page_each_on_its_own_paper(jm, ids):
    c = client(jm)
    html = c.get(f"/jobs/roll-sheets?ids={ids[2]},{ids[0]}&print=1").get_data(as_text=True)
    assert html.count('<div class="qc-sheet">') == 2 and html.count("window.print()") == 1
    assert html.count("<html") == html.count("</html>") == html.count("<body>") == html.count("</body>") == 1
    assert html.index("40003") < html.index("40001") and "break-before: page" in html
    alone = c.get(f"/jobs/{ids[0]}/roll-sheet").get_data(as_text=True)
    body = alone.partition("<body>")[2].rpartition("</body>")[0]
    assert body in html, "the sheet differs from the one printed from the job"
    assert "window.print" not in c.get(f"/jobs/roll-sheets?ids={ids[0]}").get_data(as_text=True)


def test_a_long_job_does_not_take_the_writing_lines_from_the_others():
    from source import load
    G = load("jobmanager.output.generators")
    roll = lambda n: {"roll_number": n, "quantity": 50}
    short, long = [roll(1)], [roll(n) for n in range(1, 2001)]
    assert G.qc_html({}, short)[1] and not G.qc_html({}, long)[1]
    assert ".write-in .lines span {" in G.qc_html_many([({}, long), ({}, short)])


def test_roll_sheets_leave_out_jobs_without_rolls(jm, ids):
    c = client(jm)
    special = c.post("/api/jobs/batch", json={"jobs": [{"customer": "Acme", "title": "Plain", "job_ticket": "50001"}]}).get_json()["results"][0]["job_id"]
    assert c.get(f"/jobs/roll-sheets?ids={special},{ids[0]}").get_data(as_text=True).count('<div class="qc-sheet">') == 1
    assert c.get(f"/jobs/roll-sheets?ids={special}").status_code == 404
    for bad in ("", "x", "1,x", "-1", "²", "9" * 30):
        assert c.get("/jobs/roll-sheets", query_string={"ids": bad}).status_code == 400, bad

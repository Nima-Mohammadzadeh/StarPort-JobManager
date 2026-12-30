"""Jobs on one PO (jobmanager/po_jobs.py): which jobs belong together, and what their totals count."""
import pytest
from test_archive import client, sql


@pytest.mark.parametrize("a, b", [("88213", "PO 88213"), ("PO# 88213", "p.o. 88213"), ("PO-88213", "#88213"), ("P.O. No. 88213", " 88213 "),
                                  ("ab  12", "AB 12")])
def test_the_same_po_typed_differently(jm, a, b):
    key = jm.app.POJOBS.po_key
    assert key(a) == key(b)


@pytest.mark.parametrize("a, b", [("88213", "088213"), ("88213", "88213-1"), ("POLY-1", "LY-1"), ("PO NORTH 1", "RTH 1"), ("12-34", "1234")])
def test_different_pos_stay_apart(jm, a, b):
    key = jm.app.POJOBS.po_key
    assert key(a) != key(b)


def _job(jm, n, po, customer="Acme", due="", qty=100):
    jid = jm.job(n, qty=qty)["job"]["id"]
    sql(jm, "UPDATE jobs SET po_number=?, customer=?, due_date=? WHERE id=?", (po, customer, due, jid))
    return jid


def _po(jm, jid):
    return client(jm).get(f"/api/jobs/{jid}").get_json()["job"]["po_jobs"]


def test_matches_on_po_and_customer(jm):
    a = _job(jm, 1, "88213")
    b = _job(jm, 2, "PO 88213", "ACME, Inc.")
    other = _job(jm, 3, "88213", "Contoso")
    _job(jm, 4, "88214")
    assert {j["id"] for j in _po(jm, a)["jobs"]} == {a, b} == {j["id"] for j in _po(jm, b)["jobs"]}
    assert _po(jm, other) is None
    assert _po(jm, b)["po"] == "88213"


@pytest.mark.parametrize("po", [None, "", "n/a", "TBD", "0", "PO TBD", "PO #"])
def test_no_real_po_number_joins_nothing(jm, po):
    a = _job(jm, 1, po)
    _job(jm, 2, po)
    assert _po(jm, a) is None


def test_a_blank_customer_is_not_everyone(jm):
    a, _ = _job(jm, 1, "88213", "---"), _job(jm, 2, "88213", "Acme")
    assert _po(jm, a) is None


def test_totals(jm):
    """100 labels + 2% = 102 a job, in rolls of 50, 50 and 2."""
    done, running, held, dropped, gone = (_job(jm, n, "88213", due=d) for n, d in
                                          enumerate(("2027-03-01", "1/12/27", "2027-01-08", "2028-01-01", ""), 1))
    sql(jm, "UPDATE job_rolls SET status='complete' WHERE job_id=?", (done,))
    sql(jm, "UPDATE jobs SET status='Complete', archived_at='2026-12-01 10:00:00' WHERE id=?", (done,))
    sql(jm, "UPDATE job_rolls SET status='verified' WHERE job_id=? AND roll_number=1", (running,))
    sql(jm, "UPDATE job_rolls SET status='running' WHERE job_id=? AND roll_number=2", (running,))
    sql(jm, "UPDATE jobs SET status='In Progress' WHERE id=?", (running,))
    r = client(jm).patch(f"/api/jobs/{held}", json={"status": "On Hold", "operator": "Sam", "hold": {"reason": "Material", "waiting_on": "Dana"}})
    assert r.status_code == 200
    sql(jm, "UPDATE jobs SET status='Cancelled' WHERE id=?", (dropped,))
    p = _po(jm, running)
    assert [j["id"] for j in p["jobs"]] == [held, running, gone, done, dropped]       # held first, then by due date
    assert (p["done"], p["total"], p["on_hold"], p["cancelled"]) == (1, 4, 1, 1)
    assert (p["labels_done"], p["labels"]) == (102 + 50, 4 * 102)
    assert (p["last_due"], p["no_due"]) == ("1/12/27", 1)                             # finished and cancelled jobs don't set it
    assert p["jobs"][0]["hold"] == {"reason": "Material", "waiting_on": "Dana"}
    assert [j["archived"] for j in p["jobs"]] == [False, False, False, True, False]


def test_a_finished_job_from_before_roll_tracking_counts_as_done(jm):
    a, old, left = _job(jm, 1, "88213"), _job(jm, 2, "88213"), _job(jm, 3, "88213")
    sql(jm, "DELETE FROM job_rolls WHERE job_id=?", (old,))
    sql(jm, "UPDATE jobs SET status='Complete' WHERE id IN (?, ?)", (old, left))
    sql(jm, "UPDATE job_rolls SET status='complete' WHERE job_id=? AND roll_number=1", (left,))     # finished with rolls left open
    want = {a: (0, 102), old: (102, 102), left: (50, 102)}
    assert {j["id"]: (j["labels_done"], j["labels"]) for j in _po(jm, a)["jobs"]} == want
    client(jm).get(f"/api/jobs/{old}")                  # opening it makes its rolls; the count stays
    assert {j["id"]: (j["labels_done"], j["labels"]) for j in _po(jm, a)["jobs"]} == want


def test_added_labels_count(jm):
    a, b = _job(jm, 1, "88213"), _job(jm, 2, "88213")
    r = client(jm).post(f"/api/jobs/{b}/additions", json={"quantity": 30, "reason": "Short", "added_by": "Sam"})
    assert r.status_code in (200, 201), r.get_json()
    assert _po(jm, a)["labels"] == 102 + client(jm).get(f"/api/jobs/{b}").get_json()["total_qty"]

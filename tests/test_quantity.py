"""A wrong quantity is stopped before a job, a folder or a serial is taken."""
import os

import pytest

import source

QTY = source.load("jobmanager.quantity")
UPC_AS_QTY = ["012345678905", 12345678905, "12345678905", "10012345678902", "001234567890", 12345678905.0]


@pytest.fixture
def c(jm):
    return jm.app.app.test_client()


def _body(jm, **kw):
    return {"customer": "Acme", "title": "Tag", "job_ticket": "Q1", "upc": jm.upc(1), "quantity": "100", "lpr": "5000", **kw}


def _taken(jm):
    """Everything a job takes: rows, serials, the last job number and the customer's folder."""
    with jm.db.connect() as conn:
        last = conn.execute("SELECT value FROM app_settings WHERE key='job_number_last'").fetchone()
        return (conn.execute("SELECT COUNT(*) FROM jobs").fetchone()[0], jm.SS.next_start(jm.upc(1)), last and last[0],
                os.path.isdir(os.path.join(jm.config.Z_DRIVE_BASE, "Acme")))


@pytest.mark.parametrize("value", UPC_AS_QTY, ids=repr)
def test_a_upc_is_not_a_quantity(value):
    assert "looks like a UPC" in QTY.problem(value, int(float(value)))


@pytest.mark.parametrize("value", ["1", "0000500", 100_000, 9_999_999])
def test_ordinary_numbers_pass(value):
    assert QTY.problem(value, int(value)) is None


def test_more_than_one_job_can_hold():
    assert "most is 9,999,999" in QTY.problem(10_000_000, 10_000_000)
    assert QTY.problem(10_000_000, 10_000_000, most=None) is None


@pytest.mark.parametrize("value", [*UPC_AS_QTY, "10000000"], ids=repr)
@pytest.mark.parametrize("special", [False, True])
def test_new_job_takes_nothing(jm, c, value, special):
    before = _taken(jm)
    kind = {"upc": "", "job_type": "special"} if special else {}
    r = c.post("/api/jobs", json=_body(jm, quantity=value, confirm_quantity=value, **kind))    # saying yes doesn't help
    assert r.status_code == 400 and "Nothing was created" in r.get_json()["error"]
    assert _taken(jm) == before


def test_a_large_job_is_asked_about_first(jm, c):
    c.post("/api/settings", json={"ask_above_labels": 1000})
    before = _taken(jm)
    r = c.post("/api/jobs", json=_body(jm, quantity="1200"))
    d = r.get_json()
    assert (r.status_code, d["large_quantity"], d["total"], d["ask_above"]) == (409, True, 1200, 1000)
    assert c.post("/api/jobs", json=_body(jm, quantity="1200", confirm_quantity="120")).status_code == 409, "a yes is for one quantity"
    assert _taken(jm) == before
    r = c.post("/api/jobs", json=_body(jm, quantity="1200", confirm_quantity="1200"))
    assert r.status_code == 201, r.get_json()
    assert r.get_json()["serial_alloc"]["start"] == before[1]


def test_the_limit_itself_is_not_asked_about_and_overage_counts(jm, c):
    c.post("/api/settings", json={"ask_above_labels": 1000})
    assert c.post("/api/jobs", json=_body(jm, quantity=1000)).status_code == 201
    r = c.post("/api/jobs", json=_body(jm, quantity=1000, overage_pct=5, job_ticket="Q2"))
    assert (r.status_code, r.get_json()["total"]) == (409, 1050)


def test_the_setting(jm, c):
    limit = lambda: c.get("/api/meta").get_json()["settings"]["ask_above_labels"]
    assert limit() == QTY.ASK_ABOVE == 500_000
    assert c.post("/api/settings", json={"ask_above_labels": "250000"}).status_code == 200 and limit() == 250_000
    for bad in ("abc", 0, True):
        assert c.post("/api/settings", json={"ask_above_labels": bad}).status_code == 400 and limit() == 250_000
    assert c.post("/api/settings", json={"ask_above_labels": ""}).status_code == 200 and limit() == 500_000


def test_batch_rows_are_checked_one_by_one(jm, c):
    c.post("/api/settings", json={"ask_above_labels": 1000})
    rows = [_body(jm, job_ticket="A", quantity="012345678905"), _body(jm, job_ticket="B", quantity="2000"),
            _body(jm, job_ticket="C", quantity="2000", confirm_quantity="2000"), _body(jm, job_ticket="D")]
    res = c.post("/api/jobs/batch", json={"jobs": rows}).get_json()["results"]
    assert [r["ok"] for r in res] == [False, False, True, True]
    assert "looks like a UPC" in res[0]["error"] and "more than usual" in res[1]["error"]


def test_the_other_places_that_take_serials(jm, c):
    job = jm.job(1)["job"]["id"]
    before = jm.SS.next_start(jm.upc(1))
    for url, body in (("/api/tools/database", {"mode": "new", "upc": jm.upc(1), "quantity": "012345678905", "note": "x", "operator": "Sam"}),
                      (f"/api/serials/{jm.upc(1)}", {"kind": "reserve", "qty": "001234567890", "note": "x", "operator": "Sam"}),
                      (f"/api/jobs/{job}/additions", {"quantity": "012345678905"})):
        r = c.post(url, json=body)
        assert r.status_code == 400 and "looks like a UPC" in r.get_json()["error"], url
    assert jm.SS.next_start(jm.upc(1)) == before


def test_adding_a_data_sheet_to_a_job(jm, c):
    r = c.post("/api/jobs", json={"customer": "CDO", "title": "Tag", "job_ticket": "S1", "job_type": "special"})
    r = c.post(f"/api/jobs/{r.get_json()['job']['id']}/data-sheet", json={"quantity": "012345678905", "lpr": 500, "operator": "Sam"})
    assert r.status_code == 400 and "looks like a UPC" in r.get_json()["error"]

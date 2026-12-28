"""Tools > Fill from ticket #: a copy of a job's details, never a change to it."""


import pytest


def _fill(jm, ticket):
    return jm.app.app.test_client().get("/api/tools/from-ticket", query_string={"ticket": ticket})


def test_returns_the_jobs_details_and_what_is_missing(jm):
    jm.job(5, qty=300, ticket="40121")
    d = _fill(jm, " 40121 ").get_json()
    f = d["fields"]
    assert (f["job_ticket"], f["customer"], f["quantity"], f["lpr"], f["overage_pct"]) == ("40121", "Acme", 300, 50, 2)
    assert f["upc"] == jm.upc(5) and f["start_serial"] and d["has_serials"]
    assert d["missing"] == ["label_size"] and d["added"] == 0


def test_changes_nothing(jm):
    jm.job(6, ticket="40122")
    before = jm.app.get_db()
    dump = lambda c: list(c.iterdump())
    was = dump(before)
    assert _fill(jm, "40122").status_code == 200
    assert dump(before) == was
    before.close()


def test_unknown_blank_and_cancelled(jm):
    job = jm.job(7, ticket="40123")["job"]
    jm.app.app.test_client().patch(f"/api/jobs/{job['id']}", json={"status": "Cancelled"})
    assert _fill(jm, "40123").status_code == 404
    r = _fill(jm, "99999")
    assert r.status_code == 404 and "99999" in r.get_json()["error"]
    assert _fill(jm, " ").status_code == 400


def test_says_when_labels_were_added_later(jm):
    job = jm.job(8, ticket="40124")["job"]
    body, code = jm.app.add_data(job["id"], {"quantity": 40, "operator": "Dana"})
    assert code in (200, 201), body
    assert _fill(jm, "40124").get_json()["added"] == 40


def test_a_job_without_serials(jm):
    body, code = jm.app.create_job({"customer": "Initech", "title": "Sample", "job_ticket": "S1", "job_type": "special", "quantity": 10, "lpr": 5})
    assert code == 201, body
    assert _fill(jm, "S1").get_json()["has_serials"] is False


@pytest.mark.parametrize("end", ["finished", "archived"])
def test_a_finished_or_archived_job_still_fills(jm, end):
    job = jm.job(9, ticket="40125")["job"]
    c = jm.app.app.test_client()
    if end == "finished":
        with jm.db.connect() as conn:                              # the API wants every roll done first
            conn.execute("UPDATE jobs SET status='Complete' WHERE id=?", (job["id"],))
            conn.commit()
    else:
        assert c.post(f"/api/jobs/{job['id']}/archive", json={}).status_code == 200
    d = _fill(jm, "40125").get_json()
    assert d["job_id"] == job["id"] and d["has_serials"] and d["archived"] is (end == "archived")
    assert d["status"] == ("Complete" if end == "finished" else "Pending")


def test_newest_job_wins_and_the_others_are_listed(jm):
    old, new = jm.job(10, ticket="40126")["job"], jm.job(11, ticket="X1")["job"]
    with jm.db.connect() as conn:                                  # two jobs on a ticket only come from old data
        conn.execute("UPDATE jobs SET job_ticket='40126' WHERE id=?", (new["id"],))
        conn.commit()
    d = _fill(jm, "40126").get_json()
    assert d["job_id"] == new["id"] and d["others"] == [old["job_number"]]


def test_the_database_for_a_filled_job_uses_its_recorded_range(jm):
    jm.job(12, qty=100, ticket="40127")
    d = _fill(jm, "40127").get_json()

    def allocations():
        with jm.db.connect() as conn:
            return [tuple(r) for r in conn.execute("SELECT * FROM serial_allocations ORDER BY id")]

    before = allocations()
    r = jm.app.app.test_client().post("/api/tools/database", json={"mode": "job", "job_id": d["job_id"]})
    start = d["fields"]["start_serial"]
    assert r.status_code == 200 and r.headers["X-Serial-Range"] == f"{start}-{start + 101}"        # 100 + 2%
    assert allocations() == before

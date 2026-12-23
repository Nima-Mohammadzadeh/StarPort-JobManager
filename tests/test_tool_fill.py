"""Tools > Fill from ticket #: a copy of a job's details, never a change to it."""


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

"""The quality problem log (jobmanager/quality.py): logging, finding it again for the next job, follow-ups, photos."""
import io
import sqlite3

import pytest

PNG = b"\x89PNG\r\n\x1a\n" + b"photo"


@pytest.fixture
def cl(jm):
    return jm.app.app.test_client()


def log(cl, code=200, **body):
    r = cl.post("/api/problems", json={"what": "Barcode too light", "operator": "Sam", **body})
    assert r.status_code == code, r.get_json()
    return r.get_json().get("problem") or r.get_json()["error"]


def change(cl, p, code=200, **body):
    r = cl.patch(f"/api/problems/{p['id']}", json={"rev": p["rev"], "operator": "Dana", **body})
    assert r.status_code == code, r.get_json()
    return r.get_json().get("problem") or r.get_json()["error"]


def earlier(cl, **q):
    d = cl.get("/api/problems/earlier", query_string=q).get_json()
    return [(p["what"], p["why"]) for p in d["problems"]]


def lines(cl):
    return [i for i in cl.get("/api/attention").get_json()["items"] if i["kind"] == "quality"]


def test_a_problem_keeps_its_job_and_everything_typed(jm, cl):
    job = jm.job(1)["job"]
    p = log(cl, job_id=job["id"], rolls="roll 2 and 1", serials="1 to 100", cause="Darkness", fix="Reprinted", next_time="Check darkness",
            owner="Sam", follow_up_by="2027-01-05", ref="fault:12")
    assert (p["ticket"], p["customer"], p["upc"], p["job_number"], p["rolls"]) == ("T1", "Acme", job["upc"], job["job_number"], "2, 1")
    assert (p["status"], p["owner"], p["follow_up_by"], p["ref"], p["created_by"]) == ("open", "Sam", "2027-01-05", "fault:12", "Sam")
    assert [x["id"] for x in cl.get(f"/api/jobs/{job['id']}").get_json()["problems"]["here"]] == [p["id"]]
    feed = cl.get("/api/activity").get_json()["items"][0]
    assert (feed["kind"], feed["actor"], feed["message"]) == ("quality", "Sam", "Acme T1 quality problem logged: Barcode too light")


def test_the_job_can_be_named_by_ticket_and_a_live_one_wins(jm, cl):
    old = jm.job(1, ticket="T9")["job"]
    cl.patch(f"/api/jobs/{old['id']}", json={"status": "Cancelled"})
    new = jm.job(2, ticket="T9")["job"]
    assert log(cl, job="t9")["job_number"] == new["job_number"]
    assert log(cl, job=old["job_number"].lower())["job_number"] == old["job_number"]
    assert log(cl, 404, job="nope") == "No job has that ticket."
    d = cl.get("/api/problems/job?job=T9").get_json()
    assert d["job"]["id"] == new["id"] and d["rolls"][0]["serial_start"] == cl.get(f"/api/jobs/{new['id']}").get_json()["rolls"][0]["serial_start"]


def test_a_problem_without_a_job_needs_the_customer(jm, cl):
    assert "customer" in log(cl, 400)
    p = log(cl, customer=" Old  Customer ", upc="012345678905", item_code="106-STK006E", rolls="77")
    assert (p["customer"], p["job_id"], p["rolls"]) == ("Old Customer", None, "77")


@pytest.mark.parametrize("body, words", [
    ({"what": " "}, "what went wrong"), ({"rolls": "four"}, "Type the rolls"), ({"rolls": "6-4"}, "Type the rolls"), ({"rolls": "0"}, "Type the rolls"),
    ({"rolls": "1-999999"}, "Type the rolls"), ({"rolls": "2-9"}, "no roll 4. Its rolls are 1 to 3"), ({"follow_up_by": "soon"}, "must be a date"),
    ({"status": "fixed", "cause": "x"}, "cause and the fix"), ({"status": "gone"}, "Unknown status"), ({"status": "removed"}, "Unknown status"),
    ({"cause": "x" * 1001}, "too long"), ({"cause": ["x"]}, "Send text"), ({"operator": ""}, "Enter your name")])
def test_what_cannot_be_saved_says_why(jm, cl, body, words):
    job = jm.job(1)["job"]["id"]                       # 102 labels, 50 a roll: 3 rolls
    assert words in log(cl, 400, job_id=job, **body)
    assert cl.get("/api/problems?status=all").get_json()["problems"] == []


def test_earlier_problems_rank_by_how_close_they_are(jm, cl):
    log(cl, what="code", customer="Other", item_code="106-STK006E")
    log(cl, what="customer", customer="ACME, Inc.")
    log(cl, what="both", customer="Acme", item_code="106-stk006e")
    log(cl, what="upc", customer="Someone else", upc="0012345678905")
    log(cl, what="none", customer="Someone else")
    new = {"customer": "Acme", "part": "106-STK006E", "upc": "012345678905"}
    assert earlier(cl, **new) == [("upc", "Same UPC"), ("both", "Same customer and item code"), ("customer", "Same customer")]
    assert cl.get("/api/problems/earlier", query_string=new).get_json()["total"] == 4
    assert earlier(cl, part="106-STK006E")[-1] == ("code", "Same item code")
    assert earlier(cl) == [] and earlier(cl, customer="Acm") == []       # nothing typed, or not the whole name yet


def test_a_job_shows_earlier_problems_from_other_jobs_only(jm, cl):
    a, b = jm.job(1)["job"]["id"], jm.job(2)["job"]["id"]
    p = log(cl, job_id=a)
    see = lambda j: [x["id"] for x in cl.get(f"/api/jobs/{j}").get_json()["problems"]["earlier"]["problems"]]
    assert see(a) == [] and see(b) == [p["id"]]
    p = change(cl, p, status="removed")
    assert see(b) == [] and earlier(cl, customer="Acme") == []
    change(cl, p, status="open")
    assert see(b) == [p["id"]]


def test_a_corrected_job_is_followed_and_a_deleted_one_is_still_named(jm, cl):
    job = jm.job(1)["job"]["id"]
    p = log(cl, job_id=job)
    cl.patch(f"/api/jobs/{job}", json={"customer": "Bravo", "job_ticket": "T77"})
    assert earlier(cl, customer="Bravo") and not earlier(cl, customer="Acme")
    cl.delete(f"/api/jobs/{job}")
    after = cl.get(f"/api/problems/{p['id']}").get_json()["problem"]
    assert after["job_id"] is None and after["customer"] == "Acme" and after["what"] == p["what"]
    assert change(cl, after, cause="Found later")["cause"] == "Found later"


def test_marking_fixed_and_opening_again(jm, cl):
    p = log(cl, job_id=jm.job(1)["job"]["id"])
    assert "cause and the fix" in change(cl, p, 400, status="fixed")
    p = change(cl, p, status="fixed", cause="Darkness", fix="Turned up")
    assert (p["status"], p["fixed_by"]) == ("fixed", "Dana") and p["fixed_at"]
    counts = cl.get("/api/problems").get_json()
    assert counts["problems"] == [] and counts["counts"] == {"open": 0, "fixed": 1, "removed": 0}
    p = change(cl, p, status="open")
    assert (p["status"], p["fixed_by"], p["fixed_at"]) == ("open", None, None)


def test_two_people_cannot_overwrite_each_other(jm, cl):
    p = log(cl, job_id=jm.job(1)["job"]["id"])
    change(cl, p, cause="Mine")
    assert change(cl, p, 409, cause="Theirs").startswith("Dana changed this while you had it open")
    assert cl.get(f"/api/problems/{p['id']}").get_json()["problem"]["cause"] == "Mine"


def test_search_looks_in_every_field(jm, cl):
    log(cl, job_id=jm.job(1)["job"]["id"], cause="Worn printhead")
    log(cl, customer="Bravo")
    found = lambda q: len(cl.get("/api/problems", query_string={"q": q}).get_json()["problems"])
    assert (found("printhead acme"), found("t1"), found("bravo"), found("printhead bravo"), found("")) == (1, 1, 1, 0, 2)


def test_needs_attention_when_the_date_comes_or_nobody_follows_up(jm, cl):
    job = jm.job(1)["job"]["id"]
    log(cl, job_id=job, owner="Sam", follow_up_by="2099-01-01")
    log(cl, job_id=job, owner="Sam")
    assert lines(cl) == []
    due = log(cl, job_id=job, what="Due", owner="Sam", follow_up_by="2026-01-05")
    log(cl, customer="Bravo", what="Nobody")
    assert {(i["text"], i["detail"]) for i in lines(cl)} == {("Due", "Acme · Sam to follow up by 01/05"), ("Nobody", "Bravo · Nobody is following up")}
    line = next(i for i in lines(cl) if i["text"] == "Due")
    assert line["action"] == {"type": "quality", "id": due["id"]}
    assert cl.post("/api/attention/hide", json={"key": line["key"], "mode": "change", "who": "Sam"}).status_code == 200
    assert [i["text"] for i in lines(cl)] == ["Nobody"]
    change(cl, due, status="fixed", cause="x", fix="y")
    assert [i["text"] for i in lines(cl)] == ["Nobody"]


def test_photos(jm, cl):
    p = log(cl, job_id=jm.job(1)["job"]["id"])
    add = lambda data, who="Sam": cl.post(f"/api/problems/{p['id']}/photos", data={"file": (io.BytesIO(data), "a.png"), "operator": who})
    r = add(PNG)
    assert r.status_code == 200, r.get_json()
    pic = r.get_json()["problem"]["photos"][0]
    got = cl.get(f"/problems/photo/{pic}")
    assert (got.data, got.mimetype, got.headers["X-Content-Type-Options"]) == (PNG, "image/png", "nosniff")
    assert "PNG, JPG" in add(b"<svg onload=alert(1)>").get_json()["error"]
    assert "larger" in add(PNG + b"0" * 5 * 1024 * 1024).get_json()["error"]
    assert add(PNG, "").status_code == 400
    assert cl.delete(f"/api/problems/photos/{pic}", json={"operator": "Sam"}).get_json()["problem"]["photos"] == []
    assert cl.get(f"/problems/photo/{pic}").status_code == 404
    assert cl.delete(f"/api/problems/photos/{pic}", json={"operator": "Sam"}).status_code == 404
    for _ in range(12):
        assert add(PNG).status_code == 200
    assert "12 photos" in add(PNG).get_json()["error"]


def test_logging_a_problem_never_touches_serials(jm, cl):
    job = jm.job(1)["job"]
    def serials():
        c = sqlite3.connect(jm.config.DB_PATH)
        try:
            return [c.execute(f"SELECT * FROM {t}").fetchall() for t in ("serial_allocations", "job_rolls", "sheet_serials", "jobs")]
        finally:
            c.close()
    before = serials()
    p = log(cl, job_id=job["id"], rolls="1", serials="1 to 50")
    change(cl, p, status="fixed", cause="x", fix="y")
    assert serials() == before


def test_restoring_an_older_backup_keeps_both_sides(jm, cl, tmp_path):
    """The backup's copy of a problem changed since loses to the one here, and a problem only the backup has comes back with its photo."""
    from jobmanager import quality as Q
    a, b = log(cl, customer="A", what="changed since"), log(cl, customer="B", what="only in the backup")
    cl.post(f"/api/problems/{b['id']}/photos", data={"file": (io.BytesIO(PNG), "a.png"), "operator": "Sam"})
    old = sqlite3.connect(tmp_path / "old.db"); old.row_factory = sqlite3.Row
    cur = sqlite3.connect(jm.config.DB_PATH); cur.row_factory = sqlite3.Row
    try:
        cur.backup(old)
        change(cl, a, cause="known now")
        cur.execute("DELETE FROM quality_photos"); cur.execute("DELETE FROM quality_problems WHERE id=?", (b["id"],))
        cur.execute("UPDATE sqlite_sequence SET seq=1 WHERE name='quality_problems'"); cur.commit()
        new = log(cl, customer="C", what="new here")              # takes the id the backup's problem has
        assert new["id"] == b["id"]
        for _ in range(2):                                        # and a second restore adds nothing twice
            Q.restore(cur, old)
            rows = {r["what"]: (r["cause"], r["photos"]) for r in Q.listing(old, "all")["problems"]}
            assert set(rows) == {"changed since", "only in the backup", "new here"}
            assert rows["changed since"][0] == "known now" and rows["new here"][1] == []
            assert [Q.photo(old, p)[1] for p in rows["only in the backup"][1]] == [PNG]
    finally:
        old.close(); cur.close()

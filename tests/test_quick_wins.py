"""Compressed responses, and bad input answered with a message instead of a server error."""
import gzip


def client(jm):
    return jm.app.app.test_client()


GZ = {"Accept-Encoding": "gzip, deflate"}


def test_main_page_and_job_list_are_gzipped_when_the_browser_accepts_it(jm):
    for n in range(3):
        jm.job(n)
    c = client(jm)
    plain = c.get("/")
    packed = c.get("/", headers=GZ)
    assert packed.headers["Content-Encoding"] == "gzip"
    assert "Accept-Encoding" in packed.headers["Vary"]
    assert gzip.decompress(packed.data) == plain.data
    assert len(packed.data) < len(plain.data) / 2
    jobs = c.get("/api/jobs?view=active", headers=GZ)
    assert jobs.headers["Content-Encoding"] == "gzip"
    assert len(__import__("json").loads(gzip.decompress(jobs.data))["jobs"]) == 3


def test_no_gzip_without_accept_encoding_or_for_small_answers(jm):
    c = client(jm)
    assert "Content-Encoding" not in c.get("/").headers
    assert "Content-Encoding" not in c.get("/api/stamp", headers=GZ).headers     # a few hundred bytes


def test_files_are_sent_as_they_are(jm):
    r = client(jm).post("/api/tools/database", headers=GZ, json={
        "mode": "new", "upc": jm.upc(7), "quantity": 100, "operator": "Sam", "note": "test"})
    assert r.status_code == 200, r.get_data(as_text=True)
    assert "Content-Encoding" not in r.headers
    assert r.headers["X-Serial-Range"]


def test_activity_rejects_bad_numbers_with_400(jm):
    c = client(jm)
    assert c.get("/api/activity?limit=abc").status_code == 400
    assert c.get("/api/activity?job_id=x").status_code == 400
    jm.job(1)
    assert c.get("/api/activity?limit=0").status_code == 200
    job_id = c.get("/api/jobs").get_json()["jobs"][0]["id"]
    items = c.get(f"/api/activity?job_id={job_id}").get_json()["items"]
    assert items and all(i["job_id"] == job_id for i in items)


def test_tools_database_bad_overage_takes_no_serials(jm):
    upc = jm.upc(8)
    c = client(jm)
    r = c.post("/api/tools/database", json={"mode": "new", "upc": upc, "quantity": 100,
                                            "overage_pct": "lots", "operator": "Sam", "note": "test"})
    assert r.status_code == 400 and "Overage" in r.get_json()["error"]
    r = c.post("/api/tools/database", json={"mode": "new", "upc": upc, "quantity": 100,
                                            "overage_pct": -5, "operator": "Sam", "note": "test"})
    assert r.status_code == 400
    with jm.db.connect() as conn:
        assert conn.execute("SELECT COUNT(*) FROM serial_allocations WHERE upc=?", (upc,)).fetchone()[0] == 0
    assert c.post("/api/tools/database", json={"mode": "job", "job_id": "abc"}).status_code == 400


def test_tools_print_pages_accept_a_bad_overage(jm):
    c = client(jm)
    assert c.get("/tools/roll-sheet?quantity=100&lpr=50&overage_pct=x").status_code == 200
    assert c.get("/tools/checklist?quantity=100&overage_pct=x").status_code == 200

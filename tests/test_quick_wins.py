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


def test_static_script_and_styles_are_gzipped_and_still_cache(jm):
    c = client(jm)
    for path in ("/static/js/app.js", "/static/css/app.css"):
        plain = c.get(path)
        assert plain.status_code == 200 and "Content-Encoding" not in plain.headers
        packed = c.get(path, headers=GZ)
        assert packed.status_code == 200
        assert packed.headers["Content-Encoding"] == "gzip"
        assert "Accept-Encoding" in packed.headers["Vary"]
        assert gzip.decompress(packed.data) == plain.data
        assert len(packed.data) < len(plain.data) / 2
        assert int(packed.headers["Content-Length"]) == len(packed.data)
        again = c.get(path, headers={**GZ, "If-None-Match": packed.headers["ETag"]})
        assert again.status_code == 304                 # the browser's copy is still good
        assert c.get(path, headers=GZ).data == packed.data   # second answer comes from the cache


def test_range_requests_for_static_files_are_not_compressed(jm):
    r = client(jm).get("/static/js/app.js", headers={**GZ, "Range": "bytes=0-99"})
    assert r.status_code == 206 and len(r.data) == 100
    assert "Content-Encoding" not in r.headers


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


# ── Complete with rolls that are not done ─────────────────────────────────────
def _rolls(jm, jid):
    with jm.db.connect() as conn:
        return {r["roll_number"]: dict(r) for r in conn.execute("SELECT * FROM job_rolls WHERE job_id=?", (jid,))}


def test_complete_with_open_rolls_asks_first_and_changes_nothing(jm):
    jid = jm.job(1, qty=200)["job"]["id"]                      # 204 labels at 50 per roll: 5 rolls
    c = client(jm)
    c.post(f"/api/jobs/{jid}/rolls/1", json={"status": "running", "operator": "Sam"})
    c.post(f"/api/jobs/{jid}/rolls/1", json={"status": "complete", "operator": "Sam"})
    r = c.patch(f"/api/jobs/{jid}", json={"status": "Complete", "operator": "Sam"})
    assert r.status_code == 409
    body = r.get_json()
    assert body["problem"] == "open_rolls" and body["open_rolls"] == [2, 3, 4, 5]
    assert c.get(f"/api/jobs/{jid}").get_json()["job"]["status"] != "Complete"
    assert [x["status"] for x in _rolls(jm, jid).values()].count("complete") == 1


def test_complete_with_finish_rolls_marks_the_rest_done(jm):
    jid = jm.job(2, qty=200)["job"]["id"]
    c = client(jm)
    r = c.patch(f"/api/jobs/{jid}", json={"status": "Complete", "operator": "Priya", "finish_rolls": True})
    assert r.status_code == 200 and r.get_json()["rolls_finished"] == 5
    rolls = _rolls(jm, jid)
    assert all(x["status"] == "complete" and x["completed_by"] == "Priya" for x in rolls.values())
    acts = c.get(f"/api/activity?job_id={jid}").get_json()["items"]
    assert any("1–5 marked done" in a["message"] for a in acts)


def test_complete_with_all_rolls_done_needs_no_question(jm):
    jid = jm.job(3, qty=40)["job"]["id"]                      # one roll
    c = client(jm)
    c.post(f"/api/jobs/{jid}/rolls/1", json={"status": "running", "operator": "Sam"})
    c.post(f"/api/jobs/{jid}/rolls/1", json={"status": "complete", "operator": "Sam"})
    r = c.patch(f"/api/jobs/{jid}", json={"status": "Complete", "operator": "Sam"})
    assert r.status_code == 200 and r.get_json()["rolls_finished"] == 0


# ── Tools: Fill from ticket # ─────────────────────────────────────────────────
def test_fill_from_ticket_returns_a_copy_of_the_job(jm):
    jm.job(5, qty=300, ticket="40121")
    r = client(jm).get("/api/tools/from-ticket?ticket= 40121 ")
    assert r.status_code == 200
    d = r.get_json()
    f = d["fields"]
    assert f["job_ticket"] == "40121" and f["customer"] == "Acme" and f["quantity"] == 300 and f["lpr"] == 50
    assert f["upc"] == jm.upc(5) and f["start_serial"] and d["has_serials"] and d["missing"] == ["label_size"]


def test_fill_from_ticket_is_read_only(jm):
    job = jm.job(6, ticket="40122")["job"]
    c = client(jm)
    before = c.get(f"/api/jobs/{job['id']}").get_json()["job"]
    acts = len(c.get("/api/activity?limit=200").get_json()["items"])
    c.get("/api/tools/from-ticket?ticket=40122")
    assert c.get(f"/api/jobs/{job['id']}").get_json()["job"]["updated_at"] == before["updated_at"]
    assert len(c.get("/api/activity?limit=200").get_json()["items"]) == acts


def test_fill_from_ticket_unknown_or_blank(jm):
    c = client(jm)
    r = c.get("/api/tools/from-ticket?ticket=99999")
    assert r.status_code == 404 and r.get_json()["problem"] == "not_found" and "99999" in r.get_json()["error"]
    assert c.get("/api/tools/from-ticket?ticket=").status_code == 400


def test_fill_from_ticket_ignores_cancelled_jobs(jm):
    job = jm.job(7, ticket="40123")["job"]
    client(jm).patch(f"/api/jobs/{job['id']}", json={"status": "Cancelled"})
    assert client(jm).get("/api/tools/from-ticket?ticket=40123").status_code == 404


def test_edit_logs_only_real_changes(jm):
    jid = jm.job(9)["job"]["id"]
    c = client(jm)
    c.patch(f"/api/jobs/{jid}", json={"notes": "Keep lots separate"})
    n = len(c.get(f"/api/activity?job_id={jid}").get_json()["items"])
    c.patch(f"/api/jobs/{jid}", json={"notes": "  Keep lots separate  ", "customer": "Acme "})   # only spaces differ
    assert len(c.get(f"/api/activity?job_id={jid}").get_json()["items"]) == n
    c.patch(f"/api/jobs/{jid}", json={"notes": "Keep lots apart"})
    items = c.get(f"/api/activity?job_id={jid}").get_json()["items"]
    assert len(items) == n + 1 and items[0]["message"].endswith("changed notes")


WRONG_BODIES = ("x", 5, True, [], ["x"], {}, {k: True for k in ("operator", "note", "body", "name", "text", "upc")},
                {k: ["x"] for k in ("operator", "note", "body", "name", "text", "upc")})


def test_no_route_answers_a_wrong_body_with_a_server_error(jm):
    """Every POST, PUT and PATCH route, sent things it doesn't expect: a message, never "Server error"."""
    jm.job(1)
    c = client(jm)
    # these start work, need a file, or go to the Proof Library (not running here: it answers "unavailable")
    skip = ("backup", "import", "open-folder", "/proofs/")
    failed = []
    for rule in jm.app.app.url_map.iter_rules():
        if any(s in rule.rule for s in skip):
            continue
        url = rule.rule
        for arg in rule.arguments:
            url = url.replace(f"<int:{arg}>", "1").replace(f"<path:{arg}>", "1").replace(f"<{arg}>", "1")
        for method in rule.methods & {"POST", "PUT", "PATCH"}:
            for body in WRONG_BODIES:
                r = c.open(url, method=method, json=body)
                if r.status_code >= 500:
                    failed.append((method, rule.rule, str(body)[:40], r.get_data(as_text=True)[:120]))
    assert not failed, failed


def test_the_app_asks_in_its_own_window(jm):
    """The browser's confirm and prompt boxes ignore the theme and block the page: use ask()."""
    import re
    js = client(jm).get("/static/js/app.js").get_data(as_text=True)
    assert not re.search(r"(?<![\w.])(confirm|prompt)\(", js)

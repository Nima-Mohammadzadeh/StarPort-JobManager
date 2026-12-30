"""First run of an item (first_run.py): a second person looks at the first label when it is new here, or changed."""
import pytest

ANSWER = {"location": "Shelf", "proof": "No proof needed", "template": "Made a new template"}


@pytest.fixture
def cl(jm):
    jm.app.READY_NEW_JOBS = True
    jm.first_runs(True)
    return jm.app.app.test_client()


def _new(jm, ticket="T1", **more):
    res, code = jm.app.create_job({"customer": "Acme", "title": "Item", "job_ticket": ticket, "upc": jm.upc(1), "quantity": 100, "lpr": 50, "overage_pct": 2,
                                   "label_size": '2" x 1"', "inlay_type": "Dogbone", "ribbon": "R110", **more})
    assert code == 201, res
    return res["job"]["id"]


def _job(cl, jid):
    return cl.get(f"/api/jobs/{jid}").get_json()["job"]


def _line(cl, jid, key="first"):
    return next((l for l in _job(cl, jid)["ready"]["lines"] if l["key"] == key), None)


def _tick(cl, jid, line, answer=None, who="Sam", done=True):
    return cl.post(f"/api/jobs/{jid}/ready", json={"line": line, "answer": answer, "operator": who, "done": done})


def _close_six(cl, jid, who="Sam"):
    for l in _job(cl, jid)["ready"]["lines"]:
        if not l["done"] and l["key"] not in ("first", "layout"):
            a = cl.get(f"/api/jobs/{jid}").get_json()["rolls"][0]["epc_start"][-5:] if l["input"] else ANSWER.get(l["key"])
            r = _tick(cl, jid, l["key"], a, who)
            assert r.status_code == 200, r.get_json()


def _sql(jm, q, args=()):
    c = jm.app.get_db(); c.execute(q, args); c.commit(); c.close()


def _ran(jm, cl, ticket="OLD", **more):
    """A finished job, as if from before the checklist."""
    jm.app.READY_NEW_JOBS = False
    jid = _new(jm, ticket, **more)
    jm.app.READY_NEW_JOBS = True
    assert cl.patch(f"/api/jobs/{jid}", json={"status": "Complete", "finish_rolls": True}).status_code == 200
    return jid


def _why(cl, jid):
    return _job(cl, jid)["ready"].get("first")


def test_a_new_item_cannot_start_until_someone_else_looked(jm, cl):
    jid = _new(jm)
    f = _why(cl, jid)
    assert f["kind"] == "new" and f["text"] == "This item was not found in Job Manager for Acme"
    _close_six(cl, jid)
    r = cl.post(f"/api/jobs/{jid}/rolls/1", json={"status": "running", "operator": "Sam"})
    assert r.status_code == 409 and r.get_json()["error"].endswith("Still open: First label.")
    assert _tick(cl, jid, "first", "Kim").status_code == 200
    l = _line(cl, jid)
    assert l["done"] and l["by"] == "Kim" and l["answer"] == 'Looks right: 2.00 x 1.00, Dogbone'
    assert cl.post(f"/api/jobs/{jid}/rolls/1", json={"status": "running", "operator": "Sam"}).status_code == 200
    v = _job(cl, jid)["ready"]
    assert v["state"] == "passed" and (v["done"], v["total"]) == (7, 7) and "first" not in v and v["lines"][-1]["by"] == "Kim"
    c = jm.app.get_db()
    log = [r[0] for r in c.execute("SELECT message FROM activity WHERE kind='ready'")]; c.close()
    assert "First label checked by Kim (first run. This item was not found in Job Manager for Acme)" in log[-1]


def test_who_may_look(jm, cl):
    jid = _new(jm)
    assert "Close Encoding first" in _tick(cl, jid, "first", "Kim").get_json()["error"]
    _close_six(cl, jid)
    for name in (None, "", "  ", 5, ["Kim"]):
        assert _tick(cl, jid, "first", name).status_code == 400, name
    assert "Sam printed this label" in _tick(cl, jid, "first", " sam ").get_json()["error"]
    assert "Sam printed this label" in _tick(cl, jid, "first", "Sam", who="Kim").get_json()["error"]
    assert _tick(cl, jid, "first", "Kim", who="Kim").status_code == 200        # the second person on their own PC


def test_qa_checks_for_someone_working_alone(jm, cl):
    jid = _new(jm)
    _close_six(cl, jid)
    assert "or QA looks" in _line(cl, jid)["detail"]
    assert _tick(cl, jid, "first", "QA").status_code == 200
    assert _line(cl, jid)["by"] == "QA"
    c = jm.app.get_db()
    assert "First label checked by QA" in c.execute("SELECT message FROM activity ORDER BY id DESC").fetchone()[0]; c.close()


def test_a_job_with_no_serials_needs_someone_other_than_you(jm, cl):
    jid = _new(jm, upc="", job_type="special")
    assert "other than you" in _tick(cl, jid, "first", "SAM").get_json()["error"]
    assert _tick(cl, jid, "first", "Kim").status_code == 200


def test_another_sample_or_another_detail_asks_again(jm, cl):
    jid = _new(jm)
    _close_six(cl, jid); _tick(cl, jid, "first", "Kim")
    assert _tick(cl, jid, "encoding", done=False).status_code == 200
    assert not _line(cl, jid)["done"]
    _close_six(cl, jid)
    assert not _line(cl, jid)["done"]
    _tick(cl, jid, "first", "Kim")
    cl.patch(f"/api/jobs/{jid}", json={"notes": "x"})
    assert _line(cl, jid)["done"]
    cl.patch(f"/api/jobs/{jid}", json={"inlay_type": "Monza R6"})
    assert not _line(cl, jid)["done"]
    _tick(cl, jid, "first", "Kim")
    _sql(jm, "UPDATE jobs SET proof_pf='PF-9' WHERE id=?", (jid,))
    assert not _line(cl, jid)["done"]
    _tick(cl, jid, "first", "Kim")
    assert _tick(cl, jid, "first", done=False).status_code == 200 and not _line(cl, jid)["done"]


def test_an_item_that_ran_the_same_way_asks_nothing(jm, cl):
    _ran(jm, cl)
    jid = _new(jm, label_size="2 x 1")
    assert _why(cl, jid) is None and _line(cl, jid) is None and _job(cl, jid)["ready"]["total"] == 6
    assert "ran before" in _tick(cl, jid, "first", "Kim").get_json()["error"]
    _close_six(cl, jid)
    assert cl.patch(f"/api/jobs/{jid}", json={"status": "In Progress"}).status_code == 200


@pytest.mark.parametrize("was,now,text", [
    ({}, {"inlay_type": "Monza R6"}, "The inlay is Monza R6, it was Dogbone on OLD"),
    ({}, {"label_size": '3" x 1"'}, "The size is 3.00 x 1.00, it was 2.00 x 1.00 on OLD"),
    ({"inlay_type": ""}, {"inlay_type": "Monza R6"}, None),                    # old jobs may lack details
    ({"label_size": ""}, {}, None)])
def test_changed_since_last_time(jm, cl, was, now, text):
    _ran(jm, cl, **was)
    f = _why(cl, _new(jm, **now))
    assert (f and f["text"]) == text and (f is None or f["kind"] == "changed")


def test_a_changed_proof(jm, cl):
    old = _ran(jm, cl)
    jid = _new(jm)
    _sql(jm, "UPDATE jobs SET proof_pf='PF-2' WHERE id=?", (jid,))
    assert _why(cl, jid) is None                                              # the old job's proof isn't known
    _sql(jm, "UPDATE jobs SET proof_pf='PF-1' WHERE id=?", (old,))
    assert _why(cl, jid)["text"] == "The proof is PF-2, it was PF-1 on OLD"
    _sql(jm, "INSERT INTO proofs (id, customer, kind, item, created_at, updated_at) VALUES (1,'Acme','upc','1','x','x')")
    for n in (1, 2):
        _sql(jm, "INSERT INTO proof_versions (proof_id, n, pf_number, state, source, created_at) VALUES (1,?,?,'approved','x','x')", (n, f"PF-{n}"))
    assert _why(cl, jid)["text"] == "The proof is v2, it was v1 on OLD"


def test_the_last_job_counts_not_an_older_one(jm, cl):
    a, b = _ran(jm, cl, "A", inlay_type="Monza R6"), _ran(jm, cl, "B")
    _sql(jm, "UPDATE jobs SET completed_at='2026-01-01 08:00:00' WHERE id=?", (a,))
    _sql(jm, "UPDATE jobs SET completed_at='2026-02-01 08:00:00' WHERE id=?", (b,))
    assert _why(cl, _new(jm)) is None
    assert _why(cl, _new(jm, "T2", inlay_type="Monza R6"))["text"].endswith("it was Dogbone on B")


def test_what_counts_as_having_run(jm, cl):
    jid = _new(jm)
    old = _ran(jm, cl)
    assert _why(cl, jid) is None
    _sql(jm, "UPDATE jobs SET archived_at='2026-01-01' WHERE id=?", (old,))
    assert _why(cl, jid) is None                                              # archived still counts
    _sql(jm, "UPDATE jobs SET status='Cancelled' WHERE id=?", (old,))
    assert _why(cl, jid)["kind"] == "new"
    _sql(jm, "UPDATE jobs SET status='In Progress' WHERE id=?", (old,))
    assert _why(cl, jid) is None                                              # it has finished rolls
    _sql(jm, "UPDATE job_rolls SET status='pending' WHERE job_id=?", (old,))
    assert _why(cl, jid)["kind"] == "new"
    _sql(jm, "UPDATE jobs SET status='Complete', customer='ACME, Inc.', upc='00' || upc WHERE id=?", (old,))
    assert _why(cl, jid) is None                                              # the same customer and UPC, spelled otherwise
    _sql(jm, "UPDATE jobs SET customer='Globex' WHERE id=?", (old,))
    assert _why(cl, jid)["kind"] == "new"


def test_items_without_a_upc(jm, cl):
    sp = {"upc": "", "job_type": "special"}
    _ran(jm, cl, title="Gift box seal", **sp)
    assert _why(cl, _new(jm, "T1", title="gift  box SEAL", **sp)) is None
    assert _why(cl, _new(jm, "T2", title="Tray tag", **sp))["kind"] == "new"
    assert _why(cl, _new(jm, "T3", title="Gift box seal"))["kind"] == "new"    # this one has a UPC
    _ran(jm, cl, "OLD2", customer="CDO", title="PO 1", data_sheet="cdo_seq", **sp)
    assert _why(cl, _new(jm, "T4", customer="CDO", title="PO 2", data_sheet="cdo_seq", **sp)) is None


def test_lists_say_it_and_the_switch_turns_it_off(jm, cl):
    jid = _new(jm)
    for url in ("/api/jobs", "/api/floor", "/api/rewind/jobs"):
        r = cl.get(url).get_json()["jobs"][0]["ready"]
        assert r["total"] == 7 and r["first"]["kind"] == "new" and not r["first"]["done"], url
    assert cl.post("/api/settings", json={"first_run_checks": False}).get_json()["settings"]["first_run_checks"] is False
    assert _job(cl, jid)["ready"]["total"] == 6 and cl.get("/api/jobs").get_json()["jobs"][0]["ready"] == {"done": 1, "total": 6}
    _sql(jm, "DELETE FROM app_settings WHERE key='first_run_checks'")
    assert jm.app.get_settings()["first_run_checks"] is True and _line(cl, jid)


def test_a_tick_nobody_needed_is_not_kept(jm, cl):
    jid = _new(jm)
    _close_six(cl, jid); _tick(cl, jid, "first", "Kim")
    _ran(jm, cl)                                                              # the same item was finished in the meantime
    assert cl.patch(f"/api/jobs/{jid}", json={"status": "In Progress"}).status_code == 200
    assert _job(cl, jid)["ready"]["total"] == 6

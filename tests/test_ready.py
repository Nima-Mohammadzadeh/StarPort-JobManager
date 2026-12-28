"""Ready to run checklist (ready.py): a new job can't start until its six lines are closed."""
import io
import os
import sqlite3

import pytest

LINES = ["material", "location", "proof", "layout", "encoding", "template"]
ANSWER = {"location": "Shelf", "proof": "No proof needed", "template": "Made a new template"}
STARTS = [("patch", "", {"status": "In Progress"}), ("patch", "", {"status": "Complete", "finish_rolls": True}),
          ("post", "/rolls/1", {"status": "running"}), ("post", "/rolls/1", {"status": "paused"}), ("post", "/rolls/1", {"status": "complete"}),
          ("post", "/rolls/1/printer", {"printer": "P1"}), ("post", "/rolls/bulk", {"roll_numbers": [1, 2], "status": "complete"}),
          ("post", "/rolls/bulk", {"roll_numbers": [1], "status": "running", "hold_ok": True}), ("post", "/rolls/done-through", {"roll_number": 2})]


@pytest.fixture
def cl(jm):
    jm.app.READY_NEW_JOBS = True
    return jm.app.app.test_client()


def _new(jm, **more):
    body = {"customer": "Acme", "title": "Item", "job_ticket": "T1", "upc": jm.upc(1), "quantity": 100, "lpr": 50, "overage_pct": 2,
            "label_size": '2" x 1"', "inlay_type": "Dogbone", "ribbon": "R110", **more}
    res, code = jm.app.create_job(body)
    assert code == 201, res
    return res["job"]["id"]


def _sample(cl, jid):
    """The last 5 of the job's first EPC, as read off a printed sample."""
    return cl.get(f"/api/jobs/{jid}").get_json()["rolls"][0]["epc_start"][-5:]


def _tick(cl, jid, line, answer=None, done=True, who="Sam"):
    if line == "encoding" and answer is None and done:
        answer = _sample(cl, jid)
    return cl.post(f"/api/jobs/{jid}/ready", json={"line": line, "answer": answer or ANSWER.get(line), "done": done, "operator": who})


def _close(cl, jid, skip=()):
    for l in LINES:
        if l != "layout" and l not in skip and not _line(cl, jid, l)["done"]:
            assert _tick(cl, jid, l).status_code == 200, l


def _job(cl, jid):
    return cl.get(f"/api/jobs/{jid}").get_json()["job"]


def _line(cl, jid, key):
    return next(l for l in _job(cl, jid)["ready"]["lines"] if l["key"] == key)


def _patch(cl, jid, **body):
    return cl.patch(f"/api/jobs/{jid}", json={"operator": "Sam", **body})


def _rows(jm, q, args=()):
    c = jm.app.get_db()
    try:
        return [dict(r) for r in c.execute(q, args)]
    finally:
        c.close()


def _sql(jm, q, args=()):
    c = jm.app.get_db(); c.execute(q, args); c.commit(); c.close()


def _log(jm):
    return [r["message"] for r in _rows(jm, "SELECT message FROM activity ORDER BY id")]


# ---------------------------------------------------------------- the lines
def test_a_new_job_has_six_lines_and_the_app_fills_in_layout(jm, cl):
    r = _job(cl, _new(jm))["ready"]
    assert [l["key"] for l in r["lines"]] == LINES
    assert r["state"] == "open" and (r["done"], r["total"]) == (1, 6)
    by = {l["key"]: l for l in r["lines"]}
    assert by["layout"]["by_app"] and "Dogbone" in by["layout"]["detail"]
    assert by["material"]["detail"] == "No stock number set. Needs 102 labels" and "26,000,000,001 to 26,000,000,102" in by["encoding"]["detail"]


def test_material_counted_names_the_stock(jm, cl):
    jid = _new(jm, part_number=" 106-STK018CWE ")
    assert _line(cl, jid, "material")["detail"] == "Stock 106-STK018CWE. Needs 102 labels"
    _patch(cl, jid, part_number="106-STK051WWRE")
    assert _line(cl, jid, "material")["detail"].startswith("Stock 106-STK051WWRE.")


def test_encoding_is_checked_against_the_printed_sample(jm, cl):
    jid = _new(jm)
    from jobmanager.output.generators import generate_epc
    good = generate_epc(jm.upc(1), 26000000060)
    l = _line(cl, jid, "encoding")
    assert l["input"] and l["options"] is None and "last 5" in l["detail"] and "26,000,000,001 to 26,000,000,102" in l["detail"]
    for bad in (generate_epc(jm.upc(1), 26000000103)[-5:], generate_epc(jm.upc(2), 26000000060), "ZZZZZ", good[-4:], ""):
        x = _tick(cl, jid, "encoding", bad)
        assert x.status_code == 400 and not _line(cl, jid, "encoding")["done"], bad
    assert "not in this job" in _tick(cl, jid, "encoding", "00000").get_json()["error"]
    assert _tick(cl, jid, "encoding", " " + good[-5:].lower()).status_code == 200
    l = _line(cl, jid, "encoding")
    assert l["done"] and l["by"] == "Sam" and l["answer"] == f"Sample {good[-5:]}: serial 26,000,000,060, roll 2"
    assert l["detail"] == "Serials 26,000,000,001 to 26,000,000,102"           # no longer asks for the sample
    assert "Encoding checked" in _log(jm)[-1] and good[-5:] in _log(jm)[-1]
    _tick(cl, jid, "encoding", done=False)
    assert _tick(cl, jid, "encoding", good).status_code == 200               # a scanner types the whole EPC


def test_a_go2_sample_is_looked_up_in_the_data_file(jm, cl):
    import os
    from jobmanager.output.generators import read_go2_epcs
    jid = _new(jm, customer="GO2", job_type="special", upc="", data_sheet="go2_rand", quantity=40, lpr=20)
    folder = _job(cl, jid)["folder_path"]
    epcs = read_go2_epcs(folder)
    tails = {e[-5:] for e in epcs}
    miss = next(f"{n:05X}" for n in range(16 ** 5) if f"{n:05X}" not in tails)
    assert len(epcs) >= 40 and "not in this job" in _tick(cl, jid, "encoding", miss).get_json()["error"]
    data = os.path.join(folder, "Data"); os.rename(data, data + "_away")
    assert "can't be read" in _tick(cl, jid, "encoding", sorted(tails)[0]).get_json()["error"]
    os.rename(data + "_away", data)
    assert _tick(cl, jid, "encoding", sorted(tails)[0]).status_code == 200
    assert _line(cl, jid, "encoding")["answer"] == f"Sample {sorted(tails)[0]}: in the job's data file"


def test_a_radius_tick_from_before_it_was_removed_does_no_harm(jm, cl):
    jid = _new(jm)
    _sql(jm, "INSERT INTO job_ready (job_id, line, done_by, done_at) VALUES (?, 'radius', 'Sam', '2026-12-21 09:00:00')", (jid,))
    v = _job(cl, jid)["ready"]
    assert (v["done"], v["total"]) == (1, 6) and _tick(cl, jid, "radius").status_code == 400
    _close(cl, jid)
    assert _patch(cl, jid, status="In Progress").status_code == 200


@pytest.mark.parametrize("line", [l for l in LINES if l != "layout"])
def test_a_person_closes_and_opens_a_line(jm, cl, line):
    jid = _new(jm)
    r = _tick(cl, jid, line)
    assert r.status_code == 200 and r.get_json()["ready"]["done"] == 2
    l = _line(cl, jid, line)
    assert l["done"] and l["by"] == "Sam" and l["at"] and not l["by_app"] and (line == "encoding" or l["answer"] == ANSWER.get(line))
    assert "checked" in _log(jm)[-1]
    assert _tick(cl, jid, line, done=False).status_code == 200
    assert not _line(cl, jid, line)["done"] and "unchecked" in _log(jm)[-1]


@pytest.mark.parametrize("body", [{"line": "material"}, {"line": "material", "operator": "  "}, {"line": "lunch", "operator": "Sam"},
                                  {"line": None, "operator": "Sam"}, {"line": ["material"], "operator": "Sam"}, {"line": "location", "operator": "Sam"},
                                  {"line": "location", "answer": "Roof", "operator": "Sam"}, {"line": "encoding", "answer": ["Locked"], "operator": "Sam"}, {"line": "encoding", "answer": "Permalock", "operator": "Sam"}, {"line": "encoding", "operator": "Sam"},
                                  {"line": "proof", "answer": "Skip", "operator": "Sam"}, {"line": "layout", "operator": "Sam"}, {}])
def test_bad_ticks_are_refused(jm, cl, body):
    jid = _new(jm)
    assert cl.post(f"/api/jobs/{jid}/ready", json=body).status_code == 400
    assert _job(cl, jid)["ready"]["done"] == 1


@pytest.mark.parametrize("field,word", [("label_size", "label size"), ("inlay_type", "inlay")])
def test_layout_needs_size_and_inlay(jm, cl, field, word):
    jid = _new(jm, **{field: ""})
    l = _line(cl, jid, "layout")
    assert not l["done"] and l["detail"] == f"Missing: {word}"
    _patch(cl, jid, **{field: '2" x 1"' if field == "label_size" else "Dogbone"})
    assert _line(cl, jid, "layout")["done"]
    _patch(cl, jid, **{field: ""})
    assert not _line(cl, jid, "layout")["done"]


def test_layout_does_not_need_a_ribbon(jm, cl):
    l = _line(cl, _new(jm, ribbon=""), "layout")
    assert l["done"] and l["detail"] == '2" x 1", Dogbone, no ribbon set'


def test_a_copied_template_closes_its_line(jm, cl):
    jid = _new(jm)
    _sql(jm, "UPDATE jobs SET template_path='x.btw' WHERE id=?", (jid,))
    assert _line(cl, jid, "template")["by_app"]
    assert _tick(cl, jid, "template").status_code == 400


def test_an_uploaded_file_does_not_close_the_proof_line(jm, cl):
    jid = _new(jm)
    assert _job(cl, jid)["proof_status"] == "missing"
    cl.post(f"/api/jobs/{jid}/upload", data={"folder": "Proof", "files": (io.BytesIO(b"x"), "art.pdf")}, content_type="multipart/form-data")
    l = _line(cl, jid, "proof")
    assert _job(cl, jid)["proof_status"] == "added" and not l["done"] and "Is it the approved proof?" in l["detail"]


def test_find_proof(jm, cl, monkeypatch):
    jid, calls = _new(jm), []
    out = {"found": False, "proof_id": None, "color": "", "file": None, "printed": False, "warnings": ["not in the registry"]}
    monkeypatch.setattr(jm.app.PROOFS, "attach", lambda *a, **k: calls.append(k) or dict(out))
    r = cl.post(f"/api/jobs/{jid}/proof")
    assert r.status_code == 404 and "not in the registry" in r.get_json()["error"] and not _line(cl, jid, "proof")["done"]
    out.update(found=True, status="found", proof_id="PF-1", file="a.pdf", warnings=[])
    assert cl.post(f"/api/jobs/{jid}/proof").status_code == 200
    assert _line(cl, jid, "proof")["by_app"] and all(k["print_it"] is False for k in calls)


@pytest.mark.parametrize("status,done", [("found", True), ("revising", True), ("missing", False), ("unapproved", False), (None, False)])
def test_proof_states(jm, cl, status, done):
    jid = _new(jm)
    _sql(jm, "UPDATE jobs SET proof_status=? WHERE id=?", (status, jid))
    assert _line(cl, jid, "proof")["done"] is done


# ---------------------------------------------------------------- blocking
@pytest.mark.parametrize("how,url,body", STARTS)
def test_every_start_is_refused_with_one_line_open(jm, cl, how, url, body):
    jid = _new(jm)
    _close(cl, jid, skip=("encoding",))
    r = getattr(cl, how)(f"/api/jobs/{jid}{url}", json={"operator": "Sam", **body})
    d = r.get_json()
    assert r.status_code == 409 and d["error"] == "T1 can't start yet. Still open: Encoding."
    assert d["ready"]["done"] == 5
    j = _job(cl, jid)
    assert j["status"] == "Pending" and j["ready_state"] == "open"
    assert {r["status"] for r in _rows(jm, "SELECT status FROM job_rolls")} == {"pending"}


@pytest.mark.parametrize("how,url,body", STARTS)
def test_every_start_works_with_all_six(jm, cl, how, url, body):
    jid = _new(jm)
    _close(cl, jid)
    r = getattr(cl, how)(f"/api/jobs/{jid}{url}", json={"operator": "Sam", **body})
    assert r.status_code == 200, r.get_json()
    j = _job(cl, jid)
    assert j["status"] in ("In Progress", "Complete") and j["ready"]["state"] == "passed" and j["ready"]["at"]


@pytest.mark.parametrize("how,url,body", STARTS)
def test_jobs_without_a_checklist_are_never_blocked(jm, cl, how, url, body):
    jm.app.READY_NEW_JOBS = False
    jid = _new(jm)
    assert _job(cl, jid)["ready"] is None and _tick(cl, jid, "material").status_code == 409
    assert getattr(cl, how)(f"/api/jobs/{jid}{url}", json=body).status_code == 200


def test_hold_cancel_edit_and_reset_work_with_lines_open(jm, cl):
    jid = _new(jm)
    assert _patch(cl, jid, title="New title").status_code == 200
    assert cl.post(f"/api/jobs/{jid}/rolls/1", json={"status": "pending"}).status_code == 200
    assert _patch(cl, jid, status="On Hold", hold={"reason": "Material", "waiting_on": "Purchasing"}).status_code == 200
    assert _tick(cl, jid, "material").status_code == 200                       # ticking while on hold is fine
    assert _patch(cl, jid, status="Cancelled").status_code == 200
    assert _tick(cl, jid, "encoding").status_code == 409
    assert _patch(cl, jid, status="Pending").status_code == 200


def test_a_held_job_can_not_slip_past(jm, cl):
    jid = _new(jm)
    _patch(cl, jid, status="On Hold", hold={"reason": "Material", "waiting_on": "Purchasing"})
    assert _patch(cl, jid, status="In Progress").status_code == 409
    r = cl.post(f"/api/jobs/{jid}/rolls/1/printer", json={"printer": "P1", "hold_ok": True})
    assert r.status_code == 409 and "ready" in r.get_json() and "hold" not in r.get_json()
    _close(cl, jid)
    r = cl.post(f"/api/jobs/{jid}/rolls/1/printer", json={"printer": "P1"})     # ready now: it asks about the hold
    assert r.status_code == 409 and r.get_json()["hold"]["reason"] == "Material" and _job(cl, jid)["ready_state"] == "open"
    assert cl.post(f"/api/jobs/{jid}/rolls/1/printer", json={"printer": "P1", "hold_ok": True}).status_code == 200


def test_a_started_job_keeps_its_checklist(jm, cl):
    jid = _new(jm)
    _close(cl, jid)
    assert _patch(cl, jid, status="In Progress").status_code == 200
    before = _job(cl, jid)["ready"]
    assert before["done"] == 6 and _line(cl, jid, "layout")["by_app"] and _line(cl, jid, "material")["by"] == "Sam"
    assert _tick(cl, jid, "material", done=False).status_code == 409
    _patch(cl, jid, inlay_type="", material="Clear Wet")
    assert cl.post(f"/api/jobs/{jid}/additions", json={"quantity": 50, "added_by": "Sam"}).status_code == 201
    after = _job(cl, jid)["ready"]
    assert [(l["done"], l["by"], l["at"]) for l in after["lines"]] == [(l["done"], l["by"], l["at"]) for l in before["lines"]]
    cl.post(f"/api/jobs/{jid}/rolls/1", json={"status": "complete"}); cl.post(f"/api/jobs/{jid}/rolls/1", json={"status": "pending"})
    _patch(cl, jid, status="Complete"); _patch(cl, jid, status="Pending")
    assert cl.post(f"/api/jobs/{jid}/rolls/1", json={"status": "running"}).status_code == 200


def test_special_job_with_no_upc_and_no_rolls(jm, cl):
    jid = _new(jm, upc="", job_type="special", quantity="", lpr="")
    l = _line(cl, jid, "proof")
    assert not l["done"] and l["detail"] == "No proof is chosen for this job"
    assert _line(cl, jid, "material")["detail"] == "No stock number set. No quantity set" and _line(cl, jid, "encoding")["detail"] == "No serials to check" and _line(cl, jid, "encoding")["by_app"]
    assert _patch(cl, jid, status="In Progress").status_code == 409
    _close(cl, jid)
    assert _patch(cl, jid, status="In Progress").status_code == 200


# ---------------------------------------------------------------- ticks taken back
def test_added_data_opens_material_counted(jm, cl):
    jid = _new(jm)
    _close(cl, jid)
    assert cl.post(f"/api/jobs/{jid}/additions", json={"quantity": 50, "added_by": "Sam"}).status_code == 201
    assert [l["key"] for l in _job(cl, jid)["ready"]["lines"] if not l["done"]] == ["material"]
    assert _line(cl, jid, "material")["detail"] == "No stock number set. Needs 152 labels"
    assert "Material counted has to be checked again" in " ".join(_log(jm))


@pytest.mark.parametrize("field,value", [("material", "Clear Wet"), ("label_size", '3" x 1"'), ("inlay_type", "Monza"), ("part_number", "STK-9")])
def test_changed_material_opens_both_material_lines(jm, cl, field, value):
    jid = _new(jm)
    _close(cl, jid)
    assert _patch(cl, jid, **{field: value}).status_code == 200
    assert [l["key"] for l in _job(cl, jid)["ready"]["lines"] if not l["done"]] == ["material", "location"]
    _close(cl, jid)
    _patch(cl, jid, **{field: value, "title": "Other"})                         # saved again unchanged: nothing opens
    assert _job(cl, jid)["ready"]["done"] == 6


# ---------------------------------------------------------------- lists, settings, database
def test_lists_carry_the_count_until_the_job_starts(jm, cl):
    a, b = _new(jm), _new(jm, job_ticket="T2", upc=jm.upc(2))
    _close(cl, b); _patch(cl, b, status="In Progress")
    for url in ("/api/jobs", "/api/floor", "/api/rewind/jobs"):
        by = {j["id"]: j["ready"] for j in cl.get(url).get_json()["jobs"]}
        assert by == {a: {"done": 1, "total": 6}, b: None}, url
    assert cl.get(f"/api/rewind/jobs/{a}").get_json()["job"]["ready"]["done"] == 1


def test_batch_jobs_get_the_checklist(jm, cl):
    cl.post("/api/jobs/batch", json={"jobs": [{"customer": "Acme", "title": "B", "job_ticket": "B1", "upc": jm.upc(3), "quantity": 10}]})
    assert _rows(jm, "SELECT ready_state FROM jobs") == [{"ready_state": "open"}]


def test_the_migration_leaves_older_jobs_alone(jm, cl):
    jid = _new(jm)
    _sql(jm, "DROP TABLE job_ready"); _sql(jm, "ALTER TABLE jobs DROP COLUMN ready_state"); _sql(jm, "ALTER TABLE jobs DROP COLUMN ready_at")
    c = jm.app.get_db()
    from jobmanager import ready
    ready.init_schema(c); ready.init_schema(c); c.commit(); c.close()
    assert _job(cl, jid)["ready"] is None and _patch(cl, jid, status="In Progress").status_code == 200


def _restore(jm):
    rb = jm.restore(); rb.app_is_running = lambda: False
    return rb


def _zip(jm):
    r = jm.app.make_backup(); assert r["success"], r
    return os.path.join(jm.backups, r["file"])


def test_a_new_tick_counts_as_work_since_the_backup(jm, cl):
    jid = _new(jm)
    z = _zip(jm)
    assert _restore(jm).plan_restore(z)["changed_jobs"] == []
    _tick(cl, jid, "material")
    assert len(_restore(jm).plan_restore(z)["changed_jobs"]) == 1


def test_restore_keeps_ticks_from_an_older_backup(jm, cl):
    jm.app.READY_NEW_JOBS = False
    _new(jm)
    _sql(jm, "DROP TABLE job_ready"); _sql(jm, "ALTER TABLE jobs DROP COLUMN ready_state"); _sql(jm, "ALTER TABLE jobs DROP COLUMN ready_at")
    z = _zip(jm)
    c = jm.app.get_db()
    from jobmanager import ready
    ready.init_schema(c); c.commit(); c.close()
    jm.app.READY_NEW_JOBS = True
    jid = _new(jm, job_ticket="T2", upc=jm.upc(2))
    _tick(cl, jid, "location")
    rb = _restore(jm)
    assert [j["job_ticket"] for j in rb.plan_restore(z)["changed_jobs"]] == []
    rb.apply_restore(z, ask=lambda p: True)
    c = sqlite3.connect(jm.config.DB_PATH)
    try:
        assert c.execute("SELECT job_ticket, ready_state FROM jobs ORDER BY id").fetchall() == [("T1", None), ("T2", "open")]
        assert c.execute("SELECT line, answer, done_by FROM job_ready").fetchall() == [("location", "Shelf", "Sam")]
    finally:
        c.close()

"""The Proofs page's To do list (proof_todo.py, /api/proofs/todo)."""
from datetime import datetime

import pytest

from test_proof_builder import NOW, file, lib, save, spec  # noqa: F401  (lib is a fixture)

UPC, UPC2 = "719195001340", "036000291452"


@pytest.fixture
def todo(lib):  # noqa: F811
    from jobmanager import proof_todo
    n = iter(range(1, 99))

    def job(upc=UPC2, due="12/30/26", proof="missing", status="Pending", archived=None, customer="Acme", **k):
        i = next(n)
        f = {"job_number": f"JOB-{i}", "job_ticket": f"4{i:04d}", "title": "Hang tag", "customer": customer, "status": status,
             "due_date": due, "upc": upc, "proof_status": proof, "archived_at": archived, "created_at": "2026-12-01 09:00:00",
             "updated_at": "2026-12-01 09:00:00", "label_size": '2" x 3"', "inlay_type": "EOS-430", **k}
        lib.conn.execute(f"INSERT INTO jobs ({','.join(f)}) VALUES ({','.join('?' * len(f))})", list(f.values()))
        return f["job_ticket"]
    lib.job, lib.todo = job, lambda now=NOW: proof_todo.todo(lib.conn, now)
    return lib


def test_a_job_with_no_proof_needs_one(todo):
    t = todo.job(start_serial=26000005001, part_number="P-7")
    d = todo.todo()
    assert d["total"] == 1 and not d["drafts"] and not d["awaiting"]
    r = d["need"][0]
    assert (r["ticket"], r["due"], r["late"], r["customer"]) == (t, "2026-12-30", False, "Acme")
    assert r["proof"] == {"customer": "Acme", "kind": "upc", "item": UPC2, "description": "Hang tag", "client_item_code": "P-7",
                          "width": 2.0, "height": 3.0, "inlay": "EOS-430", "serial": "26000005001", "epc_filter": None}


def test_only_open_jobs_with_a_upc_count(todo):
    todo.job(status="Complete"); todo.job(archived="2026-12-02 09:00:00"); todo.job(proof="found"); todo.job(proof=None)
    todo.job(upc=""); todo.job(upc=None)
    assert todo.todo()["total"] == 0
    todo.job(proof="unapproved", status="On Hold")
    assert len(todo.todo()["need"]) == 1


def test_one_line_per_upc_with_the_earliest_job(todo):
    todo.job(due=None); todo.job(due="01/05/27"); first = todo.job(due="12/20/26"); todo.job(upc=UPC, due="12/01/26")
    need = todo.todo()["need"]
    assert [(r["proof"]["item"], r["jobs"], r["late"]) for r in need] == [(UPC, 1, True), (UPC2, 3, True)]
    assert need[1]["ticket"] == first


def test_a_proof_under_way_or_approved_takes_the_job_off_the_list(todo):
    t = todo.job(upc=UPC, customer="Central Garden")        # customer names often differ; the UPC decides
    a = save(todo, spec(locking="", item=""))
    a = save(todo, spec(item="", checks={"nsItem": True}), a["proof_id"], a["spec"])
    d = todo.todo()
    assert d["need"] == [] and d["total"] == 1
    r = d["drafts"][0]
    assert (r["id"], r["customer"], r["n"], r["waiting"], r["by"]) == (a["proof_id"], "Central", 1, ["item number"], "Dana")
    assert (r["ticket"], r["due"]) == (t, "2026-12-30")
    b = save(todo, spec(), a["proof_id"], a["spec"])
    v = file(todo, b)
    d = todo.todo()
    assert d["drafts"] == [] and [(r["id"], r["version_id"]) for r in d["awaiting"]] == [(a["proof_id"], b["version_id"])]
    todo.approve(todo.conn, b["version_id"], "2026-12-21", "Kim", "Email", "Dana", NOW)
    assert todo.todo()["total"] == 0


def test_waiting_days_count_from_the_pdf_and_oldest_comes_first(todo):
    todo.job(upc=UPC, due="12/01/26")               # a due job doesn't jump the queue here
    a = save(todo, spec()); file(todo, a)
    b = save(todo, spec(upc=UPC2, desc="Later")); file(todo, b)
    todo.conn.execute("UPDATE proof_versions SET created_at='2026-01-01 09:00:00'")      # when the draft was begun: not what counts
    todo.conn.execute("UPDATE proof_log SET ts='2026-12-15 23:50:00' WHERE kind='pdf' AND version_id=?", (b["version_id"],))
    d = todo.todo(datetime(2026, 12, 21, 0, 5))
    assert [(r["description"], r["days"], r["slow"]) for r in d["awaiting"]] == [("Later", 6, True), ("3D PRO FINCH", 0, False)]


def test_the_endpoint_and_the_sidebar_count_agree(jm, todo):
    todo.job(); save(todo, spec()); todo.conn.commit()
    c = jm.app.app.test_client()
    d = c.get("/api/proofs/todo").get_json()
    assert (d["total"], d["archive"]) == (2, 1)
    assert c.get("/api/stamp").get_json()["proofs_open"] == 2 and c.get("/api/proofs").get_json()["open"] == 2


# --- requests from customer service ------------------------------------------------------------------------------

REQ = {"asked_by": " Maria ", "needed_by": "2026-12-24", "request": "Contoso wants a proof.\r\n<b>5,000</b> pcs "}


def ask(lib, s, req, pid=None, base=None):  # noqa: F811
    r = lib.save_draft(lib.conn, pid, s, base, "Dana", NOW, req)
    lib.conn.commit()
    return r


def test_a_request_is_saved_with_its_draft_and_stays_after_the_pdf(todo):
    a = ask(todo, spec(upc="", item="", desc="Insole tag"), REQ)
    r = todo.todo()["drafts"][0]
    assert (r["item"], r["asked_by"], r["needed_by"], r["request"]) == ("Insole tag", "Maria", "2026-12-24", "Contoso wants a proof.\n<b>5,000</b> pcs")
    assert (r["when"], r["late"], r["soon"]) == ("2026-12-24", False, False)
    b = save(todo, spec(), a["proof_id"], a["spec"])             # saving the label again leaves the request alone
    file(todo, b)
    assert todo.todo()["awaiting"][0]["request"].startswith("Contoso")
    v = todo.get(todo.conn, a["proof_id"])["versions"][0]
    assert (v["asked_by"], v["needed_by"]) == ("Maria", "2026-12-24")
    c = save(todo, spec(), a["proof_id"])                        # the next version is a new request
    assert todo.todo()["drafts"][0]["asked_by"] is None and c["n"] == 2


def test_drafts_are_in_the_order_they_are_needed(todo):
    todo.job(upc=UPC2, due="12/22/26")
    ask(todo, spec(upc="", item="C", desc=""), {"needed_by": ""})
    ask(todo, spec(upc="", item="B", desc=""), {"needed_by": "2026-12-20"})
    ask(todo, spec(upc=UPC2), {"needed_by": "2026-12-30"})
    assert [(r["item"], r["when"], r["late"], r["soon"]) for r in todo.todo()["drafts"]] == [
        ("B", "2026-12-20", True, False), (UPC2, "2026-12-22", False, True), ("C", None, False, False)]


def test_a_request_can_be_changed_and_bad_ones_are_refused(jm, todo):
    a = ask(todo, spec(), REQ)
    c, h = jm.app.app.test_client(), {"X-Operator": "Dana"}
    url = f"/api/proofs/versions/{a['version_id']}/request"
    s1 = c.get("/api/stamp").get_json()["stamp"]
    assert c.patch(url, json={"asked_by": "Joe", "needed_by": "", "request": ""}, headers=h).status_code == 200
    r = c.get("/api/proofs/todo").get_json()["drafts"][0]
    assert (r["asked_by"], r["needed_by"], r["request"]) == ("Joe", None, None)
    assert c.get("/api/stamp").get_json()["stamp"] != s1
    for bad in ({"needed_by": "12/24/26"}, {"request": "x" * 20_001}, {"asked_by": ["x"]}, []):
        assert c.patch(url, json=bad, headers=h).status_code == 400
        assert c.post("/api/proofs/drafts", json={"proof_id": None, "spec": spec(upc=UPC2), "base": None, "request": bad}, headers=h).status_code == 400
    assert c.patch("/api/proofs/versions/999/request", json={}, headers=h).status_code == 404
    ok = c.post("/api/proofs/drafts", json={"proof_id": None, "spec": spec(upc=UPC2), "base": None, "request": {"asked_by": "Joe"}}, headers=h)
    assert ok.status_code == 200 and len(c.get("/api/proofs/todo").get_json()["drafts"]) == 2


# --- deleting a draft --------------------------------------------------------------------------------------------

def test_deleting_the_only_draft_takes_the_proof_with_it(jm, todo):
    a = ask(todo, spec(), REQ)
    c, h = jm.app.app.test_client(), {"X-Operator": "Dana"}
    s1 = c.get("/api/stamp").get_json()["stamp"]
    r = c.delete(f"/api/proofs/versions/{a['version_id']}", headers=h)
    assert r.status_code == 200 and r.get_json()["proof_deleted"] is True
    assert c.get(f"/api/proofs/{a['proof_id']}").status_code == 404 and c.get("/api/proofs/todo").get_json()["total"] == 0
    assert c.get("/api/stamp").get_json()["stamp"] != s1
    last = todo.conn.execute("SELECT * FROM proof_log ORDER BY id DESC LIMIT 1").fetchone()
    assert (last["kind"], last["actor"], last["detail"]) == ("deleted", "Dana", "Draft v1 of Central / 719195001340")
    assert c.delete(f"/api/proofs/versions/{a['version_id']}", headers=h).status_code == 404
    save(todo, spec())                                                      # the item is free again


def test_deleting_a_newer_draft_leaves_the_rest_of_the_proof(todo):
    a = save(todo, spec()); v1 = file(todo, a)
    b = save(todo, spec(desc="Changed"), a["proof_id"])
    out = todo.delete_draft(todo.conn, b["version_id"], None, "Dana", NOW)
    assert out == {"proof_id": a["proof_id"], "proof_deleted": False}
    d = todo.get(todo.conn, a["proof_id"])
    assert [(v["id"], v["state"], v["file_ok"]) for v in d["versions"]] == [(a["version_id"], "awaiting", True)]
    assert d["log"][0]["kind"] == "deleted" and todo.todo()["drafts"] == []


def test_only_an_unchanged_draft_can_be_deleted(todo):
    a = save(todo, spec())
    seen = todo.conn.execute("SELECT updated_at FROM proofs").fetchone()[0]
    todo.save_draft(todo.conn, a["proof_id"], spec(notes="Sam's change"), a["spec"], "Sam", datetime(2026, 12, 21, 9, 5)); todo.conn.commit()
    for vid, since, code in ((a["version_id"], seen, 409), (999, None, 404)):
        with pytest.raises(todo.ProofError) as e:
            todo.delete_draft(todo.conn, vid, since, "Dana", NOW)
        assert e.value.code == code
    now = todo.get(todo.conn, a["proof_id"])["versions"][0]
    todo.file_draft(todo.conn, a["version_id"], now["spec"], b"%PDF-1.4 x", "Dana", NOW); todo.conn.commit()
    with pytest.raises(todo.ProofError):                                    # it has a PDF now: not a draft
        todo.delete_draft(todo.conn, a["version_id"], None, "Dana", NOW)
    assert len(todo.get(todo.conn, a["proof_id"])["versions"]) == 1

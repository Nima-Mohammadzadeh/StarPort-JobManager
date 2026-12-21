"""Job status follows the proof: approved starts Pending; waiting for customer approval or no proof starts On Hold with
a system note, and the job moves to Pending by itself once the proof is approved. Holds set by a person stay."""
from datetime import date

from test_proofs_tab import tab, _client, SAMPLE_UPC, SAMPLE_ID      # noqa: F401  (the Proofs tab fixture)


def _hold(tab, upc):
    import proof_handoff
    return proof_handoff.submit(tab.PROOF_REGISTRY, str(tab.root), {"Customer": "Acme", "Part Description": "Tag",
                                "UPC or Item Number": upc, "Label Size": "2 x 1 in", "Item Type": "UPC",
                                "Inlay": "M4E", "Encoding Scheme": "SGTIN-96"})[0]


def _job(jm, n, upc):
    res, code = jm.app.create_job({"customer": "Acme", "title": f"Tag {n}", "job_ticket": f"PS{n}", "upc": upc,
                                   "quantity": 100, "lpr": 50, "label_size": "2 x 1"})
    assert code == 201, res
    return res


def _notes(jm, job_id):
    with jm.db.connect() as c:
        return [dict(r) for r in c.execute("SELECT author, body, important FROM job_notes WHERE job_id=? ORDER BY id", (job_id,))]


def _status(jm, job_id):
    with jm.db.connect() as c:
        return c.execute("SELECT status FROM jobs WHERE id=?", (job_id,)).fetchone()["status"]


def test_approved_proof_starts_pending_with_a_note(jm, tab):
    res = _job(jm, 1, SAMPLE_UPC)
    assert res["job"]["status"] == "Pending" and res["proof_check"]["state"] == "approved"
    n = _notes(jm, res["job"]["id"])
    assert n[0]["author"] == "System" and SAMPLE_ID in n[0]["body"] and n[0]["body"].startswith("Starts Pending")


def test_proof_waiting_for_approval_starts_on_hold_then_moves_to_pending(jm, tab):
    upc = jm.upc(2)
    held = _hold(tab, upc)
    res = _job(jm, 2, upc)
    jid = res["job"]["id"]
    assert res["job"]["status"] == "On Hold" and _status(jm, jid) == "On Hold"
    n = _notes(jm, jid)
    assert n[0]["important"] == 1 and "waiting for customer approval" in n[0]["body"]
    assert jm.job_proof.release_proof_holds() == []                             # still waiting: stays held
    import proof_handoff
    proof_handoff.release(tab.PROOF_REGISTRY, str(tab.root), held["id"], approval_date=date.today().isoformat(),
                          confirmed=True)
    tab._state["cache"].snapshot()
    assert jm.job_proof.release_proof_holds() == [res["job_number"]]
    assert _status(jm, jid) == "Pending"
    assert "Moved to Pending" in _notes(jm, jid)[-1]["body"]
    assert jm.job_proof.release_proof_holds() == []                             # only once


def test_no_proof_starts_on_hold(jm, tab):
    res = _job(jm, 3, jm.upc(3))
    assert res["job"]["status"] == "On Hold" and res["proof_check"]["state"] == "missing"
    assert "no approved proof" in _notes(jm, res["job"]["id"])[0]["body"]


def test_a_person_taking_it_off_hold_wins(jm, tab):
    res = _job(jm, 4, jm.upc(4))
    jid = res["job"]["id"]
    c = _client(jm)
    assert c.patch(f"/api/jobs/{jid}", json={"status": "In Progress"}).status_code == 200
    assert c.patch(f"/api/jobs/{jid}", json={"status": "On Hold"}).status_code == 200     # a person's own hold
    with jm.db.connect() as conn:
        assert jm.job_proof.proof_held(conn, jid) is False
    assert jm.job_proof.release_proof_holds() == []


def test_job_drawer_check_releases_and_says_so(jm, tab, monkeypatch):
    upc = jm.upc(5)
    res = _job(jm, 5, upc)
    jid = res["job"]["id"]
    c = _client(jm)
    assert c.get(f"/api/jobs/{jid}/proof").get_json()["released"] is False
    monkeypatch.setattr(jm.job_proof, "proof_check", lambda *a, **k: {"state": "approved", "proof_id": "PF-NEW", "hold_id": None, "message": ""})
    assert c.get(f"/api/jobs/{jid}/proof").get_json()["released"] is True
    assert _status(jm, jid) == "Pending"


def test_new_job_form_check(jm, tab):
    c = _client(jm)
    d = c.get(f"/api/proof-check?upc={SAMPLE_UPC}&customer=Acme").get_json()
    assert d["state"] == "approved" and d["proof_id"] == SAMPLE_ID and d["starts"] == "Pending"
    d = c.get(f"/api/proof-check?upc={jm.upc(6)}").get_json()
    assert d["state"] == "missing" and d["starts"] == "On Hold"
    assert c.get("/api/proof-check").get_json() == {"state": "none"}


def test_turned_off_means_pending_as_before(jm, tab, monkeypatch):
    monkeypatch.setattr(jm.job_proof, "PROOF_HOLD_JOBS", False)
    res = _job(jm, 7, jm.upc(7))
    assert res["job"]["status"] == "Pending" and "proof_check" not in res


def test_special_jobs_are_not_held(jm, tab):
    res, code = jm.app.create_job({"customer": "Initech", "title": "Tags", "job_ticket": "S1", "job_type": "special"})
    assert code == 201 and res["job"]["status"] == "Pending"


def test_registry_only_no_proofs_tab(jm, tmp_path, monkeypatch):
    """Proofs tab off: the registry workbook decides (found = approved, not found = no proof)."""
    from test_proofs import _registry, _row, _pdf
    import proofs
    reg = str(tmp_path / "Proof_Registry.xlsx")
    pdf = str(tmp_path / "Z" / "a.pdf"); sha = _pdf(pdf)
    upc = jm.upc(8)
    _registry(reg, [_row("PF-REG", "Acme", upc, pdf, sha)])
    monkeypatch.setattr(proofs, "PROOF_REGISTRY", reg)
    monkeypatch.setattr(proofs, "print_pdf", lambda p: None)
    assert _job(jm, 8, upc)["job"]["status"] == "Pending"
    assert _job(jm, 9, jm.upc(9))["job"]["status"] == "On Hold"


def test_batch_added_jobs_follow_their_proof_and_keep_started_rolls_in_progress(jm, tab, monkeypatch):
    """A roll run while the job waits for its proof: the hold stays, then the job goes to In Progress, not Pending."""
    c = _client(jm)
    out = c.post("/api/jobs/batch", json={"jobs": [{"customer": "Acme", "title": "Tag", "job_ticket": "PB1", "upc": jm.upc(8),
                                                    "quantity": 100, "lpr": 50, "label_size": "2 x 1"}]}).get_json()
    assert out["created"] == 1, out
    jid = out["results"][0]["job_id"]
    assert _status(jm, jid) == "On Hold"
    assert c.post(f"/api/jobs/{jid}/rolls/1", json={"status": "running", "operator": "Sam"}).status_code == 200
    assert jm.job_proof.release_proof_holds() == [] and _status(jm, jid) == "On Hold"
    monkeypatch.setattr(jm.job_proof, "proof_check", lambda *a, **k: {"state": "approved", "proof_id": "PF-NEW", "hold_id": None, "message": ""})
    assert len(jm.job_proof.release_proof_holds()) == 1 and _status(jm, jid) == "In Progress"
    job = c.get(f"/api/jobs/{jid}").get_json()
    assert job["proof_library"] is True and job["db_guide"] is not None

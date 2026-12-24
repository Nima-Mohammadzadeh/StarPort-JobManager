"""A proof that doesn't clearly fit the job is left for a person to confirm (job_proof.py), and editing what was
approved sends the proof back for approval (proof_library.edit_details)."""
import io

import pytest

from test_job_proof_version import keep, make, newer, proof, start
from test_job_proofs import NEW, add, api, attention, line, ok, row  # noqa: F401  (api is a fixture)
from test_proofs import _job, _pdf, _registry, _row, lib  # noqa: F401


def detailed(api, upc, customer="Acme", **more):
    r = api.post("/api/proofs", data={"customer": customer, "item": upc, "file": (io.BytesIO(NEW), "p.pdf"), **more})
    assert r.status_code == 201, r.get_json()
    ok(api, r.get_json()["version_id"])
    return r.get_json()


def fits(jm, api, jid, size=None, inlay=None):
    r = api.patch(f"/api/jobs/{jid}", json={k: v for k, v in (("label_size", size), ("inlay_type", inlay)) if v})
    assert r.status_code == 200, r.get_json()


def edit(api, p, **fields):
    r = api.patch(f"/api/proofs/{p['proof_id']}", json=fields)
    assert r.status_code == 200, r.get_json()
    return r.get_json()


def states(jm, p):
    with jm.db.connect() as c:
        return [r[0] for r in c.execute("SELECT state FROM proof_versions WHERE proof_id=? ORDER BY n", (p["proof_id"],))]


@pytest.mark.parametrize("a, b, same", [
    ("2 x 3", '2" x 3"', True), ("2x3", "2.00 x 3.00", True), ("1.764 x 0.718", "1.76 x 0.7188", True), ("3.80 x 0.50", "3.825 x 0.50", True),
    ("2 x 3", "2 x 1", False), ("2 x 3", "3 x 2", False), ("", "2 x 3", True), (None, None, True), ("Large", "2 x 3", True)])
def test_sizes(jm, a, b, same):
    assert jm.app.PLIB.sizes_fit(a, b) is same


@pytest.mark.parametrize("a, b, same", [
    ("EOS-430", "eos 430", True), ("EOS-241", "EOS-241-M830", True), ("EOS430", "EOS-430", True), ("Dogbone", "", True), ("N/A", "Dogbone", True),
    ("EOS-430", "EOS-241-M830", False), ("Dogbone", "Monza R6", False)])
def test_inlays(jm, a, b, same):
    assert jm.app.PLIB.inlays_fit(a, b) is same


@pytest.mark.parametrize("a, b, same", [
    ("Acme", "ACME, Inc.", True), ("Acme Co", "Acme", True), ("Acme", "Other Co", False), ("Acme", "Acme Foods", False)])
def test_customer_names(jm, a, b, same):
    assert jm.app.PLIB.customers_fit(a, b) is same


def test_a_matching_job_ticks_by_itself(jm, lib, api):  # noqa: F811
    detailed(api, jm.upc(1), width="2", height="3", inlay="EOS-430-M780"); jid = make(jm)
    fits(jm, api, jid, '2" x 3"', "EOS 430")
    assert proof(api, jid)["state"] == "current" and line(api, jid)["done"] and attention(api) == []


@pytest.mark.parametrize("size, inlay, word", [("2 x 1", "EOS-430", "size"), ("2 x 3", "Dogbone", "inlay")])
def test_a_different_size_or_inlay_has_to_be_confirmed(jm, lib, api, size, inlay, word):  # noqa: F811
    detailed(api, jm.upc(1), width="2", height="3", inlay="EOS-430"); jid = make(jm)
    fits(jm, api, jid, size, inlay)
    got = proof(api, jid)
    assert got["state"] == "mismatch" and got["stale"] and word in got["text"] and not line(api, jid)["done"]
    r = api.patch(f"/api/jobs/{jid}", json={"status": "In Progress"})
    assert r.status_code == 409 and "Approved proof" in r.get_json()["error"]
    assert attention(api)[0]["action"] == {"type": "open"}
    assert keep(api, jid).status_code == 200
    assert line(api, jid)["done"] and line(api, jid)["by"] == "Sam" and attention(api) == []


def test_a_confirmed_mismatch_is_asked_again_when_it_changes(jm, lib, api):  # noqa: F811
    detailed(api, jm.upc(1), width="2", height="3"); jid = make(jm)
    fits(jm, api, jid, "2 x 1"); keep(api, jid)
    fits(jm, api, jid, "4 x 1")
    assert proof(api, jid)["stale"] and not line(api, jid)["done"]
    fits(jm, api, jid, "2 x 3")
    assert proof(api, jid)["state"] == "current" and line(api, jid)["done"]


def test_another_customers_proof_has_to_be_confirmed(jm, lib, api):  # noqa: F811
    add(api, jm.upc(1), customer="Zeta Foods"); jid = make(jm)
    assert proof(api, jid)["state"] == "mismatch" and "Zeta Foods" in proof(api, jid)["text"] and not line(api, jid)["done"]


def test_a_pdf_changed_after_approval_has_to_be_confirmed(jm, lib, api):  # noqa: F811
    p = add(api, jm.upc(1))
    with jm.db.connect() as c:
        path = c.execute("SELECT pdf_path FROM proof_versions WHERE id=?", (p["version_id"],)).fetchone()[0]
    open(path, "ab").write(b"edited")
    jid = make(jm)
    assert proof(api, jid)["state"] == "mismatch" and "changed after" in proof(api, jid)["text"] and not line(api, jid)["done"]


def test_a_workbook_proof_is_compared_too(jm, lib, api):  # noqa: F811
    pdf = str(lib.dir / "xl.pdf"); sha = _pdf(pdf)
    _registry(lib.reg, [_row("PF-XL", "Zeta Foods", jm.upc(1), pdf, sha)])
    assert "Zeta Foods" in proof(api, make(jm))["text"]


def test_a_running_job_is_only_warned(jm, lib, api):  # noqa: F811
    detailed(api, jm.upc(1), width="2", height="3"); jid = make(jm); fits(jm, api, jid, "2 x 3"); start(jm, jid)
    fits(jm, api, jid, "2 x 1")
    assert proof(api, jid)["stale"]
    assert api.post(f"/api/jobs/{jid}/rolls/1", json={"status": "running", "operator": "Sam"}).status_code == 200


def test_jobs_from_before_this_are_not_questioned(jm, lib, api):  # noqa: F811
    add(api, jm.upc(1), customer="Zeta Foods"); jid = make(jm)
    with jm.db.connect() as c:
        c.execute("UPDATE jobs SET proof_facts=NULL"); c.commit()
    assert proof(api, jid)["state"] == "current" and line(api, jid)["done"]


def test_a_newer_version_with_another_size_does_not_question_the_old_one(jm, lib, api):  # noqa: F811
    p = detailed(api, jm.upc(1), width="2", height="3"); jid = make(jm); fits(jm, api, jid, "2 x 3")
    from test_job_proofs import version
    version(api, p["proof_id"])
    with jm.db.connect() as c:                       # what filing a builder draft does to the proof's details
        c.execute("UPDATE proofs SET width=4, height=1, label_size='4.00 x 1.00'"); c.commit()
    assert proof(api, jid)["state"] == "current"


@pytest.mark.parametrize("change", [{"item": "036000291452"}, {"width": "4"}, {"inlay": "Dogbone"}, {"inlay": ""}])
def test_editing_what_was_approved_needs_approval_again(jm, lib, api, change):  # noqa: F811
    p = detailed(api, jm.upc(1), width="2", height="3", inlay="EOS-430"); newer(api, p); jid = make(jm)
    assert edit(api, p, **change)["reapprove"]
    assert states(jm, p) == ["superseded", "awaiting"]             # the older version does not come back
    assert proof(api, jid)["state"] == "unapproved" and not line(api, jid)["done"]


@pytest.mark.parametrize("change", [{"description": "New words"}, {"inlay": "eos 430"}, {"width": "2.0"}, {"client_item_code": "X1"}])
def test_other_edits_keep_the_approval(jm, lib, api, change):  # noqa: F811
    p = detailed(api, jm.upc(1), width="2", height="3", inlay="EOS-430")
    assert not edit(api, p, **change)["reapprove"] and states(jm, p) == ["approved"]


def test_filling_in_a_blank_keeps_the_approval(jm, lib, api):  # noqa: F811
    p = add(api, jm.upc(1))
    assert not edit(api, p, inlay="EOS-430", width="2", height="3")["reapprove"] and states(jm, p) == ["approved"]


def test_after_a_upc_change_the_old_job_is_questioned_once_it_is_approved_again(jm, lib, api):  # noqa: F811
    p = detailed(api, jm.upc(1)); jid = make(jm)
    edit(api, p, item="036000291452"); ok(api, p["version_id"])
    assert proof(api, jid)["state"] == "mismatch" and "036000291452" in proof(api, jid)["text"]

"""New UPC jobs take their proof from the Proofs screen, and from the Excel registry for proofs that aren't there."""
import io
import json
import os

import pytest

from test_proofs import _job, _pdf, _registry, _row, lib  # noqa: F401  (lib is a fixture)

NEW, AGAIN = b"%PDF-1.4 version one", b"%PDF-1.4 version two"


@pytest.fixture
def api(jm, lib, tmp_path, monkeypatch):  # noqa: F811
    from jobmanager.proofs import proof_library as L
    monkeypatch.setattr(L, "PROOF_ROOT", str(tmp_path / "Proofs"))
    monkeypatch.setattr(jm.app, "READY_NEW_JOBS", True)
    return jm.app.app.test_client()


def add(api, upc, customer="Acme", body=NEW, approve=True, on="2026-12-01"):
    r = api.post("/api/proofs", data={"customer": customer, "item": upc, "file": (io.BytesIO(body), "p.pdf")})
    assert r.status_code == 201, r.get_json()
    if approve:
        ok(api, r.get_json()["version_id"], on)
    return r.get_json()


def version(api, pid, body=AGAIN):
    r = api.post(f"/api/proofs/{pid}/versions", data={"file": (io.BytesIO(body), "p.pdf")})
    assert r.status_code == 201, r.get_json()
    return r.get_json()


def ok(api, vid, on="2026-12-01"):
    r = api.post(f"/api/proofs/versions/{vid}/approve", json={"on": on, "by": "Dana", "reference": "email"})
    assert r.status_code == 200, r.get_json()


def row(jm, jid):
    with jm.db.connect() as c:
        return dict(c.execute("SELECT * FROM jobs WHERE id=?", (jid,)).fetchone())


def line(api, jid):
    return next(l for l in api.get(f"/api/jobs/{jid}").get_json()["job"]["ready"]["lines"] if l["key"] == "proof")


def attention(api):
    return [i for i in api.get("/api/attention").get_json()["items"] if i["kind"] == "proof"]


def test_a_new_job_gets_the_proof_approved_in_job_manager(jm, lib, api):  # noqa: F811
    p = add(api, jm.upc(1))
    res, code = _job(jm, 1, jm.upc(1))
    assert code == 201 and res["proof"]["proof_id"] == p["pf_number"] and res["warnings"] == []
    assert open(res["proof"]["file"], "rb").read() == NEW and lib.printed == [res["proof"]["file"]]
    assert row(jm, res["job"]["id"])["proof_status"] == "found"
    assert line(api, res["job"]["id"])["done"] and attention(api) == []


@pytest.mark.parametrize("typed", ["0{}", "{} "])
def test_the_upc_matches_however_its_zeros_were_typed(jm, lib, api, typed):  # noqa: F811
    add(api, typed.format(jm.upc(1)))
    assert "proof" in _job(jm, 1, jm.upc(1))[0]


def test_this_customers_proof_is_used_before_another_customers(jm, lib, api):  # noqa: F811
    mine = add(api, jm.upc(1), on="2026-01-01")
    add(api, jm.upc(1), customer="Other", on="2026-12-01")
    res, _ = _job(jm, 1, jm.upc(1))
    assert res["proof"]["proof_id"] == mine["pf_number"] and res["warnings"] == []


@pytest.mark.parametrize("where", ["proofs screen", "excel"])
def test_another_customers_proof_never_stands_in_for_one_waiting_for_approval(jm, lib, api, where):  # noqa: F811
    mine = add(api, jm.upc(1), approve=False)
    if where == "excel":
        pdf = str(lib.dir / "x.pdf"); _pdf(pdf)
        _registry(lib.reg, [_row("PF-XL", "Other", jm.upc(1), pdf)])
    else:
        version(api, add(api, jm.upc(1), customer="Other")["proof_id"])           # and that one is being revised
    res, _ = _job(jm, 1, jm.upc(1)); jid = res["job"]["id"]
    assert "proof" not in res and row(jm, jid)["proof_status"] == "unapproved"
    ok(api, mine["version_id"])
    assert attention(api)[0]["action"] == {"type": "getproof"}
    assert api.post(f"/api/jobs/{jid}/proof").get_json()["proof_id"] == mine["pf_number"]
    assert row(jm, jid)["proof_status"] == "found"


def test_another_customers_proof_is_used_when_this_one_has_none(jm, lib, api):  # noqa: F811
    p = add(api, jm.upc(1), customer="Acme Inc")                     # names often differ between the two lists
    assert _job(jm, 1, jm.upc(1))[0]["proof"]["proof_id"] == p["pf_number"]


def test_excel_is_still_used_for_a_proof_job_manager_does_not_have(jm, lib, api):  # noqa: F811
    add(api, jm.upc(2))
    pdf = str(lib.dir / "x.pdf"); sha = _pdf(pdf)
    _registry(lib.reg, [_row("PF-XL", "Acme", jm.upc(1), pdf, sha)])
    res, _ = _job(jm, 1, jm.upc(1))
    assert res["proof"]["proof_id"] == "PF-XL" and res["warnings"] == []


def test_the_newest_wins_when_both_lists_have_one(jm, lib, api):  # noqa: F811
    pdf = str(lib.dir / "x.pdf"); _pdf(pdf)
    _registry(lib.reg, [_row("PF-XL1", "Acme", jm.upc(1), pdf, date="2026-01-01"), _row("PF-XL2", "Acme", jm.upc(2), pdf, date="2026-12-20")])
    a = add(api, jm.upc(1)); add(api, jm.upc(2))
    assert _job(jm, 1, jm.upc(1))[0]["proof"]["proof_id"] == a["pf_number"]
    assert _job(jm, 2, jm.upc(2))[0]["proof"]["proof_id"] == "PF-XL2"


def test_an_imported_proof_counts_once_and_its_undone_approval_is_respected(jm, lib, api, monkeypatch):  # noqa: F811
    from jobmanager.proofs import proof_library as L
    monkeypatch.setattr(L, "PROOF_REGISTRY", lib.reg)
    pdf = str(lib.dir / "x.pdf"); sha = _pdf(pdf)
    _registry(lib.reg, [_row("PF-XL", "Acme", jm.upc(1), pdf, sha)])
    assert api.post("/api/proofs/import").get_json()["added"] == 1
    res, _ = _job(jm, 1, jm.upc(1))
    assert res["proof"]["proof_id"] == "PF-XL" and res["warnings"] == []
    with jm.db.connect() as c:
        vid = c.execute("SELECT id FROM proof_versions").fetchone()[0]
    assert api.post(f"/api/proofs/versions/{vid}/unapprove").status_code == 200
    res, _ = _job(jm, 2, jm.upc(1))
    assert "proof" not in res and row(jm, res["job"]["id"])["proof_status"] == "unapproved"


def test_an_unreadable_workbook_does_not_hide_job_managers_proof(jm, lib, api):  # noqa: F811
    open(lib.reg, "wb").write(b"not a workbook")
    p = add(api, jm.upc(1))
    res, _ = _job(jm, 1, jm.upc(1))
    assert res["proof"]["proof_id"] == p["pf_number"]


def test_a_job_made_before_approval_gets_the_proof_afterwards(jm, lib, api):  # noqa: F811
    p = add(api, jm.upc(1), approve=False)
    res, code = _job(jm, 1, jm.upc(1)); jid = res["job"]["id"]
    assert code == 201 and "proof" not in res and any("not approved yet" in w for w in res["warnings"])
    assert row(jm, jid)["proof_status"] == "unapproved" and not line(api, jid)["done"]
    assert [i["text"] for i in attention(api)] == ["The proof is not approved yet"]
    assert "not approved yet" in api.post(f"/api/jobs/{jid}/proof").get_json()["error"]
    ok(api, p["version_id"])
    a, = attention(api)
    assert a["text"] == "The proof is approved now, but isn't in the job yet" and a["action"] == {"type": "getproof"}
    assert api.post(f"/api/jobs/{jid}/proof").status_code == 200
    assert line(api, jid)["done"] and attention(api) == [] and lib.printed == []
    assert os.listdir(os.path.join(res["folder_path"], "Proof")) != []


def test_a_job_made_with_no_proof_is_told_when_one_is_approved(jm, lib, api):  # noqa: F811
    res, _ = _job(jm, 1, jm.upc(1))
    assert attention(api)[0]["action"] == {"type": "folder"}
    add(api, jm.upc(1))
    assert attention(api)[0]["action"] == {"type": "getproof"}


def test_a_proof_being_revised(jm, lib, api):  # noqa: F811
    p = add(api, jm.upc(1))
    v2 = version(api, p["proof_id"])
    res, _ = _job(jm, 1, jm.upc(1)); jid = res["job"]["id"]
    assert res["proof"]["proof_id"] == p["pf_number"] and any("newer version" in w for w in res["warnings"])
    assert row(jm, jid)["proof_status"] == "revising" and line(api, jid)["done"]
    assert [i["text"] for i in attention(api)] == ["A newer version of its proof is waiting for approval"]
    ok(api, v2["version_id"])
    a, = attention(api)
    assert a["text"] == "A newer version of its proof is approved" and a["action"] == {"type": "getproof"}
    r = api.post(f"/api/jobs/{jid}/proof").get_json()
    assert r["proof_id"] == v2["pf_number"] and any("older proof" in w for w in r["warnings"])
    assert len(os.listdir(os.path.join(res["folder_path"], "Proof"))) == 2       # nothing is deleted
    assert row(jm, jid)["proof_status"] == "found" and attention(api) == []


def test_a_draft_is_not_a_proof(jm, lib, api):  # noqa: F811
    p = add(api, jm.upc(1), approve=False)
    with jm.db.connect() as c:
        c.execute("UPDATE proof_versions SET state='draft' WHERE id=?", (p["version_id"],)); c.commit()
    res, _ = _job(jm, 1, jm.upc(1))
    assert row(jm, res["job"]["id"])["proof_status"] == "missing"


def test_a_file_added_by_hand_is_noticed_for_an_unapproved_proof(jm, lib, api):  # noqa: F811
    add(api, jm.upc(1), approve=False)
    jid = _job(jm, 1, jm.upc(1))[0]["job"]["id"]
    api.post(f"/api/jobs/{jid}/upload", data={"folder": "Proof", "files": (io.BytesIO(b"x"), "a.pdf")})
    assert row(jm, jid)["proof_status"] == "added"


def test_the_new_job_form_reads_the_print_color_from_the_label(jm, lib, api):  # noqa: F811
    p = add(api, jm.upc(1))
    with jm.db.connect() as c:
        c.execute("UPDATE proof_versions SET spec=? WHERE id=?", (json.dumps({"fields": {"printcolor": "Red"}}), p["version_id"])); c.commit()
    got = api.get(f"/api/upc/{jm.upc(1)}?customer=Acme").get_json()["proof"]
    assert got["id"] == p["pf_number"] and got["print_color"] == "Red"
    with jm.db.connect() as c:
        c.execute("UPDATE proof_versions SET spec=? WHERE id=?",
                  (json.dumps({"fields": {"printcolor": "PANTONE 186 C", "printhex": "#c8102e", "printribbon": "Red"}}), p["version_id"])); c.commit()
    got = api.get(f"/api/upc/{jm.upc(1)}?customer=Acme").get_json()["proof"]
    assert (got["print_color"], got["ribbon_color"]) == ("PANTONE 186 C (Red ribbon)", "Red") and got["ribbon"]

"""Proof Library link: each new job is added to the Proof Library's job list, and a job opens its proof there."""
import csv
import os

import pytest

from test_proofs import _pdf, _registry, _row, _job


@pytest.fixture
def links(jm, tmp_path, monkeypatch):
    import proofs
    root = tmp_path / "Proofs"
    root.mkdir()
    path = str(root / "_Job_Links" / "Job_Links.csv")
    reg = str(tmp_path / "Proof_Registry.xlsx")
    monkeypatch.setattr(proofs, "PROOF_REGISTRY", reg)
    monkeypatch.setattr(proofs, "PROOF_JOB_LINKS", path)
    monkeypatch.setattr(proofs, "print_pdf", lambda p: None)
    class L: pass
    l = L(); l.path, l.reg, l.dir, l.proofs = path, reg, tmp_path, proofs
    l.rows = lambda: list(csv.reader(open(path, newline="", encoding="utf-8-sig")))
    return l


def test_new_job_with_proof_is_linked_by_proof_id(jm, links):
    upc = jm.upc(1)
    pdf = str(links.dir / "Z" / "a.pdf"); sha = _pdf(pdf)
    _registry(links.reg, [_row("PF-AAA", "Acme", upc, pdf, sha)])
    res, code = _job(jm, 1, upc)
    assert code == 201, res
    rows = links.rows()
    assert rows[0] == ["Job Number", "Proof ID", "UPC / Item", "Customer", "Label Size"]
    assert rows[1:] == [[res["job_number"], "PF-AAA", upc, "", ""], ["P1", "PF-AAA", upc, "", ""]]
    assert not res["warnings"]


def test_new_job_without_proof_is_linked_by_upc(jm, links):
    upc = jm.upc(2)
    res, code = _job(jm, 2, upc)
    assert code == 201, res
    assert links.rows()[1] == [res["job_number"], "", upc, "", ""]


def test_special_job_is_linked_by_customer_and_size(jm, links):
    res, code = jm.app.create_job({"customer": "Initech", "title": "Tags", "job_ticket": "S9", "job_type": "special",
                                   "label_size": "4 x 2"})
    assert code == 201, res
    assert links.rows()[1] == [res["job_number"], "", "", "Initech", "4 x 2"]


def test_no_proof_folder_means_no_file_and_no_warning(jm, links, monkeypatch):
    monkeypatch.setattr(links.proofs, "PROOF_JOB_LINKS", str(links.dir / "missing" / "_Job_Links" / "Job_Links.csv"))
    res, code = _job(jm, 3, jm.upc(3))
    assert code == 201 and not res["warnings"]
    assert not os.path.exists(links.dir / "missing")


def test_links_are_added_once_and_hand_rows_are_kept(jm, links):
    os.makedirs(os.path.dirname(links.path))
    open(links.path, "w", newline="").write("Job Number,Proof ID,UPC / Item,Customer,Label Size\r\n12345,PF-X,,,")
    assert links.proofs.link_job("JOB-0001", "T1", None, "0123", "Acme", "2 x 1") is None
    assert links.proofs.link_job("JOB-0001", "T1", None, "0123", "Acme", "2 x 1") is None
    assert links.rows()[1:] == [["12345", "PF-X", "", "", ""], ["JOB-0001", "", "0123", "", ""], ["T1", "", "0123", "", ""]]


def test_unwritable_file_is_a_warning_not_a_failure(jm, links, monkeypatch):
    os.makedirs(links.path)                                   # a folder where the file should be: can't be written
    res, code = _job(jm, 4, jm.upc(4))
    assert code == 201
    assert any("Proof Library" in w for w in res["warnings"])


def test_open_in_proof_library_links_and_redirects(jm, links, monkeypatch):
    res, code = _job(jm, 5, jm.upc(5))
    os.remove(links.path)                                     # e.g. made while Z:\Proofs was offline
    c = jm.app.app.test_client()
    jid = res["job"]["id"]
    assert c.get(f"/api/jobs/{jid}").get_json()["proof_library"] is False
    assert c.get(f"/jobs/{jid}/proof-library").status_code == 404     # no address set: no button, no link
    for m in (jm.proof_routes, jm.job_routes):
        monkeypatch.setattr(m, "PROOF_LIBRARY_URL", "http://10.0.0.5:8765")
    assert c.get(f"/api/jobs/{jid}").get_json()["proof_library"] is True
    r = c.get(f"/jobs/{jid}/proof-library")
    assert r.status_code == 302
    assert r.headers["Location"] == f"http://10.0.0.5:8765/?job={res['job_number']}"
    assert links.rows()[1][0] == res["job_number"]

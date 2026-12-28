"""Proofs library: the /api/proofs routes."""
import io
import os

import pytest

PDF = b"%PDF-1.4 demo proof"


@pytest.fixture
def api(jm, tmp_path, monkeypatch):
    from jobmanager.proofs import proof_library as L
    monkeypatch.setattr(L, "PROOF_ROOT", str(tmp_path / "Proofs"))
    c = jm.app.app.test_client()
    c.H = {"X-Operator": "Dana"}
    return c


def add(c, customer="Central", item="719195001340", pdf=PDF, **f):
    data = {"customer": customer, "item": item, **f, "file": (io.BytesIO(pdf), "proof.pdf")}
    return c.post("/api/proofs", data=data, headers=c.H, content_type="multipart/form-data")


def test_upload_list_and_detail(api):
    r = add(api, description="Finch", label_size="1.764 x 0.718")
    assert r.status_code == 201
    pid = r.get_json()["proof_id"]
    d = api.get("/api/proofs?q=finch").get_json()
    assert d["total"] == 1 and d["open"] == 1 and d["proofs"][0]["id"] == pid
    g = api.get(f"/api/proofs/{pid}").get_json()
    assert g["versions"][0]["made_by"] == "Dana" and g["versions"][0]["file_ok"] is True
    assert api.get("/api/proofs/999").status_code == 404
    assert add(api).status_code == 409 and add(api, item="X", pdf=b"nope").status_code == 400


def test_bad_page_or_size_is_400(api):
    for q in ("page=x", "per=x"):
        r = api.get(f"/api/proofs?{q}")
        assert r.status_code == 400 and r.get_json()["error"] == "Bad page or size"


def test_refused_request_leaves_no_write_lock(api):
    add(api)
    assert add(api).status_code == 409
    assert add(api, item="Y").status_code == 201


def test_pdf_is_served_inline_by_version_id_only(api):
    vid = add(api).get_json()["version_id"]
    r = api.get(f"/api/proofs/versions/{vid}/pdf")
    assert r.status_code == 200 and r.data == PDF and r.mimetype == "application/pdf"
    assert "attachment" not in r.headers.get("Content-Disposition", "")
    assert api.get("/api/proofs/versions/999/pdf").status_code == 404


def test_pdf_missing_file(api):
    r = add(api).get_json()
    path = api.get(f"/api/proofs/{r['proof_id']}").get_json()["versions"][0]["pdf_path"]
    os.remove(path)
    g = api.get(f"/api/proofs/versions/{r['version_id']}/pdf")
    assert g.status_code == 404 and g.get_json() == {"error": "This PDF can't be read right now.", "path": path}
    assert api.get(f"/api/proofs/{r['proof_id']}").get_json()["versions"][0]["file_ok"] is False


def test_approve_unapprove_and_new_version(api):
    r = add(api).get_json()
    a = lambda vid, **b: api.post(f"/api/proofs/versions/{vid}/approve", json=b, headers=api.H)
    assert a(r["version_id"], on="2026-12-21", by="Kim").status_code == 400
    assert a(r["version_id"], on="2026-12-21", by="Kim", reference="RE: Finch").status_code == 200
    assert a(r["version_id"], on="2026-12-21", by="Kim", reference="RE: Finch").status_code == 409
    v2 = api.post(f"/api/proofs/{r['proof_id']}/versions", headers=api.H, content_type="multipart/form-data",
                  data={"note": "logo moved", "file": (io.BytesIO(PDF + b"2"), "v2.pdf")})
    assert v2.status_code == 201
    p = api.get(f"/api/proofs/{r['proof_id']}").get_json()["proof"]
    assert (p["approved_n"], p["pending_n"]) == (1, 2)
    assert api.post(f"/api/proofs/versions/{r['version_id']}/unapprove", headers=api.H).status_code == 200
    assert api.patch(f"/api/proofs/{r['proof_id']}", json={"inlay": "EOS-241"}, headers=api.H).status_code == 200


def test_print_uses_the_host_printer_and_reports_errors(api, monkeypatch):
    from jobmanager.proofs import proofs
    vid = add(api).get_json()["version_id"]
    sent = []
    monkeypatch.setattr(proofs, "print_pdf", lambda p: sent.append(p))
    assert api.post(f"/api/proofs/versions/{vid}/print", headers=api.H).status_code == 200 and len(sent) == 1
    job_worded = "The proof was copied but not printed. The proof is already in the job's Proof folder."
    monkeypatch.setattr(proofs, "print_pdf", lambda p: job_worded)
    r = api.post(f"/api/proofs/versions/{vid}/print", headers=api.H)
    assert r.status_code == 400 and r.get_json() == {
        "error": "This proof could not be printed. Open the PDF and print it from there.", "detail": job_worded}


def test_import_and_export_routes(api, tmp_path, monkeypatch):
    from jobmanager.proofs import proof_library as L
    from openpyxl import load_workbook
    from proof_books import book, row
    path = book(tmp_path / "r.xlsx", [row("PF-AAAAAAAAAAAAAAAA"), row("PF-BBBBBBBBBBBBBBBB", cust="AB&R", item="Stock 3x1", kind="Non-UPC")])
    monkeypatch.setattr(L, "PROOF_REGISTRY", path)
    assert api.get("/api/proofs/import").get_json() == {"path": path, "found": True}
    assert api.post("/api/proofs/import", headers=api.H).get_json()["added"] == 2
    again = api.post("/api/proofs/import", headers=api.H).get_json()
    assert (again["added"], again["skipped"]) == (0, 2)
    x = api.get("/api/proofs/export", headers=api.H)
    cd = x.headers["Content-Disposition"]
    assert x.status_code == 200 and "Proof Registry" in cd and ".xlsx" in cd
    assert load_workbook(io.BytesIO(x.data))["Proof Registry"].max_row == 6
    monkeypatch.setattr(L, "PROOF_REGISTRY", str(tmp_path / "gone.xlsx"))
    assert api.get("/api/proofs/import").get_json()["found"] is False
    r = api.post("/api/proofs/import", headers=api.H)
    assert r.status_code == 400 and "not found" in r.get_json()["error"]


def test_open_folder_is_host_only(api):
    vid = add(api).get_json()["version_id"]
    r = api.post(f"/api/proofs/versions/{vid}/open-folder", headers=api.H, environ_overrides={"REMOTE_ADDR": "10.0.0.5"})
    assert r.status_code == 403


def test_stamp_moves_when_a_proof_changes(api):
    s1 = api.get("/api/stamp").get_json()
    add(api)
    s2 = api.get("/api/stamp").get_json()
    assert s1["stamp"] != s2["stamp"] and (s1["proofs_open"], s2["proofs_open"]) == (0, 1)


def test_a_database_conflict_is_a_plain_409(api, monkeypatch):
    import sqlite3
    from jobmanager.proofs import proof_library as L
    pid = add(api).get_json()["proof_id"]
    real = L.add_version
    def clash(*a, **k):
        real(*a, **k)                                      # writes, then another PC wins the race
        raise sqlite3.IntegrityError("UNIQUE constraint failed: proof_versions.proof_id, proof_versions.n")
    monkeypatch.setattr(L, "add_version", clash)
    up = lambda: api.post(f"/api/proofs/{pid}/versions", headers=api.H, content_type="multipart/form-data",
                          data={"file": (io.BytesIO(PDF + b"2"), "v2.pdf")})
    r = up()
    assert r.status_code == 409 and r.get_json() == {"error": "Someone else changed this proof just now. Reload it and try again."}
    assert api.get(f"/api/proofs/{pid}").get_json()["proof"]["versions"] == 1      # rolled back
    monkeypatch.setattr(L, "add_version", real)
    assert up().status_code == 201

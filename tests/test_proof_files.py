"""New PDFs in the proofs folder (proof_files.py), a proof that replaces another item's, and the check on a filed PDF."""
import io
import json
import os
import time
from datetime import datetime

import pytest

NOW = datetime(2026, 12, 21, 9, 0)
UPC = "036000291452"


def pdf(lines=(), fields=None, tag=""):
    """A small readable PDF with one line of text for each of `lines`, and form fields."""
    from pypdf import PdfWriter
    from pypdf.generic import (ArrayObject, DecodedStreamObject, DictionaryObject, FloatObject, NameObject as N, TextStringObject)
    w = PdfWriter()
    page = w.add_blank_page(612, 792)
    s = DecodedStreamObject()
    s.set_data(("BT /F1 12 Tf 14 TL 40 740 Td " + " ".join(f"({x}) Tj T*" for x in lines) + f" ET %{tag}").encode())
    font = DictionaryObject({N("/Type"): N("/Font"), N("/Subtype"): N("/Type1"), N("/BaseFont"): N("/Helvetica")})
    page[N("/Resources")] = DictionaryObject({N("/Font"): DictionaryObject({N("/F1"): w._add_object(font)})})
    page[N("/Contents")] = w._add_object(s)
    refs = ArrayObject()
    for k, v in (fields or {}).items():
        button = v in ("Yes", "Off")
        refs.append(w._add_object(DictionaryObject({
            N("/Type"): N("/Annot"), N("/Subtype"): N("/Widget"), N("/FT"): N("/Btn" if button else "/Tx"), N("/T"): TextStringObject(k),
            N("/V"): N("/" + v) if button else TextStringObject(v), N("/Rect"): ArrayObject([FloatObject(x) for x in (10, 10, 90, 30)])})))
    if refs:
        page[N("/Annots")] = refs
        w._root_object[N("/AcroForm")] = w._add_object(DictionaryObject({N("/Fields"): refs}))
    b = io.BytesIO()
    w.write(b)
    return b.getvalue()


class Lib:
    pass


@pytest.fixture
def lib(jm, tmp_path, monkeypatch):
    from jobmanager.proofs import proof_files
    from jobmanager.proofs import proof_library
    x = Lib()
    x.F, x.L, x.jm = proof_files, proof_library, jm
    x.root = str(tmp_path / "Proofs")
    os.makedirs(x.root)
    monkeypatch.setattr(proof_library, "PROOF_ROOT", x.root)
    monkeypatch.setattr(proof_library, "PROOF_REGISTRY", "")
    x.c = jm.app.app.test_client()
    x.H = {"X-Operator": "Dana"}

    def put(name, data=None, age_days=0):
        path = os.path.join(x.root, *name.split("/"))
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "wb") as f:
            f.write(pdf(tag=name) if data is None else data)
        if age_days:
            t = time.time() - age_days * 86400
            os.utime(path, (t, t))
        return path

    def rows(hidden=False):
        x.F.scan()
        return x.c.get("/api/proofs/files" + ("?hidden=1" if hidden else "")).get_json()["rows"]
    x.put, x.rows = put, rows
    x.post = lambda url, body: x.c.post(url, json=body, headers=x.H)
    x.file = lambda r, **d: x.post(f"/api/proofs/files/{r['id']}", d)
    x.proof = lambda pid: x.c.get(f"/api/proofs/{pid}").get_json()
    return x


def add(lib, customer, item, approved=True):
    data = {"customer": customer, "item": item, "file": (io.BytesIO(pdf([customer, item])), "a.pdf")}
    r = lib.c.post("/api/proofs", data=data, headers=lib.H, content_type="multipart/form-data").get_json()
    if approved:
        assert approve(lib, r["version_id"]).status_code == 200
    return r


def approve(lib, vid):
    return lib.post(f"/api/proofs/versions/{vid}/approve", {"on": "2026-12-01", "by": "Pat", "reference": "email"})


# --- finding them --------------------------------------------------------------------------------------------------

def test_new_pdfs_are_listed_and_nothing_is_moved(lib):
    known = add(lib, "Acme", "Known one")
    path = lib.put("Acme/New art.pdf", pdf(["Customer: Someone", f"UPC Number: {UPC}", "Item Description: Blue tag", "Label Size: 3 x 1 in"]), age_days=3)
    for skipped in ("_Superseded_Proofs/PF-1/old.pdf", ".tmp/x.pdf", "Acme/~$x.pdf", "Acme/readme.txt"):
        lib.put(skipped, b"x")
    before = sorted(os.path.join(d, f) for d, _, fs in os.walk(lib.root) for f in fs)
    r, = lib.rows()
    assert (r["name"], r["folder"], r["problem"], r["path"]) == ("New art.pdf", "Acme", None, path)
    assert r["fields"] == {"customer": "Acme", "item": UPC, "description": "Blue tag", "width": 3.0, "height": 1.0, "inlay": None}
    assert sorted(os.path.join(d, f) for d, _, fs in os.walk(lib.root) for f in fs) == before
    assert lib.c.get("/api/proofs/todo").get_json()["files"] == 1 and known["proof_id"]
    assert lib.c.get(f"/api/proofs/files/{r['id']}/pdf").data[:4] == b"%PDF"


def test_only_new_or_changed_files_are_opened(lib, monkeypatch):
    lib.put("Acme/a.pdf")
    lib.put("Acme/b.pdf")
    assert lib.F.scan() == 2 and lib.F.scan() == 0
    lib.put("Acme/b.pdf", pdf(["changed"]))
    os.utime(os.path.join(lib.root, "Acme", "b.pdf"), (1, 1))
    assert lib.F.scan() == 1


def test_a_copy_of_a_filed_pdf_is_not_new(lib):
    add(lib, "Acme", "One")
    folder = os.path.join(lib.root, "Acme")
    with open(os.path.join(folder, os.listdir(folder)[0]), "rb") as f:
        lib.put("Other/copy.pdf", f.read())
    assert lib.rows() == []


def test_files_that_cannot_be_filed_say_why(lib):
    from pypdf import PdfWriter
    w, b = PdfWriter(), io.BytesIO()
    w.add_blank_page(100, 100)
    w.encrypt("secret")
    w.write(b)
    lib.put("Acme/locked.pdf", b.getvalue())
    lib.put("Acme/broken.pdf", b"%PDF-1.4 nothing here")
    lib.put("Acme/text.pdf", b"hello")
    lib.put("Acme/only.docx", b"x")
    lib.put("Acme/both.docx", b"x")
    lib.put("Acme/both.pdf")
    why = {r["name"]: r["problem"] for r in lib.rows()}
    assert why == {"locked.pdf": "Locked with a password", "broken.pdf": "This PDF is damaged or can't be read", "text.pdf": "This is not a readable PDF",
                   "only.docx": "A Word file with no PDF. Save it as a PDF to file it", "both.pdf": None}
    bad = next(r for r in lib.rows() if r["name"] == "locked.pdf")
    assert lib.file(bad, **{"as": "new", "customer": "Acme", "item": "x"}).status_code == 400


def test_a_deleted_file_leaves_the_list_but_an_unreachable_folder_does_not(lib):
    lib.put("Acme/a.pdf")
    assert len(lib.rows()) == 1
    away = lib.root + "-away"
    os.rename(lib.root, away)
    with pytest.raises(lib.L.ProofError):
        lib.F.scan()
    os.rename(away, lib.root)
    assert len(lib.rows()) == 1
    os.remove(os.path.join(lib.root, "Acme", "a.pdf"))
    assert lib.rows() == []


def test_hidden_files_stay_hidden_until_they_change(lib):
    lib.put("Acme/a.pdf")
    r, = lib.rows()
    assert lib.post("/api/proofs/files/hide", {"ids": [r["id"]]}).get_json() == {"changed": 1}
    assert lib.rows() == [] and [x["hidden_by"] for x in lib.rows(True)] == ["Dana"]
    os.utime(r["path"], (5, 5))
    assert lib.rows() == []                                   # touched, not changed
    lib.put("Acme/a.pdf", pdf(["new art"]))
    assert len(lib.rows()) == 1
    lib.post("/api/proofs/files/hide", {"ids": [r["id"]]})
    lib.post("/api/proofs/files/hide", {"ids": [r["id"]], "hidden": False})
    assert len(lib.rows()) == 1


def test_the_old_registry_comes_first(lib, tmp_path, monkeypatch):
    book = tmp_path / "Proof_Registry.xlsx"
    book.write_bytes(b"x")
    assert lib.c.get("/api/proofs/files").get_json()["import_first"] is False
    monkeypatch.setattr(lib.L, "PROOF_REGISTRY", str(book))
    assert lib.c.get("/api/proofs/files").get_json()["import_first"] is True


def test_looking_in_the_background_reports_a_folder_that_is_gone(lib, monkeypatch):
    lib.put("Acme/a.pdf")
    lib.F.start_scan().join(20)
    s = lib.F.status()
    assert (s["running"], s["error"]) == (False, None) and s["at"]
    monkeypatch.setattr(lib.L, "PROOF_ROOT", os.path.join(lib.root, "nope"))
    lib.F.start_scan().join(20)
    assert "can't be reached" in lib.F.status()["error"]


# --- filing them ---------------------------------------------------------------------------------------------------

def test_file_as_a_new_proof(lib):
    path = lib.put("Acme/Blue.pdf", age_days=400)
    r, = lib.rows()
    out = lib.file(r, **{"as": "new", "customer": "Acme", "item": UPC, "width": "3", "height": "1", "note": "from email"})
    assert out.status_code == 201
    p = lib.proof(out.get_json()["proof_id"])
    v, = p["versions"]
    assert (p["proof"]["customer"], p["proof"]["item"], p["proof"]["label_size"], v["state"], v["notes"]) == ("Acme", UPC, "3.00 x 1.00", "awaiting", "from email")
    assert v["proof_date"] == r["date"] < "2026-12-01"         # the artwork's own date, not today's
    assert v["file_ok"] and v["pdf_path"] != path and os.path.isfile(path)
    assert lib.rows() == [] and lib.file(r, **{"as": "new", "customer": "Acme", "item": "other"}).status_code == 409


def test_file_as_an_approved_new_version(lib):
    old = add(lib, "Acme", UPC)
    lib.put(f"Acme/Art {UPC} rev B.pdf")
    r, = lib.rows()
    assert r["proof"] == {"id": old["proof_id"], "customer": "Acme", "item": UPC}
    out = lib.file(r, **{"as": "version", "proof_id": old["proof_id"], "approved": True, "on": "2026-12-10", "by": "Pat", "reference": "PO 7"})
    assert out.status_code == 201
    assert [v["state"] for v in lib.proof(old["proof_id"])["versions"]] == ["approved", "superseded"]


def test_nothing_is_filed_when_part_of_it_is_wrong(lib):
    lib.put("Acme/a.pdf")
    r, = lib.rows()
    new = {"as": "new", "customer": "Acme", "item": "One"}
    for bad in ({**new, "approved": True}, {**new, "date": "2999-01-01"}, {**new, "item": ""}, {"as": "version"}, {"as": "signed"}, {}):
        assert lib.file(r, **bad).status_code in (400, 404), bad
    assert lib.c.get("/api/proofs").get_json()["total"] == 0 and len(lib.rows()) == 1


def test_a_file_changed_since_it_was_found_is_not_filed(lib):
    lib.put("Acme/a.pdf")
    r, = lib.rows()
    lib.put("Acme/a.pdf", pdf(["swapped"]))
    out = lib.file(r, **{"as": "new", "customer": "Acme", "item": "One"})
    assert out.status_code == 409 and "changed since" in out.get_json()["error"]


def test_a_signed_copy_approves_its_version(lib):
    p = add(lib, "Acme", UPC, approved=False)
    path = lib.put("Acme/signed back.pdf", pdf([p["pf_number"] + " v1"], {"Approved": "Yes", "Changes needed": "Off", "Approved By": "Pat Lee", "Approval Date": "12/18/2026"}))
    r, = lib.rows()
    assert (r["signed"]["version_id"], r["signed"]["state"], r["approved_on"], r["approved_by"]) == (p["version_id"], "awaiting", "2026-12-18", "Pat Lee")
    assert lib.file(r, **{"as": "signed", "on": "2026-12-18", "by": "Pat Lee"}).status_code == 201
    v, = lib.proof(p["proof_id"])["versions"]
    assert (v["state"], v["approved_on"], v["approved_by"], v["approval_ref"]) == ("approved", "2026-12-18", "Pat Lee", "Signed copy: " + path)
    assert lib.rows() == []

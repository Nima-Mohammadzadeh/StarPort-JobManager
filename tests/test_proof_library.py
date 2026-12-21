"""Proofs library (proof_library.py)."""
import os
from datetime import datetime

import pytest

NOW = datetime(2026, 12, 21, 9, 0)
PDF = b"%PDF-1.4 demo proof"


@pytest.fixture
def lib(jm, tmp_path, monkeypatch):
    import proof_library as L
    monkeypatch.setattr(L, "PROOF_ROOT", str(tmp_path / "Proofs"))
    L.conn = jm.app.get_db()
    yield L
    L.conn.close()


def test_migration_adds_proof_tables(jm):
    conn = jm.app.get_db()
    cols = lambda t: [r[1] for r in conn.execute(f"PRAGMA table_info({t})")]
    assert cols("proofs") == ["id", "customer", "kind", "item", "description", "client_item_code", "label_size",
                              "width", "height", "inlay", "created_at", "updated_at"]
    assert cols("proof_versions") == ["id", "proof_id", "n", "pf_number", "state", "source", "pdf_path", "sha256",
                                      "spec", "proof_date", "notes", "approved_by", "approved_on", "approval_ref",
                                      "made_by", "created_at", "superseded_at"]
    assert cols("proof_log") == ["id", "ts", "proof_id", "version_id", "kind", "actor", "detail"]
    assert conn.execute("PRAGMA user_version").fetchone()[0] == jm.migrations.LATEST == 6


def test_proof_root_defaults_beside_the_registry(jm):
    assert jm.config.PROOF_ROOT == os.path.dirname(os.path.dirname(jm.config.PROOF_REGISTRY))


def _add(L, customer="Central", item="719195001340", pdf=PDF, **f):
    r = L.add_proof(L.conn, {"customer": customer, "item": item, **f}, pdf, "Dana", NOW)
    L.conn.commit()
    return r


def test_add_proof_files_the_pdf_and_logs(lib):
    r = _add(lib, description="3D PRO FINCH", label_size="1.764 x 0.718", inlay="EOS-241")
    d = lib.get(lib.conn, r["proof_id"])
    v = d["versions"][0]
    assert d["proof"]["kind"] == "upc" and d["proof"]["pending_state"] == "awaiting" and d["proof"]["approved_n"] is None
    assert (v["n"], v["state"], v["source"], v["made_by"]) == (1, "awaiting", "upload", "Dana")
    assert r["pf_number"].startswith("PF-") and len(r["pf_number"]) == 19
    assert v["pdf_path"] == os.path.join(lib.PROOF_ROOT, "Central", f"Central - {r['pf_number']} - 2026-12-21.pdf")
    assert open(v["pdf_path"], "rb").read() == PDF and v["file_ok"] and len(v["sha256"]) == 64
    assert [l["kind"] for l in d["log"]] == ["created"]


def test_item_name_makes_a_non_upc_proof(lib):
    r = _add(lib, customer="AB&R", item="Stock 3x1")
    assert lib.get(lib.conn, r["proof_id"])["proof"]["kind"] == "item"


def test_same_customer_and_item_twice_is_refused(lib):
    _add(lib)
    with pytest.raises(lib.ProofError) as e:
        _add(lib, customer="central")
    assert e.value.code == 409


def test_upload_rejects_non_pdf(lib):
    with pytest.raises(lib.ProofError) as e:
        _add(lib, pdf=b"PK\x03\x04 a spreadsheet")
    assert e.value.code == 400 and "not a PDF" in str(e.value)
    assert lib.search(lib.conn)["total"] == 0


def test_folder_name_is_safe(lib):
    r = _add(lib, customer='A/B: Co.', item="Tray tag")
    p = lib.get(lib.conn, r["proof_id"])["versions"][0]["pdf_path"]
    assert os.path.dirname(p) == os.path.join(lib.PROOF_ROOT, "A-B- Co") and os.path.isfile(p)
    assert os.path.basename(p) == f"A-B- Co - {r['pf_number']} - 2026-12-21.pdf"


def test_new_version_supersedes_an_unapproved_one_and_moves_its_file(lib):
    r1 = _add(lib)
    old = lib.get(lib.conn, r1["proof_id"])["versions"][0]["pdf_path"]
    r2 = lib.add_version(lib.conn, r1["proof_id"], PDF + b" v2", "Sam", NOW, note="logo moved"); lib.conn.commit()
    vs = lib.get(lib.conn, r1["proof_id"])["versions"]
    assert [(v["n"], v["state"]) for v in vs] == [(2, "awaiting"), (1, "superseded")]
    assert not os.path.exists(old)
    assert vs[1]["pdf_path"] == os.path.join(lib.PROOF_ROOT, "_Superseded_Proofs", r1["pf_number"], os.path.basename(old))
    assert vs[1]["file_ok"] and vs[0]["notes"] == "logo moved" and r2["pf_number"] != r1["pf_number"]


def test_second_proof_reuses_the_customers_folder(lib):
    r = _add(lib, customer="Central", item="Tray tag")
    old = lib.get(lib.conn, r["proof_id"])["versions"][0]["pdf_path"]
    moved = os.path.join(lib.PROOF_ROOT, "CENTRAL GARDEN", os.path.basename(old))
    os.makedirs(os.path.dirname(moved)); os.replace(old, moved)
    lib.conn.execute("UPDATE proof_versions SET pdf_path=?", (moved,)); lib.conn.commit()
    r2 = _add(lib, customer="central", item="Bin tag")
    assert os.path.dirname(lib.get(lib.conn, r2["proof_id"])["versions"][0]["pdf_path"]) == os.path.dirname(moved)


def test_search_words_filters_and_paging(lib):
    _add(lib, description="3D PRO FINCH", label_size="1.764 x 0.718")
    _add(lib, customer="Jakes Lures", item="052702100021", label_size="2.91 x 0.47")
    x = _add(lib, customer="AB&R", item="Stock 3x1", label_size="3.00 x 1.00")
    s = lambda **k: [p["item"] for p in lib.search(lib.conn, **k)["proofs"]]
    assert s() == ["Stock 3x1", "719195001340", "052702100021"]            # customer A to Z
    assert s(q="finch central") == ["719195001340"] and s(q="finch jakes") == []
    assert s(q=x["pf_number"][-6:]) == ["Stock 3x1"]
    assert s(q="100%") == [] and s(q="_") == []
    assert s(kind="item") == ["Stock 3x1"] and s(customer="jakes lures") == ["052702100021"]
    assert s(label_size="2.91 x 0.47") == ["052702100021"] and s(state="awaiting") == s() and s(state="approved") == []
    d = lib.search(lib.conn, per=10, page=9)
    assert (d["total"], d["page"], d["pages"]) == (3, 1, 1)
    assert d["customers"] == ["AB&R", "Central", "Jakes Lures"] and "3.00 x 1.00" in d["sizes"]
    assert lib.open_count(lib.conn) == 3


def test_update_proof_logs_what_changed(lib):
    r = _add(lib)
    lib.update_proof(lib.conn, r["proof_id"], {"inlay": "EOS-241", "description": "Finch 5LB"}, "Sam", NOW)
    d = lib.get(lib.conn, r["proof_id"])
    assert d["proof"]["inlay"] == "EOS-241" and d["log"][0]["kind"] == "edited" and "inlay" in d["log"][0]["detail"]

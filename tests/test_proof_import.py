# tests/test_proof_import.py
"""Proofs library: the one-time import of the Excel registry, and the export."""
import io
from datetime import datetime

import pytest
from openpyxl import Workbook, load_workbook

from proof_books import book, row, rev

NOW = datetime(2026, 12, 21, 9, 0)


@pytest.fixture
def lib(jm):
    from jobmanager.proofs import proof_library as L
    L.conn = jm.app.get_db()
    yield L
    L.conn.close()


def test_import_master_rows(lib, tmp_path):
    p = book(tmp_path / "r.xlsx", [
        row("PF-AAAAAAAAAAAAAAAA", notes='Customer approval record: {"date":"2026-11-25","reference":"1"}', desc="Finch 5LB"),
        row("PF-BBBBBBBBBBBBBBBB", cust="AB&R", item="Stock 3x1", kind="Non-UPC", size="3.00 x 1.00", w="3.00", h="1.00"),
        row("PF-CCCCCCCCCCCCCCCC", cust="Abetech", item="4x2 SSCC", kind="Review")])
    r = lib.import_registry(lib.conn, p, "Dana", NOW); lib.conn.commit()
    assert (r["added"], r["skipped"], r["revisions"], r["problems"]) == (3, 0, 0, [])
    d = lib.search(lib.conn)
    assert [(x["customer"], x["kind"], x["approved_n"]) for x in d["proofs"]] == [("AB&R", "item", 1), ("Abetech", "review", 1), ("Central", "upc", 1)]
    c = lib.get(lib.conn, d["proofs"][2]["id"])
    v = c["versions"][0]
    assert (v["pf_number"], v["state"], v["source"], v["proof_date"]) == ("PF-AAAAAAAAAAAAAAAA", "approved", "registry", "2026-11-25")
    assert (v["approved_on"], v["approval_ref"]) == ("2026-11-25", "1") and c["proof"]["description"] == "Finch 5LB"
    assert lib.get(lib.conn, d["proofs"][0]["id"])["proof"]["width"] == 3.0
    assert lib.open_count(lib.conn) == 0
    assert tuple(lib.conn.execute("SELECT kind, actor FROM proof_log ORDER BY id DESC").fetchone()) == ("imported", "Dana")


def test_import_twice_adds_nothing(lib, tmp_path):
    p = book(tmp_path / "r.xlsx", [row("PF-AAAAAAAAAAAAAAAA")])
    lib.import_registry(lib.conn, p, "Dana", NOW); lib.conn.commit()
    p = book(tmp_path / "r.xlsx", [row("PF-AAAAAAAAAAAAAAAA"), row("PF-DDDDDDDDDDDDDDDD", item="719195001357")])
    r = lib.import_registry(lib.conn, p, "Dana", NOW); lib.conn.commit()
    assert (r["added"], r["skipped"]) == (1, 1) and lib.search(lib.conn)["total"] == 2


def test_import_revisions_and_chains(lib, tmp_path):
    p = book(tmp_path / "r.xlsx", [row("PF-CURRENT000000000")],
             [rev("PF-OLDER00000000000", "PF-MIDDLE0000000000", at="2026-10-01 09:00:00"),
              rev("PF-MIDDLE0000000000", "PF-CURRENT000000000", at="2026-11-01 09:00:00"),
              rev("PF-ORPHAN0000000000", "PF-NOWHERE000000000", item="000000000000")])
    r = lib.import_registry(lib.conn, p, "Dana", NOW); lib.conn.commit()
    assert (r["added"], r["revisions"]) == (1, 2) and len(r["problems"]) == 1 and "PF-ORPHAN0000000000" in r["problems"][0]
    vs = lib.get(lib.conn, lib.search(lib.conn)["proofs"][0]["id"])["versions"]
    assert [(v["n"], v["pf_number"], v["state"]) for v in vs] == [
        (3, "PF-CURRENT000000000", "approved"), (2, "PF-MIDDLE0000000000", "superseded"), (1, "PF-OLDER00000000000", "superseded")]
    assert "_Superseded_Proofs" in vs[2]["pdf_path"] and vs[2]["superseded_at"] == "2026-10-01 09:00:00"


def test_import_odd_rows(lib, tmp_path):
    from datetime import date
    p = book(tmp_path / "r.xlsx", [
        row("PF-DATE000000000000", date=date(2026, 3, 7), w="wide", h=None),
        row("PF-NOCUST0000000000", cust=None), row("PF-NOITEM0000000000", item=None),
        row("PF-DATE000000000000", item="999"), ["not a proof row"], row("XX-1", item="111")])
    r = lib.import_registry(lib.conn, p, "Dana", NOW); lib.conn.commit()
    assert r["added"] == 1 and r["skipped"] == 1 and len(r["problems"]) == 3
    assert any("no customer" in x for x in r["problems"]) and any("no item" in x for x in r["problems"])
    d = lib.get(lib.conn, lib.search(lib.conn)["proofs"][0]["id"])
    assert d["versions"][0]["proof_date"] == "2026-03-07" and d["proof"]["width"] is None


def test_import_missing_or_bad_workbook(lib, tmp_path):
    with pytest.raises(lib.ProofError) as e:
        lib.import_registry(lib.conn, str(tmp_path / "nope.xlsx"), "Dana", NOW)
    assert e.value.code == 400 and "nope.xlsx" in str(e.value) and "not found" in str(e.value)
    bad = tmp_path / "bad.xlsx"; bad.write_bytes(b"this is not a workbook")
    wrong = tmp_path / "wrong.xlsx"; wb = Workbook(); wb.active.title = "Other"; wb.save(wrong)
    for f in (bad, wrong):
        with pytest.raises(lib.ProofError) as e:
            lib.import_registry(lib.conn, str(f), "Dana", NOW)
        assert e.value.code == 400 and "could not be read" in str(e.value)
    assert lib.search(lib.conn)["total"] == 0 and lib.conn.execute("SELECT COUNT(*) FROM proof_log").fetchone()[0] == 0


def test_export_round_trips_through_the_importer(lib, tmp_path):
    p = book(tmp_path / "r.xlsx", [row("PF-AAAAAAAAAAAAAAAA", desc="Finch 5LB"),
                                   row("PF-BBBBBBBBBBBBBBBB", cust="AB&R", item="Stock 3x1", kind="Non-UPC")])
    lib.import_registry(lib.conn, p, "Dana", NOW); lib.conn.commit()
    data = lib.export_workbook(lib.conn, "Dana", NOW); lib.conn.commit()
    ws = load_workbook(io.BytesIO(data))["Proof Registry"]
    rows = list(ws.iter_rows(values_only=True))
    assert list(rows[3]) == lib.EXPORT_HEADER and len(rows) == 6
    ab = next(r for r in rows[4:] if r[1] == "AB&R")
    assert (ab[0], ab[2], ab[3], ab[7], ab[11], ab[14]) == ("PF-BBBBBBBBBBBBBBBB", "Non-UPC", "Stock 3x1", "in", "PDF", "Approved")
    assert next(r for r in rows[4:] if r[1] == "Central")[19] == "Finch 5LB"
    assert lib.conn.execute("SELECT kind FROM proof_log ORDER BY id DESC").fetchone()[0] == "exported"
    out = tmp_path / "out.xlsx"; out.write_bytes(data)
    assert lib.import_registry(lib.conn, str(out), "Dana", NOW)["skipped"] == 2


def test_imported_proofs_keep_their_registry_dates(lib, tmp_path):
    from datetime import date
    p = book(tmp_path / "r.xlsx", [row("PF-AAAAAAAAAAAAAAAA", date="2025-03-04"),
                                   row("PF-BBBBBBBBBBBBBBBB", item="719195001357", date=date(2026, 5, 6)),
                                   row("PF-CCCCCCCCCCCCCCCC", item="719195001364", date="last spring")])
    lib.import_registry(lib.conn, p, "Dana", NOW); lib.conn.commit()
    got = {r["item"]: (r["created_at"], r["updated_at"]) for r in lib.conn.execute("SELECT * FROM proofs")}
    assert got == {"719195001340": ("2025-03-04 00:00:00",) * 2, "719195001357": ("2026-05-06 00:00:00",) * 2,
                   "719195001364": ("2026-12-21 09:00:00",) * 2}
    vs = dict(lib.conn.execute("SELECT pf_number, created_at FROM proof_versions").fetchall())
    assert vs["PF-AAAAAAAAAAAAAAAA"] == "2025-03-04 00:00:00" and vs["PF-CCCCCCCCCCCCCCCC"] == "2026-12-21 09:00:00"
    assert [x["item"] for x in lib.search(lib.conn, sort="updated")["proofs"]] == ["719195001340", "719195001357", "719195001364"]
    assert [x["item"] for x in lib.search(lib.conn, sort="updated", desc=True)["proofs"]][:2] == ["719195001364", "719195001357"]


def test_export_strips_control_characters_and_writes_formulas_as_text(lib, tmp_path):
    lib.import_registry(lib.conn, book(tmp_path / "r.xlsx", [row("PF-AAAAAAAAAAAAAAAA")]), "Dana", NOW)
    lib.conn.execute("UPDATE proofs SET item='=SUM(A1)', description='=1+1'")
    lib.conn.execute("UPDATE proof_versions SET notes=?", ("pasted\x0bfrom Outlook",)); lib.conn.commit()
    ws = load_workbook(io.BytesIO(lib.export_workbook(lib.conn, "Dana", NOW)))["Proof Registry"]
    r = ws[5]
    assert r[15].value == "pastedfrom Outlook"
    assert (r[3].value, r[3].data_type, r[19].value, r[19].data_type) == ("=SUM(A1)", "s", "=1+1", "s")

"""Proofs library (proof_library.py)."""
import os
from datetime import datetime

import pytest

NOW = datetime(2026, 12, 21, 9, 0)
PDF = b"%PDF-1.4 demo proof"


@pytest.fixture
def lib(jm, tmp_path, monkeypatch):
    from jobmanager.proofs import proof_library as L
    monkeypatch.setattr(L, "PROOF_ROOT", str(tmp_path / "Proofs"))
    L.conn = jm.app.get_db()
    yield L
    L.conn.close()


def test_migration_adds_proof_tables(jm):
    conn = jm.app.get_db()
    cols = lambda t: [r[1] for r in conn.execute(f"PRAGMA table_info({t})")]
    assert cols("proofs") == ["id", "customer", "kind", "item", "description", "client_item_code", "label_size",
                              "width", "height", "inlay", "created_at", "updated_at", "replaces_id"]
    assert cols("proof_versions") == ["id", "proof_id", "n", "pf_number", "state", "source", "pdf_path", "sha256",
                                      "spec", "proof_date", "notes", "approved_by", "approved_on", "approval_ref",
                                      "made_by", "created_at", "superseded_at", "asked_by", "needed_by", "request"]
    assert cols("proof_log") == ["id", "ts", "proof_id", "version_id", "kind", "actor", "detail"]
    assert conn.execute("PRAGMA user_version").fetchone()[0] == jm.migrations.LATEST >= 6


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


def test_search_looks_at_every_property(lib):
    _add(lib, customer="Jakes Lures", item="052702100021", label_size="2.91 x 0.47", inlay="EOS-430")
    x = _add(lib, customer="AB&R", item="Purple Square", width="3", height="1")
    lib.approve(lib.conn, x["version_id"], "2026-12-20", "Kim", "Kim said go", "Dana", NOW)
    s = lambda q: [p["item"] for p in lib.search(lib.conn, q=q)["proofs"]]
    for q in ("jakes 2.91", "jake's lures", "eos430", "2.91x.47", "2.91 X 0.47"):
        assert s(q) == ["052702100021"], q
    for q in ("abr", "3x1", "3 x 1", "kim said", "approved purple", x["pf_number"]):
        assert s(q) == ["Purple Square"], q
    assert s("jakes 12.91") == [] and s("052702100022") == []          # numbers are never guessed


def test_search_forgives_a_typo_only_when_nothing_matches_exactly(lib):
    _add(lib, customer="Jakes Lures", item="052702100021", label_size="2.91 x 0.47")
    _add(lib, customer="Jaks Tackle", item="Bin tag")
    d = lib.search(lib.conn, q="jaks")
    assert [p["item"] for p in d["proofs"]] == ["Bin tag"] and d["close"] is False
    d = lib.search(lib.conn, q="lurse 2.91")
    assert [p["item"] for p in d["proofs"]] == ["052702100021"] and d["close"] is True
    assert lib.search(lib.conn, q="zebra")["total"] == 0


def test_one_size_typed_differently_is_one_size(lib):
    spellings = ["3.00 x 1.00", "3.00 x1.00", "3.000 x 1.000 in", '3" X 1"', "1.77 x 0.72", "3 in round"]
    for i, text in enumerate(spellings):
        _add(lib, item=f"Tag {i}", label_size=text)
    d = lib.search(lib.conn, label_size="3.00 x 1.00")
    assert d["total"] == 4 and {p["label_size"] for p in d["proofs"]} == {"3.00 x 1.00"}
    assert d["sizes"] == ["1.77 x 0.72", "3 in round", "3.00 x 1.00"]
    assert lib.get(lib.conn, d["proofs"][0]["id"])["proof"]["label_size"] == "3.00 x 1.00"
    stored = {r[0] for r in lib.conn.execute("SELECT label_size FROM proofs")}
    assert stored == set(spellings)                                    # what was typed is kept, for Export


def test_sizes_the_team_counts_as_one(lib):
    for i, text in enumerate(["1.76 x 0.71", "1.764 x 0.7188", "3.81 x 0.500 in", "4.00 x 6.00", "6.00 x 4.00"]):
        _add(lib, item=f"Tag {i}", label_size=text)
    assert lib.search(lib.conn)["sizes"] == ["1.76 x 0.71", "3.825 x 0.50", "4.00 x 6.00", "6.00 x 4.00"]
    assert lib.search(lib.conn, label_size="1.76 x 0.71")["total"] == 2
    assert lib.search(lib.conn, q="1.76x0.71")["total"] == 2 and lib.search(lib.conn, q="3.825")["total"] == 1


def test_update_proof_logs_what_changed(lib):
    r = _add(lib)
    lib.update_proof(lib.conn, r["proof_id"], {"inlay": "EOS-241", "description": "Finch 5LB"}, "Sam", NOW)
    d = lib.get(lib.conn, r["proof_id"])
    assert d["proof"]["inlay"] == "EOS-241" and d["log"][0]["kind"] == "edited" and "inlay" in d["log"][0]["detail"]


def _approve(L, vid, on="2026-12-21", by="Kim (CS)", ref="RE: Finch proof"):
    L.approve(L.conn, vid, on, by, ref, "Dana", NOW); L.conn.commit()


def test_approve_saves_who_when_and_reference(lib):
    r = _add(lib)
    _approve(lib, r["version_id"])
    d = lib.get(lib.conn, r["proof_id"]); v = d["versions"][0]
    assert (v["state"], v["approved_on"], v["approved_by"], v["approval_ref"]) == ("approved", "2026-12-21", "Kim (CS)", "RE: Finch proof")
    assert d["proof"]["approved_n"] == 1 and d["proof"]["pending_state"] is None and lib.open_count(lib.conn) == 0
    assert d["log"][0]["kind"] == "approved" and d["log"][0]["actor"] == "Dana"


def test_approve_needs_all_three(lib):
    r = _add(lib)
    for args, word in ((("", "Kim", "ref"), "date"), (("2026-12-21", " ", "ref"), "who"), (("2026-12-21", "Kim", ""), "reference")):
        with pytest.raises(lib.ProofError) as e:
            lib.approve(lib.conn, r["version_id"], *args, "Dana", NOW)
        assert e.value.code == 400 and word in str(e.value)


def test_approved_version_stays_until_the_next_is_approved(lib):
    r1 = _add(lib); _approve(lib, r1["version_id"])
    r2 = lib.add_version(lib.conn, r1["proof_id"], PDF + b" v2", "Sam", NOW); lib.conn.commit()
    d = lib.get(lib.conn, r1["proof_id"])
    assert [(v["n"], v["state"]) for v in d["versions"]] == [(2, "awaiting"), (1, "approved")]
    assert (d["proof"]["approved_n"], d["proof"]["pending_n"], d["proof"]["pending_state"]) == (1, 2, "awaiting")
    assert lib.search(lib.conn, state="approved")["total"] == 1 == lib.search(lib.conn, state="awaiting")["total"]
    _approve(lib, r2["version_id"])
    vs = lib.get(lib.conn, r1["proof_id"])["versions"]
    assert [(v["n"], v["state"]) for v in vs] == [(2, "approved"), (1, "superseded")]
    assert "_Superseded_Proofs" in vs[1]["pdf_path"] and vs[1]["file_ok"]


def test_unapprove_brings_back_the_version_it_replaced(lib):
    r1 = _add(lib); _approve(lib, r1["version_id"])
    before = lib.get(lib.conn, r1["proof_id"])["versions"][0]["pdf_path"]
    r2 = lib.add_version(lib.conn, r1["proof_id"], PDF + b" v2", "Sam", NOW); lib.conn.commit()
    _approve(lib, r2["version_id"])
    lib.unapprove(lib.conn, r2["version_id"], "Dana", NOW); lib.conn.commit()
    d = lib.get(lib.conn, r1["proof_id"]); vs = d["versions"]
    assert [(v["n"], v["state"]) for v in vs] == [(2, "awaiting"), (1, "approved")]
    assert vs[1]["pdf_path"] == before and vs[1]["file_ok"] and vs[0]["approved_by"] is None
    assert d["log"][0]["kind"] == "unapproved"


def test_approve_stale_version(lib):
    r1 = _add(lib)
    lib.add_version(lib.conn, r1["proof_id"], PDF + b" v2", "Sam", NOW); lib.conn.commit()
    with pytest.raises(lib.ProofError) as e:
        _approve(lib, r1["version_id"])                       # v1 is superseded now
    assert e.value.code == 409 and "Superseded" in str(e.value)
    r = _add(lib, item="Other"); _approve(lib, r["version_id"])
    with pytest.raises(lib.ProofError) as e:
        _approve(lib, r["version_id"])                        # a second PC approving the same version
    assert e.value.code == 409
    assert [l["kind"] for l in lib.get(lib.conn, r["proof_id"])["log"]].count("approved") == 1
    with pytest.raises(lib.ProofError) as e:
        _approve(lib, 99999)
    assert e.value.code == 404


class _RaceConn:
    """Wraps a connection; after the first version read, runs `hook` (another PC acting) before the caller goes on."""
    def __init__(self, conn, hook):
        self.c, self.hook = conn, hook

    def execute(self, sql, *a):
        cur = self.c.execute(sql, *a)
        if self.hook and sql.startswith("SELECT * FROM proof_versions WHERE id"):
            row, hook, self.hook = cur.fetchone(), self.hook, None
            hook()
            return type("R", (), {"fetchone": lambda s: row})()
        return cur


def test_approve_and_unapprove_lose_a_race_cleanly(lib, jm):
    other = jm.app.get_db()
    r = _add(lib)
    def other_approves():
        lib.approve(other, r["version_id"], "2026-12-21", "First PC", "ref1", "Sam", NOW); other.commit()
    with pytest.raises(lib.ProofError) as e:
        lib.approve(_RaceConn(lib.conn, other_approves), r["version_id"], "2026-12-21", "Second PC", "ref2", "Dana", NOW)
    assert e.value.code == 409
    lib.conn.rollback()                                       # as a route does on an error
    d = lib.get(lib.conn, r["proof_id"])
    assert d["versions"][0]["approved_by"] == "First PC" and [l["kind"] for l in d["log"]].count("approved") == 1

    def other_unapproves():
        lib.unapprove(other, r["version_id"], "Sam", NOW); other.commit()
    with pytest.raises(lib.ProofError) as e:
        lib.unapprove(_RaceConn(lib.conn, other_unapproves), r["version_id"], "Dana", NOW)
    assert e.value.code == 409
    assert [l["kind"] for l in lib.get(lib.conn, r["proof_id"])["log"]].count("unapproved") == 1
    other.close()


@pytest.mark.parametrize("w, h, text", [(4, 2, "4.00 x 2.00"), (2.5, 1, "2.50 x 1.00"), (1.764, 0.7188, "1.764 x 0.7188"),
                                        (0.7188, 12, "0.7188 x 12.00")])
def test_size_label_matches_the_registry_style(lib, w, h, text):
    assert lib.size_label(w, h) == text


def _imported(L, tmp_path, item="719195001340", size="4.00 x 2.00", w=4, h=2):
    from proof_books import book, row
    p = book(tmp_path / f"r{item}.xlsx", [row("PF-" + item[-16:].rjust(16, "A"), item=item, size=size, w=w, h=h)])
    L.import_registry(L.conn, p, "Dana", NOW); L.conn.commit()
    return L.conn.execute("SELECT id FROM proofs WHERE item=?", (item,)).fetchone()[0]


def _page_edit(L, pid, **change):
    """Save the Edit dialog as the page does: every field, with width and height as typed."""
    p = L.get(L.conn, pid)["proof"]
    fields = {k: p[k] for k in ("customer", "kind", "item", "description", "client_item_code", "inlay")}
    fields.update(width=f"{p['width']:g}" if p["width"] else "", height=f"{p['height']:g}" if p["height"] else "")
    fields.update(change)
    L.update_proof(L.conn, pid, fields, "Sam", NOW); L.conn.commit()
    return L.get(L.conn, pid)


def test_editing_an_imported_proof_keeps_its_size_text(lib, tmp_path):
    pid = _imported(lib, tmp_path)
    d = _page_edit(lib, pid, description="Finch 5LB", label_size="4 x 2")       # label_size as the old page sent it
    assert d["proof"]["label_size"] == "4.00 x 2.00" and d["log"][0]["detail"] == "Changed description"
    odd = _imported(lib, tmp_path, item="719195001357", size="1.764 x 0.7188", w=1.764, h=0.7188)
    assert _page_edit(lib, odd, description="Tray")["proof"]["label_size"] == "1.76 x 0.71"       # shown as one size
    assert lib.conn.execute("SELECT label_size FROM proofs WHERE id=?", (odd,)).fetchone()[0] == "1.764 x 0.7188"


def test_changing_width_or_height_rewrites_the_size_text(lib, tmp_path):
    pid = _imported(lib, tmp_path)
    d = _page_edit(lib, pid, width="4.5")
    assert d["proof"]["label_size"] == "4.50 x 2.00" and d["log"][0]["detail"] == "Changed width, label_size"
    d = _page_edit(lib, pid, width="", height="")
    assert (d["proof"]["width"], d["proof"]["height"], d["proof"]["label_size"]) == (None, None, None)


def test_new_and_imported_proofs_of_one_size_share_a_size_entry(lib, tmp_path):
    _imported(lib, tmp_path)
    r = _add(lib, item="Bin tag", width="4", height="2", label_size="4 x 2")
    assert lib.get(lib.conn, r["proof_id"])["proof"]["label_size"] == "4.00 x 2.00"
    assert lib.search(lib.conn)["sizes"] == ["4.00 x 2.00"]
    r = _add(lib, item="Text only", label_size="3 in round")                 # no numbers: the text is kept
    assert lib.get(lib.conn, r["proof_id"])["proof"]["label_size"] == "3 in round"


def test_registry_pdfs_never_move(lib, tmp_path):
    from proof_books import book, row, rev
    reg = tmp_path / "Registry"; reg.mkdir()
    cur, old = reg / "current.pdf", reg / "older.pdf"
    cur.write_bytes(PDF + b" registry current"); old.write_bytes(PDF + b" registry older")
    master = row("PF-CURRENT000000000"); master[9] = str(cur)
    older = rev("PF-OLDER00000000000", "PF-CURRENT000000000"); older[-1] = str(old)
    wb = book(tmp_path / "r.xlsx", [master], [older])
    files = {str(cur): cur.read_bytes(), str(old): old.read_bytes()}

    def unmoved(step):
        for path, data in files.items():
            assert os.path.isfile(path) and open(path, "rb").read() == data, f"{path} after {step}"
        got = dict(lib.conn.execute("SELECT pf_number, pdf_path FROM proof_versions WHERE source='registry'").fetchall())
        assert got == {"PF-CURRENT000000000": str(cur), "PF-OLDER00000000000": str(old)}, step

    lib.import_registry(lib.conn, wb, "Dana", NOW); lib.conn.commit(); unmoved("import")
    pid = lib.conn.execute("SELECT proof_id FROM proof_versions WHERE pf_number='PF-CURRENT000000000'").fetchone()[0]
    r = lib.add_version(lib.conn, pid, PDF + b" v3", "Sam", NOW); lib.conn.commit(); unmoved("add version")
    _approve(lib, r["version_id"]); unmoved("approve")
    assert lib.conn.execute("SELECT state FROM proof_versions WHERE pf_number='PF-CURRENT000000000'").fetchone()[0] == "superseded"
    lib.unapprove(lib.conn, r["version_id"], "Dana", NOW); lib.conn.commit(); unmoved("undo approval")
    _approve(lib, r["version_id"]); unmoved("approve again")
    lib.import_registry(lib.conn, wb, "Dana", NOW); lib.conn.commit(); unmoved("import again")


@pytest.mark.parametrize("bad", ["inf", "1e999", "nan", "0", "-1", float("inf")])
def test_width_and_height_must_be_finite_and_above_zero(lib, bad):
    for k in ("width", "height"):
        with pytest.raises(lib.ProofError) as e:
            _add(lib, item=f"New {k}", **{"width": "4", "height": "2", k: bad})
        assert e.value.code == 400 and str(e.value) == "Width and height must be numbers above zero."
        lib.conn.rollback()
    assert lib.search(lib.conn)["total"] == 0
    r = _add(lib, width="4", height="2")
    for k in ("width", "height"):
        with pytest.raises(lib.ProofError) as e:
            lib.update_proof(lib.conn, r["proof_id"], {k: bad}, "Sam", NOW)
        assert e.value.code == 400 and str(e.value) == "Width and height must be numbers above zero."
        lib.conn.rollback()
    p = lib.get(lib.conn, r["proof_id"])
    assert (p["proof"]["width"], p["proof"]["height"]) == (4.0, 2.0) and [l["kind"] for l in p["log"]] == ["created"]


def test_no_proofs_folder_refuses_uploads(lib, monkeypatch, tmp_path):
    r = _add(lib)
    monkeypatch.setattr(lib, "PROOF_ROOT", "")
    monkeypatch.chdir(tmp_path)
    before = sorted(p.name for p in tmp_path.iterdir())
    no_folder = "No proofs folder is set. Add folder under [proofs] in config.ini."
    for call in (lambda: _add(lib, customer="New Co", item="Bin tag"), lambda: lib.add_version(lib.conn, r["proof_id"], PDF, "Sam", NOW)):
        with pytest.raises(lib.ProofError) as e:
            call()
        assert e.value.code == 400 and str(e.value) == no_folder
        lib.conn.rollback()
    assert lib.search(lib.conn)["total"] == 1 and lib.get(lib.conn, r["proof_id"])["proof"]["versions"] == 1
    assert sorted(p.name for p in tmp_path.iterdir()) == before          # nothing filed in the working folder

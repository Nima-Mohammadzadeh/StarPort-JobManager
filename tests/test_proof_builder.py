"""Proof builder: drafts, the proof PDF and the inlays list (proof_library.py, proof_pdf.py, /api/proofs)."""
import base64
import copy
import hashlib
import io
import json
import os
import re
from datetime import datetime

import pytest

NOW = datetime(2026, 12, 21, 9, 0)
PDF = b"%PDF-1.4 demo proof"
UPC = "719195001340"


def spec(size="L", checks=None, **fields):
    """A finished MCC-style spec as the builder sends it."""
    f = {"customer": "Central", "ref": "", "qty": "", "desc": "3D PRO FINCH", "item": "134-A", "upc": UPC, "scheme": "SGTIN-96",
         "gcp": "0719195", "serial": "26000000001", "inlay": "EOS-241-M830", "clientcode": "C-9", "dmnumber": "N/A",
         "locking": "Permalock", "printcolor": "Black", "offs": "", "xtra": "", **fields}
    return {"v": 1, "size": size, "w": 1.764, "h": 0.718, "fields": f,
            "checks": {"sd": True, "sn": True, "su": True, "sb": False, **(checks or {})}}


@pytest.fixture
def lib(jm, tmp_path, monkeypatch):
    from jobmanager.proofs import proof_library as L
    monkeypatch.setattr(L, "PROOF_ROOT", str(tmp_path / "Proofs"))
    L.conn = jm.app.get_db()
    yield L
    L.conn.close()


def save(L, s, pid=None, base=None):
    r = L.save_draft(L.conn, pid, s, base, "Dana", NOW)
    L.conn.commit()
    return r


def file(L, r, pdf=PDF):
    out = L.file_draft(L.conn, r["version_id"], r["spec"], pdf, "Dana", NOW)
    L.conn.commit()
    return out


def refused(L, fn, *a, **k):
    with pytest.raises(L.ProofError) as e:
        fn(*a, **k)
    L.conn.rollback()
    return e.value


def pdfs(tmp_path):
    return [f for _, _, fs in os.walk(tmp_path / "Proofs") for f in fs]


# --- engine and server agree ---------------------------------------------------------------------------------------

def test_mcc_sample_epc(jm):
    from jobmanager.output import generators
    assert generators.generate_epc(UPC, 26000000001) == "30342BE56C0021860DB88401"


# --- drafts --------------------------------------------------------------------------------------------------------

def test_first_save_makes_a_proof_and_one_draft(lib):
    r = save(lib, spec())
    d = lib.get(lib.conn, r["proof_id"])
    p, v = d["proof"], d["versions"][0]
    assert (p["customer"], p["item"], p["kind"], p["description"], p["client_item_code"], p["inlay"]) == \
           ("Central", UPC, "upc", "3D PRO FINCH", "C-9", "EOS-241-M830")
    assert (p["width"], p["height"], p["pending_state"]) == (1.764, 0.718, "draft")
    assert (v["state"], v["source"], v["n"], v["pdf_path"], v["file_ok"], v["made_by"]) == ("draft", "builder", 1, None, False, "Dana")
    assert re.fullmatch(r"PF-[0-9A-F]{16}", v["pf_number"]) and v["pf_number"] == r["pf_number"]
    assert v["spec"] == r["spec"] and json.loads(v["spec"]) == spec()
    assert lib.open_count(lib.conn) == 1


def test_saving_again_updates_the_same_draft(lib):
    a = save(lib, spec())
    b = save(lib, spec(notes="call first"), a["proof_id"], a["spec"])
    assert (b["version_id"], b["pf_number"], b["n"]) == (a["version_id"], a["pf_number"], 1)
    d = lib.get(lib.conn, a["proof_id"])
    assert len(d["versions"]) == 1 and json.loads(d["versions"][0]["spec"])["fields"]["notes"] == "call first"
    assert d["log"][0]["kind"] == "saved"


def test_a_draft_only_proof_follows_the_label(lib):
    a = save(lib, spec(customer="Centrall", upc=""))
    assert lib.get(lib.conn, a["proof_id"])["proof"]["item"] == "134-A"
    save(lib, spec(), a["proof_id"], a["spec"])
    p = lib.get(lib.conn, a["proof_id"])["proof"]
    assert (p["customer"], p["item"], p["kind"]) == ("Central", UPC, "upc")


def test_item_is_the_upc_then_the_item_number_then_the_description(lib):
    item = lambda **k: lib.fields_from_spec(spec(**k))["item"]
    assert item(upc="7191950-0134") == UPC                       # 11 digits: the check digit is added, as on the label
    assert item(upc="719195001341") == "134-A"                   # not a UPC, so not the proof's name
    assert item(upc="") == "134-A" and item(upc="", item="") == "3D PRO FINCH"
    assert item(checks={"nsUpc": True}) == "134-A"


def test_saving_over_someone_elses_change_is_refused(lib):
    a = save(lib, spec())
    save(lib, spec(notes="Sam's change"), a["proof_id"], a["spec"])
    e = refused(lib, save, lib, spec(notes="mine"), a["proof_id"], a["spec"])
    assert e.code == 409 and "reload" in str(e).lower()
    assert "Sam's change" in lib.get(lib.conn, a["proof_id"])["versions"][0]["spec"]
    assert refused(lib, save, lib, spec(), a["proof_id"], None).code == 409      # a second Revise of the same proof
    file(lib, {**a, "spec": lib.get(lib.conn, a["proof_id"])["versions"][0]["spec"]})
    assert refused(lib, save, lib, spec(), a["proof_id"], a["spec"]).code == 409  # its PDF was made meanwhile


def test_revising_leaves_the_approved_version_in_use(lib):
    a = file(lib, save(lib, spec()))
    lib.approve(lib.conn, a["version_id"], "2026-12-20", "Kim", "RE: proof", "Dana", NOW)
    save(lib, spec(desc="NEW NAME", customer="Other"), a["proof_id"], None)
    d = lib.get(lib.conn, a["proof_id"])
    assert [(v["n"], v["state"]) for v in d["versions"]] == [(2, "draft"), (1, "approved")]
    assert (d["proof"]["approved_n"], d["proof"]["pending_n"]) == (1, 2)
    assert (d["proof"]["description"], d["proof"]["customer"]) == ("3D PRO FINCH", "Central")   # not until its PDF is made


def test_pdf_turns_the_draft_into_awaiting_and_supersedes_older_unapproved(lib):
    a = file(lib, save(lib, spec()))
    b = save(lib, spec(desc="NEW NAME", notes=""), a["proof_id"], None)
    r = file(lib, b)
    assert r["pf_number"] == b["pf_number"]
    d = lib.get(lib.conn, a["proof_id"])
    v = d["versions"][0]
    assert [(x["n"], x["state"]) for x in d["versions"]] == [(2, "awaiting"), (1, "superseded")]
    assert v["file_ok"] and os.path.basename(v["pdf_path"]) == f"Central - {r['pf_number']} - 2026-12-21.pdf"
    assert v["proof_date"] == "2026-12-21" and len(v["sha256"]) == 64
    assert d["proof"]["description"] == "NEW NAME" and "pdf" in [x["kind"] for x in d["log"]]


def test_blank_fields_do_not_wipe_an_existing_proof(lib):
    a = file(lib, save(lib, spec()))
    file(lib, save(lib, spec(desc="", clientcode=""), a["proof_id"], None))
    p = lib.get(lib.conn, a["proof_id"])["proof"]
    assert (p["description"], p["client_item_code"]) == ("3D PRO FINCH", "C-9")


def test_filing_the_same_draft_twice_is_refused(lib, tmp_path):
    a = save(lib, spec())
    file(lib, a)
    assert refused(lib, file, lib, a).code == 409
    assert len(pdfs(tmp_path)) == 1


def test_filing_an_older_save_is_refused(lib, tmp_path):
    a = save(lib, spec())
    save(lib, spec(notes="x"), a["proof_id"], a["spec"])
    assert refused(lib, file, lib, a).code == 409 and pdfs(tmp_path) == []


def test_new_proof_for_an_item_that_has_one_is_refused(lib):
    save(lib, spec())
    e = refused(lib, save, lib, spec())
    assert e.code == 409 and str(e) == lib.DUPLICATE


def test_a_proof_needs_a_customer_and_a_name(lib):
    assert "customer" in str(refused(lib, save, lib, spec(customer=" ")))
    assert refused(lib, save, lib, spec(upc="", item="", desc="")).code == 400
    for bad in (None, [], {"fields": 3}, {"size": "L"}):
        assert "not a label spec" in str(refused(lib, save, lib, bad))


def test_a_draft_only_proof_is_not_in_the_export(lib):
    from openpyxl import load_workbook
    save(lib, spec(customer="Draft Co"))
    a = file(lib, save(lib, spec()))
    save(lib, spec(notes="v2"), a["proof_id"], None)
    rows = list(load_workbook(io.BytesIO(lib.export_workbook(lib.conn, "Dana", NOW))).active.iter_rows(min_row=5, values_only=True))
    assert [(r[1], r[0]) for r in rows] == [("Central", a["pf_number"])]


def test_oversized_spec_is_refused(lib):
    big = json.dumps([{"id": "x1", "k": "img", "src": "data:image/png;base64," + "A" * lib.SPEC_LIMIT}])
    e = refused(lib, save, lib, spec(xtra=big))
    assert str(e) == "The images on this label are too big. Use smaller ones."


def test_uploading_a_pdf_keeps_the_drafts_label_for_revise(lib):
    a = file(lib, save(lib, spec()))
    save(lib, spec(notes="half done"), a["proof_id"], None)
    lib.add_version(lib.conn, a["proof_id"], PDF, "Sam", NOW)
    vs = lib.get(lib.conn, a["proof_id"])["versions"]
    assert [(v["n"], v["state"], "half done" in (v["spec"] or "")) for v in vs] == \
           [(3, "awaiting", False), (2, "superseded", True), (1, "superseded", False)]    # only the newest label is sent


# --- the proof page and its PDF ------------------------------------------------------------------------------------

ART = '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 10 10"><text>A &lt;b&gt;</text></svg>'
ROWS = [["Customer", 'A&B "Seeds" <b>'], ["EPC Hex Value", "30342BE56C0021860DB88401"]]


@pytest.fixture
def api(lib, jm, monkeypatch):
    from jobmanager.output import rollprint

    def fake_pdf(html_path, pdf_path, **k):
        with open(html_path, encoding="utf-8") as f:
            c.pages.append(f.read())
        with open(pdf_path, "wb") as f:
            f.write(PDF)
    monkeypatch.setattr(rollprint, "to_pdf", fake_pdf)
    c = jm.app.app.test_client()
    c.H, c.pages, c.lib = {"X-Operator": "Dana"}, [], lib
    return c


def post_draft(c, s=None, pid=None, base=None):
    return c.post("/api/proofs/drafts", json={"proof_id": pid, "spec": s or spec(), "base": base}, headers=c.H)


def make(c, d, **k):
    return c.post(f"/api/proofs/versions/{d['version_id']}/make-pdf", headers=c.H,
                  json={"base": d["spec"], "art": ART, "rows": ROWS, **k})


def state(c, d):
    return c.get(f"/api/proofs/{d['proof_id']}").get_json()["versions"][0]["state"]


def test_page_has_the_bar_line_and_footer(jm):
    from jobmanager.proofs import proof_pdf
    h = proof_pdf.page_html(ART, ROWS, "EOS-241-M830", "PF-0011223344556677", 2)
    assert "RFID Tag: EOS 241<" in h and "PF-0011223344556677 · v2" in h
    assert "TAG PLACEMENT AS SEEN THROUGH THE FACE OF THE LABEL. TAG ORIENTATION MAY VARY." in h
    assert "size:8.5in 11in" in h
    assert "RFID Tag: Custom<" in proof_pdf.page_html(ART, ROWS, "Custom", "PF-1", 1)
    assert h.count('<div class="mark" aria-hidden="true">RFID</div>') == 1 and "opacity:.05}" in h       # in the middle of the page
    assert ".mark{position:absolute;z-index:-1;" in h and ".page{position:relative;isolation:isolate;" in h        # behind everything


def test_page_escapes_rows_and_embeds_art_as_an_image(jm):
    from jobmanager.proofs import proof_pdf
    h = proof_pdf.page_html(ART, ROWS, "<i>x</i>", "PF-1", 1)
    assert "A&amp;B &quot;Seeds&quot; &lt;b&gt;" in h and "<b>" not in h and "<i>" not in h and "<svg" not in h
    data = re.search(r'src="data:image/svg\+xml;base64,([^"]+)"', h)[1]
    assert base64.b64decode(data).decode() == ART


def test_saving_a_draft_over_the_api(api):
    r = post_draft(api)
    d = r.get_json()
    assert r.status_code == 200 and state(api, d) == "draft"
    again = post_draft(api, spec(notes="x"), d["proof_id"], d["spec"])
    assert again.status_code == 200 and again.get_json()["version_id"] == d["version_id"]
    assert post_draft(api, spec(), d["proof_id"], d["spec"]).status_code == 409
    assert api.post("/api/proofs/drafts", json={}, headers=api.H).status_code == 400
    assert api.post("/api/proofs/drafts", json=[1], headers=api.H).status_code == 400
    assert api.post("/api/proofs/drafts", json={"spec": spec(), "proof_id": {"a": 1}}, headers=api.H).status_code == 400


def test_make_pdf_files_it_and_marks_awaiting(api):
    d = post_draft(api).get_json()
    r = make(api, d)
    assert r.status_code == 200 and r.get_json()["pf_number"] == d["pf_number"]
    g = api.get(f"/api/proofs/{d['proof_id']}").get_json()
    assert g["versions"][0]["state"] == "awaiting" and g["versions"][0]["file_ok"]
    assert d["pf_number"] + " · v1" in api.pages[0]
    assert api.get(f"/api/proofs/versions/{d['version_id']}/pdf").data == PDF
    assert make(api, d).status_code == 409 and len(api.pages) == 1        # pressed twice


def test_waiting_tick_blocks_the_pdf(api):
    d = post_draft(api, spec(checks={"nsItem": True, "nsPlen": True})).get_json()
    r = make(api, d)
    assert r.status_code == 400 and r.get_json()["error"] == "Waiting on the customer: item number, company prefix."
    assert state(api, d) == "draft" and api.pages == []


def test_missing_locking_status_blocks_the_pdf(api):
    d = post_draft(api, spec(locking="")).get_json()
    r = make(api, d)
    assert r.status_code == 400 and r.get_json()["error"] == "Choose the locking status"


def test_bad_drawing_or_rows_are_refused(api):
    d = post_draft(api).get_json()
    for k in ({"art": "<html>"}, {"art": None}, {"rows": []}, {"rows": [["a"]]}, {"rows": "x"}, {"rows": [["a", 3]]}):
        assert make(api, d, **k).status_code == 400
    assert state(api, d) == "draft" and api.pages == []


def test_no_browser_keeps_the_draft(api, monkeypatch):
    from jobmanager.output import rollprint
    monkeypatch.undo()
    monkeypatch.setattr(api.lib, "PROOF_ROOT", os.path.join(api.lib.PROOF_ROOT or ".", "x"))
    monkeypatch.setattr(rollprint, "find_browser", lambda: None)
    d = post_draft(api).get_json()
    r = make(api, d)
    msg = r.get_json()["error"]
    assert r.status_code == 500 and msg.endswith("The draft is saved.") and "Edge or Chrome" in msg and "roll sheet" not in msg
    assert state(api, d) == "draft"


def test_unwritable_proofs_folder_keeps_the_draft(api, tmp_path, monkeypatch):
    (tmp_path / "blocked").write_text("a file, not a folder")
    monkeypatch.setattr(api.lib, "PROOF_ROOT", str(tmp_path / "blocked"))
    d = post_draft(api).get_json()
    r = make(api, d)
    assert r.status_code == 400 and r.get_json()["error"].endswith("The draft is saved.")
    assert state(api, d) == "draft"


def test_a_draft_has_no_pdf_to_open_or_print(api):
    d = post_draft(api).get_json()
    assert api.get(f"/api/proofs/versions/{d['version_id']}/pdf").status_code == 404
    assert api.post(f"/api/proofs/versions/{d['version_id']}/print").status_code == 404
    assert api.post(f"/api/proofs/versions/{d['version_id']}/approve", headers=api.H,
                    json={"on": "2026-12-21", "by": "K", "reference": "r"}).status_code == 409


# --- inlays --------------------------------------------------------------------------------------------------------

PNG = "data:image/png;base64," + base64.b64encode(b"\x89PNG\r\n\x1a\n" + b"0" * 40).decode()
SVG = "data:image/svg+xml;base64," + base64.b64encode(b'<?xml version="1.0"?><svg xmlns="http://www.w3.org/2000/svg"/>').decode()


SIX = {"EOS-241-M830", "EOS-261-M830", "EOS-261-M730", "EOS-430", "EOS-300-M730", "EOS-450-M730"}


def test_six_inlays_to_start_with(api):
    rows = [r for r in api.get("/api/inlays").get_json() if r["name"] in SIX]
    assert {r["name"]: r["size_key"] for r in rows} == {
        "EOS-241-M830": "L", "EOS-261-M830": "Y", "EOS-261-M730": "Y", "EOS-430": "S", "EOS-300-M730": "B", "EOS-450-M730": "W"}
    assert all(r["drawing"] for r in rows)
    svg = base64.b64decode(next(r["drawing"] for r in rows if r["name"] == "EOS-241-M830").split(",")[1]).decode()
    assert 'width="42mm" height="16.000mm"' in svg
    for r in rows:              # what the app starts with is something it would accept
        assert api.post("/api/inlays", json=r, headers=api.H).status_code == 200


def test_a_missing_antenna_file_does_not_stop_the_update(jm, monkeypatch, tmp_path):
    import sqlite3
    monkeypatch.setattr(jm.migrations, "INLAY_ART", str(tmp_path / "none"))
    conn = sqlite3.connect(":memory:")
    jm.migrations._v7_inlays(conn)
    assert conn.execute("SELECT COUNT(*), COUNT(drawing) FROM inlays").fetchone() == (6, 0)


def test_the_inlay_library_is_on_the_list(jm, api):
    import sqlite3
    rows = {r["name"]: r for r in api.get("/api/inlays").get_json()}
    assert len(rows) == 6 + 263 and len({jm.app._inlay_key(n) for n in rows}) == len(rows) and all(r["drawing"] for r in rows.values())
    for r in rows.values():
        assert r["drawing"].startswith("data:image/") and len(r["name"]) <= 60 and r["size_key"] in (None, "L", "Y", "S", "B", "W")
    # what the stock list runs has a drawing under the same name.
    with sqlite3.connect(jm.config.DB_PATH) as c:
        stock = {r[0] for r in c.execute("SELECT DISTINCT inlay FROM stock_parts")}
    assert not stock - set(rows)
    # looks like EOS-510-M730, BT359 R6P and Dogbone G2iL, but the team uses these as inlays of their own
    assert {"EOS-510", "BT359", "Dogbone-X"} <= set(rows)
    assert {n: rows[n]["size_key"] for n in ("EOS-241-M730", "EOS-430-M830", "TX 7010 U9", "Nova M730")} == \
        {"EOS-241-M730": "L", "EOS-430-M830": "S", "TX 7010 U9": "W", "Nova M730": None}


def test_the_library_leaves_the_teams_own_inlays_alone(jm):
    import sqlite3
    conn = sqlite3.connect(":memory:")
    jm.migrations._v7_inlays(conn)
    conn.executemany("INSERT INTO inlays VALUES (?,?,?)", [("eos 500 m830", "W", "mine"), ("Tx7010-U9", "L", None)])
    for _ in range(2):                # safe to run twice
        jm.migrations._v18_inlay_library(conn)
    got = {n: (k, d) for n, k, d in conn.execute("SELECT name, size_key, drawing FROM inlays")}
    assert got["eos 500 m830"] == ("W", "mine") and "EOS-500-M830" not in got
    assert got["Tx7010-U9"][0] == "L" and got["Tx7010-U9"][1].startswith("data:image/png") and "TX 7010 U9" not in got
    assert got["EOS-241-M830"][1].startswith("data:image/svg") and len(got) == 6 + 263


def _as_in_420(jm, conn):
    """Put back the names 4.2.0 listed twice, as far as their pictures are still here."""
    M, put = jm.migrations, []
    files = {now[0]: now[2] for _, _, now in M._TWICE if now}
    for name, sha, now in M._TWICE:
        file = now[2] if now else "aln-9710-squig.png" if name == "ALN-9710 Squig New" else None
        if file and hashlib.sha256(M._library_art(file).encode()).hexdigest()[:16] == sha:
            put.append(name)
            conn.execute("INSERT INTO inlays VALUES (?, NULL, ?)", (name, M._library_art(file)))
    conn.executemany("DELETE FROM inlays WHERE name=?", [(n,) for n in files])
    conn.commit()
    return put


def test_the_inlays_420_listed_twice_are_taken_off(jm):
    M = jm.migrations
    with jm.app.DB.connect() as conn:
        names = lambda: {r[0] for r in conn.execute("SELECT name FROM inlays")}
        before = names()
        put = _as_in_420(jm, conn)
        assert len(put) == 14 and "EOS-340-M730" not in names()
        for _ in range(2):            # safe to run twice
            M._v19_inlays_once(conn)
            assert names() == before
        assert conn.execute("SELECT size_key, drawing IS NOT NULL FROM inlays WHERE name='AD SONIC M830'").fetchone()[:] == ("Y", 1)


def test_an_inlay_in_use_or_changed_by_the_team_stays(jm, api):
    M, jid = jm.migrations, jm.job(1)["job"]["id"]
    s = spec(); s["fields"]["inlay"] = "EOS-402-U9 Chip Leading"
    post_draft(api, s)
    with jm.app.DB.connect() as conn:
        _as_in_420(jm, conn)
        conn.execute("UPDATE jobs SET inlay_type='eos-340-m730 chip leading' WHERE id=?", (jid,))
        conn.execute("UPDATE stock_parts SET inlay='EOS-350-U9 Chip Leading' WHERE rowid=(SELECT MIN(rowid) FROM stock_parts)")
        conn.execute("UPDATE inlays SET size_key='L' WHERE name='EOS-430-U9 Chip Leading'")
        conn.execute("UPDATE inlays SET drawing=? WHERE name='TX 9319A U9 Chip Trailing'", (PNG,))
        conn.execute("DELETE FROM inlays WHERE name='EOS-791-M730 1C'")          # the team took this one off: it does not come back
        M._v19_inlays_once(conn)
        left = {r[0] for r in conn.execute("SELECT name FROM inlays")}
    kept = {"EOS-340-M730 Chip Leading", "EOS-350-U9 Chip Leading", "EOS-402-U9 Chip Leading", "EOS-430-U9 Chip Leading", "TX 9319A U9 Chip Trailing"}
    assert {t[0] for t in M._TWICE} & left == kept
    assert not {"EOS-340-M730", "EOS-791-M730"} & left and {"EOS-510", "BT359", "Dogbone-X", "EOS-510-M730"} <= left


def test_an_inlay_is_never_listed_twice(jm, api):
    r = api.post("/api/inlays", json={"name": "tx4216-m730"}, headers=api.H)
    assert r.status_code == 400 and "TX 4216 M730" in r.get_json()["error"]
    with jm.app.DB.connect() as conn:
        assert jm.job(1)["job"]["id"]
        conn.execute("UPDATE jobs SET inlay_type='tx4216 m730'"); conn.commit()
    names = api.get("/api/meta").get_json()["inlays"]
    assert "TX 4216 M730" in names and len({jm.app._inlay_key(n) for n in names}) == len(names)


def test_unchanged_inlays_are_not_sent_again(api):
    first = api.get("/api/inlays")
    again = {"If-None-Match": first.headers["ETag"]}
    assert api.get("/api/inlays", headers=again).status_code == 304
    api.post("/api/inlays", json={"name": "X-1"}, headers=api.H)
    assert api.get("/api/inlays", headers=again).status_code == 200


def _offered(api):
    """What the Inlay boxes offer, and what the builder and Settings mark as offered."""
    return set(api.get("/api/meta").get_json()["inlays"]), {r["name"] for r in api.get("/api/inlays").get_json() if r["shown"]}


def test_inlay_boxes_offer_the_stock_lists_inlays(jm, api):
    with jm.app.DB.connect() as conn:
        stock = {r[0] for r in conn.execute("SELECT inlay FROM stock_parts")}
        assert _offered(api) == (stock, stock) and len(stock) == 14
        assert len(api.get("/api/inlays").get_json()) == 269           # the others are still there
        # a job that runs another inlay keeps it, and doesn't put it in the list
        jid = jm.job(1)["job"]["id"]
        conn.execute("UPDATE jobs SET inlay_type='BT359' WHERE id=?", (jid,)); conn.commit()
        assert _offered(api) == (stock, stock)
        assert api.get(f"/api/jobs/{jid}").get_json()["job"]["inlay_type"] == "BT359"
        # put on the stock list, however it is typed there, it is offered
        conn.execute("UPDATE stock_parts SET inlay='dogbone x' WHERE part_number='106-STK043E'"); conn.commit()
    assert _offered(api) == (stock - {"TX 7010 U9"} | {"dogbone x"}, stock - {"TX 7010 U9"} | {"Dogbone-X"})


def test_an_inlay_off_the_stock_list_can_be_offered(api):
    row = lambda n: next(r for r in api.get("/api/inlays").get_json() if r["name"] == n)
    save = lambda r, **kw: api.post("/api/inlays", json={**r, **kw}, headers=api.H).status_code == 200
    before = row("BT359")
    assert not before["shown"] and save(before, show=True)
    assert row("BT359") == {**before, "shown": True} and "BT359" in _offered(api)[0]
    assert save(row("BT359"), size_key="W") and row("BT359")["shown"]          # changing its size leaves that alone
    assert save(row("BT359"), show=False) and "BT359" not in _offered(api)[0] | _offered(api)[1]
    assert save(row("Nova M730"), show=False) and row("Nova M730")["shown"]    # the stock list decides
    assert save({"name": "Brand New"}) and "Brand New" in _offered(api)[0]     # one just added is about to be used
    api.delete("/api/inlays/Brand New", headers=api.H)
    assert "Brand New" not in _offered(api)[0]


def test_with_no_stock_inlays_the_whole_list_is_offered(jm, api):
    with jm.app.DB.connect() as conn:
        conn.execute("UPDATE stock_parts SET inlay=NULL"); conn.commit()
    boxes, marked = _offered(api)
    assert len(boxes) == len(marked) == 269


def test_an_inlay_drawing_is_kept_and_can_be_taken_off(api):
    for pic in (PNG, SVG):
        assert api.post("/api/inlays", json={"name": "EOS-241-M830", "size_key": "L", "drawing": pic}, headers=api.H).status_code == 200
        assert [r["drawing"] for r in api.get("/api/inlays").get_json() if r["name"] == "EOS-241-M830"] == [pic]
    api.post("/api/inlays", json={"name": "EOS-241-M830", "size_key": "L", "drawing": None}, headers=api.H)
    assert [r["drawing"] for r in api.get("/api/inlays").get_json() if r["name"] == "EOS-241-M830"] == [None]
    api.post("/api/inlays", json={"name": "New/One", "size_key": "", "drawing": None}, headers=api.H)
    assert len(api.get("/api/inlays").get_json()) == 270
    assert api.delete("/api/inlays/New%2FOne", headers=api.H).status_code == 200
    assert len(api.get("/api/inlays").get_json()) == 269 and api.delete("/api/inlays/New%2FOne").status_code == 404


def test_bad_inlays_are_refused(api):
    b64 = lambda b: base64.b64encode(b).decode()
    for d in ("data:image/jpeg;base64," + b64(b"\xff\xd8\xff"), "data:image/png;base64," + b64(b"nope"), "https://x/y.png",
              "data:image/svg+xml;base64," + b64(b"<html>"), "data:image/png;base64,@@",
              "data:image/png;base64," + b64(b"\x89PNG\r\n\x1a\n" + b"0" * 500_001)):
        assert api.post("/api/inlays", json={"name": "X", "size_key": "L", "drawing": d}, headers=api.H).status_code == 400
    assert api.post("/api/inlays", json={"name": " ", "size_key": "L"}, headers=api.H).status_code == 400
    assert api.post("/api/inlays", json={"name": "X", "size_key": "Q"}, headers=api.H).status_code == 400
    assert len(api.get("/api/inlays").get_json()) == 269


# --- found in review ------------------------------------------------------------------------------------------------

def test_edit_details_also_corrects_the_open_draft(lib):
    a = save(lib, spec(customer="Centrall", clientcode="OLD"))
    lib.edit_details(lib.conn, a["proof_id"], {"customer": "Central", "client_item_code": "NEW", "item": "036000291452",
                                               "width": 3.0, "height": 1.0}, "Sam", NOW)
    lib.conn.commit()
    v = lib.conn.execute("SELECT spec FROM proof_versions WHERE id=?", (a["version_id"],)).fetchone()
    s = json.loads(v["spec"])
    assert (s["fields"]["customer"], s["fields"]["clientcode"], s["fields"]["upc"], s["w"], s["h"]) == \
        ("Central", "NEW", "036000291452", 3.0, 1.0)
    assert s["fields"]["desc"] == "3D PRO FINCH"
    save(lib, s, a["proof_id"], v["spec"])
    p = lib.conn.execute("SELECT customer, item, width FROM proofs").fetchone()
    assert tuple(p) == ("Central", "036000291452", 3.0)


def test_edit_details_leaves_a_draft_alone_when_nothing_changed(lib):
    a = save(lib, spec())
    lib.edit_details(lib.conn, a["proof_id"], {"customer": "Central"}, "Sam", NOW)
    assert lib.conn.execute("SELECT spec FROM proof_versions").fetchone()["spec"] == a["spec"]


def test_a_taken_item_says_which_proof_has_it(lib):
    a = save(lib, spec())
    e = refused(lib, save, lib, spec())
    assert (e.code, e.extra) == (409, {"proof_id": a["proof_id"]}) and "Revise" in str(e)


def test_the_label_is_drawn_across_the_full_page_width(jm):
    from jobmanager.proofs import proof_pdf
    art = lambda box: proof_pdf.page_html(f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="{box}"></svg>', ROWS, "Custom", "PF-1", 1)
    assert "flex:0 1 2.82in" in art("0 0 288.4 105.8")      # 7.7 in wide keeps its shape
    assert "flex:0 1 5.50in" in art("0 0 200 900")          # a tall label leaves room for the rows
    assert "flex:0 1 5.50in" in proof_pdf.page_html("<svg></svg>", ROWS, "Custom", "PF-1", 1)


# --- one page: passwords, print settings and notes go under the other rows -----------------------------------------

TWO = {"rows": [["Kill Password", "1A2B3C4D"], ["Print", "<b>"]], "notes": "Line one\nLine two"}


def test_passwords_and_notes_go_on_the_one_page(jm):
    from jobmanager.proofs import proof_pdf
    page = lambda two: proof_pdf.page_html(ART, ROWS, "Custom", "PF-1", 3, two)
    assert "Notes" not in page(None)
    h = page(TWO)
    assert h.count('<div class="page') == h.count("<table>") == h.count("PF-1 · v3") == 1
    assert "1A2B3C4D" in h and "&lt;b&gt;" in h and "Line one\nLine two" in h


def test_the_rows_get_smaller_only_when_they_have_to(jm):
    from jobmanager.proofs import proof_pdf
    size = lambda n, notes="", art=2.8, value="x": proof_pdf._row_size([["k", value]] * n, notes, art)
    assert size(10) == size(13) == 15
    assert 10 <= size(22) < size(20) < 15
    assert size(12, "x\n" * 12) < 15 and size(19, art=5.5) == size(19, art=3)
    assert size(12, value="x" * 60) < 15 and size(40) == 10


def test_make_pdf_puts_the_passwords_on_the_page(api):
    d = post_draft(api).get_json()
    assert make(api, d, page2=TWO).status_code == 200
    assert "1A2B3C4D" in api.pages[0] and api.pages[0].count('<div class="page') == 1


def test_the_roll_picture_goes_on_the_page_and_stays_on_it(jm, api):
    from jobmanager.proofs import proof_pdf
    roll = '<svg viewBox="0 0 770 144">how it comes off</svg>'
    d = post_draft(api).get_json()
    assert make(api, d, roll=roll).status_code == 200
    h = api.pages[0]
    assert base64.b64encode(roll.encode()).decode() in h and ".roll{flex:none;height:1.44in" in h and h.count('<div class="page') == 1
    assert '<div class="roll">' not in proof_pdf.page_html(ART, ROWS, "X", "PF-1", 1)
    many = [["Row", "value"]] * 16
    assert proof_pdf._row_size(many, "", 3, 1.44) < proof_pdf._row_size(many, "", 3)        # the rows give up the room
    assert proof_pdf._art_height('<svg viewBox="0 0 10 900">', 1.5) == 1.5


def test_a_bad_roll_picture_is_refused(api):
    d = post_draft(api).get_json()
    for roll in ("<html>", 5, ["<svg"], {"a": 1}, "<svg" + "x" * 4_000_000):
        assert make(api, d, roll=roll).status_code == 400
    assert state(api, d) == "draft" and api.pages == []


def test_bad_passwords_and_notes_are_refused(api):
    d = post_draft(api).get_json()
    for two in ([], "x", {}, {**TWO, "rows": [["a"]]}, {**TWO, "notes": None}, {**TWO, "notes": "x" * 2001}):
        assert make(api, d, page2=two).status_code == 400, two
    assert state(api, d) == "draft" and api.pages == []


def test_passwords_and_locking_are_checked_again_on_the_server(jm):
    from jobmanager.proofs import proof_library as L
    ok = lambda **f: L.pdf_blocker(spec(**f))
    assert ok(killpw="0x1a2b3c4d", accesspw="1A2B 3C4D", locking="Permanently unlocked") is None
    assert ok(killpw="123") == "The kill password must be 8 hex digits (0-9, A-F)"
    assert ok(accesspw="zzzzzzzz") == "The access password must be 8 hex digits (0-9, A-F)"


def test_the_lock_choices_match_the_builder(jm):
    from jobmanager.proofs import proof_library as L
    js = open(os.path.join(os.path.dirname(__file__), "..", "static", "proofs", "label-engine.js"), encoding="utf-8").read()
    assert json.loads(re.search(r"const LOCKING=(\[.*?\]);", js)[1]) == list(L.LOCKING)


def test_a_replaced_proof_takes_no_new_draft(jm, api):
    old = post_draft(api).get_json()
    assert make(api, old).status_code == 200
    with jm.db.connect() as c:
        new = c.execute("INSERT INTO proofs (customer, kind, item, created_at, updated_at, replaces_id) VALUES ('Acme', 'item', 'NEW-1', 't', 't', ?)",
                        (old["proof_id"],)).lastrowid
        c.execute("INSERT INTO proof_versions (proof_id, n, pf_number, state, source, created_at) VALUES (?, 1, 'PF-NEW', 'approved', 'upload', 't')", (new,))
        c.commit()
    r = post_draft(api, pid=old["proof_id"])
    assert r.status_code == 409 and "NEW-1" in r.get_json()["error"], r.get_json()


def test_a_flipped_inlay_drops_may_vary_from_the_pdf(api):
    for n, orient in enumerate((None, "1", "2")):
        s = spec()
        s["fields"].update(item=f"Tag {n}", upc="")
        s["checks"] = {**s["checks"], "nsUpc": False}
        if orient:
            s["fields"]["orient"] = orient
        r = make(api, post_draft(api, s).get_json())
        assert r.status_code == 200, r.get_json()
    assert ["TAG ORIENTATION MAY VARY." in p for p in api.pages] == [True, True, False]
    assert "AS SEEN THROUGH THE FACE OF THE LABEL.</div>" in api.pages[2]


def test_a_new_inlay_on_the_pane_puts_the_drafts_orientation_back_to_normal(api):
    s = spec()
    s["fields"]["orient"] = "2"
    d = post_draft(api, s).get_json()
    draft = lambda: json.loads(api.get(f"/api/proofs/{d['proof_id']}").get_json()["versions"][0]["spec"])["fields"]
    edit = lambda **k: api.patch(f"/api/proofs/{d['proof_id']}", json=k, headers=api.H)
    assert edit(description="New words").status_code == 200 and draft()["orient"] == "2"
    assert edit(inlay="EOS-430").status_code == 200 and (draft()["inlay"], draft()["orient"]) == ("EOS-430", "1")


# --- many proofs from one design ------------------------------------------------------------------------------------

def _taken(c, items, customer="central"):
    return c.post("/api/proofs/taken", json={"customer": customer, "items": items}, headers=c.H)


def test_which_items_already_have_a_proof(api):
    d = post_draft(api).get_json()
    make(api, d)
    post_draft(api, spec(upc="", item="Hang Tag", customer="Central"))
    got = _taken(api, [UPC, "0" + UPC, "hang tag", "719195001357"]).get_json()["taken"]
    assert got[UPC] == got["0" + UPC] == {"id": d["proof_id"], "pf_number": d["pf_number"], "state": "Awaiting approval"}
    assert got["hang tag"]["state"] == "Draft" and "719195001357" not in got
    assert _taken(api, [UPC], "Someone else").get_json()["taken"] == {}
    assert _taken(api, [UPC], None).get_json()["taken"] == {}


def test_a_bad_list_of_items_is_refused(api):
    for items in (None, "x", [1], ["x"] * 201):
        assert _taken(api, items).status_code == 400
    assert api.post("/api/proofs/taken", json=[1], headers=api.H).status_code == 400


def test_a_proof_waiting_for_approval_says_when_it_has_a_label_to_copy(api, lib):
    d = post_draft(api).get_json()
    make(api, d)
    lib.add_proof(lib.conn, {"customer": "Central", "kind": "item", "item": "Uploaded"}, PDF, "Dana", NOW)
    lib.conn.commit()
    rows = api.get("/api/proofs/todo").get_json()["awaiting"]
    assert {r["item"]: r["has_label"] for r in rows} == {UPC: True, "Uploaded": False}

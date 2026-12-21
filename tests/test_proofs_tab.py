"""Proofs tab: the Proof Library runs inside Job Manager at /proofs/, and each job shows its proof's state."""
import json
import os
import shutil

import pytest

SRC = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
LIBRARY = os.path.join(SRC, "proof_library")
SAMPLE_UPC, SAMPLE_ID = "087818100634", "PF-87CC81B2C2E6CBFE"     # in the Proof Library's bundled sample registry


@pytest.fixture
def tab(jm, tmp_path, monkeypatch):
    import proof_engine as E
    import proofs
    root = tmp_path / "Proofs"
    (root / "_Proof_Registry").mkdir(parents=True)
    book = root / "_Proof_Registry" / "Proof_Registry.xlsx"
    shutil.copy2(os.path.join(LIBRARY, "app", "Proof_Registry_Optimized.xlsx"), book)
    for k, v in dict(PROOF_LIBRARY_MODE="builtin", PROOF_ROOT=str(root), PROOF_REGISTRY=str(book),
                     PROOF_ADMIN_PASSWORD="", APP_DIR=os.path.join(LIBRARY, "app")).items():
        monkeypatch.setattr(E, k, v)
    monkeypatch.setattr(proofs, "PROOF_REGISTRY", str(book))
    monkeypatch.setattr(proofs, "PROOF_JOB_LINKS", str(root / "_Job_Links" / "Job_Links.csv"))
    monkeypatch.setattr(proofs, "print_pdf", lambda p: None)
    assert E.start(), E.error()
    E.root = root
    yield E
    E.stop()


def _client(jm):
    return jm.app.app.test_client()


def test_proofs_page_is_served_under_proofs_with_its_links_moved(jm, tab):
    c = _client(jm)
    assert c.get("/proofs").status_code == 302
    r = c.get("/proofs/")
    assert r.status_code == 200
    html = r.get_data(as_text=True)
    assert 'src="/proofs/web/js/main.js"' in html and 'href="/proofs/web/css/app.css"' in html
    js = c.get("/proofs/web/js/core.js").get_data(as_text=True)
    assert "'/proofs/manage/api/" in js and "endsWith('/login')" in js     # same-page checks are left alone
    info = c.get("/proofs/api/info").get_json()
    assert info["management"] is True


def test_search_and_pdf_links_point_inside_proofs(jm, tab):
    d = _client(jm).get(f"/proofs/api/proof/{SAMPLE_ID}").get_json()
    assert d["pdf"] == f"/proofs/pdf/{SAMPLE_ID}"
    assert d["lock"] == d["kill"] == d["access"] == ""              # the sample PDF is not on this PC
    page = _client(jm).get(f"/proofs/proof/{SAMPLE_ID}").get_data(as_text=True)
    assert "<dt>Tag lock</dt><dd>Not on the proof</dd>" in page


def test_job_manager_pages_are_untouched(jm, tab):
    assert _client(jm).get("/api/meta").get_json().get("error") is None


def test_admin_sign_in_works_through_job_manager(jm, tab):
    c = _client(jm)
    origin = "http://localhost"
    r = c.post("/proofs/manage/api/login", data=json.dumps({"user": "Admin", "password": "ADMIN1234"}),
               headers={"Content-Type": "application/json", "Origin": origin})
    assert r.status_code == 200, r.get_data(as_text=True)
    assert "Path=/proofs/manage" in r.headers["Set-Cookie"]
    csrf = r.get_json()["csrf"]
    assert c.get("/proofs/manage/api/session").get_json()["signed_in"] is True
    r = c.post("/proofs/manage/api/logout", data="{}", headers={"Content-Type": "application/json", "Origin": origin,
                                                               "X-CSRF-Token": csrf})
    assert r.status_code == 200


def test_sign_in_from_another_site_is_refused(jm, tab):
    r = _client(jm).post("/proofs/manage/api/login", data=json.dumps({"user": "Admin", "password": "ADMIN1234"}),
                         headers={"Content-Type": "application/json", "Origin": "http://evil.example"})
    assert r.status_code == 403


def test_job_with_approved_proof(jm, tab):
    res, code = jm.app.create_job({"customer": "AB&R", "title": "Tag", "job_ticket": "T1", "upc": SAMPLE_UPC,
                                   "quantity": 100, "lpr": 50})
    assert code == 201, res
    d = _client(jm).get(f"/api/jobs/{res['job']['id']}/proof").get_json()
    assert d["state"] == "approved"
    assert [p["id"] for p in d["proofs"]] == [SAMPLE_ID]
    assert d["link"] == f"/jobs/{res['job']['id']}/proof-library"


def test_job_with_proof_on_hold(jm, tab):
    import proof_handoff
    upc = jm.upc(7)
    proof_handoff.submit(tab.PROOF_REGISTRY, str(tab.root), {"Customer": "Acme", "Part Description": "Tag",
                         "UPC or Item Number": upc, "Label Size": "2 x 1 in", "Item Type": "UPC",
                         "Inlay": "M4E", "Encoding Scheme": "SGTIN-96"})
    res = jm.job(7, upc=upc)
    d = _client(jm).get(f"/api/jobs/{res['job']['id']}/proof").get_json()
    assert d["state"] == "on_hold" and d["holds"][0]["item"] == upc


def test_job_without_proof_offers_a_prefilled_builder(jm, tab):
    res = jm.job(8)
    d = _client(jm).get(f"/api/jobs/{res['job']['id']}/proof").get_json()
    assert d["state"] == "missing"
    assert d["build"].startswith("/proofs/?build=") and jm.upc(8) in d["build"]
    assert _client(jm).get(d["build"]).status_code == 200      # the app page, which opens the builder


def test_open_proof_button_uses_the_proofs_tab(jm, tab):
    res = jm.job(9)
    c = _client(jm)
    assert c.get(f"/api/jobs/{res['job']['id']}").get_json()["proof_library"] is True
    r = c.get(f"/jobs/{res['job']['id']}/proof-library")
    assert r.status_code == 302 and r.headers["Location"].endswith(f"/proofs/?job={res['job_number']}")


def test_proofs_off_when_the_proof_folder_is_missing(jm, tmp_path, monkeypatch):
    import proof_engine as E
    monkeypatch.setattr(E, "PROOF_LIBRARY_MODE", "builtin")
    monkeypatch.setattr(E, "APP_DIR", os.path.join(LIBRARY, "app"))
    monkeypatch.setattr(E, "PROOF_ROOT", str(tmp_path / "nowhere"))
    assert E.start() is False and "can't be reached" in E.error()
    c = _client(jm)
    assert c.get("/proofs/").status_code == 503
    res = jm.job(10)
    assert c.get(f"/api/jobs/{res['job']['id']}/proof").get_json()["state"] == "off"


def test_prefix_rewrite_only_touches_proof_library_paths():
    import sys
    sys.path.insert(0, SRC)
    try:
        import proof_engine as E
    finally:
        sys.path.remove(SRC)
    assert E._prefix("fetch('/api/search?q=1')") == "fetch('/proofs/api/search?q=1')"
    assert E._prefix('url(/web/fonts/a.otf)') == 'url(/proofs/web/fonts/a.otf)'
    assert E._prefix("'/searching'") == "'/searching'"
    assert E._prefix('"/proofs/web/x.js"') == '"/proofs/web/x.js"'
    assert E._prefix("a.split('/')") == "a.split('/')"

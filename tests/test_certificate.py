"""The encoding certificate for the customer (output/certificate.py)."""
import pytest

LINES = {"material": None, "location": "Shelf", "proof": "No proof needed", "template": "No template needed"}


@pytest.fixture
def cl(jm):
    return jm.app.app.test_client()


@pytest.fixture
def page(jm, cl, monkeypatch):
    """The page a job's certificate PDF is made from."""
    def get(jid, code=200, **q):
        seen = []
        monkeypatch.setattr(jm.app.PROOF_PDF, "make", lambda html, what: (seen.append(html), (b"%PDF-", None))[1])
        r = cl.get(f"/jobs/{jid}/certificate.pdf", query_string=q)
        assert r.status_code == code, r.get_data(as_text=True)
        return seen[0] if seen else r.get_json()["error"]
    return get


def make(jm, cl, done=(1, 2, 3), sample=True, **more):
    """A job of 102 labels, 50 to a roll: 3 rolls. sample closes its checklist with the first label's EPC."""
    jm.app.READY_NEW_JOBS = sample
    body = {"customer": "Northwind", "title": "Shirt", "job_ticket": "T1", "upc": jm.upc(1), "quantity": 100, "lpr": 50, "overage_pct": 2,
            "label_size": "2 x 1", "inlay_type": "EOS-241-M730", "po_number": "88213", "part_number": "106-STK006E", **more}
    res, code = jm.app.create_job(body)
    assert code == 201, res
    jid = res["job"]["id"]
    if sample:
        sample = rolls(cl, jid)[0]["epc_start"][-5:] if sample is True else sample(jid)
        for line, answer in {**LINES, "encoding": sample}.items():
            r = cl.post(f"/api/jobs/{jid}/ready", json={"line": line, "answer": answer, "operator": "Sam"})
            assert r.status_code == 200, r.get_json()
    for n in done:
        r = cl.post(f"/api/jobs/{jid}/rolls/{n}", json={"status": "complete", "operator": "Sam"})
        assert r.status_code == 200, r.get_json()
    return jid


def rolls(cl, jid):
    return cl.get(f"/api/jobs/{jid}").get_json()["rolls"]


def facts(cl, jid, code=200):
    r = cl.get(f"/api/jobs/{jid}/certificate")
    assert r.status_code == code
    return r.get_json()


def test_it_says_what_the_job_recorded(jm, cl, page):
    jid = make(jm, cl)
    r, html = rolls(cl, jid), page(jid)
    for words in ("Northwind", "88213", "Shirt", "102 labels", "SGTIN-96", "Impinj M730", r[0]["epc_start"], r[2]["epc_end"], "One printed label", "not every label"):
        assert words in html, words
    assert r[1]["epc_start"] not in html and "rolls in this order" not in html          # one run, whole job
    assert html.count(r[0]["epc_start"]) == 2                                           # the first EPC, and the sample's
    assert facts(cl, jid)["file_name"] == "Encoding Certificate - PO 88213.pdf"


def test_blind_no_name_of_ours_or_of_anyone_here(jm, cl, page):
    html = page(make(jm, cl)).lower()
    assert not [w for w in ("starport", "job manager", "sam<", " sam ", "http:", "logo", "106-stk") if w in html]


def test_no_recorded_sample_means_no_word_about_one(jm, cl, page):
    jid = make(jm, cl, sample=False)
    f = facts(cl, jid)
    assert f["sample"] is None and "No sample check" in f["no_sample"]
    assert "sample" not in page(jid).lower() and "checked" not in page(jid).lower()


@pytest.mark.parametrize("answer, who", [("No serials to check", None), (None, "Sam"), ("Sample 00001: serial 1, roll 1", None), ("Sample FFFFF: serial 1", "Sam")])
def test_a_line_that_is_not_a_fitting_sample_check_is_not_one(jm, cl, page, answer, who):
    jid = make(jm, cl)
    with jm.app.DB.connect() as conn:
        conn.execute("UPDATE job_ready SET answer=?, done_by=? WHERE job_id=? AND line='encoding'", (answer, who, jid))
        conn.commit()
    assert facts(cl, jid)["no_sample"] and "One printed label" not in page(jid)


def test_only_completed_rolls_count(jm, cl, page):
    jid = make(jm, cl, done=(1, 3))
    r, html, f = rolls(cl, jid), page(jid), facts(cl, jid)
    assert f["rolls_left"] == [2] and len(f["runs"]) == 2 and f["quantity"] == 52
    assert "covers 2 of the 3 rolls" in html and "52 labels" in html and r[1]["epc_start"] not in html and r[1]["epc_end"] not in html
    assert f["sample"]


def test_a_sample_from_a_roll_that_is_not_complete_is_left_out(jm, cl, page):
    jid = make(jm, cl, done=(2,))
    assert "not on a completed roll" in facts(cl, jid)["no_sample"] and "One printed label" not in page(jid)


def test_when_two_epcs_end_the_same_neither_is_named(jm, cl):
    from jobmanager.output import certificate as C
    job = {"status": "Complete", "upc": jm.upc(1), "inlay_type": ""}
    from jobmanager.output.generators import generate_epc, roll_plan
    plan = [{**r, "status": "complete"} for r in roll_plan(jm.upc(1), 1, 1_048_577, 500_000)]
    tick = lambda s: {"answer": f"Sample {generate_epc(jm.upc(1), s)[-5:]}: serial {s:,}, roll 1", "done_by": "Sam", "done_at": "2026-12-29 10:00:00"}
    assert C.facts(job, plan, tick(1))["sample"]["epc"] is None
    assert C.facts(job, plan, tick(2))["sample"]["epc"] == generate_epc(jm.upc(1), 2)


def test_refused_with_a_reason(jm, cl, page):
    jid = make(jm, cl, done=())
    assert "No roll of this job is complete" in facts(cl, jid, 400)["error"] and "No roll" in page(jid, 400)
    plain, _ = jm.app.create_job({"customer": "Acme", "title": "Plain", "job_ticket": "P1", "job_type": "special", "quantity": 100, "lpr": 100})
    jm.app.READY_NEW_JOBS = False
    pid = plain["job"]["id"]
    with jm.app.DB.connect() as conn:
        conn.execute("UPDATE job_rolls SET status='complete'")
        conn.commit()
    assert "no EPCs" in facts(cl, pid, 400)["error"]
    cl.patch(f"/api/jobs/{jid}", json={"status": "Cancelled", "operator": "Sam"})
    assert "cancelled" in facts(cl, jid, 400)["error"]
    assert cl.get("/api/jobs/999/certificate").status_code == cl.get("/jobs/999/certificate.pdf").status_code == 404


def test_random_epcs_have_no_first_and_last(jm, cl, page):
    from jobmanager.output.generators import read_go2_epcs
    folder = lambda jid: cl.get(f"/api/jobs/{jid}").get_json()["job"]["folder_path"]
    jid = make(jm, cl, customer="GO2", upc=None, job_type="special", data_sheet="go2_rand", sample=lambda j: sorted(read_go2_epcs(folder(j)))[0][-5:])
    html = page(jid)
    assert "are random" in html and "First EPC" not in html and "match an EPC on this order" in html and "SGTIN" not in html
    cl.post(f"/api/jobs/{jid}/rolls/3", json={"status": "pending", "operator": "Sam"})
    assert "which roll" in facts(cl, jid)["no_sample"] and "One printed label" not in page(jid)


def test_epcs_from_a_customers_file_are_first_and_last_in_print_order(jm):
    from jobmanager.output import certificate as C
    row = lambda n, a, b: {"roll_number": n, "quantity": 50, "status": "complete", "serial_start": None, "serial_end": None, "epc_start": a, "epc_end": b}
    job = {"status": "Complete", "customer": "Acme", "title": "Tag", "job_number": "JOB-1", "inlay_type": None}
    f = C.facts(job, [row(1, "F1", "02"), row(2, "A3", "B4"), row(4, "C5", "D6")], None)
    f_all = [(r["epc_start"], r["epc_end"], r["quantity"]) for r in f["runs"]]
    assert f_all == [("F1", "B4", 100), ("C5", "D6", 50)] and "in the order the labels were printed" in C.page_html(job, f, "", "1/1/2026")


def test_text_is_escaped_blanks_are_left_out_and_the_chip_can_be_changed(jm, cl, page):
    jid = make(jm, cl, title="<b>Tag</b>", po_number="")
    html = page(jid, chip="<i>M750</i>")
    assert "&lt;b&gt;Tag" in html and "<b>Tag" not in html and "&lt;i&gt;M750" in html and "M730" not in html and "PO Number" not in html
    assert "Chip" not in page(jid, chip=" ")


def test_a_browser_problem_is_said(jm, cl, monkeypatch):
    monkeypatch.setattr(jm.app.ROLLPRINT, "find_browser", lambda: None)
    r = cl.get(f"/jobs/{make(jm, cl)}/certificate.pdf")
    assert r.status_code == 500 and "so the certificate could not be turned into a PDF" in r.get_json()["error"]


@pytest.mark.parametrize("inlay, chip", [
    ("EOS-241-M730", "Impinj M730"), ("AD-238u8", "NXP UCODE 8"), ("SML GB16R6", "Impinj Monza R6"), ("Dogbone Monza R6-P", "Impinj Monza R6-P"),
    ("BT359 R6P", "Impinj Monza R6-P"), ("Belt UCODE7", "NXP UCODE 7"), ("Belt 7XM+", "NXP UCODE 7xm+"), ("EOS-500-7XM", "NXP UCODE 7xm"), ("AD-318m5", "Impinj Monza 5"),
    ("AD-681m4D", "Impinj Monza 4D"), ("Monza 4QT", "Impinj Monza 4QT"), ("LX68D M4QT", "Impinj Monza 4QT"), ("BT821 H9", "Alien Higgs 9"), ("Arizon AZ-MR7N M830", "Impinj M830"),
    ("EOS-241 M730-M750 Global", ""), ("Bling R6-R6P", ""), ("EOS-430", ""), ("BT508 R9P Chip Trailing", ""), ("", ""), (None, "")])
def test_chip_from_the_inlay_name(jm, inlay, chip):
    from jobmanager.output.certificate import chip_of
    assert chip_of(inlay) == chip

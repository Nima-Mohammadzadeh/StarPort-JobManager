"""The whole job in one PDF (output/job_record.py): our record, and the customer copy."""
import io
import os

import pytest
from pypdf import PdfReader, PdfWriter
from pypdf.generic import ArrayObject, DictionaryObject, NameObject as N, NumberObject, TextStringObject

from test_proofs import _pdf, _registry, _row, lib  # noqa: F401  (lib is a fixture)

LINES = {"material": None, "location": "Shelf", "template": "No template needed"}


def pdf(pages=1, field=None, signed=False, password=None):
    """A small real PDF. field: the value of a filled-in form box."""
    w = PdfWriter()
    for _ in range(pages):
        w.add_blank_page(300, 200)
    if field or signed:
        box = DictionaryObject({N("/Type"): N("/Annot"), N("/Subtype"): N("/Widget"), N("/FT"): N("/Sig" if signed else "/Tx"), N("/T"): TextStringObject("Box"),
                                N("/V"): DictionaryObject({N("/Type"): N("/Sig")}) if signed else TextStringObject(field),
                                N("/Rect"): ArrayObject([NumberObject(n) for n in (10, 10, 100, 30)])})
        ref = w._add_object(box)
        w.pages[0][N("/Annots")] = ArrayObject([ref])
        w.root_object[N("/AcroForm")] = DictionaryObject({N("/Fields"): ArrayObject([ref])})
    w.add_metadata({"/Author": "Somebody Here"})
    if password is not None:
        w.encrypt(password, "owner", algorithm="RC4-128")
    out = io.BytesIO(); w.write(out)
    return out.getvalue()


@pytest.fixture
def cl(jm):
    jm.app.READY_NEW_JOBS = True
    return jm.app.app.test_client()


@pytest.fixture
def made(jm, cl, monkeypatch):
    """(the page a record is made from, the finished PDF)"""
    def get(jid, copy="", code=200):
        seen = []
        monkeypatch.setattr(jm.app.PROOF_PDF, "make", lambda html, what: (seen.append(html), (pdf(2), None))[1])
        r = cl.get(f"/jobs/{jid}/record.pdf", query_string={"copy": copy} if copy else {})
        assert r.status_code == code, r.get_data(as_text=True)
        return (seen[0], PdfReader(io.BytesIO(r.data))) if code == 200 else r.get_json()["error"]
    return get


def proof(cl, upc, body, customer="Northwind"):
    r = cl.post("/api/proofs", data={"customer": customer, "item": upc, "file": (io.BytesIO(body), "p.pdf")})
    assert r.status_code == 201, r.get_json()
    r2 = cl.post(f"/api/proofs/versions/{r.get_json()['version_id']}/approve", json={"on": "2026-12-01", "by": "Kim Alvarez", "reference": "Email of Dec 1"}, headers={"X-Operator": "Dana"})
    assert r2.status_code == 200, r2.get_json()
    return r.get_json()


def make(jm, cl, done=(1, 2, 3), ready=True, **more):
    """A job of 102 labels, 50 to a roll: 3 rolls."""
    res, code = jm.app.create_job({"customer": "Northwind", "title": "Shirt", "job_ticket": "T1", "upc": jm.upc(1), "quantity": 100, "lpr": 50, "overage_pct": 2,
                                   "label_size": "2 x 1", "inlay_type": "EOS-241-M730", "po_number": "88213", "part_number": "106-STK006E", "created_by": "Dana", **more})
    assert code == 201, res
    jid = res["job"]["id"]
    if ready:
        d = cl.get(f"/api/jobs/{jid}").get_json()
        lines = {**LINES, "encoding": d["rolls"][0]["epc_start"][-5:]}
        if not next(l for l in d["job"]["ready"]["lines"] if l["key"] == "proof")["done"]:
            lines["proof"] = "No proof needed"
        for line, answer in lines.items():
            r = cl.post(f"/api/jobs/{jid}/ready", json={"line": line, "answer": answer, "operator": "Priya"})
            assert r.status_code == 200, r.get_json()
    for n in done:
        roll(cl, jid, n, "complete")
    return jid


def roll(cl, jid, n, status, who="Sam", **more):
    r = cl.post(f"/api/jobs/{jid}/rolls/{n}", json={"status": status, "operator": who, **more})
    assert r.status_code == 200, r.get_json()


def sql(jm, q, *a):
    with jm.db.connect() as c:
        c.execute(q, a); c.commit()


def info(cl, jid):
    r = cl.get(f"/api/jobs/{jid}/record")
    assert r.status_code == 200
    return r.get_json()


def test_our_record_has_the_whole_job_and_the_proof_behind_it(jm, lib, cl, made):  # noqa: F811
    p = proof(cl, jm.upc(1), pdf(1, field="Approved art"))
    jid = make(jm, cl, done=())
    cl.post(f"/api/jobs/{jid}/rolls/1/printer", json={"printer": "106-504", "operator": "Lee"})
    roll(cl, jid, 1, "paused", note="Ribbon wrinkle")
    roll(cl, jid, 1, "complete")
    cl.post(f"/api/jobs/{jid}/notes", json={"body": "Keep <b>lots</b> apart", "author": "Dana", "important": True})
    cl.patch(f"/api/jobs/{jid}", json={"status": "On Hold", "hold": {"reason": "Material", "waiting_on": "Vendor"}, "operator": "Dana"})
    d = cl.get(f"/api/jobs/{jid}").get_json()
    html, out = made(jid)
    for words in (p["pf_number"], "Kim Alvarez", "Email of Dec 1", "12/01/2026", "Priya", "Shelf", "106-504", "Lee", "Sam", "Ribbon wrinkle", "Keep &lt;b&gt;lots&lt;/b&gt; apart",
                  "Vendor", "INTERNAL", "88213", "106-STK006E", d["rolls"][0]["epc_start"], d["rolls"][2]["epc_end"], f">{d['serial_ranges'][0]['end']}<", "1 of 3 rolls are complete, 50 labels"):
        assert words in html, words
    assert len(out.pages) == 3 and out.get_fields()["Box"]["/V"] == "Approved art"       # two of ours, then the proof with its form box still filled in
    assert out.pages[2].get("/Annots") and "Somebody" not in str(out.metadata)
    assert info(cl, jid)["proof_missing"] is None


def test_the_customer_copy_is_blind_and_holds_nothing_internal(jm, lib, cl, made):  # noqa: F811
    p = proof(cl, jm.upc(1), pdf())
    jid = make(jm, cl)
    cl.post(f"/api/jobs/{jid}/rolls/1/printer", json={"printer": "106-504", "operator": "Lee"})
    cl.post(f"/api/jobs/{jid}/notes", json={"body": "Customer is slow to pay", "author": "Dana"})
    cl.patch(f"/api/jobs/{jid}", json={"notes": "ticket words", "operator": "Dana"})
    d = cl.get(f"/api/jobs/{jid}").get_json()
    html, out = made(jid, "customer")
    for words in ("Northwind", "88213", "102 labels", p["pf_number"], "Kim Alvarez", "One printed label", d["rolls"][0]["epc_start"], d["rolls"][2]["epc_end"]):
        assert words in html, words
    low = html.lower()
    assert not [w for w in ("starport", "job manager", "sam<", "priya", "dana", "lee<", "106-504", "106-stk", "slow to pay", "ticket words", "email of dec", "shelf", "history", "internal", "not recorded") if w in low]
    assert len(out.pages) == 3 and "Somebody" not in str(out.metadata)
    assert info(cl, jid)["customer_leaves_out"] == [] and info(cl, jid)["customer_file_name"] == "Order Record - PO 88213.pdf"


def test_the_customer_copy_covers_completed_rolls_only(jm, cl, made):
    jid = make(jm, cl, done=(2,))
    r = cl.get(f"/api/jobs/{jid}").get_json()["rolls"]
    html, _ = made(jid, "customer")
    assert "covers 1 of the 3 rolls" in html and r[1]["epc_start"] in html and r[0]["epc_start"] not in html and r[2]["epc_start"] not in html
    assert "printed label" not in html                       # the checked sample is on roll 1
    assert any("1 of 3 rolls" in w for w in info(cl, jid)["customer_leaves_out"]) and any("sample" in w for w in info(cl, jid)["customer_leaves_out"])


def test_no_customer_copy_without_a_completed_roll_or_when_cancelled(jm, cl, made):
    jid = make(jm, cl, done=())
    assert "marked complete" in made(jid, "customer", 400) and "marked complete" in info(cl, jid)["customer_no"]
    made(jid)
    roll(cl, jid, 1, "complete")
    sql(jm, "UPDATE jobs SET status='Cancelled' WHERE id=?", jid)
    assert "cancelled" in made(jid, "customer", 400)
    assert "Cancelled" in made(jid)[0]


@pytest.mark.parametrize("change, why", [
    ("UPDATE proofs SET customer='Contoso'", "is for Contoso"),
    ("UPDATE proof_versions SET state='awaiting', approved_on=NULL, approved_by=NULL", "approval isn't recorded"),
    ("UPDATE proof_versions SET sha256='00'", "was changed"),
    ("UPDATE jobs SET proof_pf=NULL, proof_status='added'", "isn't recorded which proof"),
])
def test_a_proof_that_may_be_wrong_never_goes_to_the_customer(jm, lib, cl, made, change, why):  # noqa: F811
    proof(cl, jm.upc(1), pdf())
    jid = make(jm, cl)
    sql(jm, change)
    html, out = made(jid, "customer")
    assert len(out.pages) == 2 and "PF-" not in html and "Proof" not in html
    assert any(why in w for w in info(cl, jid)["customer_leaves_out"])
    assert len(made(jid)[1].pages) == 3                       # ours has it, and says what is wrong


def test_our_record_says_what_was_never_recorded(jm, cl, made):
    """A job like the imported ones: no checklist, no proof, rolls marked done without a start, no names."""
    jm.app.READY_NEW_JOBS = False
    jid = make(jm, cl, done=(1,), ready=False, created_by=None, po_number=None)
    sql(jm, "UPDATE job_rolls SET completed_by=NULL, started_by=NULL WHERE job_id=?", jid)
    sql(jm, "DELETE FROM activity")
    sql(jm, "UPDATE jobs SET status='Complete' WHERE id=?", jid)
    html, out = made(jid)
    for words in ("no checks before the run are recorded", "No proof number is recorded", "No history is recorded", "by whom is not recorded", "No name",
                  "without marking every roll complete", "No holds with a reason"):
        assert words in html, words
    first = html.split("<h2>Rolls</h2>")[1].split("</tr>")[1]
    assert first.count("Not recorded") == 2 and len(out.pages) == 2       # its printer, and a start nobody pressed


def test_a_started_roll_keeps_its_start(jm, cl, made):
    jid = make(jm, cl, done=())
    roll(cl, jid, 1, "running", "Lee"); roll(cl, jid, 1, "complete")
    sql(jm, "UPDATE job_rolls SET started_at='2026-12-01 08:05:00', completed_at='2026-12-01 13:30:00' WHERE roll_number=1")
    first = made(jid)[0].split("<h2>Rolls</h2>")[1].split("</tr>")[1]
    assert "12/01/2026 8:05 AM<br>Lee" in first and "12/01/2026 1:30 PM<br>Sam" in first


def test_a_proof_from_the_old_workbook(jm, lib, cl, made):  # noqa: F811
    path = str(lib.dir / "Northwind - PF-OLD1 - 2026-01-01.pdf")
    _registry(lib.reg, [_row("PF-OLD1", "Northwind", jm.upc(1), path, _pdf(path, pdf()))])
    jid = make(jm, cl)
    html, out = made(jid)
    assert "old proof workbook" in html and "PF-OLD1" in html and len(out.pages) == 3
    assert "PF-OLD1" in made(jid, "customer")[0] and info(cl, jid)["customer_leaves_out"] == []


@pytest.mark.parametrize("body, words", [(b"%PDF-1.4 cut off", "damaged"), (pdf(password="secret"), "password")])
def test_a_proof_that_cant_be_opened_is_said_and_the_record_is_still_made(jm, lib, cl, made, body, words):  # noqa: F811
    proof(cl, jm.upc(1), body)
    jid = make(jm, cl)
    html, out = made(jid)
    assert "The proof is not in this file" in html and words in html and len(out.pages) == 2 and words in info(cl, jid)["proof_missing"]


def test_a_locked_proof_that_opens_without_a_password_and_a_signed_one(jm, lib, cl, made):  # noqa: F811
    proof(cl, jm.upc(1), pdf(password=""))
    assert len(made(make(jm, cl))[1].pages) == 3
    proof(cl, jm.upc(2), pdf(signed=True))
    assert "breaks that signature" in made(make(jm, cl, upc=jm.upc(2), job_ticket="T2"))[0]


def test_the_proof_is_the_one_the_job_ran_with(jm, lib, cl, made):  # noqa: F811
    """Not a newer file somebody dropped in the folder, and the library's own copy when the job folder has lost it."""
    proof(cl, jm.upc(1), pdf(4))
    jid = make(jm, cl)
    folder = os.path.join(cl.get(f"/api/jobs/{jid}").get_json()["job"]["folder_path"], "Proof")
    with open(os.path.join(folder, "zz notes.pdf"), "wb") as fh:
        fh.write(pdf(1))
    assert len(made(jid)[1].pages) == 6
    os.remove(next(os.path.join(folder, n) for n in os.listdir(folder) if "PF-" in n))
    assert len(made(jid)[1].pages) == 6


def test_old_and_new_values_are_shown_where_the_app_keeps_them(jm, cl, made):
    jid = make(jm, cl)
    with jm.db.connect() as c:
        if "changes" not in [r[1] for r in c.execute("PRAGMA table_info(activity)")]:
            c.execute("ALTER TABLE activity ADD COLUMN changes TEXT")
        c.execute("""INSERT INTO activity (ts, job_id, kind, actor, message, changes) VALUES ('2026-12-02 09:00:00', ?, 'edited', 'Dana', 'Northwind T1: changed due date',
                     '[{"field": "due_date", "label": "Due date", "old": null, "new": "2026-12-09"}]')""", (jid,))
        c.commit()
    html = made(jid)[0]
    assert "Changed due date<br>Due date: empty to 2026-12-09" in html


def test_making_it_changes_nothing(jm, cl, made):
    jid = make(jm, cl)
    before = cl.get(f"/api/jobs/{jid}").get_json()
    made(jid); made(jid, "customer"); info(cl, jid)
    assert cl.get(f"/api/jobs/{jid}").get_json() == before
    assert cl.get("/jobs/9999/record.pdf").status_code == 404 and cl.get("/api/jobs/9999/record").status_code == 404


def test_random_epcs_and_a_browser_that_is_missing(jm, cl, monkeypatch, made):
    jm.app.READY_NEW_JOBS = False
    res, code = jm.app.create_job({"job_type": "special", "customer": "GO2", "title": "Tags", "job_ticket": "G1", "quantity": 100, "lpr": 50, "data_sheet": "go2_rand"})
    assert code == 201, res
    jid = res["job"]["id"]
    roll(cl, jid, 1, "complete"); roll(cl, jid, 2, "complete")
    html = made(jid)[0]
    assert "EPCs on this job are random" in html and "GO2 random EPC" in html and "go2_rand" not in html
    monkeypatch.setattr(jm.app.PROOF_PDF, "make", lambda html, what: (None, "Edge or Chrome was not found"))
    r = cl.get(f"/jobs/{jid}/record.pdf")
    assert r.status_code == 503 and "Edge or Chrome" in r.get_json()["error"]

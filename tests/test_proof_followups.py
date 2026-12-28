"""Proofs: the two-year renewal check, customer follow-ups, tracked items and the reports."""
import csv
import io
import re
from datetime import date, timedelta

import pytest

TODAY = date(2026, 12, 22)


def _v(**f):
    return {"state": "approved", "source": "registry", "proof_date": "2026-01-10", "created_at": "2026-01-10 00:00:00",
            "approved_on": "2026-02-01", **f}


@pytest.mark.parametrize("change, status, due", [
    ({}, "current", "2028-01-10"),
    ({"approved_on": None}, "undocumented", "2028-01-10"),
    ({"proof_date": "2024-12-22", "approved_on": "2025-01-01"}, "required", "2026-12-22"),       # two years to the day
    ({"proof_date": "2024-12-23", "approved_on": "2025-01-01"}, "soon", "2026-12-23"),
    ({"proof_date": "2025-03-22", "approved_on": "2025-04-01"}, "soon", "2027-03-22"),           # 90 days
    ({"proof_date": "2025-03-23", "approved_on": "2025-04-01"}, "current", "2027-03-23"),
    ({"proof_date": "2023-01-01", "approved_on": None}, "required", "2025-01-01"),               # old wins over undocumented
    ({"proof_date": "2024-02-29", "approved_on": None}, "required", "2026-02-28"),
    ({"proof_date": None}, "check", None),
    ({"proof_date": "last spring"}, "check", None),
    ({"proof_date": "2027-01-01"}, "check", None),
    ({"approved_on": "2025-12-01"}, "check", None),                                              # approved before the artwork
    ({"approved_on": "2027-01-01"}, "check", None),
    ({"source": "upload", "approved_on": "2025-01-05"}, "soon", "2027-01-05"),                   # added after it was approved
])
def test_renewal_rule(jm, change, status, due):
    from jobmanager.proofs import proof_renewals as R
    r = R.assess(_v(**change), TODAY)
    assert (r["status"], r["due"]) == (status, due)
    assert bool(r["advice"]) == (status != "current")


def test_only_an_approved_version_has_a_renewal(jm):
    from jobmanager.proofs import proof_renewals as R
    assert R.assess(_v(state="awaiting"), TODAY) is None and R.assess(None, TODAY) is None


@pytest.fixture
def api(jm):
    c = jm.app.app.test_client()
    c.environ_base["HTTP_X_OPERATOR"] = "Dana"
    return c


def ago(days):
    return f"{date.today() - timedelta(days=days):%Y-%m-%d}"


def proof(jm, item, made, approved=None, customer="Acme", state="approved", size="2.00 x 1.00", path=None):
    with jm.db.connect() as conn:
        pid = conn.execute("INSERT INTO proofs (customer, kind, item, label_size, created_at, updated_at) VALUES (?,?,?,?,?,?)",
                           (customer, "item", item, size, made + " 00:00:00", made + " 00:00:00")).lastrowid
        vid = conn.execute("INSERT INTO proof_versions (proof_id, n, pf_number, state, source, proof_date, approved_on, pdf_path, created_at) "
                           "VALUES (?,1,?,?,'registry',?,?,?,?)", (pid, f"PF-{pid:04}", state, made, approved, path, made)).lastrowid
        conn.commit()
    return pid, vid


def follow(api, **d):
    return api.post("/api/proofs/followups", json={"status": "Sent to customer", "rev": 0, **d})


def listed(api, **q):
    d = api.get("/api/proofs/followups", query_string=q).get_json()
    return [r["item"] for r in d["rows"]], d["counts"]


def test_the_archive_shows_and_filters_by_renewal(jm, api):
    proof(jm, "old", ago(900)); proof(jm, "bare", ago(100)); proof(jm, "good", ago(100), ago(90)); proof(jm, "wait", ago(5), state="awaiting")
    d = {p["item"]: p["renewal"] for p in api.get("/api/proofs").get_json()["proofs"]}
    assert {k: v and v["status"] for k, v in d.items()} == {"old": "required", "bare": "undocumented", "good": "current", "wait": None}
    for status, items in (("required", ["old"]), ("undocumented", ["bare"]), ("current", ["good"]), ("soon", [])):
        assert [p["item"] for p in api.get(f"/api/proofs?renewal={status}").get_json()["proofs"]] == items


def test_urgent_things_come_first_and_current_ones_are_left_out(jm, api):
    proof(jm, "good", ago(100), ago(90)); proof(jm, "bare", ago(100)); proof(jm, "old", ago(900)); chased, _ = proof(jm, "chase", ago(100), ago(90))
    assert follow(api, proof_id=chased, next_date=ago(0)).status_code == 200
    assert api.post("/api/proofs/tracked", json={"customer": "Acme", "item": "none yet"}).status_code == 201
    items, counts = listed(api)
    assert items == ["chase", "old", "none yet", "bare"]
    assert counts == {"actions": 4, "overdue": 1, "required": 1, "missing": 1, "undocumented": 1, "soon": 0, "tracked": 1, "all": 5}
    assert listed(api, scope="overdue")[0] == ["chase"] and listed(api, scope="all", q="ACME good")[0] == ["good"]
    assert api.get("/api/proofs/todo").get_json()["followups"] == 1


def test_a_follow_up_is_saved_logged_and_not_overwritten_unseen(jm, api):
    pid, _ = proof(jm, "old", ago(900))
    before = api.get("/api/stamp").get_json()["stamp"]
    assert follow(api, proof_id=pid, owner="Sam", next_date="2027-01-05", note="Emailed Kim").status_code == 200
    assert api.get("/api/stamp").get_json()["stamp"] != before                       # other PCs refresh
    d = api.get(f"/api/proofs/{pid}").get_json()
    assert (d["followup"]["owner"], d["followup"]["rev"], d["followup"]["updated_by"]) == ("Sam", 1, "Dana")
    assert d["log"][0]["detail"] == "Follow-up: Sent to customer, Sam, next 2027-01-05"
    assert follow(api, proof_id=pid, note="mine").status_code == 409                  # still thinks there is none
    assert follow(api, proof_id=pid, rev=1, status="Awaiting approval").status_code == 200


@pytest.mark.parametrize("bad", [{"status": "Done"}, {"next_date": "5 Jan"}, {"next_date": "2027-13-01"}, {"note": "x" * 501}, {"owner": "a\nb"}])
def test_a_bad_follow_up_is_refused(jm, api, bad):
    pid, _ = proof(jm, "old", ago(900))
    assert follow(api, proof_id=pid, **bad).status_code == 400
    assert api.get(f"/api/proofs/{pid}").get_json()["followup"] is None
    assert follow(api, proof_id=999).status_code == 404 and follow(api).status_code == 404


def test_resolved_needs_a_proof_in_date_with_its_approval(jm, api):
    old, _ = proof(jm, "old", ago(900)); bare, vid = proof(jm, "bare", ago(100))
    for pid in (old, bare):
        assert follow(api, proof_id=pid, status="Resolved").status_code == 409
    assert api.post(f"/api/proofs/versions/{vid}/approval", json={"on": ago(90)}).status_code == 200
    assert follow(api, proof_id=bare, status="Resolved", next_date=ago(-9)).status_code == 200
    assert api.get(f"/api/proofs/{bare}").get_json()["followup"]["next_date"] is None


def test_recording_an_approval_never_renews_a_proof(jm, api):
    _, old = proof(jm, "old", ago(900)); pid, bare = proof(jm, "bare", ago(100)); _, wait = proof(jm, "wait", ago(5), state="awaiting")
    rec = lambda vid, on, **d: api.post(f"/api/proofs/versions/{vid}/approval", json={"on": on, **d}).status_code
    assert rec(old, ago(10)) == 400                                                   # over two years old
    assert rec(bare, ago(101)) == 400 and rec(bare, ago(-1)) == 400 and rec(bare, "") == 400 and rec(bare, "soon") == 400
    assert rec(wait, ago(1)) == 409 and rec(999, ago(1)) == 404
    assert rec(bare, ago(90), by="Kim", reference="Email") == 200
    assert rec(bare, ago(80)) == 409                                                  # already on record
    d = api.get(f"/api/proofs/{pid}").get_json()
    assert d["versions"][0]["renewal"]["status"] == "current" and d["log"][0]["kind"] == "documented"


def test_a_tracked_item_joins_its_proof_once_there_is_one(jm, api):
    add = lambda **d: api.post("/api/proofs/tracked", json=d)
    assert add(customer="Nova", item="A-1", label_size='2" x 1"').get_json() == {"added": 1, "skipped": 0}
    assert add(customer="nova ", item="a-1", label_size="2.00 x 1.00").get_json() == {"added": 0, "skipped": 1}
    assert add(customer="Nova").status_code == 400
    r = api.get("/api/proofs/followups").get_json()["rows"][0]
    assert r["renewal"]["label"] == "New customer, proof needed"
    assert follow(api, tracked_id=r["tracked_id"], status="Proof requested", owner="Sam").status_code == 200
    proof(jm, "A-1", ago(9), customer="Nova", size="4.00 x 2.00")
    assert {r["renewal"]["status"] for r in api.get("/api/proofs/followups").get_json()["rows"]} == {"undocumented", "size"}
    with jm.db.connect() as conn:
        conn.execute("UPDATE proofs SET label_size='2 x 1'"); conn.commit()
    rows = api.get("/api/proofs/followups").get_json()["rows"]
    assert [(r["proof_id"], r["tracked_id"], r["followup"]["owner"]) for r in rows] == [(1, 1, "Sam")]
    assert api.delete("/api/proofs/tracked/1").status_code == 200                     # the proof keeps its follow-up
    assert api.get("/api/proofs/1").get_json()["followup"]["owner"] == "Sam"
    assert api.delete("/api/proofs/tracked/1").status_code == 404


def _upload(api, text):
    return api.post("/api/proofs/tracked", data={"file": (io.BytesIO(text.encode("utf-8-sig")), "items.csv")})


def test_items_can_be_tracked_from_a_csv(jm, api):
    r = _upload(api, "Customer,UPC / Item Number,Label Size\nAcme,012345678905,2 x 1\n\nAcme,B-2,\nacme,b-2,\n")
    assert r.get_json() == {"added": 2, "skipped": 1}
    assert listed(api, scope="tracked")[0] == ["012345678905", "B-2"]
    for bad, says in (("Name,Thing\na,b\n", "headings"), ("Customer,UPC\n", "no items"), ("Customer,UPC\nAcme,\n", "Enter a customer"),
                      ("Customer,UPC\nAcme,1.23457E+11\n", "Text"), ("", "headings")):
        r = _upload(api, bad)
        assert r.status_code == 400 and says in r.get_json()["error"]
    assert listed(api, scope="tracked")[1]["tracked"] == 2


def _report(api, name, **q):
    r = api.get(f"/api/proofs/reports/{name}", query_string=q)
    assert r.status_code == 200 and "attachment" in r.headers["Content-Disposition"]
    return list(csv.DictReader(io.StringIO(r.data.decode("utf-8-sig"))))


def test_reports(jm, api, tmp_path):
    pdf = tmp_path / "a.pdf"; pdf.write_bytes(b"%PDF-1.4")
    proof(jm, "good", ago(100), ago(90), path=str(pdf)); proof(jm, "gone", ago(800), path=str(tmp_path / "no.pdf"))
    api.post("/api/proofs/tracked", json={"customer": "=cmd()", "item": "+1"})
    follow(api, tracked_id=1, note="@Kim")
    assert [(r["UPC / Item Number"], r["Age in days"], r["Renewal"]) for r in _report(api, "artwork-age")] == \
        [("gone", "800", "Renewal required"), ("good", "100", "Current")]
    assert {r["UPC / Item Number"]: r["Result"] for r in _report(api, "coverage")} == \
        {"good": "OK", "gone": "PDF not at its saved path; Renewal required", "'+1": "New customer, proof needed"}
    r = _report(api, "follow-ups", scope="missing")
    assert [(x["Customer"], x["Note"], x["Follow-up"]) for x in r] == [("'=cmd()", "'@Kim", "Sent to customer")]
    assert [(x["What"], x["By"]) for x in _report(api, "history")] == [("Follow-up saved", "Dana"), ("Item tracked", "Dana")]
    assert api.get("/api/proofs/reports/other").status_code == 404


def test_deleting_a_draft_takes_its_follow_up_along(jm, api):
    pid, vid = proof(jm, "d", ago(1), state="draft")
    assert follow(api, proof_id=pid).status_code == 200
    assert api.delete(f"/api/proofs/versions/{vid}").status_code == 200
    with jm.db.connect() as conn:
        assert conn.execute("SELECT COUNT(*) FROM proof_followups").fetchone()[0] == 0


def test_the_screen_offers_the_same_statuses(jm, api):
    from jobmanager.proofs import proof_followups as F
    html = api.get("/").get_data(as_text=True)
    box = html.split('id="fu-status">')[1].split("</select>")[0]
    assert tuple(re.findall(r"<option>([^<]+)</option>", box)) == F.STATUSES

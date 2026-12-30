"""The job's data file beside its approved proof (proof_data.py)."""
import hashlib
import json
import os
import shutil
import subprocess
from datetime import datetime

import pytest
from openpyxl import Workbook, load_workbook

from test_job_proofs import add, ok
from test_proof_builder import PDF, spec
from test_proofs import _pdf, _registry, _row, lib  # noqa: F401  (lib is a fixture)

UPC, START = "719195001340", 26000000001
HERE = os.path.dirname(__file__)


@pytest.fixture
def api(jm, lib, tmp_path, monkeypatch):  # noqa: F811
    from jobmanager.proofs import proof_library as L
    monkeypatch.setattr(L, "PROOF_ROOT", str(tmp_path / "Proofs"))
    monkeypatch.setattr(jm.app, "READY_NEW_JOBS", False)
    return jm.app.app.test_client()


def built(jm, api, upc=UPC, **fields):
    """An approved proof made in the builder."""
    from jobmanager.proofs import proof_library as L
    s = {**spec(upc=upc, **{"qty": "100", "filter": "1", "gcp": upc[:6], **fields}), "v": 2}
    with jm.db.connect() as c:
        r = L.save_draft(c, None, s, None, "Dana", datetime.now())
        L.file_draft(c, r["version_id"], r["spec"], PDF, "Dana", datetime.now()); c.commit()
    ok(api, r["version_id"])
    return r


def make(jm, ticket="T1", upc=UPC, **more):
    res, code = jm.app.create_job({"customer": "Central", "title": "Finch", "job_ticket": ticket, "upc": upc, "quantity": 100, "lpr": 50,
                                   "overage_pct": 2, "label_size": "1.764 x 0.718", "inlay_type": "EOS-241-M830", "print_proof": False, **more})
    assert code == 201, res
    return res["job"]["id"]


def check(api, jid):
    return api.get(f"/api/jobs/{jid}/proof-data").get_json()["check"]


def lines(c):
    return {l["name"]: l for l in c["lines"]}


def wrong(c):
    return [l["name"] for l in c["lines"] if l["same"] is False]


def path(jm, jid):
    with jm.db.connect() as c:
        d = os.path.join(c.execute("SELECT folder_path FROM jobs WHERE id=?", (jid,)).fetchone()[0], "Data")
    return os.path.join(d, sorted(os.listdir(d))[0])


def change(file, fn):
    """Edit the job's workbook the way a person would in Excel. fn(row number, [serial, upc, epc]) gives the new row, or None to take it out."""
    wb = load_workbook(file); rows = list(wb.active.iter_rows(values_only=True)); wb.close()
    out = Workbook(); out.active.append(rows[0])
    for n, r in enumerate(rows[1:], 1):
        if (new := fn(n, list(r))) is not None:
            out.active.append(new)
    out.save(file)


def run(api, jid, n=1, **more):
    return api.post(f"/api/jobs/{jid}/rolls/{n}", json={"status": "running", "operator": "Sam", **more})


def right(api, jid, key, who="Sam"):
    return api.post(f"/api/jobs/{jid}/proof-data", json={"key": key, "operator": who})


# --- the same tags as the builder ------------------------------------------------------------------------------------

SPECS = [dict(gcp="719195"), dict(gcp="0719195", filter="2"), dict(gcp="07191950", filter="0"), dict(gcp="", plen="9"), dict(gcp="719195001"),
         dict(upc="00719195001340", gcp="0719195"), dict(upc="4006381333931", gcp="4006381"), dict(upc="10614141000415", gcp="0614141", filter="7"),
         dict(upc="71919500134"), dict(scheme="SGTIN-198", sertext="AB/", serial="42"), dict(scheme="SGTIN-198", sertext="", serial="42"),
         dict(scheme="SSCC-96", gcp="0614141", ssccext="3", serial="98", filter="6"), dict(scheme="SSCC-96", gcp="061414100001", serial="7"),
         dict(scheme="GRAI-96", gcp="0614141", assettype="12345", serial="400"), dict(scheme="GRAI-96", gcp="061414112345", assettype="", serial="400"),
         dict(scheme="GIAI-96", gcp="0614141", serial="5678", filter="1"), dict(scheme="PFX", hexprefix="E280 1190", serial="255"),
         dict(scheme="PFX", hexprefix="34083328448A2E", serfmt="dec", serial="380021"), dict(scheme="PFX", hexprefix="ab", epcbits="128", serial="10")]


@pytest.mark.skipif(not shutil.which("node"), reason="node isn't installed")
def test_the_tags_are_the_ones_the_builder_shows(jm):
    from jobmanager import proof_data as D
    specs = [{**spec(**{"qty": "150", **f}), "v": 2} for f in SPECS] + [{**spec(filter="5", qty="3"), "v": 1}]
    js = """const E = require(process.argv[1]); E.setMeasurer((t, fs) => t.length * fs * 0.5);
        console.log(JSON.stringify(JSON.parse(process.argv[2]).map(s => { const e = E.render(E.cleanSpec(s)).encoding; return e && [e.first.hex, e.last.hex]; })))"""
    out = subprocess.run([shutil.which("node"), "-e", js, os.path.join(HERE, "..", "static", "proofs", "label-engine.js"), json.dumps(specs)],
                         capture_output=True, text=True, timeout=60)
    assert out.returncode == 0, out.stderr
    for s, want in zip(specs, json.loads(out.stdout), strict=True):
        p = D.Plan(s)
        assert want and [p.first, p.last] == want, s["fields"]
        assert p.split(p.first) == (p.key, p.start) and p.split(p.last) == (p.key, p.start + p.qty - 1), s["fields"]
        assert p.describe(p.last) == p.facts, s["fields"]


def test_what_a_tag_says(jm):
    from jobmanager import proof_data as D
    assert D.decode("30342BE56C0021860DB88401") == {"Kind of tag": "SGTIN-96", "UPC": UPC, "Filter": "1", "Company prefix": "0719195"}
    assert "Not a standard tag" in D.decode("E2004ABCDEF0123456789ABC")["Kind of tag"]


@pytest.mark.parametrize("f", [dict(gcp=""), dict(gcp="999999"), dict(upc=""), dict(serial="abc"), dict(scheme="PFX", hexprefix=""),
                               dict(scheme="GRAI-96", assettype="1"), dict(scheme="SSCC-96", gcp="12")])
def test_a_label_that_says_too_little_is_not_guessed(jm, f):
    from jobmanager import proof_data as D
    with pytest.raises(D.Unclear):
        D.Plan({**spec(**f), "v": 2})


# --- a job -----------------------------------------------------------------------------------------------------------

def test_the_apps_own_file_matches_and_the_job_starts(jm, api):
    built(jm, api); jid = make(jm)
    c = check(api, jid)
    assert c["state"] == "same" and not c["asks"] and "102 rows" in c["text"], c
    assert lines(c)["First tag"]["same"] and lines(c)["Last tag"]["note"] == "2 more than the proof, the job's overage"
    assert run(api, jid).status_code == 200


def test_nothing_is_written_and_no_serial_is_taken(jm, api):
    built(jm, api); jid = make(jm); file = path(jm, jid)
    snap = lambda: (hashlib.sha256(open(file, "rb").read()).hexdigest(), os.stat(file).st_mtime_ns, sorted(os.listdir(os.path.dirname(file))),
                    jm.app.SS.next_start(UPC), {f: open(os.path.join(jm.app.SS.SERIAL_REGISTRY_DIR, f)).read()
                                                for f in os.listdir(jm.app.SS.SERIAL_REGISTRY_DIR) if f.endswith(".txt")})
    before = snap()
    check(api, jid); change_nothing = run(api, jid)
    assert change_nothing.status_code == 200 and snap() == before


@pytest.mark.parametrize("fields, names", [(dict(filter="2"), {"Filter"}), (dict(gcp="07191950"), {"Company prefix"}),
                                           (dict(serial="26000005001"), {"First tag", "Last tag"}), (dict(qty="150"), {"Last tag"}), (dict(qty="50"), {"Last tag"})])
def test_a_proof_that_says_something_else(jm, api, fields, names):
    built(jm, api, **fields); jid = make(jm)
    c = check(api, jid)
    assert c["state"] == "different" and c["asks"] and names <= set(wrong(c)), c


@pytest.mark.parametrize("url, body", [("/rolls/1", {"status": "running"}), ("/rolls/1/printer", {"printer": "P1"}),
                                       ("/rolls/bulk", {"roll_numbers": [1], "status": "running"}), ("", {"status": "In Progress"})])
def test_every_start_shows_the_difference_first(jm, api, url, body):
    built(jm, api, filter="2"); jid = make(jm)
    call = lambda: (api.post if url else api.patch)(f"/api/jobs/{jid}{url}", json={"operator": "Sam", **body})
    r = call()
    assert r.status_code == 409 and lines(r.get_json()["proof_data"])["Filter"]["same"] is False
    job = api.get(f"/api/jobs/{jid}").get_json()
    assert job["job"]["status"] == "Pending" and {x["status"] for x in job["rolls"]} == {"pending"}
    key = r.get_json()["proof_data"]["key"]
    assert right(api, jid, key, who="").status_code == 400 and right(api, jid, "old").status_code == 409
    assert right(api, jid, key).status_code == 200
    assert call().status_code == 200
    c = check(api, jid)
    assert c["state"] == "different" and c["ok"]["by"] == "Sam" and not c["asks"]
    with jm.db.connect() as conn:
        acts = [r[0] for r in conn.execute("SELECT message FROM activity WHERE job_id=?", (jid,))]
    assert any("data file is right although it differs from proof" in m and "Filter" in m for m in acts)


def test_one_wrong_row_in_the_middle_is_found(jm, api):
    from jobmanager.output.generators import generate_epc
    built(jm, api); jid = make(jm)
    change(path(jm, jid), lambda n, r: [r[0], r[1], generate_epc("036000291452", START + n - 1)] if n == 60 else r)
    c = check(api, jid)
    assert {"UPC", "Rows checked"} <= set(wrong(c)) and "First tag" not in wrong(c), c
    assert "036000291452 (1 row, first at row 61)" in lines(c)["UPC"]["file"] and "1 not for this proof" in lines(c)["Rows checked"]["file"]


def test_a_blank_epc_and_a_wrong_upc_column(jm, api):
    built(jm, api); jid = make(jm)
    change(path(jm, jid), lambda n, r: [r[0], r[1], None] if n == 5 else [r[0], 36000291452, r[2]] if n == 7 else r)
    c = check(api, jid)
    assert "No EPC (1 row, first at row 6)" in lines(c)["Kind of tag"]["file"] and "036000291452" in lines(c)["UPC column"]["file"]
    assert {"Kind of tag", "UPC column"} <= set(wrong(c))


def test_a_file_changed_after_it_was_accepted_asks_again(jm, api):
    built(jm, api, filter="2"); jid = make(jm)
    assert right(api, jid, check(api, jid)["key"]).status_code == 200 and run(api, jid).status_code == 200
    change(path(jm, jid), lambda n, r: r if n > 10 else None)
    r = run(api, jid, 2)
    assert r.status_code == 409 and "First tag" in wrong(r.get_json()["proof_data"])


def test_a_short_file_is_different(jm, api):
    built(jm, api); jid = make(jm)
    change(path(jm, jid), lambda n, r: r if n <= 90 else None)
    c = check(api, jid)
    assert wrong(c) == ["Last tag"] and "10 before" in lines(c)["Last tag"]["note"]


def test_a_repeat_order_goes_on_from_the_last_one(jm, api):
    built(jm, api); make(jm); again = make(jm, "T2")
    c = check(api, again)
    assert c["state"] == "same" and lines(c)["First tag"]["same"] is None and "earlier order" in lines(c)["First tag"]["note"], c
    assert run(api, again).status_code == 200


def test_more_than_one_file_and_added_data(jm, api):
    built(jm, api); jid = make(jm, qty_db=60)
    res, code = jm.app.add_data(jid, {"quantity": 50, "reason": "Short", "added_by": "Sam"})
    assert code in (200, 201), res
    c = check(api, jid)
    assert c["state"] == "same" and len(c["files"]) == 3 and "152 rows" in c["text"], c


def test_a_proof_that_is_only_a_pdf_says_so_and_stops_nothing(jm, api):
    add(api, UPC, customer="Central"); jid = make(jm)
    c = check(api, jid)
    assert c["state"] == "pdf" and "only a PDF" in c["text"] and not c["lines"] and not c["asks"]
    assert run(api, jid).status_code == 200


def test_a_job_with_no_proof_or_that_is_over_has_nothing_to_say(jm, api):
    jid = make(jm)
    assert check(api, jid) is None and run(api, jid).status_code == 200
    built(jm, api, upc=jm.upc(3), filter="2"); done = make(jm, "T3", upc=jm.upc(3))
    assert check(api, done)["asks"]
    api.patch(f"/api/jobs/{done}", json={"status": "Complete", "finish_rolls": True, "operator": "Sam"})
    assert check(api, done) is None


def test_a_file_that_cant_be_read_is_not_passed(jm, api):
    built(jm, api); jid = make(jm)
    with open(path(jm, jid), "wb") as f:
        f.write(b"PK\x03\x04 cut off")
    c = check(api, jid)
    assert c["state"] == "unread" and c["asks"]
    r = run(api, jid)
    assert r.status_code == 409 and r.get_json()["proof_data"]["state"] == "unread"
    assert right(api, jid, c["key"]).status_code == 200 and "proof_data" not in run(api, jid).get_json()


def test_a_file_without_epcs_says_why(jm, api):
    built(jm, api); jid = make(jm); file = path(jm, jid)
    wb = Workbook(); wb.active.append(["Name"]); wb.active.append(["Finch"]); wb.save(file)
    c = check(api, jid)
    assert c["state"] == "unread" and c["text"] == f"{os.path.basename(file)} has no EPC column"


def test_no_data_file_yet(jm, api):
    built(jm, api); jid = make(jm); os.remove(path(jm, jid))
    c = check(api, jid)
    assert c["state"] == "nofile" and not c["asks"] and "proof_data" not in run(api, jid).get_json()


def test_random_numbers_have_no_first_or_last_tag(jm, api):
    from jobmanager import proof_data as D
    p = D.Plan({**spec(scheme="PFX", hexprefix="E2004", qty="2"), "v": 2})
    s = {"rows": 2, "groups": {p.key: [2, 1, "E2004" + "A" * 19]}, "more": 0, "upcs": {}, "first": ("E2004" + "A" * 19, 5), "last": ("E2004" + "B" * 19, 1)}
    out = D.compare(p, [("GO2.xlsx", s)], {"data_sheet": "go2_rand", "upc": None}, lambda n: False)
    assert [l["name"] for l in out if l["same"] is False] == []


def test_a_held_job_asks_about_the_data_then_the_hold(jm, api):
    built(jm, api, filter="2"); jid = make(jm)
    api.patch(f"/api/jobs/{jid}", json={"status": "On Hold", "operator": "Sam", "hold": {"reason": "Material", "waiting_on": "Purchasing"}})
    r = run(api, jid)
    assert r.status_code == 409 and "proof_data" in r.get_json()
    right(api, jid, r.get_json()["proof_data"]["key"])
    assert "hold" in run(api, jid).get_json() and run(api, jid, hold_ok=True).status_code == 200

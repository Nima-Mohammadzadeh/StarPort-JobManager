"""The EPC filter value of a job: 1 unless chosen, and the same everywhere the job's EPCs are written or checked."""
import glob
import io
import os
import sqlite3

import pytest
from openpyxl import load_workbook

UPC, START = "719195001340", 26000000001
# UPC 719195001340, serial 26000000001: only the third and fourth characters hold the filter value.
EPC = {0: "30142BE56C0021860DB88401", 1: "30342BE56C0021860DB88401", 2: "30542BE56C0021860DB88401", 3: "30742BE56C0021860DB88401",
       4: "30942BE56C0021860DB88401", 5: "30B42BE56C0021860DB88401", 6: "30D42BE56C0021860DB88401", 7: "30F42BE56C0021860DB88401"}


@pytest.fixture
def cl(jm):
    return jm.app.app.test_client()


def make(cl, n=1, code=201, **more):
    r = cl.post("/api/jobs", json={"customer": "Acme", "title": f"Case {n}", "job_ticket": f"C{n}", "upc": UPC, "quantity": 100, "lpr": 50,
                                   "created_by": "Dana", **more})
    assert r.status_code == code, r.get_json()
    return r.get_json()


def epcs(path):
    wb = load_workbook(path, read_only=True)
    try:
        return [r[2] for r in wb.active.iter_rows(min_row=2, values_only=True)]
    finally:
        wb.close()


def data_files(job):
    return sorted(glob.glob(os.path.join(job["folder_path"], "Data", "*.xlsx")))


def rolls(cl, jid):
    return cl.get(f"/api/jobs/{jid}").get_json()["rolls"]


def scan(cl, raw, job_id=""):
    return cl.post("/api/rewind/lookup", json={"raw": raw, "job_id": job_id}).get_json()


def filters(values):
    return {v[:4] for v in values}


def test_all_eight_values_encode_and_read_back(jm):
    from jobmanager.output.generators import EPC_FILTERS, decode_epc, generate_epc
    assert set(EPC_FILTERS) == set(EPC)
    for f, epc in EPC.items():
        assert generate_epc(UPC, START, f) == epc
        assert decode_epc(epc) == {"upc": UPC, "serial": START, "filter": f}
    assert generate_epc(UPC, START) == EPC[1]


@pytest.mark.parametrize("sent", [{}, {"epc_filter": ""}, {"epc_filter": None}, {"epc_filter": "1"}])
def test_a_job_uses_1_unless_told(cl, sent):
    job = make(cl, **sent)["job"]
    assert job["epc_filter"] == 1 and epcs(data_files(job)[0])[0] == EPC[1]


@pytest.mark.parametrize("f", [0, 2, 7])
def test_the_data_file_and_rolls_have_the_chosen_value(cl, f):
    job = make(cl, epc_filter=str(f))["job"]
    found = epcs(data_files(job)[0])
    assert job["epc_filter"] == f and found[0] == EPC[f] and len(set(found)) == 100 and filters(found) == {EPC[f][:4]}
    r = rolls(cl, job["id"])
    assert [(x["epc_start"], x["epc_end"]) for x in r] == [(found[0], found[49]), (found[50], found[99])]


@pytest.mark.parametrize("bad", ["8", "-1", "x", "1.5", "12", True, [2]])
def test_a_bad_value_is_refused_and_takes_no_serials(cl, bad):
    assert "0 to 7" in make(cl, code=400, epc_filter=bad)["error"]
    assert cl.get(f"/api/upc/{UPC}").get_json()["is_new"]
    r = cl.post("/api/tools/database", json={"upc": UPC, "quantity": 5, "operator": "Dana", "note": "x", "epc_filter": bad})
    assert r.status_code == 400 and cl.get(f"/api/upc/{UPC}").get_json()["is_new"]


def test_item_and_case_jobs_of_one_upc_never_share_a_serial(cl):
    item, case = make(cl, 1)["job"], make(cl, 2, epc_filter=2)["job"]
    assert case["start_serial"] == item["start_serial"] + 100
    assert cl.get(f"/api/upc/{UPC}").get_json()["last_job"]["epc_filter"] == 2


def test_added_data_and_a_rebuilt_file_keep_the_value(cl):
    job = make(cl, epc_filter=2)["job"]
    first = data_files(job)[0]
    before = epcs(first)
    r = cl.post(f"/api/jobs/{job['id']}/additions", json={"quantity": 60, "operator": "Dana", "reason": "short"})
    assert r.status_code == 201, r.get_json()
    added = [f for f in data_files(job) if "_ADD" in f]
    assert len(added) == 1 and filters(epcs(added[0])) == {"3054"}
    assert filters(x["epc_start"] for x in rolls(cl, job["id"])) == {"3054"}
    os.remove(first)
    assert cl.post(f"/api/jobs/{job['id']}/regenerate").get_json()["rebuilt_database"] and epcs(first) == before


def test_a_job_from_before_the_choice_is_a_1(jm, cl):
    job = make(cl)["job"]
    with jm.app.DB.connect() as conn:
        conn.execute("UPDATE jobs SET epc_filter=NULL")
        conn.execute("DELETE FROM job_rolls")
        conn.commit()
    assert rolls(cl, job["id"])[0]["epc_start"] == EPC[1]
    assert scan(cl, EPC[1], job["id"])["result"] == "found"


def test_restore_does_not_call_an_old_job_changed_just_for_the_new_column(jm, cl, tmp_path):
    job = make(cl)["job"]
    with jm.app.DB.connect() as conn:
        conn.execute("UPDATE jobs SET epc_filter=NULL")                    # as the update leaves an existing job
        conn.commit()
    live, old = sqlite3.connect(jm.config.DB_PATH), sqlite3.connect(tmp_path / "backup.db")
    try:
        live.backup(old)
        old.execute("ALTER TABLE jobs DROP COLUMN epc_filter")             # a backup made before there was a filter
        old.commit()
        assert jm.restore().compare_jobs(live, old) == ([], [])
        live.execute("UPDATE jobs SET notes='changed since'")
        assert [j["job_number"] for j in jm.restore().compare_jobs(live, old)[1]] == [job["job_number"]]
    finally:
        live.close()
        old.close()


def test_a_scanned_tag_must_have_the_jobs_value(cl):
    job = make(cl, epc_filter=2)["job"]
    for where in (job["id"], ""):
        assert scan(cl, EPC[2], where)["result"] == "found"
        r = scan(cl, EPC[1], where)
        assert r["result"] == "wrong_filter" and "1 - item sold at checkout" in r["message"] and "2 - full case" in r["message"]


def test_a_whole_sample_epc_must_have_the_jobs_value(jm, cl):
    from jobmanager import epc_sample
    job = make(cl, epc_filter=2)["job"]
    r = [{"start": START, "end": START + 99}]
    assert epc_sample.find(job, r, EPC[2]) == START and epc_sample.find(job, r, EPC[2][-5:]) == START
    assert epc_sample.find(job, r, EPC[1]) is None


def test_the_printed_sheets_say_so_only_when_it_is_not_1(cl):
    def sheets(job):
        text = ""
        for p in glob.glob(os.path.join(job["folder_path"], "*.html")):
            with open(p, encoding="utf-8") as fh:
                body = fh.read()
            text += body
        assert text
        return text.count("2 - full case")
    assert sheets(make(cl, 1)["job"]) == 0 and sheets(make(cl, 2, epc_filter=2)["job"]) == 2


def test_the_tools_database(cl):
    def rows(body):
        r = cl.post("/api/tools/database", json=body)
        assert r.status_code == 200, r.get_json()
        return epcs(io.BytesIO(r.data))
    new = {"upc": UPC, "quantity": 5, "operator": "Dana", "note": "sample"}
    assert filters(rows(new)) == {"3034"} and filters(rows({**new, "epc_filter": "2"})) == {"3054"}
    job = make(cl, epc_filter=6)["job"]
    assert rows({"mode": "job", "job_id": job["id"]}) == epcs(data_files(job)[0])


def test_batch_add_and_a_job_with_no_upc(cl):
    r = cl.post("/api/jobs/batch", json={"jobs": [
        {"customer": "Acme", "title": "Case", "upc": UPC, "quantity": 10, "epc_filter": "2", "created_by": "Dana"},
        {"customer": "Acme", "title": "Tag", "quantity": 10, "job_type": "special", "epc_filter": "2", "created_by": "Dana"}]}).get_json()
    got = {j["title"]: j["epc_filter"] for j in cl.get("/api/jobs?view=active").get_json()["jobs"]}
    assert got == {"Case": 2, "Tag": None}, r


def test_a_proof_started_from_the_job_gets_the_value(cl):
    job = make(cl, epc_filter=2)["job"]
    assert cl.get(f"/api/jobs/{job['id']}").get_json()["proof"]["prefill"]["epc_filter"] == 2


# ---- a 14-digit case number (GTIN-14) ----
# Worked out with GS1's own EPC encoder: GTIN 10073286654790, 7-digit company prefix, filter 2, serial 408958.
CASE, CASE_SERIAL, CASE_EPC = "10073286654790", 408958, "3054047918A199C000063D7E"


def case_job(cl, n=1, **more):
    return make(cl, n, upc=CASE, epc_filter=2, serial_mode="manual", start_serial=CASE_SERIAL, **more)["job"]


def test_a_case_number_matches_the_gs1_example(jm):
    from jobmanager.output.generators import decode_epc, generate_epc, validate_upc
    assert validate_upc(CASE)["valid"] and generate_epc(CASE, CASE_SERIAL, 2) == CASE_EPC
    assert decode_epc(CASE_EPC) == {"upc": CASE, "serial": CASE_SERIAL, "filter": 2}


@pytest.mark.parametrize("blank", [{}, {"epc_filter": ""}, {"epc_filter": None}])
def test_a_case_number_gets_2_unless_told(cl, blank):
    job = make(cl, upc=CASE, **blank)["job"]
    assert job["epc_filter"] == 2 and filters(epcs(data_files(job)[0])) == {"3054"}
    told = make(cl, 2, upc=CASE, epc_filter="1")["job"]
    assert told["epc_filter"] == 1 and filters(epcs(data_files(told)[0])) == {"3034"}
    r = cl.post("/api/tools/database", json={"upc": CASE, "quantity": 5, "operator": "Dana", "note": "x", **blank})
    assert r.status_code == 200 and filters(epcs(io.BytesIO(r.data))) == {"3054"}


def test_a_14_digit_item_number_is_not_a_case(jm):
    from jobmanager.output.generators import usual_filter, validate_upc
    assert validate_upc("04006381333931")["valid"]
    assert [usual_filter(u) for u in ("04006381333931", UPC, "", None, CASE)] == [1, 1, 1, 1, 2]


def test_a_case_job_from_start_to_scan(cl):
    job = case_job(cl)
    (path,) = data_files(job)
    assert os.path.basename(path) == f"{CASE}.xlsx" and epcs(path)[0] == CASE_EPC and job["upc"] == CASE
    r = scan(cl, CASE_EPC)
    assert r["result"] == "found" and r["roll"]["serial"] == CASE_SERIAL and r["roll"]["label_no"] == 1
    info = cl.get(f"/api/upc/{CASE}").get_json()
    assert info["valid"] and not info["is_new"] and info["next_start"] > CASE_SERIAL + 99
    assert cl.get(f"/api/serials/{CASE}").get_json()["rows"]
    r = cl.post(f"/api/jobs/{job['id']}/additions", json={"quantity": 10, "operator": "Dana", "reason": "x"})
    assert r.status_code == 201, r.get_json()


def test_a_case_serial_is_never_given_twice(cl):
    case_job(cl)
    r = make(cl, 2, code=400, upc=CASE, serial_mode="manual", start_serial=CASE_SERIAL + 99)
    assert r["conflicts"]


def test_a_upc_with_00_in_front_is_sent_back_to_its_12_digits(jm, cl):
    import serial_registry
    r = make(cl, code=400, upc="00" + UPC)
    assert r["corrected_upc"] == UPC
    for bad in ("00" + UPC, "1" + UPC, "", "12345"):
        for call in (lambda: serial_registry.allocate_serials(bad, "JOB-1", 5), lambda: serial_registry.seed_last_used(bad, 5),
                     lambda: serial_registry.allocate_range(bad, "JOB-1", 1, 5)):
            with pytest.raises(ValueError):
                call()


@pytest.mark.parametrize("bad, fixed", [("10073286654791", CASE), ("1007328665479", None), ("100732866547901", None)])
def test_a_mistyped_case_number_is_refused(jm, bad, fixed):
    from jobmanager.output.generators import validate_upc
    v = validate_upc(bad)
    assert not v["valid"] and v.get("corrected_upc") == fixed


def test_a_case_template_is_matched_by_its_number(jm):
    with jm.app.DB.connect() as conn:
        for i, n in enumerate((CASE, UPC)):
            conn.execute("INSERT INTO btw_templates (name, file_path, active, created_at, updated_at) VALUES (?,?,1,'2026-01-01','2026-01-01')", (f"Label {i}", f"Z/Acme - {n}.btw"))
        conn.commit()
    m = jm.app.match_templates(upc=CASE)
    assert CASE in m["candidates"][0]["file_path"] and m["confidence"] == "upc"

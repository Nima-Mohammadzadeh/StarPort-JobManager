"""Checking rolls into boxes, and the packing list (packing.py, output/packing_list.py)."""
import pytest


def epc_of(*a):
    from jobmanager.output.generators import generate_epc
    return generate_epc(*a)


@pytest.fixture
def cl(jm):
    return jm.app.app.test_client()


def make(jm, n=1, done=(1, 2, 3)):
    j = jm.job(n, qty=200)["job"]                 # 204 labels, 50 to a roll: 5 rolls, the last one short
    c = jm.app.app.test_client()
    for r in done:
        assert c.post(f"/api/jobs/{j['id']}/rolls/{r}", json={"status": "complete", "operator": "Sam"}).status_code == 200
    return j["id"], c.get(f"/api/jobs/{j['id']}").get_json()["rolls"]


def pack(cl, jid, box=1, **body):
    r = cl.post(f"/api/jobs/{jid}/packing", json={"box": box, "operator": "Dana", **body})
    return r.status_code, r.get_json()


def boxes(cl, jid):
    return {r["roll_number"]: r["box"] for r in cl.get(f"/api/jobs/{jid}/packing").get_json()["rolls"] if r["box"]}


def log(cl, jid):
    return [i["message"] for i in cl.get(f"/api/activity?job_id={jid}").get_json()["items"] if i["kind"] == "pack"]


def test_a_scanned_tag_packs_its_roll(jm, cl):
    jid, rolls = make(jm)
    middle = epc_of(jm.upc(1), rolls[1]["serial_start"] + 7)
    code, d = pack(cl, jid, raw=middle.lower())
    assert code == 200 and d["changed"] == [2]
    r = d["rolls"][1]
    assert (r["box"], r["packed_by"], r["packed_how"]) == (1, "Dana", "scan") and r["packed_at"]
    code, d = pack(cl, jid, raw=middle)
    assert code == 200 and d["changed"] == [] and d["roll_numbers"] == [2]


def test_a_tag_from_another_job_is_refused(jm, cl):
    jid, _ = make(jm)
    _, other = make(jm, 2)
    same = jm.job(3, qty=100, upc=jm.upc(1))["job"]["id"]               # the same UPC, later serials
    later = cl.get(f"/api/jobs/{same}").get_json()["rolls"]
    for epc in (other[0]["epc_start"], later[0]["epc_start"]):
        code, d = pack(cl, jid, raw=epc)
        assert code == 409 and ("Wrong product" in d["error"] or "different job" in d["error"])
    assert boxes(cl, jid) == {}


def test_a_tag_with_the_wrong_filter_is_refused(jm, cl):
    jid, rolls = make(jm)
    code, d = pack(cl, jid, raw=epc_of(jm.upc(1), rolls[0]["serial_start"], 2))
    assert code == 409 and "filter" in d["error"] and boxes(cl, jid) == {}


def test_other_scans_say_what_to_do(jm, cl):
    jid, _ = make(jm)
    make(jm, 2)
    for raw, words in ((jm.upc(1), "label's barcode"), ("T1", "but not the roll"), ("T2", "different job"), ("hello", "No job")):
        code, d = pack(cl, jid, raw=raw)
        assert code == 409 and words in d["error"], d


def test_typed_numbers_and_ranges(jm, cl):
    jid, _ = make(jm)
    assert pack(cl, jid, raw="1-2")[1]["changed"] == [1, 2]
    assert pack(cl, jid, box=2, raw=" 3 ")[1]["rolls"][2]["packed_how"] == "hand"
    assert boxes(cl, jid) == {1: 1, 2: 1, 3: 2}
    for raw, words in (("3-1", "1-3"), ("9", "no roll 9"), ("0", "no roll 0")):
        code, d = pack(cl, jid, raw=raw)
        assert code == 409 and words in d["error"]


def test_text_that_only_looks_like_roll_numbers(jm, cl):
    jid, _ = make(jm)
    for raw in ("1 2", "1-2-3", "-1", "1-", "1" + " " * 5000 + "x"):
        assert pack(cl, jid, raw=raw)[0] == 409
    assert boxes(cl, jid) == {}
    assert pack(cl, jid, raw="1 \u2013 2")[1]["changed"] == [1, 2]


def test_only_done_rolls_and_all_or_none(jm, cl):
    jid, rolls = make(jm)
    code, d = pack(cl, jid, raw="3-4")
    assert code == 409 and "Roll 4 is not done yet" in d["error"] and boxes(cl, jid) == {}
    assert pack(cl, jid, raw=rolls[3]["epc_start"])[0] == 409


def test_moving_to_another_box_is_asked_first(jm, cl):
    jid, _ = make(jm)
    pack(cl, jid, roll_numbers=[1])
    code, d = pack(cl, jid, box=2, roll_numbers=[1, 2])
    assert code == 409 and "already in box 1" in d["error"] and d["move"] == [1, 2] and boxes(cl, jid) == {1: 1}
    assert pack(cl, jid, box=2, roll_numbers=[1, 2], move=True)[1]["changed"] == [1, 2]
    assert boxes(cl, jid) == {1: 2, 2: 2}


def test_taking_out(jm, cl):
    jid, _ = make(jm)
    pack(cl, jid, raw="1-2")
    code, d = pack(cl, jid, box=None, roll_numbers=[2, 3])
    assert code == 200 and d["changed"] == [2] and boxes(cl, jid) == {1: 1}
    assert d["rolls"][1]["packed_by"] is None and "taken out" in log(cl, jid)[0]


@pytest.mark.parametrize("status", ["running", "paused", "pending"])
def test_a_roll_that_is_opened_again_comes_out_of_its_box(jm, cl, status):
    jid, _ = make(jm)
    pack(cl, jid, raw="1-2")
    assert cl.post(f"/api/jobs/{jid}/rolls/1", json={"status": status, "operator": "Sam"}).status_code == 200
    assert boxes(cl, jid) == {2: 1}
    assert "1 taken out of the box" in cl.get(f"/api/activity?job_id={jid}").get_json()["items"][0]["message"]


def test_the_log_has_one_line_per_box(jm, cl):
    jid, _ = make(jm)
    for n in (1, 2):
        pack(cl, jid, raw=str(n))
    pack(cl, jid, box=2, raw="3")
    said = log(cl, jid)
    assert len(said) == 2 and "box 2 has roll 3 (3 of 5 packed)" in said[0] and "box 1 has rolls 1\u20132 (2 of 5 packed)" in said[1]


def test_held_cancelled_and_archived_jobs_are_not_packed(jm, cl):
    jid, _ = make(jm)
    pack(cl, jid, raw="1")
    hold = {"reason": "Quality", "waiting_on": "Lead"}
    for change, words in (({"status": "On Hold", "hold": hold}, "on hold: Quality"), ({"status": "Cancelled"}, "cancelled")):
        assert cl.patch(f"/api/jobs/{jid}", json=change).status_code == 200
        code, d = pack(cl, jid, raw="2")
        assert code == 409 and words in d["error"]
        assert words in cl.get(f"/api/jobs/{jid}/packing").get_json()["blocked"]
    cl.post(f"/api/jobs/{jid}/archive", json={})
    assert "archived" in pack(cl, jid, box=None, roll_numbers=[1])[1]["error"]
    assert "Box 1" in cl.get(f"/jobs/{jid}/packing-list").get_data(as_text=True)


@pytest.mark.parametrize("body", [
    {}, {"box": 1}, {"box": 0, "raw": "1"}, {"box": 1000, "raw": "1"}, {"box": "x", "raw": "1"}, {"box": True, "raw": "1"}, {"box": None, "raw": "1"},
    {"box": 1.5, "roll_numbers": [1]}, {"box": 1, "roll_numbers": "1"}, {"box": 1, "roll_numbers": [None]}, {"box": 1, "roll_numbers": [True]},
    {"box": 1, "roll_numbers": []}, {"box": 1, "raw": {"a": 1}}, [1]])
def test_bad_input_is_a_400(jm, cl, body):
    jid, _ = make(jm)
    assert cl.post(f"/api/jobs/{jid}/packing", json=body).status_code == 400
    assert boxes(cl, jid) == {}


def test_missing_job(jm, cl):
    assert cl.get("/api/jobs/99/packing").status_code == cl.get("/jobs/99/packing-list").status_code == 404
    assert pack(cl, 99, raw="1")[0] == 404


def test_packing_list(jm, cl):
    jid, rolls = make(jm)
    with jm.db.connect() as conn:
        conn.execute("UPDATE jobs SET title='<b>Tag</b>' WHERE id=?", (jid,)); conn.commit()
    assert "Nothing is packed yet" in cl.get(f"/jobs/{jid}/packing-list?print=1").get_data(as_text=True)
    pack(cl, jid, raw="1-2")
    pack(cl, jid, box=2, raw="3")
    page = cl.get(f"/jobs/{jid}/packing-list").get_data(as_text=True)
    assert "2 boxes, 3 of 5 rolls, 150 labels" in page and "&lt;b&gt;Tag" in page and "<b>Tag" not in page and "window.print" not in page
    for r in rolls[:3]:
        assert f"{r['serial_start']:,} \u2013 {r['serial_end']:,}" in page
    assert f"{rolls[3]['serial_start']:,} \u2013" not in page
    one = cl.get(f"/jobs/{jid}/packing-list?box=2&print=1").get_data(as_text=True)
    assert "Box 2" in one and "Box 1" not in one and "1 box, 1 of 5 rolls, 50 labels" in one and "window.print" in one
    assert "Box 7 is empty" in cl.get(f"/jobs/{jid}/packing-list?box=7").get_data(as_text=True)


def test_a_job_with_no_serials(jm, cl):
    res, code = jm.app.create_job({"customer": "Acme", "title": "Plain", "job_ticket": "P1", "job_type": "special", "quantity": 100, "lpr": 50})
    assert code == 201, res
    jid = res["job"]["id"]
    cl.get(f"/api/jobs/{jid}")
    cl.post(f"/api/jobs/{jid}/rolls/1", json={"status": "complete", "operator": "Sam"})
    assert pack(cl, jid, raw="1")[0] == 200
    page = cl.get(f"/jobs/{jid}/packing-list").get_data(as_text=True)
    assert "50 labels" in page and "Serial numbers" not in page


def test_rolls_from_a_customers_file_match_on_their_first_and_last_tag(jm, cl):
    jid, _ = make(jm)
    with jm.db.connect() as conn:
        conn.execute("UPDATE job_rolls SET serial_start=NULL, serial_end=NULL, epc_start='ABCD00000000000000000001', epc_end='ABCD00000000000000000099'"
                     " WHERE job_id=? AND roll_number=2", (jid,)); conn.commit()
    assert pack(cl, jid, raw="ABCD00000000000000000099")[1]["changed"] == [2]


def test_the_update_adds_the_columns_and_can_run_twice(jm):
    with jm.db.connect() as conn:
        for col in ("box", "packed_at", "packed_by", "packed_how"):
            conn.execute(f"ALTER TABLE job_rolls DROP COLUMN {col}")
        conn.execute("PRAGMA user_version=16"); conn.commit()
    jm.app.init_db()
    with jm.db.connect() as conn:
        jm.migrations._v17_packing(conn)
        assert {"box", "packed_at", "packed_by", "packed_how"} <= {r[1] for r in conn.execute("PRAGMA table_info(job_rolls)")}

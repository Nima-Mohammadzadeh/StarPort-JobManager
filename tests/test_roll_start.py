"""The checks before a roll starts (roll_start.py): the job's ribbon, then a first tag that belongs to the roll."""
import pytest

RIBBON = 'AWXFH 2.56"'
SKIP = {"skip": "No scanner here"}


@pytest.fixture
def cl(jm):
    jm.start_checks(True)
    return jm.app.app.test_client()


def _job(jm, n=1, **more):
    """A job of 100 labels in rolls of 50, with a ribbon."""
    res, code = jm.app.create_job({"customer": "Acme", "title": f"Item {n}", "job_ticket": f"T{n}", "upc": jm.upc(n), "quantity": 100,
                                   "lpr": 50, "label_size": '2" x 1"', "material": "Paper", **more})
    assert code == 201, res
    return res["job"]["id"]


def _sheet_job(jm, sheet, customer, n=5):
    return _job(jm, n, job_type="special", customer=customer, data_sheet=sheet, upc="", material="")


def _rolls(cl, jid):
    return cl.get(f"/api/jobs/{jid}").get_json()["rolls"]


def _start(cl, jid, n=1, checks=None, how="printer", **more):
    body = {"operator": "Sam", **({"printer": "P1"} if how == "printer" else {"status": "running"}), **more}
    if checks is not None:
        body["checks"] = checks
    return cl.post(f"/api/jobs/{jid}/rolls/{n}" + ("/printer" if how == "printer" else ""), json=body)


def _tag(cl, jid, tag, n=1):
    r = cl.post(f"/api/jobs/{jid}/rolls/{n}/first-tag", json={"tag": tag})
    assert r.status_code == 200, r.get_json()
    return r.get_json()


def _history(cl, jid):
    return [i["message"] for i in cl.get(f"/api/activity?job_id={jid}").get_json()["items"] if i["kind"] == "roll_start"]


def test_on_unless_someone_turns_it_off(jm):
    conn = jm.app.get_db()
    conn.execute("DELETE FROM app_settings WHERE key='roll_start_checks'"); conn.commit(); conn.close()
    c = jm.app.app.test_client()
    assert jm.app.get_settings()["roll_start_checks"] is True
    jid = _job(jm)
    assert _start(c, jid).status_code == 409
    assert c.post("/api/settings", json={"roll_start_checks": False}).get_json()["settings"]["roll_start_checks"] is False
    assert _start(c, jid).status_code == 200 and "checked" not in _history(c, jid)[0]


@pytest.mark.parametrize("how", ["printer", "status"])
def test_a_start_asks_for_the_ribbon_and_the_first_tag(jm, cl, how):
    jid = _job(jm)
    r = _start(cl, jid, how=how)
    asked = r.get_json()["start_checks"]
    assert r.status_code == 409 and [s["key"] for s in asked["steps"]] == ["ribbon", "tag"] and asked["steps"][0]["value"] == RIBBON
    assert _rolls(cl, jid)[0]["status"] == "pending" and cl.get(f"/api/jobs/{jid}").get_json()["job"]["status"] == "Pending"
    assert _history(cl, jid) == []
    epc = _rolls(cl, jid)[0]["epc_start"]
    assert _start(cl, jid, checks={"ribbon": RIBBON, "tag": epc}, how=how).status_code == 200
    assert _rolls(cl, jid)[0]["status"] == "running"
    line, = _history(cl, jid)
    assert f"ribbon {RIBBON} loaded, first tag {epc[-5:]} matches, label 1 of 50" in line and line.endswith("(0 of 2)")


@pytest.mark.parametrize("checks", [{}, {"ribbon": RIBBON}, {"tag": "x"}, {"ribbon": True}, {"skip": "  "}, {"skip": 5}, "yes", [1]])
def test_half_an_answer_is_not_enough(jm, cl, checks):
    jid = _job(jm)
    assert _start(cl, jid, checks=checks).status_code == 409 and _rolls(cl, jid)[0]["status"] == "pending"


def test_the_ribbon_must_be_the_one_the_job_has_now(jm, cl):
    jid = _job(jm)
    epc = _rolls(cl, jid)[0]["epc_start"]
    assert cl.patch(f"/api/jobs/{jid}", json={"material": "BOPP"}).status_code == 200
    r = _start(cl, jid, checks={"ribbon": RIBBON, "tag": epc})
    assert r.status_code == 409 and r.get_json()["start_checks"]["steps"][0]["value"] == 'AXR1 2.56"'


def test_which_tags_pass(jm, cl):
    jid, other = _job(jm), _job(jm, 2)
    one, two = _rolls(cl, jid)
    assert _tag(cl, jid, one["epc_start"]) == {"ok": True, "message": f"{one['epc_start'][-5:]} matches, label 1 of 50"}
    assert _tag(cl, jid, one["epc_end"][-5:].lower())["message"].endswith("label 50 of 50")       # typed by hand
    assert _tag(cl, jid, two["epc_start"], 2)["ok"]
    for typed in (two["epc_start"], two["epc_start"][-5:]):
        d = _tag(cl, jid, typed)
        assert not d["ok"] and "on roll 2, not roll 1" in d["message"]
    theirs = _tag(cl, jid, _rolls(cl, other)[0]["epc_start"])
    assert not theirs["ok"] and "different job" in theirs["message"] and "T2" in theirs["message"]
    assert "job ticket" in _tag(cl, jid, "t1")["message"]
    for junk in ("", "   ", "hello", "ZZZZZ", "12", "F" * 24, "0" * 24, "F" * 200, None, 5, ["a"]):
        d = _tag(cl, jid, junk)
        assert not d["ok"] and d["message"], junk
    assert _history(cl, jid) == []                                                                # looking changes nothing


def test_a_wrong_tag_can_not_start_the_roll(jm, cl):
    jid = _job(jm)
    r = _start(cl, jid, checks={"ribbon": RIBBON, "tag": _rolls(cl, jid)[1]["epc_start"]})
    assert r.status_code == 409 and "roll 2" in r.get_json()["error"] and r.get_json()["start_checks"]
    r = _start(cl, jid, checks={"ribbon": RIBBON, "tag": _rolls(cl, jid)[1]["epc_start"], **SKIP})
    assert r.status_code == 409                                                                   # a reason doesn't cover a wrong tag


def test_a_check_can_be_skipped_with_a_reason(jm, cl):
    jid = _job(jm)
    assert _start(cl, jid, checks={"ribbon": RIBBON, **SKIP}).status_code == 200
    assert _start(cl, jid, 2, checks=SKIP).status_code == 200
    second, first = _history(cl, jid)
    assert "first tag not checked (No scanner here)" in first and f"ribbon {RIBBON} loaded" in first
    assert "ribbon and first tag not checked (No scanner here)" in second and "loaded" not in second


def test_only_what_the_job_knows_is_asked(jm, cl):
    steps = lambda jid: [s["key"] for s in _start(cl, jid).get_json()["start_checks"]["steps"]]
    assert steps(_job(jm, 1, material="")) == ["tag"]
    assert steps(_job(jm, 2, job_type="special", upc="")) == ["ribbon"]
    assert _start(cl, _job(jm, 3, job_type="special", upc="", material="")).status_code == 200    # nothing to check
    no_tags = cl.post(f"/api/jobs/{_job(jm, 4, job_type='special', upc='')}/rolls/1/first-tag", json={"tag": "ABCDE"})
    assert no_tags.status_code == 400
    assert cl.post("/api/jobs/999/rolls/1/first-tag", json={}).status_code == 404


@pytest.mark.parametrize("sheet,customer", [("cdo_seq", "CDO"), ("venture_seq", "Venture Research"), ("excelta_seq", "Excelta Corporation")])
def test_customer_sheets_that_count_up(jm, cl, sheet, customer):
    jid = _sheet_job(jm, sheet, customer)
    one, two = _rolls(cl, jid)
    assert _tag(cl, jid, one["epc_start"])["ok"] and _tag(cl, jid, one["epc_end"][-5:])["ok"]
    assert "on roll 2" in _tag(cl, jid, two["epc_start"])["message"]
    assert _start(cl, jid, checks={"tag": one["epc_start"]}).status_code == 200


def test_random_epcs_are_checked_against_the_data_file(jm, cl):
    jid = _sheet_job(jm, "go2_rand", "GO2")
    epc = sorted(jm.app.read_go2_epcs(cl.get(f"/api/jobs/{jid}").get_json()["job"]["folder_path"]))[0]
    assert "in this job's data file" in _tag(cl, jid, epc)["message"]
    assert not _tag(cl, jid, "E2004" + "0" * 19)["ok"]
    assert _start(cl, jid, checks={"tag": epc[-6:]}).status_code == 200


def test_resume_reopen_and_moving_do_not_ask(jm, cl):
    jid = _job(jm)
    assert _start(cl, jid, checks=SKIP).status_code == 200
    for body in ({"status": "paused"}, {"status": "running"}, {"status": "complete"}, {"status": "running"}):
        assert cl.post(f"/api/jobs/{jid}/rolls/1", json={"operator": "Sam", **body}).status_code == 200, body
    assert _start(cl, jid, printer="P2").status_code == 200
    assert cl.post(f"/api/jobs/{jid}/rolls/1/printer", json={"printer": ""}).status_code == 200
    assert cl.post(f"/api/jobs/{jid}/rolls/1", json={"status": "pending"}).status_code == 200
    assert _start(cl, jid).status_code == 409                                                     # reset: it starts over


def test_the_hold_is_asked_before_the_checks(jm, cl):
    jid = _job(jm)
    cl.patch(f"/api/jobs/{jid}", json={"status": "On Hold", "operator": "Dana", "hold": {"reason": "Proof", "waiting_on": "Dana"}})
    assert "hold" in _start(cl, jid).get_json()
    r = _start(cl, jid, hold_ok=True).get_json()
    assert "start_checks" in r and "hold" not in r
    assert _start(cl, jid, hold_ok=True, checks=SKIP).status_code == 200
    assert "started while on hold, ribbon and first tag not checked" in _history(cl, jid)[0]


def test_a_case_label_job_checks_its_filter_value(jm, cl):
    jid = _job(jm, epc_filter=2)
    epc = _rolls(cl, jid)[0]["epc_start"]
    assert epc.startswith("3054") and _tag(cl, jid, epc)["ok"] and _tag(cl, jid, epc[-5:])["ok"]
    wrong = _tag(cl, jid, "3034" + epc[4:])                                                       # the same serial, as an item
    assert not wrong["ok"] and "Wrong EPC filter value" in wrong["message"]


@pytest.mark.parametrize("how", ["printer", "status"])
def test_the_data_file_is_one_of_the_checks(jm, cl, how):
    """A start on a printer that had another data file asks for everything in one list (printer_loads.py)."""
    jid = _job(jm, qty_db=50)
    if how == "status":                                 # this way of starting knows the printer from the roll
        with jm.db.connect() as c:
            c.execute("UPDATE job_rolls SET printer='P1' WHERE job_id=?", (jid,)); c.commit()
    first = _start(cl, jid, 1, SKIP, how)
    if first.status_code == 409:                        # nothing is known about this printer yet
        assert _start(cl, jid, 1, SKIP, how, loaded=first.get_json()["load"]["file"]).status_code == 200
    r = _start(cl, jid, 2, None, how)
    steps = r.get_json()["start_checks"]["steps"]
    assert r.status_code == 409 and [s["key"] for s in steps] == ["ribbon", "file", "tag"] and "load" not in r.get_json()
    assert steps[1]["detail"] == "DB2" and steps[1]["must"] and "ribbon and database and first tag" in r.get_json()["error"]
    file, (one, two) = steps[1]["value"], _rolls(cl, jid)
    wrong = _start(cl, jid, 2, {"ribbon": RIBBON, "tag": one["epc_start"]}, how, loaded=file).get_json()
    assert "on roll 1" in wrong["error"] and [s["key"] for s in wrong["start_checks"]["steps"]] == ["ribbon", "file", "tag"]
    for checks in (SKIP, {"ribbon": RIBBON, "tag": two["epc_start"]}, {"file": file, **SKIP}):    # no reason covers the file
        for loaded in (None, "0:1"):
            r = _start(cl, jid, 2, checks, how, loaded=loaded)
            assert r.status_code == 409 and r.get_json()["load"]["label"] == "DB2"
    assert _rolls(cl, jid)[1]["status"] == "pending"
    assert _start(cl, jid, 2, {"ribbon": RIBBON, "tag": two["epc_start"]}, how, loaded=file).status_code == 200
    assert _rolls(cl, jid)[1]["status"] == "running"
    line = _history(cl, jid)[0]
    assert "DB2 loaded" in line and f"ribbon {RIBBON} loaded, first tag {two['epc_start'][-5:]} matches" in line


def test_the_file_is_left_out_when_the_printer_has_it(jm, cl):
    jid = _job(jm, qty_db=50)
    ask = lambda n, **k: [s["key"] for s in _start(cl, jid, n, **k).get_json()["start_checks"]["steps"]]
    assert ask(2) == ["ribbon", "file", "tag"]
    assert _start(cl, jid, 2, SKIP, loaded="0:2").status_code == 200
    assert cl.post(f"/api/jobs/{jid}/rolls/2", json={"status": "pending"}).status_code == 200
    assert ask(2) == ["ribbon", "tag"] and ask(2, printer="P2") == ["ribbon", "file", "tag"]
    jm.start_checks(False)                                                                        # checks off: only the file is asked
    assert _start(cl, jid, 1).get_json()["load"]["label"] == "DB1"

"""A job's proof: looked up before the job is made, chosen by hand when there is no UPC, remembered, found by job number, printed."""
from test_job_proofs import AGAIN, NEW, add, api, line, ok, row, version  # noqa: F401  (api is a fixture)
from test_proofs import lib  # noqa: F401  (a fixture)


def special(api, n=1, **more):
    r = api.post("/api/jobs", json={"job_type": "special", "customer": "Acme", "title": "Hang tag", "job_ticket": f"S{n}",
                                    "quantity": 100, "lpr": 50, "part_number": "HT-100", "created_by": "Dana", **more})
    assert r.status_code == 201, r.get_json()
    return r.get_json()


def choose(api, jid, pid, code=200):
    r = api.post(f"/api/jobs/{jid}/proof", json={"proof_id": pid})
    assert r.status_code == code, r.get_json()
    return r.get_json()


def look(api, **q):
    return api.get("/api/proofs/for-job", query_string=q).get_json()


def pane(api, jid):
    return api.get(f"/api/jobs/{jid}").get_json()["proof"]


def proofs_in(jm, jid):
    import os
    folder = os.path.join(row(jm, jid)["folder_path"], "Proof")
    return sorted(f for f in os.listdir(folder) if f.endswith(".pdf")) if os.path.isdir(folder) else []


def test_new_job_shows_each_proof_state_before_the_job_is_made(jm, lib, api):  # noqa: F811
    upc = jm.upc(1)
    assert look(api, upc=upc, customer="Acme")["status"] == "missing"
    p = add(api, upc, approve=False)
    s = look(api, upc=upc, customer="Acme")
    assert (s["status"], s["proof_id"], s["suggested"]) == ("unapproved", p["proof_id"], False)
    ok(api, p["version_id"])
    s = look(api, upc=upc, customer="Acme")
    assert (s["status"], s["pf_number"], s["date"]) == ("found", p["pf_number"], "2026-12-01")
    version(api, p["proof_id"])
    assert look(api, upc=upc, customer="Acme")["status"] == "revising"
    assert look(api, upc="123", customer="Acme")["status"] is None          # still being typed


def test_a_job_with_no_upc_gets_the_chosen_proof_and_the_next_one_is_offered_it(jm, lib, api):  # noqa: F811
    p = add(api, "TAG-7")
    first = special(api, 1)["job"]["id"]
    assert not line(api, first)["done"] and pane(api, first)["status"] is None
    assert choose(api, first, p["proof_id"])["copied"] is True
    assert row(jm, first)["proof_status"] == "found" and len(proofs_in(jm, first)) == 1 and line(api, first)["done"]
    s = look(api, customer="ACME", part="ht-100")
    assert (s["proof_id"], s["suggested"], s["status"]) == (p["proof_id"], True, "found")
    second = special(api, 2, proof_id=s["proof_id"])["job"]["id"]
    assert row(jm, second)["proof_id"] == p["proof_id"] and proofs_in(jm, second)
    third = special(api, 3, proof_id=None)["job"]["id"]                      # the person said not to use it
    assert row(jm, third)["proof_id"] is None and proofs_in(jm, third) == []
    fourth = special(api, 4)["job"]["id"]                                    # batch add has no picker: it takes the remembered one
    assert row(jm, fourth)["proof_id"] == p["proof_id"]
    assert look(api, customer="Someone Else", part="HT-100")["proof_id"] is None


def test_only_one_sure_match_is_offered_for_an_item_code(jm, lib, api):  # noqa: F811
    p = add(api, "HT-100")
    assert look(api, customer="Acme", part="HT-100")["proof_id"] == p["proof_id"]
    assert look(api, customer="Other", part="HT-100")["proof_id"] is None


def test_a_chosen_proof_wins_over_the_upc_and_can_be_taken_off(jm, lib, api):  # noqa: F811
    mine, other = add(api, jm.upc(1)), add(api, "SHARED-1", body=AGAIN)
    r = api.post("/api/jobs", json={"customer": "Acme", "title": "x", "job_ticket": "T1", "upc": jm.upc(1), "quantity": 100, "lpr": 50,
                                    "created_by": "Dana", "serial_mode": "auto", "proof_id": other["proof_id"]})
    assert r.status_code == 201, r.get_json()
    jid = r.get_json()["job"]["id"]
    assert pane(api, jid)["pf_number"] == other["pf_number"] and pane(api, jid)["chosen"]
    choose(api, jid, None)
    s = pane(api, jid)
    assert s["pf_number"] == mine["pf_number"] and not s["chosen"] and row(jm, jid)["proof_status"] == "missing"
    assert api.post(f"/api/jobs/{jid}/proof", json={}).status_code == 200
    assert row(jm, jid)["proof_status"] == "found"


def test_a_chosen_proof_that_is_not_approved_yet_keeps_the_check_open(jm, lib, api):  # noqa: F811
    p = add(api, "TAG-8", approve=False)
    jid = special(api)["job"]["id"]
    out = choose(api, jid, p["proof_id"])
    assert out["copied"] is False and "not approved yet" in out["warnings"][0]
    assert row(jm, jid)["proof_status"] == "unapproved" and not line(api, jid)["done"]
    ok(api, p["version_id"])
    assert api.post(f"/api/jobs/{jid}/proof", json={}).get_json()["copied"] and line(api, jid)["done"]


def test_bad_choices_are_refused(jm, lib, api):  # noqa: F811
    jid = special(api)["job"]["id"]
    assert "no longer exists" in choose(api, jid, 999, 404)["error"]
    assert choose(api, jid, "4", 400) and choose(api, jid, True, 400)
    assert "Choose its proof" in api.post(f"/api/jobs/{jid}/proof", json={}).get_json()["error"]
    for bad in (999, "4", True):
        r = api.post("/api/jobs", json={"job_type": "special", "customer": "Acme", "title": "x", "quantity": 1, "created_by": "D", "proof_id": bad})
        assert r.status_code == 400, bad


def test_a_proof_built_from_a_job_belongs_to_it(jm, lib, api):  # noqa: F811
    jid = special(api)["job"]["id"]
    assert pane(api, jid)["prefill"]["customer"] == "Acme"
    spec = {"size": "L", "fields": {"customer": "Acme", "item": "TAG-9", "desc": "Hang tag"}, "checks": {}, "w": 4, "h": 2}
    r = api.post("/api/proofs/drafts", json={"proof_id": None, "spec": spec, "base": None, "job_id": jid})
    assert r.status_code in (200, 201), r.get_json()
    s = pane(api, jid)
    assert (s["proof_id"], s["status"], s["chosen"]) == (r.get_json()["proof_id"], "draft", True)


def test_proofs_are_found_by_job_and_ticket_number(jm, lib, api):  # noqa: F811
    p, other = add(api, "TAG-7"), add(api, jm.upc(5))
    made = special(api, 41, proof_id=p["proof_id"])["job"]
    find = lambda q: [x["id"] for x in api.get("/api/proofs", query_string={"q": q}).get_json()["proofs"]]
    assert find("S41") == [p["proof_id"]] and find(made["job_number"]) == [p["proof_id"]]
    assert other["proof_id"] not in find("S41") and find("S4") == []            # whole numbers only


def test_the_picker_puts_the_customer_first(jm, lib, api):  # noqa: F811
    add(api, "A-1", customer="Aaa"); mine = add(api, "Z-1", customer="Zed")
    assert api.get("/api/proofs?first=zed").get_json()["proofs"][0]["id"] == mine["proof_id"]


def test_print_proof_prints_the_newest_pdf_in_the_job(jm, lib, api):  # noqa: F811
    p = add(api, "TAG-7")
    jid = special(api)["job"]["id"]
    r = api.post(f"/api/jobs/{jid}/print-proof")
    assert r.status_code == 404 and pane(api, jid)["file"] is None and lib.printed == []
    choose(api, jid, p["proof_id"])
    assert lib.printed == []                                                   # choosing never prints
    assert api.post(f"/api/jobs/{jid}/print-proof").status_code == 200
    assert len(lib.printed) == 1 and lib.printed[0].endswith(pane(api, jid)["file"])


def state(api, jid):
    return (api.get(f"/api/jobs/{jid}").get_json()["job"]["proof"] or {}).get("state")


def test_a_chosen_proof_is_recorded_and_checked_like_any_other(jm, lib, api):  # noqa: F811
    p = add(api, "TAG-7")
    jid = special(api)["job"]["id"]
    choose(api, jid, p["proof_id"])
    assert row(jm, jid)["proof_pf"] == p["pf_number"] and state(api, jid) == "current"
    v2 = version(api, p["proof_id"]); ok(api, v2["version_id"])
    assert state(api, jid) == "outdated"
    assert api.post(f"/api/jobs/{jid}/proof", json={}).status_code == 200
    assert row(jm, jid)["proof_pf"] == v2["pf_number"] and state(api, jid) == "current"


def test_changing_the_choice_forgets_the_old_version(jm, lib, api):  # noqa: F811
    p, waiting = add(api, "TAG-7"), add(api, "TAG-8", body=AGAIN, approve=False)
    jid = special(api, proof_id=p["proof_id"])["job"]["id"]
    assert row(jm, jid)["proof_pf"] == p["pf_number"]
    assert choose(api, jid, waiting["proof_id"])["copied"] is False
    assert row(jm, jid)["proof_pf"] is None and state(api, jid) is None and not line(api, jid)["done"]


def test_a_proof_replaced_by_another_items_says_so(jm, lib, api):  # noqa: F811
    old, new = add(api, "TAG-7"), add(api, "TAG-8", body=AGAIN)
    jid = special(api, proof_id=old["proof_id"])["job"]["id"]
    with jm.db.connect() as c:
        jm.app.PLIB.set_replaces(c, new["proof_id"], old["proof_id"], "Dana", jm.app.datetime.now()); c.commit()
    seen = api.get(f"/api/jobs/{jid}").get_json()["job"]["proof"]
    assert seen["stale"] and "another proof has replaced it" in seen["text"]


def test_a_job_number_finds_only_that_customers_proof(jm, lib, api):  # noqa: F811
    upc = jm.upc(1)
    mine, theirs = add(api, upc, customer="Acme"), add(api, upc, customer="Zed Co")
    r = api.post("/api/jobs", json={"customer": " acme ", "title": "x", "job_ticket": "T77", "upc": upc, "quantity": 10, "lpr": 10,
                                    "created_by": "Dana", "serial_mode": "auto"})
    assert r.status_code == 201, r.get_json()
    find = lambda q: [x["id"] for x in api.get("/api/proofs", query_string={"q": q}).get_json()["proofs"]]
    assert find("T77") == find(r.get_json()["job"]["job_number"]) == [mine["proof_id"]] != [theirs["proof_id"]]


def test_changing_the_proof_moves_the_old_pdf_out_of_the_way(jm, lib, api, monkeypatch):  # noqa: F811
    import os
    first, second, waiting = add(api, jm.upc(1)), add(api, "SHARED-1", body=AGAIN), add(api, "SHARED-2", approve=False, body=NEW)
    r = api.post("/api/jobs", json={"customer": "Acme", "title": "x", "job_ticket": "T1", "upc": jm.upc(1), "quantity": 100, "lpr": 50,
                                    "created_by": "Dana", "serial_mode": "auto"}).get_json()
    jid, folder = r["job"]["id"], os.path.join(r["folder_path"], "Proof")
    with open(os.path.join(folder, "customer art.pdf"), "wb") as f:
        f.write(b"%PDF-")
    old, = [n for n in proofs_in(jm, jid) if first["pf_number"] in n]
    assert choose(api, jid, second["proof_id"])["warnings"] == []
    new, = [n for n in proofs_in(jm, jid) if second["pf_number"] in n]
    assert proofs_in(jm, jid) == sorted(["customer art.pdf", new]) and os.listdir(os.path.join(folder, "Replaced")) == [old]
    assert row(jm, jid)["proof_pf"] == second["pf_number"]
    choose(api, jid, second["proof_id"])                                     # the same one again stays where it is
    assert new in proofs_in(jm, jid)
    choose(api, jid, first["proof_id"]); choose(api, jid, second["proof_id"])          # back and forth: every copy is kept
    assert len(os.listdir(os.path.join(folder, "Replaced"))) == 3
    assert choose(api, jid, waiting["proof_id"])["copied"] is False          # not approved yet: the old one must not be printed
    assert proofs_in(jm, jid) == ["customer art.pdf"]
    choose(api, jid, first["proof_id"])
    monkeypatch.setattr(jm.app.PJOBS.os, "rename", lambda *a: (_ for _ in ()).throw(PermissionError("open")))
    assert any("older proof is still" in w for w in choose(api, jid, second["proof_id"])["warnings"])
    assert old in proofs_in(jm, jid)

"""One name per customer: nothing is joined unless a person chose it, old records keep their name, and undo puts it all back."""
import os

import pytest

from test_customer_page import job, page, proof, sql, template


@pytest.fixture
def cl(jm):
    return jm.app.app.test_client()


def join(cl, name, goes_by, code=201, **more):
    r = cl.post("/api/customer-names", json={"name": name, "goes_by": goes_by, "operator": "Sam", **more})
    assert r.status_code == code, r.get_json()
    return r.get_json()


def listed(cl):
    return cl.get("/api/customer-names").get_json()


def pairs(cl):
    return {frozenset(n["name"] for n in s["names"]) for s in listed(cl)["suggestions"]}


def undo_last(cl):
    r = cl.post(f"/api/customer-names/{listed(cl)['chosen'][0]['id']}/undo", json={"operator": "Sam"})
    assert r.status_code == 200, r.get_json()


def found(cl, q, view="active"):
    return {j["customer"] for j in cl.get("/api/jobs", query_string={"q": q, "view": view}).get_json()["jobs"]}


def test_names_that_look_alike_are_only_suggested(jm, cl):
    for n, who in enumerate(["Northwind Retail", "Northwnd Retail", "Fabrikam", "Fabrikam Goods Inc", "ACME, Inc.", "Acme", "Plant 1 Labels", "Plant 2 Labels", "Zeta"], 1):
        job(jm, n, who)
    got = pairs(cl)
    assert {frozenset(p) for p in (("Northwind Retail", "Northwnd Retail"), ("Fabrikam", "Fabrikam Goods Inc"), ("ACME, Inc.", "Acme"))} <= got
    assert not [p for p in got if p & {"Plant 1 Labels", "Zeta"}]
    assert "Northwnd Retail" in cl.get("/api/meta").get_json()["customers"] and found(cl, "Northwind") == {"Northwind Retail"}


def test_new_jobs_lists_and_search_use_the_chosen_name(jm, cl):
    old = job(jm, 1, "Northwnd Retail"); job(jm, 2, "Northwind Retail"); gone = job(jm, 3, "Northwnd Retail", archived_at="2026-11-02 10:00:00")
    folder = cl.get(f"/api/jobs/{old}").get_json()["job"]["folder_path"]
    join(cl, "northwnd  retail", "Northwind Retail")
    meta = cl.get("/api/meta").get_json()
    assert "Northwnd Retail" not in meta["customers"] and "Northwind Retail" in meta["customers"]
    assert meta["joined_names"] == {"northwnd retail": "Northwind Retail"} == cl.get("/api/stamp").get_json()["joined_names"]
    r = cl.post("/api/jobs", json={"customer": "NORTHWND Retail", "title": "Tag", "job_type": "special"}).get_json()
    assert r["job"]["customer"] == "Northwind Retail" and "Northwind Retail" in r["job"]["folder_path"]
    both = {"Northwnd Retail", "Northwind Retail"}
    assert found(cl, "Northwind") == found(cl, "northwnd retail") == both
    a = cl.get("/api/archive", query_string={"customer": "Northwind Retail", "meta": 1}).get_json()
    assert [j["id"] for j in a["jobs"]] == [gone] and a["customers"] == ["Northwind Retail"]
    assert "Northwnd" in cl.get("/api/archive/export.csv?q=Northwind").get_data(as_text=True)
    now = cl.get(f"/api/jobs/{old}").get_json()["job"]                       # old jobs as they were typed
    assert now["customer"] == "Northwnd Retail" and now["folder_path"] == folder and os.path.isdir(folder)
    for name in both:
        d = page(jm, name)
        assert d["name"] == "Northwind Retail" and d["also"] == ["Northwnd Retail"] and len(d["open"]) == 3 and d["past_total"] == 1


def test_undo_puts_everything_back(jm, cl):
    job(jm, 1, "Northwnd Retail"); job(jm, 2, "Northwind Retail")
    before = pairs(cl)
    join(cl, "Northwnd Retail", "Northwind Retail")
    assert not pairs(cl) & before
    undo_last(cl)
    assert pairs(cl) == before and listed(cl)["chosen"] == []
    assert found(cl, "Northwind") == {"Northwind Retail"} and len(page(jm, "Northwnd Retail")["open"]) == 1
    assert jm.app.NAMES.current("Northwnd Retail") == "Northwnd Retail" and "Northwnd Retail" in cl.get("/api/meta").get_json()["customers"]
    assert cl.post("/api/customer-names/1/undo", json={"operator": "Sam"}).status_code == 409
    assert cl.post("/api/customer-names/99/undo", json={"operator": "Sam"}).status_code == 404
    assert len(sql_rows(jm, "SELECT 1 FROM activity WHERE kind='customer' AND actor='Sam'")) == 2


def sql_rows(jm, query):
    with jm.app.DB.connect() as conn:
        return conn.execute(query).fetchall()


def test_joins_are_there_after_a_restart(jm, cl):
    job(jm, 1, "Northwnd")
    join(cl, "Northwnd", "Northwind")
    jm.app.NAMES._NOW = jm.app.NAMES._Joins()
    jm.app.init_db()
    assert jm.app.NAMES.current("Northwnd") == "Northwind"


def test_a_chain_of_joins_and_undoing_the_middle(jm, cl):
    for n, who in enumerate("ABC", 1):
        job(jm, n, f"Name {who}")
    join(cl, "Name A", "Name B"); join(cl, "Name B", "Name C")
    N = jm.app.NAMES
    assert N.current("name a") == "Name C" and set(N.spellings("Name B")) == {"Name A", "Name B", "Name C"} and N.same("Name A", "Name C")
    undo_last(cl)
    assert N.current("Name A") == "Name B" and not N.same("Name A", "Name C")


def test_joins_that_are_refused(jm, cl):
    for n, who in enumerate(("Aaa", "Bbb", "Ccc"), 1):
        job(jm, n, who)
    join(cl, "Aaa", "Aaa", 400); join(cl, "", "Aaa", 400); join(cl, "Nobody here", "Aaa", 400); join(cl, "Aaa", "x" * 121, 400)
    join(cl, "Aaa", "Bbb", 400, operator="")
    join(cl, "Aaa", "Bbb")
    join(cl, "Aaa", "Ccc", 409); join(cl, "Bbb", "Aaa", 409); join(cl, "Ccc", "Aaa", 409)       # already joined, a circle, an old name
    assert len(listed(cl)["chosen"]) == 1


def test_different_customers_are_not_suggested_again(jm, cl):
    job(jm, 1, "Bayer"); job(jm, 2, "Bayer Monsanto")
    pair = frozenset(("Bayer", "Bayer Monsanto"))
    assert pair in pairs(cl)
    join(cl, "Bayer Monsanto", "Bayer", different=True); join(cl, "Bayer", "Bayer Monsanto", different=True)
    assert pair not in pairs(cl) and len(listed(cl)["chosen"]) == 1 and not jm.app.NAMES.same(*pair)
    undo_last(cl)
    assert pair in pairs(cl)


def test_the_same_name_with_other_capitals(jm, cl):
    job(jm, 1, "ACME Apparel"); job(jm, 2, "Acme Apparel")
    assert frozenset(("ACME Apparel", "Acme Apparel")) in pairs(cl)
    join(cl, "ACME Apparel", "Acme Apparel")
    N = jm.app.NAMES
    assert N.current("acme APPAREL") == N.current("Acme Apparel") == "Acme Apparel" and frozenset(("ACME Apparel", "Acme Apparel")) not in pairs(cl)
    join(cl, "Acme Apparel", "ACME Apparel")                                 # changed their mind
    assert N.current("Acme Apparel") == "ACME Apparel" and len(listed(cl)["chosen"]) == 1
    join(cl, "Acme Apparel", "Acme")
    assert N.current("ACME Apparel") == "Acme"


def test_a_customer_with_a_data_sheet_keeps_its_name(jm, cl):
    job(jm, 1, "CDO Technologies"); job(jm, 2, "CDO"); job(jm, 3, "GO2")
    join(cl, "CDO", "CDO Technologies", 409); join(cl, "CDO", "GO2", 409)
    s = next(s for s in listed(cl)["suggestions"] if {n["name"] for n in s["names"]} == {"CDO", "CDO Technologies"})
    assert {n["name"]: n["can_keep"] for n in s["names"]} == {"CDO": True, "CDO Technologies": False}
    before = jm.SHEETS.next_start("cdo_seq")
    join(cl, "CDO Technologies", "CDO")
    assert jm.SHEETS.next_start("cdo_seq") == before                         # joining takes no number
    r = cl.post("/api/custom-sheets", json={"customer": "CDO Technologies", "first_serial": 1, "operator": "Sam", "columns": []})
    assert r.status_code == 400 and "joined to CDO" in r.get_json()["error"]
    r = cl.post("/api/jobs/batch", json={"jobs": [{"customer": "cdo technologies", "title": "Tag", "quantity": 100, "lpr": 100}]}).get_json()
    j = cl.get(f"/api/jobs/{r['results'][0]['job_id']}").get_json()["job"]
    assert j["customer"] == "CDO" and j["data_sheet"] == "cdo_seq"


def test_editing_a_job_only_changes_a_name_that_was_retyped(jm, cl):
    a, b = job(jm, 1, "Northwnd"), job(jm, 2, "Other")
    join(cl, "Northwnd", "Northwind")
    assert cl.patch(f"/api/jobs/{a}", json={"customer": "Northwnd", "notes": "x"}).get_json()["job"]["customer"] == "Northwnd"
    assert cl.patch(f"/api/jobs/{b}", json={"customer": "northwnd", "notes": "x"}).get_json()["job"]["customer"] == "Northwind"


def test_proofs_filed_under_either_name_are_theirs(jm, cl):
    theirs, other = proof(jm, 1, "Northwnd", jm.upc(1)), proof(jm, 2, "Someone Else", jm.upc(1))
    lib = jm.app.PLIB
    ask = lambda: cl.get("/api/proofs/for-job", query_string={"upc": jm.upc(1), "customer": "Northwind"}).get_json()["proof_id"]
    assert ask() == other                                                    # the newest of anyone's
    job(jm, 1, "Northwind"); join(cl, "Northwnd", "Northwind")
    assert ask() == theirs and lib.customers_fit("Northwnd", "Northwind, Inc.")
    got = lambda **q: [p["id"] for p in cl.get("/api/proofs", query_string=q).get_json()["proofs"]]
    assert got(customer="Northwind") == got(q="Northwind") == [theirs]
    assert cl.get("/api/proofs").get_json()["customers"] == ["Northwind", "Someone Else"]
    with jm.app.DB.connect() as conn:
        assert lib.proof_of(conn, "Northwind", jm.upc(1)) == theirs             # a new version, not a second proof


def test_templates_named_after_the_old_name_are_still_found(jm, cl):
    t = template(jm, "Northwnd_NoUPC_2x1"); job(jm, 1, "Northwnd")
    m = lambda: [c["id"] for c in cl.get("/api/templates/match", query_string={"customer": "Bluebird"}).get_json()["candidates"]]
    assert m() == []
    join(cl, "Northwnd", "Bluebird")
    assert m() == [t] and [x["id"] for x in page(jm, "Bluebird")["templates"]] == [t]
    assert [c["name"] for c in cl.get("/api/templates/customers").get_json()["customers"]] == ["Bluebird"]
    rows = cl.get("/api/templates", query_string={"customer": "Bluebird", "per": 10}).get_json()["templates"]
    assert [(r["name"], r["customer"]) for r in rows] == [("Northwnd_NoUPC_2x1", "Bluebird")]


def test_joined_names_are_one_customer_for_a_po_and_for_the_same_order(jm, cl):
    order = {"customer": "Northwnd", "title": "Hang tag", "job_ticket": "1", "po_number": "88213", "upc": jm.upc(1), "quantity": 100, "lpr": 50}
    old = jm.app.create_job(order)[0]["job"]["id"]
    new = {**order, "customer": "Northwind", "job_ticket": "2"}
    other = jm.app.create_job({**new, "upc": jm.upc(2)})[0]["job"]["id"]
    assert cl.get(f"/api/jobs/{old}").get_json()["job"]["po_jobs"] is None
    join(cl, "Northwnd", "Northwind")
    res, code = jm.app.create_job({**new, "job_ticket": "3"})
    assert code == 409 and [j["id"] for j in res["same_order"]] == [old]
    assert {j["id"] for j in cl.get(f"/api/jobs/{other}").get_json()["job"]["po_jobs"]["jobs"]} == {old, other}

"""Where is my order? (orders.py): what other teams can find, what it says, and what it never shows."""
import re

import pytest

SECRET = "zzteamonly"


@pytest.fixture
def cl(jm):
    return jm.app.app.test_client()


def _sql(jm, q, args=()):
    c = jm.app.get_db(); c.execute(q, args); c.commit(); c.close()


def _job(jm, n=1, **cols):
    jid = jm.job(n)["job"]["id"]                       # 102 labels, 50 per roll: 3 rolls
    for k, v in {"proof_status": "found", **cols}.items():
        _sql(jm, f"UPDATE jobs SET {k}=? WHERE id=?", (v, jid))
    return jid


def _find(cl, q):
    r = cl.get("/api/orders", query_string={"q": q})
    assert r.status_code == 200
    return r.get_json()


def _one(cl, q="T1"):
    r = _find(cl, q)
    assert r["total"] == 1, r
    return r["orders"][0]


def _rolls(jm, jid, *states):
    for n, s in enumerate(states, 1):
        _sql(jm, "UPDATE job_rolls SET status=? WHERE job_id=? AND roll_number=?", (s, jid, n))


def _hold(cl, jid, **more):
    r = cl.patch(f"/api/jobs/{jid}", json={"status": "On Hold", "operator": SECRET, "hold": {
        "reason": "Missing info", "waiting_on": SECRET, "note": SECRET, **more}})
    assert r.status_code == 200, r.get_json()


# ---------------------------------------------------------------- finding
@pytest.mark.parametrize("q", ["88120", "PO 88120", "po#88120", "P.O. No. 88120", "T1", "ticket t1", "JOB-0001", "acme", "acme 88120", "812"])
def test_found_by_po_ticket_or_customer(jm, cl, q):
    _job(jm, po_number="PO 88120")
    assert _one(cl, q)["ticket"] == "T1"


@pytest.mark.parametrize("q", ["", " ", "a", "#", "%%", "__", "acme 99999", "Item 1", SECRET])
def test_not_found(jm, cl, q):
    _job(jm, po_number="88120", notes=SECRET)
    assert _find(cl, q) == {"orders": [], "total": 0}


def test_a_customer_whose_name_starts_with_po(jm, cl):
    _job(jm, customer="Polo Retail")
    assert _one(cl, "polo")["customer"] == "Polo Retail"


def test_exact_number_first_then_open_by_due_date_then_finished(jm, cl):
    _job(jm, 1, po_number="7788", status="Complete")
    _job(jm, 2, po_number="77881", due_date="12/20/30")
    _job(jm, 3, po_number="77882", due_date="2030-12-01")
    _job(jm, 4, po_number="77883", status="Complete")
    assert [o["ticket"] for o in _find(cl, "7788")["orders"]] == ["T1", "T3", "T2", "T4"]


def test_long_lists_are_cut_and_counted(jm, cl, monkeypatch):
    for n in range(1, 4):
        _job(jm, n)
    monkeypatch.setattr(jm.app.ORDERS, "LIMIT", 2)
    r = _find(cl, "Acme")
    assert r["total"] == 3 and len(r["orders"]) == 2


# ---------------------------------------------------------------- where it is
@pytest.mark.parametrize("status, rolls, kind, where", [
    ("Pending", (), "waiting", "Not started yet"),
    ("In Progress", (), "running", "Started, no rolls done yet"),
    ("In Progress", ("complete", "running"), "running", "Printing now, 1 of 3 rolls done"),
    ("In Progress", ("complete", "verified"), "running", "Started, 2 of 3 rolls done"),
    ("In Progress", ("paused",), "running", "Started, 0 of 3 rolls done"),
    ("In Progress", ("complete",) * 3, "running", "All 3 rolls done, not closed yet"),
    ("Complete", ("complete",) * 3, "done", "Finished"),
    ("Cancelled", ("complete",), "cancelled", "Cancelled")])
def test_where(jm, cl, status, rolls, kind, where):
    jid = _job(jm, status=status)
    _rolls(jm, jid, *rolls)
    o = _one(cl)
    assert (o["kind"], o["where"]) == (kind, where)
    assert (o["rolls_done"] is not None) == (kind == "running" and bool(rolls))


def test_finished_and_archived_orders_are_still_found(jm, cl):
    _job(jm, status="Complete", completed_at="2026-12-20 10:00:00", archived_at="2026-12-21 10:00:00")
    o = _one(cl)
    assert (o["where"], o["finished"], o["proof"]) == ("Finished", "2026-12-20", None)


def test_archived_before_it_was_finished(jm, cl):
    _job(jm, status="Pending", archived_at="2026-12-21 10:00:00")
    assert _one(cl)["where"] == "Not being worked on"


@pytest.mark.parametrize("due, late", [("01/05/20", True), ("2099-01-05", False), (None, False), ("soon", False)])
def test_due_date(jm, cl, due, late):
    _job(jm, due_date=due)
    assert _one(cl)["late"] is late


def test_a_finished_order_is_never_late(jm, cl):
    _job(jm, due_date="01/05/20", status="Complete")
    assert _one(cl)["late"] is False


# ---------------------------------------------------------------- proofs
def _library(jm, upc, state, approved_on=None, pf="PF-1"):
    _sql(jm, """INSERT INTO proofs (id, customer, kind, item, created_at, updated_at) VALUES (1,'Acme','upc',?,'2026-12-01','2026-12-01')""", (upc,))
    _sql(jm, """INSERT INTO proof_versions (proof_id, n, pf_number, state, source, approved_on, approved_by, created_at)
                VALUES (1,1,?,?,'built',?,?,'2026-12-01')""", (pf, state, approved_on, SECRET))


def test_no_proof_yet(jm, cl):
    _job(jm, proof_status="missing")
    o = _one(cl)
    assert (o["where"], o["proof"]) == ("Waiting for a proof", None)


def test_proof_waiting_for_approval(jm, cl):
    _job(jm, proof_status="unapproved")
    _library(jm, jm.upc(1), "awaiting")
    assert _one(cl)["where"] == "Waiting for proof approval"


def test_proof_approved_since_the_job_was_made(jm, cl):
    _job(jm, proof_status="missing")
    _library(jm, jm.upc(1), "approved", "2026-12-22")
    o = _one(cl)
    assert (o["where"], o["proof"], o["proof_date"]) == ("Not started yet", "Proof approved", "2026-12-22")


def test_approval_that_was_undone(jm, cl):
    _job(jm, proof_pf="PF-1", proof_at="2026-12-22 10:00:00")
    _library(jm, jm.upc(1), "awaiting")
    assert _one(cl)["where"] == "Waiting for proof approval"


def test_the_jobs_own_proof_and_its_date(jm, cl):
    _job(jm, proof_pf="PF-1", proof_at="2026-12-22 10:00:00")
    _library(jm, jm.upc(1), "approved", "2026-12-22")
    o = _one(cl)
    assert (o["where"], o["proof"], o["proof_date"]) == ("Not started yet", "Proof approved", "2026-12-22")


def test_no_proof_needed(jm, cl):
    jid = _job(jm, proof_status="missing")
    _sql(jm, "INSERT INTO job_ready (job_id, line, answer, done_by, done_at) VALUES (?,'proof','No proof needed','Sam','2026-12-22')", (jid,))
    o = _one(cl)
    assert (o["where"], o["proof"]) == ("Not started yet", None)


def test_rolls_running_wins_over_a_missing_proof(jm, cl):
    _rolls(jm, _job(jm, status="In Progress", proof_status="missing"), "running")
    o = _one(cl)
    assert (o["where"], o["proof"]) == ("Printing now, 0 of 3 rolls done", "Waiting for a proof")


# ---------------------------------------------------------------- what other teams must not see
def test_hold_shows_its_reason_and_nothing_written_for_the_team(jm, cl):
    jid = _job(jm, notes=SECRET, created_by=SECRET, part_number=SECRET, ribbon=SECRET, folder_path="Z:\\" + SECRET)
    cl.post(f"/api/jobs/{jid}/notes", json={"body": SECRET, "author": SECRET, "important": True})
    _sql(jm, "UPDATE job_rolls SET notes=?, started_by=?, printer=? WHERE job_id=?", (SECRET, SECRET, SECRET, jid))
    _hold(cl, jid)
    o = _one(cl)
    assert o["where"] == "On hold" and o["hold"]["reason"] == "Missing info" and re.fullmatch(r"\d{4}-\d\d-\d\d", o["hold"]["since"])
    assert SECRET not in cl.get("/api/orders?q=T1").get_data(as_text=True)


def test_a_hold_with_no_reason(jm, cl):
    _job(jm, status="On Hold")
    assert _one(cl)["hold"]["reason"] is None


def test_a_reason_that_is_not_on_the_list_is_not_shown(jm, cl):
    _hold(cl, _job(jm))
    _sql(jm, "UPDATE job_holds SET reason=?", (SECRET,))
    assert _one(cl)["hold"]["reason"] is None


def test_only_these_fields_are_sent(jm, cl):
    """A new one is a decision about what other teams see. Add it here on purpose."""
    _job(jm)
    assert set(_one(cl)) == {"po", "ticket", "customer", "item", "upc", "label_size", "quantity", "due", "late", "kind", "where",
                             "hold", "proof", "proof_date", "rolls_done", "rolls", "finished"}


def test_looking_changes_nothing(jm, cl):
    _hold(cl, _job(jm, proof_status="missing"))
    def dump():
        c = jm.app.get_db()
        try:
            return list(c.iterdump())
        finally:
            c.close()
    before = dump()
    assert cl.get("/orders").status_code == 200
    _find(cl, "acme")
    assert dump() == before


@pytest.mark.parametrize("method", ["post", "put", "patch", "delete"])
@pytest.mark.parametrize("url", ["/orders", "/api/orders"])
def test_there_is_nothing_to_send_to(cl, url, method):
    assert getattr(cl, method)(url, json={}).status_code == 405


def test_the_page_has_no_buttons_or_links_and_only_reads(cl):
    html = cl.get("/orders").get_data(as_text=True)
    assert not re.search(r"<(button|a|form)\b", html)
    assert re.findall(r"fetch\(([^+)]*)", html) == ["'/api/orders?q=' "]
    assert "method:" not in html


def test_the_page_is_easy_to_read_in_light_and_dark(cl):
    from test_theme_contrast import AA, contrast
    light, dark = re.findall(r":root\{(.*?)\}", cl.get("/orders").get_data(as_text=True), re.S)
    for block in (light, dark):
        t = dict(re.findall(r"--([\w-]+):(#\w+)", block))
        pairs = [("ink", "canvas"), ("ink", "surface"), ("ink", "track"), ("ink", "field"), ("muted", "canvas"), ("muted", "surface"), ("muted", "field"),
                 ("red", "canvas"), ("red", "surface")] + [(c, c + "-soft") for c in ("blue", "green", "amber", "violet")]
        assert [p for p in pairs if contrast(t[p[0]], t[p[1]]) < AA] == []


def test_joined_customer_names_find_each_other(jm, cl):
    _job(jm, 1, customer="Northwnd"); _job(jm, 2, customer="Northwind Retail")
    assert _find(cl, "retail")["total"] == 1
    r = cl.post("/api/customer-names", json={"name": "Northwnd", "goes_by": "Northwind Retail", "operator": "Dana"})
    assert r.status_code == 201, r.get_json()
    for q in ("retail", "northwnd"):
        got = _find(cl, q)
        assert got["total"] == 2 and {o["customer"] for o in got["orders"]} == {"Northwind Retail"}


def test_an_item_list_follows_a_joined_customer(jm, cl):
    _job(jm, 1, customer="Northwnd"); _job(jm, 2, customer="Northwind Retail")
    upc = jm.upc(1)
    r = cl.post("/api/customer-items/import", json={"customer": "Northwnd", "rows": [{"upc": upc}], "columns": {"upc": "UPC"}, "operator": "Dana"})
    assert r.status_code in (200, 201), r.get_json()
    listed = lambda: cl.get("/api/customer-items", query_string={"customer": "Northwind Retail"}).get_json()["list"]
    assert listed() is None
    cl.post("/api/customer-names", json={"name": "Northwnd", "goes_by": "Northwind Retail", "operator": "Dana"})
    assert [i["upc"] for i in listed()["items"]] == [upc]

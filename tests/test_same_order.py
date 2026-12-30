"""The same customer, PO and item under another ticket: asked about before anything is taken, never refused."""
import os
import threading

import pytest


@pytest.fixture
def order(jm):
    def go(**more):
        return jm.app.create_job({"customer": "Northwind", "title": "Hang tag", "job_ticket": "40133", "po_number": "88213",
                                  "upc": jm.upc(1), "quantity": 100, "lpr": 50, **more})
    return go


@pytest.fixture
def item(order):
    return lambda **more: order(**{"upc": "", "job_type": "special", **more})


def _count(jm):
    with jm.db.connect() as c:
        return c.execute("SELECT COUNT(*) FROM jobs").fetchone()[0]


def test_it_asks_and_takes_nothing(jm, order):
    first = order(created_by="Sam")[0]
    next_serial, folders = jm.SS.next_start(jm.upc(1)), sorted(os.walk(jm.customers))
    res, code = order(job_ticket="40150")
    assert code == 409 and "duplicate_of" not in res
    j, = res["same_order"]
    assert (j["id"], j["job_ticket"], j["quantity"], j["created_by"]) == (first["job"]["id"], "40133", 100, "Sam")
    assert (_count(jm), jm.SS.next_start(jm.upc(1)), sorted(os.walk(jm.customers))) == (1, next_serial, folders)
    # Saying it's new makes it, with the next job number and the next serials.
    res, code = order(job_ticket="40150", confirm_same_order=[j["id"]])
    assert code == 201 and res["serial_alloc"]["start"] == next_serial
    assert int(res["job_number"][4:]) == int(first["job_number"][4:]) + 1


def test_a_yes_only_covers_the_jobs_that_were_shown(order):
    a = order()[0]["job"]["id"]
    b = order(job_ticket="2", confirm_same_order=[a])[0]["job"]["id"]
    res, code = order(job_ticket="3", confirm_same_order=[a])
    assert code == 409 and [j["id"] for j in res["same_order"]] == [b, a]
    assert order(job_ticket="3", confirm_same_order=[a, b])[1] == 201


@pytest.mark.parametrize("bad", [True, "1", 1, {"1": 1}, ["1"], [True], [[1]], None])
def test_an_unreadable_yes_is_not_a_yes(order, bad):
    order()
    assert order(job_ticket="2", confirm_same_order=bad)[1] == 409


@pytest.mark.parametrize("more", [{"po_number": "PO 88213"}, {"po_number": "p.o. #88-213"}, {"customer": " NORTHWIND "}, {"title": "Other name"},
                                  {"quantity": 5000}, {"job_ticket": ""}])
def test_the_same_order_typed_another_way(order, more):
    order()
    assert order(**{"job_ticket": "2", **more})[1] == 409


def test_another_order_is_not_asked_about(jm, order):
    order()
    for i, more in enumerate([{"po_number": "88214"}, {"customer": "Contoso"}, {"upc": jm.upc(2)}, {"po_number": ""}, {"upc": "", "job_type": "special"}]):
        assert order(**{"job_ticket": f"N{i}", **more})[1] == 201, more


@pytest.mark.parametrize("po", ["", "n/a", "TBD", "PO", "PO #", "0", "--", None])
def test_a_blank_po_never_matches(order, po):
    order(po_number=po)
    assert order(job_ticket="2", po_number=po)[1] == 201


def test_cancelled_jobs_do_not_count_and_archived_ones_do(jm, order):
    a = order()[0]["job"]["id"]
    with jm.db.connect() as c:
        c.execute("UPDATE jobs SET archived_at='2026-01-01', status='Complete' WHERE id=?", (a,)); c.commit()
    assert order(job_ticket="2")[1] == 409
    with jm.db.connect() as c:
        c.execute("UPDATE jobs SET status='Cancelled' WHERE id=?", (a,)); c.commit()
    assert order(job_ticket="2")[1] == 201


def test_without_a_upc_the_name_is_the_item(item):
    item(part_number="106-STK006E")
    assert item(job_ticket="2", title=" hang  TAG ")[1] == 409
    assert item(job_ticket="3", part_number="106-STK006E")[1] == 409
    assert item(job_ticket="4", part_number="106-STK009")[1] == 201          # another label stock
    assert item(job_ticket="5", title="Care label", part_number="106-STK006E")[1] == 201   # the stock is not the item


def test_the_same_ticket_is_still_refused_first(order):
    a = order()[0]["job"]["id"]
    res, code = order(confirm_same_order=[a])
    assert code == 409 and res["duplicate_ids"] == [a] and "same_order" not in res


def test_two_people_at_the_same_moment(jm, order):
    out, go = [], threading.Barrier(2)

    def one(ticket):
        go.wait(); out.append(order(job_ticket=ticket)[1])
    ts = [threading.Thread(target=one, args=(t,)) for t in ("1", "2")]
    [t.start() for t in ts]; [t.join() for t in ts]
    assert sorted(out) == [201, 409]


def test_batch_add_leaves_the_row_out_and_makes_the_others(jm, order):
    a = order()[0]["job"]["id"]
    c = jm.app.app.test_client()
    row = {"customer": "Northwind", "title": "Hang tag", "upc": jm.upc(1), "quantity": "100", "lpr": "50"}
    send = lambda rows: c.post("/api/jobs/batch", json={"jobs": rows}).get_json()
    new = {**row, "job_ticket": "B3", "po_number": "9"}
    rows = [{**row, "job_ticket": "B1", "po_number": "88213"}, {**row, "job_ticket": "B2", "po_number": "88213"}, new, {**new, "job_ticket": "B4"}]
    d = send(rows)
    assert [r["ok"] for r in d["results"]] == [False, False, True, False]
    assert [[j["id"] for j in r["same_order"] or []] for r in d["results"]] == [[a], [a], [], [d["results"][2]["job_id"]]]
    # One yes covers rows that are also like each other.
    left = [{**rows[i], "confirm_same_order": [j["id"] for j in d["results"][i]["same_order"]]} for i in (0, 1, 3)]
    assert [r["ok"] for r in send(left)["results"]] == [True, True, True]


def test_po_key(jm):
    k = jm.app.SAME.po_key
    assert [k(v, {"n/a", "tbd"}) for v in ("PO-0012", "P.O.12", "Polo 7", "N/A", "po tbd", 88213)] == ["0012", "12", "polo7", "", "potbd", "88213"]

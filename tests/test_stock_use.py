"""Completed rolls take ribbon and inlays off the Inventory, and open jobs that will run short say so (stock_use.py)."""
import os

import pytest

AXR = ("ribbon", "AXR1", '2.56"')
DOG = ("inlays", "Dogbone", "")
FEED_M = 1.125 * 0.0254                                  # a 2 x 1 label and its gap


@pytest.fixture
def cl(jm):
    c = jm.app.app.test_client()
    c.environ_base["HTTP_X_OPERATOR"] = "Dana"
    return c


def _put(cl, what, **body):
    r = cl.post(f"/api/inventory/{what[0]}", json={"item": what[1], "width": what[2], **body})
    assert r.status_code == 200, r.get_json()


def _section(cl, key):
    return next(s for s in cl.get("/api/inventory").get_json()["sections"] if s["key"] == key)


def _row(cl, what):
    return next(r for r in _section(cl, what[0])["rows"] if (r["item"], r["width"]) == what[1:])


def _exact(jm, what):
    with jm.db.connect() as conn:
        return conn.execute("SELECT on_hand FROM inventory_stock WHERE section=? AND item=? AND width=?", what).fetchone()[0]


def _log(cl, what):
    return [(e["change"], e["note"], e["who"]) for e in _section(cl, what[0])["log"]]


def _job(jm, cl, n=1, **details):
    """102 labels on rolls of 50, 50 and 2."""
    jid = jm.job(n)["job"]["id"]
    body = {"material": "BOPP", "label_size": "2 x 1", "inlay_type": "dogbone", "operator": "Dana", **details}
    assert cl.patch(f"/api/jobs/{jid}", json=body).status_code == 200
    return jid


def _roll(cl, jid, n, status, **more):
    r = cl.post(f"/api/jobs/{jid}/rolls/{n}", json={"status": status, "operator": "Sam", **more})
    assert r.status_code == 200, r.get_json()


@pytest.fixture
def stocked(cl):
    assert cl.post("/api/inlays", json={"name": "Dogbone"}).status_code == 200
    _put(cl, DOG, on_hand=2, per_roll=100)
    _put(cl, AXR, on_hand=20)


# ── taking off ───────────────────────────────────────────────────────────────
def test_a_completed_roll_takes_off_what_it_used(jm, cl, stocked):
    jid = _job(jm, cl)
    _roll(cl, jid, 1, "running")
    assert (_exact(jm, DOG), _exact(jm, AXR)) == (2, 20)
    _roll(cl, jid, 1, "complete")
    assert _exact(jm, DOG) == 1.5
    assert _exact(jm, AXR) == pytest.approx(20 - 50 * FEED_M / 450, abs=1e-4)
    assert _log(cl, DOG)[0] == (-0.5, "T1 roll 1, 50 labels", "Sam")


def test_damaged_labels_are_taken_off_too(jm, cl, stocked):
    jid = _job(jm, cl)
    for damaged in (6, 4):
        _roll(cl, jid, 1, "running")
        _roll(cl, jid, 1, "paused", reason="Label jam", damaged=damaged)
    assert _exact(jm, DOG) == 2
    _roll(cl, jid, 1, "complete")
    assert _exact(jm, DOG) == 1.4 and _log(cl, DOG)[0][1] == "T1 roll 1, 60 labels"


@pytest.mark.parametrize("back", ["running", "pending", "paused"])
def test_reopening_puts_the_same_back_and_completing_again_takes_it_once(jm, cl, stocked, back):
    jid = _job(jm, cl)
    _roll(cl, jid, 1, "complete")
    _roll(cl, jid, 1, "complete")                        # pressed twice
    _put(cl, DOG, per_roll=50)                           # a changed roll size doesn't change what goes back
    _roll(cl, jid, 1, back)
    assert (_exact(jm, DOG), _exact(jm, AXR)) == (2, 20)
    assert _log(cl, DOG)[0] == (0.5, "T1 roll 1 reopened", "Sam")
    _roll(cl, jid, 1, "complete")
    assert _exact(jm, DOG) == 1


def test_a_count_typed_since_stands_when_the_roll_is_reopened(jm, cl, stocked):
    jid = _job(jm, cl)
    _roll(cl, jid, 1, "complete")
    with jm.db.connect() as conn:                        # it was completed yesterday
        conn.execute("UPDATE inventory_use SET ts='2026-01-01 00:00:00' WHERE section='inlays'")
        conn.commit()
    _put(cl, DOG, on_hand=7)
    _roll(cl, jid, 1, "running")
    assert (_exact(jm, DOG), _exact(jm, AXR)) == (7, 20)       # the ribbon wasn't counted since


def test_done_through_and_completing_the_job_take_the_rolls_off(jm, cl, stocked):
    jid = _job(jm, cl)
    assert cl.post(f"/api/jobs/{jid}/rolls/done-through", json={"roll_number": 2}).get_json()["marked"] == 2
    assert _exact(jm, DOG) == 1 and _log(cl, DOG)[0][:2] == (-1, "T1 rolls 1 to 2, 100 labels")
    assert cl.patch(f"/api/jobs/{jid}", json={"status": "Complete", "finish_rolls": True}).status_code == 200
    assert _exact(jm, DOG) == 0.98


def test_rolls_left_not_complete_take_nothing(jm, cl, stocked):
    jid = _job(jm, cl)
    assert cl.patch(f"/api/jobs/{jid}", json={"status": "Complete", "finish_rolls": False}).status_code == 200
    assert _exact(jm, DOG) == 2


def test_only_what_was_counted_with_a_known_roll_size_is_taken_off(jm, cl):
    _put(cl, AXR, reorder_at=5)                          # never counted
    _put(cl, DOG, on_hand=2)                             # no Inlays on a roll
    jid = _job(jm, cl)
    _roll(cl, jid, 1, "complete")
    assert (_exact(jm, AXR), _exact(jm, DOG)) == (0, 2)
    _roll(cl, jid, 1, "running")
    assert (_exact(jm, AXR), _exact(jm, DOG)) == (0, 2)


def test_the_count_stops_at_zero_and_gives_back_only_what_it_took(jm, cl, stocked):
    _put(cl, DOG, on_hand=0.2)
    jid = _job(jm, cl)
    _roll(cl, jid, 1, "complete")
    assert _exact(jm, DOG) == 0 and _log(cl, DOG)[0][:2] == (-0.2, "T1 roll 1, 50 labels, more than was counted")
    _roll(cl, jid, 1, "running")
    assert _exact(jm, DOG) == 0.2


@pytest.mark.parametrize("details, what, meters, roll", [
    ({}, AXR, 1.125, 450),
    ({"label_size": "4 x 6"}, ("ribbon", "AXR1", '4.33"'), 6.125, 450),
    ({"material": "Paper"}, ("ribbon", "AWXFH", '2.56"'), 1.125, 450),
    ({"title": "Hang tag"}, AXR, 1, 450),
    ({"ribbon_color": "H-GLD-80-Z"}, ("ribbon", "H-GLD-80-Z", '3.15"'), 1.125, 300),
    ({"ribbon": "awr1"}, ("ribbon", "AWR1", '2.56"'), 1.125, 450),
    ({"ribbon": 'AWR1 4.33"'}, ("ribbon", "AWR1", '4.33"'), 1.125, 450),
])
def test_the_right_ribbon_and_length(jm, cl, details, what, meters, roll):
    _put(cl, what, on_hand=5)
    _roll(cl, _job(jm, cl, **details), 1, "complete")
    assert _exact(jm, what) == pytest.approx(5 - 50 * meters * 0.0254 / roll, abs=1e-4)


@pytest.mark.parametrize("details", [{"ribbon": "AXR7+"}, {"label_size": "2"}, {"material": ""}])
def test_no_ribbon_is_guessed(jm, cl, details):
    _put(cl, AXR, on_hand=5)
    _roll(cl, _job(jm, cl, **details), 1, "complete")
    assert _exact(jm, AXR) == 5


def test_small_rolls_add_up_and_the_page_shows_two_decimals(jm, cl, stocked):
    jid = _job(jm, cl)
    _roll(cl, jid, 3, "complete")                        # 2 labels: 0.0001 of a ribbon
    assert _exact(jm, AXR) == 19.9999 and _row(cl, AXR)["on_hand"] == 20
    _put(cl, AXR, add=-20)                               # all of what the page shows
    assert _exact(jm, AXR) == 0


def test_a_deleted_job_leaves_the_stock_as_it_is(jm, cl, stocked):
    jid = _job(jm, cl)
    _roll(cl, jid, 1, "complete")
    assert cl.delete(f"/api/jobs/{jid}").status_code == 200
    assert _exact(jm, DOG) == 1.5


# ── running short ────────────────────────────────────────────────────────────
def _short(cl, jid):
    return cl.get(f"/api/jobs/{jid}").get_json()["stock_short"]


def _lines(cl):
    return [(i["text"], i["detail"]) for i in cl.get("/api/attention").get_json()["items"] if i["kind"] == "stock"]


def test_the_job_that_runs_short_is_named_and_stock_goes_by_due_date(jm, cl, stocked):
    later, soon = _job(jm, cl, 1, due_date="2027-03-09"), _job(jm, cl, 2, due_date="3/1/27")
    assert _short(cl, soon) == [] and _short(cl, later) == ["Dogbone: needs 102, 98 left for it"]
    assert _lines(cl) == [("Not enough Dogbone for T1", "needs 204, 200 left")]
    need = _row(cl, DOG)["need"]
    assert (need["labels"], need["rolls"], need["short"], need["jobs"]) == (204, 2.04, 0.04, ["T1"])
    assert cl.post("/api/priority", json={"action": "add", "job_id": later}).status_code == 200
    assert _short(cl, later) == [] and _short(cl, soon)
    _put(cl, DOG, add=1)
    assert _lines(cl) == [] and _short(cl, soon) == []


def test_one_line_for_each_thing_that_is_short(jm, cl, stocked):
    _put(cl, DOG, on_hand=0)
    _put(cl, AXR, on_hand=0)
    for n in (1, 2, 3):
        _job(jm, cl, n)
    assert _lines(cl) == [("Not enough AXR1 2.56\" for T1 and 2 more jobs", "needs 0.02 rolls, none left"),
                          ("Not enough Dogbone for T1 and 2 more jobs", "needs 306, none left")]


def test_only_labels_still_to_encode_are_needed_with_damaged_ones(jm, cl, stocked):
    jid = _job(jm, cl)
    _roll(cl, jid, 1, "complete")
    _roll(cl, jid, 2, "running")
    _roll(cl, jid, 2, "paused", reason="Bad tags", damaged=7)
    assert _row(cl, DOG)["need"]["labels"] == 59
    assert cl.patch(f"/api/jobs/{jid}", json={"status": "Cancelled"}).status_code == 200
    assert _row(cl, DOG)["need"] is None


def test_ribbon_short_is_said_in_rolls(jm, cl):
    _put(cl, ("ribbon", "AXR1", '4.33"'), on_hand=0, per_roll=10)
    jid = _job(jm, cl, label_size="4 x 6")
    assert _short(cl, jid) == ['AXR1 4.33": needs 1.59 rolls, none left for it']


def test_nothing_uncounted_is_called_short(jm, cl):
    jid = _job(jm, cl)
    assert _short(cl, jid) == [] and _lines(cl) == []
    assert _row(cl, AXR)["need"]["short"] == 0


def test_hiding_the_warning_lasts_while_the_same_item_is_short(jm, cl, stocked):
    _put(cl, DOG, on_hand=0.6)
    jid = _job(jm, cl)
    assert cl.post("/api/attention/hide", json={"key": "stock dogbone", "mode": "change", "who": "Dana"}).status_code == 200
    _roll(cl, jid, 1, "complete")
    assert _short(cl, jid) and _lines(cl) == []


def test_a_new_count_tells_open_pages_to_refresh(cl, stocked):
    before = cl.get("/api/stamp").get_json()["stamp"]
    _put(cl, DOG, on_hand=5)
    assert cl.get("/api/stamp").get_json()["stamp"] != before


# ── the table and restore ────────────────────────────────────────────────────
def test_a_stock_table_from_before_gets_the_roll_size(jm, cl):
    with jm.db.connect() as conn:
        conn.execute("DROP TABLE IF EXISTS inventory_stock")
        conn.execute("""CREATE TABLE inventory_stock (section TEXT NOT NULL, item TEXT NOT NULL COLLATE NOCASE, width TEXT NOT NULL DEFAULT '',
            on_hand REAL NOT NULL DEFAULT 0, reorder_at REAL, updated_at TEXT, updated_by TEXT, PRIMARY KEY (section, item, width))""")
        conn.execute("INSERT INTO inventory_stock (section, item, on_hand) VALUES ('inlays', 'Dogbone', 4)")
        conn.commit()
    _put(cl, DOG, per_roll=100)
    assert (_row(cl, DOG)["on_hand"], _row(cl, DOG)["per_roll"]) == (4, 100)


@pytest.mark.parametrize("size", [0, -1, "lots"])
def test_a_bad_roll_size_is_refused(cl, size):
    assert cl.post("/api/inventory/inlays", json={"item": "Dogbone", "per_roll": size}).status_code == 400


def test_a_blank_ribbon_length_goes_back_to_the_usual_one(cl):
    _put(cl, AXR, per_roll=600)
    assert _row(cl, AXR)["per_roll"] == 600
    _put(cl, AXR, per_roll="")
    assert _row(cl, AXR)["per_roll"] == 450


def test_after_a_restore_a_roll_already_taken_off_is_not_taken_off_again(jm, cl, stocked):
    jid = _job(jm, cl)
    b = jm.app.make_backup()
    _roll(cl, jid, 1, "complete")
    RB = jm.restore()
    RB.app_is_running = lambda: False
    RB.apply_restore(os.path.join(jm.backups, b["file"]), keep=False, allow_unverified=True)
    assert _exact(jm, DOG) == 1.5                        # the count here is kept, and the roll is back to not started
    _roll(cl, jid, 1, "complete")
    assert _exact(jm, DOG) == 1.5
    _roll(cl, jid, 1, "running")
    assert _exact(jm, DOG) == 2

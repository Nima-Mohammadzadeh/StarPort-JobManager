"""Run together (jobmanager/run_together.py): which jobs match, where they may go, and the button that moves them."""
import random
from datetime import date, datetime, timedelta

import pytest

SAME = {"material": "BOPP", "label_size": "2 x 3", "inlay_type": "Monza R6"}
OTHER = {"material": "Paper", "label_size": "4 x 6", "inlay_type": "Dogbone"}


def day(n):
    return (date.today() + timedelta(days=n)).isoformat()


class Shop:
    def __init__(self, jm):
        self.jm, self.c, self.n = jm, jm.app.app.test_client(), 0

    def add(self, due=None, listed=True, **fields):
        self.n += 1
        jid = self.jm.job(self.n)["job"]["id"]
        fields = {"due_date": None if due is None else day(due), **{"material": None, "ribbon": None, "ribbon_color": None}, **fields}
        self.set(jid, **fields)
        if listed:
            assert self.c.post("/api/priority", json={"action": "add", "job_id": jid}).status_code == 200
        return jid

    def set(self, jid, **fields):
        with self.jm.app.DB.connect() as conn:
            conn.execute(f"UPDATE jobs SET {', '.join(f'{k}=?' for k in fields)} WHERE id=?", (*fields.values(), jid))
            conn.commit()

    def groups(self):
        return self.c.get("/api/priority/together").get_json()["groups"]

    def ids(self):
        return [[j["id"] for j in g["jobs"]] for g in self.groups()]

    def order(self):
        return [j["id"] for j in self.c.get("/api/priority").get_json()["jobs"]]

    def put(self, ids):
        return self.c.post("/api/priority/together", json={"ids": ids}, headers={"X-Operator": "Dana"})


@pytest.fixture
def shop(jm):
    return Shop(jm)


def test_matching_jobs_are_offered_and_put_together(shop):
    a, x, b = shop.add(3, **SAME), shop.add(9, **OTHER), shop.add(4, **SAME)
    c = shop.add(5, listed=False, **SAME)
    before = shop.order()
    [g] = shop.groups()
    assert (g["ribbon"], g["size"], g["inlay"], g["saves"]) == ('AXR1 2.56"', "2 x 3", "Monza R6", 2)
    assert [(j["id"], j["rank"], j["new_rank"]) for j in g["jobs"]] == [(a, 1, 1), (b, 3, 2), (c, None, 3)]
    assert g["passed"] == ["T2"]
    assert shop.order() == before == [a, x, b]                # looking moves nothing

    stamp = shop.c.get("/api/stamp").get_json()["stamp"]
    r = shop.put([a, b, c])
    assert r.status_code == 200 and [j["id"] for j in r.get_json()["jobs"]] == [a, b, c, x] == shop.order()
    assert [j["priority_rank"] for j in r.get_json()["jobs"]] == [1, 2, 3, 4]
    assert shop.groups() == []
    assert shop.c.get("/api/stamp").get_json()["stamp"] != stamp
    said = [(i["job_id"], i["message"], i["actor"]) for i in shop.c.get("/api/activity").get_json()["items"] if "to run with" in i["message"]]
    assert sorted(said) == [(b, "Acme T3 put at #2 in priority to run with the same ribbon, label size and inlay", "Dana"),
                            (c, "Acme T4 put at #3 in priority to run with the same ribbon, label size and inlay", "Dana")]


def test_jobs_that_are_not_on_the_list_yet_are_added_soonest_due_first(shop):
    late, soon = shop.add(6, listed=False, **SAME), shop.add(2, listed=False, **SAME)
    assert shop.ids() == [[soon, late]]
    assert shop.put([late, soon]).status_code == 200
    assert shop.order() == [soon, late]


@pytest.mark.parametrize("change", [
    {"label_size": '2" x 3"'}, {"label_size": "2.0 X 3.00"}, {"inlay_type": "monza-r6"}, {"material": "bopp"},
    {"material": "BOPP", "ribbon": 'axr1 2.56"'}, {"material": "BOPP", "ribbon": "AXR1"}])
def test_the_same_setup_written_another_way_matches(shop, change):
    a, _, b = shop.add(3, **SAME), shop.add(9, **OTHER), shop.add(3, **{**SAME, **change})
    assert shop.ids() == [[a, b]]


@pytest.mark.parametrize("change", [
    {"label_size": "3 x 2"}, {"label_size": None}, {"inlay_type": "Monza R6-P"}, {"inlay_type": " "}, {"material": None},
    {"material": "HDPE"},                                                    # same ribbon, but another roll of labels
    {"ribbon_color": "H-GLD-80-Z"}, {"ribbon": "R110"}, {"ribbon": 'AXR1 4.33"'},
    {"status": "On Hold"}, {"status": "Complete"}, {"status": "Cancelled"}, {"archived_at": "2026-01-01 08:00:00"}])
def test_jobs_that_should_not_be_offered(shop, change):
    shop.add(3, **SAME), shop.add(9, **OTHER)
    b = shop.add(3, **SAME)
    assert len(shop.groups()) == 1
    shop.set(b, **change)
    assert shop.groups() == []


def test_a_job_with_every_roll_done_is_left_out(shop):
    shop.add(3, **SAME), shop.add(9, **OTHER)
    b = shop.add(3, **SAME)
    assert len(shop.groups()) == 1
    with shop.jm.app.DB.connect() as conn:
        assert conn.execute("UPDATE job_rolls SET status='complete' WHERE job_id=?", (b,)).rowcount
        conn.commit()
    assert shop.groups() == []


def test_a_job_never_goes_behind_one_due_later(shop):
    a, x, b = shop.add(3, **SAME), shop.add(4, **OTHER), shop.add(5, **SAME)
    assert shop.groups() == []                                 # x is due between them
    shop.set(x, due_date=day(3))
    assert shop.ids() == [[a, b]]                              # due with a: a can wait for x, b can't go in front of it
    assert shop.put([a, b]).status_code == 200
    assert shop.order() == [x, a, b]


def test_a_job_with_no_due_date_does_not_go_in_front_of_one_with_a_date(shop):
    a, x, b = shop.add(3, **SAME), shop.add(30, **OTHER), shop.add(None, **SAME)
    assert shop.groups() == []
    shop.set(x, due_date=None)
    assert shop.ids() == [[a, b]]


@pytest.mark.parametrize("due", [0, -2])
def test_nothing_goes_in_front_of_a_job_due_today_or_late(shop, due):
    shop.add(due, **SAME), shop.add(due, **OTHER), shop.add(due, **SAME)
    assert shop.groups() == []


def test_a_due_date_in_the_way_leaves_the_rest_of_the_group(shop):
    a, x, b, y, c = shop.add(3, **SAME), shop.add(4, **OTHER), shop.add(5, **SAME), shop.add(9, **OTHER), shop.add(5, **SAME)
    assert [g for g in shop.ids() if a in g] == []
    assert [b, c] in shop.ids()


def test_a_job_on_hold_between_two_does_not_count_as_a_changeover(shop):
    shop.add(3, **SAME), shop.add(9, status="On Hold", **OTHER), shop.add(4, **SAME)
    assert shop.groups() == []


def test_an_offer_that_changed_is_refused_and_moves_nothing(shop):
    a, x, b = shop.add(3, **SAME), shop.add(9, **OTHER), shop.add(4, **SAME)
    shop.set(b, inlay_type="Dogbone")
    r = shop.put([a, b])
    assert r.status_code == 409 and "nothing was moved" in r.get_json()["error"]
    assert shop.order() == [a, x, b]


def test_a_job_can_be_left_out(shop):
    a, x, b, c = shop.add(3, **SAME), shop.add(9, **OTHER), shop.add(4, **SAME), shop.add(5, listed=False, **SAME)
    offered = lambda skip: [[j["id"] for j in g["jobs"]] for g in shop.c.get(f"/api/priority/together?skip={skip}").get_json()["groups"]]
    assert offered("") == offered("x,,-1") == [[a, b, c]]
    assert offered(c) == [[a, b]]
    assert offered(f"{b},{c}") == []
    assert shop.put([a, b]).status_code == 409                 # not what was offered without a skip
    r = shop.c.post("/api/priority/together", json={"ids": [a, b], "skip": [c]})
    assert r.status_code == 200 and shop.order() == [a, b, x]
    assert shop.c.post("/api/priority/together", json={"ids": [a, b], "skip": "c"}).status_code == 400


@pytest.mark.parametrize("ids", [None, [], "abc", 5, ["x"], [None], [True], [1.5], {"a": 1}], ids=repr)
def test_ids_that_are_not_ids(shop, ids):
    assert shop.put(ids).status_code == 400


def test_the_due_date_rule_holds_for_any_list(shop):
    """500 made-up lists: every offer keeps the due dates, keeps the others in order, and doing them all comes to an end."""
    RT = shop.jm.app.TOGETHER
    rng = random.Random(4)
    today = f"{datetime.now():%Y-%m-%d}"
    jobs = [shop.add(listed=False, **SAME) for _ in range(9)]
    setups = [SAME, OTHER, {**SAME, "inlay_type": "R7"}]
    offered = 0
    with shop.jm.app.DB.connect() as conn:                     # never committed
        for _ in range(500):
            ranked = rng.sample(jobs, rng.randint(0, 9))
            for j in jobs:
                due = rng.choice([None, *[day(n) for n in range(-2, 5)]])
                s = rng.choice(setups)
                conn.execute("UPDATE jobs SET due_date=?, priority_rank=?, label_size=?, inlay_type=?, material=?, status=? WHERE id=?",
                             (due, ranked.index(j) + 1 if j in ranked else None, s["label_size"], s["inlay_type"], s["material"],
                              rng.choice(["Pending", "In Progress", "Pending", "On Hold"]), j))
            for turn in range(20):
                found = RT.offers(conn, datetime.now())
                if not found:
                    break
                listed = RT._jobs(conn, today)[0]
                for o in found:
                    offered += 1
                    at = {j: i for i, j in enumerate(o["order"])}
                    ids = {j["id"] for j in o["jobs"]}
                    assert sorted(at.values()) == list(range(len(ids | {j["id"] for j in listed})))
                    places = sorted(at[i] for i in ids)
                    assert places == list(range(places[0], places[0] + len(ids)))
                    assert [j["id"] for j in listed if j["id"] not in ids] == [i for i in o["order"] if i not in ids]
                    for i, p in enumerate(listed):
                        for q in listed[i + 1:]:
                            if at[q["id"]] < at[p["id"]]:      # q now goes in front of p
                                assert (p["due_date"] or "9") >= (q["due_date"] or "9") and (p["due_date"] or "9") > today
                        for q in ids - {j["id"] for j in listed}:
                            if at[q] < at[p["id"]]:
                                due = next(j["due_date"] for j in o["jobs"] if j["id"] == q)
                                assert (p["due_date"] or "9") >= (due or "9") and (p["due_date"] or "9") > today
                assert RT.put(conn, [j["id"] for j in found[0]["jobs"]], datetime.now())
            else:
                raise AssertionError("the offers never ran out")
    assert offered > 300

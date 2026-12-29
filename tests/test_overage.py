"""The overage New job suggests: from finished jobs of the same material and size whose damaged labels were all counted."""
import sqlite3

import pytest


@pytest.fixture
def cl(jm):
    return jm.app.app.test_client()


@pytest.fixture
def finished(jm, cl):
    """Make a finished 1,000-label job, with one stop for each count in damaged (None: left blank)."""
    made = []

    def make(*damaged, material="BOPP", size='2" x 3"', status="Complete"):
        n = len(made) + 1
        res, code = jm.app.create_job({"customer": "Acme", "title": f"Item {n}", "job_ticket": f"T{n}", "upc": jm.upc(n),
                                       "quantity": 1000, "lpr": 1000, "label_size": size, "material": material})
        assert code == 201, res
        j = res["job"]["id"]
        made.append(j)
        for d in damaged:
            for body in ({"status": "running"}, {"status": "paused", "reason": "Label jam", "damaged": d}):
                r = cl.post(f"/api/jobs/{j}/rolls/1", json={"operator": "Sam", **body})
                assert r.status_code == 200, r.get_json()
        if status == "Complete":
            r = cl.post(f"/api/jobs/{j}/rolls/1", json={"operator": "Sam", "status": "complete"})
            assert r.status_code == 200, r.get_json()
            r = cl.patch(f"/api/jobs/{j}", json={"status": "Complete", "operator": "Sam"})
            assert r.status_code == 200, r.get_json()
        return j
    return make


def ask(cl, material="BOPP", size="2 x 3"):
    r = cl.get("/api/overage", query_string={"material": material, "label_size": size})
    assert r.status_code == 200
    return r.get_json()["suggestion"]


def test_five_counted_jobs_give_a_suggestion_and_four_do_not(cl, finished):
    for d in (10, 12, 15, 20):
        finished(d)
    assert ask(cl) is None
    finished(100)                       # one bad job shows as the most, and doesn't set the suggestion
    assert ask(cl) == {"jobs": 5, "average": 3.1, "most": 10.0, "overage": 2.5}         # 2% lost of what is printed needs 2.04% more


def test_a_missing_count_is_not_zero(cl, finished):
    for _ in range(4):
        finished(20)
    finished(None)                      # not counted
    finished(5, None)                   # counted once, left blank once
    finished()                          # never stopped
    assert ask(cl) is None
    finished(0)                         # none damaged is a count
    assert ask(cl)["jobs"] == 5


def test_every_stop_of_a_job_adds_up(cl, finished):
    for _ in range(5):
        finished(10, 15, 4)
    assert ask(cl) == {"jobs": 5, "average": 2.9, "most": 2.9, "overage": 3.0}


def test_only_finished_jobs_of_the_same_material_and_size(cl, finished):
    for _ in range(4):
        finished(20)
    finished(20, material="Paper")
    finished(20, material=None)
    finished(20, size="3 x 2")
    finished(20, status="In Progress")
    assert ask(cl) is None
    finished(20, size="2.00 X 3.0")     # the same size, written another way
    assert ask(cl)["jobs"] == 5
    assert ask(cl, "bopp", '2"x3"')["jobs"] == 5


@pytest.mark.parametrize("material,size", [("", "2 x 3"), ("BOPP", ""), ("Wood", "2 x 3"), (None, None)])
def test_nothing_to_go_on(cl, finished, material, size):
    for _ in range(5):
        finished(20)
    assert ask(cl, material, size) is None


def test_nothing_damaged_still_suggests_half_a_percent(cl, finished):
    for _ in range(5):
        finished(0)
    assert ask(cl) == {"jobs": 5, "average": 0.0, "most": 0.0, "overage": 0.5}


def test_only_the_newest_jobs_count(jm, cl, finished):
    jobs = [finished(500)] + [finished(10) for _ in range(20)]
    conn = sqlite3.connect(jm.config.DB_PATH)
    conn.execute("UPDATE jobs SET completed_at='2020-01-01 00:00:00' WHERE id=?", (jobs[0],))
    conn.commit(); conn.close()
    assert ask(cl) == {"jobs": 20, "average": 1.0, "most": 1.0, "overage": 1.5}

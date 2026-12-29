"""Who else has a job open, and an Edit window that can't write over what someone else just saved."""
import pytest


@pytest.fixture
def api(jm):
    jm.job(1); jm.job(2)
    c = jm.app.app.test_client()

    class Api:
        jobs = {j["title"]: j["id"] for j in c.get("/api/jobs").get_json()["jobs"]}
        one, two = jobs["Item 1"], jobs["Item 2"]
        now = 1000.0

        def beat(self, who, job, doing="open", pc=None, tab=None, **more):
            r = c.post("/api/job-open", headers={"X-Client": tab or who or "tab"},
                       json={"job": job, "doing": doing, "name": who, "pc": pc or who or "pc", **more})
            assert r.status_code == 200, r.get_json()
            return r.get_json()

        def others(self, *a, **k):
            return [(o["name"], o["doing"]) for o in self.beat(*a, **k)["others"]]

        def job(self, n):
            return c.get(f"/api/jobs/{n}").get_json()["job"]

        def edit(self, n, who="Sam", **body):
            return c.patch(f"/api/jobs/{n}", json=body, headers={"X-Operator": who})

        def was(self, n):
            j = self.job(n)
            return {f: (j.get("ribbon_text") if f == "ribbon" else j[f]) or "" for f in jm.app.EDIT_BOXES}
    a = Api()
    a.client, a.jm = c, jm
    jm.app.JOPEN._clock = lambda: a.now
    return a


def test_each_pc_hears_who_else_has_the_job(api):
    assert api.others("Dana", api.one, "editing") == []
    assert api.others("Sam", api.one) == [("Dana", "editing")]
    assert api.others("Lee", api.one, "rolls") == [("Dana", "editing"), ("Sam", "open")]
    assert api.others("Kim", api.two) == []


def test_closing_or_switching_jobs_takes_the_name_off(api):
    api.beat("Dana", api.one)
    api.beat("Dana", api.two)
    assert api.others("Sam", api.one) == []
    api.beat("Dana", api.one)
    api.beat("Dana", None, None)
    assert api.others("Sam", api.one) == []


def test_a_pc_that_goes_quiet_drops_off(api):
    api.beat("Dana", api.one)
    api.now += 89
    assert api.others("Sam", api.one) == [("Dana", "open")]
    api.now += 2
    assert api.others("Sam", api.one) == []


def test_a_page_nobody_is_using_hears_but_is_not_told(api):
    api.beat("Dana", api.one)
    assert api.others("Sam", api.one, None) == [("Dana", "open")]
    assert api.others("Dana", api.one) == []


def test_two_tabs_on_one_pc_are_one_person(api):
    api.beat("Dana", api.one, "open", pc="p1", tab="a")
    assert api.others("Dana", api.one, "editing", pc="p1", tab="b") == []
    assert api.others("Sam", api.one) == [("Dana", "editing")]
    assert api.others("", api.one, pc="p3") == [("Dana", "editing"), ("Sam", "open")]
    assert ("", "open") in api.others("Sam", api.one)


def test_nothing_is_written_down(api):
    def rows():
        with api.jm.db.connect() as conn:
            return (conn.execute("SELECT COUNT(*) FROM activity").fetchone()[0], conn.execute("SELECT MAX(updated_at) FROM jobs").fetchone()[0])
    before, stamp = rows(), api.client.get("/api/stamp").get_json()["stamp"]
    api.beat("Dana", api.one, "editing", was=api.was(api.one))
    assert rows() == before and api.client.get("/api/stamp").get_json()["stamp"] == stamp


@pytest.mark.parametrize("body", [[], {"job": "x"}, {"job": True, "doing": []}, {"job": 1, "doing": {}, "name": [], "pc": 5, "was": 3},
                                  {"job": 999999, "doing": "editing", "was": {"notes": "x"}}])
def test_odd_input_is_answered(api, body):
    r = api.client.post("/api/job-open", json=body, headers={"X-Client": "t"})
    assert r.status_code == 200 and r.get_json() == {"others": [], "saved": None}
    assert api.client.post("/api/job-open", json=body).status_code == 400


def test_someone_typing_is_shown_what_was_saved(api):
    was = api.was(api.one)
    assert api.beat("Dana", api.one, "editing", was=was)["saved"] is None
    api.edit(api.one, due_date="2027-01-05")
    saved = api.beat("Dana", api.one, "editing", was=was)["saved"]
    assert saved["now"] == {"due_date": "2027-01-05"} and saved["by"] == "Sam" and saved["at"]


def test_a_save_over_someone_elses_is_stopped_until_seen(api):
    was = api.was(api.one)
    api.edit(api.one, notes="From Sam")
    api.edit(api.one, who="Lee", po_number="77")
    r = api.edit(api.one, who="Dana", **{**was, "notes": "From Dana", "was": was})
    d = r.get_json()
    assert r.status_code == 409 and d["saved"]["now"] == {"notes": "From Sam", "po_number": "77"} and d["saved"]["by"] == "Lee"
    assert api.job(api.one)["notes"] == "From Sam"                  # nothing was saved
    r = api.edit(api.one, who="Dana", notes="From Dana", was={**was, **d["saved"]["now"]})
    assert r.status_code == 200
    j = api.job(api.one)
    assert j["notes"] == "From Dana" and j["po_number"] == "77"


def test_an_edit_nobody_else_touched_saves(api):
    was = api.was(api.one)
    api.edit(api.two, notes="Another job")
    api.edit(api.one, status="In Progress")                         # not in the Edit window
    assert api.edit(api.one, who="Dana", notes="Mine", ribbon="AWXFH", was=was).status_code == 200
    again = api.was(api.one)
    assert again["ribbon"] == "AWXFH"
    assert api.edit(api.one, who="Dana", notes="Mine 2", was=again).status_code == 200


def test_the_name_is_who_saved_that_box(api):
    was = api.was(api.one)
    api.edit(api.one, material="Paper")
    mid = {**was, "material": "Paper"}
    assert api.beat("Dana", api.one, "editing", was=was)["saved"]["by"] == "Sam"
    with api.jm.db.connect() as conn:                               # changed some other way: no name is guessed
        conn.execute("UPDATE jobs SET inlay_type='X' WHERE id=?", (api.one,)); conn.commit()
    assert api.beat("Dana", api.one, "editing", was=mid)["saved"] == {"now": {"inlay_type": "X"}, "by": None, "at": None}


@pytest.mark.parametrize("words", ["changed label size, notes; material has to be checked again", "put back notes"])
def test_the_name_is_read_from_both_kinds_of_edit_line(api, words):
    was = api.was(api.one)
    with api.jm.db.connect() as conn:
        conn.execute("UPDATE jobs SET notes='X' WHERE id=?", (api.one,))
        api.jm.app.log_activity(conn, "edited", api.one, f"T1: {words}", "Lee")
        conn.commit()
    assert api.beat("Dana", api.one, "editing", was=was)["saved"]["by"] == "Lee"

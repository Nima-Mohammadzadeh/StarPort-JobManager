"""Check a tag: what the lookup answers for the window on the main page."""
import csv
import os

import pytest


@pytest.fixture
def cl(jm):
    return jm.app.app.test_client()


def look(cl, raw, job_id=""):
    r = cl.post("/api/rewind/lookup", json={"raw": raw, "job_id": job_id})
    assert r.status_code == 200
    return r.get_json()


def rolls(cl, jid):
    return cl.get(f"/api/jobs/{jid}").get_json()["rolls"]


def make_epc(*a):
    from jobmanager.output.generators import generate_epc       # the jm fixture puts the copied app on the path
    return generate_epc(*a)


def special(jm, ticket="Z1", qty=100, lpr=40, **more):
    res, code = jm.app.create_job({"customer": "Zed", "title": "Item", "job_ticket": ticket, "job_type": "special",
                                   "quantity": qty, "lpr": lpr, **more})
    assert code == 201, res
    return res


def from_file(cl, res, epcs, lpr, name="cust.csv"):
    """Give the job a customer's data file and cut its rolls from it."""
    with open(os.path.join(res["folder_path"], "Data", name), "w", newline="") as fh:
        csv.writer(fh).writerows([["EPC"], *[[e] for e in epcs]])
    r = cl.post(f"/api/jobs/{res['job']['id']}/rolls/from-data", json={"files": [name], "epc_column": 0, "lpr": lpr, "apply": True})
    assert r.status_code == 200, r.get_json()


def test_a_tag_shows_its_label_and_job_status(jm, cl):
    job = jm.job(1, qty=3000)["job"]
    r2 = rolls(cl, job["id"])[1]
    epc = make_epc(job["upc"], r2["serial_start"] + 9)
    r = look(cl, epc)["roll"]
    assert (r["roll_number"], r["label_no"], r["quantity"]) == (2, 10, r2["quantity"])
    assert r["job_status"] == "Pending" and r["archived"] is False


def test_a_tag_from_an_archived_job_says_so(jm, cl):
    job = jm.job(1, ticket="40133")["job"]
    epc = rolls(cl, job["id"])[0]["epc_start"]
    assert cl.post(f"/api/jobs/{job['id']}/archive", json={}).status_code == 200
    r = look(cl, epc)
    assert r["result"] == "found" and r["roll"]["archived"] is True
    assert look(cl, "40133")["job_id"] == job["id"]              # the ticket opens it too


def test_wrong_filter_still_shows_the_roll(jm, cl):
    job = jm.job(1)["job"]
    epc = make_epc(job["upc"], job["start_serial"], 2)
    r = look(cl, epc)
    assert r["result"] == "wrong_filter" and r["roll"]["job_id"] == job["id"] and r["roll"]["label_no"] == 1


def test_a_tag_on_two_jobs_lists_both(jm, cl):
    a, b = special(jm, "Z1", 10, 5), special(jm, "Z2", 10, 5)
    for res in (a, b):
        from_file(cl, res, [f"AB{n:022X}" for n in range(10)], 5)
    r = look(cl, f"AB{7:022X}")
    assert r["result"] == "ambiguous" and "roll" not in r
    assert {(x["job_ticket"], x["roll_number"], x["label_no"]) for x in r["rolls"]} == {("Z1", 2, 3), ("Z2", 2, 3)}
    mine = look(cl, f"AB{7:022X}", a["job"]["id"])
    assert mine["result"] == "found" and mine["roll"]["job_ticket"] == "Z1"


@pytest.mark.parametrize("start", ["E280", "E2004", "AB12", "30FF"])
def test_a_customers_own_numbers_find_their_roll(jm, cl, start):
    res = special(jm)
    from_file(cl, res, [f"{start}{n:0{24 - len(start)}x}" for n in range(1000, 1100)], 25)
    r = look(cl, f"{start}{1060:0{24 - len(start)}X}")
    assert r["result"] == "found", r["message"]
    assert (r["roll"]["roll_number"], r["roll"]["label_no"], r["roll"]["position"]) == (3, 11, "middle")
    assert look(cl, f"{start}{1100:0{24 - len(start)}X}")["result"] != "found"


def test_a_customers_random_numbers_are_never_guessed(jm, cl):
    res = special(jm, qty=4, lpr=4)
    from_file(cl, res, [f"AB{n:022X}" for n in (5, 90, 17, 400)], 4)
    first, last = look(cl, f"AB{5:022X}"), look(cl, f"AB{400:022X}")
    assert first["roll"]["label_no"] == 1 and last["roll"]["label_no"] == 4
    assert look(cl, f"AB{100:022X}")["result"] == "invalid"      # between them, but nothing says it is ours


def test_go2_says_when_a_data_file_was_not_checked(jm, cl):
    tag = "E2004" + "0" * 19
    assert "TID" in look(cl, tag)["message"]
    res = special(jm, "G7", 50, 50, customer="GO2", data_sheet="go2_rand")
    assert "No open GO2 job has this number" in look(cl, tag)["message"]
    data = os.path.join(res["folder_path"], "Data")
    sheet = next(f for f in os.listdir(data) if f.endswith(".xlsx"))
    with open(os.path.join(data, sheet), "wb") as fh:
        fh.write(b"not a workbook")
    r = look(cl, tag)
    assert r["result"] == "tid" and "G7 can't be read right now" in r["message"]


def test_the_lookup_changes_nothing(jm, cl):
    job = jm.job(1)["job"]
    epc = rolls(cl, job["id"])[0]["epc_start"]

    def dump():
        with jm.db.connect() as c:
            return [tuple(x) for t in ("jobs", "job_rolls", "activity") for x in c.execute(f"SELECT * FROM {t}")]
    before = dump()
    for raw in (epc, "nothing", make_epc(job["upc"], 5)):
        look(cl, raw)
    assert dump() == before


def test_every_screen_can_open_it(jm, cl):
    page = cl.get("/").get_data(as_text=True)
    header = page[page.index("<header>"):page.index("</header>")]
    assert 'onclick="openTag()"' in header and 'id="ov-tag"' in page

"""Training: the nine sign-offs and the changed work instructions to read and sign (jobmanager/training.py)."""
import os
from datetime import datetime, timedelta

import pytest

TODAY = f"{datetime.now():%Y-%m-%d}"


@pytest.fixture
def cl(jm):
    return jm.app.app.test_client()


def send(cl, url, status=200, method="post", **body):
    r = getattr(cl, method)("/api/training/" + url, json=body)
    assert r.status_code == status, r.get_json()
    return r.get_json()


def add(cl, *names):
    return {p["name"]: p["id"] for p in send(cl, "people", names="\n".join(names), who="Dana")["people"]}


def sign(cl, person, status=200, **kw):
    return send(cl, f"people/{person}/signoffs", status, **{"item": "load", "passed": True, "level": "1", "trainer": "Dana", "done_on": TODAY, "who": "Dana", **kw})


def change(cl, which="504", revision="2.3", status=200, **kw):
    return send(cl, "changes", status, **{"which": which, "revision": revision, "what": "Clean the sensor first", "who": "Dana", **kw})


def person(d, name):
    return next(p for p in d["people"] + d["left"] if p["name"] == name)


def to_read(cl):
    return cl.get("/api/stamp").get_json()["to_read"]


def log(cl):
    return [a["message"] for a in cl.get("/api/activity").get_json()["items"] if a["kind"] == "training"]


def test_it_starts_empty_with_the_nine_sign_offs(cl):
    d = cl.get("/api/training").get_json()
    assert d["people"] == d["left"] == d["changes"] == [] and to_read(cl) == {}
    assert [s["name"] for s in d["signoffs"]] == ["Job ticket review", "Load and feed", "Media calibration", "BarTender job", "First article",
                                                  "Fault containment", "Safe recovery", "Job Manager", "Radius DCU"]


def test_people(cl):
    ids = add(cl, "Sam", "  alex  b ", "", "SAM")
    assert list(ids) == ["alex b", "Sam"]
    assert "Sam is already" in send(cl, "people", 409, names="Lee\nsam")["error"]
    assert len(cl.get("/api/training").get_json()["people"]) == 2                    # not Lee either: all or none
    send(cl, "people", 400, names=" \n ")
    send(cl, "people", 400, names="x" * 41)
    send(cl, f"people/{ids['Sam']}", 409, "patch", name="Alex B")
    send(cl, f"people/{ids['Sam']}", 400, "patch", name="")
    assert person(send(cl, f"people/{ids['Sam']}", method="patch", name="Samuel"), "Samuel")["id"] == ids["Sam"]
    send(cl, "people/99", 404, "patch", name="X")


def test_the_newest_sign_off_counts_and_earlier_ones_stay(cl):
    sam = add(cl, "Sam")["Sam"]
    d = sign(cl, sam, note="T6000e", who="Kim")
    row, = person(d, "Sam")["signoffs"]["load"]
    assert (row["trainer"], row["done_on"], row["level"], row["note"], row["entered_by"]) == ("Dana", TODAY, 1, "T6000e", "Kim")
    assert person(d, "Sam")["passed"] == 1
    sign(cl, sam, note="T6000e", who="Kim")                                          # sent twice after a lost answer
    old = f"{datetime.now() - timedelta(days=30):%Y-%m-%d}"
    d = sign(cl, sam, passed=False, done_on=old)                                     # an old paper sheet entered later
    assert person(d, "Sam")["passed"] == 1 and [r["passed"] for r in person(d, "Sam")["signoffs"]["load"]] == [1, 0]
    d = sign(cl, sam, passed=False)
    assert person(d, "Sam")["passed"] == 0
    d = send(cl, f"signoffs/{person(d, 'Sam')['signoffs']['load'][0]['id']}/take-back", who="Dana")
    assert person(d, "Sam")["passed"] == 1
    assert not any("etrain" in m for m in log(cl))                                   # the result stays off the list on Jobs


def test_what_a_sign_off_refuses(cl):
    sam = add(cl, "Sam")["Sam"]
    tomorrow = f"{datetime.now() + timedelta(days=1):%Y-%m-%d}"
    for kw in ({"trainer": " sAM "}, {"trainer": ""}, {"passed": None}, {"passed": "yes"}, {"level": "4"}, {"item": "nope"}, {"done_on": tomorrow},
               {"done_on": "soon"}, {"done_on": "0026-12-30"}, {"note": "x" * 201}, {"item": ["load"]}):
        assert sign(cl, sam, 400, **kw)["error"], kw
    sign(cl, 99, 404)
    send(cl, f"people/{sam}", method="patch", here=False)
    sign(cl, sam, 409)


def test_everyone_gets_a_change_until_they_sign(cl):
    ids = add(cl, "Sam", "Alex")
    d = change(cl, "WI-ENC-504 Calibrate the media")
    c, = d["changes"]
    assert (c["wi"], c["title"], [w["name"] for w in c["waiting"]]) == ("504", "Calibrate the media", ["Alex", "Sam"])
    assert to_read(cl) == {"Alex": 1, "Sam": 1}
    for _ in range(2):
        d = send(cl, f"changes/{c['id']}/sign", person_id=ids["Sam"], who="Dana")
    r, = d["changes"][0]["reads"]
    assert (r["name"], r["entered_by"]) == ("Sam", "Dana") and to_read(cl) == {"Alex": 1}
    add(cl, "Jo")                                                                    # someone new has to read it too
    assert to_read(cl) == {"Alex": 1, "Jo": 1}
    send(cl, f"people/{ids['Alex']}", method="patch", here=False)
    assert to_read(cl) == {"Jo": 1}
    send(cl, f"changes/{c['id']}/sign", 409, person_id=ids["Alex"])
    send(cl, f"changes/{c['id']}/sign", 400, person_id="")
    send(cl, f"reads/{r['id']}/take-back")
    assert to_read(cl) == {"Jo": 1, "Sam": 1}


def test_a_newer_revision_replaces_the_one_before(cl):
    sam = add(cl, "Sam")["Sam"]
    first = change(cl)["changes"][0]["id"]
    send(cl, f"changes/{first}/sign", person_id=sam)
    change(cl, "602")
    d = change(cl, revision="2.4")
    assert [(c["wi"], c["revision"], c["current"]) for c in d["changes"]] == [("504", "2.4", True), ("602", "2.3", True), ("504", "2.3", False)]
    send(cl, f"changes/{first}/sign", 409, person_id=sam)
    d = change(cl, "all work instructions", "3.0")                                   # the whole document has them all in it
    assert [c["revision"] for c in d["changes"] if c["current"]] == ["3.0"] and to_read(cl) == {"Sam": 1}
    d = send(cl, f"changes/{d['changes'][0]['id']}/take-back")
    assert [c["revision"] for c in d["changes"] if c["current"]] == ["2.4", "2.3"] and to_read(cl) == {"Sam": 2}


def test_what_a_change_refuses(cl):
    change(cl, status=200)
    change(cl, "wi-enc-504", status=409)
    for kw in ({"which": ""}, {"which": "calibration"}, {"revision": ""}, {"what": " "}, {"what": "x" * 2001}, {"who": ""}, {"place": "x" * 401}):
        change(cl, **{"which": "505", "status": 400, **kw})
    assert change(cl, "WI-ENC-512 Change the printhead")["changes"][0]["title"] == "Change the printhead"      # one newer than our list
    send(cl, "nothing/1/take-back", 404)
    send(cl, "signoffs/99/take-back", 404)


def restore(jm, z):
    rb = jm.restore(); rb.app_is_running = lambda: False
    rb.apply_restore(os.path.join(jm.backups, z["file"]), keep=False, allow_unverified=True)
    jm.app.init_db()


def test_a_restore_loses_nothing_signed_or_taken_back_since(jm, cl):
    ids = add(cl, "Sam", "Alex")
    row = person(sign(cl, ids["Sam"]), "Sam")["signoffs"]["load"][0]["id"]
    z = jm.app.make_backup()
    send(cl, f"signoffs/{row}/take-back", who="Dana")
    send(cl, f"people/{ids['Sam']}", method="patch", name="Samuel")
    ids = add(cl, "Sam")                                                             # another Sam, who started since
    sign(cl, ids["Sam"], item="dcu")
    c = change(cl)["changes"][0]["id"]
    send(cl, f"changes/{c}/sign", person_id=ids["Samuel"])
    before = cl.get("/api/training").get_json()
    restore(jm, z)
    assert cl.get("/api/training").get_json() == before


def test_a_new_pc_gets_the_record_and_the_same_person_stays_one(jm, cl):
    ids = add(cl, "Alex", "Sam")
    sign(cl, ids["Sam"])
    z = jm.app.make_backup()
    conn = jm.app.get_db()
    for t in ("training_signoffs", "training_people"):
        conn.execute(f"DELETE FROM {t}")
    conn.commit(); conn.close()
    sign(cl, add(cl, "sam")["sam"], item="dcu")
    restore(jm, z)
    d = cl.get("/api/training").get_json()
    assert [p["name"] for p in d["people"]] == ["Alex", "sam"] and person(d, "sam")["passed"] == 2

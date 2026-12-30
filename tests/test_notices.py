"""A notice on every screen (jobmanager/notices.py)."""
import os
from datetime import datetime, timedelta

import pytest

LINE = "Use the new AXR1 rolls from today"


@pytest.fixture
def cl(jm):
    return jm.app.app.test_client()


def at(**delta):
    return f"{datetime.now() + timedelta(**delta):%Y-%m-%dT%H:%M:%S}"


def post(cl, body=LINE, until=None, who="Dana"):
    return cl.post("/api/notices", json={"body": body, "until": until or at(hours=2), "who": who})


def bar(cl):
    return cl.get("/api/stamp").get_json()["notices"]


def seen(cl, nid, who):
    return cl.post(f"/api/notices/{nid}/seen", json={"who": who})


def test_every_page_gets_the_notice_and_who_has_seen_it(jm, cl):
    assert bar(cl) == []
    cl.post("/api/settings", json={"encoders": "Sam\nAlex"})
    assert post(cl, f"  {LINE}\n").status_code == 200
    n, = bar(cl)
    assert (n["body"], n["by"], n["seen"]) == (LINE, "Dana", [])
    for name in ("Sam", " sam ", "SAM"):                         # one person, however the name is typed
        assert seen(cl, n["id"], name).status_code == 200
    assert bar(cl)[0]["seen"] == ["Sam"]
    row, = cl.get("/api/notices").get_json()["showing"]
    assert [s["name"] for s in row["seen"]] == ["Sam"] and row["waiting"] == ["Alex"]       # not Dana, who wrote it


def test_not_yet_lists_people_who_used_the_app_lately(jm, cl):
    conn = jm.app.get_db()
    for who, days in (("Lee", 1), ("lee", 2), ("Gone", 30), ("System", 0)):
        conn.execute("INSERT INTO activity (ts, kind, actor, message) VALUES (?, 'x', ?, 'x')", (at(days=-days, minutes=-1).replace("T", " "), who))
    conn.commit(); conn.close()
    post(cl)
    assert cl.get("/api/notices").get_json()["showing"][0]["waiting"] == ["Lee"]


def test_it_stops_at_its_time(jm, cl):
    post(cl)
    conn = jm.app.get_db()
    conn.execute("UPDATE notices SET until=?", (at(seconds=-1).replace("T", " "),)); conn.commit(); conn.close()
    assert bar(cl) == []
    d = cl.get("/api/notices").get_json()
    assert d["showing"] == [] and d["earlier"][0]["body"] == LINE


def test_take_down(jm, cl):
    post(cl)
    nid = bar(cl)[0]["id"]
    assert cl.post(f"/api/notices/{nid}/end", json={}).status_code == 400            # a name is needed
    for _ in range(2):                                                               # two people at once: the first one counts
        assert cl.post(f"/api/notices/{nid}/end", json={"who": "Sam"}).status_code == 200
    assert bar(cl) == []
    assert cl.get("/api/notices").get_json()["earlier"][0]["ended_by"] == "Sam"
    log = [a["message"] for a in cl.get("/api/activity").get_json()["items"] if a["kind"] == "notice"]
    assert log == [f"Notice taken down: {LINE}", f"Notice on every screen: {LINE}"]


def test_what_is_refused(jm, cl):
    for kw in ({"body": " "}, {"body": "x" * 161}, {"who": ""}, {"until": "soon"}, {"until": at(minutes=-1)}, {"until": at(days=61)},
               {"until": "2026-12-30T10:00:00+00:00"}, {"body": ["x"]}):
        r = post(cl, **kw)
        assert r.status_code == 400 and r.get_json()["error"], kw
    assert post(cl).status_code == 200
    assert post(cl, LINE.upper()).status_code == 409                                 # sent twice after a lost answer
    assert post(cl, "Two").status_code == post(cl, "Three").status_code == 200
    assert post(cl, "Four").status_code == 409
    assert [n["body"] for n in bar(cl)] == ["Three", "Two", LINE]
    assert seen(cl, 999, "Sam").status_code == 404 and seen(cl, bar(cl)[0]["id"], "").status_code == 400


def test_a_restore_does_not_bring_a_notice_back(jm, cl):
    post(cl)
    z = jm.app.make_backup()
    nid = bar(cl)[0]["id"]
    seen(cl, nid, "Sam")
    cl.post(f"/api/notices/{nid}/end", json={"who": "Dana"})
    rb = jm.restore(); rb.app_is_running = lambda: False
    rb.apply_restore(os.path.join(jm.backups, z["file"]), keep=False, allow_unverified=True)
    jm.app.init_db()
    assert bar(cl) == []
    row, = cl.get("/api/notices").get_json()["earlier"]
    assert [s["name"] for s in row["seen"]] == ["Sam"] and row["ended_by"] == "Dana"

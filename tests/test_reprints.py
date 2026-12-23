"""reprints.py: rewind marks, drafts and Send, their tables, rewinder names and the database ID."""
import json
import os
import sqlite3
import threading
import uuid
from contextlib import closing, contextmanager

import pytest
from openpyxl import load_workbook


def _request(c, job_id, who, status="draft"):
    return c.execute("INSERT INTO reprint_requests (job_id, status, created_by, created_at) VALUES (?,?,?,?)",
                     (job_id, status, who, "2026-12-22 10:00:00")).lastrowid


def _db_id(c):
    return c.execute("SELECT value FROM _meta WHERE key='db_id'").fetchone()[0]


def test_schema(jm):
    job = jm.job(1)["job"]
    with jm.db.connect() as c:
        assert c.execute("PRAGMA user_version").fetchone()[0] == 13
        assert {"rewound_at", "rewound_by"} <= {r[1] for r in c.execute("PRAGMA table_info(job_rolls)")}
        rid = _request(c, job["id"], "Dana")
        c.execute("INSERT INTO reprint_items (request_id, uid, roll_number, serial_from, serial_to, marked_by, marked_at) "
                  "VALUES (?, 'u1', 1, 5, 5, 'Dana', '2026-12-22 10:00:00')", (rid,))
        assert c.execute("SELECT seq, rev FROM reprint_requests").fetchone()[:] == (None, 0)
        c.execute("DELETE FROM jobs WHERE id=?", (job["id"],))
        assert c.execute("SELECT COUNT(*) FROM reprint_requests").fetchone()[0] == 0
        assert c.execute("SELECT COUNT(*) FROM reprint_items").fetchone()[0] == 0


def test_one_draft_per_rewinder(jm):
    job = jm.job(1)["job"]
    with jm.db.connect() as c:
        _request(c, job["id"], "Dana")
        with pytest.raises(sqlite3.IntegrityError):
            _request(c, job["id"], "DANA")
        _request(c, job["id"], "Dan")                     # another rewinder
        _request(c, job["id"], "Dana", status="ready")    # sent requests don't count


def test_db_id_survives(jm):
    with jm.db.connect() as c:
        first = _db_id(c)
        assert str(uuid.UUID(first)) == first
        jm.migrations._v13_reprints(c)
        jm.migrations._v13_reprints(c)
        assert _db_id(c) == first


def test_rewinder_names(jm):
    client = jm.app.app.test_client()
    client.post("/api/settings", json={"encoders": "Sam"})
    assert client.post("/api/settings", json={"rewinders": "Dana\n dana ,Lee"}).status_code == 200
    with jm.db.connect() as c:
        db_id = _db_id(c)
    assert client.get("/api/rewind/config").get_json() == {"rewinders": ["Dana", "Lee"], "db_id": db_id}
    assert jm.app.get_settings()["encoders"] == "Sam"


# ── marks, drafts and Send ───────────────────────────────────────────────────
class Desk:
    """One job (300 labels, so 306 in 7 rolls of 50 and less) and the calls the rewind page makes."""

    def __init__(self, jm, n=1, qty=300):
        self.jm, self.client = jm, jm.app.app.test_client()
        job = jm.job(n, qty=qty)["job"]
        self.id, self.upc = job["id"], job["upc"]
        self.url = f"/api/jobs/{self.id}/reprints"
        self.rolls = {r["roll_number"]: r for r in self.client.get(f"/api/rewind/jobs/{self.id}").get_json()["rolls"]}
        self.db_id = self.client.get("/api/rewind/config").get_json()["db_id"]

    def epc(self, roll, label):
        from generators import generate_epc
        return generate_epc(self.upc, self.rolls[roll]["serial_start"] + label - 1)

    def body(self, uid, label, to=None, roll=1, who="Dana", **kw):
        body = {"uid": uid, "db_id": self.db_id, "roll_number": roll, "epc_from": self.epc(roll, label), "operator": who}
        if to:
            body["epc_to"] = self.epc(roll, to)
        return {**body, **kw}

    def post(self, body):
        return self.client.post(self.url + "/marks", json=body)

    def mark(self, *a, **kw):
        r = self.post(self.body(*a, **kw))
        assert r.status_code == 200, r.get_json()
        return r.get_json()

    def remove(self, uid, who="Dana"):
        return self.client.delete(f"{self.url}/marks/{uid}", json={"operator": who})

    def send(self, who="Dana"):
        return self.client.post(self.url + "/send", json={"operator": who})

    def requests(self):
        return self.client.get(self.url).get_json()["requests"]

    def sql(self, statement, *args):
        with self.jm.db.connect() as c:
            rows = [tuple(r) for r in c.execute(statement, args)]
            c.commit()
        return rows

    def rows(self):
        return (self.sql("SELECT COUNT(*) FROM reprint_requests")[0][0],
                self.sql("SELECT COUNT(*) FROM reprint_items")[0][0])

    def sent_lines(self):
        return [m for m, in self.sql("SELECT message FROM activity WHERE kind='reprint' ORDER BY id")]


def _refused(response, *words):
    body = response.get_json()
    assert response.status_code in (400, 409), (response.status_code, body)
    for w in words:
        assert w in body["error"], body
    assert body["error"]


def test_mark_one_and_range(jm):
    d = Desk(jm)
    start = d.rolls[1]["serial_start"]
    one = d.mark("u1", 40, reason="No read")
    assert one == {"uid": "u1", "roll_number": 1, "serial_from": start + 39, "serial_to": start + 39,
                   "label_from": 40, "label_to": 40, "reason": "No read", "warning": None}
    ranged = d.mark("u2", 10, to=4, reason="Other: " + "x" * 200)
    assert (ranged["label_from"], ranged["label_to"]) == (4, 10)
    assert (ranged["serial_from"], ranged["serial_to"]) == (start + 3, start + 9)
    assert ranged["reason"].startswith("Other: xxx") and len(ranged["reason"]) == 80
    assert d.mark("u3", 2, roll=3)["label_from"] == 2                 # label numbers are per roll
    assert d.mark("u4", 20)["reason"] is None
    (draft,) = d.requests()
    assert (draft["status"], draft["seq"], draft["labels"], draft["rolls"]) == ("draft", None, 10, [1, 3])
    assert (draft["created_by"], draft["files"], draft["error"], draft["rev"]) == ("Dana", [], None, 4)
    assert draft["items"][0] == one and draft["items"][1] == ranged
    assert d.sent_lines() == []                                       # a mark logs nothing
    # A roll of a job on hold or already complete can still be marked.
    d.sql("UPDATE jobs SET status='On Hold' WHERE id=?", d.id)
    d.mark("u5", 30)
    d.sql("UPDATE jobs SET status='Complete' WHERE id=?", d.id)
    d.mark("u6", 31)
    assert all(r["can_mark"] is True for r in d.client.get(f"/api/rewind/jobs/{d.id}").get_json()["rolls"])


def test_same_uid_once(jm):
    d = Desk(jm)
    d.mark("lee", 5, who="Lee")
    body = d.body("u1", 4, to=6)
    first = d.post(body).get_json()
    assert "Lee" in first["warning"]
    again = d.post(body)
    assert again.status_code == 200 and again.get_json() == first
    assert d.rows() == (2, 2)
    assert d.send().status_code == 200
    # Whoever retries it, and whatever else is now wrong, a known uid gets its first answer back.
    retry = d.post({"uid": "u1", "operator": "", "db_id": "another", "epc_from": "junk"})
    assert retry.status_code == 200 and retry.get_json() == first
    d.sql("UPDATE jobs SET status='Cancelled' WHERE id=?", d.id)
    assert d.post(body).get_json() == first
    assert d.rows() == (2, 2)
    other = Desk(jm, 2)
    _refused(other.post(other.body("u1", 1)), "different job")
    _refused(d.post({**body, "uid": ""}))
    assert d.rows() == (2, 2)


def test_refusals(jm):
    d, other = Desk(jm), Desk(jm, 2)
    d.mark("have", 10, to=12)
    before = d.rows()

    def no(body, *words):
        _refused(d.post(body), *words)
        assert d.rows() == before, body

    good = d.body("new", 1)
    no({**good, "epc_from": d.epc(2, 40)}, "Label 40", "roll 2")             # tag from another roll
    no({**good, "epc_from": other.epc(1, 1)}, "different job")
    no({**good, "epc_from": d.epc(1, 90_000)})                               # not issued
    no({**good, "epc_from": "E28011700000020A12345678"}, "TID")
    no({**good, "epc_from": ""})
    no({**good, "epc_from": "T1"})                                           # a job ticket is not a label
    no({**good, "epc_to": d.epc(2, 1)}, "roll 2")                            # range ends on two rolls
    no(d.body("new", 11), "already")                                         # label already in own draft
    no(d.body("new", 12, to=15), "already")                                  # overlapping range
    no(d.body("new", 9, to=13, who="DANA"), "already")                       # names match without case
    no({**good, "reason": "Torn"}, "reason")
    no({**good, "operator": "  "}, "name")
    no({**good, "db_id": "another"}, "database")
    no({k: v for k, v in good.items() if k != "db_id"}, "database")
    no({**good, "roll_number": 99})
    no({**good, "roll_number": "one"})
    _refused(d.send("  "), "name")
    _refused(d.remove("have", ""), "name")
    _refused(d.remove("have", "Lee"), "your draft")                          # own draft only

    d.sql("UPDATE job_rolls SET quantity=quantity+1 WHERE job_id=? AND roll_number=1", d.id)
    assert [r["can_mark"] for r in d.client.get(f"/api/rewind/jobs/{d.id}").get_json()["rolls"]][:2] == [False, True]
    no(good, "can't be marked")
    d.sql("UPDATE job_rolls SET quantity=quantity-1 WHERE job_id=? AND roll_number=1", d.id)

    for column, value, word in (("archived_at", "2026-12-22 10:00:00", "archived"), ("status", "Cancelled", "cancelled")):
        was = d.sql(f"SELECT {column} FROM jobs WHERE id=?", d.id)[0][0]
        d.sql(f"UPDATE jobs SET {column}=? WHERE id=?", value, d.id)
        no(good, word)
        _refused(d.remove("have"), word)
        _refused(d.send(), word)
        d.sql(f"UPDATE jobs SET {column}=? WHERE id=?", was, d.id)
    assert d.requests()[0]["status"] == "draft"

    res, code = jm.app.create_job({"customer": "GO2", "title": "Tags", "job_ticket": "G1", "job_type": "special",
                                   "data_sheet": "go2_rand", "quantity": 10, "lpr": 50})
    assert code == 201, res
    go2 = res["job"]["id"]
    rolls = d.client.get(f"/api/rewind/jobs/{go2}").get_json()["rolls"]
    assert rolls and not any(r["can_mark"] for r in rolls)
    _refused(d.client.post(f"/api/jobs/{go2}/reprints/marks", json=good), "can't be marked")
    _refused(d.client.post("/api/jobs/9999/reprints/marks", json=good), "not found")
    assert d.client.get("/api/jobs/9999/reprints").status_code == 404
    assert d.rows() == before


def test_removing_a_mark_the_server_never_saw(jm):
    """The device may have sent it without getting a reply, and the add can still be on its way."""
    d, other = Desk(jm), Desk(jm, 2)
    assert d.remove("late").get_json() == {"success": True}
    assert d.remove("late").status_code == 200                               # asked twice
    late = d.post(d.body("late", 5))
    _refused(late, "This mark was removed.")
    assert late.get_json()["dropped"] is True
    _refused(other.post(other.body("late", 5)), "removed")
    assert d.rows() == (0, 0)
    assert d.sql("SELECT uid, job_id, reason FROM reprint_dropped") == [("late", d.id, "removed")]
    _refused(other.remove("late"), "your draft")                             # known, but on another job


def test_removing_what_is_not_yours_is_still_refused(jm):
    d, other = Desk(jm), Desk(jm, 2)
    d.mark("lee", 1, who="Lee")
    d.mark("sent", 2)
    assert d.send().status_code == 200
    other.mark("other", 3)
    for uid in ("lee", "sent", "other"):
        _refused(d.remove(uid), "your draft")
    for uid in ("a_b", "x" * 65, "%C3%A91"):
        assert d.remove(uid).status_code == 400, uid
    _refused(d.client.delete("/api/jobs/9999/reprints/marks/new", json={"operator": "Dana"}), "not found")
    for column, value in (("archived_at", "2026-12-22 10:00:00"), ("status", "Cancelled")):
        was = d.sql(f"SELECT {column} FROM jobs WHERE id=?", d.id)[0][0]
        d.sql(f"UPDATE jobs SET {column}=? WHERE id=?", value, d.id)
        _refused(d.remove("new"), value.lower() if column == "status" else "archived")
        d.sql(f"UPDATE jobs SET {column}=? WHERE id=?", was, d.id)
    assert d.sql("SELECT COUNT(*) FROM reprint_dropped") == [(0,)]
    assert d.rows()[1] == 3


def test_warns_when_elsewhere(jm):
    d = Desk(jm)
    assert d.mark("l1", 10, to=20, who="Lee")["warning"] is None
    assert "Lee's draft" in d.mark("d1", 20, to=22)["warning"]               # accepted, with a warning
    assert d.mark("d2", 10, roll=2)["warning"] is None                       # same label number, other roll
    assert d.send("Lee").status_code == 200
    d.remove("d1")
    for n, status in enumerate(("building", "ready", "failed")):
        d.sql("UPDATE reprint_requests SET status=? WHERE seq=1", status)
        warning = d.mark(f"w{n}", 11 + n)["warning"]
        assert "Reprint 1" in warning and "draft" not in warning, status
    d.sql("UPDATE reprint_requests SET status='printed' WHERE seq=1")
    assert d.mark("p1", 15)["warning"] is None


def test_two_rewinders(jm):
    d = Desk(jm)
    d.mark("d1", 1)
    d.mark("l1", 2, who="Lee")
    sent = d.send("dana")                                                    # the name is matched without case
    assert sent.status_code == 200, sent.get_json()
    sent = sent.get_json()
    assert (sent["seq"], sent["status"], sent["sent_by"], sent["created_by"]) == (1, "building", "dana", "Dana")
    assert [i["uid"] for i in sent["items"]] == ["d1"] and sent["sent_at"]
    lee, dana = d.requests()                                                 # newest first
    assert (lee["created_by"], lee["status"], lee["seq"], lee["labels"]) == ("Lee", "draft", None, 1)
    assert dana == sent
    d.mark("d2", 3)                                                          # a new draft after Send
    assert d.send("Lee").get_json()["seq"] == 2
    assert [(r["seq"], r["status"]) for r in d.requests()] == [(None, "draft"), (2, "building"), (1, "building")]


def test_send_twice(jm):
    d = Desk(jm)
    _refused(d.send(), "Nothing to send.")                                   # no draft yet
    d.mark("gone", 1)
    assert d.remove("gone", "dana").status_code == 200
    (draft,) = d.requests()
    assert (draft["status"], draft["items"], draft["labels"], draft["rev"]) == ("draft", [], 0, 2)
    _refused(d.send(), "Nothing to send.")                                   # an empty draft
    assert d.sent_lines() == []
    d.mark("a", 4, to=10, roll=3)
    d.mark("b", 1, roll=7)
    d.mark("c", 2, roll=3)
    assert d.send().status_code == 200
    _refused(d.send(), "Nothing to send.")
    assert [r["status"] for r in d.requests()] == ["building"]
    job = jm.app.job_label(d.client.get(f"/api/jobs/{d.id}").get_json()["job"])
    assert d.sent_lines() == [f"{job}: Reprint 1 sent, 9 labels from rolls 3, 7"]
    d.mark("e", 30)
    assert d.send().status_code == 200
    assert d.sent_lines()[1] == f"{job}: Reprint 2 sent, 1 label from roll 1"


def test_no_serials_taken(jm):
    d = Desk(jm)

    def serials():
        return jm.SS.used_ranges(d.upc), d.sql("SELECT * FROM serial_allocations ORDER BY id")

    before = serials()
    d.mark("u1", 1, to=50)
    assert d.send().status_code == 200
    assert serials() == before


def test_stamp_changes(jm):
    d = Desk(jm)

    def stamp():
        return d.client.get("/api/stamp").get_json()["stamp"]

    seen = [stamp()]
    d.mark("u1", 1)
    seen.append(stamp())
    d.mark("u2", 2)
    seen.append(stamp())
    d.remove("u1")                                                           # not the newest item
    seen.append(stamp())
    d.sql("DELETE FROM activity WHERE kind='reprint'")
    assert d.send().status_code == 200
    d.sql("DELETE FROM activity WHERE kind='reprint'")                       # the marks alone must move the stamp
    seen.append(stamp())
    assert len(set(seen)) == len(seen), seen


def test_tags_are_checked_without_the_write_lock(jm, monkeypatch):
    """Reading the share or the serial registry can be slow, and must not hold up other writers."""
    d = Desk(jm)
    res, code = jm.app.create_job({"customer": "GO2", "title": "Tags", "job_ticket": "G1", "job_type": "special",
                                   "data_sheet": "go2_rand", "quantity": 10, "lpr": 50})
    assert code == 201, res
    free = []

    def watched(real):
        def call(*a, **kw):
            with jm.db.connect() as c:
                c.execute("PRAGMA busy_timeout=0")
                try:
                    c.execute("BEGIN IMMEDIATE")
                    c.rollback()
                    free.append(real.__name__)
                except sqlite3.OperationalError:
                    free.append("LOCKED in " + real.__name__)
            return real(*a, **kw)
        return call

    monkeypatch.setattr(jm.app, "read_go2_epcs", watched(jm.app.read_go2_epcs))
    monkeypatch.setattr(jm.app.SS, "check_range", watched(jm.app.SS.check_range))
    _refused(d.post(d.body("u1", 1, epc_from="E2004" + "A" * 19)))           # looked for in the GO2 sheets
    _refused(d.post(d.body("u2", 1, epc_from=d.epc(1, 90_000))))             # looked for in the registry
    assert free == ["read_go2_epcs", "check_range"]


def test_roll_changed_after_the_tag_was_checked(jm, monkeypatch):
    d = Desk(jm)
    real, calls = jm.app._lookup, []

    def then_the_roll_moves(*a, **kw):
        hit = real(*a, **kw)
        calls.append(1)
        if len(calls) == 2:                                   # after the last tag, before the lock
            d.sql("UPDATE job_rolls SET serial_start=serial_start+1000, serial_end=serial_end+1000 "
                  "WHERE job_id=? AND roll_number=1", d.id)
        return hit

    monkeypatch.setattr(jm.app, "_lookup", then_the_roll_moves)
    _refused(d.post(d.body("u1", 1)), "changed")
    assert d.rows() == (0, 0)


def test_refused_mark_makes_no_rolls(jm):
    d = Desk(jm)
    good = d.body("u1", 1)
    d.sql("DELETE FROM job_rolls WHERE job_id=?", d.id)
    _refused(d.post({**good, "operator": ""}), "name")
    _refused(d.post({**good, "db_id": "another"}), "database")
    d.sql("UPDATE jobs SET status='Cancelled' WHERE id=?", d.id)
    _refused(d.post(good), "cancelled")
    assert d.sql("SELECT COUNT(*) FROM job_rolls WHERE job_id=?", d.id) == [(0,)]


def test_uid_shape(jm):
    d = Desk(jm)
    for uid in ("", "a b", "a/b", "a_b", "é1", "x" * 65):
        r = d.post(d.body(uid, 1))
        assert r.status_code == 400 and r.get_json()["error"], uid
    assert d.rows() == (0, 0)
    d.mark(str(uuid.uuid4()), 1)
    d.mark("x" * 64, 2)


def test_accented_names_share_one_draft(jm):
    d = Desk(jm)
    d.mark("u1", 1, who="José")
    _refused(d.post(d.body("u2", 1, who="JOSÉ")), "already")
    d.mark("u3", 2, who="JOSÉ")
    assert d.rows() == (1, 2)
    assert d.remove("u1", "josé").status_code == 200
    assert d.send("JOSÉ").status_code == 200


def test_can_mark_needs_every_condition(jm):
    can_mark = jm.app.REPRINTS.can_mark
    job = {"job_type": "standard", "upc": "081000000001", "data_sheet": None}
    roll = {"serial_start": 101, "serial_end": 150, "quantity": 50}
    assert can_mark(job, roll) is True
    for change in ({"job_type": "special"}, {"upc": None}, {"upc": ""}, {"data_sheet": "cdo"}):
        assert can_mark({**job, **change}, roll) is False, change
    for change in ({"serial_start": None}, {"serial_end": None}, {"quantity": 49}, {"quantity": 51}):
        assert can_mark(job, {**roll, **change}) is False, change


# ── the background worker, Printed and Retry ─────────────────────────────────
def _sent(d, *marks, who="Dana"):
    """Mark (roll, label) pairs and Send them. Returns the request as it is now."""
    for roll, label in marks:
        d.mark(f"{who}-{roll}-{label}", label, roll=roll, who=who)
    r = d.send(who)
    assert r.status_code == 200, r.get_json()
    return r.get_json()


def _now(d, rid):
    return next(r for r in d.requests() if r["id"] == rid)


def _folder(d):
    return d.sql("SELECT folder_path FROM jobs WHERE id=?", d.id)[0][0]


def _on_disk(d):
    out = os.path.join(_folder(d), "Reprints")
    return sorted(os.path.join(out, n) for n in os.listdir(out)) if os.path.isdir(out) else []


def _epcs(path):
    with closing(load_workbook(path)) as wb:
        rows = [list(r) for r in wb.worksheets[0].iter_rows(values_only=True)]
    col = next(i for i, h in enumerate(rows[0]) if "EPC" in str(h).upper())
    return [r[col] for r in rows[1:]]


def _post(d, rid, action, who="Pat"):
    return d.client.post(f"/api/reprints/{rid}/{action}", json={"operator": who})


def _job_name(d):
    return d.jm.app.job_label(d.client.get(f"/api/jobs/{d.id}").get_json()["job"])


def test_build_ready(jm):
    before = set(threading.enumerate())
    jm.load()
    assert "reprint-worker" not in [t.name for t in set(threading.enumerate()) - before]    # importing starts nothing
    d = Desk(jm)
    jm.app._reprint_wake.clear()
    sent = _sent(d, (2, 7), (1, 9), (1, 3))
    assert jm.app._reprint_wake.is_set()                              # Send wakes the worker
    serial = d.rolls[1]["serial_start"] + 8                           # label 9 of roll 1, marked a second time
    d.sql("INSERT INTO reprint_items (request_id, uid, roll_number, serial_from, serial_to, marked_by, marked_at) "
          "VALUES (?, 'twice', 1, ?, ?, 'Dana', '2026-12-22 10:00:00')", sent["id"], serial, serial)
    assert jm.app.build_reprints() == 1
    ready = _now(d, sent["id"])
    assert (ready["status"], ready["error"]) == ("ready", None) and ready["rev"] > sent["rev"]
    assert ready["files"] == _on_disk(d) and len(ready["files"]) == 1
    assert os.path.basename(ready["files"][0]) == "Reprint 1 - rolls 1, 2.xlsx"
    assert _epcs(ready["files"][0]) == [d.epc(1, 3), d.epc(1, 9), d.epc(2, 7)]
    assert d.sent_lines()[1:] == [f"{_job_name(d)}: Reprint 1 ready, 3 labels"]
    assert jm.app.build_reprints() == 0 and len(d.sent_lines()) == 2


def test_build_failed_then_retry(jm):
    d = Desk(jm)
    rid = _sent(d, (1, 1))["id"]
    folder = _folder(d)
    os.rename(folder, folder + " away")
    assert jm.app.build_reprints() == 1
    failed = _now(d, rid)
    assert (failed["status"], failed["files"]) == ("failed", []) and "Data folder" in failed["error"]
    line = f"{_job_name(d)}: Reprint 1 failed. {failed['error']}"
    assert d.sent_lines()[1:] == [line]
    # Queued again without a Retry, the same reason is not logged twice.
    d.sql("UPDATE reprint_requests SET status='building', rev=rev+1 WHERE id=?", rid)
    assert _now(d, rid)["error"] is None
    assert jm.app.build_reprints() == 1 and d.sent_lines()[1:] == [line]
    # After a Retry it is.
    jm.app._reprint_wake.clear()
    r = _post(d, rid, "retry")
    assert r.status_code == 200 and (r.get_json()["status"], r.get_json()["error"]) == ("building", None)
    assert jm.app._reprint_wake.is_set() and d.sent_lines()[1:] == [line]      # Retry logs nothing
    assert jm.app.build_reprints() == 1 and d.sent_lines()[1:] == [line, line]
    os.rename(folder + " away", folder)
    assert _post(d, rid, "retry").status_code == 200
    assert jm.app.build_reprints() == 1
    assert _now(d, rid)["status"] == "ready" and _epcs(_on_disk(d)[0]) == [d.epc(1, 1)]


def test_restart_while_building(jm, monkeypatch):
    d = Desk(jm)
    rid = _sent(d, (1, 2))["id"]
    jm.load()                                                        # the app starts again
    d.client = jm.app.app.test_client()
    assert _now(d, rid)["status"] == "building"
    assert jm.app.build_reprints() == 1
    assert _now(d, rid)["status"] == "ready"

    # The worker thread does the same by itself.
    rid, real = _sent(d, (1, 3))["id"], jm.app.build_reprints

    def one_pass():
        real()
        raise SystemExit                                             # ends the thread

    monkeypatch.setattr(jm.app, "build_reprints", one_pass)
    monkeypatch.setattr(threading, "excepthook", lambda args: None)
    made = []

    class Kept(threading.Thread):                                    # holds on to it, however fast it ends
        def __init__(self, *args, **kwargs):
            super().__init__(*args, **kwargs)
            made.append(self)

    monkeypatch.setattr(threading, "Thread", Kept)
    jm.app.start_reprint_worker()
    (worker,) = made
    assert worker.name == "reprint-worker"
    worker.join(30)
    assert not worker.is_alive() and _now(d, rid)["status"] == "ready"


def test_error_after_the_save_keeps_the_files(jm, monkeypatch):
    d = Desk(jm)
    rid = _sent(d, (1, 2))["id"]
    real, raised = jm.app.DB.connect, []

    @contextmanager
    def fails_once_saved():
        with real() as conn:
            yield conn
        with real() as conn:
            status = conn.execute("SELECT status FROM reprint_requests WHERE id=?", (rid,)).fetchone()[0]
        if status == "ready" and not raised:                         # the commit went through
            raised.append(True)
            raise OSError("closing the database failed")

    monkeypatch.setattr(jm.app.DB, "connect", fails_once_saved)
    jm.app.build_reprints()
    ready = _now(d, rid)
    assert raised and ready["status"] == "ready"
    assert ready["files"] and ready["files"] == _on_disk(d)


def test_changed_during_build(jm, monkeypatch):
    d = Desk(jm)
    sent = _sent(d, (1, 4), (2, 5))
    real, made = jm.app.REPRINT_FILE.build, []

    def then_roll_2_is_reset(*a):
        made.append(real(*a))
        if len(made) == 1:
            d.sql("DELETE FROM reprint_items WHERE request_id=? AND roll_number=2", sent["id"])
            d.sql("UPDATE reprint_requests SET rev=rev+1 WHERE id=?", sent["id"])
        return made[-1]

    monkeypatch.setattr(jm.app.REPRINT_FILE, "build", then_roll_2_is_reset)
    assert jm.app.build_reprints() == 1 and len(made) == 2
    ready = _now(d, sent["id"])
    assert ready["status"] == "ready" and ready["files"] == made[1] == _on_disk(d)
    assert _epcs(ready["files"][0]) == [d.epc(1, 4)]
    assert len(d.sent_lines()) == 2


def test_deleted_during_build(jm, monkeypatch):
    d = Desk(jm)
    _sent(d, (1, 4))
    folder, real = _folder(d), jm.app.REPRINT_FILE.build

    def then_the_job_is_deleted(*a):
        out = real(*a)
        assert d.client.delete(f"/api/jobs/{d.id}").status_code == 200
        return out

    monkeypatch.setattr(jm.app.REPRINT_FILE, "build", then_the_job_is_deleted)
    assert jm.app.build_reprints() == 0
    assert os.listdir(os.path.join(folder, "Reprints")) == [] and d.rows() == (0, 0)


def test_one_bad_request_does_not_stop_others(jm, monkeypatch, capsys):
    d = Desk(jm)
    first, second = _sent(d, (1, 1))["id"], _sent(d, (1, 2), who="Lee")["id"]
    real = jm.app.REPRINT_FILE.build

    def broken(job_dir, seq, *a):
        if seq == 1:
            raise RuntimeError("boom " * 100)
        return real(job_dir, seq, *a)

    monkeypatch.setattr(jm.app.REPRINT_FILE, "build", broken)
    assert jm.app.build_reprints() == 2
    bad = _now(d, first)
    assert bad["status"] == "failed" and len(bad["error"]) == 300
    assert bad["error"].startswith("Could not build the reprint file: boom")
    assert _now(d, second)["status"] == "ready"
    assert "Traceback" in capsys.readouterr().err


def test_old_files_on_rebuild(jm, monkeypatch):
    d = Desk(jm)
    rid = _sent(d, (1, 1), (2, 1))["id"]
    jm.app.build_reprints()
    (old,) = _on_disk(d)
    keep = os.path.join(_folder(d), "Data", os.listdir(os.path.join(_folder(d), "Data"))[0])

    def requeue(files):
        d.sql("UPDATE reprint_requests SET status='building', files=?, rev=rev+1 WHERE id=?", json.dumps(files), rid)

    # Roll 2 comes out, so the name changes. The old file is locked.
    d.sql("DELETE FROM reprint_items WHERE request_id=? AND roll_number=2", rid)
    requeue([old, keep])                                             # `keep` is outside Reprints
    real_remove = os.remove

    def locked(path, *a, **kw):
        if os.path.normcase(path) == os.path.normcase(old):
            raise PermissionError(13, "in use")
        real_remove(path, *a, **kw)

    monkeypatch.setattr(os, "remove", locked)
    assert jm.app.build_reprints() == 1
    failed = _now(d, rid)
    assert failed["status"] == "failed" and failed["files"] == []
    assert failed["error"] == f"Close {os.path.basename(old)}, then Retry."
    assert _on_disk(d) == [old] and os.path.exists(keep)
    assert d.sql("SELECT files FROM reprint_requests WHERE id=?", rid) == [(json.dumps([old]),)]

    monkeypatch.setattr(os, "remove", real_remove)
    assert _post(d, rid, "retry").status_code == 200
    jm.app.build_reprints()
    ready = _now(d, rid)
    assert ready["status"] == "ready" and ready["files"] == _on_disk(d) != [old] and len(ready["files"]) == 1

    # A rebuild that fails takes the out-of-date file away too.
    def refuses(*a):
        raise jm.app.REPRINT_FILE.ReprintFileError("No.")

    monkeypatch.setattr(jm.app.REPRINT_FILE, "build", refuses)
    requeue(ready["files"])
    jm.app.build_reprints()
    assert _now(d, rid)["error"] == "No." and _on_disk(d) == [] and os.path.exists(keep)


def test_printed(jm):
    d = Desk(jm)
    rid = _sent(d, (1, 1))["id"]
    d.mark("draft", 2)
    draft = d.requests()[0]["id"]
    _refused(_post(d, rid, "printed"), "still being built")
    _refused(_post(d, draft, "printed"), "sent")
    jm.app.build_reprints()
    _refused(_post(d, rid, "printed", "  "), "name")
    assert _post(d, 9999, "printed").status_code == 404
    for archived in (None, "2026-12-22 10:00:00"):
        d.sql("UPDATE jobs SET status='Cancelled', archived_at=? WHERE id=?", archived, d.id)
        _refused(_post(d, rid, "printed"), "cancelled")
        assert _now(d, rid)["status"] == "ready" and len(d.sent_lines()) == 2
    d.sql("UPDATE jobs SET status='Pending' WHERE id=?", d.id)       # archived only: the paper may be done late
    r = _post(d, rid, "printed")
    assert r.status_code == 200, r.get_json()
    done = r.get_json()
    assert (done["status"], done["printed_by"]) == ("printed", "Pat") and done["printed_at"] and done["files"]
    again = _post(d, rid, "printed", "Sam")
    assert again.status_code == 200 and again.get_json() == done
    assert d.sent_lines()[2:] == [f"{_job_name(d)}: Reprint 1 printed"]


def test_printed_only_as_shown(jm, monkeypatch):
    """The page sends the rev it showed, so a file that changed since is looked at before it is marked printed."""
    d = Desk(jm)
    rid = _sent(d, (1, 1), (2, 1))["id"]
    jm.app.build_reprints()
    shown = _now(d, rid)["rev"]

    def printed(who="Pat", **kw):
        return d.client.post(f"/api/reprints/{rid}/printed", json={"operator": who, **kw})

    changed = "This reprint changed since you opened it. Check the file before you mark it printed."
    roll = d.client.post(f"/api/jobs/{d.id}/rolls/2", json={"status": "pending", "operator": "Sam", "reprints_ok": 1})
    assert roll.status_code == 200, roll.get_json()
    r = printed(rev=shown)                                            # its file is being built again
    assert (r.status_code, r.get_json()["error"]) == (409, changed)
    jm.app.build_reprints()
    r = printed(rev=shown)                                            # and is ready, with other labels in it
    assert (r.status_code, r.get_json()["error"]) == (409, changed)
    assert _now(d, rid)["status"] == "ready"
    for bad in ("7", 1.5, True, [1]):
        r = printed(rev=bad)
        assert (r.status_code, r.get_json()["error"]) == (400, "rev must be a whole number")
    done = printed(rev=_now(d, rid)["rev"])
    assert done.status_code == 200 and done.get_json()["status"] == "printed"
    again = printed("Sam", rev=shown)                                 # already printed still succeeds
    assert again.status_code == 200 and again.get_json() == done.get_json()


def _lists(d):
    """reprints_waiting of the desk's job on the jobs list and on Roll tracking."""
    return [next(j["reprints_waiting"] for j in d.client.get(url).get_json()["jobs"] if j["id"] == d.id)
            for url in ("/api/jobs", "/api/floor")]


def test_waiting_count(jm):
    d, other = Desk(jm), Desk(jm, 2)
    assert _lists(d) == [0, 0]
    d.mark("draft", 1)
    with jm.db.connect() as c:
        _request(c, d.id, "Lee")                                      # an empty draft
        for status in ("printed", "cancelled"):
            _request(c, d.id, "Dana", status)
        c.commit()
    assert _lists(d) == [0, 0]
    for n, status in enumerate(("building", "ready", "failed"), 1):
        with jm.db.connect() as c:
            _request(c, d.id, "Dana", status)
            c.commit()
        assert _lists(d) == [n, n]
    assert _lists(other) == [0, 0]
    d.sql("UPDATE jobs SET status='Cancelled' WHERE id=?", d.id)      # nobody can clear them there
    jobs, floor = (d.client.get(url).get_json()["jobs"] for url in ("/api/jobs", "/api/floor"))
    assert [j["reprints_waiting"] for j in jobs if j["id"] == d.id] == [0]
    assert [j for j in floor if j["id"] == d.id] == []                # Roll tracking lists no cancelled jobs
    with jm.db.connect() as c:                                        # so its count is checked on the SQL both lists use
        assert c.execute(f"SELECT {jm.app.REPRINTS.waiting_count('j')} FROM jobs j WHERE id=?", (d.id,)).fetchone()[0] == 0


def test_job_shows_its_reprints(jm, monkeypatch):
    d = Desk(jm)
    url = f"/api/jobs/{d.id}"
    assert d.client.get(url).get_json()["reprints"] == []
    _sent(d, (1, 1))
    d.mark("draft", 2)
    full = d.requests()
    assert all("warning" in i for r in full for i in r["items"])      # the rewind page shows them
    # Without one overlap query per mark, which the job page has no use for.
    monkeypatch.setattr(jm.app.REPRINTS, "_warning", lambda *a: pytest.fail("looked for overlaps"))
    draft, sent = shown = d.client.get(url).get_json()["reprints"]
    assert shown == [{**r, "items": [{k: v for k, v in i.items() if k != "warning"} for i in r["items"]]} for r in full]
    assert (draft["status"], draft["labels"], sent["status"], sent["files"]) == ("draft", 1, "building", [])
    jm.app.build_reprints()
    assert d.client.get(url).get_json()["reprints"][1]["files"] == _on_disk(d)


def test_retry_only_failed(jm):
    d = Desk(jm)
    rid = _sent(d, (1, 1))["id"]
    assert _post(d, 9999, "retry").status_code == 404
    _refused(_post(d, rid, "retry", ""), "name")

    def at(status):
        d.sql("UPDATE reprint_requests SET status=? WHERE id=?", status, rid)
        return _post(d, rid, "retry")

    for status in ("building", "ready"):                              # nothing to do
        r = at(status)
        assert r.status_code == 200 and r.get_json()["status"] == status
        assert d.sql("SELECT status, rev FROM reprint_requests WHERE id=?", rid)[0] == (status, r.get_json()["rev"])
    for status, word in (("printed", "printed"), ("cancelled", "cancelled"), ("draft", "sent")):
        _refused(at(status), word)
    for column, value, word in (("archived_at", "2026-12-22 10:00:00", "archived"), ("status", "Cancelled", "cancelled")):
        d.sql(f"UPDATE jobs SET {column}=? WHERE id=?", value, d.id)
        _refused(at("failed"), word)
        assert d.sql("SELECT status FROM reprint_requests WHERE id=?", rid) == [("failed",)]
        d.sql(f"UPDATE jobs SET {column}=? WHERE id=?", None if column == "archived_at" else "Pending", d.id)
    assert len(d.sent_lines()) == 1


def test_save_error_leaves_no_unrecorded_file(jm, monkeypatch):
    d = Desk(jm)
    rid = _sent(d, (1, 1))["id"]
    real, calls = jm.app.log_activity, []

    def fails_once(*a, **kw):
        calls.append(1)
        if len(calls) == 1:
            raise sqlite3.OperationalError("database is locked")
        return real(*a, **kw)

    monkeypatch.setattr(jm.app, "log_activity", fails_once)
    assert jm.app.build_reprints() == 0
    assert _on_disk(d) == [] and _now(d, rid)["status"] == "building"
    assert jm.app.build_reprints() == 1
    assert _now(d, rid)["files"] == _on_disk(d) and len(_on_disk(d)) == 1


@pytest.mark.parametrize("how", ["deleted", "save fails"])
def test_file_that_cannot_be_removed_is_named(jm, monkeypatch, capsys, how):
    d = Desk(jm)
    _sent(d, (1, 1))
    real, made = jm.app.REPRINT_FILE.build, []

    def build(*a):
        made.extend(real(*a))
        if how == "deleted":
            assert d.client.delete(f"/api/jobs/{d.id}").status_code == 200
        return made

    real_remove = os.remove

    def locked(path, *a, **kw):
        if os.path.basename(path).startswith("Reprint "):            # openpyxl removes temporary files of its own
            raise PermissionError(13, "in use")
        real_remove(path, *a, **kw)

    def broken(*a, **kw):
        raise sqlite3.OperationalError("database is locked")

    monkeypatch.setattr(jm.app.REPRINT_FILE, "build", build)
    if how == "save fails":
        monkeypatch.setattr(jm.app, "log_activity", broken)
    capsys.readouterr()
    with monkeypatch.context() as m:
        m.setattr(os, "remove", locked)
        assert jm.app.build_reprints() == 0
    assert f"[REPRINT] could not remove {made[0]}" in capsys.readouterr().out


def test_same_name_rebuild(jm):
    d = Desk(jm)
    rid = _sent(d, (1, 1), (1, 2))["id"]
    jm.app.build_reprints()
    (first,) = _on_disk(d)
    d.sql("DELETE FROM reprint_items WHERE request_id=? AND uid='Dana-1-1'", rid)
    d.sql("UPDATE reprint_requests SET status='building', rev=rev+1 WHERE id=?", rid)
    assert jm.app.build_reprints() == 1
    ready = _now(d, rid)
    assert ready["status"] == "ready" and ready["files"] == _on_disk(d) == [first]
    assert _epcs(first) == [d.epc(1, 2)]


def test_work_without_the_job(jm):
    d = Desk(jm)
    rid = _sent(d, (1, 1))["id"]
    with jm.db.connect() as c:
        c.execute("PRAGMA foreign_keys=OFF")                         # leaves the request behind
        c.execute("DELETE FROM jobs WHERE id=?", (d.id,))
        assert jm.app.REPRINTS.work(c, rid) is None


def test_reprints_folder_out_of_reach(jm, monkeypatch):
    d = Desk(jm)
    rid = _sent(d, (1, 1), (2, 1))["id"]
    jm.app.build_reprints()
    home = os.path.join(_folder(d), "Reprints")
    d.sql("DELETE FROM reprint_items WHERE request_id=? AND roll_number=2", rid)    # so the name changes
    d.sql("UPDATE reprint_requests SET status='building', rev=rev+1 WHERE id=?", rid)
    real_build, real_remove, real_isdir = jm.app.REPRINT_FILE.build, os.remove, os.path.isdir
    gone = []

    def then_the_share_drops(*a):
        out = real_build(*a)
        gone.append(1)
        return out

    def remove(path, *a, **kw):
        if gone:
            raise OSError("The network path was not found")
        real_remove(path, *a, **kw)

    def isdir(path):
        return False if gone and os.path.normcase(path) == os.path.normcase(home) else real_isdir(path)

    with monkeypatch.context() as m:
        m.setattr(jm.app.REPRINT_FILE, "build", then_the_share_drops)
        m.setattr(os, "remove", remove)
        m.setattr(os.path, "isdir", isdir)
        assert jm.app.build_reprints() == 1
    failed = _now(d, rid)
    assert failed["status"] == "failed"
    assert os.path.normcase(failed["error"]) == os.path.normcase(f"Can't reach the Reprints folder: {home}")

"""The copy of the open jobs for when the app is down (jobmanager/downtime.py)."""
import json
import os
import re
import subprocess
import time
from datetime import datetime

import pytest

from test_front_end import find_node

HERE = os.path.dirname(os.path.abspath(__file__))


def _save(jm, folder=None, **k):
    a = jm.app
    return a.DOWN.save(a.DB.connect, a._downtime_page, folder or jm.customers, a.explain, **k)


def _page(jm):
    with open(os.path.join(jm.customers, jm.app.DOWN.FILE_NAME), encoding="utf-8") as fh:
        return fh.read()


def _sql(jm, *statements):
    with jm.app.DB.connect() as conn:
        for sql, args in statements:
            conn.execute(sql, args)
        conn.commit()


def _ids(jm, now=None):
    with jm.app.DB.connect() as conn:
        return jm.app.DOWN.jobs(conn, now or datetime.now())


def test_has_what_is_needed_to_keep_working(jm):
    j = jm.job(1, qty=200, ticket="40133")["job"]
    _sql(jm, ("UPDATE jobs SET status='In Progress', due_date='2026-01-05', template_path=? WHERE id=?", (r"Z:\Jobs\Print\label.btw", j["id"])),
         ("UPDATE job_rolls SET status='complete' WHERE job_id=? AND roll_number IN (1,2)", (j["id"],)),
         ("UPDATE job_rolls SET status='running', printer='Printer 2', started_by='Sam', started_at='2026-12-29 09:30:00' WHERE job_id=? AND roll_number=3", (j["id"],)),
         ("INSERT INTO job_notes (job_id, roll_number, author, body, important, created_at) VALUES (?,3,'Ann','Watch the ribbon',0,'2026-12-29')", (j["id"],)),
         ("INSERT INTO job_notes (job_id, author, body, important, created_at) VALUES (?,'Ann','Use the <new> core',1,'2026-12-29')", (j["id"],)))
    assert _save(jm, now=datetime(2026, 12, 29, 14, 5))
    html = _page(jm)
    for words in ("Copy saved Tue 12/29/2026 at 14:05", "40133", "Acme", "Late", "Running · Printer 2 · Sam · 12/29 09:30", "Watch the ribbon",
                  "2 of 5 rolls done", "(roll 1–2)", "101–150", r"Z:\Jobs\Print\label.btw", "Use the &lt;new&gt; core"):
        assert words in html, words
    assert j["folder_path"] in html
    assert "<new>" not in html


def test_needs_nothing_from_the_server(jm):
    jm.job(1)
    _save(jm)
    html = _page(jm)
    assert not re.findall(r"""(?:src|action)=|fetch\(|url\(|href="(?!#)""", html)


def test_only_open_jobs_and_priority_first(jm):
    ids = [jm.job(n)["job"]["id"] for n in range(1, 7)]
    _sql(jm, ("UPDATE jobs SET status='Complete' WHERE id=?", (ids[0],)), ("UPDATE jobs SET archived_at='2026-12-01' WHERE id=?", (ids[1],)),
         ("UPDATE jobs SET due_date='1/9/27' WHERE id=?", (ids[2],)), ("UPDATE jobs SET due_date='2027-01-08' WHERE id=?", (ids[3],)),
         ("UPDATE jobs SET status='In Progress' WHERE id=?", (ids[4],)), ("UPDATE jobs SET priority_rank=1 WHERE id=?", (ids[5],)))
    assert [j["id"] for j in _ids(jm)] == [ids[5], ids[4], ids[3], ids[2]]


def test_says_what_keeps_a_job_from_running(jm):
    a, b = jm.job(1)["job"]["id"], jm.job(2)["job"]["id"]
    _sql(jm, ("UPDATE jobs SET status='On Hold' WHERE id=?", (a,)), ("UPDATE jobs SET ready_state='open' WHERE id=?", (b,)),
         ("INSERT INTO job_holds (job_id, reason, waiting_on, note, held_at) VALUES (?,'Material','Lan','Back Monday','2026-12-28 10:00:00')", (a,)))
    stops = {j["id"]: j["stop"] for j in _ids(jm)}
    assert stops[a] == ["On hold: Material, waiting on Lan. Back Monday"]
    assert stops[b][0].startswith("Not ready to run. Still open: ") and "aterial" in stops[b][0]


def test_reads_only(jm):
    j = jm.job(1)["job"]
    _sql(jm, ("DELETE FROM job_rolls WHERE job_id=?", (j["id"],)))
    with jm.app.DB.connect() as conn:
        before = list(conn.iterdump())
    assert _save(jm)
    with jm.app.DB.connect() as conn:
        assert list(conn.iterdump()) == before
    assert "Use its printed roll sheet" in _page(jm)


def test_share_gone_keeps_the_last_copy_and_recovers(jm, monkeypatch):
    jm.job(1, ticket="OLD1")
    assert _save(jm)
    good, saved = _page(jm), jm.app.DOWN.state()["at"]
    gone = os.path.join(jm.root, "unplugged")
    assert not _save(jm, gone)
    st = jm.app.DOWN.state()
    assert st["error"] and st["at"] == saved and not os.path.exists(gone)      # the folder is not made

    def in_use(*a):
        raise PermissionError(13, "in use")
    with monkeypatch.context() as m:
        m.setattr(jm.app.DOWN.os, "replace", in_use)
        assert not _save(jm)
    assert _page(jm) == good
    assert [n for n in os.listdir(jm.customers) if n.endswith(".tmp")] == []
    assert _save(jm) and jm.app.DOWN.state()["error"] is None


def test_a_hanging_share_holds_nobody_up(jm, monkeypatch):
    jm.job(1)
    hung = []

    def hang(folder, html):
        hung.append(1)
        time.sleep(3)
        return "x"
    monkeypatch.setattr(jm.app.DOWN, "write", hang)
    jm.app.start_downtime_copy()
    end = time.time() + 2
    while not hung and time.time() < end:
        time.sleep(0.01)
    assert hung
    t = time.time()
    cl = jm.app.app.test_client()
    assert cl.get("/api/stamp").status_code == 200
    assert jm.job(2)["success"]                             # the database isn't held while the share is slow
    assert jm.app.host_stop.GATE.stop(0.5), "an update must not wait for the copy"
    assert time.time() - t < 2.5


def test_off_when_the_job_folders_are_not_shared(jm, monkeypatch):
    monkeypatch.setattr(jm.app, "Z_IS_DEFAULT", True)
    monkeypatch.setattr(jm.app.DOWN, "start", lambda *a: pytest.fail("no copy on this PC's own disk"))
    jm.app.start_downtime_copy()


def test_stamp_tells_the_screens_where_it_is(jm):
    cl = jm.app.app.test_client()
    assert cl.get("/api/stamp").get_json()["copy"]["at"] is None
    _save(jm)
    copy = cl.get("/api/stamp").get_json()["copy"]
    assert copy["path"] == os.path.join(jm.customers, jm.app.DOWN.FILE_NAME) and copy["at"] and copy["error"] is None


def test_no_open_jobs(jm):
    assert _save(jm)
    assert "There were no open jobs." in _page(jm)


@pytest.mark.parametrize("per", [None, 0, 100, 120, 500, 9999])
@pytest.mark.parametrize("adds", [[], [{"id": 7, "seq": 1}, {"id": 9, "seq": 2}]])
def test_record_ranges_are_the_ones_roll_tracking_shows(jm, per, adds):
    """An encoder types these into BarTender, so the copy and the screen must never differ."""
    rolls = [{"roll_number": n, "quantity": q, "addition_id": None} for n, q in enumerate((50, 150, 260, 40), 1)]
    rolls += [{"roll_number": 4 + n, "quantity": 130, "addition_id": a["id"]} for n, a in enumerate(adds * 2, 1)]
    job = {"qty_db": per}
    with open(os.path.join(HERE, "..", "templates", "index.html"), encoding="utf-8") as fh:
        js = re.search(r"function recSegs.*?(?=const recCopy)", fh.read(), re.S).group(0)
    script = f"""const fmt = n => Number(n).toLocaleString('en-US');{js}
      const m = recMap(...{json.dumps([job, rolls, adds])}), out = {{}};
      for (const n in m) out[n] = m[n].segs.map(s => (m[n].multi ? fileTag(s) + ': ' : '') + recText(s)).join(', ');
      console.log(JSON.stringify(out));"""
    shown = json.loads(subprocess.run([find_node(), "-e", script], capture_output=True, text=True, encoding="utf-8", check=True).stdout)
    assert {str(k): v for k, v in jm.app.DOWN.records(job, rolls, adds).items()} == shown


def test_spans(jm):
    assert jm.app.DOWN.spans([3, 1, 2, 7, 9, 10]) == "1–3, 7, 9–10"
    assert jm.app.DOWN.spans([]) == ""


# ---------------------------------------------------------------- rolls marked done on the page, sent in afterwards
def _mark(jm, j, roll, **k):
    with jm.app.DB.connect() as conn:
        r = conn.execute("SELECT * FROM job_rolls WHERE job_id=? AND roll_number=?", (j["id"], roll)).fetchone()
    return {"job": j["id"], "number": j["job_number"], "ticket": j["job_ticket"], "roll": roll, "quantity": r["quantity"],
            "first": r["serial_start"] or 0, "who": "Sam", "note": "", "at": "2036-12-29 14:20:00", **k}


def _send(jm, rolls, save=False):
    r = jm.app.app.test_client().post("/api/downtime/rolls", json={"rolls": rolls, "save": save})
    return r.status_code, r.get_json()


def _roll(jm, j, n):
    with jm.app.DB.connect() as conn:
        return dict(conn.execute("SELECT * FROM job_rolls WHERE job_id=? AND roll_number=?", (j["id"], n)).fetchone())


def test_marks_are_shown_first_then_saved_once(jm):
    j = jm.job(1, qty=200)["job"]
    rolls = [_mark(jm, j, 1), _mark(jm, j, 2, note="Core was loose")]
    code, d = _send(jm, rolls)
    assert code == 200 and [x["state"] for x in d["rolls"]] == ["new", "new"]
    assert _roll(jm, j, 1)["status"] == "pending"                               # looking changes nothing
    assert [x["state"] for x in _send(jm, rolls, True)[1]["rolls"]] == ["saved", "saved"]
    r = _roll(jm, j, 2)
    assert r["status"] == "complete" and r["completed_by"] == "Sam"
    with jm.app.DB.connect() as conn:
        notes = [n[0] for n in conn.execute("SELECT body FROM job_notes WHERE job_id=? ORDER BY id", (j["id"],))]
        logged = conn.execute("SELECT COUNT(*) FROM activity WHERE job_id=? AND kind='roll'", (j["id"],)).fetchone()[0]
    assert notes == ["Done 12/29 14:20 while Job Manager was down.", "Done 12/29 14:20 while Job Manager was down. Core was loose"]
    again = _send(jm, rolls, True)[1]["rolls"]                                  # pressed twice, or sent from a second PC
    assert [x["state"] for x in again] == ["done", "done"] and again[0]["text"] == "Already done, by Sam"
    with jm.app.DB.connect() as conn:
        assert conn.execute("SELECT COUNT(*) FROM activity WHERE job_id=? AND kind='roll'", (j["id"],)).fetchone()[0] == logged


def test_marks_that_no_longer_fit_are_refused(jm):
    a, b, c, d, e = (jm.job(n)["job"] for n in range(1, 6))
    rolls = [_mark(jm, a, 1), _mark(jm, b, 1), _mark(jm, c, 1), _mark(jm, d, 1), _mark(jm, e, 1, number="JOB-9999"),
             _mark(jm, a, 2, first=5), {**_mark(jm, a, 2), "roll": 99}]
    _sql(jm, ("UPDATE jobs SET archived_at='2026-12-29' WHERE id=?", (a["id"],)), ("UPDATE jobs SET status='Cancelled' WHERE id=?", (b["id"],)),
         ("UPDATE jobs SET ready_state='open' WHERE id=?", (c["id"],)),
         ("UPDATE job_rolls SET status='running', started_at='2036-12-30 08:00:00' WHERE job_id=?", (d["id"],)))
    got = _send(jm, rolls, True)[1]["rolls"]
    assert {x["state"] for x in got} == {"no"} and all(x["text"] for x in got), got
    for words, x in zip(("archived", "cancelled", "can't start yet", "Started again", "isn't in", "changed", "changed"), got):
        assert words in x["text"], x
    assert all(_roll(jm, j, 1)["status"] != "complete" for j in (a, b, c, d, e))


@pytest.mark.parametrize("bad", [None, [], "x", [1], [{}], [{"job": "1", "roll": 1}], [{"job": True}]])
def test_marks_that_cannot_be_read(jm, bad):
    code, d = _send(jm, bad, True)
    assert code == 400 and d["error"]
    j = jm.job(1)["job"]
    for change in ({"who": " "}, {"at": "soon"}, {"roll": -1}, {"quantity": 1.5}):
        assert _send(jm, [_mark(jm, j, 1), {**_mark(jm, j, 2), **change}], True)[0] == 400
    assert _roll(jm, j, 1)["status"] == "pending"                               # all or nothing when the link is damaged


def test_page_knows_which_rolls_made_it_in(jm):
    j = jm.job(1)["job"]
    _send(jm, [_mark(jm, j, 1)], True)
    _sql(jm, ("UPDATE jobs SET status='Complete' WHERE id=?", (j["id"],)))      # a closed job isn't on the list, but its marks still clear
    _save(jm)
    assert f'DONE_ROLLS = {{"{j["id"]}": [1]}}' in _page(jm)


def test_sends_to_this_pc_only(jm, monkeypatch):
    a = jm.app
    monkeypatch.setattr(a, "HOST", "0.0.0.0")
    monkeypatch.setattr(a, "_lan_ips", lambda: ["10.0.0.5", "10.0.0.9"])
    cl = a.app.test_client()
    assert a._app_address() == "http://10.0.0.5:5999"
    cl.get("/api/stamp", headers={"Host": "10.0.0.9:5999"}, environ_base={"REMOTE_ADDR": "10.0.0.20"})
    assert a._app_address() == "http://10.0.0.9:5999"
    cl.get("/api/stamp", headers={"Host": "evil.example:5999"}, environ_base={"REMOTE_ADDR": "10.0.0.20"})
    assert a._app_address() == "http://10.0.0.5:5999"

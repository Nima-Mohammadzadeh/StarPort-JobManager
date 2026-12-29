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

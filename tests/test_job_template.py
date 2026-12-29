"""Open jobs that still have an older copy of their template (job_template.py), and swapping in the new one."""
import io
import os
import time
from datetime import datetime

import pytest

NAME = "Acme_012345678905_2x3"


@pytest.fixture
def lib(jm, tmp_path):
    root = tmp_path / "Master Templates"
    root.mkdir()
    for n in (NAME, "Beta_NoUPC_4x2"):
        _write(root / f"{n}.btw", b"FIRST " + n.encode(), days=30)
    c = jm.app.app.test_client()
    assert c.post("/api/settings", json={"btw_template_dir": str(root)}).status_code == 200
    assert c.post("/api/templates/sync").get_json()["found"] == 2
    return c, root, {t["name"]: t["id"] for t in c.get("/api/templates?per=200").get_json()["templates"]}


def _write(path, data, days=0.0):
    path.write_bytes(data)
    t = time.time() - days * 86400
    os.utime(path, (t, t))


def _job(jm, lib, n=1, copied_days=10):
    """A job that got its copy some days ago."""
    c, _, ids = lib
    jid = jm.job(n)["job"]["id"]
    assert c.post(f"/api/jobs/{jid}/template", json={"template_id": ids[NAME]}).status_code == 200
    ts = datetime.fromtimestamp(time.time() - copied_days * 86400).strftime("%Y-%m-%d %H:%M:%S")
    _sql(jm, "UPDATE activity SET ts=? WHERE job_id=?", ts, jid)
    _sql(jm, "UPDATE jobs SET created_at=? WHERE id=?", ts, jid)
    return jid


def _sql(jm, q, *args):
    conn = jm.app.get_db(); conn.execute(q, args); conn.commit(); conn.close()


def _path(jm, jid):
    conn = jm.app.get_db()
    try:
        return conn.execute("SELECT template_path FROM jobs WHERE id=?", (jid,)).fetchone()[0]
    finally:
        conn.close()


def _replace(c, tid, data=b"SECOND"):
    r = c.post(f"/api/templates/{tid}/replace", data={"file": (io.BytesIO(data), "x.btw")}, content_type="multipart/form-data")
    assert r.status_code == 200
    return r.get_json()


def _lines(c):
    return [i for i in c.get("/api/attention").get_json()["items"] if i["kind"] == "template"]


def _look(jm, root):
    from jobmanager import job_template
    conn = jm.app.get_db()
    try:
        return job_template.look(conn, str(root))
    finally:
        conn.close()


def _warning(c, jid):
    return c.get(f"/api/jobs/{jid}").get_json()["job"]["old_template"]


def test_replacing_a_template_lists_the_open_jobs_that_copied_it(jm, lib):
    c, root, ids = lib
    a, b = _job(jm, lib, 1), _job(jm, lib, 2)
    done = _job(jm, lib, 3)
    _sql(jm, "UPDATE jobs SET status='Complete' WHERE id=?", done)
    assert _look(jm, root) and _lines(c) == [] and _warning(c, a) is None
    before = c.get("/api/stamp").get_json()["stamp"]
    assert _replace(c, ids[NAME])["old_jobs"] == 2
    assert {i["job_id"] for i in _lines(c)} == {a, b}
    assert _lines(c)[0]["action"] == {"type": "newtemplate", "edited": False} and NAME in _lines(c)[0]["detail"]
    assert c.get("/api/stamp").get_json()["stamp"] != before
    assert [j["id"] for j in c.get(f"/api/templates/{ids[NAME]}").get_json()["old_jobs"]] == [a, b]
    assert _warning(c, a)["started"] is False and _warning(c, done) is None


def test_the_new_one_is_swapped_in_and_the_old_copy_kept(jm, lib):
    c, root, ids = lib
    jid = _job(jm, lib)
    old = open(_path(jm, jid), "rb").read()
    _replace(c, ids[NAME])
    r = c.post(f"/api/jobs/{jid}/template/newest", json={})
    assert r.status_code == 200, r.get_json()
    path = _path(jm, jid)
    assert open(path, "rb").read() == b"SECOND" and old != b"SECOND"
    kept = os.path.join(os.path.dirname(path), "_Previous versions")
    assert [open(os.path.join(kept, f), "rb").read() for f in os.listdir(kept)] == [old]
    d = c.get(f"/api/jobs/{jid}").get_json()
    shown = next(f for f in d["files"] if f["folder"] == "Print/_Previous versions")
    assert c.get(f"/api/jobs/{jid}/file/{shown['path']}").data == old
    assert d["job"]["old_template"] is None and _lines(c) == []
    assert any("swapped in the new" in i["message"] for i in c.get("/api/activity").get_json()["items"])
    assert c.post(f"/api/jobs/{jid}/template/newest", json={}).status_code == 409       # pressed twice


@pytest.mark.parametrize("how", ["roll", "in progress", "held after it started", "checklist passed"])
def test_a_job_that_started_is_only_warned(jm, lib, how):
    c, root, ids = lib
    jid = _job(jm, lib)
    if how == "roll":
        _sql(jm, "UPDATE job_rolls SET status='running', started_at='2026-12-01 08:00:00' WHERE job_id=? AND roll_number=1", jid)
    elif how == "in progress":
        _sql(jm, "UPDATE jobs SET status='In Progress' WHERE id=?", jid)
    elif how == "checklist passed":
        _sql(jm, "UPDATE jobs SET ready_state='passed' WHERE id=?", jid)
    else:
        _sql(jm, "UPDATE jobs SET status='On Hold' WHERE id=?", jid)
    _replace(c, ids[NAME])
    line = _lines(c)[0]
    assert line["action"] == {"type": "open"} and "Has started" in line["text"]
    assert _warning(c, jid)["started"] is True
    before = open(_path(jm, jid), "rb").read()
    assert c.post(f"/api/jobs/{jid}/template/newest", json={"edited_ok": True}).status_code == 409
    assert open(_path(jm, jid), "rb").read() == before


def test_a_copy_edited_by_hand_is_said_and_asked_about(jm, lib):
    c, root, ids = lib
    jid = _job(jm, lib)
    with open(_path(jm, jid), "ab") as fh:
        fh.write(b" BIGGER BARCODE")
    assert _warning(c, jid) is None                         # nothing newer to swap in: an edit on purpose is no warning
    _replace(c, ids[NAME])
    assert _lines(c)[0]["action"]["edited"] is True and "edited by hand" in _lines(c)[0]["detail"]
    r = c.post(f"/api/jobs/{jid}/template/newest", json={})
    assert r.status_code == 409 and r.get_json()["edited"] is True
    assert b"BIGGER" in open(_path(jm, jid), "rb").read()
    assert c.post(f"/api/jobs/{jid}/template/newest", json={"edited_ok": True}).status_code == 200
    kept = os.path.join(os.path.dirname(_path(jm, jid)), "_Previous versions")
    assert any(b"BIGGER" in open(os.path.join(kept, f), "rb").read() for f in os.listdir(kept))


def test_a_copy_that_equals_a_replaced_version_was_not_edited(jm, lib):
    """Its date says otherwise when someone copies the file by hand, or when two clocks differ."""
    c, root, ids = lib
    jid = _job(jm, lib)
    os.utime(_path(jm, jid))
    _replace(c, ids[NAME])
    assert _lines(c)[0]["action"]["edited"] is False


def test_only_the_contents_count(jm, lib):
    c, root, ids = lib
    jid = _job(jm, lib)
    master = root / f"{NAME}.btw"
    os.utime(master)                                        # saved again with nothing changed
    assert _look(jm, root) and _lines(c) == []
    _write(master, b"EDITED IN BARTENDER")                  # changed on the share, not with Replace file
    assert _look(jm, root) and [i["job_id"] for i in _lines(c)] == [jid]
    master.unlink()
    assert _look(jm, root) and _lines(c) == []


def test_a_renamed_template_is_still_followed(jm, lib):
    c, root, ids = lib
    jid = _job(jm, lib)
    assert c.post(f"/api/templates/{ids[NAME]}/rename", json={"name": "Acme_012345678905_2x3_blue"}).status_code == 200
    _replace(c, ids[NAME])
    assert [i["job_id"] for i in _lines(c)] == [jid]
    old = _path(jm, jid)
    assert c.post(f"/api/jobs/{jid}/template/newest", json={}).status_code == 200
    assert _path(jm, jid).endswith("2x3_blue.btw") and not os.path.exists(old)
    assert _lines(c) == [] and _warning(c, jid) is None


def test_two_templates_with_one_name_are_not_guessed(jm, lib):
    c, root, ids = lib
    jid = _job(jm, lib)
    (root / "Archive").mkdir()
    _write(root / "Archive" / f"{NAME}.btw", b"ANOTHER", days=1)
    c.post("/api/templates/sync")
    _replace(c, ids[NAME])
    assert _lines(c) == [] and _warning(c, jid) is None


def test_keep_this_copy_until_the_template_changes_again(jm, lib):
    c, root, ids = lib
    jid = _job(jm, lib)
    _replace(c, ids[NAME])
    assert c.post("/api/attention/hide", json={"key": f"template:{jid}", "mode": "change", "who": "Dana"}).status_code == 200
    assert _lines(c) == [] and _warning(c, jid)["kept"] is True
    from jobmanager import job_template
    job_template._found.clear(); job_template._state["looked"] = False                  # the app was restarted
    assert _lines(c) == []
    assert _look(jm, root) and _lines(c) == [] and _warning(c, jid)["kept"] is True
    _replace(c, ids[NAME], b"THE THIRD ONE")
    assert [i["job_id"] for i in _lines(c)] == [jid] and _warning(c, jid)["kept"] is False


def test_an_unreachable_folder_keeps_the_last_answer(jm, lib, tmp_path):
    c, root, ids = lib
    jid = _job(jm, lib)
    _replace(c, ids[NAME])
    root.rename(tmp_path / "gone")
    assert _look(jm, root) is False
    assert [i["job_id"] for i in _lines(c)] == [jid] and _warning(c, jid)
    assert c.post(f"/api/jobs/{jid}/template/newest", json={}).status_code == 400       # nothing to copy from
    assert os.path.isfile(_path(jm, jid))


def test_a_failed_swap_leaves_the_job_as_it_was(jm, lib, monkeypatch):
    c, root, ids = lib
    jid = _job(jm, lib)
    before = open(_path(jm, jid), "rb").read()
    _replace(c, ids[NAME])
    from jobmanager import job_template
    real = os.replace

    def refuse(a, b):
        if str(a).endswith(".copying"):
            raise PermissionError("in use")
        return real(a, b)
    monkeypatch.setattr(job_template.os, "replace", refuse)
    r = c.post(f"/api/jobs/{jid}/template/newest", json={})
    assert r.status_code == 400 and "BarTender" in r.get_json()["error"]
    monkeypatch.undo()
    folder = os.path.dirname(_path(jm, jid))
    assert open(_path(jm, jid), "rb").read() == before
    assert not [f for f in os.listdir(folder) if f.endswith(".copying")] and os.listdir(os.path.join(folder, "_Previous versions")) == []


def test_adding_the_same_template_again_keeps_an_edited_copy(jm, lib):
    c, root, ids = lib
    jid = _job(jm, lib)
    with open(_path(jm, jid), "wb") as fh:
        fh.write(b"MY EDITS")
    assert c.post(f"/api/jobs/{jid}/template", json={"template_id": ids[NAME]}).status_code == 200
    kept = os.path.join(os.path.dirname(_path(jm, jid)), "_Previous versions")
    assert [open(os.path.join(kept, f), "rb").read() for f in os.listdir(kept)] == [b"MY EDITS"]
    assert c.post(f"/api/jobs/{jid}/template", json={"template_id": ids[NAME]}).status_code == 200
    assert len(os.listdir(kept)) == 1                       # the same file again: nothing to keep


def test_a_swap_during_a_look_is_not_undone_by_it(jm, lib, monkeypatch):
    c, root, ids = lib
    jid = _job(jm, lib)
    _replace(c, ids[NAME])
    from jobmanager import job_template
    real = job_template.one

    def slow(job, library):
        hit = real(job, library)
        monkeypatch.setattr(job_template, "one", real)
        assert c.post(f"/api/jobs/{jid}/template/newest", json={}).status_code == 200
        return hit
    monkeypatch.setattr(job_template, "one", slow)
    assert _look(jm, root) and _lines(c) == []

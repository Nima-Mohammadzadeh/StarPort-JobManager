"""Restoring a backup never loses a proof: the ones here now are kept, and ones only the backup has are added."""
import io
import os
import sqlite3
import zipfile

import pytest


@pytest.fixture
def RB(jm):
    rb = jm.restore()
    rb.app_is_running = lambda: False
    return rb


@pytest.fixture
def api(jm, tmp_path, monkeypatch):
    from jobmanager.proofs import proof_library as L
    monkeypatch.setattr(L, "PROOF_ROOT", str(tmp_path / "Proofs"))
    return jm.app.app.test_client()


def _zip(jm):
    r = jm.app.make_backup()
    assert r["success"], r
    return os.path.join(jm.backups, r["file"])


def _pdf():
    return {"file": (io.BytesIO(b"%PDF-1.4 demo"), "proof.pdf")}


def _add(api, item, customer="Acme"):
    r = api.post("/api/proofs", data={"customer": customer, "item": item, **_pdf()})
    assert r.status_code == 201, r.get_json()
    return r.get_json()


def _version(api, pid):
    r = api.post(f"/api/proofs/{pid}/versions", data=_pdf())
    assert r.status_code == 201, r.get_json()
    return r.get_json()


def _approve(api, vid):
    r = api.post(f"/api/proofs/versions/{vid}/approve", json={"on": "2026-12-21", "by": "Dana", "reference": "email"})
    assert r.status_code == 200, r.get_json()


def _sql(jm, sql, *a):
    c = sqlite3.connect(jm.config.DB_PATH)
    try:
        out = c.execute(sql, a).fetchall()
        c.commit()
        return out
    finally:
        c.close()


def _everything(jm):
    return {t: _sql(jm, f"SELECT * FROM {t} ORDER BY 1") for t in ("proofs", "proof_versions", "proof_log", "inlays")}


def _states(jm, item):
    return _sql(jm, "SELECT v.n, v.pf_number, v.state FROM proof_versions v JOIN proofs p ON p.id=v.proof_id "
                    "WHERE p.item=? ORDER BY v.n", item)


def _forget_proofs(jm):
    """As on a new PC: Job Manager is running but has none of the backup's proofs."""
    for t in ("proof_versions", "proofs", "proof_log"):
        _sql(jm, f"DELETE FROM {t}")
        _sql(jm, "DELETE FROM sqlite_sequence WHERE name=?", t)


@pytest.mark.parametrize("keep", [True, False])
def test_proofs_since_the_backup_survive_whatever_is_chosen_for_jobs(jm, RB, api, keep):
    a = _add(api, "Tag A")
    z = _zip(jm)
    _approve(api, a["version_id"])
    _approve(api, _version(api, a["proof_id"])["version_id"])       # moves version 1's PDF to the superseded folder
    _add(api, "Tag B")
    jm.job(2)
    before = _everything(jm)
    RB.apply_restore(z, keep=keep)
    assert _everything(jm) == before
    assert all(os.path.isfile(p) for p, in _sql(jm, "SELECT pdf_path FROM proof_versions"))


def test_proofs_survive_when_no_job_changed(jm, RB, api):
    z = _zip(jm)
    _add(api, "Tag A")
    before = _everything(jm)
    RB.apply_restore(z)
    assert _everything(jm) == before


def test_a_backup_from_before_proofs_existed(jm, RB, api, tmp_path):
    z = _zip(jm)
    old = str(tmp_path / "old.zip")
    db = str(tmp_path / "old.db")
    with zipfile.ZipFile(z) as zin:
        with open(db, "wb") as fh:
            fh.write(zin.read("local.db"))
        c = sqlite3.connect(db)
        for t in ("proofs", "proof_versions", "proof_log", "inlays"):
            c.execute(f"DROP TABLE {t}")
        c.execute("ALTER TABLE jobs DROP COLUMN proof_status")
        c.execute("PRAGMA user_version=4")
        c.commit(); c.close()
        with zipfile.ZipFile(old, "w") as zout:
            for n in zin.namelist():
                zout.writestr(n, open(db, "rb").read() if n == "local.db" else zin.read(n))
    a = _add(api, "Tag A")
    job = jm.job(2)["job_number"]
    _sql(jm, "UPDATE jobs SET proof_status='found' WHERE job_number=?", job)
    before = _everything(jm)
    RB.apply_restore(old, keep=True, allow_unverified=True)
    assert _everything(jm) == before
    assert _sql(jm, "SELECT proof_status FROM jobs WHERE job_number=?", job) == [("found",)]
    conn = sqlite3.connect(jm.config.DB_PATH)
    jm.migrations.run(conn, log=lambda m: None)                      # the next start updates it without a fuss
    conn.close()
    assert _everything(jm) == before
    _approve(api, a["version_id"])


def test_a_new_pc_gets_the_backups_proofs(jm, RB, api):
    _approve(api, _add(api, "Tag A")["version_id"])
    before = _everything(jm)
    z = _zip(jm)
    _forget_proofs(jm)
    RB.apply_restore(z)
    assert _everything(jm) == before


def test_backup_proofs_are_added_to_different_ones_here(jm, RB, api):
    a = _add(api, "Tag A")
    _approve(api, a["version_id"])
    a2 = _version(api, a["proof_id"])
    _approve(api, a2["version_id"])
    z = _zip(jm)
    _forget_proofs(jm)
    b = _add(api, "Tag B")                                          # takes the ids Tag A had
    _approve(api, b["version_id"])
    b_before = _states(jm, "Tag B")
    r = RB.apply_restore(z)
    assert r["proofs_added"] == 2
    assert _states(jm, "Tag B") == b_before
    assert _states(jm, "Tag A") == [(1, a["pf_number"], "superseded"), (2, a2["pf_number"], "approved")]
    # Undoing Tag A's approval brings back Tag A's version 1, and leaves Tag B alone.
    vid = _sql(jm, "SELECT id FROM proof_versions WHERE pf_number=?", a2["pf_number"])[0][0]
    assert api.post(f"/api/proofs/versions/{vid}/unapprove").status_code == 200
    assert _states(jm, "Tag A") == [(1, a["pf_number"], "approved"), (2, a2["pf_number"], "awaiting")]
    assert _states(jm, "Tag B") == b_before


def test_the_same_item_here_and_in_the_backup_stays_one_proof(jm, RB, api):
    old = _add(api, "Tag A", customer="ACME")
    _approve(api, old["version_id"])
    z = _zip(jm)
    _forget_proofs(jm)
    here = _add(api, "Tag A")
    _approve(api, here["version_id"])
    RB.apply_restore(z)
    assert _states(jm, "Tag A") == [(1, old["pf_number"], "superseded"), (2, here["pf_number"], "approved")]
    assert _sql(jm, "SELECT COUNT(*) FROM proofs") == [(1,)]


def test_the_backups_approval_stands_when_the_one_here_is_not_approved(jm, RB, api):
    old = _add(api, "Tag A")
    _approve(api, old["version_id"])
    z = _zip(jm)
    _forget_proofs(jm)
    here = _add(api, "Tag A")
    RB.apply_restore(z)
    assert _states(jm, "Tag A") == [(1, old["pf_number"], "approved"), (2, here["pf_number"], "awaiting")]


def test_a_draft_deleted_since_the_backup_stays_deleted(jm, RB, api):
    a = _add(api, "Tag A")
    _sql(jm, "UPDATE proof_versions SET state='draft', spec='{}' WHERE id=?", a["version_id"])
    z = _zip(jm)
    assert api.delete(f"/api/proofs/versions/{a['version_id']}").status_code == 200
    _add(api, "Tag B")
    before = _everything(jm)
    RB.apply_restore(z)
    assert _everything(jm) == before


def test_a_damaged_database_gets_the_backups_proofs(jm, RB, api):
    _add(api, "Tag A")
    before = _everything(jm)
    z = _zip(jm)
    with open(jm.config.DB_PATH, "r+b") as fh:
        fh.write(b"this is not sqlite" * 50)
    for ext in ("-wal", "-shm"):
        if os.path.exists(jm.config.DB_PATH + ext):
            os.remove(jm.config.DB_PATH + ext)
    RB.apply_restore(z)
    assert _everything(jm) == before


def test_inlays_changed_since_the_backup_survive(jm, RB, api):
    z = _zip(jm)
    assert api.post("/api/inlays", json={"name": "NEW-1", "size_key": "L"}).status_code == 200
    assert api.post("/api/inlays", json={"name": "EOS-430", "size_key": "W"}).status_code == 200
    RB.apply_restore(z)
    assert dict(_sql(jm, "SELECT name, size_key FROM inlays WHERE name IN ('NEW-1','EOS-430')")) == {"NEW-1": "L", "EOS-430": "W"}


def _asks(jm):
    return _sql(jm, "SELECT p.item, a.body, a.done_at IS NOT NULL, v.pf_number, f.pf_number FROM proof_asks a JOIN proofs p ON p.id=a.proof_id "
                    "JOIN proof_versions v ON v.id=a.version_id LEFT JOIN proof_versions f ON f.id=a.filed_id ORDER BY p.item, a.id")


def test_what_customers_asked_for_goes_with_its_proof(jm, RB, api):
    a = _add(api, "Tag A")
    assert api.post(f"/api/proofs/{a['proof_id']}/asks", json={"text": "One\nTwo"}).status_code == 200
    a2 = _version(api, a["proof_id"])
    _sql(jm, "UPDATE proof_asks SET done_at='x', filed_id=? WHERE body='One'", a2["version_id"])
    want = [("Tag A", "One", 1, a["pf_number"], a2["pf_number"]), ("Tag A", "Two", 0, a["pf_number"], None)]
    assert _asks(jm) == want
    z = _zip(jm)
    two = _sql(jm, "SELECT id FROM proof_asks WHERE body='Two'")[0][0]
    assert api.delete(f"/api/proofs/asks/{two}").status_code == 200
    RB.apply_restore(z)
    assert _asks(jm) == want[:1]                                    # what was done here since the backup stands
    _forget_proofs(jm)
    _sql(jm, "DELETE FROM proof_asks")
    b = _add(api, "Tag B")                                          # takes the ids Tag A had
    assert api.post(f"/api/proofs/{b['proof_id']}/asks", json={"text": "Three"}).status_code == 200
    RB.apply_restore(z)
    assert _asks(jm) == [*want, ("Tag B", "Three", 0, b["pf_number"], None)]


# --- follow-ups and tracked items ---------------------------------------------------------------------------------

FOLLOW_TABLES = ("proof_tracked", "proof_followups", "proof_followup_log")


def _track(api, item):
    assert api.post("/api/proofs/tracked", json={"customer": "Acme", "item": item}).status_code == 201


def _follow(api, rev=0, **d):
    r = api.post("/api/proofs/followups", json={"status": "Sent to customer", "rev": rev, **d})
    assert r.status_code == 200, r.get_json()


def _follow_state(jm):
    return {t: _sql(jm, f"SELECT * FROM {t} ORDER BY id") for t in FOLLOW_TABLES}


def _forget_follow_ups(jm):
    for t in FOLLOW_TABLES:
        _sql(jm, f"DELETE FROM {t}")
        _sql(jm, "DELETE FROM sqlite_sequence WHERE name=?", t)


def _owners(jm):
    return sorted(_sql(jm, "SELECT COALESCE(p.item, t.item), f.owner FROM proof_followups f LEFT JOIN proofs p ON p.id=f.proof_id "
                           "LEFT JOIN proof_tracked t ON t.id=f.tracked_id"))


def test_follow_ups_since_the_backup_survive(jm, RB, api):
    a = _add(api, "Tag A")
    _track(api, "Tag X"); _track(api, "Tag Y")
    _follow(api, proof_id=a["proof_id"], owner="Before")
    z = _zip(jm)
    _follow(api, proof_id=a["proof_id"], owner="After", rev=1)
    _follow(api, tracked_id=2, owner="New")
    assert api.delete("/api/proofs/tracked/1").status_code == 200                    # stays gone after the restore
    before = _follow_state(jm)
    RB.apply_restore(z)
    assert _follow_state(jm) == before


def test_a_new_pc_gets_the_backups_follow_ups(jm, RB, api):
    a = _add(api, "Tag A")
    _track(api, "Tag X")
    _follow(api, proof_id=a["proof_id"], owner="Sam"); _follow(api, tracked_id=1, owner="Lee")
    before = _follow_state(jm)
    z = _zip(jm)
    _forget_proofs(jm)
    _forget_follow_ups(jm)
    RB.apply_restore(z)
    assert _follow_state(jm) == before


def test_the_backups_follow_ups_go_to_the_right_proofs(jm, RB, api):
    a = _add(api, "Tag A"); c = _add(api, "Tag C")
    _track(api, "Tag X")
    _follow(api, proof_id=a["proof_id"], owner="Sam"); _follow(api, proof_id=c["proof_id"], owner="Kit"); _follow(api, tracked_id=1, owner="Lee")
    z = _zip(jm)
    _forget_proofs(jm)
    _forget_follow_ups(jm)
    b = _add(api, "Tag B"); _add(api, "Tag C")                                      # Tag B takes Tag A's id
    _track(api, "Tag Z")
    _follow(api, proof_id=b["proof_id"], owner="Mia"); _follow(api, tracked_id=1, owner="Zed")
    RB.apply_restore(z)
    assert _owners(jm) == [("Tag A", "Sam"), ("Tag B", "Mia"), ("Tag C", "Kit"), ("Tag X", "Lee"), ("Tag Z", "Zed")]


def _tagged(api, ticket, proof_id):
    r = api.post("/api/jobs", json={"job_type": "special", "customer": "Acme", "title": "Tag", "job_ticket": ticket, "quantity": 10,
                                    "lpr": 10, "created_by": "Dana", "proof_id": proof_id})
    assert r.status_code == 201, r.get_json()


def test_restored_jobs_keep_the_proof_chosen_for_them(jm, RB, api):
    _tagged(api, "OLD", _add(api, "Tag A")["proof_id"])
    z = _zip(jm)
    _forget_proofs(jm)
    b = _add(api, "Tag B")                                          # takes Tag A's id
    _tagged(api, "NEW", b["proof_id"])
    RB.apply_restore(z, keep=True)
    assert _sql(jm, "SELECT j.job_ticket, p.item FROM jobs j JOIN proofs p ON p.id=j.proof_id ORDER BY 1") == [("NEW", "Tag B"), ("OLD", "Tag A")]


def test_what_a_proof_replaces_and_hidden_files_survive(jm, RB, api):
    a, b = _add(api, "Old item"), _add(api, "New item")
    assert api.post(f"/api/proofs/{b['proof_id']}/replaces", json={"proof_id": a["proof_id"]}).status_code == 200
    _approve(api, a["version_id"]); _approve(api, b["version_id"])
    z = _zip(jm)
    _forget_proofs(jm)
    _add(api, "Other")                                              # takes the old item's id
    _sql(jm, "INSERT INTO proof_files (path, sha256, found_at, hidden_by, hidden_at) VALUES ('x.pdf', 'ab', 't', 'Dana', 't')")
    RB.apply_restore(z)
    assert _sql(jm, "SELECT p.item, r.item FROM proofs p JOIN proofs r ON r.id=p.replaces_id") == [("New item", "Old item")]
    assert _sql(jm, "SELECT path, hidden_by FROM proof_files") == [("x.pdf", "Dana")]
    new = _sql(jm, "SELECT v.id FROM proof_versions v JOIN proofs p ON p.id=v.proof_id WHERE p.item='New item'")[0][0]
    assert api.post(f"/api/proofs/versions/{new}/unapprove").status_code == 200
    assert [s for _, _, s in _states(jm, "Old item")] == ["approved"]             # undo still finds the one it replaced


def test_undo_after_a_restore_brings_back_a_proof_replaced_after_approval(jm, RB, api):
    a, b = _add(api, "Old item"), _add(api, "New item")
    _approve(api, a["version_id"]); _approve(api, b["version_id"])    # both approved first: replacing logs its own line
    assert api.post(f"/api/proofs/{b['proof_id']}/replaces", json={"proof_id": a["proof_id"]}).status_code == 200
    z = _zip(jm)
    _forget_proofs(jm)
    _add(api, "Other")                                              # takes the old item's id, so the ids in that line change
    RB.apply_restore(z)
    new = _sql(jm, "SELECT v.id FROM proof_versions v JOIN proofs p ON p.id=v.proof_id WHERE p.item='New item'")[0][0]
    assert api.post(f"/api/proofs/versions/{new}/unapprove").status_code == 200
    assert [s for _, _, s in _states(jm, "Old item")] == ["approved"]


def test_a_backup_made_by_3_18_keeps_what_was_entered_since(jm, RB, api, tmp_path):
    """The first backups after the update are from version 12: no follow-ups, no chosen proofs, no found PDFs."""
    a = _add(api, "Tag A")
    z = _zip(jm)
    old, db = str(tmp_path / "old.zip"), str(tmp_path / "old.db")
    with zipfile.ZipFile(z) as zin:
        with open(db, "wb") as fh:
            fh.write(zin.read("local.db"))
        c = sqlite3.connect(db)
        for t in (*FOLLOW_TABLES, "proof_files"):
            c.execute(f"DROP TABLE {t}")
        c.execute("ALTER TABLE jobs DROP COLUMN proof_id")
        c.execute("ALTER TABLE proofs DROP COLUMN replaces_id")
        c.execute("PRAGMA user_version=12")
        c.commit(); c.close()
        with zipfile.ZipFile(old, "w") as zout:
            for n in zin.namelist():
                zout.writestr(n, open(db, "rb").read() if n == "local.db" else zin.read(n))
    _track(api, "Tag X")
    _follow(api, proof_id=a["proof_id"], owner="Sam"); _follow(api, tracked_id=1, owner="Lee")
    _tagged(api, "NEW", a["proof_id"])
    _sql(jm, "INSERT INTO proof_files (path, sha256, found_at, hidden_by, hidden_at) VALUES ('x.pdf', 'ab', 't', 'Dana', 't')")
    before = _everything(jm), _follow_state(jm)
    RB.apply_restore(old, keep=True, allow_unverified=True)
    assert (_everything(jm), _follow_state(jm)) == before
    assert _sql(jm, "SELECT j.job_ticket, p.item FROM jobs j JOIN proofs p ON p.id=j.proof_id") == [("NEW", "Tag A")]
    assert _sql(jm, "SELECT path, hidden_by FROM proof_files") == [("x.pdf", "Dana")]
    conn = sqlite3.connect(jm.config.DB_PATH)
    jm.migrations.run(conn, log=lambda m: None)                      # the next start brings the version number up, and changes nothing else
    conn.close()
    assert (_everything(jm), _follow_state(jm)) == before
    assert _sql(jm, "PRAGMA user_version") == [(jm.migrations.LATEST,)]

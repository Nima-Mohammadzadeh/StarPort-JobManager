"""Restoring a backup never loses what was entered since: every table and column is accounted for, with a backup of any age."""
import io
import os
import sqlite3
import zipfile
from datetime import date, timedelta

import pytest

PNG = b"\x89PNG\r\n\x1a\n" + b"photo"
NEW_COLUMNS = ("ribbon", "material", "ribbon_color", "proof_status", "proof_facts", "proof_pf", "proof_at", "proof_kept", "ready_state", "ready_at", "proof_id", "epc_filter")
NEW_TABLES = ("data_files", "stock_parts", "attention_hidden", "proof_log", "proof_versions", "proofs", "inlays", "job_holds", "job_ready", "roll_stops",
              "custom_sheets", "help_tips", "help_tip_history", "help_images", "help_feedback",
              "proof_tracked", "proof_followups", "proof_followup_log", "proof_files", "proof_asks", "printer_loads", "roll_lineup", "printer_cleanings", "printer_problems", "printer_calibrations", "customer_names", "overtime_signups",
              "training_reads", "training_changes", "training_signoffs", "crew_plan", "training_people", "quality_photos", "quality_problems", "job_questions", "setting_changes", "notices", "notice_seen", "job_closeouts", "customer_items", "customer_item_lists", "person_settings")
REBUILT = {"btw_templates": "refilled from the template folders", "_meta": "only says when the database was made"}


def sql(jm, text, *args):
    c = sqlite3.connect(jm.config.DB_PATH)
    try:
        out = c.execute(text, args).fetchall()
        c.commit()
        return out
    finally:
        c.close()


def tables(jm):
    """{table: [rows as dicts]} without row ids, which may change. Job ids become job numbers."""
    c = sqlite3.connect(jm.config.DB_PATH); c.row_factory = sqlite3.Row
    try:
        number = {r["id"]: r["job_number"] for r in c.execute("SELECT id, job_number FROM jobs")}
        out = {}
        for (t,) in c.execute("SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%'").fetchall():
            rows = [dict(r) for r in c.execute(f'SELECT * FROM "{t}"')]
            for r in rows:
                r.pop("id", None)
                if r.get("job_id"):
                    r["job_id"] = number[r["job_id"]]
                if t == "attention_hidden" and ":" in r["key"]:
                    kind, jid = r["key"].split(":")
                    r["key"] = f"{kind}:{number[int(jid)]}"
            out[t] = rows
        return out
    finally:
        c.close()


def backup(jm):
    r = jm.app.make_backup()
    assert r["success"], r
    return os.path.join(jm.backups, r["file"])


def made_by_3_3(path, tmp_path):
    """The same backup as an app from before all migrations but the first would have made it."""
    out, db = str(tmp_path / "old.zip"), str(tmp_path / "old.db")
    with zipfile.ZipFile(path) as a, zipfile.ZipFile(out, "w") as b:
        for n in a.namelist():
            data = a.read(n)
            if n == "local.db":
                with open(db, "wb") as fh:
                    fh.write(data)
                c = sqlite3.connect(db)
                for col in NEW_COLUMNS:
                    c.execute(f"ALTER TABLE jobs DROP COLUMN {col}")
                for t in NEW_TABLES:
                    c.execute(f"DROP TABLE IF EXISTS {t}")
                c.execute("PRAGMA user_version=1"); c.commit(); c.close()
                with open(db, "rb") as fh:
                    data = fh.read()
            b.writestr(n, data)
    return out


@pytest.fixture
def RB(jm):
    rb = jm.restore()
    rb.app_is_running = lambda: False
    return rb


@pytest.fixture
def cl(jm):
    return jm.app.app.test_client()


def tip(cl, title, body="text", tip_id=None, name="Sam"):
    r = (cl.post(f"/api/help/tips/{tip_id}", json={"title": title, "body": body, "name": name}) if tip_id
         else cl.post("/api/help/tips", json={"title": title, "body": body, "name": name}))
    assert r.status_code == 200, r.get_json()


def work(jm, cl, n):
    """Something new in every part of the app that keeps its own data."""
    from jobmanager.help import help_store
    job = jm.job(n)["job"]["id"]
    assert cl.patch(f"/api/jobs/{job}", json={"material": "BOPP", "ribbon": "R110", "ribbon_color": "Blue"}).status_code == 200
    sql(jm, "UPDATE jobs SET proof_status='found', proof_facts='{}', proof_pf='PF-1', ready_state='passed' WHERE id=?", job)
    photo = help_store.add_image(PNG + bytes([n]), "Sam")
    tip(cl, f"Tip {n}", f"see ![](upload/{photo})")
    help_store.add_feedback("guide/jobs", False, f"note {n}", "Sam")
    assert cl.post("/api/stock", json={"part_number": f"106-STK9{n}0E", "label_size": "2 x 1", "inlay": "Dogbone"}).status_code in (200, 201)
    sql(jm, "INSERT INTO attention_hidden (key, hidden_at) VALUES (?, '2026-01-01 00:00:00')", f"due:{job}")
    sql(jm, "INSERT INTO job_notes (job_id, body, created_at) VALUES (?, 'x', '2026-01-01 00:00:00')", job)
    sql(jm, "INSERT INTO job_holds (job_id, reason, waiting_on, held_at) VALUES (?, 'Other', 'Sam', '2026-01-01 00:00:00')", job)
    sql(jm, "INSERT INTO job_ready (job_id, line, done_at) VALUES (?, 'material', '2026-01-01 00:00:00')", job)
    sql(jm, "INSERT INTO printer_loads (ts, printer, job_id, roll_number, file) VALUES ('2026-01-01 00:00:00', 'P1', ?, 1, '0:1')", job)
    sql(jm, "INSERT INTO roll_stops (job_id, roll_number, reason, stopped_at) VALUES (?, 1, 'Label jam', '2026-01-01 00:00:00')", job)
    sql(jm, "INSERT INTO printer_problems (job_id, roll_number, fault, what, created_at) VALUES (?, 1, 'void', 'RFID VOID', '2026-01-01 00:00:00')", job)
    sql(jm, "INSERT INTO job_questions (job_id, roll_number, asked_to, asked_by, body, asked_at, answer, answered_by, answered_at, seen_at)"
            " VALUES (?, 1, 'Sam', 'Dana', 'x', '2026-01-01 00:00:00', 'y', 'Sam', '2026-01-01 00:00:01', '2026-01-01 00:00:02')", job)
    sql(jm, "INSERT INTO job_closeouts (job_id, body, draft, saved_by, saved_at) VALUES (?, 'sent', 'written', 'Sam', '2026-01-01 00:00:00')", job)
    item = ("Acme", f"Item {n}")
    sql(jm, "INSERT INTO proof_tracked (id, customer, item, added_at) VALUES (?, ?, ?, '2026-01-01 00:00:00')", n, *item)
    sql(jm, "INSERT INTO proof_followups (tracked_id, status, note, updated_at) VALUES (?, 'open', 'x', '2026-01-01 00:00:00')", n)
    sql(jm, "INSERT INTO proof_followup_log (ts, event, customer, item) VALUES ('2026-01-01 00:00:00', 'Follow-up', ?, ?)", *item)
    sql(jm, "INSERT INTO proof_files (path, found_at, hidden_by) VALUES (?, '2026-01-01 00:00:00', 'Sam')", f"Acme/{n}.pdf")
    proof = cl.post("/api/proofs/drafts", json={"spec": {"v": 1, "size": "L", "w": 2, "h": 1, "fields": {"customer": "Acme", "item": f"Tag {n}"}, "checks": {}},
                                                "base": None}, headers={"X-Operator": "Sam"}).get_json()
    sql(jm, "INSERT INTO proof_asks (proof_id, version_id, body, added_by, added_at, done_by, done_at, filed_id)"
            " VALUES (?, ?, 'x', 'Sam', '2026-01-01 00:00:00', 'Sam', '2026-01-01 00:00:01', ?)", proof["proof_id"], proof["version_id"], proof["version_id"])
    assert cl.post("/api/lineup", json={"rolls": [{"job_id": job, "roll_number": 1}], "printer": "Printer 1"}).status_code == 200
    assert cl.post("/api/printers/cleaned", json={"printer": f"Printer {n}", "operator": "Sam", "last": None}).status_code == 200
    sql(jm, "INSERT INTO printer_calibrations (printer, inlay, inlay_key, result, slide, made_at) VALUES ('P1', 'Dogbone', 'dogbone', 'pass', ?, '2026-01-01 00:00:00')", str(n))
    for old in (f"Old name {n}", f"Undone {n}"):
        assert cl.post("/api/customer-names", json={"name": "Abetech" if n == 1 else "Avalon", "goes_by": old, "operator": "Sam"}).status_code == 201
        assert cl.post(f"/api/customer-names/{sql(jm, 'SELECT MAX(id) FROM customer_names')[0][0]}/undo", json={"operator": "Sam"}).status_code == 200
    assert cl.post("/api/customer-names", json={"name": "Apogee" if n == 1 else "Bevi", "goes_by": f"New name {n}", "operator": "Sam"}).status_code == 201
    assert cl.post("/api/settings", json={"closed_days": [{"from": "2027-01-02", "kind": "overtime", "name": "Rush"}]}).status_code == 200
    assert cl.post("/api/overtime", json={"day": "2027-01-02", "shift": "day", "name": f"Person {n}", "why": "Rush"}).status_code == 200
    t = cl.post("/api/training/people", json={"names": f"Person {n}", "who": "Dana"}).get_json()
    person = next(p["id"] for p in t["people"] if p["name"] == f"Person {n}")
    t = cl.post(f"/api/training/people/{person}/signoffs", json={"item": "load", "passed": True, "level": 1, "trainer": "Dana", "done_on": "2026-01-01", "note": "x"})
    for day in ("2026-01-01", f"{date.today() + timedelta(days=n)}"):      # one long past, which the app itself no longer changes
        sql(jm, "INSERT INTO crew_plan (day, shift, place, printer, person_id, added_by, added_at) VALUES (?, 'day', 'printer', 'Printer 1', ?, 'Dana', '2026-01-01 00:00:00')", day, person)
    t = cl.post("/api/training/changes", json={"which": f"50{n}", "revision": "2.3", "what": "x", "place": "y", "who": "Dana"}).get_json()
    assert cl.post(f"/api/training/changes/{t['changes'][0]['id']}/sign", json={"person_id": person}).status_code == 200
    r = cl.post("/api/problems", json={"job_id": job, "what": f"Too light {n}", "rolls": "1", "operator": "Sam"})
    assert r.status_code == 200, r.get_json()
    r = cl.post(f"/api/problems/{r.get_json()['problem']['id']}/photos", data={"file": (io.BytesIO(PNG + bytes([n])), "a.png"), "operator": "Sam"})
    assert r.status_code == 200, r.get_json()
    assert cl.post("/api/settings", json={"default_overage_pct": n}, headers={"X-Operator": "Sam"}).status_code == 200
    notice = f"Notice {n}"
    sql(jm, "INSERT INTO notices (body, posted_by, posted_at, until, ended_by, ended_at) VALUES (?, 'Dana', '2026-01-01 00:00:00', '2026-01-02', 'Dana', '2026-01-01 09:00:00')", notice)
    sql(jm, "INSERT INTO notice_seen SELECT id, 'sam', 'Sam', '2026-01-01 08:00:00' FROM notices WHERE body=?", notice)
    r = cl.post("/api/customer-items/import", json={"customer": f"Acme {n}", "operator": "Sam", "rows": [{"upc": jm.upc(n), "description": f"Item {n}"}]})
    assert r.status_code == 200, r.get_json()
    assert cl.post("/api/person-settings", json={"name": f"Person {n}", "changes": {"jm_group": "due"}}).status_code == 200
    return job


@pytest.mark.parametrize("age", ["same version", "3.3"])
def test_keeping_new_work_keeps_every_row_and_column(jm, RB, cl, tmp_path, age):
    work(jm, cl, 1)
    z = backup(jm)
    if age == "3.3":
        z = made_by_3_3(z, tmp_path)
    work(jm, cl, 2)
    tip(cl, "Tip 1 changed", tip_id=1)
    sql(jm, "UPDATE stock_parts SET inlay='Changed' WHERE match_key LIKE '%STK006E%'")
    before = tables(jm)
    assert not [t for t in ("help_images", "help_tip_history", "help_feedback", "stock_parts", "attention_hidden", "job_holds") if not before[t]]
    RB.apply_restore(z, keep=True, allow_unverified=True)
    jm.app.init_db()                                             # the next start
    after = tables(jm)
    assert set(before) <= set(after)
    for t, rows in before.items():
        if t not in REBUILT:
            lost = [r for r in rows if r not in after[t]]
            assert not lost, (t, lost[:2])
            assert t == "activity" or len(after[t]) == len(rows), t      # and nothing twice


def test_a_new_table_needs_a_decision_in_restore(jm, cl):
    """A new table fails this until restore carries it over (add it to work() above) or it is listed in REBUILT with the reason."""
    work(jm, cl, 1)
    known = {"_meta", "app_settings", "jobs", "job_rolls", "job_notes", "job_additions", "job_holds", "job_ready", "roll_stops", "activity", "btw_templates",
             "serial_allocations", "sheet_serials", "custom_sheets", "stock_parts", "attention_hidden", "proofs", "proof_versions", "proof_log",
             "data_files", "inlays", "help_tips", "help_tip_history", "help_images", "help_feedback",
             "proof_tracked", "proof_followups", "proof_followup_log", "proof_files", "proof_asks", "printer_loads", "roll_lineup", "printer_cleanings", "printer_problems", "printer_calibrations", "customer_names", "overtime_signups",
             "training_people", "training_signoffs", "training_changes", "training_reads", "crew_plan", "quality_problems", "quality_photos", "job_questions", "setting_changes", "notices", "notice_seen", "job_closeouts", "customer_items", "customer_item_lists", "person_settings"}
    assert set(tables(jm)) == known


def test_every_migration_is_safe_to_run_twice(jm, cl):
    work(jm, cl, 1)
    before = tables(jm)
    c = sqlite3.connect(jm.config.DB_PATH); c.row_factory = sqlite3.Row
    for _v, _what, step in jm.migrations.MIGRATIONS:
        step(c)
    c.commit(); c.close()
    assert tables(jm) == before


def test_dropping_jobs_still_keeps_the_shared_lists(jm, RB, cl):
    work(jm, cl, 1)
    z = backup(jm)
    work(jm, cl, 2)
    before = tables(jm)
    RB.apply_restore(z, keep=False)
    after = tables(jm)
    assert [r["job_number"] for r in after["jobs"]] == ["JOB-0001"]
    for t in ("stock_parts", "help_tips", "help_images", "help_feedback", "person_settings"):
        assert after[t] == before[t], t
    assert [r["key"] for r in after["attention_hidden"]] == ["due:JOB-0001"]
    assert not [a for a in after["activity"] if "JOB-0002" in a["message"] and a["kind"] == "created"]


def test_activity_is_kept_when_no_job_changed(jm, RB, cl):
    jm.job(1)
    z = backup(jm)
    sql(jm, "INSERT INTO activity (ts, kind, actor, message) VALUES ('2026-01-01 00:00:00', 'template', 'Sam', 'renamed')")
    RB.apply_restore(z)
    assert sql(jm, "SELECT COUNT(*) FROM activity WHERE message='renamed'") == [(1,)]


def test_what_was_deleted_since_stays_deleted(jm, RB, cl):
    z = backup(jm)
    sql(jm, "DELETE FROM stock_parts WHERE match_key LIKE '%STK006E%'")
    RB.apply_restore(z)
    assert sql(jm, "SELECT COUNT(*) FROM stock_parts WHERE match_key LIKE '%STK006E%'") == [(0,)]


def test_a_new_pc_gets_the_backups_lists(jm, RB, cl):
    """A replaced host PC: the database there is new and holds only what comes with the app, and here one tip."""
    work(jm, cl, 1)
    tip(cl, "Tip 1 changed", "still ![](upload/1)", tip_id=1)
    assert cl.post("/api/inlays", json={"name": "EOS-430", "size_key": "W"}).status_code == 200
    part = sql(jm, "SELECT id FROM stock_parts WHERE match_key LIKE '%STK006E%'")[0][0]
    assert cl.patch(f"/api/stock/{part}", json={"inlay": "Edited"}).status_code == 200
    z = backup(jm)
    for end in ("", "-wal", "-shm"):
        if os.path.exists(jm.config.DB_PATH + end):
            os.remove(jm.config.DB_PATH + end)
    jm.app.init_db(create=True)
    from jobmanager.help import help_store
    other = help_store.add_image(PNG + b"other", "Kim")
    tip(cl, "Made on the new PC", f"![](upload/{other})", name="Kim")
    RB.apply_restore(z, allow_unverified=True)
    assert sql(jm, "SELECT inlay FROM stock_parts WHERE match_key LIKE '%STK006E%'") == [("Edited",)]
    assert sql(jm, "SELECT size_key FROM inlays WHERE name='EOS-430'") == [("W",)]
    tips = {t["title"]: t for t in help_store.list_tips()}
    assert set(tips) == {"Made on the new PC", "Tip 1 changed"}
    for title, photo in (("Made on the new PC", PNG + b"other"), ("Tip 1 changed", PNG + bytes([1]))):
        shown = int(tips[title]["body"].split("upload/")[1].rstrip(")"))
        assert help_store.get_image(shown)[1] == photo, title
    assert [h["title"] for h in help_store.tip_history(tips["Tip 1 changed"]["id"])] == ["Tip 1"]


def test_a_conflict_reviewed_since_the_backup_stays_reviewed(jm, RB):
    jm.SS.reserve(jm.upc(1), "JOB-9", 10)
    sql(jm, "UPDATE serial_allocations SET registry_state=-1")
    z = backup(jm)
    sql(jm, "UPDATE serial_allocations SET registry_state=1, note='conflict reviewed by Sam'")
    RB.apply_restore(z, allow_unverified=True)
    assert sql(jm, "SELECT registry_state, note FROM serial_allocations") == [(1, "conflict reviewed by Sam")]

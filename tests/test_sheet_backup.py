"""Sequential data sheet series (CDO, Venture Research, Excelta...) in backups and restores.

Their numbers must never repeat, so a backup has to carry every record of them and a restore
must never move a series backwards, even when the serial registry folder or journal is lost."""
import json
import os
import shutil
import sqlite3
import zipfile

import pytest

SHEET, CUSTOMER = "cdo_seq", "CDO"


@pytest.fixture
def RB(jm):
    rb = jm.restore()
    rb.app_is_running = lambda: False
    return rb


def job(jm, n, qty=100, sheet=SHEET, customer=CUSTOMER):
    res, code = jm.app.create_job({"customer": customer, "title": f"Tag {n}", "job_ticket": f"B{n}",
                                   "job_type": "special", "data_sheet": sheet, "quantity": qty, "lpr": 50})
    assert code == 201, res
    return res


def backup_zip(jm):
    r = jm.app.make_backup()
    assert r["success"], r
    return os.path.join(jm.backups, r["file"])


def lose_sheet_records(jm):
    """The serial registry's data_sheets folder and the sheet journal are gone (disk or share lost)."""
    shutil.rmtree(os.path.join(jm.config.SERIAL_REGISTRY_DIR, "data_sheets"), ignore_errors=True)
    j = os.path.join(jm.backups, "sheet_serial_journal.csv")
    if os.path.isfile(j):
        os.remove(j)


# ── what a backup holds ───────────────────────────────────────────────────────
def test_backup_holds_the_sheet_logs_journal_and_highest_numbers(jm):
    jm.set_backup_dir()
    a = job(jm, 1, 100)
    job(jm, 2, 40, "venture_seq", "Venture Research")
    with zipfile.ZipFile(backup_zip(jm)) as z:
        names = set(z.namelist())
        manifest = json.loads(z.read("manifest.json"))
        log = z.read("data_sheets/cdo_seq.txt").decode()
    assert {"data_sheets/cdo_seq.txt", "data_sheets/venture_seq.txt", "sheet_serial_journal.csv"} <= names
    assert f"| {a['job']['start_serial'] + 99} |" in log
    assert manifest["sheet_high"] == {"cdo_seq": a["job"]["start_serial"] + 99,
                                      "venture_seq": jm.SHEETS.SEQ_SHEETS["venture_seq"]["first"] + 39}
    assert manifest["counts"]["sheet_logs"] == 2


def test_sheet_logs_are_not_read_as_upc_registry_files(jm):
    jm.set_backup_dir()
    job(jm, 3)
    check = jm.app.backup.verify_backup(backup_zip(jm))
    assert check["ok"], check
    assert check["registry_files"] == 0 and check["sheets_checked"] == 1


def test_check_fails_when_the_backup_misses_sheet_numbers(jm, tmp_path):
    jm.set_backup_dir()
    job(jm, 4, 100)
    src = backup_zip(jm)
    bad = str(tmp_path / "bad.zip")
    with zipfile.ZipFile(src) as zin, zipfile.ZipFile(bad, "w") as zout:
        for item in zin.infolist():
            data = zin.read(item.filename)
            if item.filename == "manifest.json":
                m = json.loads(data)
                m["sheet_high"]["cdo_seq"] += 1000        # numbers in use that the backup doesn't hold
                data = json.dumps(m).encode()
            zout.writestr(item, data)
    check = jm.app.backup.verify_backup(bad)
    assert not check["ok"] and "cdo_seq" in check["error"], check


# ── the series never repeats ──────────────────────────────────────────────────
def test_series_is_still_known_from_jobs_when_every_record_is_lost(jm):
    jm.set_backup_dir()
    a = job(jm, 5, 100)
    c = jm.app.get_db(); c.execute("DELETE FROM sheet_serials"); c.commit(); c.close()
    lose_sheet_records(jm)
    assert jm.SHEETS.next_start(SHEET) == a["job"]["start_serial"] + 100      # the job's rolls remember


@pytest.mark.parametrize("keep", [True, False])
def test_restore_keeps_numbers_taken_after_the_backup(jm, RB, keep):
    jm.set_backup_dir()
    job(jm, 6, 100)
    z = backup_zip(jm)
    later = job(jm, 7, 300)                         # after the backup
    lose_sheet_records(jm)
    RB.apply_restore(z, keep=keep)
    want = later["job"]["start_serial"] + 300
    assert jm.SHEETS.next_start(SHEET) == want
    nxt = job(jm, 8, 10)
    assert nxt["job"]["start_serial"] == want       # never inside the job made after the backup


def test_restore_puts_lost_sheet_logs_back(jm, RB):
    jm.set_backup_dir()
    a = job(jm, 9, 100)
    z = backup_zip(jm)
    lose_sheet_records(jm)
    os.remove(jm.config.DB_PATH)                    # and the database
    RB.apply_restore(z)
    log = jm.SHEETS._log_path(SHEET)
    assert os.path.isfile(log) and f"| {a['job']['start_serial'] + 99} |" in open(log, encoding="utf-8").read()
    assert jm.SHEETS.next_start(SHEET) == a["job"]["start_serial"] + 100


def test_restore_merges_sheet_logs_without_duplicating_lines(jm, RB):
    jm.set_backup_dir()
    job(jm, 10, 100)
    z = backup_zip(jm)
    job(jm, 11, 50)
    before = open(jm.SHEETS._log_path(SHEET), encoding="utf-8").read()
    RB.apply_restore(z, keep=True)
    after = open(jm.SHEETS._log_path(SHEET), encoding="utf-8").read()
    assert after == before                          # every line was already there


def test_restore_reports_sheet_series_and_none_went_back(jm, RB):
    jm.set_backup_dir()
    job(jm, 12, 100)
    z = backup_zip(jm)
    job(jm, 13, 100)
    res = RB.apply_restore(z, keep=False)
    before, after = res["plan"]["sheet_next_before"], res["sheet_next_after"]
    assert set(before) == set(jm.SHEETS.SEQ_SHEETS) and all(after[s] >= before[s] for s in before)
    assert res["sheets_went_back"] == {}


def test_old_backup_without_sheet_records_still_restores(jm, RB, tmp_path):
    """A zip made before this change: no data_sheets/, no sheet_high. Still restores, numbers safe."""
    jm.set_backup_dir()
    a = job(jm, 14, 100)
    src = backup_zip(jm)
    old = str(tmp_path / "old.zip")
    with zipfile.ZipFile(src) as zin, zipfile.ZipFile(old, "w") as zout:
        for item in zin.infolist():
            if item.filename.startswith("data_sheets/") or item.filename == "sheet_serial_journal.csv":
                continue
            data = zin.read(item.filename)
            if item.filename == "manifest.json":
                m = json.loads(data); m.pop("sheet_high", None); m["counts"].pop("sheet_logs", None)
                data = json.dumps(m).encode()
            zout.writestr(item, data)
    assert jm.app.backup.verify_backup(old)["ok"]
    RB.apply_restore(old)
    assert jm.SHEETS.next_start(SHEET) == a["job"]["start_serial"] + 100

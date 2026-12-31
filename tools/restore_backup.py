"""
restore_backup.py — put a backup back (emergencies only)
========================================================
Usage (stop Job Manager first):

    python tools/restore_backup.py "<backup zip>"                 preview only, nothing changes
    python tools/restore_backup.py "<backup zip>" --apply         restore (asks if needed)
    python tools/restore_backup.py "<zip>" --apply --keep-new-work   keep jobs made/changed since the backup
    python tools/restore_backup.py "<zip>" --apply --drop-new-work   take the backup's jobs exactly

Or drag the zip onto restore_backup.bat.

Rules it never breaks
  • Serial numbers never go backwards. The registry is MERGED with the backup's (every line
    kept), and every serial range in the current database is carried into the restored one.
    After a restore, the next serial for every UPC is the same or higher than before.
    The same holds for each customer data sheet series (CDO, Venture...): their logs are
    merged and every range in the current database is carried over.
  • Job numbers never go backwards, so a job number is never used twice.
  • Proofs are never lost. The proofs, versions, approvals and inlays here now are kept whatever is
    chosen for jobs, and proofs only the backup has are added.
  • The stock list, Help tips (with their photos and history), page feedback and "Later" reminders
    here now are kept, whatever is chosen for jobs. What only the backup has is added.
  • Printer cleanings recorded here now are kept, and any only the backup has are added.
  • RFID calibrations recorded here now are kept, and any only the backup has are added.
  • A customer's item list here now is kept as it is. A list only the backup has is added.
  • Customer data sheets set up in Tools here now are kept. One only the backup has is added,
    retired if there are any here.
  • Before changing anything it copies the current database, registry, previews and
    config.ini into a restore_safety_<date> folder next to the app.
  • It refuses while Job Manager is running, and refuses a backup that fails its check
    (unless --allow-unverified).

When it asks you something
  Only when the current database holds work the backup doesn't: jobs created after the
  backup, or jobs whose rolls, notes or details changed since. You choose to keep that
  work (recommended) or drop it. Dropped jobs are listed in the restore log; their serials
  stay used and their folders on the share are not touched.
"""
import os
import re
import sys
import json
import shutil
import socket
import sqlite3
import zipfile
import argparse
import tempfile
from contextlib import closing
from datetime import datetime
from urllib.parse import quote

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))      # the app folder
if HERE not in sys.path:
    sys.path.insert(0, HERE)

import config                                  # noqa: E402
import db as DB                                # noqa: E402
import serial_registry as R                    # noqa: E402
import serial_store as SS                      # noqa: E402
import sheet_serials as SHEETS                 # noqa: E402
import custom_sheets as CUSTOM                 # noqa: E402
from jobmanager import person_settings as PERSONS   # noqa: E402
from jobmanager.output.generators import DATA_SHEETS             # noqa: E402
from jobmanager.proofs import proof_asks as ASKS                     # noqa: E402
from jobmanager import printer_loads as LOADS                       # noqa: E402
from jobmanager import overtime as OVERTIME                           # noqa: E402
from jobmanager import training as TRAINING                           # noqa: E402
from jobmanager import crew as CREW                                   # noqa: E402
from jobmanager import job_changes as CHANGES                        # noqa: E402
from jobmanager import notices as NOTICES                             # noqa: E402
from jobmanager import stock_parts as STOCK                          # noqa: E402
from jobmanager import customer_names as NAMES                       # noqa: E402
from jobmanager import quality as QUALITY                            # noqa: E402
from jobmanager import setting_changes as SETLOG                     # noqa: E402
from jobmanager import closeout as CLOSE                             # noqa: E402
from jobmanager import customer_items as ITEMS                       # noqa: E402
import migrations as MIG                       # noqa: E402
from jobmanager import data_files as DFILES                        # noqa: E402
from jobmanager import questions as ASK                              # noqa: E402
from jobmanager.help import help_store as HELP_STORE                # noqa: E402
from jobmanager import lineup as LINEUP          # noqa: E402
from jobmanager import printer_care as CARE       # noqa: E402
from jobmanager import printer_problems as TROUBLE  # noqa: E402
from jobmanager import calibrations as CAL     # noqa: E402
import backup                                  # noqa: E402
from tools.import_old import merge_registry          # noqa: E402

JOB_TABLES = ("job_additions", "job_rolls", "job_notes", "job_holds", "job_ready", "roll_stops", "printer_problems", "printer_loads", "data_files", "job_questions", "job_closeouts")      # job_additions first: rolls point at it


class RestoreError(Exception):
    pass


# ── checks ────────────────────────────────────────────────────────────────────
def app_is_running():
    try:
        with socket.create_connection(("127.0.0.1", config.PORT), timeout=1):
            return True
    except OSError:
        return False


def _look(path):
    """Open a database only to read it. Closing a normal connection to a damaged database folds local.db-wal
    into it and deletes the -wal, which can hold the newest work; a read-only one leaves both files alone."""
    if os.path.isfile(path + "-journal"):          # a write cut short: only a normal connection can undo it
        return sqlite3.connect(path)
    p = os.path.abspath(path).replace(os.sep, "/")
    return sqlite3.connect("file://" + ("" if p.startswith("/") else "/") + quote(p, safe="/:") + "?mode=ro", uri=True)


def _db_readable(path):
    if not os.path.isfile(path):
        return False
    try:
        with closing(_look(path)) as c:            # left open, it locks the file on Windows
            ok = c.execute("PRAGMA integrity_check").fetchone()[0] == "ok"
            c.execute("SELECT COUNT(*) FROM jobs")
            return ok
    except sqlite3.Error:
        return False


def _cols(conn, table):
    try:
        return [r[1] for r in conn.execute(f"PRAGMA table_info({table})")]
    except sqlite3.Error:
        return []


def _all_upcs(*conns):
    upcs = set(f[:-4] for f in os.listdir(config.SERIAL_REGISTRY_DIR) if f.endswith(".txt")) \
        if os.path.isdir(config.SERIAL_REGISTRY_DIR) else set()
    for c in conns:
        if c is None:
            continue
        try:
            upcs |= {r[0] for r in c.execute("SELECT DISTINCT upc FROM serial_allocations")}
            upcs |= {r[0] for r in c.execute("SELECT DISTINCT upc FROM jobs WHERE upc IS NOT NULL AND upc != ''")}
        except sqlite3.Error:
            pass
    return upcs


def next_starts(upcs):
    """Next free serial per UPC from every record the app reads right now. With a missing
    or damaged database only the registry can be read (and nothing is created)."""
    SS._health["val"] = None                      # don't trust a cached registry check
    if _db_readable(config.DB_PATH):
        return {u: SS.next_start(u) for u in sorted(upcs)}
    out = {}
    for u in sorted(upcs):
        last = R._read_last_end(u)
        out[u] = SS.DEFAULT_START if last is None else last + 1
    return out


def sheet_next_starts():
    """Next free number of every data sheet series from every record the app reads right now.
    With a missing or damaged database only the logs and the journal can be read."""
    if _db_readable(config.DB_PATH):
        with DB.connect() as c:
            CUSTOM.register_all(c)                # the sheets set up in Tools count too
        return {sh: SHEETS.next_start(sh) for sh in SHEETS.SEQ_SHEETS}
    out = {}
    for sh, cfg in SHEETS.SEQ_SHEETS.items():
        last = SHEETS._max_end([SHEETS._log_last_end(sh), SHEETS._journal_last_end(sh)])
        out[sh] = cfg["first"] if last is None else max(cfg["first"], last + 1)
    return out


# ── comparing the current database with the backup's ─────────────────────────
def _job_snapshot(conn, job_number):
    """Everything about one job that a person could have changed, for comparison."""
    j = conn.execute("SELECT * FROM jobs WHERE job_number=?", (job_number,)).fetchone()
    if not j:
        return None
    j = dict(j)
    jid = j.pop("id")
    for k in ("ready_state", "ready_at"):
        if not j.get(k):
            j.pop(k, None)                      # no checklist: the same as a backup made before there was one
    if j.get("epc_filter") is None:
        j.pop("epc_filter", None)               # not set: the same as a backup made before there was a filter
    rolls = [tuple(dict(r).get(k) for k in ("roll_number", "status", "completed_at", "completed_by",
                                             "started_at", "paused_at"))
             for r in conn.execute("SELECT * FROM job_rolls WHERE job_id=? ORDER BY roll_number", (jid,))]
    notes = [(r["roll_number"], r["body"], r["created_at"])
             for r in conn.execute("SELECT * FROM job_notes WHERE job_id=? ORDER BY id", (jid,))]
    try:
        adds = [(r["seq"], r["quantity"], r["serial_start"], r["serial_end"])
                for r in conn.execute("SELECT * FROM job_additions WHERE job_id=? ORDER BY seq", (jid,))]
    except sqlite3.Error:
        adds = []                               # a backup made before data could be added
    try:
        holds = [tuple(r[k] for k in ("reason", "waiting_on", "note", "held_at", "ended_at"))
                 for r in conn.execute("SELECT * FROM job_holds WHERE job_id=? ORDER BY id", (jid,))]
    except sqlite3.Error:
        holds = []                              # a backup made before holds had a reason
    try:
        ready = [tuple(r[k] for k in ("line", "answer", "done_by", "done_at"))
                 for r in conn.execute("SELECT * FROM job_ready WHERE job_id=? ORDER BY line", (jid,))]
    except sqlite3.Error:
        ready = []                              # a backup made before the checklist
    try:
        stops = [tuple(r[k] for k in ("roll_number", "reason", "damaged", "stopped_at", "ended_at"))
                 for r in conn.execute("SELECT * FROM roll_stops WHERE job_id=? ORDER BY id", (jid,))]
    except sqlite3.Error:
        stops = []                              # a backup made before stops had a reason
    try:
        problems = [tuple(r[k] for k in ("roll_number", "fault", "message", "checks", "result", "fix", "created_at", "ended_at"))
                    for r in conn.execute("SELECT * FROM printer_problems WHERE job_id=? ORDER BY id", (jid,))]
    except sqlite3.Error:
        problems = []                           # a backup made before printer problems were kept
    try:
        asked = [tuple(r[k] for k in ("roll_number", "asked_to", "body", "asked_at", "answer", "answered_at", "seen_at"))
                 for r in conn.execute("SELECT * FROM job_questions WHERE job_id=? ORDER BY id", (jid,))]
    except sqlite3.Error:
        asked = []                              # a backup made before questions
    try:
        closeouts = [tuple(r) for r in conn.execute("SELECT body, saved_by, saved_at FROM job_closeouts WHERE job_id=? ORDER BY id", (jid,))]
    except sqlite3.Error:
        closeouts = []                          # a backup made before closeout reports
    return {"job": j, "rolls": rolls, "notes": notes, "additions": adds, "holds": holds, "ready": ready, "stops": stops,
            "problems": problems, "questions": asked, "closeouts": closeouts}


def compare_jobs(cur, old):
    """(new_jobs, changed_jobs): work in the current database the backup doesn't have."""
    cur.row_factory = old.row_factory = sqlite3.Row
    have_old = {r["job_number"] for r in old.execute("SELECT job_number FROM jobs")}
    new, changed = [], []
    for r in cur.execute("SELECT job_number, job_ticket, customer, title, created_at, folder_path "
                         "FROM jobs ORDER BY id"):
        info = dict(r)
        if r["job_number"] not in have_old:
            new.append(info)
        elif _job_snapshot(cur, r["job_number"]) != _job_snapshot(old, r["job_number"]):
            changed.append(info)
    return new, changed


# ── preview ───────────────────────────────────────────────────────────────────
def plan_restore(zip_path):
    if not os.path.isfile(zip_path):
        raise RestoreError(f"Backup not found: {zip_path}")
    check = backup.verify_backup(zip_path)
    with zipfile.ZipFile(zip_path) as z:
        names = set(z.namelist())
        manifest = json.loads(z.read("manifest.json")) if "manifest.json" in names else {}
        zreg, _ = backup.read_zip_registry(z)
        fd, tmp = tempfile.mkstemp(suffix=".db"); os.close(fd)
        with z.open("local.db") as src, open(tmp, "wb") as dst:
            shutil.copyfileobj(src, dst)
    cur_ok = _db_readable(config.DB_PATH)
    old, cur = sqlite3.connect(tmp), None
    try:
        cur = sqlite3.connect(config.DB_PATH) if cur_ok else None
        new, changed = compare_jobs(cur, old) if cur else ([], [])
        upcs = _all_upcs(cur, old) | set(zreg)
        before = next_starts(upcs)
        zip_high = {u: max(e for _, _, e, _ in r) for u, r in zreg.items() if r}
        live = {u: {(x["job_number"], x["start"]) for x in R.read_records(u)} for u in zreg}
        lines_added = sum(1 for u, r in zreg.items() for j, s, _, _ in r if (j, s) not in live.get(u, set()))
        count = lambda c, t: c.execute(f"SELECT COUNT(*) FROM {t}").fetchone()[0]
        return {
            "zip": os.path.abspath(zip_path), "check": check,
            "backup_made": manifest.get("created_at") or datetime.fromtimestamp(os.path.getmtime(zip_path)).isoformat(timespec="seconds"),
            "backup_jobs": count(old, "jobs"),
            "current_readable": cur_ok, "current_exists": os.path.isfile(config.DB_PATH),
            "current_jobs": count(cur, "jobs") if cur else None,
            "new_jobs": new, "changed_jobs": changed, "conflict": bool(new or changed),
            "upcs": len(upcs), "registry_lines_added": lines_added,
            "next_before": before,
            "sheet_next_before": sheet_next_starts(),
            "next_after_expected": {u: max(before.get(u, SS.DEFAULT_START), zip_high.get(u, 0) + 1) for u in upcs},
        }
    finally:
        old.close()
        if cur:
            cur.close()
        os.remove(tmp)


def print_plan(p):
    c = p["check"]
    print("=" * 66)
    print("  Restore preview (nothing has been changed)")
    print("=" * 66)
    print(f"  Backup          : {p['zip']}")
    print(f"  Made            : {p['backup_made']}")
    print(f"  Backup check    : {'PASSED' if c['ok'] else 'FAILED: ' + str(c.get('error'))}"
          + (f" ({c['upcs_checked']} UPCs)" if c.get("upcs_checked") else ""))
    print(f"  Jobs in backup  : {p['backup_jobs']:,}")
    if not p["current_exists"]:
        print("  Current database: none (fresh install)")
    elif not p["current_readable"]:
        print("  Current database: DAMAGED or unreadable; it will be replaced")
    else:
        print(f"  Jobs now        : {p['current_jobs']:,}")
    print(f"  Serial registry : {p['upcs']:,} UPCs; {p['registry_lines_added']:,} line(s) from the backup are missing "
          "here and will be added. Nothing is removed.")
    print("  Data sheets     : " + ", ".join(f"{DATA_SHEETS.get(k, {}).get('customer', k)} next {v:,}" for k, v in sorted(p["sheet_next_before"].items()))
          + ". Their logs are merged; no number is reused.")
    print("  Proofs          : all proofs here are kept, and any only the backup has are added.")
    print("  Stock and Help  : the stock list, Help tips and feedback here are kept too.")
    if p["conflict"]:
        print("-" * 66)
        print(f"  Work since the backup: {len(p['new_jobs'])} new job(s), {len(p['changed_jobs'])} changed job(s)")
        for j in (p["new_jobs"] + p["changed_jobs"])[:15]:
            print(f"    {j['job_number']:<10} ticket {j['job_ticket'] or '-':<10} {j['customer'] or '':<20} {j['created_at']}")
        if len(p["new_jobs"]) + len(p["changed_jobs"]) > 15:
            print("    ...")
        print("  You will be asked whether to KEEP this work (recommended) or DROP it.")
    print("=" * 66)


# ── applying ──────────────────────────────────────────────────────────────────
def _copy_db(src_path, dst_path):
    with closing(sqlite3.connect(src_path)) as src, closing(sqlite3.connect(dst_path)) as dst:
        src.backup(dst)


def _safety_copy(readable):
    base = os.path.join(HERE, f"restore_safety_{datetime.now():%Y%m%d-%H%M%S}")
    dest, n = base, 2
    while os.path.exists(dest):
        dest, n = f"{base}_{n}", n + 1
    os.makedirs(dest)
    if os.path.isfile(config.DB_PATH):
        copied = False
        if readable:
            try:
                _copy_db(config.DB_PATH, os.path.join(dest, "local.db"))
                copied = True
            except sqlite3.Error:
                pass
        if not copied:                             # damaged: copy the raw files as they are
            for ext in ("", "-wal", "-shm"):
                if os.path.isfile(config.DB_PATH + ext):
                    shutil.copy2(config.DB_PATH + ext, os.path.join(dest, "local.db" + ext))
    if os.path.isdir(config.SERIAL_REGISTRY_DIR):
        shutil.copytree(config.SERIAL_REGISTRY_DIR, os.path.join(dest, "serial_registry"),
                        ignore=shutil.ignore_patterns("*.lock"))
    if os.path.isdir(config.THUMBNAIL_DIR):
        shutil.copytree(config.THUMBNAIL_DIR, os.path.join(dest, "template_thumbnails"))
    if os.path.isfile(config.CONFIG_INI):
        shutil.copy2(config.CONFIG_INI, os.path.join(dest, "config.ini"))
    return dest


def _merge_registry_from_zip(z):
    os.makedirs(config.SERIAL_REGISTRY_DIR, exist_ok=True)
    tmpdir = tempfile.mkdtemp()
    stats = {"copied": 0, "merged": 0, "same": 0}
    try:
        for n in z.namelist():
            if not (n.startswith("serial_registry/") and n.endswith(".txt")):
                continue
            upc = n[len("serial_registry/"):-4]
            src = os.path.join(tmpdir, f"{upc}.txt")
            with open(src, "wb") as fh:
                fh.write(z.read(n))
            with R._thread_lock_for(upc):
                lock = R._acquire_file_lock(upc)
                try:
                    stats[merge_registry(src, os.path.join(config.SERIAL_REGISTRY_DIR, f"{upc}.txt"), False)] += 1
                finally:
                    R._release_file_lock(lock)
    finally:
        shutil.rmtree(tmpdir, ignore_errors=True)
    return stats


def _merge_sheet_logs_from_zip(z):
    """Add the backup's data sheet log lines that are missing here. Lines are only ever added."""
    logs, _ = backup.read_zip_sheets(z)
    stats = {"copied": 0, "merged": 0, "same": 0}
    for sheet, text in logs.items():
        dest = SHEETS._log_path(sheet)
        os.makedirs(os.path.dirname(dest), exist_ok=True)
        with SHEETS._lock:
            lock = R._acquire_file_lock(f"sheet_{sheet}")
            try:
                if not os.path.isfile(dest):
                    with open(dest, "w", encoding="utf-8") as fh:
                        fh.write(text)
                    stats["copied"] += 1
                    continue
                with open(dest, "r", encoding="utf-8", errors="replace") as fh:
                    have = set(fh.read().splitlines())
                missing = [ln for ln in text.splitlines() if ln.strip() and not ln.startswith("#") and ln not in have]
                if missing:
                    with open(dest, "a", encoding="utf-8") as fh:
                        fh.write("".join(ln + "\n" for ln in missing))
                    stats["merged"] += 1
                else:
                    stats["same"] += 1
            finally:
                R._release_file_lock(lock)
    return stats


def _copy_job(cur, new, job_number, job_cols):
    """Copy one job with its rolls and notes from cur into new. A job already in new keeps
    its id (so its activity lines still point at it) and gets cur's details."""
    row = cur.execute("SELECT * FROM jobs WHERE job_number=?", (job_number,)).fetchone()
    cols = [c for c in job_cols if c != "id"]
    have = new.execute("SELECT id FROM jobs WHERE job_number=?", (job_number,)).fetchone()
    if have:
        new_id = have[0]
        new.execute(f"UPDATE jobs SET {', '.join(c + '=?' for c in cols)} WHERE id=?",
                    [row[c] for c in cols] + [new_id])
        for t in JOB_TABLES:
            new.execute(f"DELETE FROM {t} WHERE job_id=?", (new_id,))
    else:
        new_id = new.execute(f"INSERT INTO jobs ({', '.join(cols)}) VALUES ({', '.join('?' * len(cols))})",
                             [row[c] for c in cols]).lastrowid
    add_ids = {}                                   # job_additions ids differ after the copy; rolls must follow
    for t in JOB_TABLES:
        if not _cols(cur, t):
            continue
        tcols = [c for c in _cols(new, t) if c in _cols(cur, t) and c not in ("id", "job_id")]
        for r in cur.execute(f"SELECT * FROM {t} WHERE job_id=?", (row["id"],)):
            vals = [r[c] for c in tcols]
            if t == "job_rolls" and "addition_id" in tcols:
                i = tcols.index("addition_id"); vals[i] = add_ids.get(vals[i])
            nid = new.execute(f"INSERT INTO {t} (job_id, {', '.join(tcols)}) VALUES (?, {', '.join('?' * len(tcols))})",
                              [new_id] + vals).lastrowid
            if t == "job_additions":
                add_ids[r["id"]] = nid
    return new_id


def _insert(conn, table, row, **changes):
    """Copy a row into conn's table, leaving out columns it doesn't have. Returns the new row's id."""
    vals = {k: v for k, v in {**dict(row), **changes}.items() if k in _cols(conn, table)}
    return conn.execute(f"INSERT INTO {table} ({', '.join(vals)}) VALUES ({', '.join('?' * len(vals))})",
                        list(vals.values())).lastrowid


def _restore_proofs(cur, new, kept=()):
    """Put the current proofs in the restored database, then add the ones only the backup has.
    The current ones win: their PDFs have been filed and moved since, so the backup's paths can be out of date.
    kept: the jobs copied from the current database. Returns how many versions came from the backup only."""
    if _cols(cur, "inlays"):
        untouched = _shipped_inlays()             # as they came with the app: a new install must not undo the backup's changes
        for r in cur.execute("SELECT * FROM inlays"):
            if tuple(r) in untouched and new.execute("SELECT 1 FROM inlays WHERE name=?", (r["name"],)).fetchone():
                continue
            new.execute("DELETE FROM inlays WHERE name=?", (r["name"],))
            _insert(new, "inlays", r)
    if _cols(cur, "proof_files"):                 # what is in the folder now, and what was hidden here
        for r in cur.execute("SELECT * FROM proof_files ORDER BY id"):
            new.execute("DELETE FROM proof_files WHERE path=?", (r["path"],))
            _insert(new, "proof_files", r, id=None)
    if not _cols(cur, "proof_log") or not cur.execute("SELECT 1 FROM proof_log").fetchone():
        if _cols(cur, "proof_tracked") and cur.execute("SELECT 1 FROM proof_followup_log UNION ALL SELECT 1 FROM proof_tracked").fetchone():
            _restore_followups(cur, new, {r["id"]: r["id"] for r in new.execute("SELECT id FROM proofs").fetchall()})
        return 0                                  # no proof was ever made here: the backup's stay as they are
    tables = ("proofs", "proof_versions", "proof_log")
    old = {t: new.execute(f"SELECT * FROM {t} ORDER BY id").fetchall() for t in tables}
    for t in reversed(tables):
        new.execute(f"DELETE FROM {t}")
    for t in tables:
        for r in cur.execute(f"SELECT * FROM {t} ORDER BY id"):
            _insert(new, t, r)
        # Ids of deleted drafts are not given out again, or a new proof would show the old one's history.
        new.execute("UPDATE sqlite_sequence SET seq=max(seq, ?) WHERE name=?",
                    ((cur.execute("SELECT seq FROM sqlite_sequence WHERE name=?", (t,)).fetchone() or [0])[0], t))
    here = {r["pf_number"]: r["proof_id"] for r in cur.execute("SELECT pf_number, proof_id FROM proof_versions")}
    deleted = {(r["proof_id"], r["version_id"]) for r in cur.execute("SELECT * FROM proof_log WHERE kind='deleted'")}
    proof_ids, joined, version_ids, stamp = {}, {}, {}, f"{datetime.now():%Y-%m-%d %H:%M:%S}"
    for p in old["proofs"]:
        versions = [v for v in old["proof_versions"] if v["proof_id"] == p["id"]]
        missing = [v for v in versions if v["pf_number"] not in here
                   and not (v["state"] == "draft" and (p["id"], v["id"]) in deleted)]
        if not missing:
            continue
        same = new.execute("SELECT id FROM proofs WHERE lower(customer)=lower(?) AND lower(item)=lower(?)",
                           (p["customer"], p["item"])).fetchone()
        pid = next((here[v["pf_number"]] for v in versions if v["pf_number"] in here), same and same["id"])
        joins = pid is not None
        if joins:                                 # the backup's versions go below the ones here, as older ones
            joined[p["id"]] = pid
            new.execute("UPDATE proof_versions SET n=-n WHERE proof_id=?", (pid,))
            new.execute("UPDATE proof_versions SET n=?-n WHERE proof_id=?", (len(missing), pid))
        else:
            pid = proof_ids[p["id"]] = _insert(new, "proofs", p, id=None)
        approved = joins and new.execute("SELECT 1 FROM proof_versions WHERE proof_id=? AND state='approved'", (pid,)).fetchone()
        for i, v in enumerate(sorted(missing, key=lambda v: v["n"]), 1):
            change = {"n": i} if joins else {}
            if joins and v["state"] != "superseded" and (approved or v["state"] != "approved"):
                change.update(state="superseded", superseded_at=stamp)
            version_ids[v["id"]] = _insert(new, "proof_versions", v, id=None, proof_id=pid, **change)
    owner = {r["id"]: r["proof_id"] for r in new.execute("SELECT id, proof_id FROM proof_versions")}
    for e in old["proof_log"]:
        vid = version_ids.get(e["version_id"])
        if not vid and (e["version_id"] or e["proof_id"] not in proof_ids):
            continue
        _insert(new, "proof_log", e, id=None, version_id=vid, proof_id=owner[vid] if vid else proof_ids[e["proof_id"]],
                detail=_renumber(e, version_ids))
    moved = {p["id"]: proof_ids.get(p["id"]) or next(
        (here[v["pf_number"]] for v in old["proof_versions"] if v["proof_id"] == p["id"] and v["pf_number"] in here), None)
        or joined.get(p["id"]) for p in old["proofs"]}
    for p in old["proofs"]:                       # a proof only the backup has still names the one it replaces by the backup's id
        if p["id"] in proof_ids and p["replaces_id"]:
            new.execute("UPDATE proofs SET replaces_id=? WHERE id=?", (moved.get(p["replaces_id"]), proof_ids[p["id"]]))
    _restore_followups(cur, new, moved)
    now_id = {r["pf_number"]: r["id"] for r in new.execute("SELECT id, pf_number FROM proof_versions")}
    _restore_asks(cur, new, version_ids, {v["id"]: now_id.get(v["pf_number"]) for v in old["proof_versions"]}, owner)
    for j in new.execute("SELECT id, job_number, proof_id FROM jobs WHERE proof_id IS NOT NULL").fetchall():
        if j["job_number"] not in kept:           # the backup's own jobs still name proofs by the backup's ids
            new.execute("UPDATE jobs SET proof_id=? WHERE id=?", (moved.get(j["proof_id"]), j["id"]))
    return len(version_ids)


def _restore_asks(cur, new, added, version_ids, owner):
    """The changes customers asked for: the ones here now, plus those about a version only the backup has.
    added: those versions. version_ids: {a version's id in the backup: its id in the restored database}. owner: {a version's id: its proof's}."""
    old = new.execute("SELECT * FROM proof_asks ORDER BY id").fetchall()
    here = cur.execute("SELECT * FROM proof_asks ORDER BY id").fetchall() if _cols(cur, "proof_asks") else []
    new.execute("DELETE FROM proof_asks")
    for r in here:
        _insert(new, "proof_asks", r)
    for r in old:
        if r["version_id"] in added:
            vid = version_ids[r["version_id"]]
            _insert(new, "proof_asks", r, id=None, proof_id=owner[vid], version_id=vid, filed_id=version_ids.get(r["filed_id"]))


def _restore_followups(cur, new, proof_ids):
    """Follow-ups and tracked items: the ones here now, plus what only the backup has. proof_ids: {a proof's id in the
    backup: its id in the restored database}."""
    tables = ("proof_tracked", "proof_followups", "proof_followup_log")
    old = {t: new.execute(f"SELECT * FROM {t} ORDER BY id").fetchall() for t in tables}
    here = {t: cur.execute(f"SELECT * FROM {t} ORDER BY id").fetchall() if _cols(cur, t) else [] for t in tables}
    for t in tables:
        new.execute(f"DELETE FROM {t}")
        for r in here[t]:
            _insert(new, t, r)
    what = lambda r: tuple(str(r[k] or "").lower() for k in ("customer", "item", "label_size"))
    items = {what(r): r["id"] for r in here["proof_tracked"]}
    dropped = {what(e) for e in here["proof_followup_log"] if e["event"] == "Stopped tracking"}
    tracked = {}
    for t in old["proof_tracked"]:
        tracked[t["id"]] = items.get(what(t)) or (None if what(t) in dropped else _insert(new, "proof_tracked", t, id=None))
    for f in old["proof_followups"]:
        ids = {"proof_id": proof_ids.get(f["proof_id"]), "tracked_id": tracked.get(f["tracked_id"])}
        if any(ids.values()) and not new.execute("SELECT 1 FROM proof_followups WHERE proof_id=? OR tracked_id=?", tuple(ids.values())).fetchone():
            _insert(new, "proof_followups", f, id=None, **ids)
    known = {tuple(e)[1:] for e in here["proof_followup_log"]}
    for e in old["proof_followup_log"]:
        if tuple(e)[1:] not in known:
            _insert(new, "proof_followup_log", e, id=None)


def _shipped_inlays():
    with closing(sqlite3.connect(":memory:")) as c:
        MIG._v7_inlays(c)
        MIG._v18_inlay_library(c)
        return set(c.execute("SELECT name, size_key, drawing FROM inlays"))


def _restore_activity(cur, new, id_map, jobs_too):
    """Add the activity lines the backup lacks, pointed at the right job. A dropped job's own lines are dropped with it."""
    line = lambda a, job_id: (a["ts"], job_id, a["kind"], a["actor"], a["message"])
    have = {line(a, a["job_id"]) for a in new.execute("SELECT * FROM activity")}
    has_changes = "changes" in _cols(cur, "activity")
    for a in cur.execute("SELECT * FROM activity ORDER BY id"):
        if a["job_id"] is not None and not jobs_too:
            continue
        row = line(a, id_map.get(a["job_id"]))
        if row not in have:
            new.execute("INSERT INTO activity (ts, job_id, kind, actor, message, changes) VALUES (?,?,?,?,?,?)",
                        row + (a["changes"] if has_changes else None,))


def _restore_reminders(cur, new, id_map):
    """Lines hidden with Later: as they are here now, so nothing brought back into sight is hidden again. Their key ends in the job's id."""
    if not _cols(cur, "attention_hidden"):
        return
    new.execute("DELETE FROM attention_hidden")
    for r in cur.execute("SELECT * FROM attention_hidden"):
        kind, _, job_id = r["key"].partition(":")
        if job_id.isdigit():
            if not id_map.get(int(job_id)):
                continue                          # its job was dropped
            job_id = id_map[int(job_id)]
        _insert(new, "attention_hidden", r, key=f"{kind}:{job_id}" if job_id else kind)


def _restore_stock(cur, new):
    """The stock list here now wins. Parts only the backup has are added, unless they came with the app and nobody changed
    them: those were deleted here on purpose. Untouched ones here don't replace the backup's, as on a new PC."""
    if not _cols(cur, "stock_parts"):
        return
    look = lambda r: tuple(r[c] for c in ("part_number", "label_size", "inlay", "notes", "source"))
    with closing(sqlite3.connect(":memory:")) as c:
        c.row_factory = sqlite3.Row
        STOCK.init_schema(c)
        STOCK.seed(c)
        shipped = {look(r) for r in c.execute("SELECT * FROM stock_parts")}
    untouched = lambda r: look(r) in shipped
    here = {r["match_key"]: r for r in cur.execute("SELECT * FROM stock_parts ORDER BY id")}
    for old in new.execute("SELECT * FROM stock_parts").fetchall():
        r = here.get(old["match_key"])
        if untouched(old) if r is None else not (untouched(r) and not untouched(old)):
            new.execute("DELETE FROM stock_parts WHERE id=?", (old["id"],))
    have = {r["match_key"] for r in new.execute("SELECT match_key FROM stock_parts")}
    for key, r in here.items():
        if key not in have:
            _insert(new, "stock_parts", r, id=None)


HELP_TABLES = ("help_images", "help_tips", "help_tip_history", "help_feedback")      # photos first: tips show them by id


def _restore_help(cur, new):
    """Help tips, their photos and history, and page feedback: everything here now, plus what only the backup has.
    What is here keeps its ids. The backup's rows get new ones, and their links to tips and photos follow."""
    if not all(_cols(cur, t) for t in HELP_TABLES):
        return                                    # Help was never opened here: the backup's stay as they are
    same = {"help_images": ("added_by", "added_at", "data"), "help_tips": ("created_by", "created_at"),
            "help_tip_history": ("changed_by", "changed_at", "action", "title", "body"),
            "help_feedback": ("page_id", "helpful", "note", "name", "at")}       # with the id: the same row in both
    who = lambda t, r: (r["id"], *(r[c] for c in same[t]))
    old = {t: new.execute(f"SELECT * FROM {t} ORDER BY id").fetchall() for t in HELP_TABLES}
    here = {}
    for t in HELP_TABLES:
        new.execute(f"DELETE FROM {t}")
        rows = cur.execute(f"SELECT * FROM {t} ORDER BY id").fetchall()
        here[t] = {who(t, r) for r in rows}
        for r in rows:
            _insert(new, t, r)
    ids = {t: {} for t in HELP_TABLES}
    photo = lambda text: re.sub(r"(\]\(upload/)(\d+)", lambda m: m[1] + str(ids["help_images"].get(int(m[2]), m[2])), text or "")
    for t in HELP_TABLES:
        for r in old[t]:
            if who(t, r) in here[t]:
                continue
            change = {"body": photo(r["body"])} if t in ("help_tips", "help_tip_history") else {}
            if t == "help_tip_history":
                change["tip_id"] = ids["help_tips"].get(r["tip_id"], r["tip_id"])
            ids[t][r["id"]] = _insert(new, t, r, id=None, **change)


def _renumber(entry, version_ids):
    """An approval's log line lists the versions it replaced by id, and undoing it reads them: point them at the new ids."""
    if entry["kind"] not in ("approved", "replaced"):
        return entry["detail"]
    try:
        d = json.loads(entry["detail"])
        d["superseded"] = [{**o, "id": version_ids[o["id"]]} for o in d["superseded"] if o["id"] in version_ids]
        return json.dumps(d)
    except (ValueError, KeyError, TypeError):
        return entry["detail"]


def _build_db(tmp, keep, plan):
    """Turn the backup's database (at tmp) into the one to install."""
    new = sqlite3.connect(tmp); new.row_factory = sqlite3.Row
    cur, proofs_added = None, 0
    try:
        for _v, _what, step in MIG.MIGRATIONS:    # an older backup gets every table and column this app has: a field it has
            step(new)                             # no place for would be left out below. Each is safe to run again at the next start
        DFILES.init_schema(new)                   # made at every start, not by a migration
        CHANGES.init_schema(new)
        CLOSE.init_schema(new)                    # closeout reports are made at every start;
        CUSTOM.init_schema(new)                   # the customer data sheets set up in Tools and the Help tips are made
        LOADS.init_schema(new)                    # (and what each printer was last given)
        HELP_STORE._ensure(new)                   # when first used, not by a migration
        ASKS.init_schema(new)                     # what customers asked to have changed: made at every start
        LINEUP.init_schema(new)                   # and so is the printer line-up
        CARE.init_schema(new)                     # and the printer cleanings
        TROUBLE.init_schema(new)                  # and the printer problems
        CAL.init_schema(new)                      # made at every start
        NAMES.init_schema(new)                    # joined customer names: made at every start
        OVERTIME.init_schema(new)                 # made at every start, not by a migration
        TRAINING.init_schema(new)
        CREW.init_schema(new)                     # who works where on each shift: made at every start
        QUALITY.init_schema(new)                  # and the quality problem log at every start
        ASK.init_schema(new)                      # and the questions on jobs at every start
        SETLOG.init_schema(new)                   # and who changed a setting at every start
        NOTICES.init_schema(new)
        ITEMS.init_schema(new)
        if plan["current_readable"]:
            cur = sqlite3.connect(config.DB_PATH); cur.row_factory = sqlite3.Row
        kept = []
        if cur:
            # Serial ranges: every one in the current database survives, whatever is chosen.
            scols = [c for c in _cols(new, "serial_allocations") if c in _cols(cur, "serial_allocations") and c != "id"]
            if scols:
                for r in cur.execute("SELECT * FROM serial_allocations"):
                    new.execute(f"INSERT OR IGNORE INTO serial_allocations ({', '.join(scols)}) "
                                f"VALUES ({', '.join('?' * len(scols))})", [r[c] for c in scols])
                    # One both have: written to the registry, or its conflict reviewed, since the backup.
                    new.execute("UPDATE serial_allocations SET registry_state=?, note=? WHERE upc=? AND job_number=? AND start=?",
                                (r["registry_state"], r["note"], r["upc"], r["job_number"], r["start"]))
            # Data sheet ranges (CDO, Venture...): the same, so a dropped job's numbers stay used.
            hcols = [c for c in _cols(new, "sheet_serials") if c in _cols(cur, "sheet_serials") and c != "id"]
            if hcols:
                for r in cur.execute("SELECT * FROM sheet_serials"):
                    new.execute(f"INSERT OR IGNORE INTO sheet_serials ({', '.join(hcols)}) "
                                f"VALUES ({', '.join('?' * len(hcols))})", [r[c] for c in hcols])
            CUSTOM.restore(cur, new)              # the sheets those numbers belong to
            if keep:
                job_cols = [c for c in _cols(new, "jobs") if c in _cols(cur, "jobs")]
                for j in plan["new_jobs"] + plan["changed_jobs"]:
                    _copy_job(cur, new, j["job_number"], job_cols)
                    kept.append(j["job_number"])
            by_number = {r["job_number"]: r["id"] for r in new.execute("SELECT id, job_number FROM jobs")}
            id_map = {r["id"]: by_number.get(r["job_number"]) for r in cur.execute("SELECT id, job_number FROM jobs")}
            _restore_activity(cur, new, id_map, keep or not plan["conflict"])
            _restore_reminders(cur, new, id_map)
            LINEUP.restore(cur, new, id_map)
            CARE.restore(cur, new)
            CAL.restore(cur, new)
            _restore_stock(cur, new)
            ITEMS.restore(cur, new)
            _restore_help(cur, new)
            NAMES.restore(cur, new)
            OVERTIME.restore(cur, new)
            TRAINING.restore(cur, new)
            CREW.restore(cur, new)                # after the people it points at
            QUALITY.restore(cur, new)
            NOTICES.restore(cur, new)
            PERSONS.restore(cur, new)
            proofs_added = _restore_proofs(cur, new, kept)
            # Settings: the current ones win (folder paths, schedule), job numbers never go back.
            for r in cur.execute("SELECT key, value FROM app_settings"):
                new.execute("INSERT OR REPLACE INTO app_settings (key, value) VALUES (?, ?)", (r["key"], r["value"]))
            SETLOG.restore(cur, new)
        top = 0
        for (num,) in list(new.execute("SELECT job_number FROM jobs")) + \
                (list(cur.execute("SELECT job_number FROM jobs")) if cur else []):
            try:
                top = max(top, int(str(num).split("-")[1]))
            except (IndexError, ValueError):
                pass
        for key in ("job_number_last", "job_number_floor"):
            for c in (new, cur):
                if c is None:
                    continue
                v = c.execute("SELECT value FROM app_settings WHERE key=?", (key,)).fetchone()
                if v and str(v[0]).isdigit():
                    top = max(top, int(v[0]))
        new.execute("INSERT OR REPLACE INTO app_settings (key, value) VALUES ('job_number_last', ?)", (str(top),))
        new.commit()
        return kept, proofs_added
    finally:
        new.close()
        if cur:
            cur.close()


def _install_db(tmp, readable):
    if readable:
        _copy_db(tmp, config.DB_PATH)
        return
    for ext in ("", "-wal", "-shm"):
        if os.path.isfile(config.DB_PATH + ext):
            os.remove(config.DB_PATH + ext)
    os.makedirs(os.path.dirname(config.DB_PATH) or ".", exist_ok=True)
    shutil.copy2(tmp, config.DB_PATH)


def apply_restore(zip_path, keep=None, allow_unverified=False, ask=None):
    """Restore. keep: True / False / None (ask if there is work since the backup).
    ask: function returning True (keep) or False (drop); used when keep is None."""
    if app_is_running():
        raise RestoreError(f"Job Manager is running (port {config.PORT}). Close its window first, then run this again.")
    plan = plan_restore(zip_path)
    if not plan["check"]["ok"] and not allow_unverified:
        raise RestoreError("This backup failed its check: " + str(plan["check"].get("error"))
                           + ". Pick an older backup, or run with --allow-unverified if it is the only one.")
    if plan["conflict"] and keep is None:
        if ask is None:
            raise RestoreError("There is work since this backup. Choose --keep-new-work or --drop-new-work.")
        keep = bool(ask(plan))
    keep = bool(keep) if plan["conflict"] else False
    safety = _safety_copy(plan["current_readable"])

    with zipfile.ZipFile(zip_path) as z:
        reg = _merge_registry_from_zip(z)
        sheet_logs = _merge_sheet_logs_from_zip(z)
        fd, tmp = tempfile.mkstemp(suffix=".db"); os.close(fd)
        with z.open("local.db") as src, open(tmp, "wb") as dst:
            shutil.copyfileobj(src, dst)
        try:
            kept, proofs_added = _build_db(tmp, keep, plan)
            _install_db(tmp, plan["current_readable"])
        finally:
            os.remove(tmp)
        thumbs = 0
        for n in z.namelist():
            if n.startswith("template_thumbnails/") and not n.endswith("/"):
                dest = os.path.join(config.THUMBNAIL_DIR, os.path.basename(n))
                if not os.path.exists(dest):
                    os.makedirs(config.THUMBNAIL_DIR, exist_ok=True)
                    with open(dest, "wb") as fh:
                        fh.write(z.read(n))
                    thumbs += 1
        config_note = "unchanged"
        if "config.ini" in z.namelist():
            data = z.read("config.ini")
            if not os.path.isfile(config.CONFIG_INI):
                with open(config.CONFIG_INI, "wb") as fh:
                    fh.write(data)
                config_note = "restored from the backup"
            elif open(config.CONFIG_INI, "rb").read() != data:
                with open(config.CONFIG_INI + ".from-backup", "wb") as fh:
                    fh.write(data)
                config_note = "kept the current one; the backup's is saved as config.ini.from-backup"

    after = next_starts(set(plan["next_before"]) | _all_upcs())
    went_back = {u: (plan["next_before"][u], after.get(u)) for u in plan["next_before"]
                 if after.get(u, 0) < plan["next_before"][u]}
    sheet_after = sheet_next_starts()
    sheets_went_back = {sh: (n, sheet_after.get(sh)) for sh, n in plan["sheet_next_before"].items()
                        if sheet_after.get(sh, 0) < n}
    dropped = [] if keep else plan["new_jobs"] + plan["changed_jobs"]

    choice = "no work since the backup" if not plan["conflict"] else ("kept work since the backup" if keep
                                                                       else f"dropped {len(dropped)} job(s) made or changed since the backup")
    with closing(sqlite3.connect(config.DB_PATH)) as conn:
        conn.execute("INSERT INTO activity (ts, job_id, kind, actor, message) VALUES (?,?,?,?,?)",
                     (datetime.now().strftime("%Y-%m-%d %H:%M:%S"), None, "restore", "Restore",
                      f"Restored from {os.path.basename(zip_path)} ({choice}). Safety copy: {safety}"))
        conn.commit()

    result = {"safety_copy": safety, "registry": reg, "kept_jobs": kept, "proofs_added": proofs_added, "dropped_jobs": dropped,
              "thumbnails_added": thumbs, "config": config_note, "serials_went_back": went_back,
              "next_after": after, "plan": plan, "sheet_logs": sheet_logs,
              "sheet_next_after": sheet_after, "sheets_went_back": sheets_went_back}
    with open(os.path.join(safety, "restore_log.txt"), "w", encoding="utf-8") as fh:
        fh.write(f"Restored {plan['zip']} at {datetime.now():%Y-%m-%d %H:%M:%S}\n{choice}\n")
        fh.write(f"Registry: {reg}\nData sheet logs: {sheet_logs}\nProof versions added from the backup: {proofs_added}\nconfig.ini: {config_note}\n")
        if dropped:
            fh.write("\nDropped jobs (their serials stay used; folders on the share untouched):\n")
            for j in dropped:
                fh.write(f"  {j['job_number']}  ticket {j['job_ticket']}  {j['customer']}  {j['folder_path']}\n")
        if went_back:
            fh.write(f"\nSERIALS WENT BACKWARDS (should never happen): {went_back}\n")
        if sheets_went_back:
            fh.write(f"\nDATA SHEET NUMBERS WENT BACKWARDS (should never happen): {sheets_went_back}\n")
    if sheets_went_back:
        raise RestoreError(f"Data sheet check failed after restore for {', '.join(sorted(sheets_went_back))}. Do not "
                           f"start the app; copy back the files in {safety} and ask for help.")
    if went_back:
        raise RestoreError(f"Serial check failed after restore for {len(went_back)} UPC(s). Do not start the app; "
                           f"copy back the files in {safety} and ask for help.")
    return result


def _ask(plan):
    while True:
        a = input(f"  Keep the {len(plan['new_jobs']) + len(plan['changed_jobs'])} job(s) above (K, recommended), "
                  "drop them (D), or quit (Q)? ").strip().lower()
        if a in ("k", "d"):
            return a == "k"
        if a == "q":
            raise RestoreError("Stopped. Nothing was changed.")


def main(argv=None):
    ap = argparse.ArgumentParser(description="Restore Job Manager from a backup zip")
    ap.add_argument("zip")
    ap.add_argument("--apply", action="store_true", help="actually restore (default is preview only)")
    g = ap.add_mutually_exclusive_group()
    g.add_argument("--keep-new-work", action="store_true")
    g.add_argument("--drop-new-work", action="store_true")
    ap.add_argument("--allow-unverified", action="store_true")
    a = ap.parse_args(argv)
    try:
        if not a.apply:
            print_plan(plan_restore(a.zip))
            print("  Preview only. Run again with --apply to restore.")
            return 0
        print_plan(plan_restore(a.zip))
        keep = True if a.keep_new_work else (False if a.drop_new_work else None)
        r = apply_restore(a.zip, keep=keep, allow_unverified=a.allow_unverified,
                          ask=_ask if sys.stdin.isatty() else None)
    except RestoreError as e:
        print(f"\n  [STOP] {e}")
        return 1
    print("\n  Restored.")
    print(f"  Safety copy of what was there before: {r['safety_copy']}")
    print(f"  Serial registry: {r['registry']['copied']} UPC files added, {r['registry']['merged']} merged, "
          f"{r['registry']['same']} already complete")
    if r["kept_jobs"]:
        print(f"  Kept {len(r['kept_jobs'])} job(s) made or changed since the backup")
    if r["dropped_jobs"]:
        print(f"  Dropped {len(r['dropped_jobs'])} job(s); listed in restore_log.txt in the safety copy")
    if r["proofs_added"]:
        print(f"  Added {r['proofs_added']} proof version(s) that only the backup had")
    print(f"  config.ini: {r['config']}")
    print("  Serial check: no UPC's next serial went backwards, and no data sheet series went back.")
    print("  Start Job Manager with run.bat.")
    return 0


if __name__ == "__main__":
    sys.exit(main())

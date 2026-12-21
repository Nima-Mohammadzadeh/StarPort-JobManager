"""
Adding more labels (a new serial range, rolls and data files) to a job that already exists.
"""
import json
import os
import threading
from types import SimpleNamespace

from generators import DATA_SHEETS, SEQ_SHEET_KEYS, db_file_split, go2_file_names, read_go2_epcs
from job_build import Build, Stop, refuse
import db as DB
import serial_store as SS
import sheet_serials as SHEETS_SEQ
from services.common import parse_int, actor, job_label, log_activity, now_str
from services.encoding import write_data_files, reserve_numbers, plan_rolls
from services.jobs import insert_rolls, load_job, job_total_qty, regenerate_sheets
from safe import explain


MAX_ADDITION = 1_000_000


_add_locks, _add_locks_guard = {}, threading.Lock()


def _add_lock(job_id):
    with _add_locks_guard:
        return _add_locks.setdefault(job_id, threading.Lock())


def add_data(job_id: int, data: dict) -> tuple[dict, int]:
    """Add `quantity` more labels to an existing job (standard, CDO or GO2).

    The job's own quantity / start serial are never changed. The extra labels get a new
    serial range (not necessarily next to the original), new rolls that continue the job's
    numbering, and new data files named _ADD<n>. Serials, once taken, are never released.
    data: quantity, reason, added_by, preview (True = report what would happen, reserve nothing),
    offline_start / offline_confirm (registry unreachable, same as a new job).

    Same shape as create_job: a list of steps, undone in one place if a later one fails."""
    build = Build()
    try:
        a = _read_addition(data or {})          # checks only; takes nothing
        with _add_lock(job_id):
            _load_job_for_addition(a, job_id)
            if a.preview:
                return _preview_addition(a), 200
            _take_addition_numbers(build, a)
            _write_addition_files(build, a)
            _save_addition(build, a)
            return _finish_addition(build, a)
    except Stop as stop:
        return stop.answer
    except Exception:
        build.rollback("addition failed unexpectedly")
        raise


def _read_addition(data) -> SimpleNamespace:
    a = SimpleNamespace()
    try:
        a.qty = parse_int(data.get("quantity"), "Quantity", required=True)
    except ValueError as e:
        raise refuse(explain(e), 400)
    if a.qty > MAX_ADDITION:
        raise refuse(f"Add at most {MAX_ADDITION:,} labels at a time.", 400)
    a.reason = (str(data.get("reason") or "")).strip()[:200] or None
    a.who = ((str(data.get("added_by") or "")).strip() or actor() or "")[:40] or None
    a.preview = bool(data.get("preview"))
    try:
        a.offline_start = parse_int(data.get("offline_start"), "Start serial") if data.get("offline_confirm") else None
    except ValueError as e:
        raise refuse(explain(e), 400)
    return a


def _load_job_for_addition(a, job_id):
    """The job as it is now, and where the addition continues from (addition number, next roll)."""
    with DB.connect() as conn:
        job = load_job(conn, job_id)
        if not job:
            raise refuse("Job not found", 404)
        if job["archived_at"]:
            raise refuse("This job is archived. Move it back to jobs before adding data.", 409)
        a.kind = "standard" if job["upc"] else job["data_sheet"] if job["data_sheet"] in DATA_SHEETS else None
        if not a.kind:
            raise refuse("This job has no encoded data (no UPC, no data sheet), so there is nothing to add to.", 400)
        a.folder = job["folder_path"]
        if not a.folder or not os.path.isdir(a.folder):
            raise refuse("The job folder isn't reachable from the host PC. Nothing was added.", 503)
        a.seq = (conn.execute("SELECT COALESCE(MAX(seq),0) FROM job_additions WHERE job_id=?", (job_id,)).fetchone()[0]) + 1
        a.first_roll = (conn.execute("SELECT COALESCE(MAX(roll_number),0) FROM job_rolls WHERE job_id=?", (job_id,)).fetchone()[0]) + 1
        a.total_before = job_total_qty(conn, job)
    a.job, a.job_id = job, job_id
    a.lpr, a.qty_db, a.tag = job["lpr"] or 0, job["qty_db"], f"_ADD{a.seq}"
    a.label = f"{job['job_ticket'] or job['job_number']}{a.tag}"


def _preview_addition(a) -> dict:
    """What adding would do. Reserves nothing."""
    job, qty = a.job, a.qty
    n_rolls = -(-qty // a.lpr) if a.lpr > 0 else 0
    n_files = len(db_file_split(qty, a.qty_db))
    suffix = lambda i: f"_DB{i}" if n_files > 1 else ""
    out = {"preview": True, "quantity": qty, "new_total": a.total_before + qty, "seq": a.seq,
           "first_roll": a.first_roll if n_rolls else None,
           "last_roll": a.first_roll + n_rolls - 1 if n_rolls else None, "rolls": n_rolls}
    if a.kind == "standard":
        nxt = SS.next_start(job["upc"])
        out.update(serial_start=nxt, serial_end=nxt + qty - 1,
                   files=[f"{job['upc']}{a.tag}{suffix(i)}.xlsx" for i in range(1, n_files + 1)])
        if nxt + qty - 1 > SS.MAX_SERIAL:
            raise refuse("That range runs past the largest serial an EPC can hold.", 400)
    elif a.kind in SEQ_SHEET_KEYS:
        nxt = SHEETS_SEQ.next_start(a.kind)
        out.update(serial_start=nxt, serial_end=nxt + qty - 1, files=go2_file_names(a.label, n_files))
    else:
        out.update(serial_start=None, serial_end=None, files=go2_file_names(a.label, n_files))
    return out


def _take_addition_numbers(build, a):
    job = a.job
    opts = {"offline_start": a.offline_start} if a.kind == "standard" else {}
    try:
        alloc = reserve_numbers(build, a.kind, job["upc"], job["job_number"], a.qty, f"addition #{a.seq}", a.who, **opts)
    except SS.SerialsOffline as e:
        raise build.stop(f"{explain(e)} Nothing was added.", 423, serial_offline=True, **e.info)
    except (ValueError, SHEETS_SEQ.SheetSerialError) as e:
        raise build.stop(explain(e), 400)
    except Exception as e:
        raise build.stop(f"Serial allocation failed, nothing was added: {explain(e)}", 500)
    if a.kind == "standard" and alloc["offline"]:
        build.warn("Added while the serial registry was offline. The range is saved in the app "
                   "database and will be written to the registry when it is back.")
    a.start = alloc["start"] if alloc else None
    a.end = a.start + a.qty - 1 if a.start else None


def _write_addition_files(build, a):
    """New rolls that continue the numbering, and new _ADD<n> data files. Existing files are never changed."""
    job, start, end = a.job, a.start, a.end
    a.rolls = plan_rolls(a.kind, job["upc"], start, a.qty, a.lpr, a.first_roll) if a.lpr else []
    try:
        opts = ({"tag": a.tag} if a.kind == "standard"
                else {"exclude": read_go2_epcs(a.folder)} if a.kind not in SEQ_SHEET_KEYS else {})
        gen = write_data_files(a.kind, a.folder, job["upc"], a.label, start, a.qty, a.qty_db, **opts)
    except Exception as e:
        raise build.stop(f"The data files could not be written, so nothing was added: {explain(e)}"
                         + (f" Serials {start:,}–{end:,} stay recorded as used, so they are never handed out again." if start else ""),
                         500, because=f"addition data not written for {job['job_number']}")
    a.files = gen["files"]
    a.names = [os.path.basename(f) for f in a.files]

    def remove_files(why):
        for f in a.files:
            try: os.remove(f)
            except OSError: pass
    build.took("data files", undo=remove_files)


def _save_addition(build, a):
    job, job_id, qty, start, end, rolls = a.job, a.job_id, a.qty, a.start, a.end, a.rolls
    with DB.connect() as conn:
        try:
            ts = now_str()
            cur = conn.execute(
                "INSERT INTO job_additions (job_id, seq, quantity, serial_start, serial_end, first_roll, last_roll,"
                " files, reason, added_by, created_at) VALUES (?,?,?,?,?,?,?,?,?,?,?)",
                (job_id, a.seq, qty, start, end, rolls[0]["roll_number"] if rolls else 0,
                 rolls[-1]["roll_number"] if rolls else 0, json.dumps(a.names), a.reason, a.who, ts))
            add_id = cur.lastrowid
            insert_rolls(conn, job_id, rolls, addition_id=add_id)
            reopened = job["status"] == "Complete"
            if reopened:
                conn.execute("UPDATE jobs SET status='In Progress', completed_at=NULL WHERE id=?", (job_id,))
            conn.execute("UPDATE jobs SET updated_at=? WHERE id=?", (ts, job_id))
            log_activity(conn, "data_added", job_id,
                         f"{job_label(job)}: added {qty:,} labels"
                         + (f", serials {start:,}–{end:,}" if start else "")
                         + (f", rolls {rolls[0]['roll_number']}–{rolls[-1]['roll_number']}" if rolls else "")
                         + (" (job reopened)" if reopened else "")
                         + (f" — {a.reason}" if a.reason else ""), a.who)
            conn.commit()
            a.addition = dict(conn.execute("SELECT * FROM job_additions WHERE id=?", (add_id,)).fetchone())
            a.saved = load_job(conn, job_id)
        except Exception as e:
            conn.rollback()
            raise build.stop(f"The addition could not be saved, so nothing was added: {explain(e)}"
                             + (f" Serials {start:,}–{end:,} stay recorded as used." if start else ""),
                             500, because=f"addition not saved for {job['job_number']}")
    build.keep()                    # saved: the files and numbers now belong to the job


def _finish_addition(build, a):
    try:
        for m in regenerate_sheets(a.job_id):
            build.warn(f"Checklist / QC sheet not rewritten: {m}")
    except Exception as e:
        build.warn(f"Checklist / QC sheet not rewritten: {explain(e)}")
    return {"success": True, "addition": a.addition, "job": a.saved, "rolls_added": len(a.rolls),
            "files": a.names, "warnings": build.warnings}, 201

"""
Roll tracking API, the printer board and the floor page's job list.
"""
import re

from flask import Blueprint, jsonify, request

import db as DB
import db_guide as DBG
from routes.common import err, reply
from services.common import actor, job_label, log_activity, now_str
from services.jobs import ROLL_SUMMARY, load_job, db_guide, ensure_rolls
from services.rolls import _db_need_answer, lock_job, reopen_if_rolls_unfinished, roll_edit_blocked, roll_progress, set_rolls
from services.settings import get_settings


bp = Blueprint("rolls", __name__)


@bp.route("/api/jobs/<int:job_id>/rolls/<int:roll_number>", methods=["POST"])
def api_roll_update(job_id, roll_number):
    data = request.get_json(silent=True) or {}
    return reply(set_rolls(job_id, [roll_number], data.get("status", "complete"),
                      (data.get("operator") or "").strip()[:40] or actor(),
                      (data.get("note") or "").strip()[:2000], db_ack=data.get("db_ack") or []))


@bp.route("/api/jobs/<int:job_id>/rolls/<int:roll_number>/printer", methods=["POST"])
def api_roll_printer(job_id, roll_number):
    """Put a roll on a printer (or take it off). Assigning a roll that hasn't started also starts it,
    so an encoder only has to say which printer they are loading it on."""
    data = request.get_json(silent=True) or {}
    printer = " ".join(str(data.get("printer") or "").split())[:30]
    who = (data.get("operator") or "").strip()[:40] or actor()
    with DB.connect() as conn:
        job = load_job(conn, job_id)
        if not job:
            return err("Job not found", 404)
        if (blocked := roll_edit_blocked(job)):
            return reply(blocked)
        ensure_rolls(conn, job)
        job = lock_job(conn, job_id)
        if not job:
            return err("Job not found", 404)
        row = conn.execute("SELECT status, printer FROM job_rolls WHERE job_id=? AND roll_number=?",
                           (job_id, roll_number)).fetchone()
        if not row:
            return err("Roll not found", 404)
        if row["status"] in ("complete", "verified"):
            return err("This roll is done. Reopen it before changing its printer.", 400)
        ts = now_str()
        if printer:
            need = DBG.start_need(db_guide(conn, job), roll_number, printer)
            if need and str(data.get("db_ack") or "") != need["key"]:
                conn.rollback()
                return reply(_db_need_answer("db_change", [need], printer))
            if need:
                DBG.record(conn, job_id, "loaded", ts, who, roll_number, printer, need["key"], need["name"])
                log_activity(conn, "db_load", job_id, f"{job_label(job)}: {need['label']} loaded on {printer} "
                             f"for roll {roll_number}", who)
            if row["status"] == "pending":
                conn.execute("""UPDATE job_rolls SET printer=?, status='running', started_at=?, started_by=?
                            WHERE job_id=? AND roll_number=?""", (printer, ts, who, job_id, roll_number))
                if job["status"] == "Pending":
                    conn.execute("UPDATE jobs SET status='In Progress' WHERE id=?", (job_id,))
            else:
                conn.execute("UPDATE job_rolls SET printer=? WHERE job_id=? AND roll_number=?",
                             (printer, job_id, roll_number))
            msg = f"{job_label(job)}: roll {roll_number} on {printer}"
        else:
            conn.execute("UPDATE job_rolls SET printer=NULL WHERE job_id=? AND roll_number=?", (job_id, roll_number))
            msg = f"{job_label(job)}: roll {roll_number} taken off {row['printer'] or 'its printer'}"
        conn.execute("UPDATE jobs SET updated_at=? WHERE id=?", (ts, job_id))
        log_activity(conn, "roll_start", job_id, msg + roll_progress(conn, job_id), who)
        conn.commit()
    return jsonify({"success": True, "printer": printer or None})


@bp.route("/api/printers")
def api_printers():
    """The configured printers and what each one is running right now (for the printer board)."""
    names = [n for n in get_settings()["printers"].split("\n") if n.strip()]
    with DB.connect() as conn:
        busy = [dict(r) for r in conn.execute("""
        SELECT r.printer, r.job_id, r.roll_number, r.quantity, r.status, r.started_by, r.started_at,
               j.customer, j.job_ticket, j.job_number, j.qty_db, j.upc,
               (SELECT COALESCE(SUM(x.quantity), 0) FROM job_rolls x
                 WHERE x.job_id = r.job_id AND x.roll_number < r.roll_number) AS rec_before,
               (SELECT COALESCE(SUM(x.quantity), 0) FROM job_rolls x WHERE x.job_id = r.job_id) AS job_total
        FROM job_rolls r JOIN jobs j ON j.id = r.job_id
        WHERE r.printer IS NOT NULL AND r.printer != '' AND r.status IN ('running', 'paused')
          AND j.archived_at IS NULL
        ORDER BY r.started_at""")]
    known = {n.lower() for n in names}
    extra = sorted({b["printer"] for b in busy if b["printer"].lower() not in known})
    return jsonify({"printers": names + extra, "busy": busy})


@bp.route("/api/floor/config")
def api_floor_config():
    """What the floor page (Zebra handhelds) needs to start: who can sign actions, and the printers."""
    s = get_settings()
    return jsonify({"encoders": [n for n in s["encoders"].split("\n") if n.strip()],
                    "printers": [n for n in s["printers"].split("\n") if n.strip()]})


@bp.route("/api/jobs/<int:job_id>/rolls/bulk", methods=["POST"])
def api_rolls_bulk(job_id):
    """Set any selection of rolls to pending / running / complete in one go."""
    data = request.get_json(silent=True) or {}
    nums = data.get("roll_numbers") or []
    try:
        nums = sorted({int(n) for n in nums})
    except (TypeError, ValueError):
        return err("Bad roll numbers")
    if not nums:
        return err("Select at least one roll")
    return reply(set_rolls(job_id, nums, data.get("status", "complete"),
                      (data.get("operator") or "").strip()[:40] or actor()))


@bp.route("/api/jobs/<int:job_id>/rolls/done-through", methods=["POST"])
def api_rolls_done_through(job_id):
    """Catch-up: mark every unfinished roll up to and including roll N as done."""
    data = request.get_json(silent=True) or {}
    try:
        upto = int(data.get("roll_number"))
    except (TypeError, ValueError):
        return err("Enter a roll number")
    with DB.connect() as conn:
        job = load_job(conn, job_id)
        if not job:
            return err("Job not found", 404)
        if (blocked := roll_edit_blocked(job)):
            return reply(blocked)
        ensure_rolls(conn, job)
        job = lock_job(conn, job_id)
        if not job:
            return err("Job not found", 404)
        who = (data.get("operator") or "").strip()[:40] or actor()
        ts = now_str()
        # started_at/by filled in too so duration reporting works for caught-up rolls.
        cur = conn.execute("""UPDATE job_rolls SET status='complete', completed_at=?, completed_by=?,
                          started_at=COALESCE(started_at, ?), started_by=COALESCE(started_by, ?)
                          WHERE job_id=? AND roll_number<=? AND status='pending'""",
                           (ts, who, ts, who, job_id, upto))
        if cur.rowcount:
            if job["status"] == "Pending":
                conn.execute("UPDATE jobs SET status='In Progress' WHERE id=?", (job_id,))
            conn.execute("UPDATE jobs SET updated_at=? WHERE id=?", (now_str(), job_id))
            reopen_if_rolls_unfinished(conn, job, who)
            log_activity(conn, "roll", job_id, f"{job_label(job)}: {cur.rowcount} rolls done through roll {upto}"
                         + roll_progress(conn, job_id), who)
        conn.commit()
    return jsonify({"success": True, "marked": cur.rowcount})


@bp.route("/api/floor")
def api_floor():
    """Open jobs that have rolls, with progress, next roll and note counts."""
    with DB.connect() as conn:
        rows = [dict(r) for r in conn.execute(f"""
        SELECT j.id, j.job_number, j.job_ticket, j.customer, j.title, j.status, j.due_date,
               j.label_size, j.inlay_type, j.upc, j.created_at, j.notes, {ROLL_SUMMARY},
               (SELECT MIN(roll_number) FROM job_rolls r WHERE r.job_id=j.id AND r.status='pending') AS next_roll,
               (SELECT GROUP_CONCAT(roll_number || ':' || COALESCE(started_by, '') || ':' || COALESCE(printer, ''), ',') FROM job_rolls r
                  WHERE r.job_id=j.id AND r.status='running') AS running_rolls,
               (SELECT COUNT(*) FROM job_rolls r WHERE r.job_id=j.id AND r.status='paused') AS paused_count,
               (SELECT COUNT(*) FROM job_notes n WHERE n.job_id=j.id) AS note_count,
               (SELECT COUNT(*) FROM job_notes n WHERE n.job_id=j.id AND n.important=1) AS important_count,
               (SELECT MAX(ts) FROM activity a WHERE a.job_id=j.id) AS last_activity
        FROM jobs j
        WHERE j.archived_at IS NULL AND j.status IN ('Pending','In Progress','On Hold')
          AND EXISTS (SELECT 1 FROM job_rolls r WHERE r.job_id=j.id)""")]
    order = {"In Progress": 0, "On Hold": 1, "Pending": 2}
    # In Progress / On Hold: most recently touched first. Pending: oldest first.
    running = sorted([r for r in rows if r["status"] != "Pending"],
                     key=lambda r: (order[r["status"]], -(_ts_num(r["last_activity"]))))
    queued = sorted([r for r in rows if r["status"] == "Pending"], key=lambda r: r["created_at"])
    return jsonify({"jobs": running + queued})


def _ts_num(ts):
    return int(re.sub(r"\D", "", ts or "") or 0)

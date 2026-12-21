"""
Roll tracking API, the printer board and the floor page's job list.
"""
import re

from flask import Blueprint, jsonify, request

import db as DB
from routes.common import err, reply
from services.common import requested_by
from services.jobs import ROLL_SUMMARY
from services.rolls import assign_printer, done_through, set_rolls
from services.settings import get_settings, name_list


bp = Blueprint("rolls", __name__)


@bp.route("/api/jobs/<int:job_id>/rolls/<int:roll_number>", methods=["POST"])
def api_roll_update(job_id, roll_number):
    data = request.get_json(silent=True) or {}
    return reply(set_rolls(job_id, [roll_number], data.get("status", "complete"), requested_by(data),
                           (data.get("note") or "").strip()[:2000], db_ack=data.get("db_ack") or []))


@bp.route("/api/jobs/<int:job_id>/rolls/<int:roll_number>/printer", methods=["POST"])
def api_roll_printer(job_id, roll_number):
    """Put a roll on a printer (or take it off). See services.rolls.assign_printer."""
    data = request.get_json(silent=True) or {}
    printer = " ".join(str(data.get("printer") or "").split())[:30]
    return reply(assign_printer(job_id, roll_number, printer, requested_by(data), data.get("db_ack")))


@bp.route("/api/printers")
def api_printers():
    """The configured printers and what each one is running right now (for the printer board)."""
    names = name_list(get_settings()["printers"])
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
    return jsonify({"encoders": name_list(s["encoders"]), "printers": name_list(s["printers"])})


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
                            requested_by(data)))


@bp.route("/api/jobs/<int:job_id>/rolls/done-through", methods=["POST"])
def api_rolls_done_through(job_id):
    """Catch-up: mark every unfinished roll up to and including roll N as done."""
    data = request.get_json(silent=True) or {}
    try:
        upto = int(data.get("roll_number"))
    except (TypeError, ValueError):
        return err("Enter a roll number")
    return reply(done_through(job_id, upto, requested_by(data)))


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

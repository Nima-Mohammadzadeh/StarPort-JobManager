"""
Rewind page API (tablets and phones opened by QR code): job list, one job, tag lookup.
"""
from flask import Blueprint, jsonify, request

from generators import production_qty
import db as DB
import db_guide as DBG
import ribbon as RIBBON
from routes.common import err, json_body
from services.common import now_str
from services.jobs import job_total_qty, load_job, list_notes, db_guide, ensure_rolls
from services.ribbon_stock import ribbon_estimate
from services.tag_lookup import lookup_tag


bp = Blueprint("rewind", __name__)


_REWIND_FIELDS = """j.id, j.job_number, j.job_ticket, j.customer, j.title, j.status, j.job_type, j.upc, j.label_size,
    j.inlay_type, j.quantity, j.lpr, j.overage_pct, j.due_date, j.part_number, j.po_number, j.created_at,
    j.updated_at, j.priority_rank"""


@bp.route("/api/rewind/jobs")
def api_rewind_jobs():
    """Jobs the rewind operators pick from.
    view=open (default): every open job in encoding: priority jobs first, then In Progress,
    then newest first, so a job created a minute ago is near the top.
    view=running: only jobs marked In Progress. view=done: recently completed."""
    view = request.args.get("view", "open")
    where = {"done": "j.status='Complete'",
             "open": "j.status IN ('Pending','In Progress','On Hold')"}.get(view, "j.status='In Progress'")
    order = ("j.updated_at DESC LIMIT 40" if view == "done" else
             "(j.priority_rank IS NULL), j.priority_rank, CASE j.status WHEN 'In Progress' THEN 0 "
             "WHEN 'Pending' THEN 1 ELSE 2 END, j.created_at DESC")
    with DB.connect() as conn:
        rows = [dict(r) for r in conn.execute(f"""SELECT {_REWIND_FIELDS},
        (SELECT COUNT(*) FROM job_rolls r WHERE r.job_id=j.id) AS roll_total,
        (SELECT COUNT(*) FROM job_rolls r WHERE r.job_id=j.id AND r.status IN ('complete','verified')) AS roll_done,
        (SELECT COUNT(*) FROM job_rolls r WHERE r.job_id=j.id AND r.status IN ('running','paused')) AS roll_running,
        (SELECT COUNT(*) FROM job_notes n WHERE n.job_id=j.id AND n.important=1) AS important_count,
        (SELECT COUNT(*) FROM job_notes n WHERE n.job_id=j.id) AS note_count
        FROM jobs j WHERE j.archived_at IS NULL AND {where} ORDER BY {order}""")]
        count = lambda w: conn.execute(f"SELECT COUNT(*) FROM jobs j WHERE j.archived_at IS NULL AND {w}").fetchone()[0]
        counts = {"running": count("j.status='In Progress'"), "open": count("j.status IN ('Pending','In Progress','On Hold')")}
    return jsonify({"jobs": rows, "counts": counts, "open_count": counts["open"], "now": now_str()})


@bp.route("/api/rewind/jobs/<int:job_id>")
def api_rewind_job(job_id):
    """One job with its roll data and notes. Light on purpose: no file listing."""
    with DB.connect() as conn:
        row = conn.execute(f"SELECT {_REWIND_FIELDS}, j.notes AS ticket_notes, j.archived_at, j.inlay_type, "
                           "j.material, j.ribbon_color, j.ribbon "
                           "FROM jobs j WHERE j.id=?", (job_id,)).fetchone()
        if not row:
            return err("Job not found", 404)
        job = RIBBON.with_ribbon(dict(row))
        full = load_job(conn, job_id)
        job["ribbon_use"] = ribbon_estimate(job, job_total_qty(conn, full) if full and full.get("quantity") else None)
        rolls = ensure_rolls(conn, full)
        notes = list_notes(conn, job_id)
        guide = DBG.public(db_guide(conn, full, rolls))
    keep = ("roll_number", "quantity", "serial_start", "serial_end", "epc_start", "epc_end", "status",
            "started_at", "started_by", "paused_at", "paused_by", "completed_at", "completed_by", "printer")
    return jsonify({"job": job, "rolls": [{k: r.get(k) for k in keep} for r in rolls], "notes": notes, "db_guide": guide,
                    "total_qty": production_qty(job["quantity"] or 0, job["overage_pct"] or 0) if job["quantity"] else None})


@bp.route("/api/rewind/lookup", methods=["POST"])
def api_rewind_lookup():
    data = json_body()
    jid = data.get("job_id")
    with DB.connect() as conn:
        return jsonify(lookup_tag(conn, str(data.get("raw") or ""), int(jid) if str(jid or "").isdigit() else None))

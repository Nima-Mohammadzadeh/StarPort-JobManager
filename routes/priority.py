"""
Priority list API.
"""
from flask import Blueprint, jsonify, request

import db as DB
from routes.common import err
from services.common import job_label, log_activity
from services.jobs import ROLL_SUMMARY, bump_priority, load_job, renumber_priority


bp = Blueprint("priority", __name__)


@bp.route("/api/priority")
def api_priority():
    with DB.connect() as conn:
        rows = [dict(r) for r in conn.execute(f"""SELECT j.id, j.job_number, j.job_ticket, j.customer, j.title,
        j.status, j.due_date, j.priority_rank, {ROLL_SUMMARY} FROM jobs j
        WHERE j.priority_rank IS NOT NULL AND j.archived_at IS NULL ORDER BY j.priority_rank""")]
    return jsonify({"jobs": rows})


@bp.route("/api/priority", methods=["POST"])
def api_priority_change():
    """{action: add | remove | order, job_id, ids: [...]}"""
    data = request.get_json(silent=True) or {}
    action, jid = data.get("action"), data.get("job_id")
    with DB.connect() as conn:
        if action in ("add", "remove"):
            job = load_job(conn, int(jid or 0))
            if not job:
                return err("Job not found", 404)
            if action == "add":
                if job["archived_at"]:
                    return err("Archived jobs can't be prioritized")
                if job["priority_rank"] is None:
                    top = conn.execute("SELECT COALESCE(MAX(priority_rank), 0) FROM jobs WHERE archived_at IS NULL").fetchone()[0]
                    pos = data.get("position")
                    if pos == "top":
                        conn.execute("UPDATE jobs SET priority_rank=priority_rank+1 WHERE priority_rank IS NOT NULL")
                        conn.execute("UPDATE jobs SET priority_rank=1 WHERE id=?", (job["id"],))
                    else:
                        conn.execute("UPDATE jobs SET priority_rank=? WHERE id=?", (top + 1, job["id"]))
                    renumber_priority(conn)
                    rank = conn.execute("SELECT priority_rank FROM jobs WHERE id=?", (job["id"],)).fetchone()[0]
                    log_activity(conn, "priority", job["id"], f"{job_label(job)} added to priority list at #{rank}")
            else:
                conn.execute("UPDATE jobs SET priority_rank=NULL WHERE id=?", (job["id"],))
                renumber_priority(conn)
                log_activity(conn, "priority", job["id"], f"{job_label(job)} removed from priority list")
        elif action == "order":
            ids = [int(i) for i in data.get("ids") or []]
            current = {r[0] for r in conn.execute("SELECT id FROM jobs WHERE priority_rank IS NOT NULL AND archived_at IS NULL")}
            ids = [i for i in ids if i in current] + sorted(current - set(ids))
            for rank, i in enumerate(ids, start=1):
                conn.execute("UPDATE jobs SET priority_rank=? WHERE id=?", (rank, i))
            moved = data.get("moved_id")
            if moved and int(moved) in current:
                job = load_job(conn, int(moved))
                log_activity(conn, "priority", job["id"], f"{job_label(job)} moved to #{ids.index(int(moved)) + 1} in priority")
        else:
            return err("Unknown action")
        bump_priority(conn)
        conn.commit()
    return api_priority()

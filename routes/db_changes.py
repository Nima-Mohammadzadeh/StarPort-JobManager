"""
Database change guidance API (db_guide.py): which data file each roll prints from, confirmations and reports.
"""
from flask import Blueprint, jsonify, request

import db as DB
import db_guide as DBG
from routes.common import err, reply
from services.common import actor, job_label, log_activity, now_str
from services.jobs import load_job, db_guide, ensure_rolls
from services.rolls import lock_job, roll_edit_blocked


bp = Blueprint("db_changes", __name__)


def _db_job(conn, job_id):
    job = load_job(conn, job_id)
    if not job:
        return None, err("Job not found", 404)
    return job, None


@bp.route("/api/jobs/<int:job_id>/db-guide")
def api_db_guide(job_id):
    with DB.connect() as conn:
        job, bad = _db_job(conn, job_id)
        if bad:
            return bad
        return jsonify({"db_guide": DBG.public(db_guide(conn, job))})


@bp.route("/api/jobs/<int:job_id>/rolls/<int:roll_number>/db-confirm", methods=["POST"])
def api_db_confirm(job_id, roll_number):
    """An encoder confirms which database is loaded for a roll: the roll's own file (a roll started without the
    question, or after a printer swap) or the next file inside a roll that crosses two."""
    data = request.get_json(silent=True) or {}
    who = (data.get("operator") or "").strip()[:40] or actor()
    key = str(data.get("file_key") or "")
    with DB.connect() as conn:
        job, bad = _db_job(conn, job_id)
        if bad:
            return bad
        if (blocked := roll_edit_blocked(job)):
            return reply(blocked)
        ensure_rolls(conn, job)
        job = lock_job(conn, job_id)
        row = conn.execute("SELECT status, printer FROM job_rolls WHERE job_id=? AND roll_number=?",
                           (job_id, roll_number)).fetchone()
        if not row:
            conn.rollback()
            return err("Roll not found", 404)
        guide = db_guide(conn, job)
        segs = (guide or {}).get("rolls", {}).get(roll_number) or []
        seg = next((x for x in segs if x["key"] == key), None)
        if not seg:
            conn.rollback()
            return err("That database is not used by this roll.", 400)
        if row["status"] in ("complete", "verified"):
            conn.rollback()
            return err("This roll is done. Reopen it first.", 400)
        f = guide["file_by_key"][key]
        kind = "switch" if seg is not segs[0] else "loaded"
        DBG.record(conn, job_id, kind, now_str(), who, roll_number, row["printer"], key, f["name"])
        log_activity(conn, "db_load", job_id, f"{job_label(job)}: roll {roll_number} "
                     + (f"switched to {f['label']}" if kind == "switch" else f"confirmed on {f['label']}")
                     + (f" on {row['printer']}" if row["printer"] else ""), who)
        conn.execute("UPDATE jobs SET updated_at=? WHERE id=?", (now_str(), job_id))
        conn.commit()
        return jsonify({"success": True, "db_guide": DBG.public(db_guide(conn, job))})


@bp.route("/api/jobs/<int:job_id>/db-issues", methods=["POST"])
def api_db_issue(job_id):
    """Report a problem on a roll: partial roll, damaged labels, reprint, quantity change, database mismatch.
    Recorded for traceability (database history, roll note, activity). Serials, rolls and files are not changed."""
    data = request.get_json(silent=True) or {}
    who = (data.get("operator") or "").strip()[:40] or actor()
    kind = str(data.get("issue") or "")
    if kind not in DBG.ISSUES:
        return err("Pick what happened.")
    note = (data.get("note") or "").strip()[:1000]
    count = data.get("count")
    try:
        count = int(count) if str(count or "").strip() else None
    except (TypeError, ValueError):
        return err("Labels affected must be a whole number.")
    if count is not None and count < 0:
        return err("Labels affected can't be negative.")
    if kind in ("other", "mismatch") and not note:
        return err("Write what happened.")
    roll = data.get("roll_number")
    with DB.connect() as conn:
        job, bad = _db_job(conn, job_id)
        if bad:
            return bad
        rolls = ensure_rolls(conn, job)
        r = None
        if roll not in (None, ""):
            try:
                roll = int(roll)
            except (TypeError, ValueError):
                return err("Bad roll number")
            r = next((x for x in rolls if x["roll_number"] == roll), None)
            if not r:
                return err("Roll not found", 404)
            if count is not None and count > r["quantity"]:
                return err(f"Roll {roll} has {r['quantity']:,} labels.")
        guide = db_guide(conn, job, rolls)
        key = (guide["roll_now"].get(roll) if guide and r else None)
        fname = guide["file_by_key"][key]["name"] if key else None
        ts = now_str()
        DBG.record(conn, job_id, "issue", ts, who, roll if r else None, r["printer"] if r else None, key, fname,
                   issue=kind, count=count, note=note)
        text = DBG.ISSUES[kind] + (f": {count:,} labels" if count is not None else "") + (f". {note}" if note else "")
        important = kind in ("mismatch", "quantity") or bool(data.get("important"))
        conn.execute("INSERT INTO job_notes (job_id, roll_number, author, body, important, created_at) VALUES (?,?,?,?,?,?)",
                     (job_id, roll if r else None, who, text[:2000], 1 if important else 0, ts))
        log_activity(conn, "db_issue", job_id, f"{job_label(job)}{f' roll {roll}' if r else ''}: {text[:120]}", who)
        conn.execute("UPDATE jobs SET updated_at=? WHERE id=?", (ts, job_id))
        conn.commit()
        return jsonify({"success": True, "db_guide": DBG.public(db_guide(conn, job))})


@bp.route("/api/jobs/<int:job_id>/db-check", methods=["POST"])
def api_db_check(job_id):
    """Read every data file and compare it with the plan (records, and serials for UPC jobs). Read only."""
    data = request.get_json(silent=True) or {}
    who = (data.get("operator") or "").strip()[:40] or actor()
    with DB.connect() as conn:
        job, bad = _db_job(conn, job_id)
        if bad:
            return bad
        guide = db_guide(conn, job)
        if not guide:
            return err("This job has no data files to check.")
    ok, lines = DBG.check_files(job.get("folder_path"), guide, serials=bool(job.get("upc")))
    with DB.connect() as conn:
        DBG.record(conn, job_id, "check", now_str(), who, issue="ok" if ok else "bad",
                   note="; ".join(l for l in lines if ok or not l.endswith("match"))[:1000])
        log_activity(conn, "db_check", job_id, f"{job_label(job)}: data files "
                     + ("match the plan" if ok else "do NOT match the plan"), who)
        conn.commit()
        return jsonify({"success": True, "ok": ok, "lines": lines, "db_guide": DBG.public(db_guide(conn, job))})

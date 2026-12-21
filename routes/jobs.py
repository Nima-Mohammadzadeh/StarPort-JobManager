"""
Jobs API: list, create, batch, detail, edit, archive, delete, notes, files and folder actions.
"""
import os
import subprocess

from flask import Blueprint, Response, abort, jsonify, request, send_file

from config import SYSTEM
from generators import _safe_name, generate_db_files, production_qty, qc_html
from job_build import Stop
import db as DB
import db_guide as DBG
import ribbon as RIBBON
from routes.common import err
from services.common import EDITABLE, STATUSES, actor, job_label, log_activity, now_str
from services.job_add import add_data
from services.job_create import create_job
from services.jobs import ROLL_SUMMARY, bump_priority, list_job_files, load_job, clean_material, list_notes, renumber_priority, clean_ribbon_name, same_ticket, db_guide, ensure_rolls, job_additions, job_serial_ranges, job_total_qty, regenerate_sheets
from services.rolls import _ranges
from services.template_library import copy_template


bp = Blueprint("jobs", __name__)


@bp.route("/api/jobs")
def api_jobs():
    view = request.args.get("view", "active")
    q    = request.args.get("q", "").strip()
    sql  = f"SELECT j.*, {ROLL_SUMMARY} FROM jobs j WHERE "
    sql += "j.archived_at IS NULL" if view == "active" else "j.archived_at IS NOT NULL"
    params = []
    for word in q.split():
        sql += (" AND (j.job_number LIKE ? OR j.customer LIKE ? OR j.title LIKE ? OR j.job_ticket LIKE ?"
                " OR j.po_number LIKE ? OR j.upc LIKE ? OR j.part_number LIKE ? OR j.inlay_type LIKE ?)")
        params += [f"%{word}%"] * 8
    sql += " ORDER BY j.created_at DESC"
    if view != "active":
        sql += " LIMIT 500"
    with DB.connect() as conn:
        rows = [dict(r) for r in conn.execute(sql, params)]
    return jsonify({"jobs": rows})


@bp.route("/api/jobs", methods=["POST"])
def api_create_job():
    data = request.get_json(silent=True)
    if not isinstance(data, dict):
        return err("Send the job as a JSON object")
    result, code = create_job(data)
    return jsonify(result), code


@bp.route("/api/jobs/<int:job_id>")
def api_job_detail(job_id):
    with DB.connect() as conn:
        job = load_job(conn, job_id)
        if not job:
            return err("Job not found", 404)
        rolls = ensure_rolls(conn, job)
        notes = list_notes(conn, job_id)
        additions = job_additions(conn, job_id)
        ranges = job_serial_ranges(conn, job)
        total = job_total_qty(conn, job) if job["quantity"] else None
        guide = DBG.public(db_guide(conn, job, rolls))
    RIBBON.with_ribbon(job)
    return jsonify({"job": job, "rolls": rolls, "notes": notes, "files": list_job_files(job["folder_path"]),
                    "db_guide": guide,
                    "total_qty": total, "additions": additions, "serial_ranges": ranges,
                    "end_serial": ranges[-1]["end"] if ranges else None,
                    "folder_exists": bool(job["folder_path"] and os.path.isdir(job["folder_path"]))})


@bp.route("/api/jobs/<int:job_id>/additions", methods=["POST"])
def api_job_additions(job_id):
    """Add more labels to a job that already exists (see add_data)."""
    data = request.get_json(silent=True)
    if not isinstance(data, dict):
        return err("Send JSON with a quantity.")
    body, code = add_data(job_id, data)
    return jsonify(body), code


@bp.route("/api/jobs/<int:job_id>", methods=["PATCH"])
def api_job_edit(job_id):
    data = request.get_json(silent=True) or {}
    if "status" in data and data["status"] not in STATUSES:
        return err("Unknown status")
    sets, vals, saved = [], [], {}
    for f in EDITABLE:
        if f in data:
            v = data[f].strip() if isinstance(data[f], str) else data[f]
            if f in ("title", "customer") and not v:
                return err(f"{f.title()} can't be empty")
            if f == "material":
                try:
                    v = clean_material(v)
                except Stop as stop:
                    return stop.answer
            if f == "ribbon_color" and v:
                v = clean_ribbon_name(v)
            sets.append(f"{f}=?"); vals.append(v or None); saved[f] = v or None
    if not sets:
        return err("Nothing to update")
    sets.append("updated_at=?"); vals += [now_str(), job_id]
    with DB.connect() as conn:
        before = load_job(conn, job_id)
        who = (data.get("operator") or "").strip()[:40] or actor()
        if before:
            new_ticket = (data["job_ticket"] if "job_ticket" in data else before.get("job_ticket")) or ""
            new_status = data.get("status", before["status"])
            changed = ("job_ticket" in data and new_ticket.strip().lower() != (before.get("job_ticket") or "").strip().lower()) \
                      or (before["status"] == "Cancelled" and new_status != "Cancelled")
            if changed and new_status != "Cancelled":
                same = same_ticket(conn, new_ticket, exclude_id=job_id)
                if same:
                    return err(f"Ticket {new_ticket.strip()} already belongs to {', '.join(j['job_number'] for j in same)}. "
                               "Two jobs can't share a ticket.", 409)
        finished = 0
        if before and data.get("status") == "Complete" and before["status"] != "Complete":
            open_rolls = [r["roll_number"] for r in conn.execute(
                "SELECT roll_number FROM job_rolls WHERE job_id=? AND status NOT IN ('complete','verified') "
                "ORDER BY roll_number", (job_id,))]
            if open_rolls and not data.get("finish_rolls"):
                n = len(open_rolls)
                return err(f"{n} roll{'s are' if n > 1 else ' is'} not done yet. Mark {'them' if n > 1 else 'it'} done "
                           "to complete the job, or leave the job In progress.", 409,
                           problem="open_rolls", open_rolls=open_rolls)
            if open_rolls:       # the person said yes: the remaining rolls are done along with the job
                ts = now_str()
                conn.execute("UPDATE job_rolls SET status='complete', completed_at=?, completed_by=? "
                             "WHERE job_id=? AND status NOT IN ('complete','verified')", (ts, who, job_id))
                finished = len(open_rolls)
                log_activity(conn, "roll", job_id, f"{job_label(before)}: roll{'s' if finished > 1 else ''} "
                             f"{_ranges(open_rolls)} marked done when the job was completed", who)
        cur = conn.execute(f"UPDATE jobs SET {', '.join(sets)} WHERE id=?", vals)
        if before:
            if "status" in data and data["status"] != before["status"]:
                log_activity(conn, "status", job_id, f"{job_label(before)} set to {data['status']}", who)
                conn.execute("UPDATE jobs SET completed_at=? WHERE id=?",
                             (now_str() if data["status"] == "Complete" else None, job_id))
            changed = [f.replace("_", " ") for f in EDITABLE if f != "status" and f in saved   # compare what was saved,
                       and saved[f] != (before.get(f) or None)]                                    # not the raw text
            if changed:
                log_activity(conn, "edited", job_id, f"{job_label(before)}: changed {', '.join(changed)}")
        conn.commit()
        job = RIBBON.with_ribbon(load_job(conn, job_id))
    if not cur.rowcount:
        return err("Job not found", 404)
    return jsonify({"success": True, "job": job, "rolls_finished": finished})


@bp.route("/api/jobs/<int:job_id>/archive", methods=["POST"])
def api_archive(job_id):
    undo = (request.get_json(silent=True) or {}).get("undo")
    ts = now_str()
    with DB.connect() as conn:
        job = load_job(conn, job_id)
        cur = conn.execute("UPDATE jobs SET archived_at=?, updated_at=? WHERE id=?",
                           (None if undo else ts, ts, job_id))
        if undo:
            conn.execute("UPDATE jobs SET completed_at=? WHERE id=? AND status='Complete'", (ts, job_id))
        if not undo and job and job["priority_rank"] is not None:
            conn.execute("UPDATE jobs SET priority_rank=NULL WHERE id=?", (job_id,))
            renumber_priority(conn); bump_priority(conn)
        if job:
            log_activity(conn, "archived", job_id,
                         f"{job_label(job)} {'moved back to jobs' if undo else 'archived'}")
        conn.commit()
    return jsonify({"success": True}) if cur.rowcount else err("Job not found", 404)


@bp.route("/api/jobs/<int:job_id>", methods=["DELETE"])
def api_job_delete(job_id):
    """Removes the record only. Folder and serial registry are never touched,
    so the serial range stays used and can't be handed out again."""
    with DB.connect() as conn:
        job = load_job(conn, job_id)
        if not job:
            return err("Job not found", 404)
        tables = {r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        if "shelf_transactions" in tables:
            conn.execute("UPDATE shelf_transactions SET job_id=NULL WHERE job_id=?", (job_id,))
        for t in ("rewind_scans", "btw_job_assignments", "job_rolls", "db_events"):
            if t in tables:
                conn.execute(f"DELETE FROM {t} WHERE job_id=?", (job_id,))
        conn.execute("DELETE FROM jobs WHERE id=?", (job_id,))
        log_activity(conn, "deleted", None, f"Deleted the record for {job['job_number']} ({job_label(job)})")
        conn.commit()
    return jsonify({"success": True, "job_number": job["job_number"]})


@bp.route("/api/jobs/<int:job_id>/notes", methods=["POST"])
def api_note_add(job_id):
    data = request.get_json(silent=True) or {}
    body = (data.get("body") or "").strip()
    if not body:
        return err("Write a note first")
    roll = data.get("roll_number") or None
    important = 1 if data.get("important") else 0
    with DB.connect() as conn:
        job = load_job(conn, job_id)
        if not job:
            return err("Job not found", 404)
        who = (data.get("author") or "").strip()[:40] or actor()
        conn.execute("INSERT INTO job_notes (job_id, roll_number, author, body, important, created_at)"
                     " VALUES (?,?,?,?,?,?)", (job_id, roll, who, body[:2000], important, now_str()))
        short = body if len(body) <= 90 else body[:87] + "…"
        log_activity(conn, "note_important" if important else "note", job_id,
                     f"{job_label(job)}{f' roll {roll}' if roll else ''}: {short}", who)
        conn.execute("UPDATE jobs SET updated_at=? WHERE id=?", (now_str(), job_id))
        conn.commit()
        notes = list_notes(conn, job_id)
    return jsonify({"success": True, "notes": notes})


@bp.route("/api/notes/<int:note_id>", methods=["PATCH", "DELETE"])
def api_note_change(note_id):
    with DB.connect() as conn:
        note = conn.execute("SELECT * FROM job_notes WHERE id=?", (note_id,)).fetchone()
        if not note:
            return err("Note not found", 404)
        if request.method == "DELETE":
            conn.execute("DELETE FROM job_notes WHERE id=?", (note_id,))
        else:
            imp = 1 if (request.get_json(silent=True) or {}).get("important") else 0
            conn.execute("UPDATE job_notes SET important=? WHERE id=?", (imp, note_id))
        conn.execute("UPDATE jobs SET updated_at=? WHERE id=?", (now_str(), note["job_id"]))
        conn.commit()
        notes = list_notes(conn, note["job_id"])
    return jsonify({"success": True, "notes": notes})


@bp.route("/jobs/<int:job_id>/roll-sheet")
def roll_sheet(job_id):
    """The QC / roll tracking sheet, same layout as the file in the job folder.
    ?print=1 opens the print dialog."""
    with DB.connect() as conn:
        job = load_job(conn, job_id)
        if not job:
            abort(404)
        rolls = ensure_rolls(conn, job)
    html, _ = qc_html(job, rolls, auto_print=request.args.get("print") == "1")
    return Response(html, mimetype="text/html")


@bp.route("/api/jobs/<int:job_id>/regenerate", methods=["POST"])
def api_regenerate(job_id):
    """Rewrite the checklist and QC sheet from current job data. Never touches
    serials or the encoding database files."""
    with DB.connect() as conn:
        job = load_job(conn, job_id)
        if not job:
            return err("Job not found", 404)
        rolls = ensure_rolls(conn, job)
    folder = job["folder_path"]
    if not folder or not os.path.isdir(folder):
        return err("The job folder isn't reachable")
    rebuilt = False
    data_dir = os.path.join(folder, "Data")
    # The original encoding database: any data file that is not an _ADD<n> file.
    has_db = os.path.isdir(data_dir) and any(f.lower().endswith((".xlsx", ".csv")) and "_ADD" not in f
                                             for f in os.listdir(data_dir))
    if job["upc"] and job["start_serial"] and job["quantity"] and not has_db:
        try:     # same serials as recorded for this job; never allocates new ones
            generate_db_files(folder, job["upc"], job["start_serial"],
                              production_qty(job["quantity"], job["overage_pct"] or 0), job["qty_db"])
            rebuilt = True
        except Exception as e:
            return err(f"Encoding database not rebuilt: {e}", 500)
    errors = regenerate_sheets(job_id)
    return err("; ".join(errors), 500) if errors else jsonify({"success": True, "rebuilt_database": rebuilt})


@bp.route("/api/jobs/<int:job_id>/template", methods=["POST"])
def api_job_template(job_id):
    tid = (request.get_json(silent=True) or {}).get("template_id")
    with DB.connect() as conn:
        job = load_job(conn, job_id)
    if not job:
        return err("Job not found", 404)
    if not job["folder_path"] or not os.path.isdir(job["folder_path"]):
        return err("The job folder isn't reachable")
    res = copy_template(int(tid or 0), job["folder_path"], job["job_number"])
    if res.get("error"):
        return err(res["error"])
    with DB.connect() as conn:
        conn.execute("UPDATE jobs SET template_path=?, updated_at=? WHERE id=?",
                     (res["dest_path"], now_str(), job_id))
        log_activity(conn, "template", job_id, f"{job_label(job)}: template {os.path.basename(res['dest_path'])} copied into Print")
        conn.commit()
    return jsonify({"success": True, "dest_path": res["dest_path"]})


@bp.route("/api/jobs/<int:job_id>/file/<path:rel>")
def api_job_file(job_id, rel):
    with DB.connect() as conn:
        job = load_job(conn, job_id)
    if not job or not job["folder_path"]:
        abort(404)
    root   = os.path.realpath(job["folder_path"])
    target = os.path.realpath(os.path.join(root, rel))
    if os.path.commonpath([root, target]) != root or not os.path.isfile(target):
        abort(404)
    return send_file(target, as_attachment=not target.lower().endswith((".html", ".pdf", ".png", ".jpg")))


@bp.route("/api/jobs/<int:job_id>/upload", methods=["POST"])
def api_job_upload(job_id):
    """Drop files (proofs, customer art, reports) into the job folder from any PC."""
    sub = request.form.get("folder", "Proof")
    if sub not in ("Proof", "Print", "Data", ""):
        return err("Unknown folder")
    files = request.files.getlist("files")
    if not files:
        return err("Choose at least one file")
    with DB.connect() as conn:
        job = load_job(conn, job_id)
        if not job or not job["folder_path"] or not os.path.isdir(job["folder_path"]):
            return err("The job folder isn't reachable")
        dest_dir = os.path.join(job["folder_path"], sub)
        os.makedirs(dest_dir, exist_ok=True)
        saved = []
        for f in files:
            name = _safe_name(os.path.basename(f.filename or "").strip())
            if not name:
                continue
            stem, ext = os.path.splitext(name)
            target, n = os.path.join(dest_dir, name), 2
            while os.path.exists(target):          # never overwrite
                target = os.path.join(dest_dir, f"{stem} ({n}){ext}"); n += 1
            f.save(target)
            saved.append(os.path.basename(target))
        if saved:
            log_activity(conn, "upload", job_id,
                         f"{job_label(job)}: added {', '.join(saved[:3])}{' and more' if len(saved) > 3 else ''} to {sub or 'job folder'}")
            conn.execute("UPDATE jobs SET updated_at=? WHERE id=?", (now_str(), job_id))
            conn.commit()
    return jsonify({"success": True, "saved": saved})


@bp.route("/api/jobs/<int:job_id>/open-folder", methods=["POST"])
def api_open_folder(job_id):
    """Opens Explorer only when the browser is on the host PC itself. Everyone
    else gets the path copied instead (the old per-PC agent is gone)."""
    if request.remote_addr not in ("127.0.0.1", "::1"):
        return err("Open folder only works on the host PC", 403)
    with DB.connect() as conn:
        job = load_job(conn, job_id)
    folder = job and job["folder_path"]
    if not folder or not os.path.isdir(folder):
        return err("Folder not found")
    cmd = {"Windows": ["explorer", folder], "Darwin": ["open", folder]}.get(SYSTEM, ["xdg-open", folder])
    subprocess.Popen(cmd)
    return jsonify({"success": True})

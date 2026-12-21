"""
A job's data files: listing them and building the roll tracker from one (data_rolls.py).
"""
import os

from flask import Blueprint, jsonify

from generators import SEQ_FORMATS
import data_rolls as DATA_ROLLS
import db as DB
from routes.common import err, json_body
from services.common import parse_int, actor, job_label, log_activity, now_str
from services.job_add import _add_lock
from services.jobs import insert_rolls, load_job, job_total_qty_safe, regenerate_sheets
from safe import explain


bp = Blueprint("data_files", __name__)


def _data_paths(job, names):
    """The chosen files. Only names that are listed in this job's Data folder are accepted, and the
    path is built from the listed name (never from what was sent), so nothing outside it can be read."""
    root = os.path.realpath(os.path.join(job["folder_path"], "Data"))
    listed = {n: n for n in DATA_ROLLS.list_files(job["folder_path"])}
    out = []
    for n in names:
        name = listed.get(str(n))
        if name is None:
            raise DATA_ROLLS.DataFileError("A chosen file isn't in this job's Data folder.")
        out.append(os.path.join(root, name))
    return out


def _sheet_epc_header(job):
    fmt = SEQ_FORMATS.get(job.get("data_sheet") or "")
    if fmt:
        i = next((i for i, v in enumerate(fmt["header"]) if fmt["epc"](1) == fmt["row"](1)[i]), None)
        return fmt["header"][i] if i is not None else None
    return "EPC"


@bp.route("/api/jobs/<int:job_id>/data-files")
def api_job_data_files(job_id):
    """The data files in the job's Data folder, with their columns and a guess at which is the EPC."""
    with DB.connect() as conn:
        job = load_job(conn, job_id)
        if not job:
            return err("Job not found", 404)
        started = conn.execute("""SELECT COUNT(*) FROM job_rolls WHERE job_id=? AND (status != 'pending'
                                  OR started_at IS NOT NULL)""", (job_id,)).fetchone()[0]
        n_rolls = conn.execute("SELECT COUNT(*) FROM job_rolls WHERE job_id=?", (job_id,)).fetchone()[0]
    if not job["folder_path"] or not os.path.isdir(job["folder_path"]):
        return err("The job folder isn't reachable", 503)
    files = []
    for name in DATA_ROLLS.list_files(job["folder_path"]):
        try:
            pk = DATA_ROLLS.peek(_data_paths(job, [name])[0])
            files.append({"name": name, **pk, **DATA_ROLLS.guess_columns(pk["header"], pk["sample"], _sheet_epc_header(job))})
        except DATA_ROLLS.DataFileError as e:
            files.append({"name": name, "error": explain(e)})
        except Exception:
            files.append({"name": name, "error": "This file couldn't be read. Is it open in Excel, or damaged?"})
    return jsonify({"files": files, "lpr": job["lpr"], "rolls": n_rolls, "rolls_started": started,
                    "expected": job_total_qty_safe(job_id)})


@bp.route("/api/jobs/<int:job_id>/rolls/from-data", methods=["POST"])
def api_rolls_from_data(job_id):
    """Preview (apply false) or replace the job's rolls with rolls cut from its data file(s).
    Refused once any roll has been started, so work on the floor is never thrown away."""
    data = json_body()
    names = data.get("files") or []
    if not isinstance(names, list) or not names:
        return err("Choose the data file(s) to build from.")
    try:
        lpr = parse_int(data.get("lpr"), "Labels per roll", required=True)
    except ValueError as e:
        return err(explain(e))
    try:
        epc_col = int(data.get("epc_column"))
        serial_col = None if data.get("serial_column") in (None, "", -1, "-1") else int(data.get("serial_column"))
        if epc_col < 0 or (serial_col is not None and serial_col < 0):
            raise ValueError
    except (TypeError, ValueError):
        return err("Choose the EPC column.")
    apply = bool(data.get("apply"))
    who = ((str(data.get("operator") or "")).strip() or actor() or "")[:40] or None
    with _add_lock(job_id):
        with DB.connect() as conn:
            job = load_job(conn, job_id)
        if not job:
            return err("Job not found", 404)
        if job["archived_at"]:
            return err("This job is archived. Move it back to jobs first.", 409)
        if not job["folder_path"] or not os.path.isdir(job["folder_path"]):
            return err("The job folder isn't reachable", 503)
        try:
            p = DATA_ROLLS.plan(_data_paths(job, names), epc_col, serial_col, lpr)
        except DATA_ROLLS.DataFileError as e:
            return err(explain(e))
        except Exception:
            return err("The data file couldn't be read. Is it open in Excel, or damaged?", 500)
        expected = job_total_qty_safe(job_id)
        warnings = []
        if expected and p["rows"] != expected:
            warnings.append(f"The file has {p['rows']:,} labels, but the job is for {expected:,}.")
        if p["duplicates"]:
            warnings.append(f"{p['duplicates']:,} EPC(s) appear more than once in the file.")
        if p["blank_epc"]:
            warnings.append(f"{p['blank_epc']:,} row(s) have no EPC.")
        out = {"rows": p["rows"], "files": p["files"], "roll_count": len(p["rolls"]), "warnings": warnings,
               "rolls": p["rolls"][:3] + (p["rolls"][-2:] if len(p["rolls"]) > 5 else p["rolls"][3:]),
               "serials": p["serial_numeric"]}
        if not apply:
            return jsonify({"preview": True, **out})
        with DB.connect() as conn:
            try:
                conn.execute("BEGIN IMMEDIATE")
                started = conn.execute("""SELECT COUNT(*) FROM job_rolls WHERE job_id=? AND (status != 'pending'
                                          OR started_at IS NOT NULL)""", (job_id,)).fetchone()[0]
                if started:
                    conn.rollback()
                    return err(f"{started} roll(s) of this job have been started, so the roll tracker can't be replaced.", 409)
                conn.execute("DELETE FROM job_rolls WHERE job_id=?", (job_id,))
                insert_rolls(conn, job_id, p["rolls"])
                conn.execute("UPDATE jobs SET lpr=?, updated_at=? WHERE id=?", (lpr, now_str(), job_id))
                log_activity(conn, "rolls", job_id, f"{job_label(job)}: roll tracker built from the data file "
                             f"({', '.join(names)}): {len(p['rolls'])} rolls, {p['rows']:,} labels"
                             + (f". {' '.join(warnings)}" if warnings else ""), who)
                conn.commit()
            except Exception:
                conn.rollback()
                raise
        problems = regenerate_sheets(job_id)
        return jsonify({"success": True, **out, "warnings": warnings + [f"Roll sheet not rewritten: {m}" for m in problems]})

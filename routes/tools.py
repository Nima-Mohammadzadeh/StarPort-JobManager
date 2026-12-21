"""
Tools page: standalone checklist, roll tracker sheet and encoding database downloads.
"""
import io
import os
import shutil
import tempfile
import zipfile
from datetime import datetime
from html import escape

from flask import Blueprint, Response, jsonify, request, send_file

from generators import generate_db_files, production_qty, qc_html, roll_plan, roll_plan_plain, validate_upc
from checklist_generator import generate_checklist_html
import db as DB
import serial_store as SS
from routes.common import err
from services.common import parse_int, actor, log_activity
from services.jobs import load_job, same_ticket


bp = Blueprint("tools", __name__)


TOOL_FILL_FIELDS = ("customer", "job_ticket", "title", "upc", "start_serial", "label_size", "quantity",
                    "overage_pct", "lpr", "inlay_type", "po_number", "part_number", "qty_db")


@bp.route("/api/tools/from-ticket")
def api_tools_from_ticket():
    """Tools > Fill from ticket #: a copy of the job's details for the Tools forms. Read only: whatever the
    person changes in the form afterwards never touches the job. Uses the same ticket match as New job."""
    ticket = (request.args.get("ticket") or "").strip()
    if not ticket:
        return err("Enter a ticket number")
    with DB.connect() as conn:
        same = same_ticket(conn, ticket)
        job = load_job(conn, same[-1]["id"]) if same else None
    if not job:
        return err(f"No job has ticket {ticket}. Check the number, or type the details yourself.", 404,
                   problem="not_found")
    fields = {k: job.get(k) for k in TOOL_FILL_FIELDS}
    missing = [k for k in ("customer", "quantity", "lpr", "label_size") if not job.get(k)]
    if job.get("upc") and not job.get("start_serial"):
        missing.append("start_serial")
    return jsonify({"job_id": job["id"], "job_number": job["job_number"], "status": job["status"],
                    "archived": bool(job.get("archived_at")), "fields": fields, "missing": missing,
                    "has_serials": bool(job.get("upc") and job.get("start_serial")),
                    "others": [j["job_number"] for j in same[:-1]]})


def _tool_job(a):
    g = lambda k: (a.get(k) or "").strip()
    def n(k):
        try:
            return int(float(g(k).replace(",", ""))) if g(k) else 0
        except ValueError:
            return 0
    return {"customer": g("customer"), "job_ticket": g("job_ticket"), "title": g("title"), "upc": g("upc"),
            "po_number": g("po_number"), "part_number": g("part_number"), "inlay_type": g("inlay_type"), "ribbon": g("ribbon"),
            "label_size": g("label_size"), "due_date": g("due_date"), "quantity": n("quantity"),
            "lpr": n("lpr"), "qty_db": n("qty_db") or None, "start_serial": n("start_serial") or None,
            "overage_pct": _pct(g("overage_pct")), "job_number": g("job_ticket") or "TOOL"}


def _pct(v):
    """Overage % typed on the Tools page: a number, or 0 when blank or not a number."""
    try:
        return max(0.0, float(str(v or 0).replace("%", "").strip() or 0))
    except ValueError:
        return 0.0


@bp.route("/tools/roll-sheet")
def tool_roll_sheet():
    """Printable roll tracker / QC sheet from form values (no job, nothing recorded)."""
    j = _tool_job(request.args)
    total = production_qty(j["quantity"], j["overage_pct"])
    if j["upc"] and j["start_serial"] and validate_upc(j["upc"])["valid"]:
        rolls = roll_plan(j["upc"], j["start_serial"], total, j["lpr"])
    else:
        rolls = roll_plan_plain(total, j["lpr"])
    html, _ = qc_html(j, rolls, auto_print=request.args.get("print") == "1")
    return Response(html, mimetype="text/html")


@bp.route("/tools/checklist")
def tool_checklist():
    j = _tool_job(request.args)
    tmp = tempfile.mkdtemp()
    try:
        r = generate_checklist_html(tmp, j)
        if not r.get("success"):
            return Response(f"Checklist error: {escape(str(r.get('error')))}", status=500)
        html = open(r["path"], encoding="utf-8").read()
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    if request.args.get("print") == "1":
        html = html.replace("</body>", "<script>addEventListener('load',()=>setTimeout(()=>print(),300))</script></body>")
    return Response(html, mimetype="text/html")


@bp.route("/api/tools/database", methods=["POST"])
def tool_database():
    """mode=new: reserve a NEW range for a UPC (recorded like a job) and download the files.
    mode=job: download the encoding files for an existing job's recorded range."""
    data = request.get_json(silent=True) or {}
    mode = data.get("mode", "new")
    tmp = tempfile.mkdtemp()
    try:
        if mode == "job":
            with DB.connect() as conn:
                try:
                    job = load_job(conn, int(data.get("job_id") or 0))
                except (TypeError, ValueError):
                    return err("Pick a job")
            if not job or not job["upc"] or not job["start_serial"]:
                return err("That job has no serial range (special jobs have no encoding database)")
            upc, start = job["upc"], job["start_serial"]
            total = production_qty(job["quantity"], job["overage_pct"] or 0)
            qty_db, label = job["qty_db"], job["job_number"]
        else:
            upc = (data.get("upc") or "").strip()
            v = validate_upc(upc)
            if not v["valid"]:
                return err(v["error"])
            try:
                qty = parse_int(data.get("quantity"), "Quantity", required=True)
                qty_db = parse_int(data.get("qty_db"), "Qty per DB file")
            except ValueError as e:
                return err(str(e))
            who = (data.get("operator") or "").strip()[:40] or actor()
            reason = (data.get("note") or "").strip()[:120]
            if not who or not reason:
                return err("Enter your name and what the file is for")
            try:
                overage = float(str(data.get("overage_pct") or 0).replace("%", "").strip() or 0)
            except ValueError:
                return err("Overage % must be a number")
            if overage < 0:
                return err("Overage % can't be below 0")
            total = production_qty(qty, overage)
            label = f"TOOL-{datetime.now():%y%m%d-%H%M%S}"
            try:
                a = SS.reserve(upc, label, total, f"Tools database: {reason}", who=who)
            except SS.SerialsOffline as e:
                return err(f"{e} The Tools page never gives out serials without the registry.", 423)
            except ValueError as e:
                return err(str(e))
            start = a["start"]
            with DB.connect() as conn:
                log_activity(conn, "serials", None, f"Tools: {total:,} serials {start:,}–{a['end']:,} for UPC {upc} "
                                                     f"recorded as {label} — {reason}", who)
                conn.commit()
        info = generate_db_files(tmp, upc, start, total, qty_db)
        files = info["files"]
        if len(files) == 1:
            buf = io.BytesIO(open(files[0], "rb").read())
            name = f"{label} - {os.path.basename(files[0])}"
        else:
            buf = io.BytesIO()
            with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
                for f in files:
                    z.write(f, os.path.basename(f))
            name = f"{label} - {upc} databases.zip"
        buf.seek(0)
        resp = send_file(buf, as_attachment=True, download_name=name)
        resp.headers["X-Serial-Range"] = f"{start}-{start + total - 1}"
        resp.headers["X-File-Name"] = name
        return resp
    finally:
        shutil.rmtree(tmp, ignore_errors=True)

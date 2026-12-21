"""
Archive screen API: one page of archived jobs at a time, CSV export, bulk move back.
"""
import io
import re
from datetime import datetime

from flask import Blueprint, Response, jsonify, request

import db as DB
from routes.common import err
from services.common import job_label, log_activity, now_str
from services.jobs import ROLL_SUMMARY, load_job


bp = Blueprint("archive", __name__)


ARCHIVE_SORTS = {
    "ticket":   "CAST(j.job_ticket AS INTEGER) {d}, j.job_ticket {d}",
    "customer": "j.customer COLLATE NOCASE {d}",
    "item":     "j.title COLLATE NOCASE {d}",
    "size":     "j.label_size {d}",
    "qty":      "j.quantity {d}",
    "upc":      "j.upc {d}",
    "status":   "j.status {d}",
    "archived": "j.archived_at {d}",
    "created":  "j.created_at {d}",
}


def _archive_query(a):
    """WHERE clause, its parameters and ORDER BY for the Archive filters in request args a."""
    where, params = ["j.archived_at IS NOT NULL"], []
    for word in a.get("q", "").split():
        where.append("(j.job_number LIKE ? OR j.customer LIKE ? OR j.title LIKE ? OR j.job_ticket LIKE ?"
                     " OR j.po_number LIKE ? OR j.upc LIKE ? OR j.part_number LIKE ? OR j.inlay_type LIKE ?)")
        params += [f"%{word}%"] * 8
    if a.get("customer"):
        where.append("j.customer = ? COLLATE NOCASE"); params.append(a["customer"])
    if a.get("status"):
        where.append("j.status = ?"); params.append(a["status"])
    if re.fullmatch(r"\d{4}-\d{2}-\d{2}", a.get("from", "")):
        where.append("j.archived_at >= ?"); params.append(a["from"] + " 00:00:00")
    if re.fullmatch(r"\d{4}-\d{2}-\d{2}", a.get("to", "")):
        where.append("j.archived_at <= ?"); params.append(a["to"] + " 23:59:59")
    d = "ASC" if a.get("dir") == "asc" else "DESC"
    order = ARCHIVE_SORTS.get(a.get("sort"), ARCHIVE_SORTS["archived"]).format(d=d) + ", j.id DESC"
    return " AND ".join(where), params, order


def _archive_meta(conn):
    """Customer and status choices for the Archive filters."""
    return {
        "customers": [r[0] for r in conn.execute(
            "SELECT DISTINCT customer FROM jobs WHERE archived_at IS NOT NULL AND customer IS NOT NULL "
            "ORDER BY customer COLLATE NOCASE")],
        "statuses": [r[0] for r in conn.execute(
            "SELECT DISTINCT status FROM jobs WHERE archived_at IS NOT NULL ORDER BY status")]}


@bp.route("/api/archive")
def api_archive_list():
    """Archived jobs, one page at a time: search, filters, sorting and paging happen here so the
    page stays fast however many jobs pile up. The page's ids are picked first and the roll counts
    worked out for those rows only, so sorting by ticket or customer doesn't count rolls for every
    archived job. The filter choices come only with meta=1 (the page asks once, then on refresh)."""
    a = request.args
    try:
        size = max(10, min(200, int(a.get("size", 50))))
        page = max(1, int(a.get("page", 1)))
    except ValueError:
        return err("Bad page or size")
    w, params, order = _archive_query(a)
    with DB.connect() as conn:
        total = conn.execute(f"SELECT COUNT(*) FROM jobs j WHERE {w}", params).fetchone()[0]
        pages = max(1, -(-total // size)); page = min(page, pages)
        ids = [r[0] for r in conn.execute(
            f"SELECT j.id FROM jobs j WHERE {w} ORDER BY {order} LIMIT ? OFFSET ?",
            params + [size, (page - 1) * size])]
        rows = {}
        if ids:
            rows = {r["id"]: dict(r) for r in conn.execute(
                f"SELECT j.*, {ROLL_SUMMARY} FROM jobs j WHERE j.id IN ({','.join('?' * len(ids))})", ids)}
        out = {"jobs": [rows[i] for i in ids if i in rows], "total": total, "page": page, "pages": pages, "size": size}
        if a.get("meta") == "1":
            out.update(_archive_meta(conn))
    return jsonify(out)


ARCHIVE_EXPORT_MAX = 100_000


ARCHIVE_EXPORT_COLS = [("Ticket", "job_ticket"), ("Job number", "job_number"), ("Customer", "customer"),
                       ("Item", "title"), ("UPC", "upc"), ("Part #", "part_number"), ("PO", "po_number"),
                       ("Label size", "label_size"), ("Inlay", "inlay_type"), ("Quantity", "quantity"),
                       ("Status", "status"), ("Created", "created_at"), ("Completed", "completed_at"),
                       ("Archived", "archived_at")]


@bp.route("/api/archive/export.csv")
def api_archive_export():
    """Every archived job that matches the Archive filters, as a CSV file for Excel (no paging)."""
    import csv
    w, params, order = _archive_query(request.args)
    with DB.connect() as conn:
        rows = conn.execute(f"SELECT j.* FROM jobs j WHERE {w} ORDER BY {order} LIMIT ?",
                            params + [ARCHIVE_EXPORT_MAX]).fetchall()
    buf = io.StringIO()
    out = csv.writer(buf)
    out.writerow([h for h, _ in ARCHIVE_EXPORT_COLS])
    for r in rows:
        # A leading = + - @ would make Excel read the cell as a formula; quote it as text instead.
        out.writerow(["'" + v if isinstance(v, str) and v[:1] in "=+-@" else ("" if v is None else v)
                      for v in (r[k] for _, k in ARCHIVE_EXPORT_COLS)])
    name = f"JobManager-archive-{datetime.now():%Y-%m-%d}.csv"
    return Response("\ufeff" + buf.getvalue(), mimetype="text/csv",
                    headers={"Content-Disposition": f"attachment; filename={name}"})


@bp.route("/api/archive/restore", methods=["POST"])
def api_archive_restore():
    """Move several archived jobs back to jobs at once (same as Move back to jobs on each)."""
    data = request.get_json(silent=True) or {}
    ids = data.get("ids")
    if not isinstance(ids, list) or not ids or len(ids) > 500 or not all(isinstance(i, int) for i in ids):
        return err("Send ids: a list of up to 500 job ids")
    ts, who, moved = now_str(), (str(data.get("operator") or "").strip()[:40] or None), []
    with DB.connect() as conn:
        for job_id in dict.fromkeys(ids):
            job = load_job(conn, job_id)
            if not job or not job["archived_at"]:
                continue
            conn.execute("UPDATE jobs SET archived_at=NULL, updated_at=? WHERE id=?", (ts, job_id))
            conn.execute("UPDATE jobs SET completed_at=? WHERE id=? AND status='Complete'", (ts, job_id))
            log_activity(conn, "archived", job_id, f"{job_label(job)} moved back to jobs", who)
            moved.append(job_id)
        conn.commit()
    return jsonify({"success": True, "moved": len(moved), "ids": moved})

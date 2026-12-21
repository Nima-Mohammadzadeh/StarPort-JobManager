"""
Read-only lookups the pages poll or fill forms from: meta, change stamp, UPC, ticket check, activity.
"""
import os
import time

from flask import Blueprint, jsonify, request

from config import DB_PATH, SERIAL_REGISTRY_DIR, SYSTEM, Z_DRIVE_BASE, Z_IS_DEFAULT
from generators import CDO_SHEET, DATA_SHEETS, SEQ_SHEET_KEYS, validate_upc
from lists import CUSTOMERS, LABEL_SIZES, RIBBONS
import db as DB
import proofs as PROOFS
import ribbon as RIBBON
import rollprint as ROLLPRINT
import serial_store as SS
import sheet_serials as SHEETS_SEQ
from routes.common import err
from services.backups import backup_health
from services.common import STATUSES, parse_int, app_version
from services.jobs import same_ticket
from services.serial_upkeep import serial_health
from services.settings import get_settings
from safe import explain


bp = Blueprint("lookups", __name__)


@bp.route("/api/ticket-check")
def api_ticket_check():
    with DB.connect() as conn:
        jobs = same_ticket(conn, request.args.get("ticket", ""))
    return jsonify({"exists": bool(jobs), "jobs": jobs})


_folder_cache = {"t": 0, "names": []}


def _customer_folders():
    if time.time() - _folder_cache["t"] > 300:
        try:
            _folder_cache["names"] = sorted(
                e.name for e in os.scandir(Z_DRIVE_BASE) if e.is_dir() and not e.name.startswith("."))
        except OSError:
            _folder_cache["names"] = []
        _folder_cache["t"] = time.time()
    return _folder_cache["names"]


def _dedupe(values):
    seen = {}
    for v in values:
        v = (v or "").strip()
        if v and v.lower() not in seen:
            seen[v.lower()] = v
    return sorted(seen.values(), key=str.lower)


@bp.route("/api/meta")
def api_meta():
    with DB.connect() as conn:
        hist_c = [r[0] for r in conn.execute("SELECT DISTINCT customer FROM jobs")]
        hist_s = [r[0] for r in conn.execute("SELECT DISTINCT label_size FROM jobs")]
        inlays = [r[0] for r in conn.execute(
            "SELECT inlay_type FROM jobs WHERE inlay_type IS NOT NULL GROUP BY inlay_type ORDER BY COUNT(*) DESC")]
        parts = [r[0] for r in conn.execute("SELECT DISTINCT part_number FROM jobs")]
        ribbons = [r[0] for r in conn.execute("SELECT DISTINCT ribbon FROM jobs")]
        stock = [(r[0], r[1] or "", r[2] or "") for r in conn.execute(
            "SELECT part_number, label_size, inlay FROM stock_parts ORDER BY match_key")]
        stock_inlays = [r[0] for r in conn.execute("SELECT DISTINCT inlay FROM stock_parts WHERE inlay IS NOT NULL")]
        stock_sizes = [r[0] for r in conn.execute("SELECT DISTINCT label_size FROM stock_parts WHERE label_size IS NOT NULL")]
    settings = get_settings()
    seq_next = {k: SHEETS_SEQ.next_start(k) for k in SEQ_SHEET_KEYS}       # CDO is one of them
    return jsonify({
        "version": app_version(), "system": SYSTEM,
        "db_path": DB_PATH, "registry_dir": SERIAL_REGISTRY_DIR, "z_drive_base": Z_DRIVE_BASE,
        "z_reachable": os.path.isdir(Z_DRIVE_BASE), "z_shared": not Z_IS_DEFAULT,
        "customers": _dedupe(CUSTOMERS + hist_c + _customer_folders()),
        "label_sizes": _dedupe(LABEL_SIZES + hist_s + stock_sizes),
        "inlays": _dedupe(inlays + stock_inlays), "statuses": STATUSES,
        "stock": [{"part": p, "size": s, "inlay": i} for p, s, i in stock],
        "stock_parts": [p for p, _, _ in stock],
        "parts": _dedupe([p for p, _, _ in stock] + parts),
        "ribbons": _dedupe(RIBBONS + [c["name"] for c in RIBBON.COLORED] + ribbons),
        "materials": [{"name": m, "ribbon": RIBBON.RIBBONS[m]} for m in RIBBON.MATERIALS],
        "colored_ribbons": RIBBON.COLORED, "ribbon_narrow_max": RIBBON.NARROW_MAX, "ribbon_widths": [RIBBON.NARROW, RIBBON.WIDE],
        "names": _recent_names(), "serials": serial_health(),
        "settings": settings, "backup": backup_health(settings),
        "data_sheets": [{"key": k, "customer": c["customer"], "label": c["label"], "detail": c["detail"],
                         "sequential": c["sequential"], "epc_note": c["epc_note"], "custom": bool(c.get("custom"))}
                        for k, c in DATA_SHEETS.items() if not c.get("retired")],
        "cdo_next": seq_next[CDO_SHEET],
        "roll_print_host": ROLLPRINT.host_prints(),
        "seq_next": seq_next,
    })


def _recent_names():
    with DB.connect() as conn:
        rows = [r[0] for r in conn.execute("""SELECT actor FROM activity WHERE actor IS NOT NULL AND actor != ''
        AND actor NOT IN ('Import', 'System') GROUP BY actor ORDER BY MAX(ts) DESC LIMIT 40""")]
    return rows


@bp.route("/api/stamp")
def api_stamp():
    """Cheap change marker the browser polls to know when to refresh."""
    with DB.connect() as conn:
        r = conn.execute("""SELECT (SELECT COUNT(*) FROM jobs) c, (SELECT MAX(updated_at) FROM jobs) m,
                               (SELECT MAX(id) FROM activity) a,
                               (SELECT value FROM app_settings WHERE key='priority_version') p""").fetchone()
    h = serial_health()
    return jsonify({"stamp": f"{r['c']}|{r['m']}|{r['a']}|{r['p']}",
                    "serials_ok": h["registry_ok"] and not h["conflicts"], "serials": h,
                    "backup": backup_health()})


@bp.route("/api/activity")
def api_activity():
    try:
        limit = max(1, min(int(request.args.get("limit", 40) or 40), 200))
        job_id = int(request.args["job_id"]) if request.args.get("job_id") else None
    except ValueError:
        return err("limit and job_id must be whole numbers")
    sql = """SELECT a.*, j.job_ticket, j.customer, j.job_number FROM activity a
             LEFT JOIN jobs j ON j.id = a.job_id"""
    params = []
    if job_id is not None:
        sql += " WHERE a.job_id=?"; params.append(job_id)
    sql += " ORDER BY a.id DESC LIMIT ?"; params.append(limit)
    with DB.connect() as conn:
        rows = [dict(r) for r in conn.execute(sql, params)]
    return jsonify({"items": rows})


@bp.route("/api/upc/<upc>/range")
def api_upc_range(upc):
    """Can this UPC use `qty` serials from `start`? Lists the earlier ranges it would overlap."""
    v = validate_upc(upc)
    if not v["valid"]:
        return jsonify(v), 400
    try:
        start, qty = parse_int(request.args.get("start"), "Start serial", required=True),                      parse_int(request.args.get("qty"), "Quantity", required=True)
    except ValueError as e:
        return jsonify({"error": explain(e)}), 400
    return jsonify(SS.range_conflicts(upc, start, qty))


@bp.route("/api/upc/<upc>")
def api_upc(upc):
    v = validate_upc(upc)
    if not v["valid"]:
        return jsonify(v)
    h = SS.history(upc)
    rows = h["rows"]
    last = max(rows, key=lambda r: r["end"]) if rows else None
    with DB.connect() as conn:
        prev = conn.execute("""SELECT customer, label_size, inlay_type, lpr, title, part_number, ribbon
        FROM jobs WHERE upc=? ORDER BY id DESC LIMIT 1""", (upc,)).fetchone()
    proof = None                     # what the approved proof says about the ribbon, for the New Job form
    try:
        p = PROOFS.find(upc, request.args.get("customer"))["proof"]
        if p:
            color = PROOFS.print_color(p)
            want = RIBBON.proof_ribbon(color)
            proof = {"id": p["id"], "print_color": color,
                     "ribbon": want["name"] if want else "", "ribbon_color": want["color"] if want else ""}
    except Exception:
        proof = None
    return jsonify({"valid": True, "next_start": h["next_start"], "is_new": not rows,
                    "default_start": SS.DEFAULT_START, "allocations": h["jobs"],
                    "registry_ok": h["registry_ok"],
                    "last_alloc": ({"job_number": last["job_number"], "end": last["end"],
                                    "date": (last["when"] or "")[:10], "note": last["note"]} if last else None),
                    "last_job": dict(prev) if prev else None, "proof": proof})

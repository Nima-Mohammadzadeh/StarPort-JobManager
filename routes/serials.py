"""
Serial records API: health, history per UPC, reserving ranges and resolving conflicts.
"""
from flask import Blueprint, jsonify, request

from generators import validate_upc
import db as DB
import serial_store as SS
from routes.common import err
from services.common import parse_int, actor, log_activity
from services.serial_upkeep import registry_gap_count


bp = Blueprint("serials", __name__)


@bp.route("/api/serials/health")
def api_serials_health():
    return jsonify({**SS.health(), "registry_gaps": registry_gap_count["n"]})


@bp.route("/api/serials/<upc>")
def api_serials_history(upc):
    v = validate_upc(upc)
    if not v["valid"]:
        return err(v["error"])
    return jsonify(SS.history(upc))


@bp.route("/api/serials/<upc>", methods=["POST"])
def api_serials_change(upc):
    """kind=reserve: set aside a range (no job). kind=history: record serials used
    outside this app up to last_used. Both are forward-only."""
    v = validate_upc(upc)
    if not v["valid"]:
        return err(v["error"])
    data = request.get_json(silent=True) or {}
    who = (data.get("operator") or "").strip()[:40] or actor()
    note = (data.get("note") or "").strip()[:200]
    if not who:
        return err("Enter your name")
    if not note:
        return err("Add a note saying why")
    try:
        if data.get("kind") == "history":
            last = parse_int(data.get("last_used"), "Last serial used", required=True)
            r = SS.record_history(upc, last, f"used outside this app: {note}", who)
            msg = f"UPC {upc}: serials up to {last:,} recorded as used outside the app — {note}"
        else:
            qty = parse_int(data.get("qty"), "Quantity", required=True)
            start = parse_int(data.get("start"), "Start serial")
            a = SS.reserve(upc, "RESERVED", qty, f"reserved: {note}", min_start=start, who=who)
            r = {"changed": True, **a}
            msg = f"UPC {upc}: reserved {a['start']:,}–{a['end']:,} — {note}"
    except SS.SerialsOffline as e:
        return err(f"{e} Nothing was changed.", 423)
    except ValueError as e:
        return err(str(e))
    if r.get("changed"):
        with DB.connect() as conn:
            log_activity(conn, "serials", None, msg, who); conn.commit()
    return jsonify({"success": True, **r, "history": SS.history(upc)})


@bp.route("/api/serials/conflicts/<int:row_id>/resolve", methods=["POST"])
def api_serials_resolve(row_id):
    data = request.get_json(silent=True) or {}
    who = (data.get("operator") or "").strip()[:40]
    note = (data.get("note") or "").strip()[:200]
    if not who or not note:
        return err("Enter your name and what you checked")
    try:
        row = SS.resolve_conflict(row_id, who, note)
    except SS.SerialsOffline as e:
        return err(str(e), 423)
    except ValueError as e:
        return err(str(e))
    with DB.connect() as conn:
        log_activity(conn, "serials", None, f"Serial conflict for {row['job_number']} (UPC {row['upc']}, "
                     f"{row['start']:,}–{row['end']:,}) reviewed: {note}. The range stays recorded.", who)
        conn.commit()
    return jsonify({"success": True, "health": SS.health()})


@bp.route("/api/serials/<upc>/check")
def api_serials_check(upc):
    try:
        start, end = int(request.args["start"]), int(request.args["end"])
    except (KeyError, ValueError):
        return err("start and end are required")
    return jsonify(SS.check_range(upc, start, end))

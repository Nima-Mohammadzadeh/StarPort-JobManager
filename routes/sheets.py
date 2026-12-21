"""
Tools > Customer data sheets API (custom_sheets.py).
"""
from flask import Blueprint, jsonify, request

from generators import DATA_SHEETS
import custom_sheets as CUSTOM
import db as DB
from routes.common import err, json_body
from services.common import actor, log_activity
from safe import explain


bp = Blueprint("sheets", __name__)


@bp.route("/api/custom-sheets")
def api_custom_sheets():
    with DB.connect() as conn:
        CUSTOM.init_schema(conn)
        sheets = CUSTOM.list_sheets(conn)
    built_in = [{"key": k, "customer": c["customer"], "label": c["label"]}
                for k, c in DATA_SHEETS.items() if not c.get("custom")]
    return jsonify({"sheets": sheets, "built_in": built_in})


@bp.route("/api/custom-sheets/preview", methods=["POST"])
def api_custom_sheet_preview():
    try:
        return jsonify(CUSTOM.preview(request.get_json(silent=True)))
    except CUSTOM.SheetError as e:
        return err(explain(e))


@bp.route("/api/custom-sheets", methods=["POST"])
@bp.route("/api/custom-sheets/<key>", methods=["PUT"])
def api_custom_sheet_save(key=None):
    data = json_body()
    who = ((str(data.pop("operator", "") or "")).strip() or actor() or "")[:40] or None
    try:
        sheet = CUSTOM.save(data, who=who, key=key)
    except CUSTOM.SheetError as e:
        return err(explain(e))
    with DB.connect() as conn:
        log_activity(conn, "data_sheet", None, f"Data sheet for {sheet['customer']} {'changed' if key else 'added'}", who)
        conn.commit()
    return jsonify({"success": True, "sheet": sheet}), 200 if key else 201


@bp.route("/api/custom-sheets/<key>/retire", methods=["POST"])
def api_custom_sheet_retire(key):
    data = json_body()
    try:
        sheet = CUSTOM.set_retired(key, bool(data.get("retired", True)), who=actor())
    except CUSTOM.SheetError as e:
        return err(explain(e))
    return jsonify({"success": True, "sheet": sheet})


@bp.route("/api/custom-sheets/<key>", methods=["DELETE"])
def api_custom_sheet_delete(key):
    try:
        CUSTOM.delete(key)
    except CUSTOM.SheetError as e:
        return err(explain(e))
    return jsonify({"success": True})

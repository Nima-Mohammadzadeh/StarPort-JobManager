"""
Stock list API: STK part number -> label size and inlay (stock_parts.py).
"""
import os

from flask import Blueprint, current_app, jsonify, request

import db as DB
import stock_parts as STOCK
from routes.common import err, json_body
from services.common import actor, log_activity
from safe import explain


bp = Blueprint("stock", __name__)


@bp.route("/api/stock")
def api_stock_list():
    with DB.connect() as conn:
        return jsonify({"parts": STOCK.search(conn, request.args.get("q", ""), request.args.get("status")),
                        "counts": STOCK.counts(conn)})


@bp.route("/api/stock/lookup")
def api_stock_lookup():
    with DB.connect() as conn:
        return jsonify(STOCK.lookup(conn, request.args.get("part", "")))


@bp.route("/api/stock", methods=["POST"])
def api_stock_add():
    data = json_body()
    try:
        with DB.connect() as conn:
            row = STOCK.add(conn, data, actor())
            log_activity(conn, "stock", None, f"Stock list: added {row['part_number']}"
                         + (f" ({row['label_size']}, {row['inlay']})" if row["status"] == STOCK.REGISTERED
                            else " (waiting for size and inlay)"))
            conn.commit()
    except STOCK.StockError as e:
        return err(explain(e), 409 if "already" in explain(e) else 400)
    return jsonify({"part": row}), 201


@bp.route("/api/stock/<int:pid>", methods=["PATCH"])
def api_stock_edit(pid):
    data = json_body()
    try:
        with DB.connect() as conn:
            row = STOCK.update(conn, pid, data, actor())
            if not row:
                return err("That stock part is no longer on the list.", 404)
            log_activity(conn, "stock", None, f"Stock list: changed {row['part_number']}"
                         f" ({row['label_size'] or 'no size'}, {row['inlay'] or 'no inlay'})")
            conn.commit()
    except STOCK.StockError as e:
        return err(explain(e), 409 if "already" in explain(e) else 400)
    return jsonify({"part": row})


@bp.route("/api/stock/<int:pid>", methods=["DELETE"])
def api_stock_remove(pid):
    with DB.connect() as conn:
        row = STOCK.remove(conn, pid)
        if not row:
            return err("That stock part is no longer on the list.", 404)
        log_activity(conn, "stock", None, f"Stock list: removed {row['part_number']}"
                     f" ({row['label_size'] or 'no size'}, {row['inlay'] or 'no inlay'})")
        conn.commit()
    return jsonify({"removed": row})


@bp.route("/api/stock/import", methods=["POST"])
def api_stock_import():
    f = request.files.get("file")
    if not f or not f.filename:
        return err("Choose the stock spreadsheet (.xlsx or .csv).")
    try:
        rows = STOCK.read_rows(f.filename, f.read())
        with DB.connect() as conn:
            res = STOCK.import_rows(conn, rows, actor(), os.path.basename(f.filename))
            if res["added"] or res["filled"]:
                log_activity(conn, "stock", None, f"Stock list: imported {os.path.basename(f.filename)}, "
                             f"{len(res['added'])} added, {len(res['filled'])} filled in")
            conn.commit()
    except STOCK.StockError as e:
        return err(explain(e))
    except Exception:                            # a damaged or password-protected workbook
        current_app.logger.exception("Stock list import failed")
        return err("Couldn't read that file. Check it opens in Excel and isn't password-protected.")
    return jsonify(res)

"""
Ribbon inventory API (Tools > Ribbon inventory).
"""
from flask import Blueprint, jsonify

import db as DB
from routes.common import err, json_body
from services.common import actor, log_activity, now_str
from services.ribbon_stock import ribbon_inventory, ribbon_needs


bp = Blueprint("ribbon", __name__)


@bp.route("/api/ribbon/needs")
def api_ribbon_needs():
    return jsonify(ribbon_needs())


@bp.route("/api/ribbon/inventory")
def api_ribbon_inventory():
    return jsonify(ribbon_inventory())


@bp.route("/api/ribbon/inventory", methods=["POST"])
def api_ribbon_inventory_save():
    """Set the rolls on hand (a count) or add to it (received: +n, used: -n), and/or the reorder point.
    Every change to on hand is logged with who and why."""
    d = json_body()
    code = str(d.get("code") or "").strip()[:80]
    width = str(d.get("width") or "").strip()[:12]
    if not code:
        return err("Which ribbon?")
    who = (str(d.get("operator") or "").strip()[:40]) or actor()
    note = str(d.get("note") or "").strip()[:200] or None

    counts, labels = {}, {"on_hand": "On hand", "add": "Add", "reorder_at": "Reorder at"}
    for k, label in labels.items():
        v = d.get(k)
        if v in (None, ""):
            counts[k] = None
            continue
        try:
            n = float(v)
        except (TypeError, ValueError):
            n = None
        if n is None or not -100000 <= n <= 100000:
            return err(f"{label} must be a number of rolls")
        counts[k] = round(n, 2)
    set_to, add, reorder = counts["on_hand"], counts["add"], counts["reorder_at"]
    if set_to is not None and set_to < 0 or reorder is not None and reorder < 0:
        return err("Rolls can't be below 0")
    if set_to is None and add is None and "reorder_at" not in d:
        return err("Nothing to change")
    ts = now_str()
    with DB.connect() as conn:
        row = conn.execute("SELECT * FROM ribbon_stock WHERE code=? AND width=?", (code, width)).fetchone()
        before = row["on_hand"] if row else 0
        after = set_to if set_to is not None else before
        if add is not None:
            after = round(after + add, 2)
        if after < 0:
            return err(f"That would leave {after:g} rolls. On hand is {before:g}.")
        new_reorder = reorder if "reorder_at" in d else (row["reorder_at"] if row else None)
        conn.execute("""INSERT INTO ribbon_stock (code, width, on_hand, reorder_at, updated_at, updated_by) VALUES (?,?,?,?,?,?)
            ON CONFLICT(code, width) DO UPDATE SET on_hand=excluded.on_hand, reorder_at=excluded.reorder_at,
            updated_at=excluded.updated_at, updated_by=excluded.updated_by""", (code, width, after, new_reorder, ts, who))
        if after != before:
            why = note or ("count" if set_to is not None and add is None else "received" if (add or 0) > 0 else "used")
            conn.execute("INSERT INTO ribbon_stock_log (ts, code, width, change, on_hand, who, note) VALUES (?,?,?,?,?,?,?)",
                         (ts, code, width, round(after - before, 2), after, who, why))
            log_activity(conn, "ribbon", None, f"Ribbon {code} {width}: {before:g} -> {after:g} rolls ({why})", who)
        conn.commit()
    return jsonify({"success": True, "on_hand": after, "reorder_at": new_reorder})

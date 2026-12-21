"""
Ribbon stock: how much ribbon a job uses, what the open jobs still need, and the rolls on hand.
"""
import db as DB
import ribbon as RIBBON
from services.common import job_label
from services.jobs import job_total_qty
from services.settings import get_settings


def ribbon_estimate(job, labels, settings=None):
    """How much ribbon this job uses (ribbon.estimate with the shared settings)."""
    st = settings or get_settings()
    gap = 0 if RIBBON.is_hangtag(job.get("title"), job.get("part_number")) else st["ribbon_gap_in"]
    return RIBBON.estimate(job.get("ribbon"), job.get("label_size"), labels,
                           st["ribbon_roll_m"], gap, st["ribbon_waste_pct"])


def ribbon_needs():
    """Ribbon the open jobs still need, by ribbon, for keeping ribbon stock.
    Open = not archived and not Complete or Cancelled. A job counts its labels on rolls not yet done."""
    st = get_settings()
    out, missing = {}, []
    with DB.connect() as conn:
        jobs = [dict(r) for r in conn.execute(
            "SELECT * FROM jobs WHERE archived_at IS NULL AND status NOT IN ('Complete','Cancelled') ORDER BY id")]
        for j in jobs:
            RIBBON.with_ribbon(j)
            total = job_total_qty(conn, j) if j.get("quantity") else 0
            done = conn.execute("""SELECT COALESCE(SUM(quantity),0) FROM job_rolls WHERE job_id=?
                                   AND status IN ('complete','verified')""", (j["id"],)).fetchone()[0]
            left = max(0, total - int(done or 0))
            if not left:
                continue
            est = ribbon_estimate(j, left, st)
            label = job_label(j)
            if not est:
                missing.append({"id": j["id"], "job": label, "why": "no material set" if not j["ribbon"] else "no label size"})
                continue
            r = j["ribbon"]
            key = (r["code"], r["width"] or "")
            g = out.setdefault(key, {"code": r["code"], "width": r["width"], "color": r["color"] if r.get("colored") else None,
                                     "roll_m": est["roll_m"], "metres": 0.0, "jobs": []})
            g["metres"] += est["metres"]
            g["jobs"].append({"id": j["id"], "job": label, "labels_left": left, "rolls": est["rolls"]})
    groups = []
    for g in out.values():
        g["rolls"] = round(g["metres"] / g["roll_m"], 2)
        g["metres"] = round(g["metres"], 1)
        g["pull"] = -(-int(round(g["rolls"] * 1000)) // 1000)
        groups.append(g)
    groups.sort(key=lambda g: (-g["rolls"], g["code"]))
    return {"ribbons": groups, "missing": missing,
            "settings": {k: st[k] for k in ("ribbon_roll_m", "ribbon_gap_in", "ribbon_waste_pct")}}


def ribbon_inventory():
    """Rolls on hand for every stocked ribbon, what open jobs still need, and what is left after them."""
    needs = ribbon_needs()
    need = {(g["code"], g["width"] or ""): g for g in needs["ribbons"]}
    with DB.connect() as conn:
        stock = {(r["code"], r["width"]): dict(r) for r in conn.execute("SELECT * FROM ribbon_stock")}
        log = [dict(r) for r in conn.execute("SELECT * FROM ribbon_stock_log ORDER BY id DESC LIMIT 30")]
    rows = []
    keys = [(c["code"], c["width"]) for c in RIBBON.catalog()]
    colors = {c["code"]: c["color"] for c in RIBBON.catalog()}
    keys += [k for k in list(stock) + list(need) if k not in keys]       # anything else on hand or needed
    for k in keys:
        s, n = stock.get(k, {}), need.get(k)
        on_hand = s.get("on_hand") or 0
        needed = n["rolls"] if n else 0
        after = round(on_hand - needed, 2)
        reorder = s.get("reorder_at")
        if reorder is None:
            reorder = RIBBON.DEFAULT_REORDER_AT
        rows.append({"code": k[0], "width": k[1], "color": colors.get(k[0]) or (n or {}).get("color"),
                     "on_hand": on_hand, "reorder_at": reorder, "needed": needed, "jobs": n["jobs"] if n else [],
                     "after": after, "updated_at": s.get("updated_at"), "updated_by": s.get("updated_by"),
                     "state": "short" if after < 0 else "low" if after < reorder else "ok"})
    return {"ribbons": rows, "missing": needs["missing"], "log": log, "settings": needs["settings"]}

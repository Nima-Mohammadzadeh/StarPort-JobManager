"""
ribbon_stock.py — ribbon rolls on hand, and what the open jobs still need
=========================================================================
ribbon.py says which ribbon a job takes and how much; this keeps the count for the Inventory page (signed-in people only).

    ribbon_stock       one row per ribbon and width: rolls on hand and its reorder point
    ribbon_stock_log   every change to a count, with who and why

Kept in the app database. The tables are made on first use (no migration step), like the Help tips.
Counts only change when someone enters them: finishing a job doesn't take rolls off. The stock log is the only history:
nothing about a count goes to the activity log, which everyone reads.
"""
import io
from datetime import datetime

from openpyxl import Workbook
from openpyxl.cell.cell import ILLEGAL_CHARACTERS_RE
from openpyxl.styles import Font

from jobmanager import ribbon as RIBBON

ROLLS_MAX = 100000


class RibbonStockError(ValueError):
    pass


def init_schema(conn):
    """Also used by the restore tool, so a backup made before this existed gets the tables too."""
    conn.execute("""CREATE TABLE IF NOT EXISTS ribbon_stock (
        code TEXT NOT NULL, width TEXT NOT NULL DEFAULT '', on_hand REAL NOT NULL DEFAULT 0,
        reorder_at REAL, updated_at TEXT, updated_by TEXT, PRIMARY KEY (code, width))""")
    conn.execute("""CREATE TABLE IF NOT EXISTS ribbon_stock_log (
        id INTEGER PRIMARY KEY AUTOINCREMENT, ts TEXT NOT NULL, code TEXT NOT NULL, width TEXT NOT NULL DEFAULT '',
        change REAL NOT NULL, on_hand REAL NOT NULL, who TEXT, note TEXT)""")


def job_estimate(job, labels, settings):
    """How much ribbon this many of the job's labels use. job has been through ribbon.with_ribbon."""
    gap = 0 if RIBBON.is_hangtag(job.get("title"), job.get("part_number")) else settings["ribbon_gap_in"]
    return RIBBON.estimate(job.get("ribbon"), job.get("label_size"), labels,
                           settings["ribbon_roll_m"], gap, settings["ribbon_waste_pct"])


def _stock_key(ribbon):
    """The inventory row a job's ribbon comes from. A stocked ribbon typed by hand lands on its own row."""
    colored = RIBBON.colored_ribbon(ribbon["code"])
    if colored:
        return colored["name"], colored["width"]
    code = next((c for c in RIBBON.RIBBONS.values() if c.lower() == ribbon["code"].lower()), ribbon["code"])
    return code, ribbon["width"] or ""


def needs(conn, settings, total_qty) -> tuple:
    """({(code, width): {"rolls", "jobs"}}, [open jobs that can't be counted]).
    Open = not archived, Complete or Cancelled. Only labels on rolls not yet done count.
    total_qty(conn, job) gives the job's labels with overage and additions."""
    out, missing = {}, []
    for row in conn.execute("SELECT * FROM jobs WHERE archived_at IS NULL "
                            "AND status NOT IN ('Complete','Cancelled') ORDER BY id").fetchall():
        job = RIBBON.with_ribbon(dict(row))
        done = conn.execute("SELECT COALESCE(SUM(quantity),0) FROM job_rolls WHERE job_id=? "
                            "AND status IN ('complete','verified')", (job["id"],)).fetchone()[0]
        left = total_qty(conn, job) - int(done)
        if left <= 0:
            continue
        label = f"{job['customer'] or ''} {job['job_ticket'] or job['job_number']}".strip()
        est = job_estimate(job, left, settings)
        if not est:
            missing.append({"id": job["id"], "job": label, "why": "no label size" if job["ribbon"] else "no material"})
            continue
        g = out.setdefault(_stock_key(job["ribbon"]), {"rolls": 0.0, "jobs": []})
        g["rolls"] += est["metres"] / est["roll_m"]
        g["jobs"].append({"id": job["id"], "job": label, "labels_left": left, "rolls": est["rolls"]})
    return out, missing


def inventory(conn, settings, total_qty) -> dict:
    """Every stocked ribbon: rolls on hand, what open jobs still need, what is left after them, and its state."""
    init_schema(conn)
    need, missing = needs(conn, settings, total_qty)
    stock = {(r["code"], r["width"]): dict(r) for r in conn.execute("SELECT * FROM ribbon_stock")}
    colors = {(c["code"], c["width"]): c["color"] for c in RIBBON.catalog()}
    rows = []
    for key in dict.fromkeys([*colors, *stock, *need]):         # the catalog first, then anything else held or needed
        s, n = stock.get(key, {}), need.get(key, {"rolls": 0, "jobs": []})
        on_hand, needed = s.get("on_hand") or 0, round(n["rolls"], 2)
        after = round(on_hand - needed, 2)
        reorder = RIBBON.DEFAULT_REORDER_AT if s.get("reorder_at") is None else s["reorder_at"]
        rows.append({"code": key[0], "width": key[1], "color": colors.get(key), "on_hand": on_hand, "reorder_at": reorder,
                     "needed": needed, "jobs": n["jobs"], "after": after,
                     "state": "short" if after < 0 else "low" if after < reorder else "ok"})
    log = [dict(r) for r in conn.execute("SELECT * FROM ribbon_stock_log ORDER BY id DESC LIMIT 30")]
    return {"ribbons": rows, "missing": missing, "log": log}


def _rolls(value, label, low=0):
    """A number of rolls, or None for blank."""
    if value is None or value == "":
        return None
    try:
        n = None if isinstance(value, bool) else float(value)
    except (TypeError, ValueError, OverflowError):
        n = None
    if n is None or not low <= n <= ROLLS_MAX:
        raise RibbonStockError(f"{label} must be a number of rolls" + (", 0 or more" if low == 0 else ""))
    return round(n, 2)


def change(conn, code, width, data, who) -> dict:
    """Set the rolls on hand (on_hand: a count), or add to them (add: + received, - used), and/or the reorder
    point (reorder_at, blank = the usual one). Returns {"before", "on_hand", "why"}; the caller commits."""
    try:
        f"{code}{width}".encode()                   # half a surrogate pair from JSON: SQLite can't take it
    except UnicodeEncodeError:
        code = ""
    if not code:
        raise RibbonStockError("Which ribbon?")
    count, add = _rolls(data.get("on_hand"), "On hand"), _rolls(data.get("add"), "Rolls", low=-ROLLS_MAX)
    reorder = _rolls(data.get("reorder_at"), "Reorder at")
    if count is None and add is None and "reorder_at" not in data:
        raise RibbonStockError("Nothing to change")
    init_schema(conn)
    conn.commit()
    conn.execute("BEGIN IMMEDIATE")                 # two PCs adding rolls at once must both count
    row = conn.execute("SELECT * FROM ribbon_stock WHERE code=? AND width=?", (code, width)).fetchone()
    before = row["on_hand"] if row else 0
    after = round((before if count is None else count) + (add or 0), 2)
    if after < 0:
        raise RibbonStockError(f"That would leave {after:g} rolls. On hand is {before:g}.")
    if "reorder_at" not in data:
        reorder = row["reorder_at"] if row else None
    now = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    conn.execute("""INSERT INTO ribbon_stock (code, width, on_hand, reorder_at, updated_at, updated_by) VALUES (?,?,?,?,?,?)
        ON CONFLICT(code, width) DO UPDATE SET on_hand=excluded.on_hand, reorder_at=excluded.reorder_at,
        updated_at=excluded.updated_at, updated_by=excluded.updated_by""", (code, width, after, reorder, now, who))
    why = "counted" if add is None else "received" if add > 0 else "used"
    if after != before:
        conn.execute("INSERT INTO ribbon_stock_log (ts, code, width, change, on_hand, who, note) VALUES (?,?,?,?,?,?,?)",
                     (now, code, width, round(after - before, 2), after, who, why))
    return {"before": before, "on_hand": after, "why": why}


# ── Excel export ─────────────────────────────────────────────────────────────
STATE_WORDS = {"short": "Short", "low": "Reorder", "ok": "OK"}


def _sheet(ws, header, rows):
    """A bold, frozen header row, the rows, and columns wide enough for them."""
    ws.append(header)
    for cell in ws[1]:
        cell.font = Font(bold=True)
    ws.freeze_panes = "A2"
    for values in rows:
        ws.append([ILLEGAL_CHARACTERS_RE.sub("", v) if isinstance(v, str) else v for v in values])
        for cell in ws[ws.max_row]:
            if cell.data_type == "f":
                cell.data_type = "s"                # typed text that starts with "=" stays text
            elif isinstance(cell.value, datetime):
                cell.number_format = "yyyy-mm-dd hh:mm"
    for column in ws.columns:
        longest = max(16 if isinstance(c.value, datetime) else len(str(c.value if c.value is not None else "")) for c in column)
        ws.column_dimensions[column[0].column_letter].width = min(60, max(10, longest + 3))


def workbook(conn, settings, total_qty) -> bytes:
    """The inventory as .xlsx: "Stock" (every ribbon now) and "History" (every change, newest first)."""
    wb = Workbook()
    wb.active.title = "Stock"
    _sheet(wb.active, ["Ribbon", "Width", "Color", "On hand", "Needed", "Left", "Reorder at", "Status"],
           [[r["code"], r["width"], r["color"], r["on_hand"], r["needed"], r["after"], r["reorder_at"], STATE_WORDS[r["state"]]]
            for r in inventory(conn, settings, total_qty)["ribbons"]])
    _sheet(wb.create_sheet("History"), ["Date", "Ribbon", "Width", "Change", "On hand", "Who", "Why"],
           [[datetime.strptime(e["ts"], "%Y-%m-%d %H:%M:%S"), e["code"], e["width"], e["change"], e["on_hand"], e["who"], e["note"]]
            for e in conn.execute("SELECT * FROM ribbon_stock_log ORDER BY id DESC")])
    out = io.BytesIO()
    wb.save(out)
    return out.getvalue()

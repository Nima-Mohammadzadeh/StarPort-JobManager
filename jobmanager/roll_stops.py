"""
roll_stops.py — why a roll was stopped partway, and the monthly count of it
===========================================================================
One row in roll_stops per stop: opened when a roll is stopped partway, closed when that roll is resumed, completed or
reset. A roll has at most one open row. A roll stopped before this table existed has none.
"""
from datetime import datetime

REASONS = ["Ribbon ran out", "Label jam", "Bad tags", "Wrong data", "Printer problem", "End of day", "Other"]
NO_REASON = "No reason given"
LISTED = 200


class StopError(ValueError):
    pass


def init_schema(conn):
    conn.execute("""CREATE TABLE IF NOT EXISTS roll_stops (
        id INTEGER PRIMARY KEY AUTOINCREMENT, job_id INTEGER NOT NULL REFERENCES jobs(id) ON DELETE CASCADE,
        roll_number INTEGER NOT NULL, reason TEXT, damaged INTEGER, printer TEXT,
        stopped_at TEXT NOT NULL, stopped_by TEXT, ended_at TEXT, ended_by TEXT)""")
    conn.execute("CREATE INDEX IF NOT EXISTS ix_roll_stops_when ON roll_stops(stopped_at)")
    conn.execute("CREATE UNIQUE INDEX IF NOT EXISTS ux_roll_stops_open ON roll_stops(job_id, roll_number) WHERE ended_at IS NULL")


# ---------------------------------------------------------------- changing
def clean(data):
    """The answers under Stop, checked. Both may be left out: the Android app's calls don't send them yet."""
    reason, damaged = data.get("reason"), data.get("damaged")
    if reason in (None, ""):
        reason = None
    elif reason not in REASONS:
        raise StopError("Pick why the roll stopped from the list. Refresh the page if you don't see it.")
    if damaged in (None, ""):
        damaged = None
    else:
        text = str(damaged).strip().replace(",", "")
        if isinstance(damaged, (bool, float)) or not (text.isascii() and text.isdigit()) or len(text) > 9:
            raise StopError("Damaged labels must be a whole number, 0 or more.")
        damaged = int(text)
    return {"reason": reason, "damaged": damaged}


def add(conn, job_id, roll, stop, who, ts):
    """Open a stop. roll: its job_rolls row. Raises StopError before writing if more labels are damaged than it holds."""
    stop = stop or {"reason": None, "damaged": None}
    n = roll["roll_number"]
    if stop["damaged"] and roll["quantity"] and stop["damaged"] > roll["quantity"]:
        raise StopError(f"Roll {n} only has {roll['quantity']:,} labels. Check the damaged count.")
    end(conn, job_id, [n], who, ts)
    conn.execute("INSERT INTO roll_stops (job_id, roll_number, reason, damaged, printer, stopped_at, stopped_by) VALUES (?,?,?,?,?,?,?)",
                 (job_id, n, stop["reason"], stop["damaged"], roll["printer"], ts, who))


def end(conn, job_id, nums, who, ts):
    """Close the open stops of these rolls. Rolls without one are left alone."""
    conn.executemany("UPDATE roll_stops SET ended_at=?, ended_by=? WHERE job_id=? AND roll_number=? AND ended_at IS NULL",
                     [(ts, who, job_id, n) for n in nums])


def words(stop):
    """' (Label jam, 12 damaged)' for the activity log, or '' when nothing was given."""
    said = [stop["reason"]] if stop and stop["reason"] else []
    if stop and stop["damaged"]:
        said.append(f"{stop['damaged']:,} damaged")
    return f" ({', '.join(said)})" if said else ""


# ---------------------------------------------------------------- reading
def attach(conn, job_id, rolls):
    """Give each stopped roll its reason and damaged count."""
    open_ = {r["roll_number"]: {"reason": r["reason"], "damaged": r["damaged"]} for r in conn.execute(
        "SELECT roll_number, reason, damaged FROM roll_stops WHERE job_id=? AND ended_at IS NULL", (job_id,))}
    for r in rolls:
        r["stop"] = open_.get(r["roll_number"]) if r["status"] == "paused" else None
    return rolls


def _minutes(start, end):
    """Minutes stopped, or None when the roll wasn't restarted on the same day: nobody was waiting on it all night."""
    if not end or start[:10] != end[:10]:
        return None
    return max(0, (datetime.fromisoformat(end) - datetime.fromisoformat(start)).total_seconds() / 60)


def month_view(conn, month, today):
    """The month's stops added up by reason, most time first, and the stops themselves, newest first."""
    rows = [dict(r) for r in conn.execute("""SELECT s.*, j.customer, j.job_ticket, j.job_number FROM roll_stops s
        JOIN jobs j ON j.id = s.job_id WHERE s.stopped_at >= ? AND s.stopped_at < ? ORDER BY s.stopped_at DESC, s.id DESC""",
                                              (month + "-01", month + "-32"))]
    by = {}
    for r in rows:
        r["reason"] = r["reason"] or NO_REASON
        r["minutes"] = _minutes(r["stopped_at"], r["ended_at"])
        g = by.setdefault(r["reason"], {"reason": r["reason"], "stops": 0, "minutes": 0, "untimed": 0, "damaged": 0})
        g["stops"] += 1
        g["damaged"] += r["damaged"] or 0
        if r["minutes"] is None:
            g["untimed"] += 1
        else:
            g["minutes"] += r["minutes"]
    reasons = sorted(by.values(), key=lambda g: (-g["minutes"], -g["stops"], g["reason"]))
    for x in reasons + rows:
        x["minutes"] = None if x["minutes"] is None else round(x["minutes"])
    months = {r[0] for r in conn.execute("SELECT DISTINCT substr(stopped_at, 1, 7) FROM roll_stops")} | {today[:7], month}
    keep = ("job_id", "customer", "job_ticket", "job_number", "roll_number", "reason", "damaged", "printer", "stopped_at", "stopped_by",
            "ended_at", "minutes")
    return {"month": month, "months": sorted(months, reverse=True), "reasons": reasons, "total": len(rows),
            "stops": [{k: r[k] for k in keep} for r in rows[:LISTED]]}

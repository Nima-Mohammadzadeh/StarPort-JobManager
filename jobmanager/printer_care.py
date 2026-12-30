"""
printer_care.py — when each printer needs cleaning
==================================================
Counts the labels a printer has run since it was last cleaned, and the label jams in that time. A person records a
cleaning with one button on the Printer line-up.

    printer_cleanings    one row per cleaning: printer, when, who. An undone one stays, marked, so a restore can't bring it back.
                         The row with no printer says when counting began, for printers never cleaned since.

A roll counts in full when it is completed, for the printer it was on then. Nothing here changes rolls or stops. The
table is made at every start, like printer_loads, so it takes no database version number.
"""

SOON = 0.8                               # this far to the next cleaning, the column says it is close


class CareError(ValueError):
    def __init__(self, message, status=400):
        super().__init__(message)
        self.status = status


def init_schema(conn):
    """Also used by the restore tool, so a backup made before this existed gets the table too."""
    conn.execute("""CREATE TABLE IF NOT EXISTS printer_cleanings (
        id INTEGER PRIMARY KEY AUTOINCREMENT, printer TEXT NOT NULL, cleaned_at TEXT NOT NULL, cleaned_by TEXT,
        undone INTEGER NOT NULL DEFAULT 0)""")


def begin(conn, ts):
    """Start counting now, once. Work from before is left out, or every printer would be due on the first day."""
    if not conn.execute("SELECT 1 FROM printer_cleanings WHERE printer=''").fetchone():
        conn.execute("INSERT INTO printer_cleanings (printer, cleaned_at) VALUES ('', ?)", (ts,))


def _last(conn):
    """{printer in lower case: its latest cleaning}. '' is where counting began."""
    out = {}
    for r in conn.execute("SELECT id, printer, cleaned_at, cleaned_by FROM printer_cleanings WHERE undone=0 ORDER BY cleaned_at, id"):
        if r["printer"] or "" not in out:                # two starts (a restore on a new PC): the earlier one
            out[r["printer"].lower()] = dict(r)
    return out


def view(conn, printers, every, today) -> dict:
    """{printer in lower case: labels and jams since its last cleaning, and whether it is due}. Empty when every is 0 (off)."""
    if not every:
        return {}
    last, out = _last(conn), {}
    began = last.get("", {}).get("cleaned_at", "")
    for name in printers:
        c = last.get(name.lower())
        out[name.lower()] = {"id": c and c["id"], "at": c and c["cleaned_at"], "by": c and c["cleaned_by"], "since": c["cleaned_at"] if c else began,
                             "undo": bool(c) and c["cleaned_at"][:10] == today, "every": every, "labels": 0, "jams": 0}
    first = min((c["since"] for c in out.values()), default="")
    for key, sql in (("labels", """SELECT printer, completed_at AS ts, quantity AS n FROM job_rolls
                                   WHERE status IN ('complete','verified') AND completed_at > ?"""),
                     ("jams", "SELECT printer, stopped_at AS ts, 1 AS n FROM roll_stops WHERE reason='Label jam' AND stopped_at > ?")):
        for r in conn.execute(sql, (first,)):
            c = out.get((r["printer"] or "").lower())
            if c and r["ts"] > c["since"]:
                c[key] += r["n"] or 0
    for c in out.values():
        c["state"] = "due" if c["labels"] >= every else "soon" if c["labels"] >= every * SOON else ""
    return out


def clean(conn, printer, seen, who, ts, printers) -> str:
    """Record a cleaning. seen: the id of the last one the person's screen showed, so two people can't record the same
    one. Call with the write lock held; the caller commits. Returns the printer's name as in Settings."""
    name = next((p for p in printers if p.lower() == printer.lower()), None)
    if not name:
        raise CareError("That printer is not in the printer list. Add it in Settings, Printers.")
    if not who:
        raise CareError("Enter who cleaned it.")
    last = _last(conn).get(name.lower())
    if (last and last["id"]) != seen:
        raise CareError(f"The cleaning record for {name} has just changed. Look again first.", 409)
    conn.execute("INSERT INTO printer_cleanings (printer, cleaned_at, cleaned_by) VALUES (?,?,?)", (name, ts, who))
    return name


def undo(conn, cleaning_id, today) -> str:
    """Take back a printer's latest cleaning, on the day it was recorded. The count goes on from the one before."""
    r = conn.execute("SELECT printer, cleaned_at FROM printer_cleanings WHERE id=? AND printer<>''", (cleaning_id,)).fetchone()
    if not r:
        raise CareError("Cleaning not found", 404)
    if _last(conn).get(r["printer"].lower(), {}).get("id") != cleaning_id:
        raise CareError(f"The cleaning record for {r['printer']} has just changed. Look again first.", 409)
    if r["cleaned_at"][:10] != today:
        raise CareError("Only a cleaning from today can be undone.", 409)
    conn.execute("UPDATE printer_cleanings SET undone=1 WHERE id=?", (cleaning_id,))
    return r["printer"]


def restore(cur, new):
    """For restore_backup.py: every cleaning here now, plus what only the backup has."""
    if not cur.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='printer_cleanings'").fetchone():
        return
    for r in cur.execute("SELECT printer, cleaned_at, cleaned_by, undone FROM printer_cleanings ORDER BY id"):
        new.execute("DELETE FROM printer_cleanings WHERE printer=? AND cleaned_at=?", (r["printer"], r["cleaned_at"]))
        new.execute("INSERT INTO printer_cleanings (printer, cleaned_at, cleaned_by, undone) VALUES (?,?,?,?)", tuple(r))

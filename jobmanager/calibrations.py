"""
calibrations.py: the RFID calibration that worked last time
===========================================================
An operator records each RFID calibration: pass or fail, antenna, slide position, tag position and the name the settings
were saved under. The next job with that inlay shows the last one that passed on each printer, so the operator starts
from it. It only informs: calibration is still run every time, and RFID power is never recorded or suggested.

    printer_calibrations    one row per calibration. A removed one stays, marked, so a restore can't bring it back.

Read it with view(). The tag's place depends on the label as well as the inlay, so one made on the same label size is
preferred, and one from another size says so. The table is made at every start, like custom_sheets, so it takes no
database version number.
"""
import re

ANTENNAS = ("Internal", "External")
LIMITS = {"slide": 20, "position": 40, "settings": 40, "note": 200}
COLS = ("printer", "inlay", "inlay_key", "label_size", "result", "antenna", "slide", "position", "settings", "note", "ticket",
        "made_at", "made_by", "undone")


class CalError(ValueError):
    def __init__(self, message, status=400):
        super().__init__(message)
        self.status = status


def init_schema(conn):
    """Also used by the restore tool, so a backup made before this existed gets the table too."""
    conn.execute("""CREATE TABLE IF NOT EXISTS printer_calibrations (
        id INTEGER PRIMARY KEY AUTOINCREMENT, printer TEXT NOT NULL, inlay TEXT NOT NULL, inlay_key TEXT NOT NULL,
        label_size TEXT, result TEXT NOT NULL, antenna TEXT, slide TEXT, position TEXT, settings TEXT, note TEXT, ticket TEXT,
        made_at TEXT NOT NULL, made_by TEXT, undone INTEGER NOT NULL DEFAULT 0)""")
    conn.execute("CREATE INDEX IF NOT EXISTS ix_calibrations_inlay ON printer_calibrations(inlay_key)")


def inlay_key(name) -> str:
    """"Nova M730", "NOVA-M730" and "nova m730" are one inlay. "" when the job names none."""
    key = re.sub(r"[\s_-]+", "", str(name or "")).lower()
    return "" if key in ("n/a", "na", "none") else key


def _size(text) -> str:
    return re.sub(r"[\s\"”″]+", "", str(text or "")).lower()


def view(conn, inlay, label_size="") -> dict | None:
    """What is known for an inlay: {inlay, printers: [{printer, passed, failed}]}, the latest first. None without an inlay.
    passed: the last calibration that passed, or None; its other_size is True when it was on another label size.
    failed: the last one that did not pass on this label size, only when nothing has passed on that size since."""
    key, size = inlay_key(inlay), _size(label_size)
    if not key:
        return None
    by = {}
    for r in conn.execute("SELECT * FROM printer_calibrations WHERE inlay_key=? AND undone=0 ORDER BY made_at DESC, id DESC", (key,)):
        r = {k: r[k] for k in ("id", *COLS) if k not in ("inlay_key", "undone")}
        r["other_size"] = _size(r["label_size"]) != size
        by.setdefault(r["printer"].lower(), []).append(r)
    out = []
    for rows in by.values():
        same = [r for r in rows if not r["other_size"]]
        passed = next((r for r in same if r["result"] == "pass"), None) or next((r for r in rows if r["result"] == "pass"), None)
        failed = same[0] if same and same[0]["result"] == "fail" else None
        if passed or failed:
            out.append({"printer": rows[0]["printer"], "passed": passed, "failed": failed})
    return {"inlay": " ".join(str(inlay).split()), "printers": out}


def _text(data, key):
    v = data.get(key)
    v = " ".join(str(v).split()) if isinstance(v, (str, int, float)) and not isinstance(v, bool) else ""
    if len(v) > LIMITS[key]:
        raise CalError(f"Keep {'the ' + key if key != 'settings' else 'the settings name'} under {LIMITS[key]} characters.")
    return v or None


def record(conn, job, data, who, ts, printers) -> dict:
    """Save one calibration of a job's inlay. printers: the names in Settings. The caller commits."""
    if not inlay_key(job.get("inlay_type")):
        raise CalError("This job has no inlay. Add it in Edit job first.")
    asked = " ".join(str(data.get("printer") or "").split())
    name = next((p for p in printers if p.lower() == asked.lower()), None)
    if not name:
        raise CalError("Pick a printer from the list." if not asked else f"{asked} is not in the printer list. Add it in Settings, Printers.")
    result, antenna = data.get("result"), data.get("antenna") or None
    if result not in ("pass", "fail"):
        raise CalError("Say whether the calibration passed.")
    if antenna not in (None, *ANTENNAS):
        raise CalError("Pick the internal or the external antenna.")
    row = {k: _text(data, k) for k in LIMITS}
    if result == "pass" and not (row["position"] or row["slide"] or row["settings"]):
        raise CalError("Enter the slide position, the tag position or the settings name, so the next person can start from it.")
    if not who:
        raise CalError("Enter your name.")
    row.update(printer=name, inlay=" ".join(job["inlay_type"].split()), inlay_key=inlay_key(job["inlay_type"]), label_size=job.get("label_size"),
               result=result, antenna=antenna, ticket=job.get("job_ticket") or job.get("job_number"), made_at=ts, made_by=who, undone=0)
    row["id"] = conn.execute(f"INSERT INTO printer_calibrations ({', '.join(COLS)}) VALUES ({', '.join('?' * len(COLS))})",
                             [row[c] for c in COLS]).lastrowid
    return row


def remove(conn, cal_id) -> dict:
    """Take back one recorded by mistake. What was recorded before it shows again."""
    r = conn.execute("SELECT * FROM printer_calibrations WHERE id=? AND undone=0", (cal_id,)).fetchone()
    if not r:
        raise CalError("That calibration was already removed.", 404)
    conn.execute("UPDATE printer_calibrations SET undone=1 WHERE id=?", (cal_id,))
    return dict(r)


def words(r) -> str:
    """The settings in one line: "internal antenna, slide 3, tag position 1.25, saved as NOVA730"."""
    return ", ".join(x for x in (r["antenna"] and f"{r['antenna'].lower()} antenna", r["slide"] and f"slide {r['slide']}",
                                 r["position"] and f"tag position {r['position']}", r["settings"] and f"saved as {r['settings']}") if x)


def restore(cur, new):
    """For restore_backup.py: every calibration here now, plus what only the backup has."""
    if not cur.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='printer_calibrations'").fetchone():
        return
    rows = cur.execute(f"SELECT {', '.join(COLS)} FROM printer_calibrations ORDER BY id").fetchall()
    same = [c for c in COLS if c != "undone"]
    for r in rows:
        new.execute(f"DELETE FROM printer_calibrations WHERE {' AND '.join(c + ' IS ?' for c in same)}", [r[c] for c in same])
    new.executemany(f"INSERT INTO printer_calibrations ({', '.join(COLS)}) VALUES ({', '.join('?' * len(COLS))})", [tuple(r) for r in rows])

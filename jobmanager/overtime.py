"""
overtime.py: who signed up for an overtime shift, and why
=========================================================
The overtime days themselves are in the closed_days setting (closed_days.py). One row here per person and shift.
Nothing is deleted: a name taken off keeps its row, with who took it off and when, so the record stays whole.
"""
import uuid
from datetime import date, timedelta

from jobmanager import closed_days as CLOSED

NAME_MAX, WHY_MAX, PAST_DAYS = 40, 200, 90           # PAST_DAYS: how far back the screen goes; the file has everything
SHIFT_NAMES = {"day": "Day shift", "night": "Night shift"}
FIELDS = ("uid", "day", "shift", "name", "why", "added_by", "added_at", "removed_by", "removed_at")


class OvertimeError(ValueError):
    """A refusal, worded for the person signing up."""


def init_schema(conn):
    """Made at every start, so it needs no database version. Also used by the restore tool."""
    conn.execute("""CREATE TABLE IF NOT EXISTS overtime_signups (
        id INTEGER PRIMARY KEY AUTOINCREMENT, uid TEXT NOT NULL UNIQUE, day TEXT NOT NULL, shift TEXT NOT NULL,
        name TEXT NOT NULL, why TEXT NOT NULL, added_by TEXT, added_at TEXT NOT NULL, removed_by TEXT, removed_at TEXT)""")


def _line(value, most, what, missing):
    v = " ".join(value.split()) if isinstance(value, str) else ""
    if not v:
        raise OvertimeError(missing)
    if len(v) > most:
        raise OvertimeError(f"{what} is too long. Keep it under {most} characters.")
    return v


def _label(day, shift):
    d = date.fromisoformat(day)
    return f"{d:%A} {d:%m/%d/%y}, {SHIFT_NAMES[shift]}"


def _listed(conn):
    """{(day, shift): the reason in Settings} for every overtime shift."""
    out = {}
    for r in CLOSED.entries(conn):
        if r["kind"] == "overtime":
            d, last = date.fromisoformat(r["from"]), date.fromisoformat(r["to"])
            while d <= last:
                for s in SHIFT_NAMES if r["shift"] == "both" else (r["shift"],):
                    out[d.isoformat(), s] = r["name"]
                d += timedelta(days=1)
    return out


def sign_up(conn, day, shift, name, why, who, now):
    """Returns the words for the activity list. The caller holds the write lock, so two PCs can't add a name twice."""
    if (day, shift) not in _listed(conn):
        raise OvertimeError("That shift isn't on the overtime list any more. Refresh the page.")
    name = _line(name, NAME_MAX, "The name", "Pick your name")
    why = _line(why, WHY_MAX, "The reason", "Say why you are working")
    for r in conn.execute("SELECT name FROM overtime_signups WHERE day=? AND shift=? AND removed_at IS NULL", (day, shift)):
        if r["name"].casefold() == name.casefold():
            raise OvertimeError(f"{r['name']} is already signed up for {_label(day, shift)}")
    conn.execute("INSERT INTO overtime_signups (uid, day, shift, name, why, added_by, added_at) VALUES (?,?,?,?,?,?,?)",
                 (uuid.uuid4().hex, day, shift, name, why, who, f"{now:%Y-%m-%d %H:%M:%S}"))
    return f"{name} signed up for overtime: {_label(day, shift)} ({why})"


def take_off(conn, row_id, who, now):
    """Returns the words for the activity list, or None when the name was already taken off."""
    r = conn.execute("SELECT * FROM overtime_signups WHERE id=?", (row_id,)).fetchone()
    if not r:
        raise OvertimeError("That sign-up was not found")
    if r["removed_at"]:
        return None
    conn.execute("UPDATE overtime_signups SET removed_by=?, removed_at=? WHERE id=?", (who, f"{now:%Y-%m-%d %H:%M:%S}", row_id))
    return f"{r['name']} taken off overtime: {_label(r['day'], r['shift'])}"


def listing(conn, now):
    """{"coming": [day], "past": [day]}; a day is {day, shifts: [{shift, why, listed, people}]}. A shift taken off the
    overtime list still shows while someone is signed up for it."""
    listed, people = _listed(conn), {}
    for r in conn.execute("SELECT * FROM overtime_signups WHERE removed_at IS NULL ORDER BY id"):
        people.setdefault((r["day"], r["shift"]), []).append({k: r[k] for k in ("id", "name", "why", "added_by", "added_at")})
    days = {}
    for key in sorted(listed.keys() | people.keys()):       # by date, Day shift first
        days.setdefault(key[0], []).append({"shift": key[1], "why": listed.get(key, ""), "listed": key in listed, "people": people.get(key, [])})
    today, oldest = now.date().isoformat(), (now.date() - timedelta(days=PAST_DAYS)).isoformat()
    rows = [{"day": d, "shifts": s} for d, s in days.items()]
    return {"coming": [r for r in rows if r["day"] >= today], "past": [r for r in reversed(rows) if oldest <= r["day"] < today]}


def table(conn):
    """The whole record for Excel, names taken off included."""
    out = [["Day", "Shift", "Name", "Why", "Signed up", "Entered by", "Taken off", "Taken off by"]]
    for r in conn.execute("SELECT * FROM overtime_signups ORDER BY day, shift, id"):
        out.append([r["day"], SHIFT_NAMES[r["shift"]], r["name"], r["why"], r["added_at"], r["added_by"], r["removed_at"], r["removed_by"]])
    return out


def restore(cur, new):
    """Restoring a backup: every sign-up here now, plus what only the backup has. cur is the current database."""
    if not cur.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='overtime_signups'").fetchone():
        return
    for r in cur.execute(f"SELECT {', '.join(FIELDS)} FROM overtime_signups ORDER BY id"):
        new.execute(f"INSERT INTO overtime_signups ({', '.join(FIELDS)}) VALUES ({', '.join('?' * len(FIELDS))}) "
                    "ON CONFLICT(uid) DO UPDATE SET removed_by=excluded.removed_by, removed_at=excluded.removed_at", tuple(r))

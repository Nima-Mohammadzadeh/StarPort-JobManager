"""
holds.py — why a job is on hold, and who it is waiting on
=========================================================
One row in job_holds per hold: opened when the job is put On Hold, closed when it leaves On Hold. A job has at
most one open row. A job held before this table existed has none until someone adds a reason; view() then
takes the hold time from the activity log.
"""
from datetime import datetime, timedelta

from jobmanager import closed_days as CLOSED

REASONS = ["Material", "Missing info", "Proof", "Setup error", "Equipment", "Quality", "Customer change"]
WAITING_MAX, NOTE_MAX = 60, 500
NEEDED = "Choose a reason and who the job is waiting on. Refresh the page if you don't see these boxes."


class HoldError(ValueError):
    pass


def init_schema(conn):
    """Also used by the restore tool, so a backup made before this existed gets the table too."""
    conn.execute("""CREATE TABLE IF NOT EXISTS job_holds (
        id INTEGER PRIMARY KEY AUTOINCREMENT, job_id INTEGER NOT NULL REFERENCES jobs(id) ON DELETE CASCADE,
        reason TEXT NOT NULL, waiting_on TEXT NOT NULL, note TEXT, held_at TEXT NOT NULL, held_by TEXT,
        from_status TEXT, ended_at TEXT, ended_by TEXT)""")
    conn.execute("CREATE INDEX IF NOT EXISTS ix_holds_job ON job_holds(job_id)")
    conn.execute("CREATE UNIQUE INDEX IF NOT EXISTS ux_holds_open ON job_holds(job_id) WHERE ended_at IS NULL")


# ---------------------------------------------------------------- working days
# closed is the set of dates from closed_days.load().
def next_working_day(day, closed=()):
    d = day + timedelta(days=1)
    while not CLOSED.is_working(d, closed):
        d += timedelta(days=1)
    return d


def working_days(start, now, closed=()):
    """Whole working days between two times: Friday 14:00 to Monday 14:00 is 1. Listed closed days don't count."""
    n, t = 0, next_working_day(start, closed)
    while t <= now:
        n, t = n + 1, next_working_day(t, closed)
    return n


def _lasted(held_at, now, closed):
    try:
        start = datetime.fromisoformat(str(held_at)[:19])
    except ValueError:
        return ""
    n = working_days(start, now, closed)
    if n:
        return f" after {n} working day{'s' if n > 1 else ''}"
    hours = int((now - start).total_seconds() // 3600)
    return f" after {hours} hour{'s' if hours > 1 else ''}" if hours > 0 else " after less than an hour"


# ---------------------------------------------------------------- reading
def _open_row(conn, job_id):
    return conn.execute("SELECT * FROM job_holds WHERE job_id=? AND ended_at IS NULL", (job_id,)).fetchone()


def _since(conn, job):
    """(time, name) of the latest hold in the activity log, for a hold with no row."""
    row = conn.execute("""SELECT ts, actor FROM activity WHERE job_id=? AND kind='status'
                          AND message LIKE '%set to On Hold%' ORDER BY ts DESC, id DESC LIMIT 1""", (job["id"],)).fetchone()
    if row:
        return row["ts"], row["actor"]
    return conn.execute("SELECT updated_at FROM jobs WHERE id=?", (job["id"],)).fetchone()[0], None


def view(conn, job):
    """The hold as the pages show it, or None when the job isn't on hold. reason is None when nobody gave one."""
    if job["status"] != "On Hold":
        return None
    row = _open_row(conn, job["id"])
    if row:
        return {k: row[k] for k in ("reason", "waiting_on", "note", "held_at", "held_by")}
    ts, who = _since(conn, job)
    return {"reason": None, "waiting_on": None, "note": None, "held_at": ts, "held_by": who}


def attach(conn, jobs):
    for j in jobs:
        j["hold"] = view(conn, j)
    return jobs


def summary(hold):
    return f"{hold['reason']}, waiting on {hold['waiting_on']}" if hold["reason"] else "no reason yet"


def resume_to(conn, job):
    """Pending for a job held before it started, unless a roll has started since. Otherwise In Progress."""
    row = _open_row(conn, job["id"])
    started = conn.execute("SELECT 1 FROM job_rolls WHERE job_id=? AND status<>'pending' LIMIT 1", (job["id"],)).fetchone()
    return "Pending" if row and row["from_status"] == "Pending" and not started else "In Progress"


# ---------------------------------------------------------------- changing
def clean(data):
    """The hold window's answers, checked. Raises HoldError when a required one is missing."""
    data = data if isinstance(data, dict) else {}
    text = lambda k, n: " ".join(data[k].split())[:n] if isinstance(data.get(k), str) else ""
    note = data["note"].strip()[:NOTE_MAX] if isinstance(data.get("note"), str) else ""
    reason, waiting_on = text("reason", 40), text("waiting_on", WAITING_MAX)
    if reason not in REASONS or not waiting_on:
        raise HoldError(NEEDED)
    return {"reason": reason, "waiting_on": waiting_on, "note": note or None}


def save(conn, job, hold, who, now):
    """Open a hold, or change the one a held job already has. job is the row before the change.
    Returns the words for the activity log, or None when nothing changed."""
    vals = (hold["reason"], hold["waiting_on"], hold["note"])
    if job["status"] == "On Hold":
        row = _open_row(conn, job["id"])
        if row:
            if (row["reason"], row["waiting_on"], row["note"]) == vals:
                return None
            conn.execute("UPDATE job_holds SET reason=?, waiting_on=?, note=? WHERE id=?", (*vals, row["id"]))
            return f"hold changed: {summary(hold)}"
        held_at, held_by, came_from, words = *_since(conn, job), None, f"hold reason added: {summary(hold)}"
    else:
        end(conn, job["id"], who, now)            # never leave an old open row behind
        held_at, held_by, came_from, words = f"{now:%Y-%m-%d %H:%M:%S}", who, job["status"], f"set to On Hold: {summary(hold)}"
    conn.execute("""INSERT INTO job_holds (job_id, reason, waiting_on, note, held_at, held_by, from_status)
                    VALUES (?,?,?,?,?,?,?)""", (job["id"], *vals, held_at, held_by, came_from))
    return words


def end(conn, job_id, who, now):
    """Close the open hold, if any. Returns the words for the activity log ('' when there was none)."""
    row = _open_row(conn, job_id)
    if not row:
        return ""
    conn.execute("UPDATE job_holds SET ended_at=?, ended_by=? WHERE id=?", (f"{now:%Y-%m-%d %H:%M:%S}", who, row["id"]))
    return f". Hold ended{_lasted(row['held_at'], now, CLOSED.load(conn))} ({summary(row)})"

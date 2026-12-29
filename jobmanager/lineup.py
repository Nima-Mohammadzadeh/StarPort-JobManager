"""
lineup.py — rolls lined up for each printer
===========================================
The Printer line-up screen: a column per printer with what is running and which rolls come next, in order.

    roll_lineup    one row per lined-up roll: its printer and its place in that printer's line

Only a plan. It never starts a roll and never touches serials. A roll counts as lined up while it is not started and its
job is open, so nothing has to be cleared when a roll starts, and one that is reset goes back to its place. The table is
made on first use (no migration step), like the Help tips.
"""
from jobmanager.attention import due_iso

OPEN = "j.archived_at IS NULL AND j.status IN ('Pending','In Progress','On Hold')"
MOVE_MAX = 5000                          # rolls in one move


class LineupError(ValueError):
    def __init__(self, message, status=400):
        super().__init__(message)
        self.status = status


def init_schema(conn):
    """Also used by the restore tool, so a backup made before this existed gets the table too."""
    conn.execute("""CREATE TABLE IF NOT EXISTS roll_lineup (
        job_id INTEGER NOT NULL REFERENCES jobs(id) ON DELETE CASCADE, roll_number INTEGER NOT NULL,
        printer TEXT NOT NULL, pos INTEGER NOT NULL, PRIMARY KEY (job_id, roll_number))""")


def _waiting(conn):
    """{printer in lower case: its rolls in order}. The printer's name is as it was saved."""
    out = {}
    for r in conn.execute(f"""SELECT l.job_id, l.roll_number, l.printer, l.pos, r.quantity
            FROM roll_lineup l JOIN job_rolls r ON r.job_id=l.job_id AND r.roll_number=l.roll_number JOIN jobs j ON j.id=l.job_id
            WHERE r.status='pending' AND {OPEN} ORDER BY l.pos, l.job_id, l.roll_number"""):
        out.setdefault(r["printer"].lower(), []).append(dict(r))
    return out


def for_job(conn, job_id) -> dict:
    """{roll number: printer} for the job's rolls that are lined up. Started rolls may still be in it."""
    init_schema(conn)
    return {r["roll_number"]: r["printer"] for r in conn.execute(
        "SELECT roll_number, printer FROM roll_lineup WHERE job_id=?", (job_id,))}


def next_up(conn) -> dict:
    """{printer in lower case: the first roll in its line}, with enough to name the job."""
    init_schema(conn)
    out = {}
    for name, line in _waiting(conn).items():
        job = conn.execute("SELECT job_ticket, job_number, customer FROM jobs WHERE id=?", (line[0]["job_id"],)).fetchone()
        out[name] = {"job_id": line[0]["job_id"], "roll_number": line[0]["roll_number"], **dict(job)}
    return out


def board(conn, printers) -> dict:
    """Everything the screen shows. printers: the names in Settings, in order. A printer that was taken out of
    Settings but still has rolls keeps its column (listed: false), so its rolls are not lost from sight."""
    init_schema(conn)
    lines, names, cols = _waiting(conn), {p.lower(): p for p in printers}, {}
    for low, name in names.items():
        cols[low] = {"name": name, "listed": True, "now": [], "next": []}
    column = lambda name: cols.setdefault(name.lower(), {"name": name, "listed": False, "now": [], "next": []})
    for r in conn.execute(f"""SELECT r.job_id, r.roll_number, r.quantity, r.status, r.printer, r.started_by, r.started_at
            FROM job_rolls r JOIN jobs j ON j.id=r.job_id
            WHERE r.status IN ('running','paused') AND r.printer IS NOT NULL AND r.printer<>'' AND j.archived_at IS NULL
            ORDER BY r.started_at"""):
        column(r["printer"])["now"].append(dict(r))
    placed = set()
    for line in lines.values():
        column(line[0]["printer"])["next"] = [{k: r[k] for k in ("job_id", "roll_number", "quantity")} for r in line]
        placed |= {(r["job_id"], r["roll_number"]) for r in line}
    free = {}
    for r in conn.execute(f"""SELECT r.job_id, r.roll_number, r.quantity FROM job_rolls r JOIN jobs j ON j.id=r.job_id
            WHERE r.status='pending' AND {OPEN} ORDER BY r.job_id, r.roll_number"""):
        if (r["job_id"], r["roll_number"]) not in placed:
            f = free.setdefault(r["job_id"], {"job_id": r["job_id"], "rolls": [], "labels": 0})
            f["rolls"].append(r["roll_number"])
            f["labels"] += r["quantity"]
    used = set(free) | {r["job_id"] for c in cols.values() for r in c["now"] + c["next"]}
    jobs = {j["id"]: dict(j) for j in conn.execute("""SELECT id, job_number, job_ticket, customer, title, status, due_date,
        label_size, inlay_type, upc, priority_rank, material, ribbon_color, ribbon, created_at
        FROM jobs WHERE archived_at IS NULL""") if j["id"] in used}

    def soonest(f):
        """The priority list first, then the earliest due date, then the oldest job."""
        j = jobs[f["job_id"]]
        rank = j["priority_rank"]
        return rank is None, rank or 0, due_iso(j["due_date"]) or "9999", j["created_at"], j["id"]
    return {"printers": list(cols.values()), "free": sorted(free.values(), key=soonest), "jobs": jobs}


def _rolls(raw):
    """The rolls asked for as [(job id, roll number)], each once, in the order given."""
    out = {}
    for r in raw if isinstance(raw, list) else []:
        pair = (r.get("job_id"), r.get("roll_number")) if isinstance(r, dict) else ()
        if len(pair) != 2 or any(type(n) is not int or not 0 < n < 2 ** 63 for n in pair):
            raise LineupError("Which rolls?")
        out[pair] = True
    if not out:
        raise LineupError("Which rolls?")
    if len(out) > MOVE_MAX:
        raise LineupError(f"Move at most {MOVE_MAX:,} rolls at a time.")
    return list(out)


def move(conn, rolls, printer, before, printers) -> dict:
    """Put rolls in a printer's line, ahead of the roll `before` (None: at the end), or take them out (printer "").
    Call with the write lock held; the caller commits. Returns {job id: rolls that changed printer}."""
    rolls = _rolls(rolls)
    ahead = _rolls([before])[0] if before is not None else None
    lines, was = _waiting(conn), {}
    for job_id, n in rolls:
        r = conn.execute("""SELECT r.status, j.status AS job_status, j.archived_at, j.job_ticket, j.job_number
            FROM job_rolls r JOIN jobs j ON j.id=r.job_id WHERE r.job_id=? AND r.roll_number=?""", (job_id, n)).fetchone()
        if not r:
            raise LineupError("Roll not found", 404)
        ticket = r["job_ticket"] or r["job_number"]
        if r["archived_at"] or r["job_status"] not in ("Pending", "In Progress", "On Hold"):
            raise LineupError(f"{ticket} is {'archived' if r['archived_at'] else r['job_status'].lower()}, so its rolls can't be lined up.", 409)
        if r["status"] != "pending":
            raise LineupError(f"{ticket} roll {n} has already started. Nothing was moved.", 409)
    for low, line in lines.items():
        was.update({(r["job_id"], r["roll_number"]): low for r in line})
    if not printer:
        conn.executemany("DELETE FROM roll_lineup WHERE job_id=? AND roll_number=?", rolls)
        moved = [p for p in rolls if p in was]
    else:
        low = printer.lower()
        line = lines.get(low, [])
        name = next((p for p in printers if p.lower() == low), line[0]["printer"] if line else None)
        if not name:
            raise LineupError(f"{printer} is not in the printer list. Add it in Settings, Printers.")
        moving = set(rolls)
        stay = [r for r in line if (r["job_id"], r["roll_number"]) not in moving]
        at = len(stay)
        if ahead:
            # Its saved place, not its place on screen: it may have started a moment ago, or be one of those moving.
            b = conn.execute("SELECT printer, pos FROM roll_lineup WHERE job_id=? AND roll_number=?", ahead).fetchone()
            if not b or b["printer"].lower() != low:
                raise LineupError("The line-up has just changed. Look again, then move it.", 409)
            at = sum((r["pos"], r["job_id"], r["roll_number"]) < (b["pos"], *ahead) for r in stay)
        order = [(r["job_id"], r["roll_number"]) for r in stay]
        order[at:at] = rolls
        conn.executemany("INSERT OR REPLACE INTO roll_lineup (job_id, roll_number, printer, pos) VALUES (?,?,?,?)",
                         [(*p, name, i) for i, p in enumerate(order, 1)])
        moved = [p for p in rolls if was.get(p) != low]
    out = {}
    for job_id, n in sorted(moved):
        out.setdefault(job_id, []).append(n)
    return out


def restore(cur, new, id_map):
    """For restore_backup.py: the line-up here now wins. With none here (a new PC), the backup's stays."""
    if not cur.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='roll_lineup'").fetchone():
        return
    rows = cur.execute("SELECT job_id, roll_number, printer, pos FROM roll_lineup").fetchall()
    if not rows:
        return
    new.execute("DELETE FROM roll_lineup")
    new.executemany("INSERT INTO roll_lineup (job_id, roll_number, printer, pos) VALUES (?,?,?,?)",
                    [(id_map[r["job_id"]], *tuple(r)[1:]) for r in rows if id_map.get(r["job_id"])])

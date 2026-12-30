"""
printer_loads.py — which data file each printer should have loaded
==================================================================
A job's labels sit in one or more data files (DB1, DB2, ADD1...). Rolls take the records in order, so a roll is either
inside one file or runs on into the next one partway. This works out each roll's file, remembers what every printer was
last given (one row in printer_loads per roll put on a printer, or file confirmed), and says when to ask.

To check before a roll starts, moves, resumes or completes, call need_start() or need_complete(). They return None, or
{kind, file, label, from, to, roll_number, printer, ...} for the person to confirm. The roll calls in app.py answer 409
with that as `load`; sending the call again with loaded=<file> confirms it. startRollApi() in index.html does this.
When a roll's start is also checked (roll_start.py), the file is one line in that list instead of a question of its own.

A file is named by a key, "<addition number>:<file number>": "0:1" is the original DB1, "2:1" the first file of ADD2.
Nothing here changes rolls, serials or data files. The table is made at every start, like custom_sheets, so it takes no
database version number.
"""
import re


def init_schema(conn):
    """Also used by the restore tool, so a backup made before this existed gets the table too."""
    conn.execute("""CREATE TABLE IF NOT EXISTS printer_loads (
        id INTEGER PRIMARY KEY AUTOINCREMENT, ts TEXT NOT NULL, printer TEXT, job_id INTEGER NOT NULL,
        roll_number INTEGER, file TEXT, loaded_by TEXT)""")
    conn.execute("CREATE INDEX IF NOT EXISTS ix_loads_job ON printer_loads(job_id)")
    conn.execute("CREATE INDEX IF NOT EXISTS ix_loads_printer ON printer_loads(printer COLLATE NOCASE)")


# ---------------------------------------------------------------- the plan
def plan(job, rolls, additions):
    """(files, parts): the job's data files by key, and for each roll the records it takes from each file.
    Same split as recMap() in index.html: the original rolls and each addition have their own files, and numbering
    starts again at 1 in each file of qty_db records. A job with no UPC and no data sheet has no files."""
    files, parts = {}, {}
    if not (job.get("upc") or job.get("data_sheet")):
        return files, parts
    seq_of = {a["id"]: a["seq"] for a in additions}
    groups = {}
    for r in sorted(rolls, key=lambda r: r["roll_number"]):
        groups.setdefault(seq_of.get(r.get("addition_id"), 0), []).append(r)
    for seq, group in groups.items():
        total = sum(r["quantity"] for r in group)
        size = job.get("qty_db") or 0
        split = 0 < size < total
        size = size if split else total
        name = f"ADD{seq}" if seq else "Original" if additions else ""
        before = 0
        for r in group:
            a, end, mine = before + 1, before + r["quantity"], []
            while a <= end:
                i = (a - 1) // size + 1
                b, key, start = min(end, i * size), f"{seq}:{i}", (i - 1) * size
                f = files.setdefault(key, {
                    "key": key, "label": " ".join(x for x in (name, f"DB{i}" if split or not name else "") if x),
                    "records": min(size, total - start), "done": 0})
                if r["status"] in ("complete", "verified"):
                    f["done"] += b - a + 1
                mine.append({"file": key, "label": f["label"], "from": a - start, "to": b - start, "at": a - before})
                a = b + 1
            parts[r["roll_number"]] = mine
            before = end
    return files, parts


def file_name(names, key, split):
    """The file in the Data folder for a key, by the _ADD and _DB parts the app puts in its names.
    "" when it isn't there; None when more than one fits, or the folder couldn't be listed."""
    seq, i = key.split(":")
    hits = []
    for n in names:
        add, db = re.search(r"_ADD(\d+)", n, re.I), re.search(r"_DB(\d+)", n, re.I)
        if (add.group(1) if add else "0") == seq and (db.group(1) if db else None) == (i if split else None):
            hits.append(n)
    return hits[0] if len(hits) == 1 else None if hits or not names else ""


# ---------------------------------------------------------------- what was loaded
def record(conn, ts, printer, job_id, roll_number, file, who):
    conn.execute("INSERT INTO printer_loads (ts, printer, job_id, roll_number, file, loaded_by) VALUES (?,?,?,?,?,?)",
                 (ts, printer or None, job_id, roll_number, file, who))


def on_printer(conn, printer):
    """What a printer was last given, for any job, or None."""
    row = conn.execute("""SELECT l.job_id, l.file, j.job_ticket, j.job_number FROM printer_loads l LEFT JOIN jobs j ON j.id=l.job_id
                          WHERE l.printer=? COLLATE NOCASE ORDER BY l.ts DESC, l.id DESC LIMIT 1""", (printer,)).fetchone()
    return dict(row) if row else None


def _reached(conn, job_id, roll_number, mine):
    """Index of the part a roll is on: the furthest file confirmed for it, else its first."""
    got = {r[0] for r in conn.execute("SELECT file FROM printer_loads WHERE job_id=? AND roll_number=?", (job_id, roll_number))}
    return max([i for i, p in enumerate(mine) if p["file"] in got], default=0)


def current(conn, job_id, roll_number, parts):
    """Key of the file a roll prints from now, or None when the job has no files."""
    mine = parts.get(roll_number)
    return mine[_reached(conn, job_id, roll_number, mine)]["file"] if mine else None


def forget_roll(conn, job_id, roll_number):
    """A roll reset to not started has confirmed nothing. The printer still holds what it was given."""
    conn.execute("UPDATE printer_loads SET roll_number=NULL WHERE job_id=? AND roll_number=?", (job_id, roll_number))


def forget_job(conn, job_id):
    """For a deleted job: its number could come back, but the printers did move on to it."""
    conn.execute("UPDATE printer_loads SET job_id=0, roll_number=NULL WHERE job_id=?", (job_id,))


# ---------------------------------------------------------------- when to ask
def _holds(conn, job_id, printer, key, files):
    """(True when the printer has this file, words for what it had last)."""
    last = on_printer(conn, printer)
    if not last:
        return False, ""
    if last["job_id"] == job_id:
        return last["file"] == key, files[last["file"]]["label"] if last["file"] in files else ""
    return False, f"ticket {last['job_ticket'] or last['job_number']}" if last["job_number"] else "another job"


def need_start(conn, job, rolls, additions, roll_number, printer):
    """The file to confirm before a roll runs on a printer. None when the job has one file or the printer has it."""
    files, parts = plan(job, rolls, additions)
    if len(files) < 2 or not printer or not parts.get(roll_number):
        return None
    mine = parts[roll_number]
    part = mine[_reached(conn, job["id"], roll_number, mine)]
    ok, had = _holds(conn, job["id"], printer, part["file"], files)
    return None if ok else {"kind": "start", "roll_number": roll_number, "printer": printer, "had": had, **part}


def need_complete(conn, job, rolls, additions, roll_number, printer):
    """The last file of a roll that runs over into another file, until somebody has said it was loaded."""
    mine = plan(job, rolls, additions)[1].get(roll_number) or []
    if _reached(conn, job["id"], roll_number, mine) >= len(mine) - 1:
        return None
    return {"kind": "switch", "roll_number": roll_number, "printer": printer, "had": mine[-2]["label"], **mine[-1]}


def need_words(need):
    on = f" on {need['printer']}" if need["printer"] else ""
    if need["kind"] == "switch":
        return f"Roll {need['roll_number']} ends in {need['label']}. Confirm that {need['label']} was loaded{on} before completing it."
    return f"Roll {need['roll_number']} prints from {need['label']}. Confirm that {need['label']} is loaded{on} first."


# ---------------------------------------------------------------- for Roll tracking
def view(conn, job, rolls, additions, names):
    """The Database box: one line per running roll, or one for the first roll when nothing runs.
    None when the job has only one file. names: the files in the job's Data folder."""
    files, parts = plan(job, rolls, additions)
    if len(files) < 2:
        return None
    split = {k.split(":")[0] for k in files if not k.endswith(":1")}
    for k, f in files.items():
        f["name"] = file_name(names, k, k.split(":")[0] in split)
    lines = []
    waiting = [r["roll_number"] for r in rolls if r["status"] == "pending" and parts.get(r["roll_number"])]
    for r in rolls:
        n = r["roll_number"]
        if r["status"] != "running" or not parts.get(n):
            continue
        at = _reached(conn, job["id"], n, parts[n])
        part, after = parts[n][at], parts[n][at + 1:]
        ok, had = _holds(conn, job["id"], r["printer"], part["file"], files) if r["printer"] else (True, "")
        line = {"roll_number": n, "printer": r["printer"], "file": part["file"], "confirm": None, "next": None}
        if not ok:
            lines.append({**line, "state": "check", "confirm": part["file"],
                          "text": f"Roll {n} prints records {part['from']:,}–{part['to']:,} of {part['label']}, but "
                                  + (f"{r['printer']} last had {had}." if had else f"nobody has said it is loaded on {r['printer']}.")})
        elif after:
            nx = after[0]
            lines.append({**line, "state": "switch", "confirm": nx["file"], "next": nx["file"],
                          "text": f"Roll {n} runs over into {nx['label']}. After label {nx['at'] - 1:,} of the roll, load {nx['label']} "
                                  f"and print records {nx['from']:,}–{nx['to']:,}."})
        else:
            lines.append({**line, **_coming(part, waiting, parts)})
    if not lines and waiting:
        n = waiting[0]; p = parts[n][0]
        lines.append({"roll_number": n, "printer": None, "file": p["file"], "confirm": None, "next": None, "state": "next",
                      "text": f"The next roll is {n}: records {p['from']:,}–{p['to']:,} of {p['label']}"
                              + "".join(f", then {x['from']:,}–{x['to']:,} of {x['label']}" for x in parts[n][1:]) + "."})
    return {"files": list(files.values()), "lines": lines}


def _coming(part, waiting, parts):
    """What to say about a roll whose file is loaded: when the next change comes."""
    for i, n in enumerate(waiting):
        change = next((p for p in parts[n] if p["file"] != part["file"]), None)
        if change:
            how = f"roll {n} runs over into {change['label']}" if change is not parts[n][0] else f"roll {n} needs {change['label']}"
            return {"state": "soon" if i == 0 else "ok", "next": change["file"],
                    "text": f"Next up, {how}." if i == 0 else f"Keep {part['label']} loaded until {how}."}
    return {"state": "ok", "text": "No more database changes on this job."}

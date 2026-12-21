"""
Reading and writing job records: job numbers, duplicate tickets, rolls, additions, notes, files.
"""
import os
from datetime import datetime

from generators import generate_qc_sheet, production_qty, roll_plan, roll_plan_plain, safe_folder_name
from checklist_generator import generate_checklist_html
from job_build import refuse
import db as DB
import db_guide as DBG
import ribbon as RIBBON
from services.common import clean_po, now_str


def next_job_number(cur):
    """Next JOB-####. Never goes below job_number_floor, which the importer sets
    so a fresh database keeps counting after the old app's numbers."""
    row = cur.execute("SELECT job_number FROM jobs ORDER BY id DESC LIMIT 1").fetchone()
    try:
        last = int(row["job_number"].split("-")[1])
    except Exception:
        last = 0
    floor = 0
    for key in ("job_number_floor", "job_number_last"):   # last = highest ever issued
        fl = cur.execute("SELECT value FROM app_settings WHERE key=?", (key,)).fetchone()
        if fl and str(fl["value"]).isdigit():
            floor = max(floor, int(fl["value"]))
    n = max(last, floor) + 1
    # Remember it, so deleting the newest job never frees its number for reuse.
    cur.execute("INSERT OR REPLACE INTO app_settings (key, value) VALUES ('job_number_last', ?)", (str(n),))
    return f"JOB-{n:04d}"


def job_folder_parts(customer, label_size, po, ticket, job_number):
    """<customer>\\<label size>\\<MM.DD.YY> - <job ticket>   (job number if there is no ticket).
    A folder that already holds another job gets " - JOB-####" added (see create_job)."""
    name   = safe_folder_name(f"{datetime.now():%m.%d.%y} - {ticket or job_number}")
    parts  = [safe_folder_name(customer)]
    if label_size:
        parts.append(safe_folder_name(label_size))
    parts.append(name)
    return parts


def same_ticket(conn, ticket, exclude_id=None):
    """Open, finished or archived jobs holding this ticket (cancelled jobs don't count)."""
    t = (ticket or "").strip().lower()
    if not t:
        return []
    sql = ("SELECT id, job_number, status, customer FROM jobs "
           "WHERE LOWER(TRIM(job_ticket))=? AND status!='Cancelled'")
    args = [t]
    if exclude_id:
        sql += " AND id!=?"; args.append(exclude_id)
    return [dict(r) for r in conn.execute(sql + " ORDER BY id", args)]


def find_duplicate(conn, ticket, customer, title, upc, quantity):
    """Returns an error payload if this job would duplicate an existing one, else None.
    With a ticket: the ticket must be new. Without one: the same entry (customer, item,
    UPC, quantity) can't be repeated within 2 minutes, which catches a double submit."""
    same = same_ticket(conn, ticket)
    if same:
        names = ", ".join(j["job_number"] for j in same)
        return {"error": f"Ticket {ticket} already has a job ({names}). Open that job instead of creating a second one. "
                         "To redo it, cancel that job first.",
                "duplicate_of": [j["job_number"] for j in same], "duplicate_ids": [j["id"] for j in same]}
    if not (ticket or "").strip():
        r = conn.execute("""SELECT id, job_number FROM jobs WHERE customer=? AND title=? AND COALESCE(upc,'')=?
            AND COALESCE(quantity,0)=? AND status!='Cancelled'
            AND created_at >= datetime('now','localtime','-2 minutes') ORDER BY id DESC LIMIT 1""",
            (customer, title, upc or "", quantity or 0)).fetchone()
        if r:
            return {"error": f"This looks like the job that was just created ({r['job_number']}): same customer, item, "
                             "UPC and quantity. Open it, or wait two minutes if you really need a second one.",
                    "duplicate_of": [r["job_number"]], "duplicate_ids": [r["id"]]}
    return None


def clean_material(value):
    """The material as listed, None for blank; anything else is refused so the ribbon is never guessed."""
    m = RIBBON.material_name(value)
    if m == "":
        raise refuse(f"Material must be one of {', '.join(RIBBON.MATERIALS)} (or blank)", 400)
    return m


def clean_ribbon_name(value):
    """A stocked colored ribbon in its listed spelling; any other name is kept as typed (60 characters)."""
    c = RIBBON.colored_ribbon(value)
    return c["name"] if c else (str(value or "").strip()[:60] or None)


def job_additions(conn, job_id) -> list:
    return [dict(r) for r in conn.execute("SELECT * FROM job_additions WHERE job_id=? ORDER BY seq", (job_id,))]


def job_total_qty(conn, job: dict) -> int:
    """Labels to encode for the job: the original order (with overage) plus every addition."""
    base = production_qty(job.get("quantity") or 0, job.get("overage_pct") or 0) if job.get("quantity") else 0
    extra = conn.execute("SELECT COALESCE(SUM(quantity),0) FROM job_additions WHERE job_id=?", (job["id"],)).fetchone()[0]
    return base + int(extra)


def job_serial_ranges(conn, job: dict) -> list:
    """Serial ranges the job holds: the original block, then one per addition (not necessarily adjacent)."""
    out = []
    if job.get("start_serial") and job.get("quantity"):
        n = production_qty(job["quantity"], job.get("overage_pct") or 0)
        out.append({"start": int(job["start_serial"]), "end": int(job["start_serial"]) + n - 1, "label": "Original"})
    for a in job_additions(conn, job["id"]):
        if a["serial_start"]:
            out.append({"start": a["serial_start"], "end": a["serial_end"], "label": f"Added #{a['seq']}"})
    return out


def discard_job(job_id, give_back=True):
    """Undo a job that failed: drop the reserved row. give_back also frees its job number for the next
    job, which is only safe when no serial or sheet number was recorded under it."""
    try:
        with DB.connect() as c:
            row = c.execute("SELECT job_number FROM jobs WHERE id=?", (job_id,)).fetchone()
            c.execute("DELETE FROM jobs WHERE id=?", (job_id,))
            # Give the number back if nothing was issued after it (no serials were taken under it).
            if row and give_back:
                n = int(row["job_number"].split("-")[1])
                c.execute("UPDATE app_settings SET value=? WHERE key='job_number_last' AND value=?", (str(n - 1), str(n)))
            c.commit()
    except Exception:
        pass


def insert_rolls(conn, job_id, rolls, addition_id=None):
    ts = now_str()
    for r in rolls:
        conn.execute("""INSERT OR IGNORE INTO job_rolls (job_id, roll_number, quantity,
            serial_start, serial_end, epc_start, epc_end, status, created_at, addition_id)
            VALUES (?,?,?,?,?,?,?,'pending',?,?)""",
            (job_id, r["roll_number"], r["quantity"], r["serial_start"], r["serial_end"],
             r["epc_start"], r["epc_end"], ts, addition_id))


def ensure_rolls(conn, job: dict) -> list:
    rows = [dict(r) for r in conn.execute(
        "SELECT * FROM job_rolls WHERE job_id=? ORDER BY roll_number", (job["id"],))]
    if rows:
        return rows
    total = production_qty(job.get("quantity") or 0, job.get("overage_pct") or 0)
    if job.get("upc"):
        plan = roll_plan(job["upc"], job.get("start_serial"), total, job.get("lpr") or 0)
    else:
        plan = roll_plan_plain(total, job.get("lpr") or 0)
    if not plan:
        return []
    insert_rolls(conn, job["id"], plan); conn.commit()
    return [dict(r) for r in conn.execute(
        "SELECT * FROM job_rolls WHERE job_id=? ORDER BY roll_number", (job["id"],))]


def db_guide(conn, job, rolls=None):
    """Which database each roll prints from and what the encoder has to load next (see db_guide.py)."""
    rolls = rolls if rolls is not None else ensure_rolls(conn, job)
    return DBG.build(job, rolls, job_additions(conn, job["id"]), DBG.data_files(job.get("folder_path")),
                     DBG.events(conn, job["id"]))


SEARCH_COLUMNS = ("job_number", "customer", "title", "job_ticket", "po_number", "upc", "part_number", "inlay_type")


def job_search(text):
    """The Jobs and Archive search box: every word must appear in one of SEARCH_COLUMNS of jobs j.
    Returns (where clauses, params) to AND together."""
    one = "(" + " OR ".join(f"j.{c} LIKE ?" for c in SEARCH_COLUMNS) + ")"
    where, params = [], []
    for word in (text or "").split():
        where.append(one); params += [f"%{word}%"] * len(SEARCH_COLUMNS)
    return where, params


ROLL_SUMMARY = """(SELECT COUNT(*) FROM job_rolls r WHERE r.job_id=j.id) AS roll_total,
                  (SELECT COUNT(*) FROM job_rolls r WHERE r.job_id=j.id
                     AND r.status IN ('complete','verified')) AS roll_done,
                  (SELECT COUNT(*) FROM job_rolls r WHERE r.job_id=j.id AND r.status='running') AS roll_running,
                  (SELECT COUNT(*) FROM job_rolls r WHERE r.job_id=j.id AND r.status='paused') AS roll_paused"""


def load_job(conn, job_id):
    row = conn.execute("SELECT * FROM jobs WHERE id=?", (job_id,)).fetchone()
    return dict(row) if row else None


def list_job_files(folder):
    out = []
    if not folder or not os.path.isdir(folder):
        return out
    for sub in ("", "Data", "Print", "Proof"):
        d = os.path.join(folder, sub)
        try:
            for e in sorted(os.scandir(d), key=lambda e: e.name.lower()):
                if e.is_file() and not e.name.startswith(("~$", ".")):
                    out.append({"path": f"{sub}/{e.name}" if sub else e.name,
                                "folder": sub or "Job folder", "name": e.name,
                                "size_kb": round(e.stat().st_size / 1024, 1)})
        except OSError:
            pass
        if len(out) > 200:
            break
    return out


def list_notes(conn, job_id):
    return [dict(r) for r in conn.execute(
        "SELECT * FROM job_notes WHERE job_id=? ORDER BY important DESC, id DESC", (job_id,))]


def regenerate_sheets(job_id) -> list:
    """Rewrite the checklist and QC sheet from the job as it is now, additions included.
    Returns a list of error messages (empty when both were written)."""
    with DB.connect() as conn:
        job = load_job(conn, job_id)
        rolls = ensure_rolls(conn, job)
        job["po_clean"] = clean_po(job["po_number"])
        job["additions"] = job_additions(conn, job_id)
        job["roll_count"] = len(rolls)
    out = [generate_checklist_html(job["folder_path"], job)]
    if rolls:
        out.append(generate_qc_sheet(job["folder_path"], job, rolls))
    return [r["error"] for r in out if not r.get("success")]


def job_total_qty_safe(job_id):
    with DB.connect() as conn:
        job = load_job(conn, job_id)
        return job_total_qty(conn, job) if job and job["quantity"] else None


def bump_priority(conn):
    conn.execute("INSERT OR REPLACE INTO app_settings (key, value) VALUES ('priority_version', ?)", (now_str(),))


def renumber_priority(conn):
    ids = [r[0] for r in conn.execute(
        "SELECT id FROM jobs WHERE priority_rank IS NOT NULL AND archived_at IS NULL ORDER BY priority_rank, id")]
    conn.execute("UPDATE jobs SET priority_rank=NULL WHERE archived_at IS NOT NULL")
    for i, jid in enumerate(ids, start=1):
        conn.execute("UPDATE jobs SET priority_rank=? WHERE id=?", (i, jid))

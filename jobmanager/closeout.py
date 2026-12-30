"""closeout.py: the closeout report for Customer Service, written from the job's record (WI-ENC-708).
The app never sends it. A person reads it, fixes it and copies it into an email, and every copy they take is kept in
job_closeouts with the text the app had written at that moment, so a later change to the job can be noticed.
It says only what the record holds. Replaced labels aren't recorded anywhere, so FILL stands there until someone types them."""
from datetime import datetime

SENT_TO = "Stacie"
FILL = "(type them here, or None)"
DONE = ("complete", "verified")
MAX = 20_000


class CloseoutError(ValueError):
    pass


def init_schema(conn):
    """Made at every start, and by the restore tool, so it needs no database version."""
    conn.execute("""CREATE TABLE IF NOT EXISTS job_closeouts (
        id INTEGER PRIMARY KEY AUTOINCREMENT, job_id INTEGER NOT NULL REFERENCES jobs(id) ON DELETE CASCADE,
        body TEXT NOT NULL, draft TEXT NOT NULL, saved_by TEXT, saved_at TEXT NOT NULL)""")
    conn.execute("CREATE INDEX IF NOT EXISTS ix_closeouts_job ON job_closeouts(job_id)")


def _day(ts, short=False):
    try:
        return f"{datetime.fromisoformat(str(ts)[:19]):{'%m/%d' if short else '%m/%d/%Y'}}"
    except ValueError:
        return ""


def _labels(n):
    return f"{n:,} label{'' if n == 1 else 's'}"


def _rolls(first, last):
    return f"roll {first}" if first == last else f"rolls {first} to {last}"


def _added(a):
    # Serials are written without commas: this is the number people search for and paste.
    parts = [_labels(a["quantity"]), f"{a['serial_start']} to {a['serial_end']}" if a["serial_start"] else "",
             _rolls(a["first_roll"], a["last_roll"]) if a["first_roll"] else ""]
    return f"- {_day(a['created_at'])}: {', '.join(p for p in parts if p)}" + (f". {a['reason']}" if a["reason"] else "")


def _note(n):
    who = " ".join(p for p in (_day(n["created_at"], short=True), n["author"]) if p)
    return f"- {who}{', roll ' + str(n['roll_number']) if n['roll_number'] else ''}: " + "\n  ".join(n["body"].strip().splitlines())


def draft(job, rolls, ranges, additions, notes, total) -> str:
    """The report as the job's record has it now. ranges: app.job_serial_ranges, whose first one is the original."""
    done, left = [r for r in rolls if r["status"] in DONE], [r["roll_number"] for r in rolls if r["status"] not in DONE]
    ticket = job.get("job_ticket") or job["job_number"]
    original = next((r for r in ranges if r["label"] == "Original"), None)
    out = [f"Closeout report, ticket {ticket}", "",
           f"Customer: {job['customer']}",
           f"Customer PO: {job.get('po_number') or 'none on the job'}",
           f"Job ticket: {ticket}",
           f"Item: {job['title']}"]
    if job.get("upc"):
        out.append(f"{'GTIN' if len(str(job['upc'])) == 14 else 'UPC'}: {job['upc']}")
    if job.get("completed_at"):
        out.append(f"Completed: {_day(job['completed_at'])}")
    out.append("")
    if job.get("quantity"):
        out.append(f"Ordered: {_labels(job['quantity'])}")
    if rolls:
        out.append(f"Encoded: {_labels(sum(r['quantity'] for r in done))} on {len(done)} roll{'' if len(done) == 1 else 's'}")
    elif total:
        out.append(f"To encode: {_labels(total)}")
    if left:
        out.append(f"Rolls not marked complete: {', '.join(map(str, left))}")
    out += [f"Start number: {original['start']}", f"Stop number: {original['end']}"] if original else [
        "Start and stop numbers: none recorded for this job"]
    out += ["", *(["Added labels:", *map(_added, additions)] if additions else ["Added labels: None"]),
            "", f"Replacement labels: {FILL}"]
    if notes:
        out += ["", "Notes:", *(_note(n) for n in sorted(notes, key=lambda n: n["id"]))]
    return "\n".join(out)


def copies(conn, job_id) -> list:
    """Every copy taken, newest first."""
    return [dict(r) for r in conn.execute("SELECT * FROM job_closeouts WHERE job_id=? ORDER BY id DESC", (job_id,))]


def state(job, text, kept):
    """What the job's pane says about it. None when the job isn't complete and never had one."""
    if job["status"] != "Complete" and not kept:
        return None
    last = kept[0] if kept else None
    return {"complete": job["status"] == "Complete", "sent_to": SENT_TO, "saved_at": last and last["saved_at"],
            "saved_by": last and last["saved_by"], "changed": bool(last) and last["draft"] != text}


def keep(conn, job_id, body, seen, who, ts) -> bool:
    """Keep the copy a person just took. seen: the text the app had written for them. False when it is the same as the last one."""
    if not body.strip():
        raise CloseoutError("The report is empty.")
    if FILL in body:
        raise CloseoutError("Type the replacement labels, or None.")
    if len(body) > MAX or len(seen) > 2 * MAX:
        raise CloseoutError(f"The report is too long. Keep it under {MAX:,} characters.")
    last = conn.execute("SELECT body, draft FROM job_closeouts WHERE job_id=? ORDER BY id DESC LIMIT 1", (job_id,)).fetchone()
    if last and (last["body"], last["draft"]) == (body, seen):
        return False
    conn.execute("INSERT INTO job_closeouts (job_id, body, draft, saved_by, saved_at) VALUES (?,?,?,?,?)", (job_id, body, seen, who, ts))
    return True

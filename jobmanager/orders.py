"""
orders.py: Where is my order? for other teams
=============================================
The /orders page: type a PO, ticket or customer and see where each job is. Reads only; nothing here changes a job.

Everything sent is built field by field in _public(). Notes, a hold's own note, who it is waiting on, people's names,
folders, serials and EPCs are written for the encoding team, so they are never sent. Of a hold, only the reason (one of
holds.REASONS) and its date are. A new job column stays out until someone adds it here on purpose.
"""
import re

from jobmanager import customer_names as NAMES
from jobmanager import holds as HOLDS
from jobmanager import job_proof as JPROOF
from jobmanager.attention import due_iso
from jobmanager.proofs import proof_library as PLIB

LIMIT = 50
MIN_CHARS = 2
COLUMNS = ("po_number", "job_ticket", "job_number", "customer")
# "PO # 88120" and "Ticket 40133" are the number with a word in front, the way people type and paste them.
_PREFIX = re.compile(r"^(?:p\.?\s?o(?![a-z])\.?|(?:job\s+)?ticket(?![a-z]))\s*(?:(?:no|num|number)(?![a-z])\.?)?[\s#:.\-]*|^#\s*", re.I)
_OPEN = ("Pending", "In Progress", "On Hold")
WAITING, APPROVING, CHECKING = "Waiting for a proof", "Waiting for proof approval", "Its proof is being checked"


def _flat(text):
    return " ".join(str(text or "").split()).lower()


def number(text):
    """A PO or ticket number as it is compared: capitals, spacing and a "PO #" in front don't matter."""
    return _PREFIX.sub("", _flat(text))


def _matches(row, asks):
    """Every word typed is in the PO, ticket, job number or customer."""
    text = [_flat(row[c]) for c in COLUMNS] + [_flat(n) for n in NAMES.spellings(row["customer"])]     # joined names find each other's jobs
    return any(all(any(w in t for t in text) for w in words) for words in asks)


def _find(conn, q):
    """Ids of the jobs that match: the exact PO, ticket or job number first, then open jobs by due date, then the newest finished."""
    typed, bare = _flat(q), number(q)
    asks = [t.split() for t in dict.fromkeys((typed, bare)) if len(t) >= MIN_CHARS]
    rows = [r for r in conn.execute(f"SELECT id, status, due_date, archived_at, {', '.join(COLUMNS)} FROM jobs ORDER BY id DESC") if _matches(r, asks)]
    exact = lambda r: bare and bare in (number(r["po_number"]), number(r["job_ticket"]), _flat(r["job_number"]))

    def place(r):
        is_open = r["status"] in _OPEN and not r["archived_at"]
        return (not exact(r), not is_open, (due_iso(r["due_date"]) or "9999") if is_open else "")
    return [r["id"] for r in sorted(rows, key=place)]          # sorted() keeps the newest first among equals


def _proof(conn, job, proofs):
    """(is the job waiting for its proof, words, approval date) for an open job. Words are None when there is nothing sure to say."""
    status, has = job["proof_status"], JPROOF.view(conn, job)
    if has and has["stale"]:
        return True, APPROVING if has["state"] == "unapproved" else CHECKING, None
    tick = conn.execute("SELECT answer FROM job_ready WHERE job_id=? AND line='proof' AND done_by IS NOT NULL", (job["id"],)).fetchone()
    if tick and tick["answer"] == "No proof needed":
        return False, None, None
    if tick or status in ("found", "revising"):
        r = conn.execute("SELECT approved_on FROM proof_versions WHERE pf_number=? AND state='approved'", (job["proof_pf"],)).fetchone()
        return False, "Proof approved", due_iso(r["approved_on"]) if r else None
    if status == "added":
        return True, CHECKING, None
    if status not in ("missing", "unapproved"):
        return False, None, None
    mine = PLIB.for_job(proofs(), job["upc"], job["customer"], job["proof_id"])
    approved = next((p["approved"] for p in mine if p["approved"]), None)
    if approved:
        return False, "Proof approved", due_iso(approved["date"])
    return True, APPROVING if any(p["waiting"] for p in mine) else WAITING, None


def _count(n, word):
    return f"{n:,} {word}{'' if n == 1 else 's'}"


def _where(job, hold, waiting, proof):
    """(kind, words): the one line that says where the job is. kind picks the color."""
    done, total = job["roll_done"], job["roll_total"]
    rolls = f"{done:,} of {_count(total, 'roll')} done"
    if job["status"] == "Cancelled":
        return "cancelled", "Cancelled"
    if job["status"] == "Complete":
        return "done", "Finished"
    if job["archived_at"]:                                      # put away before it was finished
        return "cancelled", "Not being worked on"
    if hold:
        return "hold", "On hold"
    if job["roll_running"]:
        return "running", f"Printing now, {rolls}"
    if total and done == total:
        return "running", f"All {_count(total, 'roll')} done, not closed yet" if total > 1 else "Its roll is done, not closed yet"
    if done or job["roll_paused"]:
        return "running", f"Started, {rolls}"
    if waiting:
        return "waiting", proof
    if job["status"] == "In Progress":
        return "running", "Started, no rolls done yet" if total else "Started"
    return "waiting", "Not started yet"


def _public(job, hold, waiting, proof, proof_date, clean_po, today):
    kind, where = _where(job, hold, waiting, proof)
    is_open = kind in ("hold", "running", "waiting")
    due = due_iso(job["due_date"])
    rolls = is_open and job["roll_total"] and (job["roll_done"] or job["roll_running"] or job["roll_paused"])
    return {
        "po": clean_po(job["po_number"]), "ticket": job["job_ticket"] or job["job_number"], "customer": NAMES.current(job["customer"]),
        "item": job["title"], "upc": job["upc"], "label_size": job["label_size"], "quantity": job["quantity"],
        "due": due, "late": bool(is_open and due and due < today), "kind": kind, "where": where,
        "hold": {"reason": hold["reason"] if hold["reason"] in HOLDS.REASONS else None, "since": (hold["held_at"] or "")[:10] or None} if hold and is_open else None,
        "proof": proof if is_open and proof != where else None, "proof_date": proof_date if is_open else None,
        "rolls_done": job["roll_done"] if rolls else None, "rolls": job["roll_total"] if rolls else None,
        "finished": (job["completed_at"] or "")[:10] or None if kind == "done" else None,
    }


def search(conn, q, clean_po, now):
    """{"orders": up to LIMIT of them, "total": how many match}. clean_po: app.clean_po, which drops "n/a" and the like."""
    if max(len(_flat(q)), len(number(q))) < MIN_CHARS:
        return {"orders": [], "total": 0}
    ids, library, out = _find(conn, q), [], []

    def proofs():                                               # read once, and only when a job needs it
        if not library:
            library.append(PLIB.by_upc(conn))
        return library[0]
    for job_id in ids[:LIMIT]:
        job = dict(conn.execute("""SELECT j.*, COUNT(r.id) AS roll_total,
                COALESCE(SUM(r.status IN ('complete','verified')), 0) AS roll_done,
                COALESCE(SUM(r.status='running'), 0) AS roll_running, COALESCE(SUM(r.status='paused'), 0) AS roll_paused
                FROM jobs j LEFT JOIN job_rolls r ON r.job_id=j.id WHERE j.id=? GROUP BY j.id""", (job_id,)).fetchone())
        working = job["status"] in _OPEN and not job["archived_at"]
        proof = _proof(conn, job, proofs) if working else (False, None, None)
        out.append(_public(job, HOLDS.view(conn, job), *proof, clean_po, f"{now:%Y-%m-%d}"))
    return {"orders": out, "total": len(ids)}

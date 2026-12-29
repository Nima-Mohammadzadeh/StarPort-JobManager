"""
po_jobs.py: every job on one customer PO
========================================
Reads only. Two customers can use the same PO number, so a job belongs to the PO when both the number and the customer
match. Finished and archived jobs count. Cancelled jobs are listed, but are in none of the totals.
"""
import json
import re

from jobmanager import customer_names as NAMES
from jobmanager import holds as HOLDS
from jobmanager.attention import due_iso
from jobmanager.proofs import proof_library as PLIB

_PREFIX = re.compile(r"^(?:p\.?\s?o(?![a-z])\.?\s*(?:(?:no|num|number)(?![a-z])\.?)?[\s#:.\-]*|#\s*)", re.I)
ORDER = {"On Hold": 0, "In Progress": 1, "Pending": 1, "Complete": 2, "Cancelled": 3}


def po_number(po):
    """As typed, without a "PO #" in front, so a heading doesn't say "PO PO 88213"."""
    return _PREFIX.sub("", " ".join(str(po or "").split()))


def po_key(po):
    """A PO number as it is compared: capitals, spacing and a "PO #" in front don't matter. Dashes and zeros do."""
    return po_number(po).lower()


def same_customer(a, b):
    """Both named and the same, names a person joined included. customers_fit() also accepts a blank, which would join two
    customers' POs here."""
    a, b = NAMES.current(a), NAMES.current(b)
    ka, kb = PLIB.customer_key(a), PLIB.customer_key(b)
    return ka == kb if ka and kb else str(a or "").strip().casefold() == str(b or "").strip().casefold()


def _labels(job, total_qty):
    """(labels done, labels in all). A finished job whose rolls were never used here (made before roll tracking) is all done."""
    total = job["qty"] or total_qty(job)
    return (total if job["status"] == "Complete" and not job["touched"] else job["qty_done"]), total


def view(conn, job, clean, total_qty):
    """The jobs on this job's PO and their totals, or None when it has no PO or is the only job on it.
    clean: app.clean_po, which drops "n/a" and the like. total_qty(job): labels to encode, for a job with no rolls yet."""
    def key(po):
        k = po_key(clean(po))
        return k if clean(k) else ""
    mine = key(job["po_number"])
    if not mine:
        return None
    ids = [r["id"] for r in conn.execute("SELECT id, customer, po_number FROM jobs WHERE po_number IS NOT NULL AND po_number != ''")
           if key(r["po_number"]) == mine and same_customer(r["customer"], job["customer"])]
    if len(ids) < 2:
        return None
    out = []
    for r in conn.execute("""SELECT j.*, COALESCE(SUM(r.quantity), 0) AS qty,
            COALESCE(SUM(r.status != 'pending'), 0) AS touched,
            COALESCE(SUM(CASE WHEN r.status IN ('complete','verified') THEN r.quantity END), 0) AS qty_done
            FROM jobs j LEFT JOIN job_rolls r ON r.job_id = j.id
            WHERE j.id IN (SELECT value FROM json_each(?)) GROUP BY j.id""", (json.dumps(ids),)).fetchall():
        j = dict(r)
        done, total = _labels(j, total_qty)
        hold = HOLDS.view(conn, j)
        out.append({**{k: j[k] for k in ("id", "job_number", "job_ticket", "title", "label_size", "status", "due_date")},
                    "archived": bool(j["archived_at"]), "hold": hold and {k: hold[k] for k in ("reason", "waiting_on")},
                    "labels_done": done, "labels": total})
    out.sort(key=lambda j: (ORDER.get(j["status"], 1), due_iso(j["due_date"]) or "9", j["id"]))
    count = [j for j in out if j["status"] != "Cancelled"]
    left = [j for j in count if j["status"] != "Complete"]
    dated = [j for j in left if due_iso(j["due_date"])]
    return {"po": po_number(job["po_number"]), "jobs": out, "total": len(count), "done": len(count) - len(left),
            "cancelled": len(out) - len(count), "on_hold": sum(j["status"] == "On Hold" for j in left),
            "labels_done": sum(j["labels_done"] for j in count), "labels": sum(j["labels"] for j in count),
            "last_due": max(dated, key=lambda j: due_iso(j["due_date"]))["due_date"] if dated else None,
            "no_due": len(left) - len(dated)}

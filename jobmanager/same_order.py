"""You may already have this order: the same customer, PO and item under another ticket.

New job and Batch add ask about it before any serials are taken. It is never refused: repeat orders and split deliveries are
normal. A blank PO is never matched, and neither is a cancelled job."""
import re

from jobmanager import customer_names as NAMES
from jobmanager.proofs.proof_library import upc_key

SHOWN = ("id", "job_number", "job_ticket", "title", "po_number", "quantity", "status", "created_at", "created_by")


def text_key(value):
    return " ".join(str(value or "").split()).casefold()


def po_key(value, junk=()):
    """A PO without its spaces, dashes and a leading "PO", so "PO 88213" is "88213". "" when it says there is no PO."""
    s = re.sub(r"^\s*p\.?\s*o\.?[\s#:.-]*(?=\d)", "", str(value or "").lower())
    k = re.sub(r"[\W_]+", "", s)
    return "" if k in {"", "po", *(re.sub(r"[\W_]+", "", j) for j in junk)} else k


def same_item(a, b):
    """By UPC when either has one. Else by name; the item code is only the label stock, so it can tell two apart but never
    makes two the same."""
    if a["upc"] or b["upc"]:
        return bool(upc_key(a["upc"])) and upc_key(a["upc"]) == upc_key(b["upc"])
    x, y = text_key(a["part_number"]), text_key(b["part_number"])
    return text_key(a["title"]) == text_key(b["title"]) and (not x or not y or x == y)


def find(conn, new, junk=()):
    """Jobs, archived ones too, that look like the same order as new ({customer, po_number, upc, title, part_number}), newest first."""
    po = po_key(new["po_number"], junk)
    if not po:
        return []
    # The UPC narrows it down in SQL, because this runs while the job number is being reserved.
    rows = conn.execute("SELECT * FROM jobs WHERE TRIM(COALESCE(po_number,''))!='' AND status!='Cancelled' AND "
                        + ("upc LIKE ?" if new["upc"] else "COALESCE(upc,'')=?") + " ORDER BY id DESC",
                        ("%" + upc_key(new["upc"]) if new["upc"] else "",))
    who = text_key(NAMES.current(new["customer"]))         # an older job may have a name that was joined to this one
    return [{k: r[k] for k in SHOWN} for r in rows
            if po_key(r["po_number"], junk) == po and text_key(NAMES.current(r["customer"])) == who and same_item(new, r)]


def confirmed_ids(value):
    """The jobs someone has said this one is not the same as. Anything unreadable confirms nothing."""
    return {i for i in value if type(i) is int} if isinstance(value, list) else set()


def question(jobs):
    names = ", ".join(j["job_ticket"] or j["job_number"] for j in jobs[:3]) + (f" and {len(jobs) - 3} more" if len(jobs) > 3 else "")
    return {"error": f"This may already be ordered. The same customer, PO and item are on {names}.",
            "same_order": jobs}

"""
proof_renewals.py: is an approved proof still in date?
======================================================
A proof is good for two years from the date of its artwork, or from the customer's approval if that is earlier.
A recent file is not proof of approval, so a proof with no approval date on record says so.
"""
from datetime import date, datetime

YEARS = 2
SOON_DAYS = 90
LABEL = {"required": "Renewal required", "soon": "Renew soon", "undocumented": "Approval not documented",
         "check": "Dates need checking", "current": "Current"}
ADVICE = {
    "required": "Don't encode from this proof yet. Its artwork or approval is over two years old: ask your lead for a renewed one.",
    "soon": "This proof can still be used. Tell your lead it needs renewing soon.",
    "undocumented": "No customer approval date is on record for this proof. Ask your lead to confirm the approval before encoding.",
    "check": "The dates on this proof don't add up. Ask your lead to check them before encoding.",
    "current": "",
}


def parse(text):
    """A YYYY-MM-DD date (a time after it is ignored), or None."""
    try:
        return datetime.strptime(str(text or "").strip()[:10], "%Y-%m-%d").date()
    except ValueError:
        return None


def anniversary(d, years=YEARS):
    try:
        return d.replace(year=d.year + years)
    except ValueError:                       # 29 February
        return d.replace(year=d.year + years, day=28)


def assess(v, today):
    """The renewal state of an approved version: {"status", "label", "due", "days", "advice"}. None if it isn't approved."""
    if not v or v["state"] != "approved":
        return None
    today = today.date() if isinstance(today, datetime) else today
    registry = v["source"] == "registry"
    made = parse(v["proof_date"]) or (None if registry else parse(v["created_at"]))
    approved = parse(v["approved_on"])
    due = None
    # Only the registry's date is the artwork's own: a PDF added here is dated the day it was added, which can be
    # after the customer approved it.
    if not made or made > today or (approved and (approved > today or (registry and approved < made))) \
            or (v["approved_on"] and not approved):
        status = "check"
    else:
        due = min(anniversary(d) for d in (made, approved) if d)
        days = (due - today).days
        status = "required" if days <= 0 else "undocumented" if not approved else "soon" if days <= SOON_DAYS else "current"
    return {"status": status, "label": LABEL[status], "due": due.isoformat() if due else None,
            "days": (due - today).days if due else None, "advice": ADVICE[status]}


def by_proof(conn, today, proof_ids=None):
    """{proof id: its approved version's renewal state}, for every proof or the ones listed."""
    where, args = "", []
    if proof_ids is not None:
        where, args = f" AND proof_id IN ({','.join('?' * len(proof_ids))})", list(proof_ids)
    rows = conn.execute(f"SELECT proof_id, state, source, proof_date, created_at, approved_on FROM proof_versions "
                        f"WHERE state='approved'{where} ORDER BY n", args)
    return {v["proof_id"]: assess(v, today) for v in rows}      # the newest approved version is read last

"""
changes.py: what others did while someone was away from a PC
============================================================
The Jobs screen remembers, on each PC, the newest activity line there when someone last used it. Back after a while, it
asks for the lines written since: new jobs, holds, moved due dates and finished jobs. Nothing is stored here.

A job is only listed for what is still true now, so a hold that has ended or a job that was reopened is left out.
"""
import re

from jobmanager import holds as HOLDS

SPANS_MAX = 50


def spans(text):
    """[(after, up to), ...] activity ids from "12-40,60-77". Raises ValueError when it reads as anything else."""
    parts = str(text or "").split(",")
    if len(parts) > SPANS_MAX or not all(re.fullmatch(r"[0-9]{1,15}-[0-9]{1,15}", p) for p in parts):
        raise ValueError("Say which activity to look at, like 12-40")
    return [tuple(int(n) for n in p.split("-")) for p in parts]


def _what(row):
    """new, hold, due or done, or None for a line that isn't listed or is no longer true."""
    kind, words, status = row["kind"], row["message"] or "", row["status"]
    if kind == "status":
        if status == "On Hold" and "set to On Hold" in words:
            return "hold"
        return "done" if status == "Complete" and "set to Complete" in words else None
    if status in ("Complete", "Cancelled"):
        return None
    if kind == "created":
        return "new"
    fields = words.rpartition(": changed ")[2].split(";")[0].split(", ")
    return "due" if "due date" in fields else None


def lines(conn, between, skip):
    """The list for the Jobs screen. skip(row) is True for a line made by the person who is asking."""
    where = " OR ".join(["(a.id > ? AND a.id <= ?)"] * len(between))
    rows = [dict(r) for r in conn.execute(f"""
        SELECT a.id AS activity_id, a.kind, a.actor, a.message, j.id, j.job_ticket, j.job_number, j.customer, j.status, j.due_date
        FROM activity a JOIN jobs j ON j.id = a.job_id
        WHERE a.kind IN ('created', 'status', 'edited') AND ({where}) ORDER BY a.id""", [n for pair in between for n in pair])]
    found = {"new": {}, "hold": {}, "due": {}, "done": {}}            # by job: the latest line of each sort wins
    for r in rows:
        what = _what(r)
        if what and not skip(r):
            found[what][r["id"]] = r
    out, by_customer = [], {}
    for r in found["new"].values():
        by_customer.setdefault(r["customer"], []).append(r)
    for customer, jobs in by_customer.items():
        names = {j["actor"] for j in jobs}
        out.append(_line("new", customer, jobs, names.pop() if len(names) == 1 else None))
    for r in found["hold"].values():
        out.append(_line("hold", r["customer"], [r], r["actor"], hold=HOLDS.summary(HOLDS.view(conn, r))))
    for r in found["due"].values():
        if r["id"] not in found["new"]:                               # a new job is news enough
            out.append(_line("due", r["customer"], [r], r["actor"], due=r["due_date"]))
    for r in found["done"].values():
        out.append(_line("done", r["customer"], [r], r["actor"]))
    return out


def _line(kind, customer, jobs, who, **more):
    return {"kind": kind, "customer": customer, "who": who,
            "jobs": [{"id": j["id"], "ticket": j["job_ticket"] or j["job_number"]} for j in jobs], **more}

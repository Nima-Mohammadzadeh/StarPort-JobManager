"""
job_changes.py — what each changed detail of a job was before
=============================================================
The activity line of a change keeps the old and new value of each field in its `changes` column, as a JSON list
of {field, label, old, new}. Lines from before this existed, and lines that changed no field, have none.
A detail can be put back while its value is still the one that line set. Labels to encode and labels per roll go
with the serials and data files, so they are shown but never put back.
"""
import json

LABELS = {"title": "Item", "job_ticket": "Ticket", "customer": "Customer", "due_date": "Due date", "notes": "Notes",
          "inlay_type": "Inlay", "part_number": "Item code", "po_number": "PO", "label_size": "Label size",
          "ribbon": "Ribbon", "material": "Material", "ribbon_color": "Colored ribbon"}
SHOWN_ONLY = {"total": "Labels to encode", "lpr": "Labels per roll"}
REQUIRED = ("title", "customer")          # never empty, so an empty old value can't be put back


def init_schema(conn):
    """Run at every start and by the restore tool. It has no database version of its own: older copies of the app ignore the column."""
    if "changes" not in [r[1] for r in conn.execute("PRAGMA table_info(activity)")]:
        conn.execute("ALTER TABLE activity ADD COLUMN changes TEXT")


def between(before, after) -> list:
    """What differs, for the fields in `after`. Empty text counts as no value."""
    names = {**LABELS, **SHOWN_ONLY}
    out = []
    for f, new in after.items():
        old, new = before.get(f) or None, new or None
        if f in names and old != new:
            out.append({"field": f, "label": names[f], "old": old, "new": new})
    return out


def read(text) -> list:
    try:
        found = json.loads(text) if text else []
    except ValueError:
        return []
    return found if isinstance(found, list) else []


def _latest(conn, job_id) -> dict:
    """{field: id of the activity line that changed it last}"""
    out = {}
    for aid, text in conn.execute("SELECT id, changes FROM activity WHERE job_id=? AND changes IS NOT NULL ORDER BY id", (job_id,)):
        for c in read(text):
            out[c["field"]] = aid
    return out


def _open(job, latest, activity_id, c) -> bool:
    f = c["field"]
    return (f in LABELS and latest.get(f) == activity_id and (job.get(f) or None) == c["new"]
            and not (f in REQUIRED and not c["old"]))


def mark(conn, job, rows):
    """Say on each change in these lines of one job whether it can be put back."""
    latest = _latest(conn, job["id"])
    for r in rows:
        for c in r["changes"]:
            c["put_back"] = _open(job, latest, r["id"], c)


def find(conn, job_id, activity_id, field):
    row = conn.execute("SELECT changes FROM activity WHERE id=? AND job_id=?", (activity_id, job_id)).fetchone()
    return next((c for c in read(row[0]) if c["field"] == field), None) if row else None


def can_put_back(conn, job, activity_id, change) -> bool:
    return _open(job, _latest(conn, job["id"]), activity_id, change)

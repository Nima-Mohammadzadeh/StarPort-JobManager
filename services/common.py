"""
Small helpers every part of the app uses: timestamps, who did it, the activity log, number parsing.
"""
from datetime import datetime

from flask import request


STATUSES    = ["Pending", "In Progress", "On Hold", "Complete", "Cancelled"]


JUNK_PO     = {"0", "00", "000", "na", "n/a", "none", "-", "--", "tbd", "x"}


EDITABLE    = ["title", "job_ticket", "customer", "status", "due_date", "notes",
               "inlay_type", "part_number", "po_number", "label_size", "ribbon", "material", "ribbon_color"]


_version = {"app": "unknown"}


def set_app_version(v):
    """app.py calls this once at start-up. APP_VERSION stays in app.py (the release rules set it there)."""
    _version["app"] = v


def app_version():
    return _version["app"]


def fail(msg, code=400, **extra):
    """A refusal as (body, http status), the shape every service returns. routes/ turns it into JSON."""
    return {"error": msg, **extra}, code


def now_str():
    return datetime.now().strftime("%Y-%m-%d %H:%M:%S")


def actor():
    """Name the browser sends with every request (set once per PC in Settings)."""
    try:
        return (request.headers.get("X-Operator") or "").strip()[:40] or None
    except RuntimeError:
        return None


def requested_by(data, key="operator"):
    """The name a request was made by: the form's own name field, else the PC's name (actor)."""
    return (str((data or {}).get(key) or "")).strip()[:40] or actor()


def log_activity(conn, kind, job_id, message, who=None):
    conn.execute("INSERT INTO activity (ts, job_id, kind, actor, message) VALUES (?,?,?,?,?)",
                 (now_str(), job_id, kind, who or actor(), message))


def job_label(job):
    return f"{job.get('customer') or ''} {job.get('job_ticket') or job.get('job_number')}".strip()


def clean_po(po):
    po = (po or "").strip()
    return None if po.lower() in JUNK_PO else (po or None)


def parse_int(v, field, required=False, minimum=1):
    if v in (None, ""):
        if required:
            raise ValueError(f"{field} is required")
        return None
    try:
        n = int(float(v))
    except (TypeError, ValueError, OverflowError):
        raise ValueError(f"{field} must be a whole number")
    if n < minimum:
        raise ValueError(f"{field} must be at least {minimum}")
    return n

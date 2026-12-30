"""
quality.py: the quality problem log (work instruction WI-ENC-801)
=================================================================
One record for each quality problem: what went wrong, the rolls and serials it touched, photos, the cause, the fix, what to
check next time, and who follows up by when. earlier() finds the ones that matter to a job being set up or run.

    quality_problems   one row per problem. It names its job by job number, which is never used again, and keeps the job's
                       customer, UPC and item code, so it still reads right after the job is deleted.
    quality_photos     its photos, stored as bytes like the Help photos, so they are in every backup

Both tables are made at every start (init_schema), so they take no database version number. Serials here are only words
about labels that exist: nothing in this file gives out, frees or changes a serial.
"""
import re
import uuid
from datetime import datetime

from jobmanager.help.help_store import image_type
from jobmanager.proofs.proof_library import customers_fit

STATUSES = ("open", "fixed", "removed")
LIMITS = {"what": 200, "rolls": 100, "serials": 300, "cause": 1000, "fix": 1000, "next_time": 300, "owner": 40, "ref": 40}
SNAPSHOT = {"ticket": "job_ticket", "customer": "customer", "title": "title", "upc": "upc", "item_code": "part_number"}
PHOTO_MAX, PHOTOS_MAX = 5 * 1024 * 1024, 12
TOP_ROLL = 100000                    # nobody has this many rolls; keeps "1-999999999" from being counted out
SHOWN = 3                            # earlier problems shown for a job; the rest are a count

# A job that still exists is read as it is now, so a corrected ticket or customer is right here too.
_SELECT = f"""SELECT q.*, j.id AS job_id, {', '.join(f"CASE WHEN j.id IS NULL THEN q.{k} ELSE j.{c} END AS now_{k}" for k, c in SNAPSHOT.items())}
              FROM quality_problems q LEFT JOIN jobs j ON j.job_number=q.job_number"""


class QualityError(ValueError):
    def __init__(self, message, status=400):
        super().__init__(message)
        self.status = status


def init_schema(conn):
    """Also used by the restore tool, so a backup made before this existed gets the tables too."""
    conn.execute("""CREATE TABLE IF NOT EXISTS quality_problems (
        id INTEGER PRIMARY KEY AUTOINCREMENT, uid TEXT NOT NULL UNIQUE, status TEXT NOT NULL,
        job_number TEXT, ticket TEXT, customer TEXT NOT NULL, title TEXT, upc TEXT, item_code TEXT,
        what TEXT NOT NULL, rolls TEXT, serials TEXT, cause TEXT, fix TEXT, next_time TEXT,
        owner TEXT, follow_up_by TEXT, ref TEXT, rev INTEGER NOT NULL DEFAULT 1,
        created_by TEXT, created_at TEXT NOT NULL, updated_by TEXT, updated_at TEXT NOT NULL,
        fixed_by TEXT, fixed_at TEXT)""")
    conn.execute("""CREATE TABLE IF NOT EXISTS quality_photos (
        id INTEGER PRIMARY KEY AUTOINCREMENT, uid TEXT NOT NULL UNIQUE,
        problem_id INTEGER NOT NULL REFERENCES quality_problems(id) ON DELETE CASCADE,
        mimetype TEXT NOT NULL, data BLOB NOT NULL, added_by TEXT, added_at TEXT NOT NULL)""")
    conn.execute("CREATE INDEX IF NOT EXISTS ix_quality_photos ON quality_photos(problem_id)")


# ---------------------------------------------------------------- reading
def _view(row, photos=()):
    d = dict(row)
    for k in SNAPSHOT:
        d[k] = d.pop("now_" + k)
    del d["uid"]
    d["photos"] = list(photos)
    return d


def get(conn, pid):
    row = conn.execute(_SELECT + " WHERE q.id=?", (pid,)).fetchone()
    if not row:
        raise QualityError("That quality problem isn't on record.", 404)
    return _view(row, [r[0] for r in conn.execute("SELECT id FROM quality_photos WHERE problem_id=? ORDER BY id", (pid,))])


def _all(conn, where="", args=()):
    photos = {}
    for pid, problem in conn.execute("SELECT id, problem_id FROM quality_photos ORDER BY id"):
        photos.setdefault(problem, []).append(pid)
    return [_view(r, photos.get(r["id"], ())) for r in conn.execute(f"{_SELECT} {where} ORDER BY q.created_at DESC, q.id DESC", args)]


def listing(conn, status="open", q=""):
    """The log, newest first, with every word of q somewhere in the record. status: open, fixed, removed, or all (not removed)."""
    rows = _all(conn)
    counts = {s: sum(r["status"] == s for r in rows) for s in STATUSES}
    words = str(q or "").lower().split()
    text = lambda r: " ".join(str(r[k] or "") for k in (*SNAPSHOT, *LIMITS, "job_number")).lower()
    keep = [r for r in rows if (r["status"] == status if status in STATUSES else r["status"] != "removed")
            and all(w in text(r) for w in words)]
    return {"problems": keep, "counts": counts}


def _plain_upc(upc):
    return str(upc or "").strip().lstrip("0")


def _match(row, customer, upc, item_code):
    """(rank, why) when this problem matters to a job with these details, or None. The closest match ranks first."""
    same_customer = bool(customer and row["customer"]) and customers_fit(customer, row["customer"])
    same_code = bool(item_code) and str(row["item_code"] or "").strip().lower() == item_code.lower()
    if _plain_upc(upc) and _plain_upc(row["upc"]) == _plain_upc(upc):
        return 0, "Same UPC"
    if same_customer and same_code:
        return 1, "Same customer and item code"
    if same_customer:
        return 2, "Same customer"
    if same_code:
        return 3, "Same item code"
    return None


def earlier(conn, customer="", upc="", item_code="", job_number=None):
    """What went wrong before with this UPC, customer or item code, on other jobs: the closest and newest few, and how many in all."""
    customer, item_code = str(customer or "").strip(), str(item_code or "").strip()
    hits = []
    for r in _all(conn, "WHERE q.status<>'removed'"):
        m = None if job_number and r["job_number"] == job_number else _match(r, customer, upc, item_code)
        if m:
            hits.append((m[0], {**r, "why": m[1]}))
    hits.sort(key=lambda h: h[0])                 # stable: newest first within each kind of match
    return {"problems": [r for _, r in hits[:SHOWN]], "total": len(hits)}


def on_job(conn, job):
    """For the job's details: the problems logged on it, and the earlier ones worth knowing while it runs."""
    return {"here": _all(conn, "WHERE q.job_number=? AND q.status<>'removed'", (job["job_number"],)),
            "earlier": earlier(conn, job["customer"], job["upc"], job["part_number"], job["job_number"])}


def waiting(conn, today):
    """Open problems for Needs attention: the follow-up date has come, or nobody is following up."""
    return _all(conn, """WHERE q.status='open' AND (IFNULL(q.owner, '')='' OR (q.follow_up_by IS NOT NULL AND q.follow_up_by<=?))""",
                (today,))


# ---------------------------------------------------------------- checking what was typed
def _date(text):
    if not text:
        return None
    try:
        return datetime.strptime(text, "%Y-%m-%d").strftime("%Y-%m-%d")
    except ValueError:
        raise QualityError("The follow-up date must be a date.") from None


def tidy_rolls(text):
    """("4-6, 9", [(4, 6), (9, 9)]) from what was typed."""
    spans = []
    for part in re.split(r"[,;&]|\band\b", re.sub(r"\brolls?\b", " ", text.lower())):
        if not part.strip():
            continue
        m = re.fullmatch(r"\s*(\d{1,6})\s*(?:(?:-|–|to)\s*(\d{1,6})\s*)?", part)
        a, b = (int(m[1]), int(m[2] or m[1])) if m else (0, 0)
        if not 1 <= a <= b <= TOP_ROLL:
            raise QualityError("Type the rolls like 4 or 4-6, 9.")
        spans.append((a, b))
    return ", ".join(str(a) if a == b else f"{a}-{b}" for a, b in spans), spans


def _check_rolls(conn, text, job):
    text, spans = tidy_rolls(text)
    if spans and job:
        have = {r[0] for r in conn.execute("SELECT roll_number FROM job_rolls WHERE job_id=?", (job["id"],))}
        missing = [n for a, b in spans for n in range(a, b + 1) if n not in have]
        if have and missing:
            raise QualityError(f"This job has no roll {missing[0]}. Its rolls are {min(have)} to {max(have)}.")
    return text


def _clean(conn, data, old, job):
    """The form's answers over what is saved, checked."""
    vals = {}
    for k, most in LIMITS.items():
        if k not in data:
            vals[k] = old.get(k)
            continue
        v = data[k]
        if v is not None and (isinstance(v, (bool, list, dict)) or len(str(v)) > most):
            raise QualityError(f"That is too long. Use at most {most} characters." if isinstance(v, str) else "Send text.")
        vals[k] = str("" if v is None else v).replace("\r\n", "\n").strip() or None
    vals["follow_up_by"] = _date(str(data["follow_up_by"] or "").strip()) if "follow_up_by" in data else old.get("follow_up_by")
    if not vals["what"]:
        raise QualityError("Say what went wrong.")
    if vals["rolls"] and vals["rolls"] != old.get("rolls"):
        vals["rolls"] = _check_rolls(conn, vals["rolls"], job) or None
    vals["status"] = data.get("status", old.get("status", "open"))
    if vals["status"] not in STATUSES:
        raise QualityError("Unknown status.")
    if vals["status"] == "fixed" and not (vals["cause"] and vals["fix"]):
        raise QualityError("Write the cause and the fix before you mark it fixed.")
    return vals


# ---------------------------------------------------------------- saving
def add(conn, data, job, who, now):
    """Log a problem. job: its row, or None for one without a job here (then data names the customer). Returns its id."""
    vals = _clean(conn, data, {}, job)
    if vals["status"] == "removed":
        raise QualityError("Unknown status.")
    about = {k: job[c] for k, c in SNAPSHOT.items()} if job else \
            {k: " ".join(str(data.get(k) or "").split())[:120] or None for k in SNAPSHOT}
    if not about["customer"]:
        raise QualityError("Enter the ticket of a job, or the customer.")
    fixed = (who, now) if vals["status"] == "fixed" else (None, None)
    row = {**vals, **about, "uid": uuid.uuid4().hex, "job_number": job["job_number"] if job else None, "created_by": who,
           "created_at": now, "updated_by": who, "updated_at": now, "fixed_by": fixed[0], "fixed_at": fixed[1]}
    return conn.execute(f"INSERT INTO quality_problems ({', '.join(row)}) VALUES ({', '.join('?' * len(row))})",
                        list(row.values())).lastrowid


def _same_rev(old, data):
    if data.get("rev") != old["rev"]:
        raise QualityError(f"{old['updated_by'] or 'Someone'} changed this while you had it open. Open it again to see it.", 409)


def change(conn, pid, data, job, who, now):
    """Save changes to a problem. Returns the words for the activity log, or None when nothing changed."""
    old = get(conn, pid)
    _same_rev(old, data)
    vals = _clean(conn, data, old, job)
    changed = [k for k in vals if vals[k] != old[k]]
    if not changed:
        return None
    if "status" in changed:
        vals["fixed_by"], vals["fixed_at"] = (who, now) if vals["status"] == "fixed" else (None, None)
    vals.update(updated_by=who, updated_at=now, rev=old["rev"] + 1)
    conn.execute(f"UPDATE quality_problems SET {', '.join(k + '=?' for k in vals)} WHERE id=?", [*vals.values(), pid])
    if "status" in changed:
        return {"fixed": "quality problem fixed", "removed": "quality problem removed from the log",
                "open": "quality problem put back in the log" if old["status"] == "removed" else "quality problem opened again"}[vals["status"]]
    return "quality problem changed"


def add_photo(conn, pid, data, who, now):
    get(conn, pid)
    if not data:
        raise QualityError("Choose a photo.")
    if len(data) > PHOTO_MAX:
        raise QualityError("The photo is larger than 5 MB.")
    mime = image_type(data)
    if not mime:
        raise QualityError("Use a PNG, JPG, GIF or WEBP photo.")
    if conn.execute("SELECT COUNT(*) FROM quality_photos WHERE problem_id=?", (pid,)).fetchone()[0] >= PHOTOS_MAX:
        raise QualityError(f"A problem can have {PHOTOS_MAX} photos.")
    return conn.execute("INSERT INTO quality_photos (uid, problem_id, mimetype, data, added_by, added_at) VALUES (?,?,?,?,?,?)",
                        (uuid.uuid4().hex, pid, mime, data, who, now)).lastrowid


def photo(conn, photo_id):
    r = conn.execute("SELECT mimetype, data FROM quality_photos WHERE id=?", (photo_id,)).fetchone()
    return (r["mimetype"], bytes(r["data"])) if r else None


def remove_photo(conn, photo_id):
    """Returns the problem it was on."""
    r = conn.execute("SELECT problem_id FROM quality_photos WHERE id=?", (photo_id,)).fetchone()
    if not r:
        raise QualityError("That photo is already gone.", 404)
    conn.execute("DELETE FROM quality_photos WHERE id=?", (photo_id,))
    return r["problem_id"]


# ---------------------------------------------------------------- restoring a backup
def restore(cur, new):
    """Every problem and photo in the current database (cur), then the ones only the backup (new) has. They name their
    job by its number, so nothing has to follow the jobs' new ids. A photo that was removed here comes back with a restore."""
    if not cur.execute("SELECT 1 FROM sqlite_master WHERE name='quality_photos'").fetchone():
        return
    tables = ("quality_problems", "quality_photos")
    old = {t: [dict(r) for r in new.execute(f"SELECT * FROM {t} ORDER BY id")] for t in tables}
    for t in reversed(tables):
        new.execute(f"DELETE FROM {t}")

    def put(t, r):
        have = {c[1] for c in new.execute(f"PRAGMA table_info({t})")}
        r = {k: v for k, v in r.items() if k in have}
        return new.execute(f"INSERT INTO {t} ({', '.join(r)}) VALUES ({', '.join('?' * len(r))})", list(r.values())).lastrowid
    for t in tables:
        for r in cur.execute(f"SELECT * FROM {t} ORDER BY id").fetchall():
            put(t, dict(r))
    ids = {}
    for t in tables:
        here = {r["uid"]: r["id"] for r in new.execute(f"SELECT uid, id FROM {t}")}
        for r in old[t]:
            if t == "quality_photos" and r["uid"] not in here:
                put(t, {**r, "id": None, "problem_id": ids[r["problem_id"]]})
            elif t == "quality_problems":
                ids[r["id"]] = here.get(r["uid"]) or put(t, {**r, "id": None})

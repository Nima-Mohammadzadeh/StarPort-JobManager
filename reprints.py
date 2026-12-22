"""
reprints.py — bad labels marked at rewind, and the requests to print them again
===============================================================================
A request (reprint_requests) holds the marked labels (reprint_items) of one job. It starts as a rewinder's
draft, one per job and rewinder; seq is its number within the job and stays empty until it is sent. files is a
JSON list of full paths, and rev rises on every change to the request or its items. job_rolls.rewound_at and
rewound_by say who finished rewinding a roll. _meta db_id tells one database from another, so a mark saved on
a device only goes to the database it was made on.
"""
import json
import uuid

REASONS = ["No read", "Bad print", "Damaged", "Other"]
REASON_MAX = 80


class ReprintError(ValueError):
    pass


def init_schema(conn):
    """Also used by the restore tool, so a backup made before this existed gets the tables too."""
    conn.execute("""CREATE TABLE IF NOT EXISTS reprint_requests (
        id INTEGER PRIMARY KEY AUTOINCREMENT, job_id INTEGER NOT NULL REFERENCES jobs(id) ON DELETE CASCADE,
        seq INTEGER, status TEXT NOT NULL DEFAULT 'draft', created_by TEXT NOT NULL, created_at TEXT NOT NULL,
        sent_by TEXT, sent_at TEXT, files TEXT, error TEXT, printed_by TEXT, printed_at TEXT,
        rev INTEGER NOT NULL DEFAULT 0)""")
    conn.execute("""CREATE TABLE IF NOT EXISTS reprint_items (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        request_id INTEGER NOT NULL REFERENCES reprint_requests(id) ON DELETE CASCADE,
        uid TEXT NOT NULL UNIQUE, roll_number INTEGER NOT NULL, serial_from INTEGER NOT NULL,
        serial_to INTEGER NOT NULL, reason TEXT, marked_by TEXT NOT NULL, marked_at TEXT NOT NULL)""")
    conn.execute("CREATE INDEX IF NOT EXISTS ix_reprint_requests_job ON reprint_requests(job_id)")
    conn.execute("CREATE INDEX IF NOT EXISTS ix_reprint_items_request ON reprint_items(request_id)")
    conn.execute("""CREATE UNIQUE INDEX IF NOT EXISTS ux_reprint_draft
        ON reprint_requests(job_id, created_by COLLATE NOCASE) WHERE status='draft'""")
    have = {r[1] for r in conn.execute("PRAGMA table_info(job_rolls)")}
    for c in ("rewound_at", "rewound_by"):
        if c not in have:
            conn.execute(f"ALTER TABLE job_rolls ADD COLUMN {c} TEXT")
    conn.execute("CREATE TABLE IF NOT EXISTS _meta (key TEXT PRIMARY KEY, value TEXT NOT NULL)")
    conn.execute("INSERT OR IGNORE INTO _meta VALUES ('db_id', ?)", (str(uuid.uuid4()),))


# ---------------------------------------------------------------- reading
def db_id(conn):
    return conn.execute("SELECT value FROM _meta WHERE key='db_id'").fetchone()[0]


def can_mark(job, roll):
    """Label numbers are only right on a standard UPC job whose roll has one serial per label."""
    start, end = roll["serial_start"], roll["serial_end"]
    return bool(job["job_type"] == "standard" and job["upc"] and not job["data_sheet"]
                and start and end and end - start + 1 == roll["quantity"])


def _warning(conn, job_id, item):
    """Where else these labels were already marked and not yet printed: other drafts and sent requests.
    Only marks older than this one count, so a retried mark reads the same as it did the first time."""
    rows = conn.execute("""SELECT DISTINCT r.seq, r.created_by FROM reprint_items i
        JOIN reprint_requests r ON r.id=i.request_id
        WHERE r.job_id=? AND r.id<>? AND r.status IN ('draft','building','ready','failed') AND i.id<?
              AND i.roll_number=? AND i.serial_from<=? AND i.serial_to>=? ORDER BY r.id""",
        (job_id, item["request_id"], item["id"], item["roll_number"], item["serial_to"], item["serial_from"])).fetchall()
    names = [f"Reprint {r['seq']}" if r["seq"] else f"{r['created_by']}'s draft" for r in rows]
    return f"Also marked in {', '.join(names)}." if names else None


def _starts(conn, job_id):
    return dict(conn.execute("SELECT roll_number, serial_start FROM job_rolls WHERE job_id=?", (job_id,)).fetchall())


def _item(conn, job_id, row, starts):
    start = starts.get(row["roll_number"])
    label = lambda serial: serial - start + 1 if start else None
    return {"uid": row["uid"], "roll_number": row["roll_number"], "serial_from": row["serial_from"],
            "serial_to": row["serial_to"], "label_from": label(row["serial_from"]), "label_to": label(row["serial_to"]),
            "reason": row["reason"], "warning": _warning(conn, job_id, row)}


def find_mark(conn, uid):
    """(job id, the mark) saved under this uid, or None."""
    row = conn.execute("""SELECT i.*, r.job_id FROM reprint_items i JOIN reprint_requests r ON r.id=i.request_id
                          WHERE i.uid=?""", (uid,)).fetchone()
    return (row["job_id"], _item(conn, row["job_id"], row, _starts(conn, row["job_id"]))) if row else None


def _request(conn, row, starts):
    items = conn.execute("SELECT * FROM reprint_items WHERE request_id=? ORDER BY id", (row["id"],)).fetchall()
    return {**{k: row[k] for k in ("id", "seq", "status", "created_by", "created_at", "sent_by", "sent_at",
                                   "error", "printed_by", "printed_at", "rev")},
            "files": json.loads(row["files"] or "[]"),
            "items": [_item(conn, row["job_id"], i, starts) for i in items],
            "labels": sum(i["serial_to"] - i["serial_from"] + 1 for i in items),
            "rolls": sorted({i["roll_number"] for i in items})}


def view(conn, job):
    """The job's requests, drafts included, newest first."""
    rows = conn.execute("SELECT * FROM reprint_requests WHERE job_id=? ORDER BY id DESC", (job["id"],)).fetchall()
    starts = _starts(conn, job["id"])
    return [_request(conn, r, starts) for r in rows]


# ---------------------------------------------------------------- changing
def _draft(conn, job_id, who):
    """This rewinder's draft. Compared here because SQLite only ignores the case of ASCII letters."""
    rows = conn.execute("SELECT * FROM reprint_requests WHERE job_id=? AND status='draft' ORDER BY id", (job_id,))
    return next((r for r in rows if r["created_by"].lower() == who.lower()), None)


def _reason(reason):
    if not reason:
        return None
    if reason.startswith("Other:"):
        text = reason[len("Other:"):].strip()
        return f"Other: {text}"[:REASON_MAX] if text else "Other"
    if reason not in REASONS:
        raise ReprintError("Unknown reason.")
    return reason


def add_mark(conn, job, roll, uid, serial_a, serial_b, reason, who, now):
    """Put labels serial_a to serial_b (either order) of one roll in this rewinder's draft. The caller has
    checked that both serials are on the roll, and holds the write lock."""
    first, last = sorted((serial_a, serial_b))
    reason = _reason(reason)
    draft = _draft(conn, job["id"], who)
    if draft and conn.execute("""SELECT 1 FROM reprint_items WHERE request_id=? AND roll_number=?
                                 AND serial_from<=? AND serial_to>=?""",
                              (draft["id"], roll["roll_number"], last, first)).fetchone():
        raise ReprintError(f"{'That label is' if first == last else 'Some of those labels are'} already in your draft.")
    ts = f"{now:%Y-%m-%d %H:%M:%S}"
    request_id = draft["id"] if draft else conn.execute(
        "INSERT INTO reprint_requests (job_id, created_by, created_at) VALUES (?,?,?)", (job["id"], who, ts)).lastrowid
    conn.execute("""INSERT INTO reprint_items (request_id, uid, roll_number, serial_from, serial_to, reason,
                    marked_by, marked_at) VALUES (?,?,?,?,?,?,?,?)""",
                 (request_id, uid, roll["roll_number"], first, last, reason, who, ts))
    conn.execute("UPDATE reprint_requests SET rev=rev+1 WHERE id=?", (request_id,))
    return find_mark(conn, uid)[1]


def remove_mark(conn, job_id, uid, who):
    """Take a mark out of this rewinder's own draft. False when it isn't there."""
    draft = _draft(conn, job_id, who)
    if not draft or not conn.execute("DELETE FROM reprint_items WHERE request_id=? AND uid=?", (draft["id"], uid)).rowcount:
        return False
    conn.execute("UPDATE reprint_requests SET rev=rev+1 WHERE id=?", (draft["id"],))
    return True


def send(conn, job_id, who, now):
    """Number this rewinder's draft and queue it for its file."""
    draft = _draft(conn, job_id, who)
    if not draft or not conn.execute("SELECT 1 FROM reprint_items WHERE request_id=?", (draft["id"],)).fetchone():
        raise ReprintError("Nothing to send.")
    seq = conn.execute("SELECT COALESCE(MAX(seq), 0) + 1 FROM reprint_requests WHERE job_id=?", (job_id,)).fetchone()[0]
    conn.execute("""UPDATE reprint_requests SET seq=?, status='building', sent_by=?, sent_at=?, rev=rev+1
                    WHERE id=?""", (seq, who, f"{now:%Y-%m-%d %H:%M:%S}", draft["id"]))
    row = conn.execute("SELECT * FROM reprint_requests WHERE id=?", (draft["id"],)).fetchone()
    return _request(conn, row, _starts(conn, job_id))

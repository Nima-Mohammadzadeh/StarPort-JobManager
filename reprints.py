"""
reprints.py — bad labels marked at rewind, and the requests to print them again
===============================================================================
A request (reprint_requests) holds the marked labels (reprint_items) of one job. It starts as a rewinder's
draft, one per job and rewinder; seq is its number within the job and stays empty until it is sent. files is a
JSON list of full paths, and rev rises on every change to the request or its items. A sent request is
building until its file is ready or has failed, then printed. files and error stay stored while it is building
again, but are only shown when they apply. job_rolls.rewound_at and
rewound_by say who finished rewinding a roll, and resets
counts how often it went back to not started. A mark that was removed leaves its uid in reprint_dropped, so
a retry can't bring it back; roll_number is 0 when the mark was never saved here. _meta db_id tells one
database from another, so a mark saved on a device only goes to the database it was made on.
"""
import json
import uuid

REASONS = ["No read", "Bad print", "Damaged", "Other"]
REASON_MAX = 80
UNPRINTED = "('draft','building','ready','failed')"         # for SQL: the statuses still to be printed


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
    conn.execute("""CREATE TABLE IF NOT EXISTS reprint_dropped (
        uid TEXT PRIMARY KEY, job_id INTEGER NOT NULL REFERENCES jobs(id) ON DELETE CASCADE,
        roll_number INTEGER NOT NULL, reason TEXT NOT NULL, dropped_at TEXT NOT NULL)""")
    have = {r[1] for r in conn.execute("PRAGMA table_info(job_rolls)")}
    for c, kind in (("rewound_at", "TEXT"), ("rewound_by", "TEXT"), ("resets", "INTEGER NOT NULL DEFAULT 0")):
        if c not in have:
            conn.execute(f"ALTER TABLE job_rolls ADD COLUMN {c} {kind}")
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
    rows = conn.execute(f"""SELECT DISTINCT r.seq, r.created_by FROM reprint_items i
        JOIN reprint_requests r ON r.id=i.request_id
        WHERE r.job_id=? AND r.id<>? AND r.status IN {UNPRINTED} AND i.id<?
              AND i.roll_number=? AND i.serial_from<=? AND i.serial_to>=? ORDER BY r.id""",
        (job_id, item["request_id"], item["id"], item["roll_number"], item["serial_to"], item["serial_from"])).fetchall()
    names = [f"Reprint {r['seq']}" if r["seq"] else f"{r['created_by']}'s draft" for r in rows]
    return f"Also marked in {', '.join(names)}." if names else None


def _starts(conn, job_id):
    return dict(conn.execute("SELECT roll_number, serial_start FROM job_rolls WHERE job_id=?", (job_id,)).fetchall())


def _item(conn, job_id, row, starts, warnings=True):
    start = starts.get(row["roll_number"])
    label = lambda serial: serial - start + 1 if start else None
    return {"uid": row["uid"], "roll_number": row["roll_number"], "serial_from": row["serial_from"],
            "serial_to": row["serial_to"], "label_from": label(row["serial_from"]), "label_to": label(row["serial_to"]),
            "reason": row["reason"], **({"warning": _warning(conn, job_id, row)} if warnings else {})}


def find_mark(conn, uid):
    """(job id, the mark) saved under this uid, or None."""
    row = conn.execute("""SELECT i.*, r.job_id FROM reprint_items i JOIN reprint_requests r ON r.id=i.request_id
                          WHERE i.uid=?""", (uid,)).fetchone()
    return (row["job_id"], _item(conn, row["job_id"], row, _starts(conn, row["job_id"]))) if row else None


def _request(conn, row, starts, warnings=True):
    items = conn.execute("SELECT * FROM reprint_items WHERE request_id=? ORDER BY id", (row["id"],)).fetchall()
    return {**{k: row[k] for k in ("id", "seq", "status", "created_by", "created_at", "sent_by", "sent_at",
                                   "printed_by", "printed_at", "rev")},
            "error": row["error"] if row["status"] == "failed" else None,
            # Only these may be printed from: anything listed otherwise is out of date.
            "files": json.loads(row["files"] or "[]") if row["status"] in ("ready", "printed") else [],
            "items": [_item(conn, row["job_id"], i, starts, warnings) for i in items],
            "labels": sum(i["serial_to"] - i["serial_from"] + 1 for i in items),
            "rolls": sorted({i["roll_number"] for i in items})}


def get(conn, rid):
    """The request's row, or None."""
    return conn.execute("SELECT * FROM reprint_requests WHERE id=?", (rid,)).fetchone()


def one(conn, rid):
    """One request as view() gives it."""
    row = get(conn, rid)
    return _request(conn, row, _starts(conn, row["job_id"]))


def waiting(conn):
    """The requests whose files are to be built, oldest first."""
    return [r[0] for r in conn.execute("SELECT id FROM reprint_requests WHERE status='building' ORDER BY sent_at, id")]


def _labels(items):
    """The labels these items cover, each one once however often it was marked."""
    return {(i["roll_number"], n) for i in items for n in range(i["serial_from"], i["serial_to"] + 1)}


def work(conn, rid):
    """What building this request's file needs, or None when there is nothing to build. rev is read first, so a
    change made while the rest is read or the file is built shows up in finish()."""
    row = get(conn, rid)
    if not row or row["status"] != "building":
        return None
    job = conn.execute("SELECT * FROM jobs WHERE id=?", (row["job_id"],)).fetchone()
    if not job:
        return None
    items = conn.execute("SELECT roll_number, serial_from, serial_to FROM reprint_items WHERE request_id=?",
                         (rid,)).fetchall()
    # In label order, and each label once however often it was marked.
    labels = sorted(_labels(items))
    return {"rev": row["rev"], "seq": row["seq"], "error": row["error"], "files": json.loads(row["files"] or "[]"),
            "job": dict(job), "serials": [n for _, n in labels], "rolls": sorted({roll for roll, _ in labels})}


def has_unprinted(job):
    """SQL: the job `job` (a table name or alias) has a reprint not yet printed. An empty draft isn't one."""
    return (f"EXISTS (SELECT 1 FROM reprint_requests q WHERE q.job_id={job}.id AND q.status IN {UNPRINTED} "
            "AND (q.status<>'draft' OR EXISTS (SELECT 1 FROM reprint_items i WHERE i.request_id=q.id)))")


def waiting_count(job):
    """SQL: how many sent requests of the job `job` (a table name or alias) are not printed yet.
    None on a cancelled job, where nobody can finish them."""
    return (f"(SELECT COUNT(*) FROM reprint_requests q WHERE q.job_id={job}.id AND {job}.status<>'Cancelled' "
            "AND q.status IN ('building','ready','failed'))")


def dropped_why(conn, uid):
    """Why the mark with this uid is gone, or None when it was never removed."""
    row = conn.execute("SELECT roll_number, reason FROM reprint_dropped WHERE uid=?", (uid,)).fetchone()
    if not row:
        return None
    return (f"Roll {row['roll_number']} was reset, so this mark was removed." if row["reason"] == "reset"
            else "This mark was removed.")


def was_dropped(conn, job_id, uid):
    return bool(conn.execute("SELECT 1 FROM reprint_dropped WHERE job_id=? AND uid=?", (job_id, uid)).fetchone())


def _on_rolls(conn, job_id, roll_numbers):
    """The items on these rolls that are not printed yet."""
    return conn.execute(f"""SELECT i.* FROM reprint_items i JOIN reprint_requests r ON r.id=i.request_id
        WHERE r.job_id=? AND r.status IN {UNPRINTED}
              AND i.roll_number IN ({','.join('?' * len(roll_numbers))})""", (job_id, *roll_numbers)).fetchall()


def unprinted_labels(conn, job_id, roll_numbers) -> int:
    """How many labels on these rolls wait to be printed, in drafts and requests."""
    return len(_labels(_on_rolls(conn, job_id, roll_numbers)))


def bad_labels(conn, job_id) -> dict:
    """{roll number: labels marked}, printed or not."""
    items = conn.execute("""SELECT i.* FROM reprint_items i JOIN reprint_requests r ON r.id=i.request_id
                            WHERE r.job_id=? AND r.status<>'cancelled'""", (job_id,)).fetchall()
    count = {}
    for roll, _ in _labels(items):
        count[roll] = count.get(roll, 0) + 1
    return count


def cancelled_files(conn, job_id) -> list:
    """[(request id, paths)] of the job's cancelled requests that still list files."""
    return [(r["id"], json.loads(r["files"])) for r in conn.execute(
        "SELECT id, files FROM reprint_requests WHERE job_id=? AND status='cancelled' AND files<>'[]'", (job_id,))]


def _set_files(conn, rid, files):
    conn.execute("UPDATE reprint_requests SET files=? WHERE id=?", (json.dumps(list(dict.fromkeys(files))), rid))


def keep_files(conn, rid, paths):
    """Also list these files on a cancelled request, so they are deleted later. The caller holds the write lock."""
    row = get(conn, rid)
    if row and row["status"] == "cancelled":
        _set_files(conn, rid, json.loads(row["files"] or "[]") + paths)


def forget_files(conn, rid, paths):
    """Take deleted files off a request's list. The caller holds the write lock."""
    row = get(conn, rid)
    if row:
        _set_files(conn, rid, [p for p in json.loads(row["files"] or "[]") if p not in paths])


def view(conn, job, warnings=True):
    """The job's requests, drafts included, newest first. warnings=False leaves `warning` out: it costs a query per mark."""
    rows = conn.execute("SELECT * FROM reprint_requests WHERE job_id=? ORDER BY id DESC", (job["id"],)).fetchall()
    starts = _starts(conn, job["id"])
    return [_request(conn, r, starts, warnings) for r in rows]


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


def _remember_dropped(conn, job_id, marks, reason, now):
    """Keep these (uid, roll number) pairs, so the marks are never saved again."""
    ts = f"{now:%Y-%m-%d %H:%M:%S}"
    conn.executemany("INSERT OR REPLACE INTO reprint_dropped (uid, job_id, roll_number, reason, dropped_at) "
                     "VALUES (?,?,?,?,?)", [(uid, job_id, roll, reason, ts) for uid, roll in marks])


def _drop(conn, job_id, items, reason, now):
    """Delete items, keeping each uid so it is never saved again."""
    _remember_dropped(conn, job_id, [(i["uid"], i["roll_number"]) for i in items], reason, now)
    conn.executemany("DELETE FROM reprint_items WHERE id=?", [(i["id"],) for i in items])


def remove_mark(conn, job_id, uid, who, now):
    """Take a mark out of this rewinder's own draft. A uid never seen here is remembered as removed, because the
    device may have sent it without getting a reply. False when the mark is somewhere else. The caller holds the
    write lock."""
    draft = _draft(conn, job_id, who)
    item = draft and conn.execute("SELECT * FROM reprint_items WHERE request_id=? AND uid=?",
                                  (draft["id"], uid)).fetchone()
    if not item:
        if find_mark(conn, uid):
            return False
        if not dropped_why(conn, uid):
            _remember_dropped(conn, job_id, [(uid, 0)], "removed", now)
        return was_dropped(conn, job_id, uid)
    _drop(conn, job_id, [item], "removed", now)
    conn.execute("UPDATE reprint_requests SET rev=rev+1 WHERE id=?", (draft["id"],))
    return True


def drop_roll_marks(conn, job_id, roll_numbers, now) -> int:
    """Take these rolls' labels out of drafts and unprinted requests, because the rolls will be made again. A sent
    request goes back to building, or is cancelled when nothing is left in it. Returns how many labels went.
    The caller holds the write lock, and deletes the files of cancelled requests after its commit."""
    items = _on_rolls(conn, job_id, roll_numbers)
    _drop(conn, job_id, items, "reset", now)
    for rid in {i["request_id"] for i in items}:
        conn.execute("""UPDATE reprint_requests SET rev=rev+1, status=CASE
                          WHEN status='draft' THEN 'draft'
                          WHEN EXISTS (SELECT 1 FROM reprint_items i WHERE i.request_id=reprint_requests.id) THEN 'building'
                          ELSE 'cancelled' END
                        WHERE id=?""", (rid,))
    return len(_labels(items))


def send(conn, job_id, who, now):
    """Number this rewinder's draft and queue it for its file."""
    draft = _draft(conn, job_id, who)
    if not draft or not conn.execute("SELECT 1 FROM reprint_items WHERE request_id=?", (draft["id"],)).fetchone():
        raise ReprintError("Nothing to send.")
    seq = conn.execute("SELECT COALESCE(MAX(seq), 0) + 1 FROM reprint_requests WHERE job_id=?", (job_id,)).fetchone()[0]
    conn.execute("""UPDATE reprint_requests SET seq=?, status='building', sent_by=?, sent_at=?, rev=rev+1
                    WHERE id=?""", (seq, who, f"{now:%Y-%m-%d %H:%M:%S}", draft["id"]))
    return one(conn, draft["id"])


def finish(conn, rid, rev, status, files, error):
    """Save how a build ended. False when the request changed or went away since work() read it."""
    return conn.execute("""UPDATE reprint_requests SET status=?, files=?, error=?, rev=rev+1
                           WHERE id=? AND rev=? AND status='building'""",
                        (status, json.dumps(files), error, rid, rev)).rowcount == 1


_NOT_YET = {"draft": "It hasn't been sent yet.", "building": "Its file is still being built.",
            "failed": "Its file couldn't be built. Retry first.", "cancelled": "It was cancelled."}


def mark_printed(conn, row, who, now):
    """ready -> printed. False when it already was. The caller holds the write lock."""
    if row["status"] == "printed":
        return False
    if row["status"] != "ready":
        raise ReprintError(_NOT_YET[row["status"]])
    conn.execute("UPDATE reprint_requests SET status='printed', printed_by=?, printed_at=?, rev=rev+1 WHERE id=?",
                 (who, f"{now:%Y-%m-%d %H:%M:%S}", row["id"]))
    return True


def retry(conn, row):
    """failed -> building. False when it is already building or ready. The caller holds the write lock."""
    if row["status"] in ("building", "ready"):
        return False
    if row["status"] != "failed":
        raise ReprintError("It is already printed." if row["status"] == "printed" else _NOT_YET[row["status"]])
    # Without the old reason, failing the same way again is logged again.
    conn.execute("UPDATE reprint_requests SET status='building', error=NULL, rev=rev+1 WHERE id=?", (row["id"],))
    return True

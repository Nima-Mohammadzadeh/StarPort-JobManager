"""
reprints.py — bad labels marked at rewind, and the requests to print them again
===============================================================================
A request (reprint_requests) holds the marked labels (reprint_items) of one job. It starts as a rewinder's
draft, one per job and rewinder; seq is its number within the job and stays empty until it is sent. files is a
JSON list of full paths, and rev rises on every change to the request or its items. job_rolls.rewound_at and
rewound_by say who finished rewinding a roll. _meta db_id tells one database from another, so a mark saved on
a device only goes to the database it was made on.
"""
import uuid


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

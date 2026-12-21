"""
The suggestions box table and its list (made on first use, no migration number).
"""
from datetime import datetime
from datetime import timedelta


# Anyone can drop in a suggestion, with or without a name. The hub lists them until someone deals
# with them, in one of two ways:
#   * Complete: the work is done. Who worked on it and the date are recorded, and it moves to the
#     hub's Completed list, which is kept (it is the record of what was improved).
#   * Clear: dropped without work. There is no sign-in, so a clear is not final: cleared suggestions
#     sit in the Cleared list, where they can be put back, and are removed SUGGEST_KEEP_DAYS later.
# The table is made on first use, so it needs no migration step.
SUGGEST_TEXT_MAX, SUGGEST_NAME_MAX, SUGGEST_KEEP_DAYS = 2000, 40, 30


def suggestions_table(conn):
    conn.execute("""CREATE TABLE IF NOT EXISTS suggestions (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        text TEXT NOT NULL, name TEXT, created_at TEXT NOT NULL,
        cleared_at TEXT, cleared_by TEXT)""")
    _add_suggest_col(conn, "completed_on", "completed_on TEXT")      # YYYY-MM-DD the work was done
    _add_suggest_col(conn, "completed_by", "completed_by TEXT")      # who worked on it
    _add_suggest_col(conn, "completed_at", "completed_at TEXT")      # when it was marked complete


def _add_suggest_col(conn, col, ddl):
    if col not in [r[1] for r in conn.execute("PRAGMA table_info(suggestions)")]:
        conn.execute(f"ALTER TABLE suggestions ADD COLUMN {ddl}")


def suggestions_list(conn):
    suggestions_table(conn)
    cutoff = (datetime.now() - timedelta(days=SUGGEST_KEEP_DAYS)).strftime("%Y-%m-%d %H:%M:%S")
    conn.execute("DELETE FROM suggestions WHERE cleared_at IS NOT NULL AND cleared_at < ?", (cutoff,))
    conn.commit()
    rows = [dict(r) for r in conn.execute("SELECT * FROM suggestions ORDER BY created_at DESC, id DESC")]
    return {"open": [r for r in rows if not r["cleared_at"] and not r["completed_at"]],
            "completed": sorted([r for r in rows if r["completed_at"] and not r["cleared_at"]],
                                key=lambda r: (r["completed_on"] or "", r["completed_at"]), reverse=True),
            "cleared": sorted([r for r in rows if r["cleared_at"]], key=lambda r: r["cleared_at"], reverse=True),
            "keep_days": SUGGEST_KEEP_DAYS}

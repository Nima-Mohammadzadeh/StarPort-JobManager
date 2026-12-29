"""
suggestions.py — Settings > Suggestions box and its hub
=======================================================
Anyone can send a suggestion, with or without a name. The hub lists the open ones until someone deals with them:

    Complete   the work is done. Who worked on it and the date are saved, and it is kept under Completed.
    Clear      dropped without work. There is no sign-in, so a clear isn't final: it stays under Cleared for
               KEEP_DAYS, where it can be put back, and is then removed.

Kept in the app database. The table is made on first use (no migration step), like the Help tips.
"""
from datetime import datetime, timedelta

TEXT_MAX, NAME_MAX, KEEP_DAYS = 2000, 40, 30


class SuggestionError(ValueError):
    def __init__(self, message, status=400):
        super().__init__(message)
        self.status = status


def _now():
    return datetime.now().strftime("%Y-%m-%d %H:%M:%S")


def init_schema(conn):
    """Also used by the restore tool, so a backup made before this existed gets the table too."""
    conn.execute("""CREATE TABLE IF NOT EXISTS suggestions (
        id INTEGER PRIMARY KEY AUTOINCREMENT, text TEXT NOT NULL, name TEXT, created_at TEXT NOT NULL,
        cleared_at TEXT, cleared_by TEXT, completed_on TEXT, completed_by TEXT, completed_at TEXT)""")


def _name(value):
    return " ".join(str(value or "").split())[:NAME_MAX]


def listing(conn) -> dict:
    """{"open", "completed", "cleared", "keep_days"}, newest first. Removes the ones cleared long ago."""
    init_schema(conn)
    cutoff = (datetime.now() - timedelta(days=KEEP_DAYS)).strftime("%Y-%m-%d %H:%M:%S")
    if conn.execute("SELECT 1 FROM suggestions WHERE cleared_at < ?", (cutoff,)).fetchone():
        conn.execute("DELETE FROM suggestions WHERE cleared_at < ?", (cutoff,))
    rows = [dict(r) for r in conn.execute("SELECT * FROM suggestions ORDER BY created_at DESC, id DESC")]
    return {"open": [r for r in rows if not r["cleared_at"] and not r["completed_at"]],
            "completed": sorted((r for r in rows if r["completed_at"]),
                                key=lambda r: (r["completed_on"], r["completed_at"]), reverse=True),
            "cleared": sorted((r for r in rows if r["cleared_at"]), key=lambda r: r["cleared_at"], reverse=True),
            "keep_days": KEEP_DAYS}


def add(conn, text, name="") -> int:
    text = text.replace("\r\n", "\n").strip()
    if not text:
        raise SuggestionError("Type a suggestion first.")
    if len(text) > TEXT_MAX:
        raise SuggestionError(f"Keep it under {TEXT_MAX:,} characters.")
    init_schema(conn)
    return conn.execute("INSERT INTO suggestions (text, name, created_at) VALUES (?,?,?)",
                        (text, _name(name) or None, _now())).lastrowid


def clear(conn, ids, who=None, restore=False) -> int:
    """Clear these open suggestions, or put these cleared ones back. Returns how many changed."""
    if not isinstance(ids, list) or not ids or not all(type(i) is int and 0 < i < 2 ** 63 for i in ids):
        raise SuggestionError("Pick a suggestion first.")
    init_schema(conn)
    changed = 0
    for i in ids:
        if restore:
            changed += conn.execute("UPDATE suggestions SET cleared_at=NULL, cleared_by=NULL "
                                    "WHERE id=? AND cleared_at IS NOT NULL", (i,)).rowcount
        else:
            changed += conn.execute("UPDATE suggestions SET cleared_at=?, cleared_by=? "
                                    "WHERE id=? AND cleared_at IS NULL AND completed_at IS NULL", (_now(), who, i)).rowcount
    return changed


def _known(sid):
    """An id too big for the database is one that isn't there."""
    if sid >= 2 ** 63:
        raise SuggestionError("That suggestion is no longer there.", 409)


def complete(conn, sid, by, on, names):
    """Mark one done: by = who worked on it (one of names, when there is a list), on = YYYY-MM-DD, blank = today."""
    _known(sid)
    init_schema(conn)
    by = _name(by)
    if not by:
        raise SuggestionError("Pick who worked on it.")
    match = next((n for n in names if n.lower() == by.lower()), None)
    if names and not match:
        raise SuggestionError(f"{by} is not one of the encoder names in Settings.")
    try:
        day = datetime.strptime(on, "%Y-%m-%d") if on else datetime.now()
    except ValueError:
        raise SuggestionError("Pick the date it was taken care of.")
    if day.date() > datetime.now().date():
        raise SuggestionError("The date can't be in the future.")
    done = conn.execute("UPDATE suggestions SET completed_on=?, completed_by=?, completed_at=? "
                        "WHERE id=? AND cleared_at IS NULL AND completed_at IS NULL",
                        (day.strftime("%Y-%m-%d"), match or by, _now(), sid)).rowcount
    if not done:
        raise SuggestionError("That suggestion is no longer open.", 409)


def reopen(conn, sid):
    _known(sid)
    init_schema(conn)
    if not conn.execute("UPDATE suggestions SET completed_on=NULL, completed_by=NULL, completed_at=NULL "
                        "WHERE id=? AND completed_at IS NOT NULL", (sid,)).rowcount:
        raise SuggestionError("That suggestion is no longer under Completed.", 409)

"""
setting_changes.py — who changed a shared setting, and what it was before
=========================================================================
One row in setting_changes per setting that a save really changed, with the old and new value as JSON. Nobody signs in,
so the name is the one set on that PC. What POST /api/settings saves and app.get_settings returns is covered by itself,
so a new setting needs only a name in LABELS. Settings kept on one PC (theme, name, printing) are not in it.

A password or key must never be read from here: a setting whose name looks like one is listed without its values.
config.ini is never in it.

The table is made at every start, so it takes no database version number.
"""
import json

LABELS = {"btw_template_dir": "Master Templates folder", "template_pictures_dir": "Template Pictures folder",
          "template_pictures_bartender": "Make template pictures with BarTender",
          "template_pictures_make": "Make missing pictures by itself", "proof_files_look": "Look for new proof PDFs",
          "default_overage_pct": "Default overage %", "backup_dir": "Backup folder",
          "backup_interval_hours": "Hours between backups", "backup_auto": "Automatic backups", "backup_keep": "Backups to keep",
          "printers": "Printers", "encoders": "Encoder names", "auto_archive_hours": "Archive after (hours)",
          "auto_archive_cancelled": "Archive cancelled jobs too", "closed_days": "Closed and overtime",
          "shift_starts": "Shift start times (Day / Night)",
          "clean_every": "Labels between printer cleanings", "ask_above_labels": "Ask before a job of more than (labels)",
          "roll_start_checks": "Checks when a roll starts", "first_run_checks": "Second person looks at the first label"}
LISTS = ("printers", "encoders", "closed_days")      # names one per line, or a list of days (closed_days, #207)
SECRET_WORDS = {"password", "passwd", "pw", "passcode", "pin", "secret", "token", "key", "credential", "credentials", "login"}
COLUMNS = ("ts", "actor", "key", "old", "new", "put_back")


class PutBackError(ValueError):
    def __init__(self, message, status=409):
        super().__init__(message)
        self.status = status


def init_schema(conn):
    """Also used by the restore tool, so a backup made before this existed gets the table too."""
    conn.execute("""CREATE TABLE IF NOT EXISTS setting_changes (
        id INTEGER PRIMARY KEY AUTOINCREMENT, ts TEXT NOT NULL, actor TEXT, key TEXT NOT NULL,
        old TEXT, new TEXT, put_back INTEGER NOT NULL DEFAULT 0)""")
    conn.execute("CREATE INDEX IF NOT EXISTS ix_setting_changes_key ON setting_changes(key)")


def is_secret(key) -> bool:
    return bool(SECRET_WORDS & set(key.lower().split("_")))


def label(key) -> str:
    return LABELS.get(key) or key.replace("_", " ").capitalize()


def record(conn, before, after, keys, who, ts, put_back=False) -> list:
    """Keep a line for each of these keys whose value is different after the save. Returns the keys that changed."""
    changed = [k for k in after if k in keys and before.get(k) != after[k]]
    for k in changed:
        old, new = (None, None) if is_secret(k) else (json.dumps(before.get(k)), json.dumps(after[k]))
        conn.execute("INSERT INTO setting_changes (ts, actor, key, old, new, put_back) VALUES (?,?,?,?,?,?)",
                     (ts, who, k, old, new, int(put_back)))
    return changed


def _latest(conn) -> dict:
    """{key: id of the line that changed it last}"""
    return {k: i for k, i in conn.execute("SELECT key, MAX(id) FROM setting_changes GROUP BY key")}


def _refusal(row, latest, now):
    """Why this line's old value can't be put back, or None. An older line of a list (printers, names) would drop
    whatever was added to it since, so only its newest change can be undone."""
    key = row["key"]
    if row["old"] is None or is_secret(key) or key not in now:
        return "This change can't be put back."
    if json.loads(row["old"]) == now[key]:
        return f"{label(key)} already has that value."
    if key in LISTS and row["id"] != latest[key]:
        return f"{label(key)} was changed again after this, so it wasn't put back."
    return None


def lines(conn, now, limit) -> list:
    """Newest first. `latest` is sent back with Put back, so a list that is out of date on screen undoes nothing."""
    latest = _latest(conn)
    out = []
    for r in conn.execute("SELECT * FROM setting_changes ORDER BY id DESC LIMIT ?", (limit,)):
        hidden = r["old"] is None or is_secret(r["key"])
        out.append({"id": r["id"], "ts": r["ts"], "actor": r["actor"], "key": r["key"], "label": label(r["key"]),
                    "list": r["key"] in LISTS, "hidden": hidden, "undo": bool(r["put_back"]), "latest": latest[r["key"]],
                    "old": None if hidden else json.loads(r["old"]), "new": None if hidden else json.loads(r["new"]),
                    "put_back": _refusal(r, latest, now) is None})
    return out


def to_put_back(conn, now, change_id, seen_latest):
    """{key: old value} for the normal save, or PutBackError."""
    row = conn.execute("SELECT * FROM setting_changes WHERE id=?", (change_id,)).fetchone()
    if not row:
        raise PutBackError("That change wasn't found", 404)
    latest = _latest(conn)
    if latest[row["key"]] != seen_latest:
        raise PutBackError(f"{label(row['key'])} was changed again just now, so it wasn't put back. The list is up to date again.")
    if why := _refusal(row, latest, now):
        raise PutBackError(why)
    return {row["key"]: json.loads(row["old"])}


def restore(cur, new):
    """Restoring a backup keeps the current settings, so their history comes along: add the lines the backup lacks."""
    if not cur.execute("SELECT 1 FROM sqlite_master WHERE name='setting_changes'").fetchone():
        return
    cols = ", ".join(COLUMNS)
    have = {tuple(r) for r in new.execute(f"SELECT {cols} FROM setting_changes")}
    for r in cur.execute(f"SELECT {cols} FROM setting_changes ORDER BY id"):
        if tuple(r) not in have:
            new.execute(f"INSERT INTO setting_changes ({cols}) VALUES (?,?,?,?,?,?)", tuple(r))

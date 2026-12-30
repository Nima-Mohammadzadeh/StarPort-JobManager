"""How each person likes the screens (theme, filters, list layout), so it follows their name to any PC.

The browser decides which settings those are (static/day-person.js) and sends the ones that changed. Nothing here is
about jobs or serials, and nothing is private: anyone can pick any name, as everywhere in the app."""
import json
import re

MAX_KEYS = 60
MAX_VALUE = 20_000                       # the folded customer groups are the longest
_KEY = re.compile(r"jm[-_][a-z_-]{1,40}")


def init_schema(conn):
    conn.execute("""CREATE TABLE IF NOT EXISTS person_settings (
        name_key TEXT PRIMARY KEY, name TEXT NOT NULL, settings TEXT NOT NULL, updated_at TEXT NOT NULL)""")


def restore(cur, new):
    """Restoring a backup: each person's settings as they are here now. People only the backup has are kept."""
    init_schema(new)
    if cur.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='person_settings'").fetchone():
        new.executemany("INSERT OR REPLACE INTO person_settings (name_key, name, settings, updated_at) VALUES (?, ?, ?, ?)",
                        [tuple(r) for r in cur.execute("SELECT name_key, name, settings, updated_at FROM person_settings")])


def clean_name(name):
    """The name to file settings under, or None."""
    name = " ".join(name.split()) if isinstance(name, str) else ""
    return name if 0 < len(name) <= 40 else None


def read(conn, name):
    """{setting: value}, or None for someone who has none yet."""
    row = conn.execute("SELECT settings FROM person_settings WHERE name_key=?", (name.casefold(),)).fetchone()
    return json.loads(row[0]) if row else None


def save(conn, name, changes, now):
    """Take in what changed; None removes a setting. Raises ValueError for anything that isn't settings."""
    if not isinstance(changes, dict):
        raise ValueError("Settings must be a list of names and values.")
    for k, v in changes.items():
        if not _KEY.fullmatch(k) or not (v is None or isinstance(v, str) and len(v) <= MAX_VALUE):
            raise ValueError("That setting can't be saved.")
    conn.execute("BEGIN IMMEDIATE")                       # two PCs with the same person must not undo each other
    settings = {**(read(conn, name) or {}), **changes}
    settings = {k: v for k, v in settings.items() if v is not None}
    if len(settings) > MAX_KEYS:
        raise ValueError("Too many settings.")
    conn.execute("INSERT OR REPLACE INTO person_settings (name_key, name, settings, updated_at) VALUES (?, ?, ?, ?)",
                 (name.casefold(), name, json.dumps(settings), now))
    conn.commit()
    return settings

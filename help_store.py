"""
Help pages the team writes in the app (team tips), their photos, and "Did this help?" answers.

Kept in the app database, so they are in every backup. The tables are made on first use (no
migration step). Nothing here touches jobs, rolls or serials.

    help_tips          one row per tip; page_id ties a tip to a Help page (it shows under it)
    help_tip_history   every earlier version of a tip, so no edit or removal loses anything
    help_images        photos for tips, stored as bytes (PNG, JPEG, GIF or WEBP, up to 5 MB)
    help_feedback      yes / no per page, with an optional note
"""
import re
from datetime import datetime

import db as DB

TITLE_MAX, BODY_MAX, NOTE_MAX, NAME_MAX = 120, 20000, 1000, 40
IMAGE_MAX = 5 * 1024 * 1024
IMAGE_TYPES = {b"\x89PNG\r\n\x1a\n": "image/png", b"\xff\xd8\xff": "image/jpeg", b"GIF87a": "image/gif", b"GIF89a": "image/gif"}


class HelpError(ValueError):
    pass


def _now():
    return datetime.now().strftime("%Y-%m-%d %H:%M:%S")


def _ensure(conn):
    conn.executescript("""
        CREATE TABLE IF NOT EXISTS help_tips (
            id INTEGER PRIMARY KEY AUTOINCREMENT, title TEXT NOT NULL, body TEXT NOT NULL DEFAULT '',
            page_id TEXT NOT NULL DEFAULT '', created_by TEXT, created_at TEXT, updated_by TEXT, updated_at TEXT,
            removed_by TEXT, removed_at TEXT);
        CREATE TABLE IF NOT EXISTS help_tip_history (
            id INTEGER PRIMARY KEY AUTOINCREMENT, tip_id INTEGER NOT NULL, title TEXT, body TEXT, page_id TEXT,
            changed_by TEXT, changed_at TEXT, action TEXT);
        CREATE TABLE IF NOT EXISTS help_images (
            id INTEGER PRIMARY KEY AUTOINCREMENT, mimetype TEXT NOT NULL, data BLOB NOT NULL,
            added_by TEXT, added_at TEXT);
        CREATE TABLE IF NOT EXISTS help_feedback (
            id INTEGER PRIMARY KEY AUTOINCREMENT, page_id TEXT NOT NULL, helpful INTEGER NOT NULL,
            note TEXT, name TEXT, at TEXT, done_at TEXT, done_by TEXT);
    """)


def _clean(text, limit, field):
    text = str(text or "").replace("\r\n", "\n").strip()
    if len(text) > limit:
        raise HelpError(f"{field} is too long (at most {limit:,} characters).")
    return text


def _page_id(page_id):
    """A Help page's address, like guide/jobs or news/3.10.0. It ends up in links, so nothing else is kept."""
    page_id = _clean(page_id, 80, "Page")
    if page_id and not re.fullmatch(r"[a-z0-9][a-z0-9./-]*", page_id):
        raise HelpError("That isn't a Help page.")
    return page_id


def _name(name):
    name = " ".join(str(name or "").split())[:NAME_MAX]
    if not name:
        raise HelpError("Enter your name.")
    return name


def _row(r):
    return {k: r[k] for k in r.keys()}


# ── Tips ──────────────────────────────────────────────────────────────────────
def list_tips():
    with DB.connect() as conn:
        _ensure(conn)
        rows = conn.execute("SELECT id, title, body, page_id, created_by, created_at, updated_by, updated_at "
                            "FROM help_tips WHERE removed_at IS NULL ORDER BY title COLLATE NOCASE").fetchall()
        conn.commit()
    return [_row(r) for r in rows]


def save_tip(tip_id, title, body, page_id, name):
    title = _clean(title, TITLE_MAX, "Title")
    body = _clean(body, BODY_MAX, "Text")
    page_id = _page_id(page_id)
    name = _name(name)
    if not title:
        raise HelpError("Give the tip a title.")
    if not body:
        raise HelpError("Write something in the tip.")
    now = _now()
    with DB.connect() as conn:
        _ensure(conn)
        if tip_id:
            old = conn.execute("SELECT * FROM help_tips WHERE id=? AND removed_at IS NULL", (tip_id,)).fetchone()
            if not old:
                raise HelpError("That tip is no longer there.")
            conn.execute("INSERT INTO help_tip_history (tip_id, title, body, page_id, changed_by, changed_at, action) "
                         "VALUES (?, ?, ?, ?, ?, ?, 'edit')", (tip_id, old["title"], old["body"], old["page_id"], name, now))
            conn.execute("UPDATE help_tips SET title=?, body=?, page_id=?, updated_by=?, updated_at=? WHERE id=?",
                         (title, body, page_id, name, now, tip_id))
        else:
            tip_id = conn.execute("INSERT INTO help_tips (title, body, page_id, created_by, created_at, updated_by, updated_at) "
                                  "VALUES (?, ?, ?, ?, ?, ?, ?)", (title, body, page_id, name, now, name, now)).lastrowid
        conn.commit()
    return tip_id


def remove_tip(tip_id, name):
    """Hide a tip. It stays in the database and can be put back."""
    name = _name(name)
    with DB.connect() as conn:
        _ensure(conn)
        old = conn.execute("SELECT * FROM help_tips WHERE id=? AND removed_at IS NULL", (tip_id,)).fetchone()
        if not old:
            raise HelpError("That tip is no longer there.")
        now = _now()
        conn.execute("INSERT INTO help_tip_history (tip_id, title, body, page_id, changed_by, changed_at, action) "
                     "VALUES (?, ?, ?, ?, ?, ?, 'remove')", (tip_id, old["title"], old["body"], old["page_id"], name, now))
        conn.execute("UPDATE help_tips SET removed_by=?, removed_at=? WHERE id=?", (name, now, tip_id))
        conn.commit()


def removed_tips():
    with DB.connect() as conn:
        _ensure(conn)
        rows = conn.execute("SELECT id, title, page_id, removed_by, removed_at FROM help_tips "
                            "WHERE removed_at IS NOT NULL ORDER BY removed_at DESC").fetchall()
        conn.commit()
    return [_row(r) for r in rows]


def put_back_tip(tip_id, name):
    name = _name(name)
    with DB.connect() as conn:
        _ensure(conn)
        if not conn.execute("SELECT 1 FROM help_tips WHERE id=? AND removed_at IS NOT NULL", (tip_id,)).fetchone():
            raise HelpError("That tip isn't removed.")
        conn.execute("UPDATE help_tips SET removed_by=NULL, removed_at=NULL, updated_by=?, updated_at=? WHERE id=?",
                     (name, _now(), tip_id))
        conn.commit()


def tip_history(tip_id):
    with DB.connect() as conn:
        _ensure(conn)
        rows = conn.execute("SELECT id, title, body, page_id, changed_by, changed_at, action FROM help_tip_history "
                            "WHERE tip_id=? ORDER BY id DESC", (tip_id,)).fetchall()
        conn.commit()
    return [_row(r) for r in rows]


def restore_version(tip_id, history_id, name):
    """Make an earlier version the current one. The version being replaced is kept too."""
    with DB.connect() as conn:
        _ensure(conn)
        h = conn.execute("SELECT * FROM help_tip_history WHERE id=? AND tip_id=?", (history_id, tip_id)).fetchone()
        conn.commit()
    if not h:
        raise HelpError("That version isn't there.")
    return save_tip(tip_id, h["title"], h["body"], h["page_id"], name)


# ── Photos ────────────────────────────────────────────────────────────────────
def image_type(data):
    for magic, mime in IMAGE_TYPES.items():
        if data.startswith(magic):
            return mime
    if data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        return "image/webp"
    return None


def add_image(data, name):
    name = _name(name)
    if not data:
        raise HelpError("Choose a photo.")
    if len(data) > IMAGE_MAX:
        raise HelpError("The photo is larger than 5 MB.")
    mime = image_type(data)
    if not mime:
        raise HelpError("Use a PNG, JPG, GIF or WEBP photo.")
    with DB.connect() as conn:
        _ensure(conn)
        image_id = conn.execute("INSERT INTO help_images (mimetype, data, added_by, added_at) VALUES (?, ?, ?, ?)",
                                (mime, data, name, _now())).lastrowid
        conn.commit()
    return image_id


def get_image(image_id):
    with DB.connect() as conn:
        _ensure(conn)
        r = conn.execute("SELECT mimetype, data FROM help_images WHERE id=?", (image_id,)).fetchone()
        conn.commit()
    return (r["mimetype"], bytes(r["data"])) if r else None


# ── Did this help? ────────────────────────────────────────────────────────────
def add_feedback(page_id, helpful, note, name):
    page_id = _page_id(page_id)
    if not page_id:
        raise HelpError("Which page?")
    note = _clean(note, NOTE_MAX, "Note")
    name = " ".join(str(name or "").split())[:NAME_MAX]
    with DB.connect() as conn:
        _ensure(conn)
        conn.execute("INSERT INTO help_feedback (page_id, helpful, note, name, at) VALUES (?, ?, ?, ?, ?)",
                     (page_id, 1 if helpful else 0, note, name, _now()))
        conn.commit()


def feedback_summary():
    """Open answers per page, worst first: pages with "no" answers or notes lead."""
    with DB.connect() as conn:
        _ensure(conn)
        rows = conn.execute("SELECT page_id, helpful, note, name, at FROM help_feedback WHERE done_at IS NULL "
                            "ORDER BY id DESC").fetchall()
        conn.commit()
    pages = {}
    for r in rows:
        p = pages.setdefault(r["page_id"], {"page_id": r["page_id"], "yes": 0, "no": 0, "notes": []})
        p["yes" if r["helpful"] else "no"] += 1
        if r["note"]:
            p["notes"].append({"note": r["note"], "name": r["name"] or "", "at": r["at"], "helpful": bool(r["helpful"])})
    return sorted(pages.values(), key=lambda p: (-p["no"], -len(p["notes"]), -p["yes"], p["page_id"]))


def feedback_done(page_id, name):
    """Mark a page's answers as read, e.g. after the page was fixed. They stay in the database."""
    name = _name(name)
    with DB.connect() as conn:
        _ensure(conn)
        conn.execute("UPDATE help_feedback SET done_at=?, done_by=? WHERE page_id=? AND done_at IS NULL",
                     (_now(), name, page_id))
        conn.commit()

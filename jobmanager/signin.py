"""
signin.py — optional sign-in
============================
Nothing in the app needs an account except what is marked with app.require_signin. Accounts are made, reset and
removed on the host PC only (users.bat). Passwords are stored hashed, and a sign-in is a random token in a cookie:
only its SHA-256 is stored, so the database can't be used to sign in.

Kept in the app database. The tables are made with the first account (no migration step). Nothing here commits:
the caller does, as with db.connect().
"""
import hashlib
import secrets
import threading
import time
from datetime import datetime, timedelta

from werkzeug.security import check_password_hash, generate_password_hash

NAME_MAX, PASSWORD_MIN = 40, 8
KEEP_DAYS, SESSION_HOURS = 90, 12
TRIES, PAUSE_SECONDS = 5, 300

_tries = {}                     # (name, address) -> times of the tries that have not signed in
_tries_lock = threading.Lock()


def cookie_name(port) -> str:
    """Browsers share cookies between ports, so without the port the sandbox and the app would replace each other's."""
    return f"jm_signin_{port}"


def init_schema(conn):
    """Also used by the restore tool."""
    conn.execute("""CREATE TABLE IF NOT EXISTS signin_users (
        name TEXT PRIMARY KEY COLLATE NOCASE, password_hash TEXT NOT NULL, created_at TEXT NOT NULL)""")
    conn.execute("""CREATE TABLE IF NOT EXISTS signin_sessions (
        token_hash TEXT PRIMARY KEY, name TEXT NOT NULL COLLATE NOCASE, created_at TEXT NOT NULL, expires_at TEXT NOT NULL)""")


def _made(conn) -> bool:
    """Has an account ever been made in this database? Looking must not make the tables: restore reads "no tables" as
    a PC where accounts were never set up, and then keeps the backup's."""
    return conn.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='signin_users'").fetchone() is not None


def _stamp(when=None) -> str:
    return (when or datetime.now()).strftime("%Y-%m-%d %H:%M:%S")


def _hash(token) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def clean_name(name) -> str:
    return " ".join(str(name or "").split())


def _text(value) -> str:
    """value, or "" when it isn't real text (half a surrogate pair from JSON), which SQLite and hashing can't take."""
    value = str(value or "")
    try:
        value.encode()
    except UnicodeEncodeError:
        return ""
    return value


# ── accounts ─────────────────────────────────────────────────────────────────
def set_password(conn, name, password):
    """Add an account, or give it a new password. Either way whoever was signed in with it is signed out."""
    name = clean_name(name)
    if not name or len(name) > NAME_MAX:
        raise ValueError(f"Give a name of 1 to {NAME_MAX} characters.")
    if len(password or "") < PASSWORD_MIN:
        raise ValueError(f"The password needs {PASSWORD_MIN} characters or more.")
    init_schema(conn)
    conn.execute("""INSERT INTO signin_users (name, password_hash, created_at) VALUES (?, ?, ?)
                    ON CONFLICT(name) DO UPDATE SET password_hash = excluded.password_hash""",
                 (name, generate_password_hash(password), _stamp()))
    conn.execute("DELETE FROM signin_sessions WHERE name=?", (name,))


def remove(conn, name) -> bool:
    """False when there is no such account."""
    if not _made(conn):
        return False
    name = clean_name(name)
    conn.execute("DELETE FROM signin_sessions WHERE name=?", (name,))
    return conn.execute("DELETE FROM signin_users WHERE name=?", (name,)).rowcount > 0


def users(conn) -> list:
    if not _made(conn):
        return []
    return [r[0] for r in conn.execute("SELECT name FROM signin_users ORDER BY name")]


_NO_ACCOUNT = generate_password_hash(secrets.token_hex())


def stored_hash(conn, name):
    """The account's password hash, or None. Read it before check() and hand it to start()."""
    if not _made(conn):
        return None
    row = conn.execute("SELECT password_hash FROM signin_users WHERE name=?", (clean_name(_text(name)),)).fetchone()
    return row[0] if row else None


def check(conn, name, password):
    """The account's name as it is written, or None. An unknown name takes as long as a wrong password."""
    row = None
    if _made(conn):
        row = conn.execute("SELECT name, password_hash FROM signin_users WHERE name=?", (clean_name(_text(name)),)).fetchone()
    right = check_password_hash(row[1] if row else _NO_ACCOUNT, _text(password))
    return row[0] if row and right else None


# ── sign-ins ─────────────────────────────────────────────────────────────────
def start(conn, name, keep, password_hash=None):
    """A new sign-in for name: the token for its cookie. With password_hash (the one that was checked), None when the
    account has been removed or given a new password since, so a reset during a sign-in leaves nobody signed in."""
    token, now = secrets.token_urlsafe(32), datetime.now()
    ends = now + (timedelta(days=KEEP_DAYS) if keep else timedelta(hours=SESSION_HOURS))
    conn.execute("DELETE FROM signin_sessions WHERE expires_at <= ?", (_stamp(now),))
    made = conn.execute("""INSERT INTO signin_sessions (token_hash, name, created_at, expires_at)
                           SELECT ?, name, ?, ? FROM signin_users WHERE name=? AND password_hash=COALESCE(?, password_hash)""",
                        (_hash(token), _stamp(now), _stamp(ends), name, password_hash)).rowcount
    return token if made else None


def who(conn, token):
    """The name signed in with this token, or None."""
    if not token or not _made(conn):
        return None
    row = conn.execute("""SELECT u.name FROM signin_sessions s JOIN signin_users u ON u.name = s.name
                          WHERE s.token_hash=? AND s.expires_at > ?""", (_hash(token), _stamp())).fetchone()
    return row[0] if row else None


def end(conn, token):
    if token and _made(conn):
        conn.execute("DELETE FROM signin_sessions WHERE token_hash=?", (_hash(token),))


# ── pause after wrong tries ──────────────────────────────────────────────────
def allow_try(name, address) -> bool:
    """Count a try before the password is looked at, so tries sent together can't all get through. False: paused.
    After TRIES of them without success, this name from this address waits PAUSE_SECONDS. Kept in memory."""
    now = time.monotonic()
    key = (clean_name(name)[:NAME_MAX].lower(), address)
    with _tries_lock:
        for old in [k for k, times in _tries.items() if now - times[-1] >= PAUSE_SECONDS]:
            del _tries[old]
        times = _tries.setdefault(key, [])
        if len(times) >= TRIES:
            return False
        times.append(now)
        return True


def signed_in_ok(name, address):
    """The password was right: start counting again."""
    with _tries_lock:
        _tries.pop((clean_name(name)[:NAME_MAX].lower(), address), None)

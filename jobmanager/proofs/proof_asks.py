"""
proof_asks.py: what the customer asked to have changed on a proof
=================================================================
One row in proof_asks per change. A row belongs to the proof, and names the version the customer was looking at.
While filed_id is empty the row is on the list beside the builder: done_at says it is ticked off. Making the PDF closes
the ticked rows with that version. A row left open stays on the list for the next one, until a later version is
approved: the customer is then happy without it.

Never printed on the proof. The table is made at every start, so it takes no database version number.
"""
import re

MOST, LONGEST = 50, 500
_BULLET = re.compile(r"^(?:>+\s*)*(?:(?:[-*•·–—]|\(?\d{1,2}[.)])(?:\s+|$))?")


def init_schema(conn):
    """Also used by the restore tool, so a backup made before this existed gets the table too."""
    conn.execute("""CREATE TABLE IF NOT EXISTS proof_asks (
        id INTEGER PRIMARY KEY AUTOINCREMENT, proof_id INTEGER NOT NULL, version_id INTEGER NOT NULL, body TEXT NOT NULL,
        added_by TEXT, added_at TEXT NOT NULL, done_by TEXT, done_at TEXT, filed_id INTEGER)""")
    conn.execute("CREATE INDEX IF NOT EXISTS ix_asks_proof ON proof_asks(proof_id)")


def lines(text):
    """One change per line, without the bullet or number an email had in front of it."""
    out = (_BULLET.sub("", " ".join(x.split())) for x in str(text or "").splitlines())
    return [x for x in out if x]


def of_proof(conn, proof_id):
    """Every change ever asked for on this proof, oldest first, with the version numbers."""
    return [dict(r) for r in conn.execute("""SELECT a.*, v.n AS n, f.n AS filed_n FROM proof_asks a
        LEFT JOIN proof_versions v ON v.id=a.version_id LEFT JOIN proof_versions f ON f.id=a.filed_id
        WHERE a.proof_id=? ORDER BY a.id""", (proof_id,))]


def current(conn, proof_id):
    """The list beside the builder."""
    return [r for r in of_proof(conn, proof_id) if not r["filed_id"]]


def add(conn, proof_id, version_id, new, who, ts):
    conn.executemany("INSERT INTO proof_asks (proof_id, version_id, body, added_by, added_at) VALUES (?,?,?,?,?)",
                     [(proof_id, version_id, b, who, ts) for b in new])


def tick(conn, proof_id, ticks, who, ts):
    """ticks: {row id: done or not}. A row that is closed, gone or another proof's is left alone. One that is ticked
    already keeps who ticked it. Returns how many changed."""
    n = 0
    for k, done in ticks.items():
        n += conn.execute("""UPDATE proof_asks SET done_at=?, done_by=? WHERE id=? AND proof_id=? AND filed_id IS NULL
                             AND (done_at IS NOT NULL) != ?""", (ts if done else None, who if done else None, int(k), proof_id, done)).rowcount
    return n


def reopen(conn, proof_id):
    """The draft these were ticked off in is gone, so they still have to be done."""
    conn.execute("UPDATE proof_asks SET done_at=NULL, done_by=NULL WHERE proof_id=? AND filed_id IS NULL", (proof_id,))


def filed(conn, proof_id, version_id):
    conn.execute("UPDATE proof_asks SET filed_id=? WHERE proof_id=? AND filed_id IS NULL AND done_at IS NOT NULL", (version_id, proof_id))


def approved(conn, proof_id, version_id, n):
    """Changes asked for on an earlier version than the one approved need no more work. They stay marked as not done."""
    conn.execute("""UPDATE proof_asks SET filed_id=?, done_at=NULL, done_by=NULL WHERE proof_id=? AND filed_id IS NULL
                    AND version_id IN (SELECT id FROM proof_versions WHERE proof_id=? AND n < ?)""", (version_id, proof_id, proof_id, n))


def unapproved(conn, version_id):
    conn.execute("UPDATE proof_asks SET filed_id=NULL WHERE filed_id=? AND done_at IS NULL", (version_id,))

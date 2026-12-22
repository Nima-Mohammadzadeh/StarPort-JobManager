"""reprints.py: the tables for rewind marks and reprints, rewinder names and the database ID."""
import sqlite3
import uuid

import pytest


def _request(c, job_id, who, status="draft"):
    return c.execute("INSERT INTO reprint_requests (job_id, status, created_by, created_at) VALUES (?,?,?,?)",
                     (job_id, status, who, "2026-12-22 10:00:00")).lastrowid


def _db_id(c):
    return c.execute("SELECT value FROM _meta WHERE key='db_id'").fetchone()[0]


def test_schema(jm):
    job = jm.job(1)["job"]
    with jm.db.connect() as c:
        assert c.execute("PRAGMA user_version").fetchone()[0] == 13
        assert {"rewound_at", "rewound_by"} <= {r[1] for r in c.execute("PRAGMA table_info(job_rolls)")}
        rid = _request(c, job["id"], "Dana")
        c.execute("INSERT INTO reprint_items (request_id, uid, roll_number, serial_from, serial_to, marked_by, marked_at) "
                  "VALUES (?, 'u1', 1, 5, 5, 'Dana', '2026-12-22 10:00:00')", (rid,))
        assert c.execute("SELECT seq, rev FROM reprint_requests").fetchone()[:] == (None, 0)
        c.execute("DELETE FROM jobs WHERE id=?", (job["id"],))
        assert c.execute("SELECT COUNT(*) FROM reprint_requests").fetchone()[0] == 0
        assert c.execute("SELECT COUNT(*) FROM reprint_items").fetchone()[0] == 0


def test_one_draft_per_rewinder(jm):
    job = jm.job(1)["job"]
    with jm.db.connect() as c:
        _request(c, job["id"], "Dana")
        with pytest.raises(sqlite3.IntegrityError):
            _request(c, job["id"], "DANA")
        _request(c, job["id"], "Dan")                     # another rewinder
        _request(c, job["id"], "Dana", status="ready")    # sent requests don't count


def test_db_id_survives(jm):
    with jm.db.connect() as c:
        first = _db_id(c)
        assert str(uuid.UUID(first)) == first
        jm.migrations._v13_reprints(c)
        jm.migrations._v13_reprints(c)
        assert _db_id(c) == first


def test_rewinder_names(jm):
    client = jm.app.app.test_client()
    client.post("/api/settings", json={"encoders": "Sam"})
    assert client.post("/api/settings", json={"rewinders": "Dana\n dana ,Lee"}).status_code == 200
    with jm.db.connect() as c:
        db_id = _db_id(c)
    assert client.get("/api/rewind/config").get_json() == {"rewinders": ["Dana", "Lee"], "db_id": db_id}
    assert jm.app.get_settings()["encoders"] == "Sam"

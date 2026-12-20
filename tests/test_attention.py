"""Needs attention list on the Jobs screen (attention.py)."""


def test_migration_adds_proof_status_and_hidden_table(jm):
    conn = jm.app.get_db()
    cols = [r[1] for r in conn.execute("PRAGMA table_info(jobs)")]
    assert "proof_status" in cols
    hcols = [r[1] for r in conn.execute("PRAGMA table_info(attention_hidden)")]
    assert hcols == ["key", "until", "facts", "hidden_by", "hidden_at"]
    assert conn.execute("PRAGMA user_version").fetchone()[0] == jm.migrations.LATEST == 5

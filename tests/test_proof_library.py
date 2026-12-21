"""Proofs library (proof_library.py)."""
import os


def test_migration_adds_proof_tables(jm):
    conn = jm.app.get_db()
    cols = lambda t: [r[1] for r in conn.execute(f"PRAGMA table_info({t})")]
    assert cols("proofs") == ["id", "customer", "kind", "item", "description", "client_item_code", "label_size",
                              "width", "height", "inlay", "created_at", "updated_at"]
    assert cols("proof_versions") == ["id", "proof_id", "n", "pf_number", "state", "source", "pdf_path", "sha256",
                                      "spec", "proof_date", "notes", "approved_by", "approved_on", "approval_ref",
                                      "made_by", "created_at", "superseded_at"]
    assert cols("proof_log") == ["id", "ts", "proof_id", "version_id", "kind", "actor", "detail"]
    assert conn.execute("PRAGMA user_version").fetchone()[0] == jm.migrations.LATEST == 6


def test_proof_root_defaults_beside_the_registry(jm):
    assert jm.config.PROOF_ROOT == os.path.dirname(os.path.dirname(jm.config.PROOF_REGISTRY))

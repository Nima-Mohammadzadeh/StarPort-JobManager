"""A job remembers which proof version it got, and is told when that is no longer the approved one (job_proof.py)."""
import os

import pytest

from test_job_proofs import AGAIN, add, api, attention, line, ok, row, version  # noqa: F401  (api is a fixture)
from test_proofs import _job, _pdf, _registry, _row, lib  # noqa: F401


def make(jm, n=1):
    res, code = _job(jm, n, jm.upc(n))
    assert code == 201, res
    return res["job"]["id"]


def proof(api, jid):
    return api.get(f"/api/jobs/{jid}").get_json()["job"]["proof"]


def newer(api, p):
    v = version(api, p["proof_id"])
    ok(api, v["version_id"])
    return v


def start(jm, jid):
    with jm.db.connect() as c:
        c.execute("UPDATE jobs SET ready_state='passed', status='In Progress' WHERE id=?", (jid,)); c.commit()


def keep(api, jid, who="Sam"):
    return api.post(f"/api/jobs/{jid}/proof/keep", json={"operator": who})


def test_a_new_job_remembers_its_version(jm, lib, api):  # noqa: F811
    p = add(api, jm.upc(1)); jid = make(jm)
    assert row(jm, jid)["proof_pf"] == p["pf_number"] and row(jm, jid)["proof_at"]
    got = proof(api, jid)
    assert (got["state"], got["n"], got["stale"]) == ("current", 1, False)


def test_a_newer_version_waiting_changes_nothing_yet(jm, lib, api):  # noqa: F811
    p = add(api, jm.upc(1)); jid = make(jm); version(api, p["proof_id"])
    assert not proof(api, jid)["stale"] and "v2 is waiting for approval" in proof(api, jid)["text"] and line(api, jid)["done"]


def test_a_newer_approved_version_opens_the_check_until_it_is_fetched(jm, lib, api):  # noqa: F811
    p = add(api, jm.upc(1)); jid = make(jm); v2 = newer(api, p)
    got = proof(api, jid)
    assert got["state"] == "outdated" and got["stale"] and "v1" in got["text"] and "v2" in got["text"]
    assert not line(api, jid)["done"] and "v2" in line(api, jid)["detail"]
    r = api.patch(f"/api/jobs/{jid}", json={"status": "In Progress"})
    assert r.status_code == 409 and "Approved proof" in r.get_json()["error"]
    a, = attention(api)
    assert a["action"] == {"type": "getproof"} and "approved" in a["text"]
    r = api.post(f"/api/jobs/{jid}/proof").get_json()
    assert r["proof_id"] == v2["pf_number"] and any("older proof" in w for w in r["warnings"])
    assert proof(api, jid)["state"] == "current" and line(api, jid)["done"] and attention(api) == []


def test_undoing_the_approval_opens_the_check_and_approving_again_closes_it(jm, lib, api):  # noqa: F811
    p = add(api, jm.upc(1)); jid = make(jm)
    api.post(f"/api/proofs/versions/{p['version_id']}/unapprove")
    assert proof(api, jid)["state"] == "unapproved" and not line(api, jid)["done"]
    assert attention(api)[0]["action"] == {"type": "open"}
    ok(api, p["version_id"])
    assert proof(api, jid)["state"] == "current" and line(api, jid)["done"] and attention(api) == []


def test_undoing_the_newer_approval_makes_the_old_one_current_again(jm, lib, api):  # noqa: F811
    p = add(api, jm.upc(1)); jid = make(jm); v2 = newer(api, p)
    api.post(f"/api/proofs/versions/{v2['version_id']}/unapprove")
    assert proof(api, jid)["state"] == "current" and line(api, jid)["done"]


def test_keeping_the_older_proof_lasts_until_the_next_change(jm, lib, api):  # noqa: F811
    p = add(api, jm.upc(1)); jid = make(jm); newer(api, p)
    assert keep(api, jid).status_code == 200
    got = proof(api, jid)
    assert got["state"] == "outdated" and got["kept"] and not got["stale"]
    assert line(api, jid)["done"] and line(api, jid)["by"] == "Sam" and attention(api) == []
    newer(api, p)
    assert proof(api, jid)["stale"] and not line(api, jid)["done"] and len(attention(api)) == 1


def test_the_checklist_can_keep_it_too_and_undo(jm, lib, api):  # noqa: F811
    p = add(api, jm.upc(1)); jid = make(jm); newer(api, p)
    options = line(api, jid)["options"]
    assert options == ["The job's proof is right", "No proof needed"]
    tick = lambda **k: api.post(f"/api/jobs/{jid}/ready", json={"line": "proof", "operator": "Sam", **k})
    assert tick(answer=options[0]).status_code == 200 and not proof(api, jid)["stale"]
    assert tick(done=False).status_code == 200 and proof(api, jid)["stale"] and not line(api, jid)["done"]


def test_a_hand_tick_from_before_does_not_cover_a_change(jm, lib, api):  # noqa: F811
    jid = make(jm)
    api.post(f"/api/jobs/{jid}/ready", json={"line": "proof", "operator": "Sam", "answer": "No proof needed"})
    p = add(api, jm.upc(1)); assert api.post(f"/api/jobs/{jid}/proof").status_code == 200
    newer(api, p)
    assert not line(api, jid)["done"]


def test_a_running_job_is_warned_but_not_stopped(jm, lib, api):  # noqa: F811
    p = add(api, jm.upc(1)); jid = make(jm); start(jm, jid); newer(api, p)
    assert proof(api, jid)["stale"] and len(attention(api)) == 1
    assert api.get(f"/api/rewind/jobs/{jid}").get_json()["job"]["proof"]["stale"]
    assert api.post(f"/api/jobs/{jid}/rolls/1", json={"status": "running", "operator": "Sam"}).status_code == 200
    assert keep(api, jid).status_code == 200 and not proof(api, jid)["stale"] and attention(api) == []


@pytest.mark.parametrize("sql", ["status='Complete'", "status='Cancelled'", "archived_at='2026-12-22 10:00:00'"])
def test_a_finished_job_keeps_the_record_without_a_warning(jm, lib, api, sql):  # noqa: F811
    p = add(api, jm.upc(1)); jid = make(jm); start(jm, jid)
    with jm.db.connect() as c:
        c.execute(f"UPDATE jobs SET {sql} WHERE id=?", (jid,)); c.commit()
    newer(api, p)
    got = proof(api, jid)
    assert not got["stale"] and got["n"] == 1 and got["pf"] == p["pf_number"] and attention(api) == []


def test_keep_needs_a_name_and_something_to_keep(jm, lib, api):  # noqa: F811
    p = add(api, jm.upc(1)); jid = make(jm)
    assert keep(api, jid).status_code == 409
    newer(api, p)
    assert keep(api, jid, "").status_code == 400 and keep(api, 999).status_code == 404


def test_an_excel_proof_is_outdated_once_job_manager_approves_one(jm, lib, api):  # noqa: F811
    pdf = str(lib.dir / "xl.pdf"); sha = _pdf(pdf)
    _registry(lib.reg, [_row("PF-XL", "Acme", jm.upc(1), pdf, sha)])
    jid = make(jm)
    assert row(jm, jid)["proof_pf"] == "PF-XL" and proof(api, jid)["state"] == "current"
    add(api, jm.upc(1), on="2026-12-20")
    assert proof(api, jid)["state"] == "outdated"


def test_another_customers_proof_gives_way_to_this_customers_own(jm, lib, api):  # noqa: F811
    add(api, jm.upc(1), customer="Other Co"); jid = make(jm)
    assert proof(api, jid)["state"] == "mismatch"
    add(api, jm.upc(1))
    assert proof(api, jid)["state"] == "outdated"


def test_a_job_without_a_proof_has_no_version(jm, lib, api):  # noqa: F811
    assert proof(api, make(jm)) is None


def test_the_version_is_logged_with_printing_off(jm, lib, api, monkeypatch):  # noqa: F811
    monkeypatch.setattr(jm.app, "PROOF_AUTO_PRINT", False)
    p = add(api, jm.upc(1)); jid = make(jm)
    with jm.db.connect() as c:
        assert p["pf_number"] in c.execute("SELECT message FROM activity WHERE job_id=? AND kind='proof'", (jid,)).fetchone()[0]


def _forget(jm, jid, log=True):
    """The job as an older Job Manager left it."""
    with jm.db.connect() as c:
        c.execute("UPDATE jobs SET proof_pf=NULL, proof_at=NULL WHERE id=?", (jid,))
        if not log:
            c.execute("DELETE FROM activity WHERE kind='proof'")
        c.commit()


def test_the_update_fills_in_older_jobs_from_their_history(jm, lib, api):  # noqa: F811
    p = add(api, jm.upc(1)); jid = make(jm); newer(api, p); _forget(jm, jid)
    with jm.db.connect() as c:
        jm.migrations._v11_job_proof(c); c.commit()
    assert row(jm, jid)["proof_pf"] == p["pf_number"] and proof(api, jid)["state"] == "outdated"


def test_without_history_the_file_in_the_job_folder_says(jm, lib, api):  # noqa: F811
    p = add(api, jm.upc(1)); jid = make(jm); _forget(jm, jid, log=False)
    assert proof(api, jid)["pf"] == p["pf_number"] and row(jm, jid)["proof_pf"] == p["pf_number"]


def test_two_proofs_in_the_folder_are_not_guessed_between(jm, lib, api):  # noqa: F811
    add(api, jm.upc(1)); jid = make(jm); _forget(jm, jid, log=False)
    open(os.path.join(row(jm, jid)["folder_path"], "Proof", "Acme - PF-0123456789ABCDEF - 2026-01-01.pdf"), "wb").write(AGAIN)
    got = proof(api, jid)
    assert got["state"] == "unknown" and not got["stale"] and line(api, jid)["done"]

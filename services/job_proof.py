"""
A job's status follows its proof.

A new UPC job whose proof is approved starts Pending. One whose proof waits for customer approval, or that has no
approved proof, starts On Hold with a system note. A job held that way (activity kind "proof_hold", with no status
change by a person since) moves to Pending by itself once an approved proof is found. Holds set by a person are
never touched. [proofs] hold_jobs = 0 turns all of this off.
"""
import os
import threading
import time

from config import PROOF_HOLD_JOBS
import db as DB
import proof_engine as PROOF_ENGINE
import proofs as PROOFS
from safe import explain
from services.common import job_label, log_activity, now_str


SYSTEM_AUTHOR = "System"
PROOF_STATE_TEXT = {"approved": "approved", "on_hold": "waiting for customer approval", "missing": "not found"}


def link_proof(s, result):
    """After the job is saved (201): add it to the Proof Library's job list, so the job number or ticket finds its proof
    there. A warning at most; the job is already made."""
    body, code = result
    if code != 201:
        return
    p = getattr(s, "proof", None)
    warn = PROOFS.link_job(s.job_number, s.ticket, p["proof_id"] if p and p["found"] else None,
                           s.upc, s.customer, s.label_size)
    if warn:
        body["warnings"].append(warn)


def proof_check(job_number=None, ticket=None, upc=None, customer=None, size=None, title=None, registry_hit=None):
    """{"state": approved | on_hold | missing | unknown, "proof_id", "hold_id", "message"} for a job (or a job being
    entered). Uses the Proofs tab when it runs; otherwise the registry workbook. Never raises."""
    out = {"state": "unknown", "proof_id": None, "hold_id": None, "message": ""}
    if PROOF_ENGINE.enabled():
        d = PROOF_ENGINE.job_status(job_number, ticket, upc, customer, size, title)
        if d.get("state") in ("approved", "on_hold", "missing"):
            out["state"] = d["state"]
            out["proof_id"] = (d.get("proofs") or [{}])[0].get("id")
            out["hold_id"] = (d.get("holds") or [{}])[0].get("id")
            return out
        out["message"] = d.get("message") or ""
    if registry_hit is None and upc:
        try:
            if PROOFS.PROOF_REGISTRY and os.path.isfile(PROOFS.PROOF_REGISTRY):
                registry_hit = PROOFS.find(upc, customer)["proof"]
                registry_hit = registry_hit["id"] if registry_hit else False
        except Exception as e:                                   # noqa: BLE001
            print(f"  [PROOF] proof registry could not be read: {e}")
            out["message"] = "The proof registry could not be read. See the Job Manager window on the host."
    if registry_hit:
        out.update(state="approved", proof_id=registry_hit)
    elif registry_hit is False:
        out["state"] = "missing"
    return out


def _system_note(conn, job_id, body, important=False):
    conn.execute("INSERT INTO job_notes (job_id, roll_number, author, body, important, created_at) VALUES (?,?,?,?,?,?)",
                 (job_id, None, SYSTEM_AUTHOR, body, 1 if important else 0, now_str()))


def _hold_note(c):
    if c["state"] == "on_hold":
        why = (f"its proof{(' ' + c['hold_id']) if c['hold_id'] else ''} is waiting for customer approval")
    else:
        why = "no approved proof was found for this UPC"
    return (f"Placed On Hold: {why}. The job moves to Pending by itself once the proof is approved "
            "in the Proofs tab. To run it anyway, change the status by hand.")


def proof_sets_status(s, result):
    """After the job is saved (201): set its starting status from its proof, with a system note saying why."""
    body, code = result
    if code != 201 or not PROOF_HOLD_JOBS or s.kind != "standard" or not s.upc:
        return
    p = getattr(s, "proof", None)
    c = proof_check(s.job_number, s.ticket, s.upc, s.customer, s.label_size, s.title,
                    registry_hit=(p["proof_id"] if p and p["found"] else None))
    if c["state"] == "unknown" and not c["message"]:
        return                                                   # no proof library on this PC: as before, quietly nothing
    body["proof_check"] = c
    try:
        with DB.connect() as conn:
            if c["state"] == "approved":
                _system_note(conn, s.job_id, f"Starts Pending: proof {c['proof_id'] or ''} is approved.".replace("  ", " "))
            elif c["state"] in ("on_hold", "missing"):
                conn.execute("UPDATE jobs SET status='On Hold', updated_at=? WHERE id=?", (now_str(), s.job_id))
                _system_note(conn, s.job_id, _hold_note(c), important=True)
                log_activity(conn, "proof_hold", s.job_id, f"{s.customer} {s.ticket or s.job_number} put On Hold: proof "
                             + PROOF_STATE_TEXT[c["state"]], SYSTEM_AUTHOR)
                body["job"]["status"] = "On Hold"
            else:
                _system_note(conn, s.job_id, "Starts Pending: the proof status could not be checked"
                             + (f" ({c['message']})" if c["message"] else "") + ". Check the proof before encoding.")
            conn.commit()
    except Exception as e:                                       # noqa: BLE001
        body["warnings"].append(f"The job's status could not be set from its proof: {explain(e)}")


def proof_held(conn, job_id):
    """Was this job put On Hold by the proof check, with no status change by a person since?"""
    r = conn.execute("SELECT kind FROM activity WHERE job_id=? AND kind IN ('status','proof_hold','proof_release') "
                     "ORDER BY id DESC LIMIT 1", (job_id,)).fetchone()
    return bool(r and r["kind"] == "proof_hold")


def release_proof_holds(job_id=None):
    """Move jobs held for their proof to Pending (In Progress if a roll was started) once the proof is approved. Returns the job numbers moved."""
    if not PROOF_HOLD_JOBS:
        return []
    with DB.connect() as conn:
        q = "SELECT * FROM jobs WHERE status='On Hold' AND archived_at IS NULL" + (" AND id=?" if job_id else "")
        jobs = [dict(r) for r in conn.execute(q, (job_id,) if job_id else ())]
        jobs = [j for j in jobs if proof_held(conn, j["id"])]
    moved = []
    for j in jobs:
        c = proof_check(j["job_number"], j.get("job_ticket"), j.get("upc"), j.get("customer"), j.get("label_size"), j.get("title"))
        if c["state"] != "approved":
            continue
        with DB.connect() as conn:
            conn.execute("BEGIN IMMEDIATE")
            row = conn.execute("SELECT status FROM jobs WHERE id=?", (j["id"],)).fetchone()
            if not row or row["status"] != "On Hold" or not proof_held(conn, j["id"]):
                conn.rollback()
                continue
            started = conn.execute("SELECT 1 FROM job_rolls WHERE job_id=? AND status!='pending' LIMIT 1", (j["id"],)).fetchone()
            to = "In Progress" if started else "Pending"         # rolls may have been run while the job was held
            conn.execute("UPDATE jobs SET status=?, updated_at=? WHERE id=?", (to, now_str(), j["id"]))
            _system_note(conn, j["id"], f"Moved to {to}: proof {c['proof_id'] or ''} is now approved.".replace("  ", " "))
            log_activity(conn, "proof_release", j["id"], f"{job_label(j)} moved to {to}: proof approved", SYSTEM_AUTHOR)
            conn.commit()
        moved.append(j["job_number"])
    return moved


def start_proof_watch():
    def run():
        while True:
            time.sleep(60)
            try:
                moved = release_proof_holds()
                if moved:
                    print(f"  [PROOF] proof approved, hold ended: {', '.join(moved)}")
            except Exception as e:                               # noqa: BLE001
                print(f"  [PROOF] proof check failed: {e}")
    threading.Thread(target=run, daemon=True, name="proof-watch").start()

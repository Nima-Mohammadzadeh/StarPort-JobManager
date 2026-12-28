"""
job_proof.py: which proof a job got, and whether it is still the approved one
============================================================================
jobs.proof_pf is the number of the proof version copied into the job and proof_at when. Whether that version is out of
date is never stored: it is compared with the Proofs screen each time, so approving or undoing there shows at once.

jobs.proof_kept is set when someone decides the job's proof is right anyway. It names what it was compared with, so the
next change asks again.

jobs.proof_facts is what the proof said when it was copied: customer, item, size, inlay, and whether the PDF had been altered.
A proof that clearly doesn't fit the job (another customer, UPC, size or inlay) or was altered is left for someone to confirm.
Jobs from before this was saved are not compared. Only open jobs are warned; a finished one just keeps the record of what it ran with.
"""
import json
import os
import re

from jobmanager.proofs import proof_library as PLIB

OPTIONS = ["The job's proof is right", "No proof needed"]       # how the checklist line is closed when view() finds something
_LOGGED = re.compile(r"\bproof (PF-\S+) copied to the job", re.I)
_IN_NAME = re.compile(r"\bPF-[0-9A-Za-z]+")


ASK = ("outdated", "unapproved", "mismatch")                   # states that need someone's answer


def init_schema(conn):
    """Also used by the restore tool. Fills in jobs from before this existed out of their activity log."""
    have = {r[1] for r in conn.execute("PRAGMA table_info(jobs)")}
    for col in ("proof_pf", "proof_at", "proof_kept"):
        if col not in have:
            conn.execute(f"ALTER TABLE jobs ADD COLUMN {col} TEXT")
    found = {}
    for job_id, ts, message in conn.execute("""SELECT a.job_id, a.ts, a.message FROM activity a JOIN jobs j ON j.id=a.job_id
            WHERE a.kind='proof' AND j.proof_pf IS NULL AND j.proof_status IN ('found','revising') ORDER BY a.id"""):
        m = _LOGGED.search(message or "")
        if m:
            found[job_id] = (m[1], ts, job_id)                  # the last one copied is the one it has
    conn.executemany("UPDATE jobs SET proof_pf=?, proof_at=? WHERE id=?", list(found.values()))


def from_folder(conn, job):
    """A job with a proof but no history: the PDF's name in its Proof folder says which, when there is only one. True if saved."""
    if job.get("proof_pf") or job.get("proof_status") not in ("found", "revising") or not job.get("folder_path"):
        return False
    try:
        names = os.listdir(os.path.join(job["folder_path"], "Proof"))
    except OSError:
        return False
    pfs = {m[0] for n in names if n.lower().endswith(".pdf") and (m := _IN_NAME.search(n))}
    if len(pfs) != 1:
        return False
    job.update(proof_pf=pfs.pop(), proof_at=job["created_at"])
    conn.execute("UPDATE jobs SET proof_pf=?, proof_at=? WHERE id=? AND proof_pf IS NULL", (job["proof_pf"], job["proof_at"], job["id"]))
    return True


def _own_since(conn, job, pf):
    """This customer's own proof for the UPC, approved after the job got one from the old workbook or another customer.
    A proof a person chose for the job stays."""
    if job.get("proof_id"):
        return None
    for p in PLIB.by_upc(conn).get(PLIB.upc_key(job["upc"]), []):
        a = p["approved"]
        if a and a["pf_number"] != pf and PLIB.same_customer(p, job["customer"]) and conn.execute(
                "SELECT 1 FROM proof_log l JOIN proof_versions v ON v.id=l.version_id WHERE v.pf_number=? AND l.kind='approved' AND l.ts >= ?",
                (a["pf_number"], job["proof_at"] or "")).fetchone():
            return a["pf_number"]
    return None


def _differences(conn, job, v, waiting):
    """In what ways the proof doesn't fit the job, in words. The Proofs screen's details count, unless a newer version is
    waiting: they may already be that one's, so then it is what the proof said when it was copied."""
    if not job.get("proof_facts"):
        return []
    f = json.loads(job["proof_facts"])
    if v and not waiting:
        p = conn.execute("SELECT * FROM proofs WHERE id=?", (v["proof_id"],)).fetchone()
        f.update(customer=p["customer"], item=p["item"], size=p["label_size"], inlay=p["inlay"])
    out = []
    if not PLIB.customers_fit(f["customer"], job["customer"]):
        out.append(f"The proof is for {f['customer']}, the job is for {job['customer']}")
    if job.get("upc") and (PLIB.upc_key(f["item"]) or f["item"]) != (PLIB.upc_key(job["upc"]) or job["upc"]):
        out.append(f"The proof is for {f['item']}, the job is for UPC {job['upc']}")
    if not PLIB.sizes_fit(f["size"], job.get("label_size")):
        out.append(f"The proof's size is {PLIB.shown_size(f['size'])}, the job's is {job['label_size']}")
    if not PLIB.inlays_fit(f["inlay"], job.get("inlay_type")):
        out.append(f"The proof's inlay is {f['inlay']}, the job's is {job['inlay_type']}")
    if f["altered"]:
        out.append("The PDF was changed after it was saved with the proof")
    return out


def view(conn, job):
    """The job's proof as the pages show it, or None for a job that never got one.
    state: current, outdated (another is approved), unapproved (its approval was undone), mismatch (it doesn't clearly fit the
    job) or unknown (which one isn't recorded).
    stale: an open job whose proof is outdated, unapproved or a mismatch, and nobody has said it is right."""
    pf = job.get("proof_pf")
    if not pf:
        if job.get("upc") and job.get("proof_status") in ("found", "revising"):
            return {"state": "unknown", "pf": None, "n": None, "proof_id": None, "version_id": None, "waiting": False,
                    "kept": False, "stale": False, "title": "", "text": "Proof version not recorded", "now": None}
        return None
    v = conn.execute("SELECT v.*, p.customer FROM proof_versions v JOIN proofs p ON p.id=v.proof_id WHERE v.pf_number=?", (pf,)).fetchone()
    has, state, now, waiting = f"v{v['n']}" if v else pf, "current", None, None
    title = text = ""
    if v:
        best = conn.execute("SELECT n, pf_number FROM proof_versions WHERE proof_id=? AND state='approved' ORDER BY n DESC LIMIT 1",
                            (v["proof_id"],)).fetchone()
        waiting = conn.execute("SELECT MAX(n) FROM proof_versions WHERE proof_id=? AND state='awaiting' AND n>?",
                               (v["proof_id"], v["n"])).fetchone()[0]
        if best and best["pf_number"] != pf:
            state, now = "outdated", best["pf_number"]
            title, text = "This job has an outdated proof", f"The job has {has}, but v{best['n']} is approved now"
        elif not best:
            replaced = v["state"] == "superseded" and conn.execute("SELECT 1 FROM proofs WHERE replaces_id=?", (v["proof_id"],)).fetchone()
            state, title = "unapproved", "This job's proof is no longer approved"
            text = f"The job has {has}, and " + ("another proof has replaced it" if replaced else "its approval was undone")
    if state == "current" and not (v and PLIB.same_customer(v, job["customer"])):
        now = _own_since(conn, job, pf)
        if now:
            state, title = "outdated", "This job has an outdated proof"
            text = f"The job has {pf}, but {now} is approved for this customer now"
    is_open = job["status"] in ("Pending", "In Progress", "On Hold") and not job.get("archived_at")
    if state == "current" and (wrong := _differences(conn, job, v, waiting)):
        text = f"{has}. " + ". ".join(wrong)
        if is_open or job.get("proof_kept") == f"{pf}>{text}":      # a finished job that nobody was asked about just shows its version
            state, title, now = "mismatch", "Check that this job has the right proof", text
    if state == "current":
        text = has + (f". v{waiting} is waiting for approval" if waiting else "")
    kept = state != "current" and job.get("proof_kept") == f"{pf}>{now or state}"
    return {"state": state, "pf": pf, "n": v["n"] if v else None, "proof_id": v["proof_id"] if v else None,
            "version_id": v["id"] if v else None, "waiting": bool(waiting), "kept": kept,
            "stale": state != "current" and is_open and not kept, "title": title, "text": text, "now": now}


def got(conn, job_id, p, now):
    """This version's PDF was just copied into the job. p is what proofs.attach returned."""
    conn.execute("UPDATE jobs SET proof_pf=?, proof_at=?, proof_kept=NULL, proof_facts=? WHERE id=?",
                 (p["proof_id"], now, json.dumps(p["facts"]) if p.get("facts") else None, job_id))


def keep(conn, job):
    """Someone says the job's proof is right as it is. Returns the words for the activity log, or None when nothing is wrong with it."""
    p = view(conn, job)
    if not p or not p["stale"]:
        return None
    conn.execute("UPDATE jobs SET proof_kept=? WHERE id=?", (f"{p['pf']}>{p['now'] or p['state']}", job["id"]))
    return f"kept its proof. {p['text']}"


def unkeep(conn, job):
    conn.execute("UPDATE jobs SET proof_kept=NULL WHERE id=?", (job["id"],))

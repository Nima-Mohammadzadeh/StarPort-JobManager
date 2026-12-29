"""
proof_jobs.py: which proof belongs to a job
===========================================
A job with a UPC takes the proof with the same UPC (proofs.py). Any job can also have one chosen by a person, kept in
jobs.proof_id; that is how a job with no UPC gets its proof. The choice is remembered for the customer and item code.
"""
import json
import os
import re

from jobmanager import customer_names as NAMES
from jobmanager.proofs import proof_library as PLIB
from jobmanager.proofs import proof_renewals as RENEW
from jobmanager.proofs import proofs as PROOFS
from jobmanager.proof_todo import job_facts


def exists(conn, proof_id):
    return conn.execute("SELECT 1 FROM proofs WHERE id=?", (proof_id,)).fetchone() is not None


def remembered(conn, customer, part):
    """The proof for a job with no UPC: the one last chosen for this customer and item code, else this customer's only
    approved proof with that item or client code. None when there is nothing sure to offer."""
    code = str(part or "").strip().lower()
    if not str(customer or "").strip() or not code:
        return None
    who = json.dumps([n.strip().lower() for n in NAMES.spellings(customer)])
    r = conn.execute("""SELECT j.proof_id FROM jobs j JOIN proofs p ON p.id=j.proof_id
                         WHERE lower(j.customer) IN (SELECT value FROM json_each(?)) AND lower(j.part_number)=? AND COALESCE(j.upc,'')=''
                           AND EXISTS (SELECT 1 FROM proof_versions v WHERE v.proof_id=p.id AND v.state != 'superseded') ORDER BY j.id DESC LIMIT 1""", (who, code)).fetchone()
    if r:
        return r[0]
    rows = conn.execute("""SELECT id FROM proofs p WHERE lower(customer) IN (SELECT value FROM json_each(?)) AND (lower(item)=? OR lower(client_item_code)=?)
                            AND EXISTS (SELECT 1 FROM proof_versions v WHERE v.proof_id=p.id AND v.state='approved')""", (who, code, code)).fetchall()
    return rows[0][0] if len(rows) == 1 else None


def _on_screen(conn, upc, customer, proof_id):
    """The matching proofs on the Proofs screen, drafts included, this customer's first and the newest first."""
    if proof_id:
        return [dict(r) for r in conn.execute(f"SELECT * FROM ({PLIB._BASE}) WHERE id=?", (proof_id,))]
    key = PLIB.upc_key(upc)
    rows = [dict(r) for r in conn.execute(f"SELECT * FROM ({PLIB._BASE}) ORDER BY updated_at DESC") if key and PLIB.upc_key(r["item"]) == key]
    return [r for r in rows if PLIB.same_customer(r, customer)] or rows


def state(conn, now, upc="", customer="", part="", proof_id=None):
    """What is known about a job's proof, made or not: {"status", "proof_id", "pf_number", "customer", "item", "description", "date",
    "renewal", "note", "suggested"}. status: found, revising, unapproved, draft, missing, unknown, or None (no UPC, none chosen)."""
    out = {"status": None, "proof_id": None, "pf_number": None, "customer": None, "item": None, "description": None,
           "date": None, "renewal": None, "note": "", "suggested": False}
    if not upc and not proof_id:
        proof_id = remembered(conn, customer, part)
        out["suggested"] = bool(proof_id)
        if not proof_id:
            return out
    try:
        r = PROOFS.find(upc, customer, proof_id)
    except Exception:
        r = {"proof": None, "note": "The proof registry can't be read right now.", "status": "unknown"}
    out.update(status=r["status"], note=r["note"])
    rows, p = _on_screen(conn, upc, customer, proof_id), r["proof"]
    if p:
        out.update(pf_number=p["id"], customer=p["customer"], item=p["item"], description=p["desc"], date=p["date"][:10])
        rows = [x for x in rows if conn.execute("SELECT 1 FROM proof_versions WHERE proof_id=? AND pf_number=?", (x["id"], p["id"])).fetchone()]
    if rows:
        x = rows[0]
        out.update(proof_id=x["id"], customer=x["customer"], item=x["item"], description=x["description"])
        out["renewal"] = RENEW.by_proof(conn, now, [x["id"]]).get(x["id"])
        if not p:
            out.update(status={"draft": "draft", None: "missing"}.get(x["pending_state"], "unapproved"), pf_number=x["current_pf"])
    return out


def newest_pdf(folder):
    """The newest PDF in a job's Proof folder, or None."""
    try:
        with os.scandir(os.path.join(folder, "Proof")) as it:
            pdfs = [(e.stat().st_mtime, e.path) for e in it if e.is_file() and e.name.lower().endswith(".pdf")]
    except (OSError, TypeError):
        return None
    return max(pdfs)[1] if pdfs else None


def set_aside(folder, keep=None):
    """The job got another proof: move the numbered proof PDFs it had (all but the file named `keep`) from its Proof folder into
    Proof/Replaced, so nobody prints or opens the wrong one. Files without a proof number were added by hand and stay.
    Returns the names that could not be moved, for example because one is open."""
    here, stuck = os.path.join(folder, "Proof"), []
    try:
        names = [n for n in os.listdir(here) if n != keep and n.lower().endswith(".pdf") and re.search(r"\bPF-[0-9A-Za-z]+", n)]
    except OSError:
        return []
    for name in names:
        try:
            away = os.path.join(here, "Replaced")
            os.makedirs(away, exist_ok=True)
            dest, k = os.path.join(away, name), 2
            while os.path.exists(dest):
                dest, k = os.path.join(away, f"{name[:-4]} ({k}).pdf"), k + 1
            os.rename(os.path.join(here, name), dest)
        except OSError:
            stuck.append(name)
    return stuck


def for_pane(conn, job, now):
    """The Proof section of the job pane."""
    out = state(conn, now, job["upc"], job["customer"], "", job["proof_id"])
    out.update(chosen=bool(job["proof_id"]), job_status=job["proof_status"], prefill=job_facts(job),
               file=os.path.basename(newest_pdf(job["folder_path"]) or "") or None)
    return out


def link(conn, job_id, proof_id, now):
    """A proof was started from a job with no UPC: it becomes that job's proof."""
    conn.execute("""UPDATE jobs SET proof_id=?, proof_status='unapproved', updated_at=? WHERE id=? AND COALESCE(upc,'')=''
                    AND COALESCE(proof_status,'') NOT IN ('found','revising')""", (proof_id, PLIB._ts(now), job_id))


def tickets(conn):
    """{proof id: the ticket and job numbers it was used for}, so a proof can be found by its job."""
    by_key, out = {}, {}
    for p in conn.execute("SELECT id, customer, item FROM proofs"):
        if PLIB.upc_key(p["item"]):
            by_key.setdefault(PLIB.upc_key(p["item"]), []).append(p)
    for j in conn.execute("SELECT job_number, job_ticket, customer, upc, proof_id FROM jobs"):
        words = {w.strip().lower() for w in (j["job_number"], j["job_ticket"]) if w and w.strip()}
        same = (p["id"] for p in by_key.get(PLIB.upc_key(j["upc"]), []) if PLIB.same_customer(p, j["customer"]))
        for pid in [j["proof_id"]] if j["proof_id"] else same:
            out.setdefault(pid, set()).update(words)
    return out

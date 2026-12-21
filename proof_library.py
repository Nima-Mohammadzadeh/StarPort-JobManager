"""Proofs library (proof_library.py): proofs, their versions, filing PDFs, search and the log.

Plain functions taking `conn` and `now`; the caller commits. PROOF_ROOT is read as a module global at call
time so tests can point it elsewhere."""

import hashlib
import json
import math
import os
import re
import secrets
import shutil
from datetime import datetime

from config import PROOF_ROOT, PROOF_REGISTRY
from generators import safe_folder_name

STATE_LABEL = {"draft": "Draft", "awaiting": "Awaiting approval", "approved": "Approved", "superseded": "Superseded"}
FIELDS = ("customer", "kind", "item", "description", "client_item_code", "label_size", "width", "height", "inlay")
KINDS = ("upc", "item", "review")
_SORTS = {
    "customer": "p.customer COLLATE NOCASE {d}, p.item COLLATE NOCASE",
    "item": "p.item COLLATE NOCASE {d}, p.customer COLLATE NOCASE",
    "size": "COALESCE(p.width, 0) {d}, COALESCE(p.height, 0) {d}, COALESCE(p.label_size, '') COLLATE NOCASE {d}, "
            "p.customer COLLATE NOCASE, p.item COLLATE NOCASE",
    "updated": "p.updated_at {d}, p.customer COLLATE NOCASE, p.item COLLATE NOCASE",
}
DUPLICATE = "This customer already has a proof for that item. Add a version to it instead."


class ProofError(Exception):
    def __init__(self, message, code=400):
        super().__init__(message)
        self.code = code


def _ts(now):
    return f"{now:%Y-%m-%d %H:%M:%S}"


def log(conn, kind, now, proof_id=None, version_id=None, who=None, detail=""):
    conn.execute("INSERT INTO proof_log (ts, proof_id, version_id, kind, actor, detail) VALUES (?,?,?,?,?,?)",
                 (_ts(now), proof_id, version_id, kind, who, detail))


def new_pf_number(conn):
    while True:
        pf = "PF-" + secrets.token_hex(8).upper()
        if not conn.execute("SELECT 1 FROM proof_versions WHERE pf_number=?", (pf,)).fetchone():
            return pf


def _clean(fields):
    """Trimmed copy of the known fields; blanks become None, width and height numbers."""
    out = {}
    for k in FIELDS:
        if k not in fields:
            continue
        v = fields[k]
        v = v.strip() if isinstance(v, str) else v
        if v in ("", None):
            v = None
        elif k in ("width", "height"):
            try:
                v = float(v)
            except (TypeError, ValueError):
                raise ProofError(f"{k.capitalize()} must be a number.")
        else:
            v = str(v)
        out[k] = v
    if out.get("kind") not in (None, *KINDS):
        raise ProofError("Kind must be upc, item or review.")
    return out


def _check_pdf(pdf):
    if not isinstance(pdf, (bytes, bytearray)) or not bytes(pdf[:4]) == b"%PDF":
        raise ProofError("That file is not a PDF.")


def _taken(conn, customer, item, except_id=None):
    r = conn.execute("SELECT id FROM proofs WHERE lower(customer)=lower(?) AND lower(item)=lower(?) AND id IS NOT ?",
                     (customer, item, except_id)).fetchone()
    return r is not None


def _customer_folder(conn, customer, name):
    r = conn.execute("""SELECT v.pdf_path FROM proof_versions v JOIN proofs p ON p.id = v.proof_id
                        WHERE lower(p.customer)=lower(?) AND v.state != 'superseded' AND v.pdf_path IS NOT NULL
                        ORDER BY v.id DESC LIMIT 1""", (customer,)).fetchone()
    folder = os.path.dirname(r["pdf_path"]) if r else None
    return folder if folder and os.path.isdir(folder) else os.path.join(PROOF_ROOT, name)


def _file_pdf(conn, customer, pdf, pf, now):
    """Write the PDF as <folder>/<name> - <PF> - <date>.pdf (via .part). Returns (path, sha256)."""
    name = safe_folder_name(customer)
    folder = _customer_folder(conn, customer, name)
    path = os.path.join(folder, f"{name} - {pf} - {now:%Y-%m-%d}.pdf")
    tmp = path + ".part"
    try:
        os.makedirs(folder, exist_ok=True)
        with open(tmp, "wb") as f:
            f.write(pdf)
        os.replace(tmp, path)
    except OSError as e:
        try: os.remove(tmp)
        except OSError: pass
        raise ProofError(f"The PDF could not be saved to {folder}: {e}")
    return path, hashlib.sha256(pdf).hexdigest()


def _insert_version(conn, proof_id, pdf, who, now, note, customer):
    pf = new_pf_number(conn)
    path, sha = _file_pdf(conn, customer, pdf, pf, now)
    try:
        n = conn.execute("SELECT COALESCE(MAX(n), 0) + 1 FROM proof_versions WHERE proof_id=?", (proof_id,)).fetchone()[0]
        cur = conn.execute("""INSERT INTO proof_versions (proof_id, n, pf_number, state, source, pdf_path, sha256,
                              proof_date, notes, made_by, created_at) VALUES (?,?,?,?,?,?,?,?,?,?,?)""",
                           (proof_id, n, pf, "awaiting", "upload", path, sha, f"{now:%Y-%m-%d}", note or None,
                            who, _ts(now)))
    except Exception:
        try: os.remove(path)
        except OSError: pass
        raise
    return {"proof_id": proof_id, "version_id": cur.lastrowid, "pf_number": pf, "n": n}


def _move_file(conn, v, dest, proof_id, who, now, why):
    """Move a version's file and save the new path; a failure leaves the file and writes a `file` log line."""
    try:
        os.makedirs(os.path.dirname(dest), exist_ok=True)
        shutil.move(v["pdf_path"], dest)
        conn.execute("UPDATE proof_versions SET pdf_path=? WHERE id=?", (dest, v["id"]))
    except OSError as e:
        log(conn, "file", now, proof_id, v["id"], who, f"Could not move {v['pdf_path']} {why}; it was left where it is. {e}")


def _supersede_older(conn, proof_id, keep_id, who, now, states=("draft", "awaiting"), below=None):
    """Supersede the proof's other versions in `states` (below version `below`, if given) and file their PDFs away.
    Returns each one's id, state and path from before, for approve's log line."""
    marks = ",".join("?" * len(states))
    rows = conn.execute(f"SELECT * FROM proof_versions WHERE proof_id=? AND id != ? AND state IN ({marks}) AND n < ? ORDER BY n",
                        (proof_id, keep_id, *states, below or 10 ** 9)).fetchall()
    before = []
    for v in rows:
        before.append({"id": v["id"], "state": v["state"], "pdf_path": v["pdf_path"]})
        conn.execute("UPDATE proof_versions SET state='superseded', superseded_at=? WHERE id=?", (_ts(now), v["id"]))
        log(conn, "superseded", now, proof_id, v["id"], who, f"Version {v['n']} replaced by a newer one")
        if v["source"] != "registry" and v["pdf_path"]:
            dest = os.path.join(PROOF_ROOT, "_Superseded_Proofs", v["pf_number"], os.path.basename(v["pdf_path"]))
            _move_file(conn, v, dest, proof_id, who, now, "to the superseded folder")
    return before


def add_proof(conn, fields, pdf, who, now, note=""):
    f = _clean(fields)
    if not f.get("customer") or not f.get("item"):
        raise ProofError("A proof needs a customer and an item.")
    _check_pdf(pdf)
    if _taken(conn, f["customer"], f["item"]):
        raise ProofError(DUPLICATE, 409)
    if not f.get("kind"):
        f["kind"] = "upc" if re.fullmatch(r"\d{12,13}", f["item"]) else "item"
    f = {k: f.get(k) for k in FIELDS}
    ts = _ts(now)
    cur = conn.execute(f"INSERT INTO proofs ({', '.join(FIELDS)}, created_at, updated_at) "
                       f"VALUES ({', '.join('?' * len(FIELDS))}, ?, ?)", (*f.values(), ts, ts))
    v = _insert_version(conn, cur.lastrowid, bytes(pdf), who, now, note, f["customer"])
    log(conn, "created", now, cur.lastrowid, v["version_id"], who, f"{f['customer']} / {f['item']}")
    return {"proof_id": cur.lastrowid, "version_id": v["version_id"], "pf_number": v["pf_number"]}


def add_version(conn, proof_id, pdf, who, now, note=""):
    p = conn.execute("SELECT * FROM proofs WHERE id=?", (proof_id,)).fetchone()
    if not p:
        raise ProofError("That proof no longer exists.", 404)
    _check_pdf(pdf)
    v = _insert_version(conn, proof_id, bytes(pdf), who, now, note, p["customer"])
    conn.execute("UPDATE proofs SET updated_at=? WHERE id=?", (_ts(now), proof_id))
    log(conn, "version", now, proof_id, v["version_id"], who, f"Version {v['n']}")
    _supersede_older(conn, proof_id, v["version_id"], who, now)
    return {"proof_id": proof_id, "version_id": v["version_id"], "pf_number": v["pf_number"]}


def _stale(v):
    return ProofError(f"This version is {STATE_LABEL[v['state']]} now. Reload the proof.", 409)


def _lost_race(conn, version_id):
    v = conn.execute("SELECT * FROM proof_versions WHERE id=?", (version_id,)).fetchone()
    return _stale(v) if v else ProofError("That version no longer exists.", 404)


def approve(conn, version_id, on, by, reference, who, now):
    on, by, reference = (on or "").strip(), (by or "").strip(), (reference or "").strip()
    try:
        if not on or datetime.strptime(on, "%Y-%m-%d").strftime("%Y-%m-%d") != on:
            raise ValueError
    except ValueError:
        raise ProofError("Enter the approval date")
    if not by:
        raise ProofError("Enter who approved it")
    if not reference:
        raise ProofError("Enter a reference (email subject or ticket)")
    v = conn.execute("SELECT * FROM proof_versions WHERE id=?", (version_id,)).fetchone()
    if not v:
        raise ProofError("That version no longer exists.", 404)
    if v["state"] != "awaiting":
        raise _stale(v)
    # The state is checked again in the UPDATE: another PC may have acted since the read above.
    if not conn.execute("UPDATE proof_versions SET state='approved', approved_on=?, approved_by=?, approval_ref=? "
                        "WHERE id=? AND state='awaiting'", (on, by, reference, version_id)).rowcount:
        raise _lost_race(conn, version_id)
    replaced = _supersede_older(conn, v["proof_id"], version_id, who, now, ("draft", "awaiting", "approved"), v["n"])
    conn.execute("UPDATE proofs SET updated_at=? WHERE id=?", (_ts(now), v["proof_id"]))
    log(conn, "approved", now, v["proof_id"], version_id, who,
        json.dumps({"on": on, "by": by, "reference": reference, "superseded": replaced}))


def unapprove(conn, version_id, who, now):
    v = conn.execute("SELECT * FROM proof_versions WHERE id=?", (version_id,)).fetchone()
    if not v:
        raise ProofError("That version no longer exists.", 404)
    if v["state"] != "approved":
        raise _stale(v)
    if not conn.execute("""UPDATE proof_versions SET state='awaiting', approved_on=NULL, approved_by=NULL,
                           approval_ref=NULL WHERE id=? AND state='approved'""", (version_id,)).rowcount:
        raise _lost_race(conn, version_id)
    row = conn.execute("SELECT detail FROM proof_log WHERE version_id=? AND kind='approved' ORDER BY id DESC LIMIT 1",
                       (version_id,)).fetchone()
    try:
        replaced = json.loads(row["detail"])["superseded"] if row else []
    except (ValueError, KeyError, TypeError):
        replaced = []
    for old in replaced:
        o = conn.execute("SELECT * FROM proof_versions WHERE id=?", (old["id"],)).fetchone()
        if not o or o["state"] != "superseded":
            continue
        conn.execute("UPDATE proof_versions SET state=?, superseded_at=NULL WHERE id=?", (old["state"], o["id"]))
        # Only a file that approval moved goes back, and only to a free spot.
        if (o["source"] != "registry" and old["pdf_path"] and o["pdf_path"] != old["pdf_path"]
                and os.path.isfile(o["pdf_path"]) and not os.path.exists(old["pdf_path"])):
            _move_file(conn, o, old["pdf_path"], v["proof_id"], who, now, "back to its proof folder")
    conn.execute("UPDATE proofs SET updated_at=? WHERE id=?", (_ts(now), v["proof_id"]))
    log(conn, "unapproved", now, v["proof_id"], version_id, who, f"Version {v['n']} is awaiting approval again")


def update_proof(conn, proof_id, fields, who, now):
    p = conn.execute("SELECT * FROM proofs WHERE id=?", (proof_id,)).fetchone()
    if not p:
        raise ProofError("That proof no longer exists.", 404)
    f = _clean(fields)
    if ("customer" in f and not f["customer"]) or ("item" in f and not f["item"]) or ("kind" in f and not f["kind"]):
        raise ProofError("Customer, kind and item can't be blank.")
    f = {k: v for k, v in f.items() if v != p[k]}
    if not f:
        return
    if _taken(conn, f.get("customer", p["customer"]), f.get("item", p["item"]), proof_id):
        raise ProofError(DUPLICATE, 409)
    conn.execute(f"UPDATE proofs SET {', '.join(k + '=?' for k in f)}, updated_at=? WHERE id=?",
                 (*f.values(), _ts(now), proof_id))
    log(conn, "edited", now, proof_id, None, who, "Changed " + ", ".join(f))


# Each proof with its approved and pending versions worked out. "Pending" is the newest draft or awaiting
# version above the approved one (any, when nothing is approved).
_BASE = """SELECT t.*, pv.state AS pending_state,
       (SELECT pf_number FROM proof_versions WHERE proof_id=t.id AND n=COALESCE(t.approved_n, t.pending_n)) AS current_pf
  FROM (SELECT p.*,
          (SELECT MAX(n) FROM proof_versions WHERE proof_id=p.id AND state='approved') AS approved_n,
          (SELECT id FROM proof_versions WHERE proof_id=p.id AND state='approved' ORDER BY n DESC LIMIT 1) AS approved_version_id,
          (SELECT MAX(n) FROM proof_versions WHERE proof_id=p.id AND state IN ('draft','awaiting')
              AND n > COALESCE((SELECT MAX(n) FROM proof_versions WHERE proof_id=p.id AND state='approved'), 0)) AS pending_n,
          (SELECT COUNT(*) FROM proof_versions WHERE proof_id=p.id) AS versions
        FROM proofs p) t
  LEFT JOIN proof_versions pv ON pv.proof_id=t.id AND pv.n=t.pending_n"""


def get(conn, proof_id):
    p = conn.execute(f"SELECT * FROM ({_BASE}) p WHERE p.id=?", (proof_id,)).fetchone()
    if not p:
        return None
    versions = []
    for r in conn.execute("SELECT * FROM proof_versions WHERE proof_id=? ORDER BY n DESC", (proof_id,)):
        v = dict(r)
        v["file_ok"] = bool(v["pdf_path"]) and os.path.isfile(v["pdf_path"])
        versions.append(v)
    entries = [dict(r) for r in conn.execute("SELECT * FROM proof_log WHERE proof_id=? ORDER BY id DESC", (proof_id,))]
    return {"proof": dict(p), "versions": versions, "log": entries}


def _like(word):
    return "%" + word.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_") + "%"


def search(conn, q="", state="", customer="", label_size="", kind="", sort="customer", desc=False, page=1, per=50):
    where, args = [], []
    for w in (q or "").split():
        like = _like(w)
        where.append("(p.customer LIKE ? ESCAPE '\\' OR p.item LIKE ? ESCAPE '\\' OR p.description LIKE ? ESCAPE '\\' "
                     "OR p.client_item_code LIKE ? ESCAPE '\\' OR EXISTS (SELECT 1 FROM proof_versions v "
                     "WHERE v.proof_id=p.id AND v.pf_number LIKE ? ESCAPE '\\'))")
        args += [like] * 5
    if state:
        where.append("EXISTS (SELECT 1 FROM proof_versions v WHERE v.proof_id=p.id AND v.state=? AND v.state != 'superseded')")
        args.append(state)
    if customer:
        where.append("lower(p.customer)=lower(?)"); args.append(customer)
    if label_size:
        where.append("lower(p.label_size)=lower(?)"); args.append(label_size)
    if kind:
        where.append("p.kind=?"); args.append(kind)
    cond = (" WHERE " + " AND ".join(where)) if where else ""
    total = conn.execute(f"SELECT COUNT(*) FROM ({_BASE}) p{cond}", args).fetchone()[0]
    per = min(200, max(10, int(per or 50)))
    pages = max(1, math.ceil(total / per))
    page = min(pages, max(1, int(page or 1)))
    order = _SORTS.get(sort, _SORTS["customer"]).format(d="DESC" if desc else "ASC")
    rows = conn.execute(f"SELECT * FROM ({_BASE}) p{cond} ORDER BY {order}, p.id LIMIT ? OFFSET ?",
                        (*args, per, (page - 1) * per)).fetchall()
    distinct = lambda col: [r[0] for r in conn.execute(
        f"SELECT MIN({col}) FROM proofs WHERE {col} IS NOT NULL AND {col} != '' "
        f"GROUP BY lower({col}) ORDER BY lower({col})")]
    return {"proofs": [dict(r) for r in rows], "total": total, "page": page, "pages": pages, "per": per,
            "customers": distinct("customer"), "sizes": distinct("label_size")}


def open_count(conn):
    return conn.execute("SELECT COUNT(DISTINCT proof_id) FROM proof_versions WHERE state IN ('draft','awaiting')").fetchone()[0]

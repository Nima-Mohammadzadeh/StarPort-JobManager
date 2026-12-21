"""Proofs library (proof_library.py): proofs, their versions, filing PDFs, search and the log.

Plain functions taking `conn` and `now`; the caller commits. PROOF_ROOT is read as a module global at call
time so tests can point it elsewhere."""

import hashlib
import io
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
            if not math.isfinite(v) or v <= 0:      # an "inf" would reach /api/proofs as Infinity, which no browser parses
                raise ProofError("Width and height must be numbers above zero.")
        else:
            v = str(v)
        out[k] = v
    if out.get("kind") not in (None, *KINDS):
        raise ProofError("Kind must be upc, item or review.")
    return out


def size_label(width, height):
    """"4.00 x 2.00", "1.764 x 0.7188": at least two decimals and no more than needed, as the old registry wrote it."""
    def num(x):
        whole, _, dec = f"{x:.6f}".rstrip("0").partition(".")
        return f"{whole}.{dec.ljust(2, '0')}"
    return f"{num(width)} x {num(height)}"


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


def _need_root():
    # A blank root would file PDFs under the app's own folder with a relative path.
    if not PROOF_ROOT:
        raise ProofError("No proofs folder is set. Add folder under [proofs] in config.ini.")


def add_proof(conn, fields, pdf, who, now, note=""):
    _need_root()
    f = _clean(fields)
    if not f.get("customer") or not f.get("item"):
        raise ProofError("A proof needs a customer and an item.")
    _check_pdf(pdf)
    if _taken(conn, f["customer"], f["item"]):
        raise ProofError(DUPLICATE, 409)
    if not f.get("kind"):
        f["kind"] = "upc" if re.fullmatch(r"\d{12,13}", f["item"]) else "item"
    if f.get("width") is not None and f.get("height") is not None:
        f["label_size"] = size_label(f["width"], f["height"])     # the server owns the size text
    f = {k: f.get(k) for k in FIELDS}
    ts = _ts(now)
    cur = conn.execute(f"INSERT INTO proofs ({', '.join(FIELDS)}, created_at, updated_at) "
                       f"VALUES ({', '.join('?' * len(FIELDS))}, ?, ?)", (*f.values(), ts, ts))
    v = _insert_version(conn, cur.lastrowid, bytes(pdf), who, now, note, f["customer"])
    log(conn, "created", now, cur.lastrowid, v["version_id"], who, f"{f['customer']} / {f['item']}")
    return {"proof_id": cur.lastrowid, "version_id": v["version_id"], "pf_number": v["pf_number"]}


def add_version(conn, proof_id, pdf, who, now, note=""):
    _need_root()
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
    w, h = f.get("width", p["width"]), f.get("height", p["height"])
    if "width" in f or "height" in f:
        if w is not None and h is not None:
            f["label_size"] = size_label(w, h)
        elif w is None and h is None:
            f["label_size"] = None
    elif w is not None and h is not None:
        f.pop("label_size", None)          # unchanged numbers keep the stored text, e.g. an imported "1.764 x 0.7188"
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


# --- one-time import of the Excel registry, and export back to the same layout ---------------------------------

REGISTRY_SHEET, REVISIONS_SHEET = "Proof Registry", "Proof Revisions"
EXPORT_HEADER = ["Proof ID", "Customer", "UPC / Non-UPC", "UPC / Item Number", "Label Size", "Width", "Height",
                 "Units", "Date Last Modified", "PDF Path", "Source Path", "Source Type", "PDF SHA-256",
                 "Extraction Quality", "Review Status", "Notes", "Conversion Status", "Last Scanned",
                 "Duplicate Status", "Item Description"]
_KIND_FROM_SHEET = {"upc": "upc", "non-upc": "item", "review": "review"}
_KIND_TO_SHEET = {"upc": "UPC", "item": "Non-UPC", "review": "Review"}
_APPROVAL_NOTE = re.compile(r"Customer approval record:\s*(\{.*\})", re.S)


def _text(v):
    if v is None:
        return None
    if isinstance(v, float) and v.is_integer():
        v = int(v)                      # an item number typed as a number would otherwise read "123.0"
    v = str(v).strip()
    return v or None


def _stamp(v, with_time):
    """A date cell as text; text cells are kept as they are."""
    if isinstance(v, datetime):
        return f"{v:%Y-%m-%d %H:%M:%S}" if with_time else f"{v:%Y-%m-%d}"
    if hasattr(v, "strftime"):
        return f"{v:%Y-%m-%d}"
    return _text(v)


def _number(v):
    if isinstance(v, bool):
        return None
    try:
        n = float(v)
    except (TypeError, ValueError):
        return None
    return n if math.isfinite(n) else None


def _sheet_rows(wb, sheet, needs):
    """Rows of `sheet` below its header row (the first row holding every name in `needs`), as dicts by header text."""
    if sheet not in wb.sheetnames:
        raise ValueError(f'the workbook has no "{sheet}" sheet')
    rows, head = [], None
    for r in wb[sheet].iter_rows(values_only=True):
        if head is None:
            if all(n in r for n in needs):
                head = {h: i for i, h in enumerate(r) if isinstance(h, str)}
            continue
        rows.append({h: r[i] if i < len(r) else None for h, i in head.items()})
    if head is None:
        raise ValueError(f'the "{sheet}" sheet has no header row with {" and ".join(needs)}')
    return rows


def _read_registry(path):
    """(master rows, revision rows) read fully into memory; the workbook is closed before anything is written."""
    if not os.path.isfile(path):
        raise ProofError(f"The proof registry was not found at {path}.")
    from openpyxl import load_workbook
    try:
        wb = load_workbook(path, read_only=True, data_only=True)
        try:
            masters = _sheet_rows(wb, REGISTRY_SHEET, ("Proof ID", "UPC / Item Number"))
            revs = _sheet_rows(wb, REVISIONS_SHEET, ("Proof ID", "Replacement Proof ID")) \
                if REVISIONS_SHEET in wb.sheetnames else []
        finally:
            wb.close()
    except Exception as e:
        raise ProofError(f"The proof registry at {path} could not be read: {e}")
    return masters, revs


def _modified(r, now):
    """The row's "Date Last Modified" as a stamp at midnight, or now when it isn't a date."""
    day = _stamp(r.get("Date Last Modified"), False) or ""
    try:
        return f"{datetime.strptime(day, '%Y-%m-%d'):%Y-%m-%d} 00:00:00"
    except ValueError:
        return _ts(now)


def _pf(r):
    pf = _text(r.get("Proof ID"))
    return pf if pf and pf.startswith("PF-") else None


def _approval(notes):
    m = _APPROVAL_NOTE.search(notes or "")
    try:
        rec = json.loads(m.group(1)) if m else {}
    except ValueError:
        rec = {}
    rec = rec if isinstance(rec, dict) else {}
    return _text(rec.get("date")), _text(rec.get("reference"))


def _insert_registry_version(conn, proof_id, n, r, state, now, superseded_at=None, pdf_path=None):
    notes = _text(r.get("Notes"))
    on, ref = _approval(notes)
    cur = conn.execute("""INSERT INTO proof_versions (proof_id, n, pf_number, state, source, pdf_path, sha256, proof_date,
                          notes, approved_on, approval_ref, created_at, superseded_at)
                          VALUES (?,?,?,?,'registry',?,?,?,?,?,?,?,?)""",
                       (proof_id, n, _pf(r), state, pdf_path, _text(r.get("PDF SHA-256")),
                        _stamp(r.get("Date Last Modified"), False), notes, on, ref, _modified(r, now), superseded_at))
    return cur.lastrowid


def import_registry(conn, path, who, now):
    """Import the Excel registry once. Rows already known by PF number are skipped, so a second run adds nothing."""
    masters, revs = _read_registry(path)
    known = lambda pf: conn.execute("SELECT 1 FROM proof_versions WHERE pf_number=?", (pf,)).fetchone() is not None
    added = skipped = revisions = 0
    problems, seen = [], set()
    for r in masters:
        pf = _pf(r)
        if not pf:
            continue
        if pf in seen:
            skipped += 1
            problems.append(f"{pf}: listed more than once in the registry")
            continue
        seen.add(pf)
        if known(pf):
            skipped += 1
            continue
        customer, item = _text(r.get("Customer")), _text(r.get("UPC / Item Number"))
        if not customer:
            problems.append(f"{pf}: no customer")
            continue
        if not item:
            problems.append(f"{pf}: no item")
            continue
        if _taken(conn, customer, item):
            problems.append(f"{pf}: {customer} already has a proof for {item}")
            continue
        kind = _KIND_FROM_SHEET.get((_text(r.get("UPC / Non-UPC")) or "").lower()) \
            or ("upc" if re.fullmatch(r"\d{12,13}", item) else "item")
        ts = _modified(r, now)
        cur = conn.execute("""INSERT INTO proofs (customer, kind, item, description, label_size, width, height,
                              created_at, updated_at) VALUES (?,?,?,?,?,?,?,?,?)""",
                           (customer, kind, item, _text(r.get("Item Description")), _text(r.get("Label Size")),
                            _number(r.get("Width")), _number(r.get("Height")), ts, ts))
        _insert_registry_version(conn, cur.lastrowid, 1, r, "approved", now, pdf_path=_text(r.get("PDF Path")))
        added += 1
    by_pf = {_pf(r): r for r in revs if _pf(r)}
    touched = set()
    for r in revs:
        pf = _pf(r)
        if not pf:
            continue
        if pf in seen:
            skipped += 1
            problems.append(f"{pf}: listed more than once in the registry")
            continue
        seen.add(pf)
        if known(pf):
            skipped += 1
            continue
        proof_id, target, hops = None, _text(r.get("Replacement Proof ID")), set()
        while target and target not in hops:     # follow "replaced by" until it reaches a proof in the database
            hops.add(target)
            hit = conn.execute("SELECT proof_id FROM proof_versions WHERE pf_number=?", (target,)).fetchone()
            if hit:
                proof_id = hit["proof_id"]
                break
            target = _text(by_pf[target].get("Replacement Proof ID")) if target in by_pf else None
        if proof_id is None:
            problems.append(f"{pf}: no current proof found for it (replaced by {_text(r.get('Replacement Proof ID')) or 'nothing'})")
            continue
        tmp_n = conn.execute("SELECT MIN(0, COALESCE(MIN(n), 0)) - 1 FROM proof_versions WHERE proof_id=?", (proof_id,)).fetchone()[0]
        _insert_registry_version(conn, proof_id, tmp_n, r, "superseded", now,
                                 superseded_at=_stamp(r.get("Superseded At"), True),
                                 pdf_path=_text(r.get("Archived PDF Path")))
        touched.add(proof_id)
        revisions += 1
    for proof_id in touched:
        vs = conn.execute("SELECT id, state, superseded_at, n FROM proof_versions WHERE proof_id=?", (proof_id,)).fetchall()
        conn.execute("UPDATE proof_versions SET n = -1000000 - id WHERE proof_id=?", (proof_id,))   # out of the way of UNIQUE(proof_id, n)
        order = sorted(vs, key=lambda v: (v["state"] != "superseded", v["superseded_at"] or "", v["n"] if v["n"] > 0 else 0, v["id"]))
        for n, v in enumerate(order, 1):
            conn.execute("UPDATE proof_versions SET n=? WHERE id=?", (n, v["id"]))
    log(conn, "imported", now, None, None, who,
        f"{added} proofs added, {revisions} older versions, {skipped} skipped, {len(problems)} problems")
    return {"added": added, "skipped": skipped, "revisions": revisions, "problems": problems}


def _append_text(ws, values):
    """Append a row as typed: characters Excel refuses (a vertical tab pasted from Outlook) are dropped, and text
    starting with "=" stays text rather than becoming a formula."""
    from openpyxl.cell.cell import ILLEGAL_CHARACTERS_RE
    ws.append([ILLEGAL_CHARACTERS_RE.sub("", v) if isinstance(v, str) else v for v in values])
    for cell in ws[ws.max_row]:
        if cell.data_type == "f":
            cell.data_type = "s"


def export_workbook(conn, who, now):
    """An .xlsx in the old registry's layout: the approved version of each proof, else its newest live one."""
    from openpyxl import Workbook
    wb = Workbook()
    ws = wb.active
    ws.title = REGISTRY_SHEET
    ws.append(["PROOF REGISTRY"]); ws.append([]); ws.append([])
    _append_text(ws, EXPORT_HEADER)
    rows = conn.execute("""SELECT p.*, v.pf_number, v.pdf_path, v.sha256, v.proof_date, v.notes, v.state
        FROM proofs p JOIN proof_versions v ON v.id = (
            SELECT id FROM proof_versions WHERE proof_id = p.id AND state != 'superseded'
            ORDER BY (state = 'approved') DESC, n DESC LIMIT 1)
        ORDER BY p.customer COLLATE NOCASE, p.item COLLATE NOCASE, p.id""").fetchall()
    for p in rows:
        _append_text(ws, [p["pf_number"], p["customer"], _KIND_TO_SHEET[p["kind"]], p["item"], p["label_size"], p["width"],
                          p["height"], "in", p["proof_date"], p["pdf_path"], p["pdf_path"], "PDF", p["sha256"], None,
                          STATE_LABEL[p["state"]], p["notes"], None, None, None, p["description"]])
    log(conn, "exported", now, None, None, who, f"{len(rows)} proofs")
    out = io.BytesIO()
    wb.save(out)
    return out.getvalue()

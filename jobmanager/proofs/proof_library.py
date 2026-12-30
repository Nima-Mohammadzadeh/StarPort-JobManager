"""Proofs library (proof_library.py): proofs, their versions, filing PDFs, search and the log.

Plain functions taking `conn` and `now`; the caller commits. PROOF_ROOT is read as a module global at call
time so tests can point it elsewhere."""

import difflib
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
from jobmanager.output.generators import safe_folder_name, upc_check_digit
from jobmanager.proofs import proof_asks as ASKS
from jobmanager.proofs import proof_renewals as RENEW
from jobmanager import customer_names as NAMES
from safe import PlainError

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
DUPLICATE = "This customer already has a proof for that item. Open that proof and use Revise or Add PDF instead."


class ProofError(PlainError):
    def __init__(self, message, code=400, **extra):
        super().__init__(message)
        self.code, self.extra = code, extra          # extra goes out with the error, e.g. which proof is in the way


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


def _inches(text):
    """'3', '3.5"' or '.5 in' as a number, else None."""
    t = text.strip().lower()
    for unit in ('"', "in"):
        if t.endswith(unit):
            t = t[:-len(unit)].rstrip()
            break
    whole, dot, dec = t.partition(".")
    return float(t) if (whole + dec).isdecimal() and bool(dot) == bool(dec) else None


def plain_size(text):
    """(width, height) of a size typed as numbers, like '3.00 x1.00' or '3" x 1" in', else None."""
    parts = str(text or "").lower().replace("×", "x").split("x")
    size = tuple(_inches(p) for p in parts) if len(parts) == 2 else (None,)
    return None if None in size else size


# Sizes the old registry measured differently that are one label (decided by the team). Swapped width and height are not.
_SAME_SIZE = {
    **dict.fromkeys(("1.76 x 0.718", "1.76 x 0.7188", "1.764 x 0.7188", "1.765 x 0.718"), "1.76 x 0.71"),
    **dict.fromkeys(("3.80 x 0.50", "3.81 x 0.50"), "3.825 x 0.50"),
}


def shown_size(text):
    """One spelling for one size: "3.00 x1.00" and '3" x 1" in' read "3.00 x 1.00". Other text is left alone.
    Only for showing, filtering and searching: the stored text is kept as it was typed."""
    wh = plain_size(text)
    if not wh:
        return text
    size = size_label(*wh)
    return _SAME_SIZE.get(size, size)


# --- does a proof fit a job? A blank, or text that can't be read as a size, never counts as different. ---

def sizes_fit(a, b):
    """The same label size, up to the small differences in how sizes are measured. Swapped width and height are not."""
    a, b = plain_size(shown_size(a)), plain_size(shown_size(b))
    return not (a and b) or all(abs(x - y) <= 0.03 for x, y in zip(a, b))


def _inlay_words(text):
    t = str(text or "").strip().upper()
    return set() if t in ("N/A", "NA", "NONE", "TBD") else set(re.findall(r"[A-Z]+|\d+", t))


def inlays_fit(a, b):
    """EOS-241 and "eos 241 M830" fit: one may just say more than the other."""
    a, b = _inlay_words(a), _inlay_words(b)
    return not (a and b) or a <= b or b <= a


_COMPANY = {"inc", "llc", "ltd", "co", "corp", "corporation", "company", "incorporated", "limited"}


def customer_key(name):
    """A customer name as it is compared: capitals, punctuation and Inc. / LLC at the end don't matter."""
    w = re.findall(r"[^\W_]+", str(name or "").lower())
    while len(w) > 1 and w[-1] in _COMPANY:
        w.pop()
    return "".join(w)


def customers_fit(a, b):
    """The same customer, or one of them is blank."""
    a, b = customer_key(NAMES.current(a)), customer_key(NAMES.current(b))
    return not (a and b) or a == b


def _check_pdf(pdf):
    if not isinstance(pdf, (bytes, bytearray)) or not bytes(pdf[:4]) == b"%PDF":
        raise ProofError("That file is not a PDF.")


def proof_of(conn, customer, item):
    """The id of the proof this customer already has for the item, under any of their joined names, or None."""
    return next((i for n in NAMES.spellings(customer) if (i := _taken(conn, n, item))), None)


def _taken(conn, customer, item, except_id=None):
    """The same for exactly this name. Two proofs made before their names were joined can still be edited."""
    r = conn.execute("SELECT id FROM proofs WHERE lower(customer)=lower(?) AND lower(item)=lower(?) AND id IS NOT ?",
                     (customer, item, except_id)).fetchone()
    return r["id"] if r else None


def taken(conn, customer, items):
    """{item: {"id", "pf_number", "state"}} for the items this customer already has a proof for. A UPC also matches when it
    was saved with or without its leading zeros."""
    own = {}
    for p in conn.execute("""SELECT p.id, p.item, v.pf_number, v.state FROM proofs p LEFT JOIN proof_versions v ON v.proof_id=p.id
                              WHERE lower(p.customer)=lower(?) ORDER BY p.id, v.n""", (str(customer or "").strip(),)):
        for k in {str(p["item"] or "").lower(), upc_key(p["item"])} - {""}:
            own[k] = {"id": p["id"], "pf_number": p["pf_number"], "state": STATE_LABEL.get(p["state"], "")}      # the newest version is last
    hits = {i: own.get(i.strip().lower()) or own.get(upc_key(i)) for i in items}
    return {i: h for i, h in hits.items() if h}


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


def _retire(conn, old_id, who, now):
    """Supersede every version of a proof that another item's proof replaces. Returns what each was, like _supersede_older."""
    return _supersede_older(conn, old_id, 0, who, now, ("draft", "awaiting", "approved")) if old_id else []


def _check_not_replaced(conn, proof_id):
    """A replaced proof takes no new version, or both items would have an approved one. A proof further along the chain
    counts too: its approval retired the ones before it."""
    seen = {proof_id}
    while True:
        p = conn.execute("""SELECT id, customer, item, EXISTS (SELECT 1 FROM proof_versions v WHERE v.proof_id=p.id AND v.state='approved')
                            AS approved FROM proofs p WHERE replaces_id=?""", (proof_id,)).fetchone()
        if not p or p["id"] in seen:
            return
        if p["approved"]:
            raise ProofError(f"{p['customer']} / {p['item']} has replaced this proof. Undo its approval first.", 409)
        proof_id = p["id"]
        seen.add(proof_id)


def set_replaces(conn, proof_id, old_id, who, now):
    """Say which proof this one replaces, for an item whose number changed. The old one stays in use until this one is approved."""
    p = conn.execute(f"SELECT * FROM ({_BASE}) WHERE id=?", (proof_id,)).fetchone()
    old = conn.execute("SELECT * FROM proofs WHERE id=?", (old_id,)).fetchone() if old_id is not None else None
    if not p or old_id is not None and not old:
        raise ProofError("That proof no longer exists.", 404)
    if old_id == p["replaces_id"]:
        return
    if p["approved_n"] and p["replaces_id"]:
        raise ProofError("This proof has already replaced another one. Undo its approval first.")
    at, seen = old, {proof_id}
    while at:                                   # a chain back to this proof would leave nothing in use
        if at["id"] in seen:
            raise ProofError("Those two proofs would replace each other.")
        seen.add(at["id"])
        at = conn.execute("SELECT * FROM proofs WHERE id=?", (at["replaces_id"],)).fetchone()
    other = conn.execute("SELECT customer, item FROM proofs WHERE replaces_id=? AND id!=?", (old_id, proof_id)).fetchone()
    if other:
        raise ProofError(f"That proof is already replaced by {other['customer']} / {other['item']}.")
    conn.execute("UPDATE proofs SET replaces_id=?, updated_at=? WHERE id=?", (old_id, _ts(now), proof_id))
    log(conn, "file", now, proof_id, None, who, f"Replaces {old['customer']} / {old['item']}" if old else "No longer replaces another proof")
    if old and p["approved_n"]:
        log(conn, "replaced", now, proof_id, p["approved_version_id"], who, json.dumps({"superseded": _retire(conn, old_id, who, now)}))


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
    if proof_of(conn, f["customer"], f["item"]):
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
    _check_not_replaced(conn, proof_id)
    _check_pdf(pdf)
    v = _insert_version(conn, proof_id, bytes(pdf), who, now, note, p["customer"])
    conn.execute("UPDATE proofs SET updated_at=? WHERE id=?", (_ts(now), proof_id))
    log(conn, "version", now, proof_id, v["version_id"], who, f"Version {v['n']}")
    _supersede_older(conn, proof_id, v["version_id"], who, now)
    ASKS.reopen(conn, proof_id)          # ticked off in a draft this PDF took the place of: nobody said it is in the PDF
    return {"proof_id": proof_id, "version_id": v["version_id"], "pf_number": v["pf_number"]}


def _stale(v):
    return ProofError(f"This version is {STATE_LABEL[v['state']]} now. Reload the proof.", 409)


def _lost_race(conn, version_id):
    v = conn.execute("SELECT * FROM proof_versions WHERE id=?", (version_id,)).fetchone()
    return _stale(v) if v else ProofError("That version no longer exists.", 404)


def clean_approval(on, by, reference):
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
    return on, by, reference


def approve(conn, version_id, on, by, reference, who, now):
    on, by, reference = clean_approval(on, by, reference)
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
    replaced += _retire(conn, conn.execute("SELECT replaces_id FROM proofs WHERE id=?", (v["proof_id"],)).fetchone()[0], who, now)
    ASKS.approved(conn, v["proof_id"], version_id, v["n"])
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
    ASKS.unapproved(conn, version_id)
    replaced = []
    for row in conn.execute("""SELECT detail FROM proof_log WHERE version_id=? AND kind IN ('approved', 'replaced') AND id >=
                               (SELECT COALESCE(MAX(id), 0) FROM proof_log WHERE version_id=? AND kind='approved')""", (version_id, version_id)).fetchall():
        try:
            replaced += json.loads(row["detail"])["superseded"]
        except (ValueError, KeyError, TypeError):
            pass
    for old in replaced:
        o = conn.execute("SELECT * FROM proof_versions WHERE id=?", (old["id"],)).fetchone()
        if not o or o["state"] != "superseded":
            continue
        conn.execute("UPDATE proof_versions SET state=?, superseded_at=NULL WHERE id=?", (old["state"], o["id"]))
        # Only a file that approval moved goes back, and only to a free spot.
        if (o["source"] != "registry" and old["pdf_path"] and o["pdf_path"] != old["pdf_path"]
                and os.path.isfile(o["pdf_path"]) and not os.path.exists(old["pdf_path"])):
            _move_file(conn, o, old["pdf_path"], o["proof_id"], who, now, "back to its proof folder")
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


# --- drafts: labels made in the builder ---------------------------------------------------------------------------

SPEC_LIMIT = 2_000_000
REQUEST = ("asked_by", "needed_by", "request")
_CHANGED = "Someone else changed this proof just now. Reload it and try again."


def _upc_digits(text):
    """The digits of a UPC, EAN or GTIN with a right check digit (11 digits get theirs added, as on the label), or ""."""
    d = re.sub(r"\D", "", str(text or ""))
    if len(d) == 11:
        return d + str(upc_check_digit(d))
    if not 12 <= len(d) <= 14:
        return ""
    body = [int(c) for c in reversed(d[:-1])]
    return d if (10 - (sum(body[0::2]) * 3 + sum(body[1::2])) % 10) % 10 == int(d[-1]) else ""


def fields_from_spec(spec):
    """A proof's own details (FIELDS) from the label's spec. Blank ones are None."""
    f, checks = spec["fields"], spec.get("checks") or {}
    text = lambda k: str(f.get(k) if f.get(k) is not None else "").strip()
    upc = "" if checks.get("nsUpc") else _upc_digits(text("upc"))
    return _clean({"customer": text("customer"), "kind": "upc" if upc else "item",
                   "item": upc or text("item") or text("desc"), "description": text("desc"),
                   "client_item_code": text("clientcode"), "width": spec.get("w"), "height": spec.get("h"),
                   "inlay": text("inlay")})


def _spec_text(spec):
    if not isinstance(spec, dict) or not isinstance(spec.get("fields"), dict) or not isinstance(spec.get("checks") or {}, dict):
        raise ProofError("That is not a label spec.")
    text = json.dumps(spec, ensure_ascii=False, separators=(",", ":"))
    if len(text.encode("utf-8", "replace")) > SPEC_LIMIT:
        raise ProofError("The images on this label are too big. Use smaller ones.")
    return text


def _needs_approval_again(old, new):
    """What changed that the approval was about: the UPC, size or inlay. Another spelling, or filling in a blank, is not a change."""
    item = lambda p: upc_key(p["item"]) or p["item"].strip().lower()
    plain = lambda x: re.sub(r"[^a-z0-9]", "", (x or "").lower())
    out = [("UPC / item", item(old) != item(new))]
    out.append(("size", bool(old["label_size"]) and shown_size(old["label_size"]) != shown_size(new["label_size"])))
    out.append(("inlay", bool(old["inlay"]) and plain(old["inlay"]) != plain(new["inlay"])))
    return [name for name, changed in out if changed]


def _back_to_awaiting(conn, proof_id, what, who, now):
    """The approved version waits for approval again. Unlike unapprove, the version it replaced stays replaced: the edit
    changed the details of both. Returns whether there was one."""
    vs = conn.execute("SELECT id, n FROM proof_versions WHERE proof_id=? AND state='approved'", (proof_id,)).fetchall()
    for v in vs:
        conn.execute("""UPDATE proof_versions SET state='awaiting', approved_on=NULL, approved_by=NULL, approval_ref=NULL
                        WHERE id=?""", (v["id"],))
        log(conn, "unapproved", now, proof_id, v["id"], who, f"Version {v['n']} needs approval again: the {' and '.join(what)} changed")
    return bool(vs)


def edit_details(conn, proof_id, fields, who, now):
    """Edit details on the pane. An open draft gets the same corrections, or its next save would undo them.
    Returns True when the edit sent an approved version back for approval."""
    row = lambda: dict(conn.execute("SELECT * FROM proofs WHERE id=?", (proof_id,)).fetchone() or {})
    old = row()
    update_proof(conn, proof_id, fields, who, now)
    new = row()
    v = conn.execute("SELECT id, spec FROM proof_versions WHERE proof_id=? AND state='draft' AND spec IS NOT NULL", (proof_id,)).fetchone()
    changed = [k for k in FIELDS if new[k] != old[k]]
    what = _needs_approval_again(old, new) if changed else []
    again = bool(what) and _back_to_awaiting(conn, proof_id, what, who, now)
    if not v or not changed:
        return again
    spec = json.loads(v["spec"])
    f = spec["fields"]
    for k, name in (("customer", "customer"), ("description", "desc"), ("client_item_code", "clientcode"), ("inlay", "inlay")):
        if k in changed:
            f[name] = new[k] or ""
    if "inlay" in changed:
        f["orient"] = "1"              # it was picked for the inlay before this one
    if "item" in changed:
        if new["kind"] != "item" and _upc_digits(new["item"]):
            f["upc"] = new["item"]
            spec["checks"] = {**(spec.get("checks") or {}), "nsUpc": False}
        else:
            f["item"], f["upc"] = new["item"], ""
    if ("width" in changed or "height" in changed) and new["width"] and new["height"]:
        spec["w"], spec["h"] = new["width"], new["height"]      # the builder picks the matching size when it opens
    conn.execute("UPDATE proof_versions SET spec=? WHERE id=?", (_spec_text(spec), v["id"]))
    return again


def _take_details(conn, proof_id, spec, who, now):
    """Give the proof the label's details. A blank on the label leaves what the proof already says."""
    update_proof(conn, proof_id, {k: v for k, v in fields_from_spec(spec).items() if v is not None}, who, now)


def clean_request(d):
    """{asked_by, needed_by, request} as they are stored: trimmed, blank is None. Only the ones that were sent."""
    if not isinstance(d, dict) or not all(isinstance(d.get(k, ""), (str, type(None))) for k in REQUEST):
        raise ProofError("That request could not be read.")
    out = {k: "\n".join((d[k] or "").splitlines()).strip() or None for k in REQUEST if k in d}
    if len(out.get("request") or "") > 20_000:
        raise ProofError("The request is too long. Paste only the part about this proof.")
    if len(out.get("asked_by") or "") > 80:
        raise ProofError("Asked by is too long.")
    if out.get("needed_by"):
        try:
            datetime.strptime(out["needed_by"], "%Y-%m-%d")
        except ValueError:
            raise ProofError("Needed by is not a date.")
    return out


def set_request(conn, version_id, d, who, now):
    v = conn.execute("SELECT * FROM proof_versions WHERE id=?", (version_id,)).fetchone()
    if not v:
        raise ProofError("That version no longer exists.", 404)
    d = {k: x for k, x in clean_request(d).items() if x != v[k]}
    if d:
        conn.execute(f"UPDATE proof_versions SET {', '.join(k + '=?' for k in d)} WHERE id=?", (*d.values(), version_id))
        log(conn, "request", now, v["proof_id"], version_id, who, "Changed " + ", ".join(d))


def _asks_changed(conn, proof_id, who, now, what):
    conn.execute("UPDATE proofs SET updated_at=? WHERE id=?", (_ts(now), proof_id))
    log(conn, "asks", now, proof_id, None, who, what)


def add_asks(conn, proof_id, text, who, now):
    """Put what the customer wants changed on the proof's list, one row for each line. Returns the list.
    A line that is on it already isn't added twice, so the same email can be pasted again."""
    v = conn.execute("SELECT id FROM proof_versions WHERE proof_id=? AND state != 'draft' ORDER BY n DESC LIMIT 1", (proof_id,)).fetchone()
    if not v:
        if not conn.execute("SELECT 1 FROM proofs WHERE id=?", (proof_id,)).fetchone():
            raise ProofError("That proof no longer exists.", 404)
        raise ProofError("This proof has not been sent to the customer yet.")
    new = ASKS.lines(text)
    if not new:
        raise ProofError("Type what the customer wants changed, one line each.")
    long = next((x for x in new if len(x) > ASKS.LONGEST), None)
    if long:
        raise ProofError(f"This line is too long. Put each change on its own line: {long[:60]}…")
    conn.execute("UPDATE proofs SET updated_at=updated_at WHERE id=?", (proof_id,))      # two people adding at once: one after the other
    have = ASKS.current(conn, proof_id)
    fresh = {}
    for x in new:
        fresh.setdefault(x.casefold(), x)
    new = [x for k, x in fresh.items() if k not in {r["body"].casefold() for r in have}]
    if len(have) + len(new) > ASKS.MOST:
        raise ProofError(f"That is more than {ASKS.MOST} changes. Paste only the lines about this proof.")
    if new:
        ASKS.add(conn, proof_id, v["id"], new, who, _ts(now))
        _asks_changed(conn, proof_id, who, now, f"The customer asked for {len(new)} change{'' if len(new) == 1 else 's'}")
    return ASKS.current(conn, proof_id)


def remove_ask(conn, ask_id, who, now):
    a = conn.execute("SELECT * FROM proof_asks WHERE id=?", (ask_id,)).fetchone()
    if not a:
        raise ProofError("That line is already gone.", 404)
    if not conn.execute("DELETE FROM proof_asks WHERE id=? AND filed_id IS NULL", (ask_id,)).rowcount:
        raise ProofError("That line belongs to a version that is already made.", 409)
    _asks_changed(conn, a["proof_id"], who, now, f"Took off the list: {a['body']}")
    return ASKS.current(conn, a["proof_id"])


def _clean_ticks(ticks):
    if ticks is None:
        return {}
    if not isinstance(ticks, dict) or not all(re.fullmatch(r"[0-9]{1,15}", k) and isinstance(x, bool) for k, x in ticks.items()):
        raise ProofError("That list could not be read.")
    return ticks


def save_draft(conn, proof_id, spec, base, who, now, request=None, ticks=None):
    """Save the builder's label. `base` is the stored spec text the editor started from, None when it had no draft yet;
    anything else means another PC got there first. ticks: {id: done or not} for the changes the customer asked for."""
    text, ticks = _spec_text(spec), _clean_ticks(ticks)
    asked = {} if request is None else clean_request(request)
    f = fields_from_spec(spec)
    if not f.get("customer") or not f.get("item"):
        raise ProofError("Enter the customer and a UPC, item number or description before saving.")
    ts = _ts(now)
    if proof_id is None:
        other = proof_of(conn, f["customer"], f["item"])
        if other:
            raise ProofError(DUPLICATE, 409, proof_id=other)
        f = {k: f.get(k) for k in FIELDS}
        if f["width"] is not None and f["height"] is not None:
            f["label_size"] = size_label(f["width"], f["height"])
        proof_id = conn.execute(f"INSERT INTO proofs ({', '.join(FIELDS)}, created_at, updated_at) "
                                f"VALUES ({', '.join('?' * len(FIELDS))}, ?, ?)", (*f.values(), ts, ts)).lastrowid
        log(conn, "created", now, proof_id, None, who, f"{f['customer']} / {f['item']}")
    elif not conn.execute("SELECT 1 FROM proofs WHERE id=?", (proof_id,)).fetchone():
        raise ProofError("That proof no longer exists.", 404)
    v = conn.execute("SELECT * FROM proof_versions WHERE proof_id=? AND state='draft' ORDER BY n DESC LIMIT 1", (proof_id,)).fetchone()
    if (v["spec"] if v else None) != base:
        raise ProofError(_CHANGED, 409)
    if v:
        vid, pf, n = v["id"], v["pf_number"], v["n"]
        # Checked again in the UPDATE: another PC may have saved since the read above.
        if not conn.execute("UPDATE proof_versions SET spec=?, made_by=? WHERE id=? AND state='draft' AND spec IS ?",
                            (text, who, vid, base)).rowcount:
            raise ProofError(_CHANGED, 409)
    else:
        _check_not_replaced(conn, proof_id)
        pf = new_pf_number(conn)
        n = conn.execute("SELECT COALESCE(MAX(n), 0) + 1 FROM proof_versions WHERE proof_id=?", (proof_id,)).fetchone()[0]
        vid = conn.execute("""INSERT INTO proof_versions (proof_id, n, pf_number, state, source, spec, made_by, created_at)
                              VALUES (?,?,?,'draft','builder',?,?,?)""", (proof_id, n, pf, text, who, ts)).lastrowid
    if asked:
        conn.execute(f"UPDATE proof_versions SET {', '.join(k + '=?' for k in asked)} WHERE id=?", (*asked.values(), vid))
    # Until a proof has its first PDF the draft is all there is to it, so a corrected name shows in the list at once.
    if not conn.execute("SELECT 1 FROM proof_versions WHERE proof_id=? AND id != ?", (proof_id, vid)).fetchone():
        _take_details(conn, proof_id, spec, who, now)
    conn.execute("UPDATE proofs SET updated_at=? WHERE id=?", (ts, proof_id))
    ASKS.tick(conn, proof_id, ticks, who, ts)
    log(conn, "saved", now, proof_id, vid, who, f"Version {n}")
    return {"proof_id": proof_id, "version_id": vid, "pf_number": pf, "n": n, "spec": text, "asks": ASKS.current(conn, proof_id)}


def draft(conn, version_id, base):
    """The draft whose stored spec text is still `base`, or a 409."""
    v = conn.execute("SELECT * FROM proof_versions WHERE id=?", (version_id,)).fetchone()
    if not v:
        raise ProofError("That version no longer exists.", 404)
    if v["state"] != "draft":
        raise _stale(v)
    if v["spec"] != base:
        raise ProofError(_CHANGED, 409)
    return v


LOCKING = ("Permalock", "Locked", "Not locked", "Permanently unlocked")        # the same list is in label-engine.js


def pdf_blocker(spec):
    """Why this label can't have its PDF made yet, or None."""
    names = {"nsDesc": "item description", "nsItem": "item number", "nsUpc": "UPC / EAN", "nsPlen": "company prefix",
             "nsPfx": "customer EPC prefix"}
    waiting = [n for k, n in names.items() if (spec.get("checks") or {}).get(k)]
    if waiting:
        return f"Waiting on the customer: {', '.join(waiting)}."
    if spec["fields"].get("locking") not in LOCKING:
        return "Choose the locking status"
    for key, name in (("killpw", "kill"), ("accesspw", "access")):
        p = re.sub(r"[\s-]", "", str(spec["fields"].get(key) or ""))
        if p and not re.fullmatch(r"(0[xX])?[0-9A-Fa-f]{8}", p):
            return f"The {name} password must be 8 hex digits (0-9, A-F)"
    return None


def delete_draft(conn, version_id, since, who, now):
    """Delete a draft, and its proof when that was all there was to it. `since` is the proof's updated_at as the person
    saw it, so a draft someone has just saved again isn't deleted unseen. Only the log keeps a trace."""
    v = conn.execute("SELECT v.*, p.customer, p.item, p.updated_at FROM proof_versions v JOIN proofs p ON p.id=v.proof_id "
                     "WHERE v.id=?", (version_id,)).fetchone()
    if not v:
        raise ProofError("That draft no longer exists.", 404)
    if v["state"] != "draft":
        raise _stale(v)
    if since and since != v["updated_at"]:
        raise ProofError("Someone changed this draft just now. Look at it again before deleting it.", 409)
    if not conn.execute("DELETE FROM proof_versions WHERE id=? AND state='draft' AND spec IS ?", (version_id, v["spec"])).rowcount:
        raise ProofError(_CHANGED, 409)
    pid = v["proof_id"]
    gone = not conn.execute("SELECT 1 FROM proof_versions WHERE proof_id=?", (pid,)).fetchone()
    if gone:
        conn.execute("DELETE FROM proofs WHERE id=?", (pid,))
        conn.execute("UPDATE proofs SET replaces_id=NULL WHERE replaces_id=?", (pid,))
        conn.execute("DELETE FROM proof_followups WHERE proof_id=?", (pid,))
        conn.execute("DELETE FROM proof_asks WHERE proof_id=?", (pid,))
    else:
        ASKS.reopen(conn, pid)
        conn.execute("UPDATE proofs SET updated_at=? WHERE id=?", (_ts(now), pid))
    log(conn, "deleted", now, pid, version_id, who, f"Draft v{v['n']} of {v['customer']} / {v['item']}")
    return {"proof_id": pid, "proof_deleted": gone}


def file_draft(conn, version_id, base, pdf, who, now):
    """Turn the draft into the version awaiting approval, with its PDF filed."""
    _need_root()
    v = draft(conn, version_id, base)
    _check_pdf(pdf)
    spec = json.loads(v["spec"])
    pid = v["proof_id"]
    customer = fields_from_spec(spec).get("customer")
    folder = _customer_folder(conn, customer, safe_folder_name(customer))
    try:
        os.makedirs(folder, exist_ok=True)      # an unreachable Z: is slow to fail, so find out before the claim locks the database
    except OSError as e:
        raise ProofError(f"The PDF could not be saved to {folder}: {e}")
    # Claimed before the file is written: a second press of Make PDF stops here, so it can't touch the first one's file.
    if not conn.execute("UPDATE proof_versions SET state='awaiting' WHERE id=? AND state='draft' AND spec IS ?",
                        (version_id, base)).rowcount:
        raise _lost_race(conn, version_id)
    _take_details(conn, pid, spec, who, now)
    path, sha = _file_pdf(conn, customer, bytes(pdf), v["pf_number"], now)
    try:
        conn.execute("UPDATE proof_versions SET pdf_path=?, sha256=?, proof_date=?, notes=?, made_by=? WHERE id=?",
                     (path, sha, f"{now:%Y-%m-%d}", str(spec["fields"].get("notes") or "").strip() or None, who, version_id))
        conn.execute("UPDATE proofs SET updated_at=? WHERE id=?", (_ts(now), pid))
        log(conn, "pdf", now, pid, version_id, who, f"Version {v['n']}: {path} (SHA-256 {sha})")
        _supersede_older(conn, pid, version_id, who, now)
        ASKS.filed(conn, pid, version_id)
    except Exception:
        try: os.remove(path)
        except OSError: pass
        raise
    return {"proof_id": pid, "version_id": version_id, "pf_number": v["pf_number"]}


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


def get(conn, proof_id, now=None):
    p = conn.execute(f"SELECT * FROM ({_BASE}) p WHERE p.id=?", (proof_id,)).fetchone()
    if not p:
        return None
    versions = []
    for r in conn.execute("SELECT * FROM proof_versions WHERE proof_id=? ORDER BY n DESC", (proof_id,)):
        v = dict(r)
        v["file_ok"] = bool(v["pdf_path"]) and os.path.isfile(v["pdf_path"])
        if any(x["spec"] for x in versions):
            v["spec"] = None                # Revise needs only the newest label, and each can hold 2 MB of pictures
        v["renewal"] = RENEW.assess(v, now or datetime.now())
        versions.append(v)
    entries = [dict(r) for r in conn.execute("SELECT * FROM proof_log WHERE proof_id=? ORDER BY id DESC", (proof_id,))]
    near = lambda sql, x: [dict(r) for r in conn.execute(f"SELECT id, customer, item FROM proofs WHERE {sql}=?", (x,))]
    return {"proof": {**dict(p), "label_size": shown_size(p["label_size"])}, "versions": versions, "log": entries,
            "asks": ASKS.of_proof(conn, proof_id),
            "replaces": (near("id", p["replaces_id"]) or [None])[0], "replaced_by": (near("replaces_id", proof_id) or [None])[0]}


def check_file(v):
    """Is a version's PDF still the file that was filed? "same", "changed", "missing", or "unknown" when it was never fingerprinted."""
    if not v["pdf_path"]:
        return "missing"
    try:
        sha = hashlib.sha256()
        with open(v["pdf_path"], "rb") as f:
            for block in iter(lambda: f.read(1 << 20), b""):
                sha.update(block)
    except OSError:
        return "missing"
    return "unknown" if not v["sha256"] else "same" if sha.hexdigest() == v["sha256"].lower() else "changed"


# --- search: every word typed must be found somewhere in the proof's own details or those of its versions --------

_NUM = r"(?:\d+(?:\.\d+)?|\.\d+)"
_SIZE = re.compile(rf"({_NUM})\s*[x×]\s*({_NUM})")


def _norm(text):
    """Lower case, apostrophes dropped, punctuation turned into spaces; a decimal point stays."""
    t = re.sub(r"['’]", "", str(text).lower())
    t = re.sub(r"\.(?!\d)", " ", t)
    return " ".join(re.sub(r'[-/\\&,#():;"{}\[\]]', " ", t).split())


def _documents(conn):
    """{proof id: what a search can match}."""
    docs = {}

    def add(doc, *values):
        for v in values:
            if v not in (None, ""):
                doc["text"].append(_norm(v))
                doc["sizes"].update((float(a), float(b)) for a, b in _SIZE.findall(str(v).lower()))

    for p in conn.execute("SELECT * FROM proofs"):
        doc = docs[p["id"]] = {"text": [], "sizes": set(), "pf": []}
        add(doc, *(p[k] for k in FIELDS if k != "kind"), *NAMES.spellings(p["customer"]), shown_size(p["label_size"]), _KIND_TO_SHEET.get(p["kind"]),
            p["updated_at"][:10])
        if p["width"] is not None and p["height"] is not None:
            doc["sizes"].add((p["width"], p["height"]))
            add(doc, f"{p['width']:g}", f"{p['height']:g}")
    for v in conn.execute("SELECT * FROM proof_versions"):
        doc = docs.get(v["proof_id"])
        if doc is None:
            continue
        doc["pf"].append(_norm(v["pf_number"]))
        folder = re.split(r"[\\/]", v["pdf_path"] or "")[-2:-1]
        add(doc, STATE_LABEL[v["state"]], v["proof_date"], v["notes"], v["approved_by"], v["approval_ref"],
            v["approved_on"], v["made_by"], *(f for f in folder if not f.startswith("PF-")))
    from jobmanager.proofs import proof_jobs                                   # it needs this module first
    jobs = proof_jobs.tickets(conn)
    for pid, doc in docs.items():
        doc["jobs"] = jobs.get(pid, set())
        doc["words"] = {w for t in doc["text"] for w in t.split()}
    return docs


def _found(word, doc, typos):
    if word in doc["jobs"]:                             # a whole job or ticket number only: part of one would hit UPCs
        return True
    size = _SIZE.fullmatch(word)
    if size and (float(size[1]), float(size[2])) in doc["sizes"]:
        return True
    w = _norm(word)
    if not w:
        return True
    if re.fullmatch(_NUM, w) and "." in w:              # 2.91 must not be found inside 12.91
        return any(re.search(rf"(?<![\d.]){re.escape(w)}", t) for t in doc["text"])
    if any(w in t for t in doc["text"]):
        return True
    if len(w) >= 6 or w.startswith("pf"):               # short numbers would hit PF numbers by chance
        if any(w in pf for pf in doc["pf"]):
            return True
    if not re.search("[a-z]", w):
        return False
    squashed = w.replace(" ", "")                       # "abr" finds AB&R, "eos430" finds EOS-430
    if any(squashed in t.replace(" ", "") for t in doc["text"]):
        return True
    # A typo, in words of letters only: a near miss on a number or a code could pick the wrong proof.
    return typos and len(w) >= 4 and w.isalpha() and bool(difflib.get_close_matches(w, doc["words"], 1, 0.8))


def _matching(conn, q):
    """(ids of the proofs matching q, True when only close spellings matched)."""
    words = _SIZE.sub(r"\1x\2", q.lower()).split()
    docs = _documents(conn)
    for typos in (False, True):
        ids = [i for i, doc in docs.items() if all(_found(w, doc, typos) for w in words)]
        if ids:
            return ids, typos
    return [], False


def search(conn, q="", state="", customer="", label_size="", kind="", sort="customer", desc=False, page=1, per=50, renewal="", now=None, first=""):
    where, args, close = [], [], False
    if (q or "").strip():
        ids, close = _matching(conn, q)
        where.append("p.id IN (SELECT value FROM json_each(?))")
        args.append(json.dumps(ids))
    if state:
        where.append("EXISTS (SELECT 1 FROM proof_versions v WHERE v.proof_id=p.id AND v.state=? AND v.state != 'superseded')")
        args.append(state)
    if customer:
        where.append("lower(trim(p.customer)) IN (SELECT value FROM json_each(?))")
        args.append(json.dumps([n.strip().lower() for n in NAMES.spellings(customer)]))
    if label_size:
        conn.create_function("shown_size", 1, shown_size, deterministic=True)
        where.append("lower(shown_size(p.label_size))=lower(shown_size(?))"); args.append(label_size)
    if kind:
        where.append("p.kind=?"); args.append(kind)
    now = now or datetime.now()
    if renewal:
        where.append("p.id IN (SELECT value FROM json_each(?))")
        args.append(json.dumps([i for i, r in RENEW.by_proof(conn, now).items() if r["status"] == renewal]))
    cond = (" WHERE " + " AND ".join(where)) if where else ""
    total = conn.execute(f"SELECT COUNT(*) FROM ({_BASE}) p{cond}", args).fetchone()[0]
    per = min(200, max(10, int(per or 50)))
    pages = max(1, math.ceil(total / per))
    page = min(pages, max(1, int(page or 1)))
    order = _SORTS.get(sort, _SORTS["customer"]).format(d="DESC" if desc else "ASC")
    rows = conn.execute(f"SELECT * FROM ({_BASE}) p{cond} ORDER BY lower(trim(p.customer)) IN (SELECT value FROM json_each(?)) DESC, {order}, p.id LIMIT ? OFFSET ?",
                        (*args, json.dumps([n.strip().lower() for n in NAMES.spellings(first)] if first.strip() else []), per, (page - 1) * per)).fetchall()
    distinct = lambda col: [r[0] for r in conn.execute(
        f"SELECT MIN({col}) FROM proofs WHERE {col} IS NOT NULL AND {col} != '' "
        f"GROUP BY lower({col}) ORDER BY lower({col})")]
    return {"proofs": _listed(conn, rows, now),
            "total": total, "page": page, "pages": pages, "per": per, "customers": NAMES.once(distinct("customer")),
            "sizes": sorted({shown_size(s) for s in distinct("label_size")}, key=str.lower),
            "close": close and total > 0}


def listed(conn, ids, now):
    """These proofs as search() lists them, the last changed first."""
    ids = list(ids)
    found = conn.execute(f"SELECT * FROM ({_BASE}) p WHERE p.id IN (SELECT value FROM json_each(?)) ORDER BY p.updated_at DESC, p.id DESC",
                         (json.dumps(ids),)).fetchall()
    return _listed(conn, found, now)


def _listed(conn, found, now):
    renewals = RENEW.by_proof(conn, now, [r["id"] for r in found])
    return [{**dict(r), "label_size": shown_size(r["label_size"]), "renewal": renewals.get(r["id"])} for r in found]


def upc_key(upc):
    """A UPC as its digits without leading zeros, so 12, 13 and 14 digit spellings match. "" when it isn't one."""
    d = re.sub(r"[\s-]", "", str(upc or ""))
    return d.lstrip("0") if re.fullmatch(r"\d{11,14}", d) else ""


def by_upc(conn):
    """{UPC key: its proofs, ("id", proof id): that proof}, each {"id", "customer", "approved": version or None, "waiting": bool}. Waiting: a version newer
    than the approved one is awaiting approval. Drafts don't count, and a proof with neither is left out."""
    proofs = {}
    for v in conn.execute("""SELECT p.id, p.customer, p.item, p.label_size, p.inlay, p.description, v.pf_number, v.state, v.pdf_path, v.sha256,
                                    COALESCE(v.approved_on, v.proof_date, '') AS date, json_extract(v.spec, '$.fields.printcolor')
                                      || CASE WHEN json_extract(v.spec, '$.fields.printribbon') <> '' THEN ' (' || json_extract(v.spec, '$.fields.printribbon') || ' ribbon)' ELSE '' END AS color
                               FROM proofs p JOIN proof_versions v ON v.proof_id=p.id
                              WHERE v.state IN ('approved','awaiting') ORDER BY p.id, v.n"""):
        p = proofs.setdefault(v["id"], {"id": v["id"], "item": v["item"], "customer": v["customer"], "approved": None, "waiting": False})
        if v["state"] == "approved":
            p.update(approved=dict(v), waiting=False)
        else:
            p["waiting"] = True
    out = {}
    for p in proofs.values():
        out["id", p["id"]] = [p]
        if upc_key(p["item"]):
            out.setdefault(upc_key(p["item"]), []).append(p)
    return out


def for_job(proofs, upc, customer, proof_id=None):
    """A job's proofs out of by_upc(): the one chosen for it, else this customer's when they have one, approved or not, else anyone's for that UPC
    (customer names often differ between a job and its proof)."""
    if proof_id:
        return proofs.get(("id", proof_id), [])
    mine = proofs.get(upc_key(upc), [])
    return [p for p in mine if same_customer(p, customer)] or mine


def same_customer(p, customer):
    return NAMES.same(p["customer"], customer)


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
            SELECT id FROM proof_versions WHERE proof_id = p.id AND state NOT IN ('superseded', 'draft')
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

"""
proof_files.py: new proof PDFs that turn up in the customer folders
===================================================================
Looks through the proofs folder for files the Proofs screen doesn't know, and reads what it can from each one so a person
can file it. Looking only reads the folder; nothing is moved or changed there. Filing goes through proof_library, which
saves its own copy, so the file that was found stays where it is.
"""
import hashlib
import io
import json
import os
import re
import threading
from datetime import datetime

import db as DB
from jobmanager.proofs import proof_library as PLIB
from jobmanager.proofs.proof_library import ProofError
from safe import explain

SIZE_LIMIT = 60_000_000
_WORD = (".doc", ".docx", ".docm")
_PF = re.compile(r"PF-[0-9A-F]{16}")
_NUM = r"(\d*\.?\d+)"
_LABEL_SIZE = re.compile(rf'{_NUM}\s*(?:"|″|in(?:ch(?:es)?)?)?\s*[x×]\s*{_NUM}\s*(mm|cm)?', re.I)
# What a line or a form field is called on the team's proofs, old and new, without spaces or punctuation.
_NAMES = {"customer": "customer", "customername": "customer", "upc": "item", "upcnumber": "item", "eannumber": "item", "gtinnumber": "item",
          "upcitemnumber": "item", "upcoritemnumber": "item", "itemnumber": "item", "partnumber": "item", "item": "item",
          "itemdescription": "description", "partdescription": "description", "labelsize": "size", "inlay": "inlay",
          "approvaldate": "approved_on", "dateapproved": "approved_on", "approvedby": "approved_by"}
_LINE = re.compile(r"(?im)^\s*(customer(?: name)?|(?:upc|ean|gtin)(?: number)?|upc\s*(?:/|or)\s*item number|item number|part number|"
                   r"(?:item|part) description|label size|inlay|approval date|approved by)\s*(?::|\s)\s*(\S[^\r\n]{0,180})$")
_scan = {"running": False, "done": 0, "total": 0, "at": None, "error": None}
_lock = threading.Lock()


def _key(path):
    return os.path.normcase(os.path.normpath(path))


def _day(text):
    for fmt in ("%Y-%m-%d", "%m/%d/%Y", "%m/%d/%y"):
        try:
            return datetime.strptime(text.strip(), fmt).strftime("%Y-%m-%d")
        except ValueError:
            pass
    return None


def _tidy(raw):
    """{customer, item, description, width, height, inlay, approved_on, approved_by} from the text found beside each name."""
    out = {k: " ".join(raw[k].split())[:180] for k in ("customer", "item", "description", "inlay", "approved_by")
           if raw.get(k, "").strip() and raw[k].strip().lower() not in ("n/a", "none", "-", "tbd")}
    if out.get("item"):
        out["item"] = PLIB._upc_digits(out["item"]) if re.fullmatch(r"[\d\s-]{11,20}", out["item"]) and PLIB._upc_digits(out["item"]) else out["item"][:80]
    m = _LABEL_SIZE.search(raw.get("size", ""))
    if m:
        per = {"mm": 25.4, "cm": 2.54}.get((m[3] or "").lower(), 1)
        w, h = (round(float(x) / per, 3) for x in m.groups()[:2])
        if w > 0 and h > 0:
            out.update(width=w, height=h)
    if _day(raw.get("approved_on", "")):
        out["approved_on"] = _day(raw["approved_on"])
    return out


def read_hints(data, name=""):
    """What a PDF says about itself, only ever a suggestion. Raises ProofError when it can't be read."""
    from pypdf import PdfReader
    if data[:4] != b"%PDF":
        raise ProofError("This is not a readable PDF")
    try:
        r = PdfReader(io.BytesIO(data))
        if r.is_encrypted:
            raise ProofError("Locked with a password")
        text = "\n".join(p.extract_text() or "" for p in r.pages[:3])
        fields = {k: str(f.get("/V") or "").lstrip("/") for k, f in (r.get_fields() or {}).items()}
    except ProofError:
        raise
    except Exception:                                    # pypdf raises all sorts on a damaged file
        raise ProofError("This PDF is damaged or can't be read")
    raw = {}
    for m in _LINE.finditer(text):
        raw.setdefault(_NAMES[re.sub(r"[^a-z]", "", m[1].lower())], m[2])
    for k, v in fields.items():                          # a form field is surer than the text around it
        k = _NAMES.get(re.sub(r"[^a-z]", "", k.lower()))
        if k and v.strip():
            raw[k] = v
    out = _tidy(raw)
    pfs = set(_PF.findall(name.upper())) or set(_PF.findall(text))
    if len(pfs) == 1:
        out["pf"] = pfs.pop()
    if fields.get("Changes needed") == "Yes":
        out["changes"] = " ".join(fields.get("Changes", "").split())[:500] or "Changes needed"
    return out


def _walk(root):
    """Every PDF and Word file in the customer folders: (path, stat). Folders starting with _ or . are the app's own."""
    for folder, dirs, names in os.walk(root):
        dirs[:] = sorted(d for d in dirs if d[0] not in "_." and not os.path.islink(os.path.join(folder, d)))
        for n in sorted(names):
            if n[0] in "~." or not n.lower().endswith((".pdf", *_WORD)):
                continue
            path = os.path.join(folder, n)
            try:
                if not os.path.islink(path):
                    yield path, os.stat(path)
            except OSError:
                pass


def _look(path, size):
    """(sha256, problem, hints) of one file."""
    if path.lower().endswith(_WORD):
        return None, "A Word file with no PDF. Save it as a PDF to file it", {}
    if size > SIZE_LIMIT:
        return None, "This PDF is too big", {}
    try:
        with open(path, "rb") as f:
            data = f.read()
        sha = hashlib.sha256(data).hexdigest()
        return sha, None, read_hints(data, os.path.basename(path))
    except OSError:
        return None, "This file can't be opened right now", {}
    except ProofError as e:
        return sha, explain(e), {}


def scan(progress=lambda done, total: None):
    """Bring the list up to date with the folder. Only files that are new or changed since the last look are opened."""
    root = PLIB.PROOF_ROOT
    if not root or not os.path.isdir(root):
        raise ProofError(f"The proofs folder can't be reached: {root or 'none is set'}")
    with DB.connect() as conn:
        known = {_key(r[0]) for r in conn.execute("SELECT pdf_path FROM proof_versions WHERE pdf_path IS NOT NULL")}
        have = {_key(r["path"]): r for r in conn.execute("SELECT * FROM proof_files")}
    found, todo = set(), []
    for path, st in _walk(root):
        k, r = _key(path), have.get(_key(path))
        if k in known or path.lower().endswith(_WORD) and os.path.isfile(os.path.splitext(path)[0] + ".pdf"):
            continue
        found.add(k)
        if not r or (r["size"], r["mtime"]) != (st.st_size, st.st_mtime) or (r["problem"] and not r["sha256"]):
            todo.append((path, st))
    new = []
    for i, (path, st) in enumerate(todo):
        progress(i, len(todo))
        new.append((path, st.st_size, st.st_mtime, *_look(path, st.st_size)))
    now = PLIB._ts(datetime.now())
    with DB.connect() as conn:
        # A folder that can't be read for a moment must not lose what was hidden: only files looked for one by one are dropped.
        for k, r in have.items():
            if k not in found and (k in known or os.path.isdir(os.path.dirname(r["path"])) and not os.path.exists(r["path"])):
                conn.execute("DELETE FROM proof_files WHERE id=?", (r["id"],))
        for path, size, mtime, sha, problem, hints in new:
            old = have.get(_key(path))
            same = old and old["sha256"] == sha            # touched but not changed: stays hidden if it was
            conn.execute("""INSERT INTO proof_files (path, size, mtime, sha256, problem, hints, found_at) VALUES (?,?,?,?,?,?,?)
                            ON CONFLICT(path) DO UPDATE SET size=excluded.size, mtime=excluded.mtime, sha256=excluded.sha256,
                            problem=excluded.problem, hints=excluded.hints""", (path, size, mtime, sha, problem, json.dumps(hints), now))
            if old and not same:
                conn.execute("UPDATE proof_files SET hidden_by=NULL, hidden_at=NULL, found_at=? WHERE path=?", (now, path))
        conn.commit()
    return len(new)


def status():
    return dict(_scan)


def start_scan():
    """Look in the background, unless that is already happening. Returns the thread, or None."""
    with _lock:
        if _scan["running"]:
            return None
        _scan.update(running=True, done=0, total=0, error=None)

    def run():
        try:
            scan(lambda done, total: _scan.update(done=done, total=total))
        except ProofError as e:
            _scan["error"] = explain(e)
        except Exception as e:
            _scan["error"] = f"The folder could not be read: {explain(e)}"
        finally:
            _scan.update(running=False, at=PLIB._ts(datetime.now()))
    t = threading.Thread(target=run, daemon=True, name="proof-files")
    t.start()
    return t


_OPEN = """FROM proof_files f WHERE NOT EXISTS (SELECT 1 FROM proof_versions v WHERE v.sha256 = f.sha256) AND f.hidden_at IS {} NULL"""


def count(conn):
    return conn.execute("SELECT COUNT(*) " + _OPEN.format("")).fetchone()[0]


def import_first(conn):
    """True while the old registry is still to be imported: until then its proofs would all look new."""
    return bool(PLIB.PROOF_REGISTRY) and os.path.isfile(PLIB.PROOF_REGISTRY) \
        and not conn.execute("SELECT 1 FROM proof_versions WHERE source='registry'").fetchone()


def _customer(conn, path):
    """The customer whose proofs are filed in this folder, else the folder's own name."""
    try:
        parts = os.path.relpath(path, PLIB.PROOF_ROOT).split(os.sep)
    except ValueError:                                   # another drive: the proofs folder was changed
        return ""
    if len(parts) < 2 or parts[0] == "..":
        return ""
    folder = _key(os.path.join(PLIB.PROOF_ROOT, parts[0]))
    for r in conn.execute("""SELECT p.customer, v.pdf_path FROM proof_versions v JOIN proofs p ON p.id=v.proof_id
                             WHERE v.pdf_path IS NOT NULL ORDER BY v.id DESC"""):
        if _key(os.path.dirname(r["pdf_path"])) == folder:
            return r["customer"]
    return parts[0]


def _signed(conn, pf):
    """The version this file is a copy of, when it carries the number of one of ours."""
    r = conn.execute("""SELECT v.id AS version_id, v.proof_id, v.n, v.state, v.pf_number, p.customer, p.item FROM proof_versions v
                        JOIN proofs p ON p.id=v.proof_id WHERE v.pf_number=?""", (pf,)).fetchone() if pf else None
    return dict(r) if r else None


def _public(conn, r):
    hints = json.loads(r["hints"] or "{}")
    fields = {k: hints.get(k) for k in ("customer", "item", "description", "width", "height", "inlay")}
    fields["customer"] = _customer(conn, r["path"]) or fields["customer"]
    if not fields["item"]:                               # a UPC in the file's name
        codes = {PLIB._upc_digits(d) for d in re.findall(r"(?<!\d)\d{12,14}(?!\d)", os.path.basename(r["path"]))} - {""}
        fields["item"] = codes.pop() if len(codes) == 1 else None
    signed = _signed(conn, hints.get("pf"))
    pid = signed["proof_id"] if signed else fields["customer"] and fields["item"] and PLIB._taken(conn, fields["customer"], fields["item"])
    p = pid and conn.execute("SELECT id, customer, item FROM proofs WHERE id=?", (pid,)).fetchone()
    try:
        folder = os.path.relpath(os.path.dirname(r["path"]), PLIB.PROOF_ROOT or ".")
    except ValueError:
        folder = os.path.dirname(r["path"])
    return {"id": r["id"], "name": os.path.basename(r["path"]), "folder": "" if folder == "." else folder, "path": r["path"], "problem": r["problem"],
            "date": f"{datetime.fromtimestamp(r['mtime']):%Y-%m-%d}", "found_at": r["found_at"], "hidden_by": r["hidden_by"], "fields": fields, "signed": signed,
            "proof": dict(p) if p else None, "approved_on": hints.get("approved_on"), "approved_by": hints.get("approved_by"), "changes": hints.get("changes")}


def listing(conn, hidden=False):
    rows = conn.execute("SELECT f.* " + _OPEN.format("NOT" if hidden else "") + " ORDER BY f.problem IS NOT NULL, f.mtime DESC, f.id").fetchall()
    return {"rows": [_public(conn, r) for r in rows[:300]], "total": len(rows), "count": count(conn),
            "hidden": conn.execute("SELECT COUNT(*) " + _OPEN.format("NOT")).fetchone()[0], "scan": status(), "import_first": import_first(conn)}


def path_of(conn, file_id):
    r = conn.execute("SELECT * FROM proof_files WHERE id=?", (file_id,)).fetchone()
    if not r:
        raise ProofError("That file is no longer in the list.", 404)
    return r


def hide(conn, ids, hidden, who, now):
    """Take files off the list, or put them back. The files themselves are left alone."""
    if not isinstance(ids, list) or not ids or not all(type(i) is int for i in ids) or not isinstance(hidden, bool):
        raise ProofError("Choose the files first.")
    n = conn.execute("UPDATE proof_files SET hidden_by=?, hidden_at=? WHERE id IN (SELECT value FROM json_each(?))",
                     (who if hidden else None, PLIB._ts(now) if hidden else None, json.dumps(ids))).rowcount
    PLIB.log(conn, "file", now, None, None, who, f"{n} new PDF{'' if n == 1 else 's'} {'hidden' if hidden else 'put back on the list'}")
    return {"changed": n}


def _data(r):
    """The file's bytes, if it is still the one the person looked at."""
    if r["problem"]:
        raise ProofError(r["problem"] + ".")
    try:
        with open(r["path"], "rb") as f:
            data = f.read()
    except OSError as e:
        raise ProofError(f"The file can't be opened right now: {explain(e)}")
    if hashlib.sha256(data).hexdigest() != r["sha256"]:
        raise ProofError("This file has changed since it was found. Press Look now and check it again.", 409)
    return data


def file(conn, file_id, d, who, now):
    """File one PDF. d["as"]: "new" (with the proof's fields, and "replaces"), "version" (of d["proof_id"]), or "signed": the customer's
    signed copy of a version that is waiting, which approves it. An approval goes with the other two when d["on"] is set."""
    r = path_of(conn, file_id)
    how, text = d.get("as"), lambda k: d[k].strip() if isinstance(d.get(k), str) else ""
    data = _data(r)
    if conn.execute("SELECT 1 FROM proof_versions WHERE sha256=?", (r["sha256"],)).fetchone():
        raise ProofError("This PDF has been filed already.", 409)
    if how == "signed":
        v = _signed(conn, json.loads(r["hints"] or "{}").get("pf"))
        if not v:
            raise ProofError("This file has no proof number on it that is on the Proofs screen.")
        PLIB.approve(conn, v["version_id"], text("on"), text("by"), f"Signed copy: {r['path']}", who, now)
        conn.execute("UPDATE proof_files SET hidden_by=?, hidden_at=? WHERE id=?", (who, PLIB._ts(now), r["id"]))
        return {k: v[k] for k in ("proof_id", "version_id", "pf_number")}
    day = _day(text("date")) or f"{datetime.fromtimestamp(r['mtime']):%Y-%m-%d}"
    if day > f"{now:%Y-%m-%d}":
        raise ProofError("The artwork date is in the future.")
    ok = PLIB.clean_approval(text("on"), text("by"), text("reference")) if text("on") or d.get("approved") is True else None
    if how == "new":
        out = PLIB.add_proof(conn, {k: d.get(k) for k in PLIB.FIELDS if k not in ("kind", "label_size")}, data, who, now, text("note"))
    elif how == "version" and type(d.get("proof_id")) is int:
        out = PLIB.add_version(conn, d["proof_id"], data, who, now, text("note"))
    else:
        raise ProofError("Choose a new proof or a new version.")
    try:
        conn.execute("UPDATE proof_versions SET proof_date=? WHERE id=?", (day, out["version_id"]))
        PLIB.log(conn, "file", now, out["proof_id"], out["version_id"], who, f"Filed from {r['path']}")
        if how == "new" and type(d.get("replaces")) is int:
            PLIB.set_replaces(conn, out["proof_id"], d["replaces"], who, now)
        if ok:
            PLIB.approve(conn, out["version_id"], *ok, who, now)
    except Exception:                                    # the database forgets the proof, so its copy must go too
        path = conn.execute("SELECT pdf_path FROM proof_versions WHERE id=?", (out["version_id"],)).fetchone()[0]
        try: os.remove(path)
        except OSError: pass
        raise
    return out

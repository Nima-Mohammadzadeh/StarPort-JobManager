"""
proofs.py — find the customer's approved proof for a UPC, copy it into the job, print it
=======================================================================================
Approved proofs come from two places: the Proofs screen (proof_library.py) and, for proofs that were never imported
there, the old master workbook (Proof_Registry.xlsx, sheet "Proof Registry", one approved proof PDF per row).

When a job with a UPC is created:
  1. find the approved proof for that UPC (leading zeros ignored): this customer's before another's, then the newest,
  2. copy its PDF into the job's Proof folder and check the copy against the saved SHA-256,
  3. print the copy on the host PC's default printer.
A workbook row whose proof number is on the Proofs screen is skipped: approving and undoing happen there.

Nothing here can stop a job being made: the registry is only ever read (never written), and every
problem comes back as a plain message for the job's warnings. No registry file, no proof, no message.
"""
import os
import re
import shutil
import hashlib
import threading
import subprocess
from datetime import datetime

import db as DB
from jobmanager.proofs import proof_library as PLIB
from jobmanager.proofs import proof_renewals as RENEW
from config import PROOF_REGISTRY, PROOF_AUTO_PRINT, PROOF_PRINT_COMMAND, SYSTEM
from safe import explain

SHEET = "Proof Registry"
HEADER = {"id": "Proof ID", "customer": "Customer", "kind": "UPC / Non-UPC", "item": "UPC / Item Number",
          "size": "Label Size", "date": "Date Last Modified", "pdf": "PDF Path", "src": "Source Path",
          "sha": "PDF SHA-256", "desc": "Item Description", "color": "Print Color"}   # Print Color: optional column
COLOR_FIELDS = ("printcolor", "ribboncolor", "coloredribbon")   # proof form field names, compared without case/spaces
_color_cache = {}

_lock = threading.Lock()
_cache = {"key": None, "by_upc": {}}


def _key(value):
    """The comparable form of a UPC / item number: digits only, no leading zeros, or None when it isn't a number."""
    s = str(value or "").strip()
    return s.lstrip("0") or "0" if s.isdigit() else None


def _load(path):
    """{upc key: [proof rows, newest first]}. Re-read only when the workbook changed."""
    st = os.stat(path)
    sig = (path, st.st_mtime_ns, st.st_size)
    with _lock:
        if _cache["key"] == sig:
            return _cache["by_upc"]
    from openpyxl import load_workbook
    wb = load_workbook(path, read_only=True, data_only=True)
    try:
        if SHEET not in wb.sheetnames:
            raise ValueError(f'the workbook has no "{SHEET}" sheet')
        rows = wb[SHEET].iter_rows(values_only=True)
        cols = None
        for r in rows:                                       # the header row is not always row 1
            if r and "Proof ID" in r and "UPC / Item Number" in r:
                cols = {h: r.index(name) for h, name in HEADER.items() if name in r}
                break
        if not cols or "item" not in cols or "pdf" not in cols:
            raise ValueError("the Proof Registry sheet is missing its UPC / Item Number or PDF Path column")
        by_upc = {}
        for r in rows:
            def get(k):
                i = cols.get(k)
                v = r[i] if i is not None and i < len(r) else None
                return "" if v is None else str(v).strip()
            k = _key(get("item"))
            if k and get("id").startswith("PF-"):
                by_upc.setdefault(k, []).append({h: get(h) for h in HEADER})
    finally:
        wb.close()
    for lst in by_upc.values():
        lst.sort(key=lambda p: p["date"], reverse=True)       # dates are ISO text: newest first
    with _lock:
        _cache.update(key=sig, by_upc=by_upc)
    return by_upc


def _hit(p):
    v = p["approved"]
    return {"id": v["pf_number"], "customer": p["customer"], "kind": "UPC", "item": v["item"], "size": v["label_size"] or "", "inlay": v["inlay"] or "",
            "date": v["date"], "pdf": v["pdf_path"] or "", "src": "", "sha": v["sha256"] or "", "desc": v["description"] or "",
            "color": v["color"] or "", "waiting": p["waiting"], "own": True}


def _chosen(proof_id):
    """find() for a proof a person chose for the job."""
    with DB.connect() as conn:
        p = next(iter(PLIB.for_job(PLIB.by_upc(conn), None, None, proof_id)), None)
        there = conn.execute("SELECT 1 FROM proofs WHERE id=?", (proof_id,)).fetchone()
        live = conn.execute("SELECT 1 FROM proof_versions WHERE proof_id=? AND state != 'superseded'", (proof_id,)).fetchone()
    if p and p["approved"]:
        note = f"Proof {p['approved']['pf_number']} is approved, but a newer version is waiting for approval." if p["waiting"] else ""
        return {"proof": _hit(p), "others": 0, "note": note, "status": "revising" if p["waiting"] else "found"}
    return {"proof": None, "others": 0, "status": "unapproved" if live else "missing",
            "note": "The proof chosen for this job is not approved yet." if live
                    else f"The proof chosen for this job was {'replaced' if there else 'deleted'}. Choose another."}


def find(upc, customer=None, proof_id=None):
    """The proof for this UPC: {"proof": row | None, "others": n, "note": text, "status"}. Status is what the job's
    proof_status becomes once its PDF is copied: found, revising (a newer version awaits approval), unapproved or missing.
    Raises nothing the caller must handle except OSError / ValueError, which mean the workbook could not be read
    and the Proofs screen had nothing for this UPC. proof_id: the proof chosen for the job, which wins over its UPC."""
    if proof_id:
        return _chosen(proof_id)
    with DB.connect() as conn:
        own = PLIB.for_job(PLIB.by_upc(conn), upc, customer)
        known = {r[0] for r in conn.execute("SELECT pf_number FROM proof_versions")}
    hits = [_hit(p) for p in own if p["approved"]]
    book = bool(PROOF_REGISTRY) and os.path.isfile(PROOF_REGISTRY)      # no workbook on this PC: quietly nothing from it
    if book:
        try:
            rows = _load(PROOF_REGISTRY).get(_key(upc), [])
        except Exception:
            if not own:
                raise
            rows = []
        # A customer with a proof of their own never gets another customer's, even while theirs waits for approval.
        theirs = any(PLIB.same_customer(p, customer) for p in own)
        hits += [p for p in rows if p["id"] not in known and (not theirs or PLIB.same_customer(p, customer))]
    waiting = any(p["waiting"] for p in own)
    if not hits:
        note = (f"The proof for UPC {upc} is not approved yet." if waiting
                else f"No proof for UPC {upc} on the Proofs screen or in the proof registry." if book or known else "")
        return {"proof": None, "others": 0, "note": note, "status": "unapproved" if waiting else "missing"}
    pick = max(hits, key=lambda p: (PLIB.same_customer(p, customer), p["date"][:10], p.get("own", False), p["date"]))
    notes = []
    if len(hits) > 1:
        notes.append(f"Found {len(hits)} proofs for UPC {upc}; used the newest ({pick['id']}, {pick['date']}). Check it is the right one.")
    revising = pick.get("waiting", waiting)
    if revising:
        notes.append(f"Proof {pick['id']} is approved, but a newer version is waiting for approval.")
    return {"proof": pick, "others": len(hits) - 1, "note": " ".join(notes), "status": "revising" if revising else "found"}


def print_color(proof):
    """The colored ribbon / print color the proof calls for: the one saved with the proof or in the registry's Print Color column,
    else the "Print Color" field of the proof PDF (the fillable proof template). "" when it says nothing
    or can't be read. Never raises."""
    if proof.get("color"):
        return proof["color"]
    path = next((p for p in (proof.get("pdf"), proof.get("src")) if p and str(p).lower().endswith(".pdf") and os.path.isfile(p)), None)
    if not path:
        return ""
    try:
        st = os.stat(path)
        sig = (path, st.st_mtime_ns, st.st_size)
        if sig not in _color_cache:
            from pypdf import PdfReader
            fields = PdfReader(path, strict=False).get_fields() or {}
            val = ""
            for name, f in fields.items():
                if re.sub(r"[^a-z0-9]", "", str(name).lower()) in COLOR_FIELDS:
                    val = str((f or {}).get("/V") or "").lstrip("/").strip()
                    if val:
                        break
            if len(_color_cache) > 500:
                _color_cache.clear()
            _color_cache[sig] = val
        return _color_cache[sig]
    except Exception:
        return ""


def _sha256(path):
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def copy_into(proof, job_dir):
    """Copy the proof PDF into <job_dir>/Proof. Returns (dest path or None, warning or None)."""
    src = next((p for p in (proof["pdf"], proof["src"]) if p and os.path.isfile(p)), None)
    if not src:
        return None, f"Proof {proof['id']} was found, but its PDF can't be found at {proof['pdf']}."
    if not src.lower().endswith(".pdf"):
        return None, f"Proof {proof['id']} is not a PDF ({os.path.basename(src)}), so it was not copied."
    folder = os.path.join(job_dir, "Proof")
    os.makedirs(folder, exist_ok=True)
    dest = os.path.join(folder, os.path.basename(src))
    tmp = dest + ".part"
    try:
        shutil.copyfile(src, tmp)
        os.replace(tmp, dest)
    except OSError as e:
        try: os.remove(tmp)
        except OSError: pass
        return None, f"The proof PDF could not be copied: {explain(e)}"
    warn = None
    want = (proof.get("sha") or "").lower()
    if want and _sha256(dest) != want:
        warn = (f"Proof {proof['id']} was copied, but the file no longer matches its saved checksum. "
                "It may have been edited since. Check it before it is used.")
    return dest, warn


def _find_pdf_printer():
    """A PDF program that can print to the default printer without the Windows "print" verb (which only exists
    when the PDF app registers one; Edge and some Reader installs don't). Returns an argv list builder or None."""
    pf = [os.environ.get(k) for k in ("ProgramFiles", "ProgramFiles(x86)", "LOCALAPPDATA")]
    pf = [p for p in pf if p]
    for base in pf:
        for rel in (r"SumatraPDF\SumatraPDF.exe", r"Programs\SumatraPDF\SumatraPDF.exe"):
            exe = os.path.join(base, rel)
            if os.path.isfile(exe):
                return lambda f, exe=exe: [exe, "-print-to-default", "-silent", f]
    for base in pf:
        for rel in (r"Adobe\Acrobat DC\Acrobat\Acrobat.exe", r"Adobe\Acrobat Reader DC\Reader\AcroRd32.exe",
                    r"Adobe\Acrobat Reader\Reader\AcroRd32.exe", r"Adobe\Acrobat Reader\Acrobat.exe",
                    r"Adobe\Reader 11.0\Reader\AcroRd32.exe"):
            exe = os.path.join(base, rel)
            if os.path.isfile(exe):
                return lambda f, exe=exe: [exe, "/t", f]            # Acrobat: print to the default printer, then close
    return None


NO_PRINTER_HELP = ("Windows has no PDF program set up to print. Install SumatraPDF (free) on this PC, or Adobe Reader, "
                   "and Job Manager will use it by itself. The proof is already in the job's Proof folder.")


def print_pdf(path):
    """Send the PDF to the host PC's default printer. Returns an error message, or None when it was handed to the printer.
    Order: the print_command from config.ini, then an installed SumatraPDF (silent) or Adobe, then Windows' own Print for PDFs."""
    try:
        if PROOF_PRINT_COMMAND:
            subprocess.Popen(PROOF_PRINT_COMMAND.replace("{file}", path))      # no shell: a file name is never read as a command
            return None
        if SYSTEM != "Windows":
            subprocess.Popen(["lp", path])
            return None
        build = _find_pdf_printer()                           # SumatraPDF prints with no window at all, so try it first
        if build:
            subprocess.Popen(build(path))
            return None
        try:
            os.startfile(path, "print")                       # the PDF app's own Print verb: default printer
            return None
        except OSError as first:
            if getattr(first, "winerror", None) != 1155:      # 1155 = no app has a Print command for PDFs
                raise
            return f"The proof was copied but not printed. {NO_PRINTER_HELP}"
    except Exception as e:
        return f"The proof was copied but could not be sent to the printer: {explain(e)}"


def _renewal_due(pf_number):
    with DB.connect() as conn:
        v = conn.execute("SELECT * FROM proof_versions WHERE pf_number=?", (pf_number,)).fetchone()
    r = RENEW.assess(v, datetime.now())
    return f"Proof {pf_number}: renewal required. {r['advice']}" if r and r["status"] == "required" else None


def attach(upc, customer, job_dir, print_it=None, printer=None, proof_id=None):
    """Everything above for one new job. Returns {"found", "status", "proof_id", "file", "printed", "warnings",
    "facts"} and never raises. facts: what the proof said when it was copied (see job_proof.py)."""
    out = {"found": False, "status": "missing", "proof_id": None, "color": "", "file": None, "printed": False, "warnings": [], "facts": None}
    try:
        r = find(upc, customer, proof_id)
        if r["note"]:
            out["warnings"].append(r["note"])
        p = r["proof"]
        if not p:
            out["status"] = r["status"]
            return out
        out.update(found=True, proof_id=p["id"], color=print_color(p))
        due = _renewal_due(p["id"])
        if due:
            out["warnings"].append(due)
        dest, warn = copy_into(p, job_dir)
        if warn:
            out["warnings"].append(warn)
        if not dest:
            return out
        out["file"], out["status"] = dest, r["status"]
        out["facts"] = {"customer": p["customer"], "item": p["item"], "size": p["size"], "inlay": p.get("inlay", ""),
                        "altered": bool(warn)}          # copied, but not the file its checksum was made from
        if PROOF_AUTO_PRINT if print_it is None else print_it:
            err = (printer or print_pdf)(dest)
            if err:
                out["warnings"].append(err)
            else:
                out["printed"] = True
    except Exception as e:
        out["warnings"].append(f"The proof registry could not be used: {explain(e)}")
    return out

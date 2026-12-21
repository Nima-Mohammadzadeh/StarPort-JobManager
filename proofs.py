"""
proofs.py — find the customer's approved proof for a UPC, copy it into the job, print it
=======================================================================================
The proof library keeps one master workbook (Proof_Registry.xlsx, sheet "Proof Registry"). Each row is
one approved proof PDF: customer, "UPC / Item Number", label size, "PDF Path", PDF SHA-256 ...

When a job with a UPC is created:
  1. find the proof whose "UPC / Item Number" is that UPC (leading zeros ignored),
  2. copy its PDF into the job's Proof folder and check the copy against the registry's SHA-256,
  3. print the copy on the host PC's default printer.

Nothing here can stop a job being made: the registry is only ever read (never written), and every
problem comes back as a plain message for the job's warnings. No registry file, no proof, no message.
"""
import os
import re
import shutil
import hashlib
import threading
import subprocess
import csv

from config import PROOF_REGISTRY, PROOF_AUTO_PRINT, PROOF_PRINT_COMMAND, PROOF_JOB_LINKS, SYSTEM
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


def find(upc, customer=None):
    """The proof for this UPC: {"proof": row | None, "others": n, "note": text}. Raises nothing the caller must handle
    except OSError / ValueError, which mean the registry could not be read."""
    if not PROOF_REGISTRY or not os.path.isfile(PROOF_REGISTRY):
        return {"proof": None, "others": 0, "note": ""}      # not set up on this PC: quietly nothing
    k = _key(upc)
    hits = _load(PROOF_REGISTRY).get(k, []) if k else []
    if not hits:
        return {"proof": None, "others": 0, "note": f"No proof for UPC {upc} in the proof registry."}
    same = [p for p in hits if customer and p["customer"].lower() == str(customer).strip().lower()]
    pick = (same or hits)[0]
    note = ""
    if len(hits) > 1:
        note = (f"The proof registry has {len(hits)} proofs for UPC {upc}; used the newest "
                f"({pick['id']}, {pick['date']}). Check it is the right one.")
    return {"proof": pick, "others": len(hits) - 1, "note": note}


def print_color(proof):
    """The colored ribbon / print color the proof calls for: the registry's Print Color column if it has one,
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
        return None, f"Proof {proof['id']} is in the registry but its PDF can't be found at {proof['pdf']}."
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
        warn = (f"Proof {proof['id']} was copied, but the file no longer matches the registry's checksum. "
                "It may have been edited after it was registered. Check it before it is used.")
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
            subprocess.Popen(PROOF_PRINT_COMMAND.replace("{file}", path), shell=(SYSTEM == "Windows"))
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


def attach(upc, customer, job_dir, print_it=None, printer=None):
    """Everything above for one new job. Returns {"found", "proof_id", "file", "printed", "warnings"} and never raises."""
    out = {"found": False, "proof_id": None, "color": "", "file": None, "printed": False, "warnings": []}
    try:
        r = find(upc, customer)
        if r["note"]:
            out["warnings"].append(r["note"])
        p = r["proof"]
        if not p:
            return out
        out.update(found=True, proof_id=p["id"], color=print_color(p))
        dest, warn = copy_into(p, job_dir)
        if warn:
            out["warnings"].append(warn)
        if not dest:
            return out
        out["file"] = dest
        if PROOF_AUTO_PRINT if print_it is None else print_it:
            err = (printer or print_pdf)(dest)
            if err:
                out["warnings"].append(err)
            else:
                out["printed"] = True
    except Exception as e:
        out["warnings"].append(f"The proof registry could not be used: {explain(e)}")
    return out


# ---- Job links: tell the Proof Library which proof belongs to which job ----------------------------------------
# The Proof Library reads <proof root>\_Job_Links\Job_Links.csv (it never writes it). One row per job number, and one
# per ticket so a scanned ticket finds it too. A row finds its proofs by Proof ID, else UPC / Item, else Customer and
# Label Size. Job Manager only ever adds rows; it never rewrites or removes what someone else put there.
LINK_HEADERS = ["Job Number", "Proof ID", "UPC / Item", "Customer", "Label Size"]
_link_lock = threading.Lock()


def _link_key(value):
    return " ".join(str(value or "").casefold().split())


def link_job(job_number, ticket=None, proof_id=None, upc=None, customer=None, label_size=None, path=None):
    """Add this job to the Proof Library's job links file, unless it is already there.
    Returns a warning, or None when it is written, already there, or the proof library isn't set up on this PC."""
    path = PROOF_JOB_LINKS if path is None else path
    if not path or not job_number:
        return None
    root = os.path.dirname(os.path.dirname(path))
    if not os.path.isdir(root):
        return None                                           # no proof library here (Z:\Proofs missing): quietly nothing
    row = [proof_id or "", upc or "", "" if (proof_id or upc) else (customer or ""), "" if (proof_id or upc) else (label_size or "")]
    numbers = [job_number] + ([ticket] if ticket and _link_key(ticket) != _link_key(job_number) else [])
    try:
        with _link_lock:
            have = set()
            new_file = not os.path.isfile(path) or os.path.getsize(path) == 0
            if not new_file:
                with open(path, newline="", encoding="utf-8-sig") as fh:
                    for r in csv.reader(fh):
                        if r:
                            have.add((_link_key(r[0]), tuple(x.strip() for x in r[1:5])))
            add = [[n] + row for n in numbers if (_link_key(n), tuple(row)) not in have]
            if not add:
                return None
            os.makedirs(os.path.dirname(path), exist_ok=True)
            ends_open = False
            if not new_file:
                with open(path, "rb") as fh:
                    fh.seek(-1, os.SEEK_END)
                    ends_open = fh.read(1) not in (b"\n", b"\r")     # last line typed by hand with no line break
            with open(path, "a", newline="", encoding="utf-8-sig" if new_file else "utf-8") as fh:
                if ends_open:
                    fh.write("\r\n")
                w = csv.writer(fh)
                if new_file:
                    w.writerow(LINK_HEADERS)
                w.writerows(add)
        return None
    except OSError as e:
        return (f"The job was not added to the Proof Library's job list ({path}): {explain(e)}. "
                "Opening the proof from the job will try again.")

"""
template_check.py: does the job's template match its approved proof?
====================================================================
Ready to run asks someone to look at the two side by side when the job has both a template with a picture and a proof.
Without a picture there is nothing to look at, so the app closes the Template line by itself as before.

Nothing extra is stored: the tick in job_ready names the template and the proof that were compared, so a tick
stops counting when either one changes.

The picture is of the file in Master Templates. The job prints from its own copy, so compare() also says when the two are
no longer the same file.
"""
import os
import re

from jobmanager import template_pictures as PICS
from jobmanager.proofs import proof_jobs as PJOBS
from jobmanager.proofs import proof_library as PLIB

HAS_PROOF = ("found", "revising", "added")
get_settings = dict                 # app.py puts its own here
CHANGED = "The template or the proof changed since this window was opened. Compare them again."


def base_name(job):
    """The template's own file name: the job's copy is '<JOB-####> - <template name>.btw'."""
    return re.sub(r"^JOB-\d+ - ", "", re.split(r"[\\/]", job.get("template_path") or "")[-1], flags=re.I)


class Library:
    """The templates and their pictures, read once and only when a job needs them. wait=False never waits for the
    shared drive (for lists)."""

    def __init__(self, conn, wait=True):
        self.conn, self.wait, self._rows = conn, wait, None

    def template(self, job):
        """(row, why there is none) for the job's template in Master Templates."""
        if self._rows is None:
            self._rows, self._added, self._settings = {}, PICS.added(), get_settings()
            for r in self.conn.execute("SELECT * FROM btw_templates WHERE active=1"):
                self._rows.setdefault(re.split(r"[\\/]", r["file_path"])[-1].lower(), []).append(dict(r))
        rows = self._rows.get(base_name(job).lower(), [])
        if len(rows) == 1:
            return rows[0], ""
        return None, "Two templates have this name, so the app can't tell which picture is right" if rows else "It is not in Master Templates under this name any more"

    def picture(self, row):
        return PICS.find(self._settings, row["id"], row["file_path"], self._added, wait=self.wait)


def view(conn, job, library):
    """What the checklist needs to know, or None when there is no template or proof to compare.
    needed: someone has to look. answer: what the tick says, for exactly this template and this proof."""
    if not job.get("template_path") or job.get("proof_status") not in HAS_PROOF:
        return None
    if job["proof_status"] == "added" or job.get("proof_kept"):         # someone was asked about this proof
        said = conn.execute("SELECT answer FROM job_ready WHERE job_id=? AND line='proof'", (job["id"],)).fetchone()
        if said and said["answer"] == "No proof needed":
            return None
    row, _ = library.template(job)
    proof = f"proof {job['proof_pf']}" if job.get("proof_pf") and job["proof_status"] != "added" else "the job's proof"
    return {"needed": bool(row and library.picture(row)), "answer": f"{os.path.splitext(base_name(job))[0]} matches {proof}"}


def proof_file(job):
    """The PDF to show: the one with the job's proof number, else the newest."""
    folder, pf = job.get("folder_path") or "", (job.get("proof_pf") or "").lower()
    if pf and job.get("proof_status") != "added":
        try:
            names = os.listdir(os.path.join(folder, "Proof"))
        except OSError:
            return None
        mine = [n for n in names if n.lower().endswith(".pdf") and re.search(rf"(?<![0-9a-z]){re.escape(pf)}(?![0-9a-z])", n.lower())]
        if mine:
            return os.path.join(folder, "Proof", max(mine))
    return PJOBS.newest_pdf(folder)


def name_notes(job):
    """Where the template's name (Customer_UPC_LabelSize) says another UPC or size than the job, in words."""
    name, out = os.path.splitext(base_name(job))[0], []
    upcs = re.findall(r"(?<!\d)\d{12,14}(?!\d)", name)
    if job.get("upc") and upcs and PLIB.upc_key(job["upc"]) not in {PLIB.upc_key(u) for u in upcs}:
        out.append(f"The template's name says UPC {upcs[0]}, but the job's UPC is {job['upc']}.")
    size = re.search(r"_(\d*\.?\d+\s*x\s*\d*\.?\d+)$", name, re.I)
    turned = size and "x".join(reversed(re.split("x", size[1], flags=re.I)))              # names give width and height in either order
    if size and not any(PLIB.sizes_fit(z, job.get("label_size")) for z in (size[1], turned)):
        out.append(f"The template's name says size {size[1]}, but the job's is {job['label_size']}.")
    return out


def copy_note(job, row):
    """In words, when the job's copy and the file in Master Templates are not the same any more. '' when they are,
    or when one of them can't be read."""
    try:
        mine, theirs = os.stat(job["template_path"]), os.stat(row["file_path"])
    except OSError:
        return ""
    if mine.st_size == theirs.st_size and abs(mine.st_mtime - theirs.st_mtime) <= 2:      # copied with its date
        return ""
    if theirs.st_mtime > mine.st_mtime:
        return "This template was changed in Master Templates after it was copied into the job. The job still has the older file."
    return "The job's copy was changed after it was copied. The picture shows the one in Master Templates, so check the changes in BarTender."

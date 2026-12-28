"""
rollprint.py — print the roll tracking sheet on the host PC, with no dialog
===========================================================================
A browser can only print without a dialog when it is started in a special way, which has to be set up on
every PC. Here the host PC does it instead, the same way as the proof:

  1. turn the job's roll tracking sheet (the HTML file in the job folder) into a PDF with Microsoft Edge
     or Chrome running headless (no window), saved as <job folder>\\Print\\Roll sheet.pdf,
  2. print that PDF on the host PC's default printer (proofs.print_pdf: SumatraPDF, Adobe or Windows).

Sheets are printed one after another by a background worker, so creating a job never waits for a printer.
A failure is written to the job's activity log, never raised: the job and its files are already saved.
"""
import os
import queue
import time
import pathlib
import shutil
import tempfile
import threading
import subprocess

from jobmanager.proofs import proofs
from config import SYSTEM, ROLL_SHEET_PRINT, PRINT_BROWSER
from safe import explain

_q = queue.Queue()
_worker = None
_guard = threading.Lock()


def find_browser():
    """Edge or Chrome on this PC (config.ini [printing] browser wins), or None."""
    if PRINT_BROWSER:
        return PRINT_BROWSER if os.path.isfile(PRINT_BROWSER) else None
    if SYSTEM != "Windows":
        return None
    roots = [os.environ.get(k) for k in ("ProgramFiles(x86)", "ProgramFiles", "LOCALAPPDATA")]
    for root in (r for r in roots if r):
        for rel in (r"Microsoft\Edge\Application\msedge.exe", r"Google\Chrome\Application\chrome.exe"):
            exe = os.path.join(root, rel)
            if os.path.isfile(exe):
                return exe
    return None


def host_prints():
    """True when new roll sheets are printed here (the browser must then not print them again)."""
    return ROLL_SHEET_PRINT == "host" and find_browser() is not None


def _finished(pdf):
    try:
        with open(pdf, "rb") as fh:
            fh.seek(max(0, os.path.getsize(pdf) - 1024))
            return b"%%EOF" in fh.read()
    except OSError:
        return False


def _browse(cmd, pdf, timeout):
    """Run the browser until it ends or the PDF is complete. Edge can stay open after writing the file, so it is closed here."""
    # Windows can set __COMPAT_LAYER; with it Edge starts a second copy of itself and the first ends before the PDF exists.
    env = {k: v for k, v in os.environ.items() if k.upper() != "__COMPAT_LAYER"}
    p = subprocess.Popen(cmd, env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    try:
        end = time.monotonic() + timeout
        while p.poll() is None and not _finished(pdf):
            if time.monotonic() > end:
                raise subprocess.TimeoutExpired(cmd, timeout)
            time.sleep(0.1)
    finally:
        if p.poll() is None:
            if SYSTEM == "Windows":      # its helper processes too, or they keep the profile folder in use
                subprocess.run(["taskkill", "/T", "/F", "/PID", str(p.pid)], capture_output=True)
            else:
                p.kill()
            p.wait(10)


def to_pdf(html_path, pdf_path, timeout=90, what="roll sheet"):
    """Render the page to a PDF with headless Edge/Chrome. Returns an error message (naming `what`) or None."""
    exe = find_browser()
    if not exe:
        return f"Edge or Chrome was not found on this PC, so the {what} could not be turned into a PDF."
    profile = tempfile.mkdtemp(prefix="jm_print_")             # its own profile: works while Edge is open
    tmp = pdf_path + ".part"
    try:
        cmd = [exe, "--headless=new", "--disable-gpu", "--no-first-run", "--no-default-browser-check",
               f"--user-data-dir={profile}", "--no-pdf-header-footer", "--print-to-pdf-no-header",
               f"--print-to-pdf={tmp}", pathlib.Path(os.path.abspath(html_path)).as_uri()]
        _browse(cmd, tmp, timeout)
        if not (os.path.isfile(tmp) and os.path.getsize(tmp) > 100):
            return f"The browser did not produce a PDF of the {what}."
        with open(tmp, "rb") as fh:
            if fh.read(5) != b"%PDF-":
                return f"The browser's output for the {what} was not a PDF."
        os.replace(tmp, pdf_path)
        return None
    except subprocess.TimeoutExpired:
        return f"Making the {what} PDF took longer than {timeout} seconds."
    except Exception as e:
        return f"The {what} PDF could not be made: {explain(e)}"
    finally:
        shutil.rmtree(profile, ignore_errors=True)
        try: os.remove(tmp)
        except OSError: pass


def _run(item):
    html_path, job_dir, label, note = item
    pdf = os.path.join(job_dir, "Print", "Roll sheet.pdf")
    os.makedirs(os.path.dirname(pdf), exist_ok=True)
    err = to_pdf(html_path, pdf) or proofs.print_pdf(pdf)
    note(f"Roll sheet for {label} " + (f"was not printed: {err}" if err else "sent to the printer"), bool(err))


def _loop():
    while True:
        item = _q.get()
        try:
            _run(item)
        except Exception as e:                                  # the worker must outlive any one sheet
            try: item[3](f"Roll sheet for {item[2]} was not printed: {explain(e)}", True)
            except Exception: pass
        finally:
            _q.task_done()


def submit(html_path, job_dir, label, note):
    """Queue one sheet. note(message, failed) is called when it has been handled."""
    global _worker
    with _guard:
        if _worker is None or not _worker.is_alive():
            _worker = threading.Thread(target=_loop, name="roll-sheet-printer", daemon=True)
            _worker.start()
    _q.put((html_path, job_dir, label, note))


def idle():
    """True when no sheet is queued or printing."""
    return not _q.unfinished_tasks


def wait_idle():
    """Block until everything queued has been handled (tests)."""
    _q.join()

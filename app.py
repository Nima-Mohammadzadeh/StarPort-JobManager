"""
Job Manager — encoding team edition
===================================
One job = one Radius ticket. Creating a job:
  1. reserves a job number
  2. allocates a serial range for the UPC (serial_registry, file-locked)
  3. creates  <customer>\\<label size>\\<date> - <ticket>\\{Data,Print,Proof}
  4. writes the encoding database file(s), checklist and QC sheet
  5. optionally copies a BarTender template into Print\\
  6. sets up the digital roll tracker

Everything else from the old app (inventory, audits, email, Zebra roll tags, analytics, template rules) was removed on purpose.
"""
import os
import re
import sys
import json
import hashlib
import hmac
import time
import shutil
import zipfile
import tempfile
import itertools
import threading
import traceback
import subprocess
import io
from collections import OrderedDict
import base64
import sqlite3
from html import escape
from datetime import datetime, timedelta
from types import SimpleNamespace

from flask import Flask, g, jsonify, render_template, request, send_file, abort, Response

from config import (update_password, DB_PATH, Z_DRIVE_BASE, Z_IS_DEFAULT, SERIAL_REGISTRY_DIR, THUMBNAIL_DIR, LABEL_FONTS_DIR, CONFIG_INI,
                    HOST, PORT, ADDRESS, SYSTEM, PROOF_AUTO_PRINT, READY_NEW_JOBS, UPDATE_CHECK, validate_and_prepare)
from jobmanager.output.generators import (qc_html_many, decode_epc, validate_upc, production_qty, roll_plan, roll_plan_plain, db_file_split,
                        generate_db_files, generate_go2_files, generate_cdo_files, generate_seq_files, DATA_SHEETS, GO2_SHEET, CDO_SHEET, SEQ_SHEET_KEYS, SEQ_FORMATS,
                        sheet_customer, qc_file_name, roll_plan_seq, read_go2_epcs, GO2_PREFIX, VENTURE_SHEET, VENTURE_PREFIX, CDO_EPC_LEN, go2_file_names, sheet_size_error, EPC_FILTERS, DEFAULT_FILTER, epc_filter, filter_text, generate_qc_sheet, qc_html, _safe_name, safe_folder_name, sheet_for_customer, sheet_columns)
import db as DB
from jobmanager import address as APPADDR, desktop_icon as ICONS, person_settings as PERSONS
from jobmanager.job_build import Build, Stop, refuse
import migrations as MIG
import serial_registry as R
import serial_store as SS
import sheet_serials as SHEETS_SEQ
import backup
from jobmanager.proofs import proofs as PROOFS
from jobmanager.proofs import proof_library as PLIB
from jobmanager.proofs import proof_pdf as PROOF_PDF
from jobmanager import proof_todo as PTODO
from jobmanager import template_pictures as PICS
from jobmanager import template_check as TCHECK
from jobmanager.proofs import proof_followups as FOLLOW
from jobmanager.proofs import proof_jobs as PJOBS
from jobmanager.proofs import proof_files as PFILES
from jobmanager.proofs import pantone as PANTONE
from jobmanager.proofs import proof_asks as PASKS
from safe import explain, inside
from jobmanager.output import rollprint as ROLLPRINT
from jobmanager import closed_days as CLOSED
from jobmanager.output import certificate as CERT
from jobmanager import closeout as CLOSE
from jobmanager.output import job_record as RECORD
from jobmanager import holds as HOLDS
from jobmanager import printer_loads as LOADS
from jobmanager import customer_names as NAMES
from jobmanager import customer_page as CUSTPAGE
from jobmanager import overtime as OVERTIME
from jobmanager import quality as QUALITY
from jobmanager import job_changes as CHANGES
from jobmanager import job_proof as JPROOF
from jobmanager import po_jobs as POJOBS
from jobmanager import job_open as JOPEN
from jobmanager import proof_data as PDATA
import host_stop
from jobmanager import ready as READY
from jobmanager import overage as OVERAGE
from jobmanager import roll_stops as STOPS
from jobmanager import same_order as SAME
from jobmanager import epc_sample as SAMPLE
from jobmanager import epc_read as EPC_READ
from jobmanager import attention as ATTN
from jobmanager import job_template as JTPL
from jobmanager import training as TRAINING
from jobmanager import changes as AWAY
from jobmanager import questions as ASK
from jobmanager import notices as NOTICES
from jobmanager import run_together as TOGETHER
from jobmanager import downtime as DOWN
from jobmanager import contacts as CONTACTS
from jobmanager import orders as ORDERS
from jobmanager.output.checklist_generator import generate_checklist_html
from jobmanager.output.packing_list import packing_list_html, pick_rolls
from jobmanager.lists import CUSTOMERS, LABEL_SIZES, RIBBONS
from jobmanager import stock_parts as STOCK
from jobmanager import roll_start as RSTART
from jobmanager import schedule_match as SCHEDULE
from jobmanager import setting_changes as SETLOG
from jobmanager import customer_items as ITEMS
from jobmanager import table_file as TABLE
from jobmanager import ribbon as RIBBON
from jobmanager import quantity as QTY
import custom_sheets as CUSTOM
from jobmanager import data_files as DFILES
from jobmanager import data_rolls as DATA_ROLLS
from jobmanager import lineup as LINEUP
from jobmanager import crew as CREW
from jobmanager import printer_care as CARE
from jobmanager import printer_problems as TROUBLE
from jobmanager import template_groups as TGROUPS
from jobmanager import template_zip as TZIP
from jobmanager.help import help_pages as HELP
from jobmanager.help import help_store as HELP_STORE
import update_check as UPDATES
from jobmanager import compress as COMPRESS
from jobmanager import calibrations as CAL

APP_VERSION = "4.3.0"
DEFAULT_TEMPLATE_DIR = r"Z:\3 Encoding and Printing Files\Master Templates"
STATUSES    = ["Pending", "In Progress", "On Hold", "Complete", "Cancelled"]
JUNK_PO     = {"0", "00", "000", "na", "n/a", "none", "-", "--", "tbd", "x"}
EDITABLE    = ["title", "job_ticket", "customer", "status", "due_date", "notes",
               "inlay_type", "part_number", "po_number", "label_size", "ribbon", "material", "ribbon_color"]

app = Flask(__name__)
app.config["MAX_CONTENT_LENGTH"] = 250 * 1024 * 1024   # uploads into job folders
COMPRESS.install(app)                                   # pages and lists go out gzip-compressed

STOP_WAIT_SECONDS = 60          # how long the updater's stop waits for saves and backups to finish


@app.before_request
def _count_save():
    """Saves are counted, so a stop for an update waits for them and lets no new one start."""
    if request.method in ("GET", "HEAD", "OPTIONS") or request.path == "/api/host/stop":
        return None
    if not host_stop.GATE.enter():
        return jsonify({"error": "Job Manager is updating. Try again in a few minutes."}), 503
    g.counted_save = True
    return None


@app.teardown_request
def _save_done(_exc):
    if g.pop("counted_save", False):
        host_stop.GATE.leave()


@app.route("/api/host/stop", methods=["POST"])
def api_host_stop():
    """update.py asks the app to close. Only from this PC, with the token written at start."""
    if request.remote_addr not in ("127.0.0.1", "::1", HOST) or not host_stop.token_matches(request.headers.get("X-Stop-Token")):
        return jsonify({"error": "Only the updater on the host PC can do this."}), 403
    if not host_stop.GATE.stop(STOP_WAIT_SECONDS, lambda: not _backup_lock.locked() and ROLLPRINT.idle() and host_stop.sent()):
        return jsonify({"error": "Job Manager is still busy saving."}), 409
    print("[APP] Closing. Saves are finished.")
    host_stop.exit_soon()
    return jsonify({"success": True})


WRONG_PASSWORD_LIMIT = 5         # wrong update passwords from other PCs before they are all shut out for a while
WRONG_PASSWORD_WAIT = 5 * 60
REOPEN_WAIT = 60                 # an update started from another PC: no second window inside this
_update_lock = threading.Lock()
_update_guard = {"wrong": 0, "locked_until": 0.0, "opened": None}


def _on_host():
    return request.remote_addr in ("127.0.0.1", "::1")


def _updater_here():
    return SYSTEM == "Windows" and os.path.isfile(os.path.join(os.path.dirname(os.path.abspath(__file__)), "update.bat"))


def can_update():
    """For the alert: True on the host PC, "password" on another PC when config.ini has one, else False."""
    if not _updater_here():
        return False
    return True if _on_host() else "password" if update_password() else False


def _refuse_remote(data):
    """Why another PC may not start an update, or None."""
    secret = update_password()
    if not secret:
        return err("Update from the host PC.", 403)
    now = time.monotonic()
    if now < _update_guard["locked_until"]:
        return err("Too many wrong passwords. Wait a few minutes.", 429)
    given = data.get("password")
    if not isinstance(given, str) or not hmac.compare_digest(given.encode(), secret.encode()):
        _update_guard["wrong"] += 1
        if _update_guard["wrong"] >= WRONG_PASSWORD_LIMIT:
            _update_guard.update(wrong=0, locked_until=now + WRONG_PASSWORD_WAIT)
        print(f"[UPD] wrong update password from {request.remote_addr}")
        return err("Wrong password.", 403)
    _update_guard["wrong"] = 0
    if not UPDATES.available():
        return err("There is no newer version to install.", 409)
    if _update_guard["opened"] is not None and now - _update_guard["opened"] < REOPEN_WAIT:
        return err("The update is already starting.", 409)
    return None


@app.route("/api/host/update", methods=["POST"])
def api_host_update():
    """Opens update.bat in its own window. From the host PC it asks there before changing anything. From another PC
    it needs the password in config.ini, and was confirmed in that browser, as nobody may be at the host."""
    # JSON only: another web page open in someone's browser can't send that here without being refused.
    if not request.is_json:
        return err("Update from the Job Manager page.", 403)
    data = request.get_json(silent=True)
    data = data if isinstance(data, dict) else {}
    with _update_lock:
        remote = not _on_host()
        if remote:
            refused = _refuse_remote(data)
            if refused:
                return refused
        if not _updater_here():
            return err("update.bat can't be opened from here. Open it in the Job Manager folder.")
        subprocess.Popen(["cmd", "/c", r".\update.bat"] + ["confirmed"] * remote,
                         cwd=os.path.dirname(os.path.abspath(__file__)),
                         creationflags=getattr(subprocess, "CREATE_NEW_CONSOLE", 0))
        if remote:
            _update_guard["opened"] = time.monotonic()
            print(f"[UPD] update started from {request.remote_addr}")
    return jsonify({"success": True})


def now_str():
    return datetime.now().strftime("%Y-%m-%d %H:%M:%S")


def err(msg, code=400, **extra):
    return jsonify({"error": msg, **extra}), code


def actor():
    """Name the browser sends with every request (set once per PC in Settings)."""
    try:
        return (request.headers.get("X-Operator") or "").strip()[:40] or None
    except RuntimeError:
        return None


def json_body() -> dict:
    """What the browser sent. Anything that isn't a JSON object counts as empty, so the route gives its own message."""
    data = request.get_json(silent=True)
    return data if isinstance(data, dict) else {}


def text_of(data, key) -> str:
    """data[key] as trimmed text. A number is fine; a list, an object or true/false counts as blank."""
    v = data.get(key)
    return str(v).strip() if isinstance(v, (str, int, float)) and not isinstance(v, bool) else ""


# Which browser tab wrote each recent activity row, so a tab only announces other people's changes.
# Kept in memory: it only matters between two checks of an open page.
_ACTIVITY_CLIENT = OrderedDict()


def client_id():
    """The id the desktop page makes up each time it loads. None for background work and other pages."""
    try:
        return (request.headers.get("X-Client") or "")[:40] or None
    except RuntimeError:
        return None


def log_activity(conn, kind, job_id, message, who=None, changes=None):
    """changes: the old and new value of each job field this line changed (see job_changes.between)."""
    cur = conn.execute("INSERT INTO activity (ts, job_id, kind, actor, message, changes) VALUES (?,?,?,?,?,?)",
                       (now_str(), job_id, kind, who or actor(), message, json.dumps(changes) if changes else None))
    _ACTIVITY_CLIENT[cur.lastrowid] = client_id()
    if len(_ACTIVITY_CLIENT) > 1000:
        _ACTIVITY_CLIENT.popitem(last=False)


def job_label(job):
    return f"{job.get('customer') or ''} {job.get('job_ticket') or job.get('job_number')}".strip()


# ══════════════════════════════════════════════════════════════════════════════
# Database
# ══════════════════════════════════════════════════════════════════════════════
def get_db():
    """A plain connection the caller must close. App code uses `with DB.connect() as conn:`
    instead; this name is kept for the tests, the demo sandbox and import_old.py."""
    return DB.open()


def init_db(create=False):
    """Bring the database up to the version this app needs (see migrations.py). Each step runs once.

    The app never makes a database by itself: if none is found it stops, so a copy started from
    the wrong folder can't quietly begin a second, empty database (and hand out serials again).
    create=True is for a new install made on purpose (python app.py --create-database), the
    import tool, the demo sandbox and the tests."""
    if not create and not DB.exists():
        raise MIG.DatabaseMissing(
            f"No database was found at {DB_PATH}\n"
            "         Job Manager does not create one by itself.\n"
            "         Updating the app?   This folder does not hold your data. Copy the new files over the\n"
            "                             existing Job Manager folder (keep local.db, serial_registry and\n"
            "                             config.ini), or set 'database' in config.ini to the existing file.\n"
            "         Lost the database?  Restore the latest backup: see RESTORE.md.\n"
            "         New install?        Run new_install.bat once, then run.bat.")
    with DB.connect() as conn:
        MIG.run(conn, DB_PATH, after={1: repair_data})
        DFILES.init_schema(conn); conn.commit()   # each data file as it was made
        v = MIG.version(conn)
        PASKS.init_schema(conn)              # what customers asked to have changed on a proof
        OVERTIME.init_schema(conn)
        TRAINING.init_schema(conn)
        CREW.init_schema(conn)               # who works where on each shift
        conn.commit()
        CHANGES.init_schema(conn)
        ASK.init_schema(conn)                # questions on jobs
        SETLOG.init_schema(conn)             # who changed a setting
        NOTICES.init_schema(conn)
        conn.commit()
        PERSONS.init_schema(conn)
        CUSTOM.load_all(conn)                # customer data sheets set up in Tools
        LOADS.init_schema(conn)              # what each printer was last given
        TROUBLE.init_schema(conn)            # and what went wrong on it
        CARE.init_schema(conn); CARE.begin(conn, now_str()); conn.commit()   # and when it was last cleaned
        CAL.init_schema(conn)                # RFID calibrations that worked
        conn.commit()
        NAMES.load(conn)                     # customer names a person joined
        conn.commit()
        QUALITY.init_schema(conn)            # the quality problem log
        conn.commit()
        CLOSE.init_schema(conn)              # closeout reports kept with jobs
        conn.commit()
        ITEMS.init_schema(conn)
        conn.commit()
    print(f"  [DB]   ready (version {v}) → {DB_PATH}")


def repair_data(conn):
    """Tidy records that came from before the app worked the way it does now. Safe to repeat.
    Runs once, when a database from before versions is brought to version 1, and at the end of
    import_old.py (which brings in jobs in the old shape). It does not run at every start."""
    # Jobs marked Complete before completed_at existed: use when they were set to Complete.
    conn.execute("""UPDATE jobs SET completed_at = COALESCE(
                       (SELECT MAX(ts) FROM activity a WHERE a.job_id = jobs.id AND a.kind = 'status'
                          AND a.message LIKE '%set to Complete'), updated_at)
                   WHERE status = 'Complete' AND completed_at IS NULL""")
    conn.execute("UPDATE jobs SET job_type='special' WHERE (upc IS NULL OR upc='') AND job_type='standard'")
    # Old per-roll notes become entries in the job's note log.
    moved = conn.execute("""INSERT INTO job_notes (job_id, roll_number, author, body, important, created_at)
        SELECT job_id, roll_number, completed_by, notes, 0, COALESCE(completed_at, created_at)
        FROM job_rolls WHERE notes IS NOT NULL AND TRIM(notes) != ''""").rowcount
    if moved:
        conn.execute("UPDATE job_rolls SET notes=NULL WHERE notes IS NOT NULL")
        print(f"  [DB]   moved {moved} roll notes into the job note log")
    # Give open jobs a digital roll tracker if they were created before it existed.
    todo = [dict(r) for r in conn.execute("""SELECT * FROM jobs j WHERE archived_at IS NULL
        AND upc IS NOT NULL AND upc != '' AND start_serial IS NOT NULL AND lpr > 0
        AND quantity > 0 AND NOT EXISTS (SELECT 1 FROM job_rolls r WHERE r.job_id = j.id)""")]
    for job in todo:
        plan = roll_plan(job["upc"], job["start_serial"],
                         production_qty(job["quantity"] or 0, job["overage_pct"] or 0), job["lpr"] or 0,
                         filter_value=job.get("epc_filter"))
        if plan:
            _insert_rolls(conn, job["id"], plan)
    if todo:
        print(f"  [DB]   set up roll tracking for {len(todo)} open jobs")


DEFAULT_PRINTERS = "Printer 1\nPrinter 2\nPrinter 3\nPrinter 4"


def _clean_names(raw, length, most) -> str:
    """One name per line (commas also split), trimmed, no repeats."""
    seen, out = set(), []
    for part in re.split(r"[\n,;]+", str(raw or "")):
        name = " ".join(part.split())[:length]
        if name and name.lower() not in seen:
            seen.add(name.lower()); out.append(name)
    return "\n".join(out[:most])


def clean_printers(raw) -> str:
    """At most 24 printer names of 30 characters."""
    return _clean_names(raw, 30, 24)


def clean_encoders(raw) -> str:
    """At most 40 encoder names of 40 characters."""
    return _clean_names(raw, 40, 40)


# Number settings: lowest, highest, and what a blank or unreadable one counts as.
NUMBER_SETTINGS = {"backup_interval_hours": (1, 8760, 6), "backup_keep": (1, 100000, 60),
                   "auto_archive_hours": (0, 8760, 32),
                   "clean_every": (0, 100000000, 250000), "ask_above_labels": (1, QTY.MOST_LABELS, QTY.ASK_ABOVE)}        # labels a printer runs between cleanings; 0 is off


def _number_setting(s, key):
    low, high, default = NUMBER_SETTINGS[key]
    try:
        return max(low, min(high, int(float(s.get(key) or default))))
    except (TypeError, ValueError, OverflowError):
        return default


def _overage(value) -> float:
    """An overage % from 0 to 100; blank is 0. Raises ValueError with a message."""
    try:
        n = float(value or 0)
    except (TypeError, ValueError, OverflowError):
        n = -1
    if isinstance(value, bool) or not 0 <= n <= 100:
        raise ValueError("Overage must be between 0 and 100")
    return n


def get_settings() -> dict:
    with DB.connect() as conn:
        return _read_settings(conn)


def _read_settings(conn) -> dict:
    s = {r["key"]: r["value"] for r in conn.execute("SELECT key, value FROM app_settings")}
    return {
        "btw_template_dir":      s.get("btw_template_dir") or DEFAULT_TEMPLATE_DIR,
        "template_pictures_dir": s.get("template_pictures_dir", ""),
        "template_pictures_bartender": s.get("template_pictures_bartender", "0") == "1",  # off until someone has tried it on this host PC
        "template_pictures_make": s.get("template_pictures_make", "0") == "1",      # by itself; only when the one above is on
        "proof_files_look":      s.get("proof_files_look", "1") == "1",
        "first_run_checks":      s.get("first_run_checks", "1") == "1",
        "default_overage_pct":   s.get("default_overage_pct", "0"),
        "backup_dir":            s.get("backup_dir", ""),
        "backup_interval_hours": _number_setting(s, "backup_interval_hours"),
        "backup_auto":           s.get("backup_auto", "1") == "1",
        "backup_keep":           _number_setting(s, "backup_keep"),
        "printers":              s.get("printers", DEFAULT_PRINTERS),
        "encoders":              s.get("encoders", ""),
        "auto_archive_hours":    _number_setting(s, "auto_archive_hours"),
        "ask_above_labels":      _number_setting(s, "ask_above_labels"),
        "auto_archive_cancelled": s.get("auto_archive_cancelled", "1") == "1",
        "roll_start_checks":     s.get("roll_start_checks", "1") == "1",
        "clean_every":           _number_setting(s, "clean_every"),
        "closed_days":           CLOSED.parse(s.get(CLOSED.KEY)),
        CREW.KEY:                s.get(CREW.KEY, ""),
    }


TCHECK.get_settings = get_settings          # the folders the pictures are looked for in


def next_job_number(cur):
    """Next JOB-####. Never goes below job_number_floor, which the importer sets
    so a fresh database keeps counting after the old app's numbers."""
    row = cur.execute("SELECT job_number FROM jobs ORDER BY id DESC LIMIT 1").fetchone()
    try:
        last = int(row["job_number"].split("-")[1])
    except Exception:
        last = 0
    floor = 0
    for key in ("job_number_floor", "job_number_last"):   # last = highest ever issued
        fl = cur.execute("SELECT value FROM app_settings WHERE key=?", (key,)).fetchone()
        if fl and str(fl["value"]).isdigit():
            floor = max(floor, int(fl["value"]))
    n = max(last, floor) + 1
    # Remember it, so deleting the newest job never frees its number for reuse.
    cur.execute("INSERT OR REPLACE INTO app_settings (key, value) VALUES ('job_number_last', ?)", (str(n),))
    return f"JOB-{n:04d}"


def clean_po(po):
    po = (po or "").strip()
    return None if po.lower() in JUNK_PO else (po or None)


def job_folder_parts(customer, label_size, ticket, job_number):
    """<customer>\\<label size>\\<MM.DD.YY> - <job ticket>   (job number if there is no ticket).
    A folder that already holds another job gets " - JOB-####" added (see create_job)."""
    name   = safe_folder_name(f"{datetime.now():%m.%d.%y} - {ticket or job_number}")
    parts  = [safe_folder_name(customer)]
    if label_size:
        parts.append(safe_folder_name(label_size))
    parts.append(name)
    return parts


# ══════════════════════════════════════════════════════════════════════════════
# Job creation
# ══════════════════════════════════════════════════════════════════════════════
MAX_WHOLE = 2 ** 63 - 1                 # the largest whole number the database holds


def _int(v, field, required=False, minimum=1):
    if v in (None, ""):
        if required:
            raise ValueError(f"{field} is required")
        return None
    try:
        n = int(float(v))
    except (TypeError, ValueError, OverflowError):
        raise ValueError(f"{field} must be a whole number")
    if n < minimum:
        raise ValueError(f"{field} must be at least {minimum}")
    if n > MAX_WHOLE:
        raise ValueError(f"{field} is too large")
    return n


def row_id(v):
    """A row's id as the browser sent it: a number, or digits as text. None for anything else."""
    if isinstance(v, str) and v.strip().isascii() and v.strip().isdigit():
        v = int(v)
    return v if type(v) is int and 0 < v <= MAX_WHOLE else None


def _quantity(v, required=False, most=QTY.MOST_LABELS):
    """A number of labels. A scanned UPC, or more than one job can hold, is refused before anything is taken."""
    n = _int(v, "Quantity", required=required)
    wrong = QTY.problem(v, n, most)
    if wrong:
        raise ValueError(f"{wrong} Nothing was created and no serials were taken.")
    return n


def _same_ticket(conn, ticket, exclude_id=None):
    """Open, finished or archived jobs holding this ticket (cancelled jobs don't count)."""
    t = (ticket or "").strip().lower()
    if not t:
        return []
    sql = ("SELECT id, job_number, status, customer FROM jobs "
           "WHERE LOWER(TRIM(job_ticket))=? AND status!='Cancelled'")
    args = [t]
    if exclude_id:
        sql += " AND id!=?"; args.append(exclude_id)
    return [dict(r) for r in conn.execute(sql + " ORDER BY id", args)]


def find_duplicate(conn, ticket, customer, title, upc, quantity):
    """Returns an error payload if this job would duplicate an existing one, else None.
    With a ticket: the ticket must be new. Without one: the same entry (customer, item,
    UPC, quantity) can't be repeated within 2 minutes, which catches a double submit."""
    same = _same_ticket(conn, ticket)
    if same:
        names = ", ".join(j["job_number"] for j in same)
        return {"error": f"Ticket {ticket} already has a job ({names}). Open that job instead of creating a second one. "
                         "To redo it, cancel that job first.",
                "duplicate_of": [j["job_number"] for j in same], "duplicate_ids": [j["id"] for j in same]}
    if not (ticket or "").strip():
        r = conn.execute("""SELECT id, job_number FROM jobs WHERE customer=? AND title=? AND COALESCE(upc,'')=?
            AND COALESCE(quantity,0)=? AND status!='Cancelled'
            AND created_at >= datetime('now','localtime','-2 minutes') ORDER BY id DESC LIMIT 1""",
            (customer, title, upc or "", quantity or 0)).fetchone()
        if r:
            return {"error": f"This looks like the job that was just created ({r['job_number']}): same customer, item, "
                             "UPC and quantity. Open it, or wait two minutes if you really need a second one.",
                    "duplicate_of": [r["job_number"]], "duplicate_ids": [r["id"]]}
    return None


@app.route("/api/ticket-check")
def api_ticket_check():
    with DB.connect() as conn:
        jobs = _same_ticket(conn, request.args.get("ticket", ""))
    return jsonify({"exists": bool(jobs), "jobs": jobs})


def customer_now(name):
    """The name a job gets for a customer name that was typed: the one it was joined to, else as typed. A customer with a
    data sheet keeps the sheet's own name (go2 / Go2 / cdo / Cdo are one customer each, for folders and grouping)."""
    now = sheet_customer(name) or NAMES.current(name)
    return sheet_customer(now) or now


def create_job(data: dict) -> tuple[dict, int]:
    """Returns (result, http_status). Used by single and batch creation.

    Job types
      standard  UPC + serials: encoding database, serial-tracked rolls, QC sheet.
      special   no UPC / not our normal process: folder, checklist, template, notes and
                (if quantity and labels per roll are given) rolls tracked by quantity.
                No UPC serials are given out. Optional data_sheet (see DATA_SHEETS in generators.py):
                "go2_rand" (customer GO2 only) random EPC sheet; "cdo_seq" (customer CDO only)
                sequential serial + 8-hex EPC sheet, numbers from sheet_serials.py.

    The work is a list of steps. Each step that takes something (job number, folder, numbers)
    tells the Build how to put it back, so a failure anywhere is undone in one place (job_build.py)."""
    build = Build()
    try:
        s = _read_new_job(data)                 # checks only; takes nothing
        _check_before_taking_anything(s)
        _reserve_job_number(build, s)
        _make_job_folder(build, s)              # BEFORE any serials are taken
        _take_new_job_numbers(build, s)
        s.rolls = _roll_plan(s.kind, s.upc, s.start_serial, s.total_qty, s.lpr, filter_value=s.epc_filter)
        _write_new_job_files(build, s)
        _copy_job_template(build, s)
        _copy_proof(build, s)
        result = _save_new_job(build, s)
        _print_proof(s, result)
        _print_roll_sheet(s, result)
        return result
    except Stop as stop:
        return stop.answer
    except Exception:
        build.rollback("job creation failed unexpectedly")
        raise


def _material(value):
    """The material as listed, None for blank; anything else is refused so the ribbon is never guessed."""
    m = RIBBON.material_name(value)
    if m == "":
        raise refuse(f"Material must be one of {', '.join(RIBBON.MATERIALS)} (or blank)", 400)
    return m


def _ribbon_name(value):
    """A stocked colored ribbon in its listed spelling; any other name is kept as typed (60 characters)."""
    c = RIBBON.colored_ribbon(value)
    return c["name"] if c else (str(value or "").strip()[:60] or None)


def _read_new_job(data) -> SimpleNamespace:
    """Read and check what was entered. Raises a refusal; nothing has been taken yet."""
    g = lambda k: (str(data.get(k) or "")).strip() or None
    s = SimpleNamespace(
        customer=g("customer"), title=g("title"), ticket=g("job_ticket"),
        upc=g("upc"), label_size=g("label_size"), inlay=g("inlay_type"),
        part=g("part_number"), po=g("po_number"), notes=g("notes"), due=g("due_date"),
        ribbon=(g("ribbon") or "")[:40] or None,
        material=_material(g("material")), ribbon_color=_ribbon_name(g("ribbon_color")))
    s.created_by = (g("created_by") or actor() or "")[:40] or None
    s.not_same_as = SAME.confirmed_ids(data.get("confirm_same_order"))      # earlier jobs someone said this isn't a copy of
    s.job_type = (g("job_type") or ("standard" if s.upc else "special")).lower()
    if s.job_type not in ("standard", "special"):
        raise refuse("Job type must be standard or special", 400)

    if not s.customer:
        raise refuse("Customer is required", 400)
    s.customer = customer_now(s.customer)
    if not s.title:
        raise refuse("Item / title is required", 400)
    if s.job_type == "standard" and not s.upc:
        raise refuse("A standard job needs a UPC. Choose Special for jobs without one.", 400)
    s.data_sheet = g("data_sheet")
    if s.data_sheet:
        cfg = DATA_SHEETS.get(s.data_sheet)
        if not cfg:
            raise refuse("Unknown data sheet.", 400)
        if cfg.get("retired"):
            raise refuse(f"The {cfg['customer']} data sheet is retired. Turn it back on in Tools > Customer data sheets.", 400)
        if s.job_type != "special" or s.customer != cfg["customer"]:
            raise refuse(f"The {cfg['customer']} data sheet is only for special (no UPC) jobs for customer {cfg['customer']}.", 400)
    if s.job_type == "special":
        s.upc = None                        # special jobs never take serials
    upc, data_sheet = s.upc, s.data_sheet
    try:
        s.quantity = _quantity(data.get("quantity"), required=(s.job_type == "standard" or bool(data_sheet)))
        s.confirmed_qty = _int(data.get("confirm_quantity"), "Confirmed quantity")   # the large quantity someone said yes to
        s.lpr      = _int(data.get("lpr"), "Labels per roll")
        s.qty_db   = _int(data.get("qty_db"), "Qty per DB file") if (upc or data_sheet) else None
        s.start_override = _int(data.get("start_serial"), "Start serial") if upc else None
        s.offline_start  = _int(data.get("offline_start"), "Start serial") if (upc and data.get("offline_confirm")) else None
        s.overage  = _overage(data.get("overage_pct"))
        s.epc_filter = epc_filter(data.get("epc_filter")) if upc else None
    except ValueError as e:
        raise refuse(str(e), 400)
    if upc:
        v = validate_upc(upc)
        if not v["valid"]:
            raise refuse(v["error"], 400, corrected_upc=v.get("corrected_upc"))
    # How the serials are chosen. The form always says; callers that don't (batch, scripts) get the
    # old behaviour: automatic unless a start serial is given.
    serial_mode = (g("serial_mode") or "").lower() or None
    if serial_mode not in (None, "auto", "manual"):
        raise refuse("Serial mode must be auto or manual", 400)
    if upc and serial_mode == "manual" and not s.start_override:
        raise refuse("You chose to specify the start serial. Enter it, or choose Automatic.", 400)
    if upc and serial_mode == "auto" and s.start_override:
        raise refuse("Automatic serials were chosen, but a start serial was also given. Remove one.", 400)
    s.manual_start = bool(upc and s.start_override)

    s.total_qty = production_qty(s.quantity, s.overage) if s.quantity else None
    if data_sheet:
        too_big = sheet_size_error(s.total_qty, s.qty_db)
        if too_big:
            raise refuse(too_big, 400)
    try:
        s.template_id = _int(data.get("template_id"), "Template") if data.get("template_id") else None
    except ValueError:
        raise refuse("Choose a template from the list.", 400)
    s.proof_id = data.get("proof_id")                   # chosen by a person, for a job whose UPC doesn't lead to its proof
    if s.proof_id is not None and (type(s.proof_id) is not int or abs(s.proof_id) > MAX_WHOLE):
        raise refuse("Choose a proof from the list.", 400)
    with DB.connect() as conn:
        if s.proof_id and not PJOBS.exists(conn, s.proof_id):
            raise refuse("That proof no longer exists. Choose another.", 400)
        if "proof_id" not in data and not upc:          # batch add: the one used for this item last time
            s.proof_id = PJOBS.remembered(conn, s.customer, s.part)
        elif "proof_id" not in data:                    # ... or the one the customer's item list names
            s.proof_id = ITEMS.proof_id(conn, s.customer, upc)
    s.kind = "standard" if upc else data_sheet          # what gets encoded: "standard", a data sheet, or None
    return s


def _check_before_taking_anything(s):
    """Pre-flight: if the shared job folders can't be reached, nothing is reserved,
    allocated or written. (A job without its folder and files helps no one.)"""
    if not os.path.isdir(Z_DRIVE_BASE):
        raise refuse(f"The job folders aren't reachable from the host PC ({Z_DRIVE_BASE}). "
                     "Nothing was created. Check that the drive or share is connected.", 503)
    if s.upc:
        nxt = SS.next_start(s.upc)
        if s.start_override:
            # A start the person typed may sit anywhere, as long as none of its range was used before.
            rc = SS.range_conflicts(s.upc, s.start_override, s.total_qty)
            if not rc["ok"]:
                raise refuse(str(R.SerialOverlap(rc["start"], rc["end"], rc["conflicts"])), 400,
                             conflicts=rc["conflicts"], next_start=nxt)
        if (s.start_override or s.offline_start or nxt) + s.total_qty - 1 > SS.MAX_SERIAL:
            raise refuse("That range runs past the largest serial an EPC can hold.", 400)
    # Last, so nobody confirms a job that is then refused. The answer names the quantity it is for.
    if s.total_qty and s.confirmed_qty != s.quantity:
        most = get_settings()["ask_above_labels"]
        if s.total_qty > most:
            raise refuse(f"{s.total_qty:,} labels is more than usual (Settings asks above {most:,}). "
                         "Nothing was created. Confirm the quantity to create the job.", 409,
                         large_quantity=True, total=s.total_qty, ask_above=most)


def _reserve_job_number(build, s):
    """Reserve the job number (short lock). Undo: drop the row and give the number back."""
    with DB.connect() as conn:
        try:
            conn.execute("BEGIN IMMEDIATE")
            # No duplicate jobs. Checked inside the same lock that reserves the job number, so
            # two people entering the same ticket at the same moment can't both get through.
            dup = find_duplicate(conn, s.ticket, s.customer, s.title, s.upc, s.quantity)
            if dup:
                conn.rollback()
                raise Stop(dup, 409)
            same = SAME.find(conn, {"customer": s.customer, "po_number": s.po, "upc": s.upc, "title": s.title,
                                    "part_number": s.part}, JUNK_PO)
            if not {j["id"] for j in same} <= s.not_same_as:
                conn.rollback()
                raise Stop(SAME.question(same), 409)
            job_number = next_job_number(conn)
            ts = now_str()
            # The ticket, PO, item and quantity go in with the reservation so a second request that
            # arrives while this one is still being built can see it and be refused or asked about.
            cur = conn.execute(
                "INSERT INTO jobs (job_number, job_ticket, title, customer, upc, quantity, status, created_at, updated_at,"
                " data_sheet, ready_state, po_number, part_number, created_by) VALUES (?, ?, ?, ?, ?, ?, 'Pending', ?, ?, ?, ?, ?, ?, ?)",
                (job_number, s.ticket, s.title, s.customer, s.upc, s.quantity, ts, ts, s.data_sheet,
                 "open" if READY_NEW_JOBS else None, s.po, s.part, s.created_by))
            job_id = cur.lastrowid
            conn.commit()
        except Stop:
            raise
        except Exception as e:
            conn.rollback()
            raise refuse(f"Could not reserve a job number: {e}", 500)
    s.job_number, s.job_id = job_number, job_id
    # Undo drops the row. The number itself is given back only if no serial or sheet number was
    # recorded under it: those records name the job number, so reusing it would make two jobs share one.
    build.took("job number", undo=lambda why: _discard_job(job_id, give_back=not build.has(NUMBERS_RECORDED)))


def _make_job_folder(build, s):
    """<customer>\\<label size>\\<date> - <ticket>\\{Data,Print,Proof}. Undo: remove it, if this job made it."""
    job_dir = os.path.join(Z_DRIVE_BASE, *job_folder_parts(s.customer, s.label_size, s.ticket, s.job_number))
    try:
        if os.path.isdir(job_dir) and os.listdir(job_dir):
            job_dir = f"{job_dir} - {s.job_number}"       # never mix two jobs in one folder
    except OSError:
        pass
    s.job_dir = job_dir
    if not os.path.exists(job_dir):
        build.took("folder", undo=lambda why: shutil.rmtree(job_dir, ignore_errors=True))
    try:
        for sub in ("", "Data", "Print", "Proof"):
            os.makedirs(os.path.join(job_dir, sub), exist_ok=True)
    except Exception as e:
        raise build.stop(f"The job folder couldn't be created, so nothing was created: {e}", 500)


NUMBERS_RECORDED = "numbers recorded under the job number"
# Raised before anything is written, so the job number may still be given back. Any other error
# (a plain ValueError too: the range-limit check runs after the registry line is written) may not be.
_REFUSED_BEFORE_WRITING = (SS.SerialsOffline, R.SerialOverlap, SHEETS_SEQ.SheetSerialError)


def _reserve_numbers(build, kind, upc, job_number, qty, note, who, **serial_opts):
    """Take the numbers this kind of job encodes (new job and added data both come through here).
    Returns the allocation (it has "start"), or None when the kind takes none. Errors are passed up
    so each caller can word them.

    standard   UPC serials: recorded in registry + database + journal, never given back. From here on
               the job number and folder stay too, because the serials are recorded under them.
    CDO sheet  the customer's running series. Undo marks the numbers VOID (a gap, never a repeat).
    Either way the job number is never given back once numbers may be recorded under it, including a
    reservation that fails part way (the registry, sheet log or journal may already name it). Only the
    refusals in _REFUSED_BEFORE_WRITING leave the number free."""
    if kind not in ("standard", *SEQ_SHEET_KEYS):
        return None
    try:
        if kind == "standard":
            alloc = SS.reserve(upc, job_number, qty, note, who=who, **serial_opts)
        else:
            alloc = SHEETS_SEQ.reserve(kind, job_number, qty, who=who, note=note)
    except _REFUSED_BEFORE_WRITING:
        raise
    except BaseException:
        build.took(NUMBERS_RECORDED)
        raise
    build.took(NUMBERS_RECORDED)
    if kind == "standard":
        build.took("serials")
        build.keep()
    else:
        build.took("sheet numbers", undo=lambda why: SHEETS_SEQ.void(alloc, why))
    return alloc


def _roll_plan(kind, upc, start, qty, lpr, first_roll=1, filter_value=None):
    if kind == "standard":
        return roll_plan(upc, start, qty, lpr, first_roll, filter_value)
    if kind in SEQ_SHEET_KEYS:
        return roll_plan_seq(start, qty, lpr, first_roll, kind)
    return roll_plan_plain(qty, lpr, first_roll)


def _generate_data_files(kind, folder, upc, label, start, qty, qty_db, **opts):
    """Write the data the encoders load: the UPC encoding database, or the customer's data sheet."""
    if kind == "standard":
        return generate_db_files(folder, upc, start, qty, qty_db, **opts)
    if kind == CDO_SHEET:
        return generate_cdo_files(folder, label, start, qty, qty_db)
    if kind in SEQ_SHEET_KEYS:
        return generate_seq_files(kind, folder, label, start, qty, qty_db)
    return generate_go2_files(folder, label, qty, qty_db, **opts)


def _keep_originals(build, folder, gen, seq=0):
    """Note the data files just written, so a later change to one is caught before a roll starts. Never stops the job."""
    recs, failed = DFILES.keep(folder, gen["files"], gen["split"], seq)
    build.took("data file copies", undo=lambda why: DFILES.forget_copies(folder, recs))
    if failed:
        build.warn(f"No copy could be saved of {', '.join(failed)}. If it is changed later, it can't be made again from the job.")
    return recs


def _take_new_job_numbers(build, s):
    s.alloc = s.seq_alloc = None
    base = f"+{s.overage:g}%" if s.overage > 0 else "base"
    if s.kind == "standard":
        note = base + (f"; start serial specified by {s.created_by or 'operator'}" if s.manual_start else "")
        try:
            s.alloc = _reserve_numbers(build, "standard", s.upc, s.job_number, s.total_qty, note, s.created_by,
                                       min_start=None if s.manual_start else s.start_override,
                                       exact_start=s.start_override if s.manual_start else None,
                                       offline_start=s.offline_start)
        except SS.SerialsOffline as e:
            raise build.stop(f"{e} Nothing was created.", 423, serial_offline=True, **e.info)
        except ValueError as e:
            raise build.stop(str(e), 400)
        except Exception as e:
            raise build.stop(f"Serial allocation failed, job not created: {e}", 500)
        if s.alloc["offline"]:
            build.warn("Created while the serial registry was offline. The range is saved in the app "
                       "database and will be written to the registry when it is back.")
        if not s.alloc["journaled"] and SS.journal_path():
            build.warn("The serial journal (backup folder) couldn't be written. The range is still "
                       "saved in the registry and the app database.")
    elif s.kind in SEQ_SHEET_KEYS:
        try:
            s.seq_alloc = _reserve_numbers(build, s.kind, None, s.job_number, s.total_qty, base, s.created_by)
        except SHEETS_SEQ.SheetSerialError as e:
            raise build.stop(f"{e} Nothing was created.", 400)
        except Exception as e:
            raise build.stop(f"{DATA_SHEETS[s.kind]['customer']} serial allocation failed, job not created: {e}", 500)
    s.start_serial = s.alloc["start"] if s.alloc else (s.seq_alloc["start"] if s.seq_alloc else None)


def _write_new_job_files(build, s):
    """Data files, checklist and QC sheet. A data sheet that can't be written abandons the job;
    the rest are reported as warnings."""
    job = {"job_number": s.job_number, "customer": s.customer, "title": s.title,
           "job_ticket": s.ticket, "po_number": s.po, "po_clean": clean_po(s.po),
           "part_number": s.part, "inlay_type": s.inlay, "ribbon": s.ribbon, "label_size": s.label_size,
           "due_date": s.due, "upc": s.upc, "quantity": s.quantity, "lpr": s.lpr,
           "qty_db": s.qty_db, "start_serial": s.start_serial, "overage_pct": s.overage,
           "material": s.material, "ribbon_color": s.ribbon_color, "epc_filter": s.epc_filter}
    s.originals = []
    if s.kind == "standard":
        try:
            s.originals = _keep_originals(build, s.job_dir, _generate_data_files(
                "standard", s.job_dir, s.upc, None, s.start_serial, s.total_qty, s.qty_db, filter_value=s.epc_filter))
        except Exception as e:
            build.warn(f"Encoding database not written: {e}")
    elif s.kind:
        try:
            s.originals = _keep_originals(build, s.job_dir, _generate_data_files(
                s.kind, s.job_dir, None, s.ticket or s.job_number, s.start_serial, s.total_qty, s.qty_db))
        except Exception as e:
            # Nothing is half-written (the generator removes its own files). Any sequential
            # numbers already taken stay used (marked VOID), so they can never repeat.
            raise build.stop(f"The {DATA_SHEETS[s.kind]['customer']} data sheet could not be written, "
                             f"so nothing was created: {e}", 500, because=f"sheet not written for {s.job_number}")
    r = generate_checklist_html(s.job_dir, job)
    if not r.get("success"):
        build.warn(f"Checklist not written: {r.get('error')}")
    if s.rolls:
        r = generate_qc_sheet(s.job_dir, job, s.rolls)
        if not r.get("success"):
            build.warn(f"QC sheet not written: {r.get('error')}")


def _copy_job_template(build, s):
    s.template_path = None
    if s.template_id:
        res = copy_template(s.template_id, s.job_dir, s.job_number)
        if res.get("error"):
            build.warn(f"Template not copied: {res['error']}")
        s.template_path = res.get("dest_path")


def _copy_proof(build, s):
    """Jobs with a UPC or a chosen proof: copy the approved proof into the job's Proof folder.
    Never stops the job: anything wrong becomes a warning. Printing waits until the job is saved."""
    s.proof = None
    if (s.kind == "standard" and s.upc) or s.proof_id:
        s.proof = PROOFS.attach(s.upc, s.customer, s.job_dir, print_it=False, proof_id=s.proof_id)
        for w in s.proof["warnings"]:
            build.warn(w)
        if s.proof["found"]:
            clash = RIBBON.proof_mismatch(s.proof.get("color"), s.ribbon_color)
            if clash:
                build.warn(f"Ribbon: {clash}")


def _print_proof(s, result):
    """After the job is saved (201): print the copied proof on this PC's default printer."""
    body, code = result
    p = getattr(s, "proof", None)
    if code != 201 or not (p and p["found"]):
        return                                  # no proof: the answer is exactly what it was before proofs existed
    body["proof"] = {"proof_id": p["proof_id"], "file": p["file"], "printed": False}
    if not p["file"]:
        return
    if PROOF_AUTO_PRINT:
        err = PROOFS.print_pdf(p["file"])
        if err:
            body["warnings"].append(err)
        else:
            body["proof"]["printed"] = True
    try:
        with DB.connect() as conn:
            log_activity(conn, "proof", s.job_id, f"Proof {p['proof_id']} copied to the job"
                         + (" and sent to the printer" if body["proof"]["printed"] else ""), s.created_by)
            conn.commit()
    except Exception:
        pass


def _print_roll_sheet(s, result):
    """Host PC prints the new job's roll tracking sheet (queued; the job never waits for the printer)."""
    body, code = result
    if code != 201 or not s.rolls or not ROLLPRINT.host_prints():
        return
    html = os.path.join(s.job_dir, qc_file_name({**body["job"], "po_clean": clean_po(body["job"].get("po_number"))}))
    if not os.path.isfile(html):
        body["warnings"].append("The roll sheet file is missing, so it was not printed.")
        return
    job_id, who, label = s.job_id, s.created_by, s.ticket or s.job_number

    def note(message, failed):
        try:
            with DB.connect() as conn:
                log_activity(conn, "print_failed" if failed else "print", job_id, message, who)
                conn.commit()
        except Exception:
            pass
    ROLLPRINT.submit(html, s.job_dir, label, note)
    body["roll_sheet_printing"] = "host"


def _proof_status(s):
    """What the Needs attention list knows about this job's proof: found, revising (a newer version awaits
    approval), unapproved, missing, or None (no UPC, Special job)."""
    p = getattr(s, "proof", None)
    if p is None:
        return None
    return p["status"]


def _save_new_job(build, s):
    # From here nothing is undone: the folder and files exist and any numbers are recorded under
    # this job number, so the reserved row has to stay even if filling it in fails.
    build.keep()
    with DB.connect() as conn:
        try:
            conn.execute("""UPDATE jobs SET job_ticket=?, po_number=?, part_number=?, due_date=?,
                notes=?, upc=?, quantity=?, lpr=?, qty_db=?, start_serial=?, overage_pct=?,
                label_size=?, inlay_type=?, ribbon=?, folder_path=?, template_path=?, job_type=?, created_by=?,
                material=?, ribbon_color=?, proof_status=?, proof_id=?, epc_filter=?, updated_at=? WHERE id=?""",
                (s.ticket, s.po, s.part, s.due, s.notes, s.upc, s.quantity, s.lpr, s.qty_db, s.start_serial, s.overage,
                 s.label_size, s.inlay, s.ribbon, s.job_dir, s.template_path, s.job_type, s.created_by,
                 s.material, s.ribbon_color, _proof_status(s), s.proof_id or None, s.epc_filter, now_str(), s.job_id))
            if getattr(s, "proof", None) and s.proof["file"]:
                JPROOF.got(conn, s.job_id, s.proof, now_str())
            _insert_rolls(conn, s.job_id, s.rolls)
            DFILES.save(conn, s.job_id, s.originals, now_str())
            log_activity(conn, "created", s.job_id,
                         f"Created {s.job_number} for {s.customer}"
                         + (f", ticket {s.ticket}" if s.ticket else "")
                         + (f" (special, {DATA_SHEETS[s.data_sheet]['customer']} data sheet)" if s.data_sheet
                            else " (special, no serials)" if s.job_type == "special" else "")
                         + (f" — {s.total_qty:,} labels in {len(s.rolls)} rolls" if s.rolls else "")
                         + (f"; serials {s.alloc['start']:,}–{s.alloc['end']:,} ({'specified by user' if s.manual_start else 'automatic'})"
                            if s.alloc else "")
                         + (f"; EPC filter {filter_text(s.epc_filter)}" if s.epc_filter not in (None, DEFAULT_FILTER) else ""), s.created_by)
            if _proof_status(s) in ("missing", "unapproved"):
                why = "; ".join(s.proof["warnings"]) or "the proof registry wasn't reachable"
                log_activity(conn, "proof_missing", s.job_id, f"{s.ticket or s.job_number}: no proof found — {why}", s.created_by)
            conn.commit()
            saved = RIBBON.with_ribbon(dict(conn.execute("SELECT * FROM jobs WHERE id=?", (s.job_id,)).fetchone()))
        except Exception as e:
            conn.rollback()
            raise refuse(f"Files were created but the job record could not be saved: {e}. "
                         f"Serials {s.start_serial} onward are recorded under {s.job_number}.", 500)

    return {"success": True, "job": saved, "job_number": s.job_number,
            "folder_path": s.job_dir, "serial_alloc": s.alloc or s.seq_alloc,
            "db_split": db_file_split(s.total_qty, s.qty_db) if s.upc else [],
            "rolls": len(s.rolls), "warnings": build.warnings}, 201


def job_additions(conn, job_id) -> list:
    return [dict(r) for r in conn.execute("SELECT * FROM job_additions WHERE job_id=? ORDER BY seq", (job_id,))]


def job_total_qty(conn, job: dict) -> int:
    """Labels to encode for the job: the original order (with overage) plus every addition."""
    base = production_qty(job.get("quantity") or 0, job.get("overage_pct") or 0) if job.get("quantity") else 0
    extra = conn.execute("SELECT COALESCE(SUM(quantity),0) FROM job_additions WHERE job_id=?", (job["id"],)).fetchone()[0]
    return base + int(extra)


def job_serial_ranges(conn, job: dict) -> list:
    """Serial ranges the job holds: the original block, then one per addition (not necessarily adjacent)."""
    out = []
    if job.get("start_serial") and job.get("quantity"):
        n = production_qty(job["quantity"], job.get("overage_pct") or 0)
        out.append({"start": int(job["start_serial"]), "end": int(job["start_serial"]) + n - 1, "label": "Original"})
    for a in job_additions(conn, job["id"]):
        if a["serial_start"]:
            out.append({"start": a["serial_start"], "end": a["serial_end"], "label": f"Added #{a['seq']}"})
    return out


# ══════════════════════════════════════════════════════════════════════════════
# Adding data to a job that already exists
# ══════════════════════════════════════════════════════════════════════════════
MAX_ADDITION = 1_000_000
_add_locks, _add_locks_guard = {}, threading.Lock()


def _add_lock(job_id):
    with _add_locks_guard:
        return _add_locks.setdefault(job_id, threading.Lock())


def add_data(job_id: int, data: dict) -> tuple[dict, int]:
    """Add `quantity` more labels to an existing job (standard, CDO or GO2).

    The job's own quantity / start serial are never changed. The extra labels get a new
    serial range (not necessarily next to the original), new rolls that continue the job's
    numbering, and new data files named _ADD<n>. Serials, once taken, are never released.
    data: quantity, reason, added_by, preview (True = report what would happen, reserve nothing),
    offline_start / offline_confirm (registry unreachable, same as a new job).

    Same shape as create_job: a list of steps, undone in one place if a later one fails."""
    build = Build()
    try:
        a = _read_addition(data or {})          # checks only; takes nothing
        with _add_lock(job_id):
            _load_job_for_addition(a, job_id)
            if a.preview:
                return _preview_addition(a), 200
            _take_addition_numbers(build, a)
            _write_addition_files(build, a)
            _save_addition(build, a)
            return _finish_addition(build, a)
    except Stop as stop:
        return stop.answer
    except Exception:
        build.rollback("addition failed unexpectedly")
        raise


def _read_addition(data) -> SimpleNamespace:
    a = SimpleNamespace()
    try:
        a.qty = _quantity(data.get("quantity"), required=True, most=None)     # MAX_ADDITION is the limit here
    except ValueError as e:
        raise refuse(str(e), 400)
    if a.qty > MAX_ADDITION:
        raise refuse(f"Add at most {MAX_ADDITION:,} labels at a time.", 400)
    a.reason = (str(data.get("reason") or "")).strip()[:200] or None
    a.who = ((str(data.get("added_by") or "")).strip() or actor() or "")[:40] or None
    a.preview = bool(data.get("preview"))
    try:
        a.offline_start = _int(data.get("offline_start"), "Start serial") if data.get("offline_confirm") else None
    except ValueError as e:
        raise refuse(str(e), 400)
    return a


def _load_job_for_addition(a, job_id):
    """The job as it is now, and where the addition continues from (addition number, next roll)."""
    with DB.connect() as conn:
        job = _load_job(conn, job_id)
        if not job:
            raise refuse("Job not found", 404)
        if job["archived_at"]:
            raise refuse("This job is archived. Move it back to jobs before adding data.", 409)
        a.kind = "standard" if job["upc"] else job["data_sheet"] if job["data_sheet"] in DATA_SHEETS else None
        if not a.kind:
            raise refuse("This job has no encoded data (no UPC, no data sheet), so there is nothing to add to.", 400)
        if DATA_SHEETS.get(a.kind, {}).get("retired"):
            raise refuse(f"The {job['customer']} data sheet is retired, so it gives out no more numbers. "
                         "Turn it back on in Tools > Customer data sheets.", 409)
        a.folder = job["folder_path"]
        if not a.folder or not os.path.isdir(a.folder):
            raise refuse("The job folder isn't reachable from the host PC. Nothing was added.", 503)
        a.seq = (conn.execute("SELECT COALESCE(MAX(seq),0) FROM job_additions WHERE job_id=?", (job_id,)).fetchone()[0]) + 1
        a.first_roll = (conn.execute("SELECT COALESCE(MAX(roll_number),0) FROM job_rolls WHERE job_id=?", (job_id,)).fetchone()[0]) + 1
        a.total_before = job_total_qty(conn, job)
    a.job, a.job_id = job, job_id
    a.lpr, a.qty_db, a.tag = job["lpr"] or 0, job["qty_db"], f"_ADD{a.seq}"
    a.label = f"{job['job_ticket'] or job['job_number']}{a.tag}"


def _preview_addition(a) -> dict:
    """What adding would do. Reserves nothing."""
    job, qty = a.job, a.qty
    n_rolls = -(-qty // a.lpr) if a.lpr > 0 else 0
    n_files = len(db_file_split(qty, a.qty_db))
    suffix = lambda i: f"_DB{i}" if n_files > 1 else ""
    out = {"preview": True, "quantity": qty, "new_total": a.total_before + qty, "seq": a.seq,
           "first_roll": a.first_roll if n_rolls else None,
           "last_roll": a.first_roll + n_rolls - 1 if n_rolls else None, "rolls": n_rolls}
    if a.kind == "standard":
        nxt = SS.next_start(job["upc"])
        out.update(serial_start=nxt, serial_end=nxt + qty - 1,
                   files=[f"{job['upc']}{a.tag}{suffix(i)}.xlsx" for i in range(1, n_files + 1)])
        if nxt + qty - 1 > SS.MAX_SERIAL:
            raise refuse("That range runs past the largest serial an EPC can hold.", 400)
    elif a.kind in SEQ_SHEET_KEYS:
        nxt = SHEETS_SEQ.next_start(a.kind)
        out.update(serial_start=nxt, serial_end=nxt + qty - 1, files=go2_file_names(a.label, n_files))
    else:
        out.update(serial_start=None, serial_end=None, files=go2_file_names(a.label, n_files))
    return out


def _take_addition_numbers(build, a):
    job = a.job
    opts = {"offline_start": a.offline_start} if a.kind == "standard" else {}
    try:
        alloc = _reserve_numbers(build, a.kind, job["upc"], job["job_number"], a.qty, f"addition #{a.seq}", a.who, **opts)
    except SS.SerialsOffline as e:
        raise build.stop(f"{e} Nothing was added.", 423, serial_offline=True, **e.info)
    except (ValueError, SHEETS_SEQ.SheetSerialError) as e:
        raise build.stop(str(e), 400)
    except Exception as e:
        raise build.stop(f"Serial allocation failed, nothing was added: {e}", 500)
    if a.kind == "standard" and alloc["offline"]:
        build.warn("Added while the serial registry was offline. The range is saved in the app "
                   "database and will be written to the registry when it is back.")
    a.start = alloc["start"] if alloc else None
    a.end = a.start + a.qty - 1 if a.start else None


def _write_addition_files(build, a):
    """New rolls that continue the numbering, and new _ADD<n> data files. Existing files are never changed."""
    job, start, end = a.job, a.start, a.end
    a.rolls = _roll_plan(a.kind, job["upc"], start, a.qty, a.lpr, a.first_roll, job.get("epc_filter")) if a.lpr else []
    try:
        opts = ({"tag": a.tag, "filter_value": job.get("epc_filter")} if a.kind == "standard"
                else {"exclude": read_go2_epcs(a.folder)} if a.kind not in SEQ_SHEET_KEYS else {})
        gen = _generate_data_files(a.kind, a.folder, job["upc"], a.label, start, a.qty, a.qty_db, **opts)
    except Exception as e:
        raise build.stop(f"The data files could not be written, so nothing was added: {e}"
                         + (f" Serials {start:,}–{end:,} stay recorded as used, so they are never handed out again." if start else ""),
                         500, because=f"addition data not written for {job['job_number']}")
    a.files = gen["files"]
    a.names = [os.path.basename(f) for f in a.files]

    def remove_files(why):
        for f in a.files:
            try: os.remove(f)
            except OSError: pass
    build.took("data files", undo=remove_files)
    a.originals = _keep_originals(build, a.folder, gen, a.seq)


def _save_addition(build, a):
    job, job_id, qty, start, end, rolls = a.job, a.job_id, a.qty, a.start, a.end, a.rolls
    with DB.connect() as conn:
        try:
            ts = now_str()
            cur = conn.execute(
                "INSERT INTO job_additions (job_id, seq, quantity, serial_start, serial_end, first_roll, last_roll,"
                " files, reason, added_by, created_at) VALUES (?,?,?,?,?,?,?,?,?,?,?)",
                (job_id, a.seq, qty, start, end, rolls[0]["roll_number"] if rolls else 0,
                 rolls[-1]["roll_number"] if rolls else 0, json.dumps(a.names), a.reason, a.who, ts))
            add_id = cur.lastrowid
            _insert_rolls(conn, job_id, rolls, addition_id=add_id)
            DFILES.save(conn, job_id, a.originals, ts)
            reopened = job["status"] == "Complete"
            if reopened:
                conn.execute("UPDATE jobs SET status='In Progress', completed_at=NULL WHERE id=?", (job_id,))
            conn.execute("UPDATE jobs SET updated_at=? WHERE id=?", (ts, job_id))
            recount = READY.reopen(conn, job_id, ["material"])
            total = job_total_qty(conn, job)
            log_activity(conn, "data_added", job_id,
                         f"{job_label(job)}: added {qty:,} labels"
                         + (f", serials {start:,}–{end:,}" if start else "")
                         + (f", rolls {rolls[0]['roll_number']}–{rolls[-1]['roll_number']}" if rolls else "")
                         + (" (job reopened)" if reopened else "")
                         + ("; Material counted has to be checked again" if recount else "")
                         + (f" — {a.reason}" if a.reason else ""), a.who,
                         CHANGES.between({"total": total - qty}, {"total": total}) if total > qty else None)
            conn.commit()
            a.addition = dict(conn.execute("SELECT * FROM job_additions WHERE id=?", (add_id,)).fetchone())
            a.saved = _load_job(conn, job_id)
        except Exception as e:
            conn.rollback()
            raise build.stop(f"The addition could not be saved, so nothing was added: {e}"
                             + (f" Serials {start:,}–{end:,} stay recorded as used." if start else ""),
                             500, because=f"addition not saved for {job['job_number']}")
    build.keep()                    # saved: the files and numbers now belong to the job


def _finish_addition(build, a):
    try:
        for m in regenerate_sheets(a.job_id):
            build.warn(f"Checklist / QC sheet not rewritten: {m}")
    except Exception as e:
        build.warn(f"Checklist / QC sheet not rewritten: {e}")
    return {"success": True, "addition": a.addition, "job": a.saved, "rolls_added": len(a.rolls),
            "files": a.names, "warnings": build.warnings}, 201


# ── Giving an existing job its customer's data sheet ─────────────────────────
def add_data_sheet(job_id: int, data: dict) -> tuple[dict, int]:
    """Give a job that was made without encoded data its customer's data sheet: take the numbers, write the
    data files and make the roll tracker from them. Rolls it had without EPCs are replaced, so it is refused once one has started.
    data: quantity, overage_pct, lpr, qty_db (what isn't sent stays as it is on the job), operator, preview."""
    build = Build()
    try:
        with _add_lock(job_id):
            s = _read_job_sheet(job_id, data)              # checks only; takes nothing
            if s.preview:
                return _preview_job_sheet(s), 200
            _take_job_sheet_numbers(build, s)
            _write_job_sheet_files(build, s)
            _save_job_sheet(build, s)
        try:
            problems = regenerate_sheets(job_id)
        except Exception:
            traceback.print_exc()
            problems = ["see above"]
        if problems:                                       # the details are for the host's window, not the browser
            print(f"  [SHEET] {s.job['job_number']}: checklist / roll sheet not rewritten: {'; '.join(problems)}")
            build.warn("Checklist / roll sheet not rewritten. Open the job and use Rewrite checklist.")
        with DB.connect() as conn:
            saved = _load_job(conn, job_id)
        return {"success": True, "job": saved, "rolls": len(s.rolls), "files": s.names, "serial_start": s.start,
                "serial_end": s.start + s.total - 1 if s.start else None, "warnings": build.warnings}, 201
    except Stop as stop:
        return stop.answer
    except Exception:
        build.rollback("adding the data sheet failed unexpectedly")
        raise


def _started_rolls(conn, job_id) -> int:
    return conn.execute("SELECT COUNT(*) FROM job_rolls WHERE job_id=? AND (status != 'pending' OR started_at IS NOT NULL)",
                        (job_id,)).fetchone()[0]


def _job_sheet_refusal(conn, job):
    """Why this job can't be given a data sheet now, or None."""
    if job["upc"]:
        return "This job has a UPC, so its labels already have serials from that UPC."
    if job["data_sheet"]:
        return "This job already has a data sheet. Use Add data for more labels."
    if job["archived_at"]:
        return "This job is archived. Move it back to jobs first."
    if job["status"] in ("Complete", "Cancelled"):
        return f"This job is {job['status'].lower()}. Reopen it first."
    started = _started_rolls(conn, job["id"])
    if started:
        return f"{started} roll(s) of this job have been started, so its roll tracker can't be replaced."
    return None


def _read_job_sheet(job_id, data) -> SimpleNamespace:
    s = SimpleNamespace(job_id=job_id, preview=bool(data.get("preview")),
                        who=(text_of(data, "operator") or actor() or "")[:40] or None)
    with DB.connect() as conn:
        s.job = job = _load_job(conn, job_id)
        if not job:
            raise refuse("Job not found", 404)
        why = _job_sheet_refusal(conn, job)
        if why:
            raise refuse(why, 409)
        s.old_rolls = conn.execute("SELECT COUNT(*) FROM job_rolls WHERE job_id=?", (job_id,)).fetchone()[0]
    s.kind = sheet_for_customer(job["customer"])
    if not s.kind:
        raise refuse(f"{job['customer']} has no data sheet yet. Set one up in Tools > Customer data sheets first.", 404)
    given = {k: data[k] if k in data else job[k] for k in ("quantity", "overage_pct", "lpr", "qty_db")}
    try:
        s.quantity = _quantity(given["quantity"], required=True)
        s.lpr = _int(given["lpr"], "Labels per roll", required=True)
        s.qty_db = _int(given["qty_db"], "Qty per DB file")
        s.overage = _overage(given["overage_pct"])
    except ValueError as e:
        raise refuse(e.args[0], 400)
    s.total = production_qty(s.quantity, s.overage)
    too_big = sheet_size_error(s.total, s.qty_db)
    if too_big:
        raise refuse(too_big, 400)
    s.folder = job["folder_path"]
    if not s.folder or not os.path.isdir(s.folder):
        raise refuse("The job folder isn't reachable from the host PC. Nothing was changed.", 503)
    s.label, s.names = _free_data_names(s.folder, job["job_ticket"] or job["job_number"], len(db_file_split(s.total, s.qty_db)))
    return s


def _free_data_names(folder, label, parts):
    """(label, file names) not in the Data folder yet, so a file someone put there is never written over."""
    data_dir = os.path.join(folder, "Data")
    there = {n.lower() for n in os.listdir(data_dir)} if os.path.isdir(data_dir) else set()
    for n in itertools.count(1):
        tried = label if n == 1 else f"{label} ({n})"
        names = go2_file_names(tried, parts)
        if not there & {x.lower() for x in names}:
            return tried, names


def _preview_job_sheet(s) -> dict:
    """What adding the sheet would do. Reserves nothing."""
    start = SHEETS_SEQ.next_start(s.kind) if s.kind in SEQ_SHEET_KEYS else None
    if start and start + s.total - 1 > SHEETS_SEQ.SEQ_SHEETS[s.kind]["max"]:
        raise refuse("That runs past the largest number this data sheet can hold.", 400)
    n = -(-s.total // s.lpr)

    def roll(k):                    # one roll of the plan, without making the whole plan
        skip = (k - 1) * s.lpr
        r = _roll_plan(s.kind, None, start + skip if start else None, min(s.lpr, s.total - skip), s.lpr, k)[0]
        return {f: r[f] for f in ("roll_number", "quantity", "epc_start", "epc_end")}
    return {"preview": True, "customer": DATA_SHEETS[s.kind]["customer"], "total": s.total, "rolls": n,
            "replaces": s.old_rolls, "files": s.names, "shown": [roll(k) for k in sorted({1, min(2, n), n})],
            "serial_start": start, "serial_end": start + s.total - 1 if start else None}


def _take_job_sheet_numbers(build, s):
    note = "added to the job" + (f" +{s.overage:g}%" if s.overage else "")
    try:
        alloc = _reserve_numbers(build, s.kind, None, s.job["job_number"], s.total, note, s.who)
    except SHEETS_SEQ.SheetSerialError as e:
        raise build.stop(f"{e.args[0]} Nothing was changed.", 400)
    except Exception:
        traceback.print_exc()
        raise build.stop("The numbers couldn't be reserved, so nothing was changed.", 500)
    s.start = alloc["start"] if alloc else None
    s.gap = " The numbers it took stay recorded as used, so they are never handed out again." if alloc else ""


def _write_job_sheet_files(build, s):
    s.rolls = _roll_plan(s.kind, None, s.start, s.total, s.lpr)
    try:
        opts = {} if s.kind in SEQ_SHEET_KEYS else {"exclude": read_go2_epcs(s.folder)}
        gen = _generate_data_files(s.kind, s.folder, None, s.label, s.start, s.total, s.qty_db, **opts)
        files = gen["files"]
    except Exception:
        traceback.print_exc()
        raise build.stop("The data files couldn't be written, so the job wasn't changed." + s.gap, 500,
                         because=f"sheet not written for {s.job['job_number']}")

    def remove_files(why):
        for f in files:
            try: os.remove(f)
            except OSError: pass
    build.took("data files", undo=remove_files)
    s.originals = _keep_originals(build, s.folder, gen)


def _save_job_sheet(build, s):
    job = s.job
    with DB.connect() as conn:
        try:
            now = _lock_job(conn, s.job_id)                # nobody can start a roll from here until this is saved
            why = _job_sheet_refusal(conn, now) if now else "The job was deleted."
            if not why and now["customer"] != job["customer"]:
                why = "The job's customer was just changed."
            if why:
                conn.rollback()
                raise build.stop(why + s.gap, 409, because=f"{job['job_number']} changed while its sheet was made")
            conn.execute("DELETE FROM job_rolls WHERE job_id=?", (s.job_id,))
            conn.execute("UPDATE jobs SET data_sheet=?, job_type='special', quantity=?, overage_pct=?, lpr=?, qty_db=?, start_serial=?,"
                         " updated_at=? WHERE id=?",
                         (s.kind, s.quantity, s.overage, s.lpr, s.qty_db, s.start, now_str(), s.job_id))
            _insert_rolls(conn, s.job_id, s.rolls)
            DFILES.save(conn, s.job_id, s.originals, now_str(), replace=True)
            more = s.total != production_qty(job["quantity"] or 0, job["overage_pct"] or 0)
            recount = READY.reopen(conn, s.job_id, ["material"]) if more else []
            log_activity(conn, "data_added", s.job_id,
                         f"{job_label(job)}: {DATA_SHEETS[s.kind]['customer']} data sheet added, {s.total:,} labels in {len(s.rolls)} rolls"
                         + (f", serials {s.start:,}–{s.start + s.total - 1:,}" if s.start else "")
                         + (f"; replaced the {s.old_rolls} roll(s) it had" if s.old_rolls else "")
                         + ("; Material counted has to be checked again" if recount else ""), s.who,
                         CHANGES.between({"total": job_total_qty(conn, job), "lpr": job["lpr"]}, {"total": s.total, "lpr": s.lpr}))
            conn.commit()
        except Stop:
            raise
        except Exception:
            conn.rollback()
            traceback.print_exc()
            raise build.stop("The job couldn't be saved, so it wasn't changed." + s.gap, 500,
                             because=f"sheet not saved for {job['job_number']}")
    build.keep()                    # saved: the files and numbers now belong to the job


def _discard_job(job_id, give_back=True):
    """Undo a job that failed: drop the reserved row. give_back also frees its job number for the next
    job, which is only safe when no serial or sheet number was recorded under it."""
    try:
        with DB.connect() as c:
            row = c.execute("SELECT job_number FROM jobs WHERE id=?", (job_id,)).fetchone()
            c.execute("DELETE FROM jobs WHERE id=?", (job_id,))
            # Give the number back if nothing was issued after it (no serials were taken under it).
            if row and give_back:
                n = int(row["job_number"].split("-")[1])
                c.execute("UPDATE app_settings SET value=? WHERE key='job_number_last' AND value=?", (str(n - 1), str(n)))
            c.commit()
    except Exception:
        pass


def _insert_rolls(conn, job_id, rolls, addition_id=None):
    ts = now_str()
    for r in rolls:
        conn.execute("""INSERT OR IGNORE INTO job_rolls (job_id, roll_number, quantity,
            serial_start, serial_end, epc_start, epc_end, status, created_at, addition_id)
            VALUES (?,?,?,?,?,?,?,'pending',?,?)""",
            (job_id, r["roll_number"], r["quantity"], r["serial_start"], r["serial_end"],
             r["epc_start"], r["epc_end"], ts, addition_id))


def ensure_rolls(conn, job: dict) -> list:
    rows = [dict(r) for r in conn.execute(
        "SELECT * FROM job_rolls WHERE job_id=? ORDER BY roll_number", (job["id"],))]
    if rows:
        return rows
    total = production_qty(job.get("quantity") or 0, job.get("overage_pct") or 0)
    if job.get("upc"):
        plan = roll_plan(job["upc"], job.get("start_serial"), total, job.get("lpr") or 0, filter_value=job.get("epc_filter"))
    else:
        plan = roll_plan_plain(total, job.get("lpr") or 0)
    if not plan:
        return []
    _insert_rolls(conn, job["id"], plan); conn.commit()
    return [dict(r) for r in conn.execute(
        "SELECT * FROM job_rolls WHERE job_id=? ORDER BY roll_number", (job["id"],))]


# ══════════════════════════════════════════════════════════════════════════════
# Pages + lookups
# ══════════════════════════════════════════════════════════════════════════════
@app.route("/")
def index():
    return render_template("index.html", version=APP_VERSION)


@app.route("/orders")
def orders_page():
    """Where is my order? The look-only page for other teams."""
    return render_template("orders.html")


@app.route("/api/orders")
def api_orders():
    """What /orders shows. orders.py picks what other teams may see; send nothing from here that it left out."""
    with DB.connect() as conn:
        return jsonify(ORDERS.search(conn, request.args.get("q", "")[:120], clean_po, datetime.now()))


@app.route("/favicon.ico")
def favicon():
    return send_file(os.path.join(os.path.dirname(os.path.abspath(__file__)), "static", "brand", "jobmanager.ico"), max_age=86400)


_folder_cache = {"t": 0, "names": []}


def _customer_folders():
    if time.time() - _folder_cache["t"] > 300:
        try:
            _folder_cache["names"] = sorted(
                e.name for e in os.scandir(Z_DRIVE_BASE) if e.is_dir() and not e.name.startswith("."))
        except OSError:
            _folder_cache["names"] = []
        _folder_cache["t"] = time.time()
    return _folder_cache["names"]


def _dedupe(values):
    seen = {}
    for v in values:
        v = (v or "").strip()
        if v and v.lower() not in seen:
            seen[v.lower()] = v
    return sorted(seen.values(), key=str.lower)


def _customer_names(on_jobs):
    """The names New job offers. A joined name is left out, and so is its job folder on Z:."""
    gone = {NAMES.flat(safe_folder_name(n)) for n in NAMES.lookup()}
    return NAMES.once(CUSTOMERS + on_jobs + [f for f in _customer_folders() if NAMES.flat(f) not in gone])


@app.route("/api/meta")
def api_meta():
    with DB.connect() as conn:
        hist_c = [r[0] for r in conn.execute("SELECT DISTINCT customer FROM jobs")]
        hist_s = [r[0] for r in conn.execute("SELECT DISTINCT label_size FROM jobs")]
        inlays = [r[0] for r in conn.execute(
            "SELECT inlay_type FROM jobs WHERE inlay_type IS NOT NULL GROUP BY inlay_type ORDER BY COUNT(*) DESC")]
        parts = [r[0] for r in conn.execute("SELECT DISTINCT part_number FROM jobs")]
        ribbons = [r[0] for r in conn.execute("SELECT DISTINCT ribbon FROM jobs")]
        stock = [(r[0], r[1] or "", r[2] or "") for r in conn.execute(
            "SELECT part_number, label_size, inlay FROM stock_parts ORDER BY match_key")]
        stock_inlays = [r[0] for r in conn.execute("SELECT DISTINCT inlay FROM stock_parts WHERE inlay IS NOT NULL")]
        listed_inlays = [r[0] for r in conn.execute("SELECT name FROM inlays")]
        offered = _inlays_offered(conn)
        stock_sizes = [r[0] for r in conn.execute("SELECT DISTINCT label_size FROM stock_parts WHERE label_size IS NOT NULL")]
    seq_next = {k: SHEETS_SEQ.next_start(k) for k in list(SEQ_SHEET_KEYS) if not DATA_SHEETS[k].get("retired")}
    # Each inlay once, however a job spelled it: the stock list's spelling wins, then the Inlays list's. What we run comes first.
    # Only the ones on the stock list or switched on in Settings are offered; any other can still be typed.
    spelled = {}
    for i in stock_inlays + listed_inlays + inlays:
        spelled.setdefault(_inlay_key(i), i)
    used = _dedupe([spelled[_inlay_key(i)] for i in inlays + stock_inlays])
    inlays = used + [i for i in _dedupe(list(spelled.values())) if i not in used]
    inlays = [i for i in inlays if _inlay_key(i) in offered] if offered else inlays
    return jsonify({
        "version": APP_VERSION, "system": SYSTEM,
        "epc_filters": [[k, filter_text(k)] for k in EPC_FILTERS], "epc_filter_default": DEFAULT_FILTER,
        "db_path": DB_PATH, "registry_dir": SERIAL_REGISTRY_DIR, "z_drive_base": Z_DRIVE_BASE,
        "z_reachable": os.path.isdir(Z_DRIVE_BASE), "z_shared": not Z_IS_DEFAULT,
        "customers": _customer_names(hist_c), "joined_names": NAMES.lookup(),
        "label_sizes": _dedupe(LABEL_SIZES + hist_s + stock_sizes),
        "inlays": inlays, "statuses": STATUSES, "hold_reasons": HOLDS.REASONS, "stop_reasons": STOPS.REASONS, "printer_faults": TROUBLE.listed(),
        "stock": [{"part": p, "size": s, "inlay": i} for p, s, i in stock],
        "stock_parts": [p for p, _, _ in stock],
        "parts": _dedupe([p for p, _, _ in stock] + parts),
        "ribbons": _dedupe(RIBBONS + [c["name"] for c in RIBBON.COLORED] + ribbons),
        "materials": [{"name": m, "ribbon": RIBBON.RIBBONS[m]} for m in RIBBON.MATERIALS],
        "colored_ribbons": RIBBON.COLORED, "ribbon_narrow_max": RIBBON.NARROW_MAX, "ribbon_widths": [RIBBON.NARROW, RIBBON.WIDE],
        "names": _recent_names(), "serials": {**SS.health(), "registry_gaps": _registry_gap_count["n"]},
        "settings": get_settings(), "backup": backup_health(),
        "data_sheets": [{"key": k, "customer": c["customer"], "label": c["label"], "detail": c["detail"],
                         "sequential": c["sequential"], "epc_note": c["epc_note"],
                         "columns": sheet_columns(k, seq_next[k], SHEETS_SEQ.SEQ_SHEETS[k]["max"]) if k in seq_next else [],
                         "retired": bool(c.get("retired"))} for k, c in list(DATA_SHEETS.items())],
        "cdo_next": SHEETS_SEQ.next_start(CDO_SHEET),
        "roll_print_host": ROLLPRINT.host_prints(),
        "address": APPADDR.lasting(ADDRESS, HOST, PORT),
        "roll_print_off": ROLLPRINT.ROLL_SHEET_PRINT == "off",
        "seq_next": seq_next,
    })


def _recent_names():
    with DB.connect() as conn:
        rows = [r[0] for r in conn.execute("""SELECT actor FROM activity WHERE actor IS NOT NULL AND actor != ''
        AND actor NOT IN ('Import', 'System') GROUP BY actor ORDER BY MAX(ts) DESC LIMIT 40""")]
    return rows


@app.route("/api/attention")
def api_attention():
    """The Needs attention list on the Jobs screen (attention.py): lines to show, and lines hidden with Later."""
    now = datetime.now()
    with DB.connect() as conn:
        shown, hidden = ATTN.split(conn, ATTN.items(conn, now), now)
        conn.commit()
    return jsonify({"items": shown, "hidden": hidden})


@app.route("/api/attention/hide", methods=["POST"])
def api_attention_hide():
    data = json_body()
    who = text_of(data, "who")[:40]
    if data.get("mode") not in ATTN.MODES:
        return err("Choose how long to hide it")
    if not who:
        return err("Enter your name")
    now = datetime.now()
    with DB.connect() as conn:
        item = next((i for i in ATTN.items(conn, now) if i["key"] == data.get("key")), None)
        if not item:
            return err("That line has already cleared.", 404)
        if item["kind"] in ATTN.NO_LATER:
            return err("A question stays here until it is answered.")
        ATTN.hide(conn, item, data["mode"], who, now)
        conn.commit()
    return jsonify({"success": True})


@app.route("/api/attention/unhide", methods=["POST"])
def api_attention_unhide():
    data = json_body()
    with DB.connect() as conn:
        ATTN.unhide(conn, str(data.get("key") or ""))
        conn.commit()
    return jsonify({"success": True})


@app.route("/api/stamp")
def api_stamp():
    """Cheap change marker the browser polls to know when to refresh."""
    with DB.connect() as conn:
        r = conn.execute("""SELECT (SELECT COUNT(*) FROM jobs) c, (SELECT MAX(updated_at) FROM jobs) m,
                               (SELECT MAX(id) FROM activity) a,
                               (SELECT value FROM app_settings WHERE key='priority_version') p,
                               (SELECT COUNT(*) || ':' || IFNULL(MAX(hidden_at), '') FROM attention_hidden) h,
                               (SELECT IFNULL(MAX(id), 0) FROM proof_log) pl""").fetchone()
        proofs_open = PTODO.todo(conn, datetime.now())["total"]
        to_read = TRAINING.to_read(conn)
        notices = NOTICES.showing(conn, datetime.now())
    h = {**SS.health(), "registry_gaps": _registry_gap_count["n"]}
    return jsonify({"joined_names": NAMES.lookup(), "stamp": f"{r['c']}|{r['m']}|{r['a']}|{r['p']}|{r['h']}|{r['pl']}|{JTPL.version()}",
                    "proofs_open": proofs_open, "version": APP_VERSION, "update": UPDATES.available(),
                    "can_update": can_update(), "to_read": to_read, "notices": notices,
                    "serials_ok": h["registry_ok"] and not h["conflicts"], "serials": h,
                    "backup": backup_health()})


# ── Training and sign-offs (training.py) ──────────────────────────────────────
def _training_write(fn):
    """Run fn(conn, data, who, now), which returns the words for the activity list or None, and commit."""
    data = json_body()
    who = text_of(data, "who")[:TRAINING.NAME_MAX] or actor() or ""
    try:
        with DB.connect() as conn:
            conn.execute("BEGIN IMMEDIATE")
            words = fn(conn, data, who, datetime.now())
            if words:
                log_activity(conn, "training", None, words, who)
            conn.commit()
            return jsonify({"success": True, **TRAINING.listing(conn)})
    except TRAINING.TrainingError as e:
        return err(str(e), e.status)


@app.route("/api/training")
def api_training():
    with DB.connect() as conn:
        return jsonify(TRAINING.listing(conn))


@app.route("/api/training/people", methods=["POST"])
def api_training_people():
    return _training_write(lambda conn, d, who, now: "Added to Training: " + ", ".join(TRAINING.add_people(conn, text_of(d, "names"), who, now)))


@app.route("/api/training/people/<int:pid>", methods=["PATCH"])
def api_training_person(pid):
    """{name} renames, {here: true/false} brings back or takes off the list."""
    def change(conn, d, who, now):
        if isinstance(d.get("here"), bool):
            return TRAINING.set_here(conn, pid, d["here"], who, now)
        return TRAINING.rename(conn, pid, text_of(d, "name"))
    return _training_write(change)


@app.route("/api/training/people/<int:pid>/signoffs", methods=["POST"])
def api_training_sign_off(pid):
    return _training_write(lambda conn, d, who, now: TRAINING.sign_off(
        conn, pid, text_of(d, "item"), d.get("passed"), text_of(d, "level"), text_of(d, "trainer"), text_of(d, "done_on"), text_of(d, "note"), who, now))


@app.route("/api/training/changes", methods=["POST"])
def api_training_change():
    return _training_write(lambda conn, d, who, now: TRAINING.post_change(
        conn, text_of(d, "which"), text_of(d, "revision"), text_of(d, "what"), text_of(d, "place"), who, now))


@app.route("/api/training/changes/<int:cid>/sign", methods=["POST"])
def api_training_read(cid):
    def sign(conn, d, who, now):
        pid = text_of(d, "person_id")
        if not pid.isdigit():
            raise TRAINING.TrainingError("Pick your name.")
        return TRAINING.sign_read(conn, cid, int(pid), who, now)
    return _training_write(sign)


@app.route("/api/training/<kind>/<int:row_id>/take-back", methods=["POST"])
def api_training_take_back(kind, row_id):
    undo = {"signoffs": TRAINING.undo_sign_off, "changes": TRAINING.undo_change, "reads": TRAINING.undo_read}.get(kind)
    if not undo:
        return err("Not found", 404)
    return _training_write(lambda conn, d, who, now: undo(conn, row_id, who, now))


# ── A notice on every screen (notices.py) ─────────────────────────────────────
def _notice_write(fn):
    """Run fn(conn, who, now), which returns the words for the activity list or None, and commit."""
    who = text_of(json_body(), "who") or actor() or ""
    try:
        with DB.connect() as conn:
            conn.execute("BEGIN IMMEDIATE")
            words = fn(conn, who, datetime.now())
            if words:
                log_activity(conn, "notice", None, words, who)
            conn.commit()
    except NOTICES.NoticeError as e:
        return err(str(e), e.status)
    return jsonify({"success": True})


@app.route("/api/notices")
def api_notices():
    encoders = get_settings()["encoders"].split("\n")
    with DB.connect() as conn:
        return jsonify(NOTICES.listing(conn, encoders, datetime.now()))


@app.route("/api/notices", methods=["POST"])
def api_notice_post():
    data = json_body()
    return _notice_write(lambda conn, who, now: "Notice on every screen: "
                         + NOTICES.post(conn, text_of(data, "body"), text_of(data, "until"), who, now)["body"])


@app.route("/api/notices/<int:nid>/seen", methods=["POST"])
def api_notice_seen(nid):
    """Got it."""
    return _notice_write(lambda conn, who, now: NOTICES.got_it(conn, nid, who, now))


@app.route("/api/notices/<int:nid>/end", methods=["POST"])
def api_notice_end(nid):
    def end(conn, who, now):
        n = NOTICES.take_down(conn, nid, who, now)
        return f"Notice taken down: {n['body']}" if n else None
    return _notice_write(end)


# ══════════════════════════════════════════════════════════════════════════════
# Proofs library
# ══════════════════════════════════════════════════════════════════════════════
def _proof_write(fn):
    """Run fn(conn, now, who) and commit. A ProofError or a constraint clash leaves the `with` block, so the
    write rolls back and no lock is held while the error is answered."""
    try:
        with DB.connect() as conn:
            out = fn(conn, datetime.now(), actor())
            conn.commit()
    except PLIB.ProofError as e:
        return err(explain(e), e.code, **e.extra)
    except sqlite3.IntegrityError:          # e.g. two PCs adding a version to one proof at once
        return err("Someone else changed this proof just now. Reload it and try again.", 409)
    return out


def _proof_upload():
    f = request.files.get("file")
    return f.read() if f else b""


def _open_folder(folder):
    """Show a folder in the host PC's file window (the caller has checked the request came from the host PC)."""
    if not folder or not os.path.isdir(folder):
        return err("Folder not found")
    try:
        subprocess.Popen({"Windows": ["explorer", folder], "Darwin": ["open", folder]}.get(SYSTEM, ["xdg-open", folder]))
    except OSError:
        return err("The folder couldn't be opened on the host PC. Open it by hand: " + folder, 500)
    return jsonify({"success": True})


def _proof_version(vid):
    with DB.connect() as conn:
        return conn.execute("SELECT * FROM proof_versions WHERE id=?", (vid,)).fetchone()


@app.route("/api/proofs")
def api_proofs():
    a = request.args
    try:
        page, per = int(a.get("page", 1)), int(a.get("per", 50))
    except ValueError:
        return err("Bad page or size")
    with DB.connect() as conn:
        out = PLIB.search(conn, a.get("q", ""), a.get("state", ""), a.get("customer", ""), a.get("label_size", ""),
                          a.get("kind", ""), a.get("sort", "customer"), a.get("dir") == "desc", page, per, a.get("renewal", ""), first=a.get("first", ""))
        out["open"] = PTODO.todo(conn, datetime.now())["total"]
    return jsonify(out)


@app.route("/api/proofs/todo")
def api_proofs_todo():
    """What the Proofs page opens on: jobs that need a proof, drafts, and proofs waiting for approval."""
    with DB.connect() as conn:
        out = PTODO.todo(conn, datetime.now())
        out["archive"] = conn.execute("SELECT COUNT(*) FROM proofs").fetchone()[0]
        out["followups"] = FOLLOW.overdue_count(conn, datetime.now())
        out["files"] = PFILES.count(conn)
    return jsonify(out)


@app.route("/api/proofs/pantone")
def api_pantone_colors():
    with DB.connect() as conn:
        return jsonify({"colors": PANTONE.colors(conn), "ribbons": PANTONE.RIBBON_COLORS})


@app.route("/api/proofs/pantone", methods=["POST"])
def api_pantone_save():
    d = json_body()
    out = _proof_write(lambda c, now, who: PANTONE.save(c, d.get("name"), d.get("hex"), d.get("ribbon")))
    return jsonify({"color": out[0], "colors": out[1]}) if isinstance(out[0], dict) else out


@app.route("/api/proofs/pantone", methods=["DELETE"])
def api_pantone_remove():
    name = json_body().get("name")
    return jsonify({"colors": _proof_write(lambda c, now, who: PANTONE.remove(c, name))})


@app.route("/api/proofs/for-job")
def api_proof_for_job():
    """What New job shows about the proof before the job is made."""
    a = request.args
    upc = a.get("upc", "").strip()
    upc, picked = upc if validate_upc(upc)["valid"] else "", a.get("proof_id", type=int)
    with DB.connect() as conn:
        listed = ITEMS.proof_id(conn, a.get("customer", ""), upc) if upc and not picked and "skip_list" not in a else None
        return jsonify({**PJOBS.state(conn, datetime.now(), upc, a.get("customer", ""), a.get("part", ""), picked or listed), "listed": bool(listed)})


@app.route("/api/proofs/<int:pid>")
def api_proof(pid):
    with DB.connect() as conn:
        out = PLIB.get(conn, pid)
        if out:
            out["followup"] = (FOLLOW.for_proof(conn, pid, datetime.now()) or {}).get("followup")
    return jsonify(out) if out else err("Proof not found", 404)


@app.route("/api/proofs", methods=["POST"])
def api_proof_add():
    out = _proof_write(lambda c, now, who: PLIB.add_proof(
        c, {k: request.form.get(k) for k in PLIB.FIELDS}, _proof_upload(), who, now, request.form.get("note", "")))
    return out if isinstance(out, tuple) else (jsonify(out), 201)


@app.route("/api/proofs/<int:pid>/versions", methods=["POST"])
def api_proof_add_version(pid):
    out = _proof_write(lambda c, now, who: PLIB.add_version(
        c, pid, _proof_upload(), who, now, request.form.get("note", "")))
    return out if isinstance(out, tuple) else (jsonify(out), 201)


@app.route("/api/proofs/<int:pid>", methods=["PATCH"])
def api_proof_update(pid):
    data = json_body()
    out = _proof_write(lambda c, now, who: PLIB.edit_details(
        c, pid, {k: data[k] for k in PLIB.FIELDS if k in data}, who, now))
    return out if isinstance(out, tuple) else jsonify({"success": True, "reapprove": bool(out)})


@app.route("/api/proofs/versions/<int:vid>", methods=["DELETE"])
def api_proof_delete_draft(vid):
    out = _proof_write(lambda c, now, who: PLIB.delete_draft(c, vid, request.args.get("since"), who, now))
    return out if isinstance(out, tuple) else jsonify(out)


@app.route("/api/proofs/versions/<int:vid>/request", methods=["PATCH"])
def api_proof_request(vid):
    data = request.get_json(silent=True)
    out = _proof_write(lambda c, now, who: PLIB.set_request(c, vid, data, who, now))
    return out if isinstance(out, tuple) else jsonify({"success": True})


@app.route("/api/proofs/<int:pid>/asks")
def api_proof_asks(pid):
    """What the customer asked to have changed and is not in a PDF yet."""
    with DB.connect() as conn:
        return jsonify({"asks": PASKS.current(conn, pid)})


@app.route("/api/proofs/<int:pid>/asks", methods=["POST"])
def api_proof_asks_add(pid):
    text = text_of(json_body(), "text")
    out = _proof_write(lambda c, now, who: PLIB.add_asks(c, pid, text, who, now))
    return out if isinstance(out, tuple) else jsonify({"asks": out})


@app.route("/api/proofs/asks/<int:aid>", methods=["DELETE"])
def api_proof_ask_remove(aid):
    out = _proof_write(lambda c, now, who: PLIB.remove_ask(c, aid, who, now))
    return out if isinstance(out, tuple) else jsonify({"asks": out})


@app.route("/api/proofs/versions/<int:vid>/approve", methods=["POST"])
def api_proof_approve(vid):
    d = json_body()
    out = _proof_write(lambda c, now, who: PLIB.approve(
        c, vid, text_of(d, "on"), text_of(d, "by"), text_of(d, "reference"), who, now))
    return out if isinstance(out, tuple) else jsonify({"success": True})


@app.route("/api/proofs/versions/<int:vid>/unapprove", methods=["POST"])
def api_proof_unapprove(vid):
    out = _proof_write(lambda c, now, who: PLIB.unapprove(c, vid, who, now))
    return out if isinstance(out, tuple) else jsonify({"success": True})


@app.route("/api/proofs/versions/<int:vid>/approval", methods=["POST"])
def api_proof_record_approval(vid):
    """The approval a proof from the old registry already had."""
    d = json_body()
    out = _proof_write(lambda c, now, who: FOLLOW.record_approval(
        c, vid, text_of(d, "on"), text_of(d, "by"), text_of(d, "reference"), who, now))
    return out if isinstance(out, tuple) else jsonify({"success": True})


@app.route("/api/proofs/followups")
def api_proof_followups():
    a = request.args
    try:
        page, per = int(a.get("page", 1)), int(a.get("per", 50))
    except ValueError:
        return err("Bad page or size")
    with DB.connect() as conn:
        return jsonify(FOLLOW.page(conn, datetime.now(), a.get("q", ""), a.get("scope", "actions"), page, per))


@app.route("/api/proofs/followups", methods=["POST"])
def api_proof_followup_save():
    d = json_body()
    ids = [d.get(k) if type(d.get(k)) is int else None for k in ("proof_id", "tracked_id")]
    out = _proof_write(lambda c, now, who: FOLLOW.save(c, *ids, d, who, now))
    return out if isinstance(out, tuple) else jsonify({"success": True})


@app.route("/api/proofs/tracked", methods=["POST"])
def api_proof_track():
    """Track one item (JSON), or every item in a CSV file."""
    def add(c, now, who):
        return FOLLOW.track(c, FOLLOW.read_csv(_proof_upload()) if "file" in request.files else [json_body()], who, now)
    out = _proof_write(add)
    return out if isinstance(out, tuple) else (jsonify(out), 201)


@app.route("/api/proofs/tracked/<int:tid>", methods=["DELETE"])
def api_proof_untrack(tid):
    out = _proof_write(lambda c, now, who: FOLLOW.untrack(c, tid, who, now))
    return out if isinstance(out, tuple) else jsonify({"success": True})


@app.route("/api/proofs/<int:pid>/replaces", methods=["POST"])
def api_proof_replaces(pid):
    """Which other item's proof this one replaces ({"proof_id": null} for none)."""
    old = json_body().get("proof_id")
    if type(old) not in (int, type(None)):
        return err("Choose a proof")
    out = _proof_write(lambda c, now, who: PLIB.set_replaces(c, pid, old, who, now))
    return out if isinstance(out, tuple) else jsonify({"success": True})


# New PDFs: files in the proofs folder that are not on the Proofs screen yet.
@app.route("/api/proofs/files")
def api_proof_files():
    with DB.connect() as conn:
        return jsonify(PFILES.listing(conn, request.args.get("hidden") == "1"))


@app.route("/api/proofs/files/scan", methods=["POST"])
def api_proof_files_scan():
    PFILES.start_scan()
    return jsonify(PFILES.status())


@app.route("/api/proofs/files/hide", methods=["POST"])
def api_proof_files_hide():
    d = json_body()
    out = _proof_write(lambda c, now, who: PFILES.hide(c, d.get("ids"), d.get("hidden", True), who, now))
    return out if isinstance(out, tuple) else jsonify(out)


@app.route("/api/proofs/files/<int:fid>", methods=["POST"])
def api_proof_file(fid):
    """File a found PDF as a new proof, as a new version, or as the signed copy that approves one."""
    d = json_body()
    out = _proof_write(lambda c, now, who: PFILES.file(c, fid, d, who, now))
    return out if isinstance(out, tuple) else (jsonify(out), 201)


@app.route("/api/proofs/files/<int:fid>/pdf")
def api_proof_file_pdf(fid):
    try:
        with DB.connect() as conn:
            path = PFILES.path_of(conn, fid)["path"]
    except PLIB.ProofError as e:
        return err(str(e), e.code)
    if not path.lower().endswith(".pdf") or not os.path.isfile(path):
        return err("This PDF can't be read right now.", 404, path=path)
    return send_file(path, mimetype="application/pdf", max_age=0)


def start_proof_files():
    """Look in the proofs folder a minute after the start, then every half hour, when Settings says so."""
    def run():
        wait = 60
        while True:
            time.sleep(wait)
            wait = PROOF_FILES_EVERY
            try:
                with DB.connect() as conn:
                    early = PFILES.import_first(conn)
                if PLIB.PROOF_ROOT and get_settings()["proof_files_look"] and not early:
                    PFILES.start_scan()
            except Exception as e:
                print(f"  [PROOFS] looking for new PDFs failed: {e}")
    threading.Thread(target=run, daemon=True, name="proof-files-timer").start()


PROOF_REPORTS = {"artwork-age": ("Proof artwork age", FOLLOW.report_age), "coverage": ("Proof coverage", FOLLOW.report_coverage),
                 "follow-ups": ("Proof follow-ups", FOLLOW.report_followups), "history": ("Proof follow-up history", FOLLOW.report_history)}


@app.route("/api/proofs/reports/<name>")
def api_proof_report(name):
    if name not in PROOF_REPORTS:
        return err("There is no report with that name", 404)
    title, make = PROOF_REPORTS[name]
    now = datetime.now()
    more = (request.args.get("q", ""), request.args.get("scope", "actions")) if name == "follow-ups" else ()
    with DB.connect() as conn:
        data = make(conn, now, *more)
    return send_file(io.BytesIO(data), as_attachment=True, download_name=f"{title} {now:%Y-%m-%d}.csv", mimetype="text/csv")


@app.route("/api/proofs/versions/<int:vid>/pdf")
def api_proof_pdf(vid):
    v = _proof_version(vid)
    if not v:
        return err("Proof version not found", 404)
    path = v["pdf_path"]
    if not path or not os.path.isfile(path):
        return err("This PDF can't be read right now.", 404, path=path)
    return send_file(path, mimetype="application/pdf", max_age=0)


@app.route("/api/proofs/versions/<int:vid>/check")
def api_proof_check(vid):
    """Whether the PDF on disk is still the one that was filed."""
    v = _proof_version(vid)
    return jsonify({"file": PLIB.check_file(v)}) if v else err("Proof version not found", 404)


@app.route("/api/proofs/versions/<int:vid>/print", methods=["POST"])
def api_proof_print(vid):
    v = _proof_version(vid)
    if not v:
        return err("Proof version not found", 404)
    if not v["pdf_path"] or not os.path.isfile(v["pdf_path"]):
        return err("This PDF can't be read right now.", 404, path=v["pdf_path"])
    if PLIB.check_file(v) == "changed":
        return err("This PDF was changed after it was filed, so it was not printed. Open it and check it first.", 409)
    msg = PROOFS.print_pdf(v["pdf_path"])
    # print_pdf's messages are worded for job creation (a copied proof, a job folder), so they aren't shown here.
    return err("This proof could not be printed. Open the PDF and print it from there.", detail=msg) if msg \
        else jsonify({"success": True})


@app.route("/api/proofs/versions/<int:vid>/open-folder", methods=["POST"])
def api_proof_open_folder(vid):
    if request.remote_addr not in ("127.0.0.1", "::1"):
        return err("Open folder only works on the host PC", 403)
    v = _proof_version(vid)
    return _open_folder(os.path.dirname(v["pdf_path"]) if v and v["pdf_path"] else "")


@app.route("/api/proofs/drafts", methods=["POST"])
def api_proof_save_draft():
    d = request.get_json(silent=True)
    d = d if isinstance(d, dict) else {}
    pid, base, job_id = d.get("proof_id"), d.get("base"), d.get("job_id")
    if type(pid) not in (int, type(None)) or not isinstance(base, (str, type(None))):
        return err("That is not a label spec.")

    def save(c, now, who):
        saved = PLIB.save_draft(c, pid, d.get("spec"), base, who, now, d.get("request"), d.get("asks"))
        if type(job_id) is int:                          # built from this job
            PJOBS.link(c, job_id, saved["proof_id"], now)
        return saved
    out = _proof_write(save)
    return out if isinstance(out, tuple) else jsonify(out)


@app.route("/api/proofs/taken", methods=["POST"])
def api_proofs_taken():
    """Which of these items the customer already has a proof for. Reads only; it is a POST because the list can be long."""
    d = json_body()
    items = d.get("items")
    if not isinstance(items, list) or len(items) > 200 or not all(isinstance(i, str) for i in items):
        return err("That is not a list of items.")
    with DB.connect() as conn:
        return jsonify({"taken": PLIB.taken(conn, d.get("customer"), items)})


@app.route("/api/proofs/versions/<int:vid>/make-pdf", methods=["POST"])
def api_proof_make_pdf(vid):
    d = request.get_json(silent=True)
    d = d if isinstance(d, dict) else {}
    base, art, rows, two, roll = (d.get(k) for k in ("base", "art", "rows", "page2", "roll"))
    saved = " The draft is saved."
    try:
        with DB.connect() as conn:
            v = PLIB.draft(conn, vid, base)
    except PLIB.ProofError as e:
        return err(explain(e), e.code)
    spec = json.loads(v["spec"])
    problem = PLIB.pdf_blocker(spec) or PROOF_PDF.problem(art, rows, two, roll)
    if problem:
        return err(problem)
    # Made before anything is written, so the database isn't held while the browser runs.
    pdf, problem = PROOF_PDF.make(PROOF_PDF.page_html(art, rows, spec["fields"].get("inlay"), v["pf_number"], v["n"], two, roll,
                                                      flipped=spec["fields"].get("orient") == "2"))
    if problem:
        return err(problem + saved, 500)
    out = _proof_write(lambda c, now, who: PLIB.file_draft(c, vid, base, pdf, who, now))
    if isinstance(out, tuple):
        res, code = out
        return err(res.get_json()["error"] + saved, code) if code == 400 else out
    return jsonify(out)


# ── Inlays: the antenna drawn behind the print on a proof ─────────────────────
INLAY_SIZES = ("L", "Y", "S", "B", "W")
INLAY_DRAWING_LIMIT = 500_000


def _inlay_key(name):
    """TX4216 M730, tx 4216-m730 and TX 4216 M730 are one inlay."""
    return re.sub(r"[\s_-]+", "", name or "").lower()


INLAYS_SHOWN = "inlays_shown"          # app_settings: the inlays offered without being on the stock list


def _inlays_shown(conn):
    row = conn.execute("SELECT value FROM app_settings WHERE key=?", (INLAYS_SHOWN,)).fetchone()
    try:
        return {str(k) for k in json.loads(row[0])} if row else set()
    except (TypeError, ValueError):
        return set()


def _show_inlay(conn, name, on):
    keys = _inlays_shown(conn)
    (keys.add if on else keys.discard)(_inlay_key(name))
    conn.execute("INSERT OR REPLACE INTO app_settings (key, value) VALUES (?, ?)", (INLAYS_SHOWN, json.dumps(sorted(keys))))


def _stock_inlays(conn):
    return {_inlay_key(r[0]) for r in conn.execute("SELECT DISTINCT inlay FROM stock_parts WHERE inlay IS NOT NULL")} - {""}


def _inlays_offered(conn):
    """The inlays people pick from. Empty when nothing is marked: then the whole list is offered."""
    return _stock_inlays(conn) | _inlays_shown(conn)


def _inlay_drawing_problem(url):
    m = re.fullmatch(r"data:image/(png|svg\+xml);base64,([A-Za-z0-9+/]+=*)", url) if isinstance(url, str) else None
    try:
        data = base64.b64decode(m[2], validate=True) if m else b""
    except ValueError:
        data = b""
    if len(data) > INLAY_DRAWING_LIMIT:
        return "That drawing is over 500 KB. Use a smaller one."
    good = data.startswith(b"\x89PNG\r\n\x1a\n") if m and m[1] == "png" else re.search(rb"<svg[\s>]", data[:4000])
    return None if good else "Choose an SVG or PNG drawing."


@app.route("/api/inlays")
def api_inlays():
    with DB.connect() as conn:
        stock, shown = _stock_inlays(conn), _inlays_shown(conn)
        r = jsonify([{**dict(r), "on_stock": _inlay_key(r["name"]) in stock,
                      "shown": not (stock or shown) or _inlay_key(r["name"]) in stock | shown}
                     for r in conn.execute("SELECT name, size_key, drawing FROM inlays ORDER BY name COLLATE NOCASE")])
    r.headers["Cache-Control"] = "no-cache"       # over 1 MB of drawings: a browser that has them asks if they changed
    r.add_etag()
    return r.make_conditional(request)


@app.route("/api/inlays", methods=["POST"])
def api_inlay_save():
    d = request.get_json(silent=True)
    d = d if isinstance(d, dict) else {}
    name, size, drawing = str(d.get("name") or "").strip(), d.get("size_key") or None, d.get("drawing") or None
    if not name or len(name) > 60:
        return err("Enter the inlay's name")
    if size and size not in INLAY_SIZES:
        return err("Choose one of the label sizes")
    if drawing and _inlay_drawing_problem(drawing):
        return err(_inlay_drawing_problem(drawing))
    with DB.connect() as conn:
        names = [r[0] for r in conn.execute("SELECT name FROM inlays")]
        same = next((n for n in names if _inlay_key(n) == _inlay_key(name)), None)
        if same and name not in names:
            return err(f"That inlay is already on the list as {same}.")
        conn.execute("INSERT INTO inlays (name, size_key, drawing) VALUES (?,?,?) ON CONFLICT(name) DO UPDATE SET "
                     "size_key=excluded.size_key, drawing=excluded.drawing", (name, size, drawing))
        if _inlay_key(name) not in _stock_inlays(conn):
            if name not in names:                 # one just added is one about to be used
                _show_inlay(conn, name, True)
            elif isinstance(d.get("show"), bool):
                _show_inlay(conn, name, d["show"])
        conn.commit()
    return jsonify({"success": True})


@app.route("/api/inlays/<path:name>", methods=["DELETE"])
def api_inlay_remove(name):
    with DB.connect() as conn:
        gone = conn.execute("DELETE FROM inlays WHERE name=?", (name,)).rowcount
        if gone:
            _show_inlay(conn, name, False)
        conn.commit()
    return jsonify({"success": True}) if gone else err("That inlay is no longer on the list.", 404)


# ── Label fonts: Bogle comes with the app (static/fonts/). A file in label_fonts/ on the host PC is used instead of ours. ─
LABEL_FONTS = {"Bogle": "Bogle-Regular", "Bogle Bold": "Bogle-Bold", "Bogle Black": "Bogle-Black"}
SHIPPED_FONTS_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "static", "fonts")


def _label_font(name, italic=False):
    """The file of a label font, or None. Only the names above are ever looked for."""
    if name not in LABEL_FONTS:
        return None
    file = LABEL_FONTS[name] + ("Italic" if italic else "") + ".otf"
    return next((p for p in (os.path.join(d, file) for d in (LABEL_FONTS_DIR, SHIPPED_FONTS_DIR)) if os.path.isfile(p)), None)


@app.route("/api/label-fonts")
def api_label_fonts():
    return jsonify([n for n in LABEL_FONTS if _label_font(n)])


@app.route("/api/label-fonts/<name>")
def api_label_font(name):
    """?italic=1: the font's own italic, when there is one."""
    path = _label_font(name, request.args.get("italic") == "1")
    if not path:
        return err("That font is not on the host PC.", 404)
    return send_file(path, mimetype="font/otf", max_age=86400)


@app.route("/api/proofs/import")
def api_proof_import_info():
    path = PLIB.PROOF_REGISTRY
    return jsonify({"path": path, "found": os.path.isfile(path)})


@app.route("/api/proofs/import", methods=["POST"])
def api_proof_import():
    out = _proof_write(lambda c, now, who: PLIB.import_registry(c, PLIB.PROOF_REGISTRY, who, now))
    return out if isinstance(out, tuple) else jsonify(out)


@app.route("/api/proofs/export")
def api_proof_export():
    out = _proof_write(lambda c, now, who: (PLIB.export_workbook(c, who, now), now))
    if not isinstance(out[0], bytes):
        return out
    data, now = out
    return send_file(io.BytesIO(data), as_attachment=True, download_name=f"Proof Registry {now:%Y-%m-%d}.xlsx",
                     mimetype="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")


# ══════════════════════════════════════════════════════════════════════════════
# Jobs API
# ══════════════════════════════════════════════════════════════════════════════
ROLL_SUMMARY = """(SELECT COUNT(*) FROM job_rolls r WHERE r.job_id=j.id) AS roll_total,
                  (SELECT COUNT(*) FROM job_rolls r WHERE r.job_id=j.id
                     AND r.status IN ('complete','verified')) AS roll_done,
                  (SELECT COUNT(*) FROM job_rolls r WHERE r.job_id=j.id AND r.status='running') AS roll_running,
                  (SELECT COUNT(*) FROM job_rolls r WHERE r.job_id=j.id AND r.status='paused') AS roll_paused,
                  (SELECT COALESCE(SUM(r.quantity),0) FROM job_rolls r WHERE r.job_id=j.id) AS roll_qty,
                  (SELECT COALESCE(SUM(r.quantity),0) FROM job_rolls r WHERE r.job_id=j.id
                     AND r.status IN ('complete','verified')) AS roll_done_qty,
                  (SELECT GROUP_CONCAT(r.roll_number) FROM job_rolls r WHERE r.job_id=j.id AND r.status='running') AS roll_running_nos,
                  (SELECT COALESCE(SUM(r.quantity),0) FROM job_rolls r WHERE r.job_id=j.id AND r.status='running') AS roll_running_qty,
                  (SELECT GROUP_CONCAT(r.roll_number) FROM job_rolls r WHERE r.job_id=j.id AND r.status='paused') AS roll_paused_nos,
                  (SELECT COALESCE(SUM(r.quantity),0) FROM job_rolls r WHERE r.job_id=j.id AND r.status='paused') AS roll_paused_qty"""


JOB_HAS_WORD = ("(j.job_number LIKE ? OR j.customer LIKE ? OR j.title LIKE ? OR j.job_ticket LIKE ?"
                " OR j.po_number LIKE ? OR j.upc LIKE ? OR j.part_number LIKE ? OR j.inlay_type LIKE ?"
                " OR j.customer IN (SELECT value FROM json_each(?)))")


def _word_params(conn, word):
    """For JOB_HAS_WORD. A word in one of a customer's joined names finds the jobs under all of them."""
    return [f"%{word}%"] * 8 + [json.dumps(NAMES.on_jobs(conn, NAMES.holding(word)))]


@app.route("/api/jobs")
def api_jobs():
    view = request.args.get("view", "active")
    q    = request.args.get("q", "").strip()
    sql  = f"SELECT j.*, {ROLL_SUMMARY} FROM jobs j WHERE "
    sql += "j.archived_at IS NULL" if view == "active" else "j.archived_at IS NOT NULL"
    words = q.split()
    sql += (" AND " + JOB_HAS_WORD) * len(words)
    sql += " ORDER BY j.created_at DESC"
    if view != "active":
        sql += " LIMIT 500"
    with DB.connect() as conn:
        params = [p for word in words for p in _word_params(conn, word)]
        rows = READY.attach(conn, HOLDS.attach(conn, [dict(r) for r in conn.execute(sql, params)]))
    return jsonify({"jobs": rows})


ARCHIVE_SORTS = {
    "ticket":   "CAST(j.job_ticket AS INTEGER) {d}, j.job_ticket {d}",
    "customer": "j.customer COLLATE NOCASE {d}",
    "item":     "j.title COLLATE NOCASE {d}",
    "size":     "j.label_size {d}",
    "qty":      "j.quantity {d}",
    "upc":      "j.upc {d}",
    "status":   "j.status {d}",
    "archived": "j.archived_at {d}",
    "created":  "j.created_at {d}",
}


def _archive_query(conn, a):
    """WHERE clause, its parameters and ORDER BY for the Archive filters in request args a."""
    where, params = ["j.archived_at IS NOT NULL"], []
    for word in a.get("q", "").split():
        where.append(JOB_HAS_WORD); params += _word_params(conn, word)
    if a.get("customer"):
        where.append("j.customer IN (SELECT value FROM json_each(?))")
        params.append(json.dumps(NAMES.on_jobs(conn, NAMES.spellings(a["customer"]))))
    if a.get("status"):
        where.append("j.status = ?"); params.append(a["status"])
    if re.fullmatch(r"\d{4}-\d{2}-\d{2}", a.get("from", "")):
        where.append("j.archived_at >= ?"); params.append(a["from"] + " 00:00:00")
    if re.fullmatch(r"\d{4}-\d{2}-\d{2}", a.get("to", "")):
        where.append("j.archived_at <= ?"); params.append(a["to"] + " 23:59:59")
    d = "ASC" if a.get("dir") == "asc" else "DESC"
    order = ARCHIVE_SORTS.get(a.get("sort"), ARCHIVE_SORTS["archived"]).format(d=d) + ", j.id DESC"
    return " AND ".join(where), params, order


def _archive_meta(conn):
    """Customer and status choices for the Archive filters."""
    return {
        "customers": NAMES.once(r[0] for r in conn.execute(
            "SELECT DISTINCT customer FROM jobs WHERE archived_at IS NOT NULL AND customer IS NOT NULL")),
        "statuses": [r[0] for r in conn.execute(
            "SELECT DISTINCT status FROM jobs WHERE archived_at IS NOT NULL ORDER BY status")]}


@app.route("/api/archive")
def api_archive_list():
    """Archived jobs, one page at a time: search, filters, sorting and paging happen here so the
    page stays fast however many jobs pile up. The page's ids are picked first and the roll counts
    worked out for those rows only, so sorting by ticket or customer doesn't count rolls for every
    archived job. The filter choices come only with meta=1 (the page asks once, then on refresh)."""
    a = request.args
    try:
        size = max(10, min(200, int(a.get("size", 50))))
        page = max(1, int(a.get("page", 1)))
    except ValueError:
        return err("Bad page or size")
    with DB.connect() as conn:
        w, params, order = _archive_query(conn, a)
        total = conn.execute(f"SELECT COUNT(*) FROM jobs j WHERE {w}", params).fetchone()[0]
        pages = max(1, -(-total // size)); page = min(page, pages)
        ids = [r[0] for r in conn.execute(
            f"SELECT j.id FROM jobs j WHERE {w} ORDER BY {order} LIMIT ? OFFSET ?",
            params + [size, (page - 1) * size])]
        rows = {}
        if ids:
            rows = {r["id"]: dict(r) for r in conn.execute(
                f"SELECT j.*, {ROLL_SUMMARY} FROM jobs j WHERE j.id IN ({','.join('?' * len(ids))})", ids)}
        out = {"jobs": [rows[i] for i in ids if i in rows], "total": total, "page": page, "pages": pages, "size": size}
        if a.get("meta") == "1":
            out.update(_archive_meta(conn))
    return jsonify(out)


ARCHIVE_EXPORT_MAX = 100_000
ARCHIVE_EXPORT_COLS = [("Ticket", "job_ticket"), ("Job number", "job_number"), ("Customer", "customer"),
                       ("Item", "title"), ("UPC", "upc"), ("Part #", "part_number"), ("PO", "po_number"),
                       ("Label size", "label_size"), ("Inlay", "inlay_type"), ("Quantity", "quantity"),
                       ("Status", "status"), ("Created", "created_at"), ("Completed", "completed_at"),
                       ("Archived", "archived_at")]


def _csv_file(rows, name):
    """rows as a CSV download that Excel opens."""
    import csv
    buf = io.StringIO()
    out = csv.writer(buf)
    for r in rows:
        # A leading = + - @, tab or line break can make Excel read the cell as a formula; quote it as text instead.
        out.writerow(["'" + v if isinstance(v, str) and v.startswith(("=", "+", "-", "@", "\t", "\r", "\n")) else ("" if v is None else v)
                      for v in r])
    return Response("\ufeff" + buf.getvalue(), mimetype="text/csv",
                    headers={"Content-Disposition": f"attachment; filename={name}-{datetime.now():%Y-%m-%d}.csv"})


@app.route("/api/archive/export.csv")
def api_archive_export():
    """Every archived job that matches the Archive filters, as a CSV file for Excel (no paging)."""
    with DB.connect() as conn:
        w, params, order = _archive_query(conn, request.args)
        rows = conn.execute(f"SELECT j.* FROM jobs j WHERE {w} ORDER BY {order} LIMIT ?",
                            params + [ARCHIVE_EXPORT_MAX]).fetchall()
    return _csv_file([[h for h, _ in ARCHIVE_EXPORT_COLS], *([r[k] for _, k in ARCHIVE_EXPORT_COLS] for r in rows)], "JobManager-archive")


BULK_MAX = 500          # most jobs one press can act on


def _job_ids(ids) -> list:
    """The ticked jobs' ids, each once and in the order given. Empty when the list isn't usable."""
    # type() rather than isinstance(): true/false are ints in Python. SQLite can't take ids past 64 bits.
    if not isinstance(ids, list) or not 0 < len(ids) <= BULK_MAX or not all(type(i) is int and 0 < i < 2**63 for i in ids):
        return []
    return list(dict.fromkeys(ids))


def _customer_sheets(conn, spelled):
    """The customer's data sheets, the one New job uses first: columns with what the next label gets."""
    out = []
    for k, c in list(DATA_SHEETS.items()):
        if any(CUSTPAGE.same(c["customer"], s) for s in spelled):
            nxt = SHEETS_SEQ.next_start(k) if k in SEQ_SHEET_KEYS and not c.get("retired") else None
            out.append({"key": k, "label": c["label"].partition(":")[2].strip(), "custom": bool(c.get("custom")), "retired": bool(c.get("retired")),
                        "sequential": c["sequential"], "next_serial": nxt,
                        "columns": sheet_columns(k, nxt, SHEETS_SEQ.SEQ_SHEETS[k]["max"]) if nxt else []})
    unread = [r[0] for r in conn.execute("SELECT customer, sheet_key FROM custom_sheets") if r[1] not in DATA_SHEETS
              and any(CUSTPAGE.same(r[0], s) for s in spelled)]
    return sorted(out, key=lambda s: s["retired"]) + [{"key": None, "label": n, "broken": True, "retired": False, "columns": []} for n in unread]


@app.route("/api/customer")
def api_customer():
    """The Customer page: one customer's jobs, proofs, templates and data sheets. `past` is how many past jobs to list."""
    name = " ".join(request.args.get("name", "").split())
    if not name:
        return err("Which customer?")
    past_limit = max(1, min(1000, request.args.get("past", 10, type=int)))
    with DB.connect() as conn:
        every = CUSTPAGE.names(conn)
        mine = CUSTPAGE.family(name, every)
        chosen = next((NAMES.current(n) for n in mine if NAMES.flat(n) in NAMES.lookup()), None)      # the name people picked for it
        spelled = sorted((n for n in every if n in mine), key=lambda n: (n != chosen, -every[n], n))
        active, past, past_total, last = CUSTPAGE.jobs(conn, spelled, past_limit)
        rows = {r["id"]: dict(r) for r in conn.execute(
            f"SELECT j.*, {ROLL_SUMMARY} FROM jobs j WHERE j.id IN (SELECT value FROM json_each(?))", (json.dumps(active + past),))}
        rows = {r["id"]: r for r in READY.attach(conn, HOLDS.attach(conn, list(rows.values())))}
        used = CUSTPAGE.job_templates(conn, spelled)
        proofs = PLIB.listed(conn, CUSTPAGE.proof_ids(conn, mine), datetime.now())
        for p in proofs:
            p["filed_under"] = None if any(CUSTPAGE.same(p["customer"], s) for s in mine) else p["customer"]
        index = _tpl_index(conn)
        templates = CUSTPAGE.templates(index, mine, used, every)
        sheets = _customer_sheets(conn, mine)
    pics, paths = _pics(), {r["id"]: r["file_path"] for r in index}
    for t in templates:
        t["has_thumb"] = bool(PICS.find(pics[0], t["id"], paths[t["id"]], pics[1]))
    title = chosen or (spelled[0] if spelled else name)
    return jsonify({"name": title, "also": [n for n in spelled if n != title], "open": [rows[i] for i in active],
                    "past": [rows[i] for i in past], "past_total": past_total, "last": last,
                    "proofs": proofs, "templates": templates, "sheets": sheets})


@app.route("/api/archive/restore", methods=["POST"])
def api_archive_restore():
    """Move several archived jobs back to jobs at once (same as Move back to jobs on each)."""
    ids = _job_ids(json_body().get("ids"))
    if not ids:
        return err(f"Pick between 1 and {BULK_MAX} jobs to move back")
    ts, moved = now_str(), []
    with DB.connect() as conn:
        for job_id in ids:
            job = _load_job(conn, job_id)
            if not job or not job["archived_at"]:
                continue
            conn.execute("UPDATE jobs SET archived_at=NULL, updated_at=? WHERE id=?", (ts, job_id))
            conn.execute("UPDATE jobs SET completed_at=? WHERE id=? AND status='Complete'", (ts, job_id))
            log_activity(conn, "archived", job_id, f"{job_label(job)} moved back to jobs")
            moved.append(job_id)
        conn.commit()
    return jsonify({"success": True, "moved": len(moved), "ids": moved})


@app.route("/api/jobs", methods=["POST"])
def api_create_job():
    data = request.get_json(silent=True)
    if not isinstance(data, dict):
        return err("Send the job as a JSON object")
    result, code = create_job(data)
    return jsonify(result), code


@app.route("/api/jobs/batch", methods=["POST"])
def api_batch_create():
    body = request.get_json(silent=True)
    rows = (body.get("jobs") if isinstance(body, dict) else None) or []
    if not isinstance(rows, list) or not rows:
        return err("No rows to create")
    if len(rows) > 100:
        return err("Create at most 100 jobs at a time")
    try:
        default_overage = _overage(get_settings()["default_overage_pct"])
    except ValueError:
        default_overage = 0
    results, made_ids = [], []
    for i, row in enumerate(rows):
        if not isinstance(row, dict):
            results.append({"row": i, "ok": False, "job_number": None, "job_id": None, "rolls": 0, "template": None,
                            "error": "This row isn't a job", "duplicate_of": None, "warnings": []})
            continue
        # As New job does: a blank overage is the one in Settings, and a customer with its own data sheet gets it.
        if row.get("overage_pct") in (None, ""):
            row["overage_pct"] = default_overage
        if not row.get("upc") and not row.get("data_sheet") and row.get("job_type") != "standard":
            row["data_sheet"] = sheet_for_customer(customer_now(str(row.get("customer") or "").strip()))
        picked = None
        if not row.get("template_id") and not row.get("no_template"):
            m = match_templates_fresh(text_of(row, "upc"), text_of(row, "customer"),
                                      text_of(row, "label_size"), text_of(row, "part_number"))
            if m["auto_id"] and m["confidence"] in ("list", "upc", "history"):
                row["template_id"] = m["auto_id"]
                picked = next(c["file_name"] for c in m["candidates"] if c["id"] == m["auto_id"])
        if isinstance(row.get("confirm_same_order"), list):      # already asked about, together with the rows above it
            row["confirm_same_order"] += made_ids
        try:
            res, code = create_job(row)
        except Exception as e:
            res, code = {"error": str(e)}, 500
        made = code == 201
        if made:
            made_ids.append(res["job"]["id"])
        results.append({"row": i, "ok": made, "job_number": res.get("job_number"),
                        "job_id": (res.get("job") or {}).get("id") if made else None,
                        "rolls": res.get("rolls", 0) if made else 0,
                        "template": picked if code == 201 and (res.get("job") or {}).get("template_path") else None,
                        "error": res.get("error"), "duplicate_of": res.get("duplicate_of"),
                        "same_order": res.get("same_order"),
                        "warnings": res.get("warnings", [])})
    ok = sum(r["ok"] for r in results)
    return jsonify({"results": results, "created": ok, "failed": len(results) - ok})


def _load_job(conn, job_id):
    row = conn.execute("SELECT * FROM jobs WHERE id=?", (job_id,)).fetchone()
    return dict(row) if row else None


def _list_files(folder):
    out = []
    if not folder or not os.path.isdir(folder):
        return out
    for sub in ("", "Data", "Print", f"Print/{JTPL.KEPT}", "Proof"):
        d = os.path.join(folder, sub)
        try:
            for e in sorted(os.scandir(d), key=lambda e: e.name.lower()):
                if e.is_file() and not e.name.startswith(("~$", ".")):
                    out.append({"path": f"{sub}/{e.name}" if sub else e.name,
                                "folder": sub or "Job folder", "name": e.name,
                                "size_kb": round(e.stat().st_size / 1024, 1)})
        except OSError:
            pass
        if len(out) > 200:
            break
    return out


@app.route("/api/jobs/<int:job_id>")
def api_job_detail(job_id):
    with DB.connect() as conn:
        job = _load_job(conn, job_id)
        if not job:
            return err("Job not found", 404)
        rolls = STOPS.attach(conn, job_id, ensure_rolls(conn, job))
        lined = LINEUP.for_job(conn, job_id)
        for r in rolls:
            r["lined_up"] = lined.get(r["roll_number"]) if r["status"] == "pending" else None
        notes = _notes(conn, job_id)
        additions = job_additions(conn, job_id)
        job["po_jobs"] = POJOBS.view(conn, job, clean_po, lambda j: job_total_qty(conn, j))
        ranges = job_serial_ranges(conn, job)
        total = job_total_qty(conn, job) if job["quantity"] else None
        job["hold"] = HOLDS.view(conn, job)
        job["resume_to"] = HOLDS.resume_to(conn, job) if job["hold"] else None
        if JPROOF.from_folder(conn, job):
            conn.commit()
        job["proof"] = JPROOF.view(conn, job)
        job["ready"] = _ready_view(conn, job)
        job["old_template"] = JTPL.view(conn, job, JTPL.look_at(conn, _tpl_root(), job))
        proof = PJOBS.for_pane(conn, job, datetime.now())
        files = _list_files(job["folder_path"])
        load = LOADS.view(conn, job, rolls, additions, [f["name"] for f in files if f["folder"] == "Data"])
        problems = TROUBLE.for_job(conn, job_id)
        cals = CAL.view(conn, job["inlay_type"], job["label_size"])
        quality = QUALITY.on_job(conn, job)
        questions = ASK.of_job(conn, job_id)
        closeout = CLOSE.state(job, *_closeout(conn, job))
    RIBBON.with_ribbon(job)
    return jsonify({"job": job, "calibrations": cals, "proof": proof, "quality": quality, "rolls": rolls, "notes": notes, "files": files, "load": load, "problems": problems,
                    "questions": questions, "total_qty": total, "additions": additions, "serial_ranges": ranges,
                    "end_serial": ranges[-1]["end"] if ranges else None, "closeout": closeout,
                    "folder_exists": bool(job["folder_path"] and os.path.isdir(job["folder_path"]))})


@app.route("/api/jobs/<int:job_id>/additions", methods=["POST"])
def api_job_additions(job_id):
    """Add more labels to a job that already exists (see add_data)."""
    data = request.get_json(silent=True)
    if not isinstance(data, dict):
        return err("Send JSON with a quantity.")
    body, code = add_data(job_id, data)
    return jsonify(body), code


@app.route("/api/jobs/<int:job_id>/data-sheet", methods=["POST"])
def api_job_data_sheet(job_id):
    """Give a job without encoded data its customer's data sheet (see add_data_sheet)."""
    body, code = add_data_sheet(job_id, json_body())
    return jsonify(body), code


EDIT_BOXES = [f for f in EDITABLE if f != "status"]      # what the Edit window holds


@app.route("/api/job-open", methods=["POST"])
def api_job_open():
    """A page says which job it shows and hears who else has it open. While its Edit window is open it also sends
    `was`, the values it started from, and hears what someone else saved since."""
    data = json_body()
    page, job_id, doing = client_id(), data.get("job"), data.get("doing")
    if not page:
        return err("This page has no id")
    job_id = job_id if isinstance(job_id, int) and not isinstance(job_id, bool) else None
    others = JOPEN.seen(page, text_of(data, "pc")[:40] or page, text_of(data, "name")[:40], job_id,
                        doing if isinstance(doing, str) else None)
    saved = None
    if job_id and isinstance(data.get("was"), dict):
        with DB.connect() as conn:
            job = _load_job(conn, job_id)
            saved = JOPEN.saved_since(conn, job, data["was"], EDIT_BOXES) if job else None
    return jsonify({"others": others, "saved": saved})


@app.route("/api/jobs/<int:job_id>", methods=["PATCH"])
def api_job_edit(job_id):
    return _edit_job(job_id, json_body())


@app.route("/api/jobs/<int:job_id>/put-back", methods=["POST"])
def api_job_put_back(job_id):
    """Give one detail of a job the value it had before an activity line changed it. It is saved as an edit, with the same checks."""
    body = json_body()
    try:
        activity_id = _int(body.get("activity_id"), "activity_id")
    except ValueError as e:
        return err(str(e))
    with DB.connect() as conn:
        change = CHANGES.find(conn, job_id, activity_id, text_of(body, "field"))
    if not change:
        return err("That change wasn't found", 404)
    if change["field"] not in CHANGES.LABELS:
        return err(f"{change['label']} can't be put back: serials and data files were made for it.")
    return _edit_job(job_id, {change["field"]: change["old"] or "", "operator": text_of(body, "operator")}, (activity_id, change))


def _edit_job(job_id, data, put_back=None):
    """Save changed details of a job. put_back: (activity id, change) when an old value is being put back."""
    if "status" in data and data["status"] not in STATUSES:
        return err("Unknown status")
    hold = None
    if data.get("status") == "On Hold":
        try:
            hold = HOLDS.clean(data.get("hold"))
        except HOLDS.HoldError as e:
            return err(str(e))
    sets, vals, saved = [], [], {}
    for f in EDITABLE:
        if f in data:
            if data[f] is not None and (isinstance(data[f], bool) or not isinstance(data[f], (str, int, float))):
                return err(f"{f.replace('_', ' ').capitalize()} must be text")
            v = text_of(data, f)
            if f in ("title", "customer") and not v:
                return err(f"{f.title()} can't be empty")
            if f == "material":
                try:
                    v = _material(v)
                except Stop as stop:
                    return stop.answer
            if f == "ribbon_color" and v:
                v = _ribbon_name(v)
            saved[f] = v or None
            sets.append(f"{f}=?"); vals.append(saved[f])
    if not sets:
        return err("Nothing to update")
    sets.append("updated_at=?"); vals += [now_str(), job_id]
    data_check = _proof_data_check(job_id) if data.get("status") == "In Progress" else None
    with DB.connect() as conn:
        was = data["was"] if isinstance(data.get("was"), dict) else None
        before = _lock_job(conn, job_id)             # locked, so the old values kept below are the ones replaced
        if before and put_back and not CHANGES.can_put_back(conn, before, *put_back):
            return err(f"{put_back[1]['label']} was changed again after this, so it wasn't put back.", 409)
        if before and was and (since := JOPEN.saved_since(conn, before, was, EDIT_BOXES)):
            return err("Not saved. Someone else saved this job while you had it open.", 409, saved=since)
        if before and saved.get("customer") and NAMES.flat(saved["customer"]) != NAMES.flat(before["customer"]):
            saved["customer"] = vals[sets.index("customer=?")] = customer_now(saved["customer"])      # as New job does
        who = text_of(data, "operator")[:40] or actor()
        if before:
            new_ticket = (saved["job_ticket"] if "job_ticket" in data else before.get("job_ticket")) or ""
            new_status = data.get("status", before["status"])
            changed = ("job_ticket" in data and new_ticket.strip().lower() != (before.get("job_ticket") or "").strip().lower()) \
                      or (before["status"] == "Cancelled" and new_status != "Cancelled")
            if changed and new_status != "Cancelled":
                same = _same_ticket(conn, new_ticket, exclude_id=job_id)
                if same:
                    return err(f"Ticket {new_ticket.strip()} already belongs to {', '.join(j['job_number'] for j in same)}. "
                               "Two jobs can't share a ticket.", 409)
        starting = before and data.get("status") in ("In Progress", "Complete")
        if starting and (stop := _not_ready(conn, before)):
            return stop
        if starting and before["status"] in ("Pending", "On Hold") and (stop := _proof_data_asks(before, data_check)):
            return stop
        if before and data.get("status") == "Complete" and before["status"] != "Complete" and (left := _open_rolls(conn, job_id)):
            finish, names = data.get("finish_rolls"), f"{'rolls' if len(left) > 1 else 'roll'} {_ranges(left)}"
            if finish is True:
                _finish_open_rolls(conn, before, left, who)
            elif finish is False:                                  # the person chose to leave them as they are
                log_activity(conn, "roll", job_id, f"{job_label(before)}: {names} left not complete when the job was completed", who)
            else:
                running = [r[0] for r in conn.execute(
                    "SELECT roll_number FROM job_rolls WHERE job_id=? AND status='running' ORDER BY roll_number", (job_id,))]
                return err(f"{names.capitalize()} {'are' if len(left) > 1 else 'is'} not done yet.", 409, open_rolls=left, running_rolls=running)
        cur = conn.execute(f"UPDATE jobs SET {', '.join(sets)} WHERE id=?", vals)
        if before:
            if starting:
                READY.passed(conn, before, datetime.now())
            if hold and (words := HOLDS.save(conn, before, hold, who, datetime.now())):
                log_activity(conn, "status", job_id, f"{job_label(before)} {words}", who)
            if "status" in data and data["status"] != before["status"]:
                if not hold:
                    log_activity(conn, "status", job_id, f"{job_label(before)} set to {data['status']}"
                                 + HOLDS.end(conn, job_id, who, datetime.now()), who)
                conn.execute("UPDATE jobs SET completed_at=? WHERE id=?",
                             (now_str() if data["status"] == "Complete" else None, job_id))
            changes = CHANGES.between(before, saved)
            changed = [c["field"].replace("_", " ") for c in changes]
            if changed:
                again = READY.reopen(conn, job_id, ["material", "location"]) if {"material", "label size", "inlay type", "part number"} & set(changed) else []
                log_activity(conn, "edited", job_id, f"{job_label(before)}: {'put back' if put_back else 'changed'} {', '.join(changed)}"
                             + (f"; {' and '.join(again)} {'have' if len(again) > 1 else 'has'} to be checked again" if again else ""),
                             who, changes)
        conn.commit()
        job = RIBBON.with_ribbon(_load_job(conn, job_id))
    if not cur.rowcount:
        return err("Job not found", 404)
    return jsonify({"success": True, "job": job})


@app.route("/api/jobs/bulk", methods=["POST"])
def api_jobs_bulk():
    """Change several jobs at once: {ids, action: hold | due | priority, hold: {...}, due_date, operator}.
    All in one save. A job the change doesn't fit is left as it is and comes back in skipped, with why."""
    data = json_body()
    ids, action, due = _job_ids(data.get("ids")), data.get("action"), text_of(data, "due_date")
    if not ids:
        return err(f"Pick between 1 and {BULK_MAX} jobs")
    if action not in ("hold", "due", "priority"):
        return err("Unknown action")
    hold = None
    if action == "hold":
        try:
            hold = HOLDS.clean(data.get("hold"))
        except HOLDS.HoldError as e:
            return err(str(e))
    if action == "due":
        try:
            due = datetime.strptime(due, "%Y-%m-%d").strftime("%Y-%m-%d")
        except ValueError:
            return err("Pick a due date")
    who, changed, skipped = text_of(data, "operator")[:40] or actor(), [], []
    with DB.connect() as conn:
        conn.execute("BEGIN IMMEDIATE")          # nobody else can change these jobs between the check and the save
        for job_id in ids:
            job, now = _load_job(conn, job_id), datetime.now()
            why = ("gone" if not job or job["archived_at"] else "finished" if job["status"] in ("Complete", "Cancelled")
                   else "same" if (action == "hold" and job["status"] == "On Hold") or (action == "due" and job["due_date"] == due)
                   or (action == "priority" and job["priority_rank"] is not None) else None)
            if why:
                skipped.append({"id": job_id, "why": why}); continue
            if action == "hold":
                conn.execute("UPDATE jobs SET status='On Hold' WHERE id=?", (job_id,))
                log_activity(conn, "status", job_id, f"{job_label(job)} {HOLDS.save(conn, job, hold, who, now)}", who)
            elif action == "due":
                conn.execute("UPDATE jobs SET due_date=? WHERE id=?", (due, job_id))
                log_activity(conn, "edited", job_id, f"{job_label(job)}: changed due date", who)
            else:
                _add_priority(conn, job)
            if action != "priority":
                conn.execute("UPDATE jobs SET updated_at=? WHERE id=?", (now_str(), job_id))
            changed.append(job_id)
        if changed and action == "priority":
            _bump_priority(conn)
        conn.commit()
    return jsonify({"success": True, "changed": changed, "skipped": skipped})


@app.route("/api/jobs/<int:job_id>/archive", methods=["POST"])
def api_archive(job_id):
    undo = json_body().get("undo")
    ts = now_str()
    with DB.connect() as conn:
        job = _load_job(conn, job_id)
        cur = conn.execute("UPDATE jobs SET archived_at=?, updated_at=? WHERE id=?",
                           (None if undo else ts, ts, job_id))
        if undo:
            conn.execute("UPDATE jobs SET completed_at=? WHERE id=? AND status='Complete'", (ts, job_id))
        if not undo and job and job["priority_rank"] is not None:
            conn.execute("UPDATE jobs SET priority_rank=NULL WHERE id=?", (job_id,))
            _renumber_priority(conn); _bump_priority(conn)
        if job:
            log_activity(conn, "archived", job_id,
                         f"{job_label(job)} {'moved back to jobs' if undo else 'archived'}")
        conn.commit()
    return jsonify({"success": True}) if cur.rowcount else err("Job not found", 404)


@app.route("/api/jobs/<int:job_id>", methods=["DELETE"])
def api_job_delete(job_id):
    """Removes the record only. Folder and serial registry are never touched,
    so the serial range stays used and can't be handed out again."""
    with DB.connect() as conn:
        job = _load_job(conn, job_id)
        if not job:
            return err("Job not found", 404)
        tables = {r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        if "shelf_transactions" in tables:
            conn.execute("UPDATE shelf_transactions SET job_id=NULL WHERE job_id=?", (job_id,))
        for t in ("rewind_scans", "btw_job_assignments", "job_rolls"):
            if t in tables:
                conn.execute(f"DELETE FROM {t} WHERE job_id=?", (job_id,))
        LOADS.forget_job(conn, job_id)
        conn.execute("DELETE FROM jobs WHERE id=?", (job_id,))
        if job["priority_rank"] is not None:            # the jobs below it move up
            _renumber_priority(conn); _bump_priority(conn)
        log_activity(conn, "deleted", None, f"Deleted the record for {job['job_number']} ({job_label(job)})")
        conn.commit()
    return jsonify({"success": True, "job_number": job["job_number"]})


@app.route("/api/jobs/<int:job_id>/rolls/<int:roll_number>", methods=["POST"])
def api_roll_update(job_id, roll_number):
    data = json_body()
    try:
        stop = STOPS.clean(data) if data.get("status") == "paused" else None
    except STOPS.StopError as e:
        return err(str(e))
    return _set_rolls(job_id, [roll_number], data.get("status", "complete"),
                      text_of(data, "operator")[:40] or actor(),
                      text_of(data, "note")[:2000], data.get("hold_ok") is True, ask_file=True, loaded=data.get("loaded"), stop=stop, start=data)


@app.route("/api/jobs/<int:job_id>/rolls/<int:roll_number>/problem", methods=["POST"])
def api_roll_problem(job_id, roll_number):
    """Something is wrong at the printer (printer_problems.py). do: 'check' keeps the step just tried, 'lead' also stops the
    roll and leaves it waiting for the Encoding Lead, 'fixed' ends the problem."""
    data = json_body()
    who, do = text_of(data, "operator")[:40] or actor(), data.get("do")
    if do not in ("check", "lead", "fixed"):
        return err("Unknown step")
    try:
        with DB.connect() as conn:
            job = _load_job(conn, job_id)
            if not job:
                return err("Job not found", 404)
            if (blocked := _roll_edit_blocked(job)):
                return blocked
            ensure_rolls(conn, job)
            damaged = STOPS.clean({"damaged": data.get("damaged")})["damaged"]
            job = _lock_job(conn, job_id)
            roll = conn.execute("SELECT * FROM job_rolls WHERE job_id=? AND roll_number=?", (job_id, roll_number)).fetchone()
            if not job or not roll:
                return err("Roll not found", 404)
            if damaged and roll["quantity"] and damaged > roll["quantity"]:
                return err(f"Roll {roll_number} only has {roll['quantity']:,} labels. Check the number set aside.")
            ts, problem = now_str(), TROUBLE.unfinished(conn, job_id, roll_number)
            if do == "fixed" and problem:
                words = TROUBLE.end(conn, problem, data, damaged, who, ts)
            elif do == "fixed":
                return err(TROUBLE.MOVED_ON, 409)
            else:
                if roll["status"] not in ("running", "paused"):
                    return err(f"Roll {roll_number} isn't in progress.", 409)
                problem = TROUBLE.note(conn, job_id, roll, data, who, ts)
                words = ""
                if do == "lead":
                    TROUBLE.to_lead(conn, problem, damaged, who, ts)
                    words = TROUBLE.lead_words(problem)
                    if roll["status"] == "running":
                        STOPS.add(conn, job_id, roll, {"reason": TROUBLE.stop_reason(problem["fault"]), "damaged": damaged}, who, ts)
                        conn.execute("UPDATE job_rolls SET status='paused', paused_at=?, paused_by=? WHERE job_id=? AND roll_number=?",
                                     (ts, who, job_id, roll_number))
            if words:                                               # a step tried is only kept on the problem
                conn.execute("UPDATE jobs SET updated_at=? WHERE id=?", (ts, job_id))
                log_activity(conn, "problem", job_id, f"{job_label(job)}: {words}", who)
            problems = TROUBLE.for_job(conn, job_id)
            conn.commit()
    except TROUBLE.ProblemError as e:
        return err(str(e), e.status)
    except STOPS.StopError as e:
        return err(str(e))
    return jsonify({"success": True, "problems": problems})


@app.route("/api/jobs/<int:job_id>/rolls/<int:roll_number>/loaded", methods=["POST"])
def api_roll_loaded(job_id, roll_number):
    """Someone says a data file is loaded for a running roll: the one it needs now, or the next one it runs into."""
    data = json_body()
    who = text_of(data, "operator")[:40] or actor()
    with DB.connect() as conn:
        job = _load_job(conn, job_id)
        if not job:
            return err("Job not found", 404)
        if (blocked := _roll_edit_blocked(job)):
            return blocked
        rolls = ensure_rolls(conn, job)
        job = _lock_job(conn, job_id)
        row = conn.execute("SELECT status, printer FROM job_rolls WHERE job_id=? AND roll_number=?", (job_id, roll_number)).fetchone()
        if not job or not row:
            return err("Roll not found", 404)
        if row["status"] not in ("running", "paused"):
            return err(f"Roll {roll_number} isn't in progress.", 409)
        files, parts = LOADS.plan(job, rolls, job_additions(conn, job_id))
        mine = [p["file"] for p in parts.get(roll_number, [])]
        now = mine.index(LOADS.current(conn, job_id, roll_number, parts)) if mine else 0
        if data.get("file") not in mine[now:now + 2]:
            return err(f"Roll {roll_number} doesn't need that database now. Reload the job.", 409)
        ts = now_str()
        LOADS.record(conn, ts, row["printer"], job_id, roll_number, data["file"], who)
        conn.execute("UPDATE jobs SET updated_at=? WHERE id=?", (ts, job_id))
        log_activity(conn, "roll", job_id, f"{job_label(job)}: {files[data['file']]['label']} loaded"
                     + (f" on {row['printer']}" if row["printer"] else "") + f" for roll {roll_number}", who)
        conn.commit()
    return jsonify({"success": True})


@app.route("/api/jobs/<int:job_id>/rolls/<int:roll_number>/printer", methods=["POST"])
def api_roll_printer(job_id, roll_number):
    """Put a roll on a printer (or take it off). Assigning a roll that hasn't started also starts it,
    so an encoder only has to say which printer they are loading it on."""
    data = json_body()
    printer = " ".join(str(data.get("printer") or "").split())[:30]
    who = text_of(data, "operator")[:40] or actor()
    data_check = _proof_data_check(job_id) if printer else None
    with DB.connect() as conn:
        job = _load_job(conn, job_id)
        if not job:
            return err("Job not found", 404)
        if (blocked := _roll_edit_blocked(job)):
            return blocked
        rolls = ensure_rolls(conn, job)
        checked = _roll_checks(conn, job, roll_number, data) if printer else None      # before the lock: it can read a data file
        waiting = printer and any(r["roll_number"] == roll_number and r["status"] == "pending" for r in rolls)
        changed, unread = _file_check(conn, job, rolls, [roll_number] if waiting else [])      # before the lock: it reads the file
        job = _lock_job(conn, job_id)
        if not job:
            return err("Job not found", 404)
        row = conn.execute("SELECT status, printer FROM job_rolls WHERE job_id=? AND roll_number=?",
                           (job_id, roll_number)).fetchone()
        if not row:
            return err("Roll not found", 404)
        if row["status"] in ("complete", "verified"):
            return err("This roll is done. Reopen it before changing its printer.", 400)
        starting = bool(printer) and row["status"] == "pending"
        rolls, adds = ensure_rolls(conn, job), job_additions(conn, job_id)
        need = LOADS.need_start(conn, job, rolls, adds, roll_number, printer)
        if starting and (asks := _not_ready(conn, job) or _proof_data_asks(job, data_check) or _hold_asks(conn, job, data) or _asks_changed_file(changed) or _asks_checks(checked, need, data.get("loaded"))):
            return asks
        if need and data.get("loaded") != need["file"]:
            return _asks_file(need)
        if starting and (refused := _end_problem(conn, job, roll_number, "running", data, who)):
            return refused
        ts = now_str()
        if printer:
            LOADS.record(conn, ts, printer, job_id, roll_number,
                         LOADS.current(conn, job_id, roll_number, LOADS.plan(job, rolls, adds)[1]), who)
            if row["status"] == "pending":
                READY.passed(conn, job, datetime.now())
                conn.execute("""UPDATE job_rolls SET printer=?, status='running', started_at=?, started_by=?
                            WHERE job_id=? AND roll_number=?""", (printer, ts, who, job_id, roll_number))
                if job["status"] == "Pending":
                    conn.execute("UPDATE jobs SET status='In Progress' WHERE id=?", (job_id,))
            else:
                conn.execute("UPDATE job_rolls SET printer=? WHERE job_id=? AND roll_number=?",
                             (printer, job_id, roll_number))
            msg = f"{job_label(job)}: roll {roll_number} on {printer}" + (f", {need['label']} loaded" if need else "") + (
                ", started while on hold" if starting and job["status"] == "On Hold" else "") + (checked["words"] if starting else "")
        else:
            conn.execute("UPDATE job_rolls SET printer=NULL WHERE job_id=? AND roll_number=?", (job_id, roll_number))
            msg = f"{job_label(job)}: roll {roll_number} taken off {row['printer'] or 'its printer'}"
        conn.execute("UPDATE jobs SET updated_at=? WHERE id=?", (ts, job_id))
        if starting:
            _reopen_if_rolls_unfinished(conn, job, who, "started")
        log_activity(conn, "roll_start", job_id, msg + _roll_progress(conn, job_id), who)
        _log_unread(conn, job, unread, who)
        conn.commit()
    return jsonify({"success": True, "printer": printer or None})


@app.route("/api/roll-stops")
def api_roll_stops():
    """Why rolls stopped in one month (YYYY-MM, this month if left out), for Tools."""
    today = now_str()[:10]
    month = request.args.get("month") or today[:7]
    if not re.fullmatch(r"[0-9]{4}-(0[1-9]|1[0-2])", month):
        return err("Pick a month")
    with DB.connect() as conn:
        return jsonify(STOPS.month_view(conn, month, today))


@app.route("/api/overage")
def api_overage():
    """What finished jobs of this material and label size lost, and an overage to suggest in New job. null: too few to say."""
    material = RIBBON.material_name(request.args.get("material"))
    with DB.connect() as conn:
        return jsonify({"suggestion": OVERAGE.suggest(conn, material, request.args.get("label_size"))})


@app.route("/api/printers")
def api_printers():
    """The configured printers and what each one is running right now (for the printer board)."""
    names = [n for n in get_settings()["printers"].split("\n") if n.strip()]
    with DB.connect() as conn:
        busy = [dict(r) for r in conn.execute("""
        SELECT r.printer, r.job_id, r.roll_number, r.quantity, r.status, r.started_by, r.started_at,
               j.customer, j.job_ticket, j.job_number, j.qty_db, j.upc,
               (SELECT COALESCE(SUM(x.quantity), 0) FROM job_rolls x
                 WHERE x.job_id = r.job_id AND x.roll_number < r.roll_number) AS rec_before,
               (SELECT COALESCE(SUM(x.quantity), 0) FROM job_rolls x WHERE x.job_id = r.job_id) AS job_total
        FROM job_rolls r JOIN jobs j ON j.id = r.job_id
        WHERE r.printer IS NOT NULL AND r.printer != '' AND r.status IN ('running', 'paused')
          AND j.archived_at IS NULL
        ORDER BY r.started_at""")]
        next_up = LINEUP.next_up(conn)
    known = {n.lower() for n in names}
    extra = sorted({b["printer"] for b in busy if b["printer"].lower() not in known})
    return jsonify({"printers": names + extra, "busy": busy, "next": next_up})


@app.route("/api/lineup")
def api_lineup():
    """The Printer line-up screen (jobmanager/lineup.py): what each printer is running and what comes next."""
    s = get_settings()
    names = [n for n in s["printers"].split("\n") if n.strip()]
    with DB.connect() as conn:
        out = LINEUP.board(conn, names)
        care = CARE.view(conn, names, s["clean_every"], now_str()[:10])
        for p in out["printers"]:
            p["care"] = care.get(p["name"].lower())
        for j in READY.attach(conn, HOLDS.attach(conn, list(out["jobs"].values()))):
            RIBBON.with_ribbon(j)
    return jsonify(out)


@app.route("/api/lineup", methods=["POST"])
def api_lineup_move():
    """{rolls: [{job_id, roll_number}], printer, before: {job_id, roll_number} or null}. printer "" takes them out."""
    data = json_body()
    names = [n for n in get_settings()["printers"].split("\n") if n.strip()]
    printer = " ".join(text_of(data, "printer").split())[:30]
    with DB.connect() as conn:
        LINEUP.init_schema(conn)
        conn.commit()
        conn.execute("BEGIN IMMEDIATE")                 # two people moving rolls at once must not lose a move
        try:
            moved = LINEUP.move(conn, data.get("rolls"), printer, data.get("before"), names)
        except LINEUP.LineupError as e:
            conn.rollback()
            return err(e.args[0], e.status)
        for job_id, nums in moved.items():              # a new place in the same line is not worth a line in the activity log
            log_activity(conn, "lineup", job_id, f"{job_label(_load_job(conn, job_id))}: roll{'s' if len(nums) > 1 else ''} "
                         f"{_ranges(nums)} {f'lined up for {printer}' if printer else 'taken out of the line-up'}")
        first = data["rolls"][0]["job_id"]              # so the other PCs notice, also when only the order changed
        conn.execute("UPDATE jobs SET updated_at=? WHERE id=?", (now_str(), first))
        conn.commit()
    return jsonify({"success": True})


# ── Who is on what (crew.py) ──────────────────────────────────────────────────
def _printer_names():
    return [n for n in get_settings()["printers"].split("\n") if n.strip()]


@app.route("/api/crew")
def api_crew():
    """Who works where on one shift. Without a day it is the shift that is on now, or today's while the hours aren't known."""
    names, now = _printer_names(), datetime.now()
    day, shift = request.args.get("day"), request.args.get("shift")
    try:
        with DB.connect() as conn:
            if not day:
                day, shift = CREW.current(conn, now) or (now.date().isoformat(), shift or "day")
            return jsonify(CREW.board(conn, *CREW.pick(day, shift, now), names, now))
    except CREW.CrewError as e:
        return err(str(e), e.status)


def _crew_write(change):
    """Run change(conn, data, printers, now), which returns the words for the activity list or None, and send the new board."""
    data, names, now = json_body(), _printer_names(), datetime.now()
    try:
        with DB.connect() as conn:
            LINEUP.init_schema(conn)
            conn.commit()
            conn.execute("BEGIN IMMEDIATE")
            words = change(conn, data, names, now)
            if words:
                log_activity(conn, "crew", None, words)
            conn.commit()
            return jsonify({"success": True, **CREW.board(conn, data["day"], data["shift"], names, now)})
    except CREW.CrewError as e:
        return err(str(e), e.status)


@app.route("/api/crew", methods=["POST"])
def api_crew_move():
    """{day, shift, person_id, to: {place, printer} or null, from: {place, printer} or null}"""
    return _crew_write(lambda conn, d, names, now: CREW.move(
        conn, d.get("day"), d.get("shift"), d.get("person_id"), d.get("to"), d.get("from"), names, actor(), now))


@app.route("/api/crew/copy", methods=["POST"])
def api_crew_copy():
    """{day, shift}: the same people and places as the last time this shift was planned."""
    return _crew_write(lambda conn, d, names, now: CREW.copy_last(conn, d.get("day"), d.get("shift"), names, actor(), now))


def _care_write(fn):
    """Run fn(conn), which returns (message for the activity log, who), with the write lock held."""
    with DB.connect() as conn:
        conn.execute("BEGIN IMMEDIATE")
        try:
            message, who = fn(conn)
        except CARE.CareError as e:
            conn.rollback()
            return err(e.args[0], e.status)
        log_activity(conn, "cleaned", None, message, who)       # also makes the other PCs refresh
        conn.commit()
    return jsonify({"success": True})


@app.route("/api/printers/cleaned", methods=["POST"])
def api_printer_cleaned():
    """{printer, operator, last: the id of the cleaning on screen, or null}"""
    data = json_body()
    names = [n for n in get_settings()["printers"].split("\n") if n.strip()]
    who = text_of(data, "operator")[:40] or actor()
    return _care_write(lambda conn: (
        f"{CARE.clean(conn, ' '.join(text_of(data, 'printer').split()), data.get('last'), who, now_str(), names)} cleaned", who))


@app.route("/api/printers/cleaned/<int:cleaning_id>/undo", methods=["POST"])
def api_printer_cleaned_undo(cleaning_id):
    return _care_write(lambda conn: (f"{CARE.undo(conn, cleaning_id, now_str()[:10])}: cleaning undone", actor()))


@app.route("/api/calibrations", methods=["GET"])
def api_calibrations():
    """The RFID calibrations that worked for an inlay: ?inlay=...&size=... (calibrations.py). null without an inlay."""
    with DB.connect() as conn:
        return jsonify({"calibrations": CAL.view(conn, request.args.get("inlay"), request.args.get("size"))})


@app.route("/api/calibrations", methods=["POST"])
def api_calibration_save():
    """Record an RFID calibration of a job's inlay on a printer."""
    data = json_body()
    who = text_of(data, "operator")[:40] or actor()
    with DB.connect() as conn:
        job = _load_job(conn, data["job_id"]) if type(data.get("job_id")) is int else None
        if not job:
            return err("Job not found", 404)
        try:
            row = CAL.record(conn, job, data, who, now_str(), [n for n in get_settings()["printers"].split("\n") if n.strip()])
        except CAL.CalError as e:
            return err(str(e), e.status)
        how = CAL.words(row)
        log_activity(conn, "calibration", job["id"], f"{job_label(job)}: RFID calibration {'passed' if row['result'] == 'pass' else 'did not pass'} "
                     f"on {row['printer']} for {row['inlay']}" + (f" — {how}" if how else ""), who)
        conn.commit()
    return jsonify({"success": True, "id": row["id"]})


@app.route("/api/calibrations/<int:cal_id>/remove", methods=["POST"])
def api_calibration_remove(cal_id):
    """Take back a calibration recorded by mistake."""
    who = text_of(json_body(), "operator")[:40] or actor()
    if not who:
        return err("Enter your name.")
    with DB.connect() as conn:
        try:
            row = CAL.remove(conn, cal_id)
        except CAL.CalError as e:
            return err(str(e), e.status)
        log_activity(conn, "calibration", None, f"RFID calibration removed: {row['inlay']} on {row['printer']}, recorded {row['made_at'][:10]} by {row['made_by']}", who)
        conn.commit()
    return jsonify({"success": True})


@app.route("/api/floor/config")
def api_floor_config():
    """The names and printers Roll tracking offers."""
    s = get_settings()
    return jsonify({"encoders": [n for n in s["encoders"].split("\n") if n.strip()],
                    "printers": [n for n in s["printers"].split("\n") if n.strip()]})


@app.route("/api/jobs/<int:job_id>/rolls/bulk", methods=["POST"])
def api_rolls_bulk(job_id):
    """Set any selection of rolls to pending / running / complete in one go."""
    data = json_body()
    nums = data.get("roll_numbers") or []
    try:
        nums = sorted({int(n) for n in nums})
    except (TypeError, ValueError):
        return err("Bad roll numbers")
    if not nums:
        return err("Select at least one roll")
    return _set_rolls(job_id, nums, data.get("status", "complete"),
                      text_of(data, "operator")[:40] or actor(), hold_ok=data.get("hold_ok") is True)


def _ranges(nums):
    """[1,2,3,5,7,8] -> '1–3, 5, 7–8'"""
    out, start, prev = [], None, None
    for n in nums + [None]:
        if start is None:
            start = prev = n
        elif n is not None and n == prev + 1:
            prev = n
        else:
            out.append(f"{start}–{prev}" if prev != start else str(start))
            start = prev = n
    return ", ".join(out)


def _roll_edit_blocked(job):
    """Roll changes make no sense on a cancelled or archived job. Returns an error response, or None."""
    if job.get("archived_at"):
        return err("This job is archived. Move it back to jobs before changing its rolls.", 409)
    if job["status"] == "Cancelled":
        return err("This job is cancelled. Reopen it before changing its rolls.", 409)
    return None


def _ready_view(conn, job):
    """The Ready to run checklist with the job's own label count and serials, or None."""
    if not job.get("ready_state"):
        return None
    serials = ", ".join(f"{r['start']:,} to {r['end']:,}" for r in job_serial_ranges(conn, job))
    return READY.view(conn, job, job_total_qty(conn, job) if job["quantity"] else None, serials and f"Serials {serials}")


def _not_ready(conn, job):
    """A new job can't start while its checklist has open lines. Returns that answer, or None to go on.
    Call after _lock_job, and READY.passed() once the job really starts."""
    if job.get("ready_state") != "open":
        return None
    ready = _ready_view(conn, job)
    left = READY.open_titles(ready)
    return err(f"{job['job_ticket'] or job['job_number']} can't start yet. Still open: {', '.join(left)}.", 409, ready=ready) if left else None


def _hold_asks(conn, job, data):
    """Starting a roll on a held job shows why it is held and asks first. Returns that answer, or None to go on."""
    if job["status"] != "On Hold" or data.get("hold_ok") is True:
        return None
    hold = HOLDS.view(conn, job)
    return err(f"{job['job_ticket'] or job['job_number']} is on hold: {HOLDS.summary(hold)}.", 409, hold=hold)


def _asks_file(need):
    """The answer that asks whether a data file is loaded (printer_loads.py). Sent again with loaded=<file>, it goes on."""
    return err(LOADS.need_words(need), 409, load=need)


def _asks_checks(checked, need, loaded):
    """The answer that asks for the checks before a roll starts, or None to go on. need: the data file to confirm with them."""
    if not checked["ask"]:
        return None
    steps = RSTART.with_file(checked["steps"], need)
    left = [s["title"].lower() for s in steps if s["key"] in checked["left"] or (s["key"] == "file" and s["value"] != loaded)]
    return err(checked["bad"] or f"Check the {' and '.join(left)} before starting. Refresh the page if you don't see the checks.",
               409, start_checks={"steps": steps, "skip_reasons": RSTART.SKIP_REASONS})


def _proof_data(conn, job):
    """How the job's data file compares with its approved proof (proof_data.py), or None. Reads the whole file the first time,
    so never call it while the database is locked. The serial records are only looked at."""
    def used(serial):
        if job.get("upc"):
            taken = SS.used_ranges(job["upc"], conn, include_registry=False)
        else:
            taken = conn.execute('SELECT job_number, start, "end" FROM sheet_serials WHERE sheet=?', (job.get("data_sheet"),)).fetchall()
        return any(r["job_number"] != job["job_number"] and r["start"] <= serial <= r["end"] for r in taken)
    return PDATA.view(conn, job, _sheet_epc_header(job), used)


def _proof_data_check(job_id):
    """_proof_data for a job that is about to start: call before the database is locked, then give it to _proof_data_asks."""
    with DB.connect() as conn:
        job = _load_job(conn, job_id)
        return _proof_data(conn, job) if job else None


def _proof_data_asks(job, seen):
    """Starting a job whose data file differs from its proof shows the difference first. Returns that answer, or None to go on."""
    if not seen or not seen["asks"]:
        return None
    return err(f"{job['job_ticket'] or job['job_number']} can't start yet. {seen['title']}.", 409, proof_data=seen)


@app.route("/api/jobs/<int:job_id>/proof-data")
def api_job_proof_data(job_id):
    """The job's data file and its approved proof, side by side. Only reads."""
    with DB.connect() as conn:
        job = _load_job(conn, job_id)
        if not job:
            return err("Job not found", 404)
        return jsonify({"check": _proof_data(conn, job)})


@app.route("/api/jobs/<int:job_id>/proof-data", methods=["POST"])
def api_job_proof_data_accept(job_id):
    """Someone looked at the difference and says the data is right for this job. key: the difference they saw."""
    data = json_body()
    who = text_of(data, "operator")[:40]
    if not who:
        return err("Enter your name first")
    seen = _proof_data_check(job_id)
    with DB.connect() as conn:
        job = _lock_job(conn, job_id)
        if not job:
            return err("Job not found", 404)
        if not seen or not seen["key"] or seen["key"] != data.get("key"):
            return err("The data file or the proof has changed. Look at the difference again.", 409, proof_data=seen)
        if seen["asks"]:
            words = PDATA.accept(conn, job, seen, who, datetime.now())
            conn.execute("UPDATE jobs SET updated_at=? WHERE id=?", (now_str(), job_id))
            log_activity(conn, "proof", job_id, f"{job_label(job)}: {words}", who)
        conn.commit()
    return jsonify({"success": True})


def _reopen_if_rolls_unfinished(conn, job, who, why="reopened"):
    """A Complete job with a roll that is no longer done goes back to In Progress, so it shows up on the
    floor lists again and auto-archive leaves it alone. (Setting Complete stays the user's job.)"""
    if job["status"] != "Complete":
        return False
    open_rolls = conn.execute("SELECT COUNT(*) FROM job_rolls WHERE job_id=? AND status NOT IN ('complete','verified')",
                              (job["id"],)).fetchone()[0]
    if not open_rolls:
        return False
    conn.execute("UPDATE jobs SET status='In Progress', completed_at=NULL WHERE id=?", (job["id"],))
    log_activity(conn, "status", job["id"], f"{job_label(job)} set to In Progress (a roll was {why})", who)
    return True


def _file_check(conn, job, rolls, nums):
    """(what changed in a data file these rolls print from, or None; the files that couldn't be read).
    A share that can't be reached doesn't stop the floor: the roll starts, and _log_unread writes down that it wasn't checked."""
    files = DFILES.for_rolls(DFILES.noted(conn, job["id"]), rolls, job_additions(conn, job["id"]), nums) if nums else []
    try:
        return DFILES.check(conn, job, files, datetime.now()), []
    except (OSError, ValueError):
        return None, [f["name"] for f in files]


def _asks_changed_file(found):
    """The answer for a roll whose data file is not as it was made, or None to go on."""
    return err(f"{found['name']} is not as it was. {found['text']} Don't print from it yet.", 409, data_file=found) if found else None


def _log_unread(conn, job, names, who):
    if names:
        log_activity(conn, "data_file", job["id"], f"{job_label(job)}: started without checking {', '.join(names)}. "
                     "The job folder couldn't be read.", who)


def _end_problem(conn, job, n, status, data, who):
    """A printer problem still open on this roll has to be ended before it goes on (printer_problems.py). data["problem"]
    says how. Returns the answer that asks for it, or None to go on. Call last: it writes."""
    problem = TROUBLE.unfinished(conn, job["id"], n)
    row = conn.execute("SELECT status FROM job_rolls WHERE job_id=? AND roll_number=?", (job["id"], n)).fetchone()
    if not row or row["status"] == status or not TROUBLE.blocks(problem, status):
        return None
    said = data.get("problem")
    try:
        if not isinstance(said, dict):
            raise TROUBLE.ProblemError(TROUBLE.asks(problem), 409)
        words = TROUBLE.end(conn, problem, said, STOPS.clean({"damaged": said.get("damaged")})["damaged"], who, now_str())
    except (TROUBLE.ProblemError, STOPS.StopError) as e:
        return err(str(e), 409, problem=problem)
    log_activity(conn, "problem", job["id"], f"{job_label(job)}: {words}", who)
    return None


def _open_rolls(conn, job_id):
    """Numbers of the job's rolls that are not done, in order."""
    return [r["roll_number"] for r in conn.execute(
        "SELECT roll_number FROM job_rolls WHERE job_id=? AND status NOT IN ('complete','verified') ORDER BY roll_number", (job_id,))]


def _finish_open_rolls(conn, job, nums, who):
    """Mark the rolls still open done along with their job, after the person said yes. The caller commits."""
    ts = now_str()
    conn.execute("""UPDATE job_rolls SET status='complete', completed_at=?, completed_by=?, paused_at=NULL, paused_by=NULL
                    WHERE job_id=? AND status NOT IN ('complete','verified')""", (ts, who, job["id"]))
    STOPS.end(conn, job["id"], nums, who, ts)
    log_activity(conn, "roll", job["id"], f"{job_label(job)}: roll{'s' if len(nums) > 1 else ''} {_ranges(nums)} "
                 "marked done when the job was completed", who)


def _lock_job(conn, job_id):
    """Take SQLite's write lock now (BEGIN IMMEDIATE) and re-read the job under it, so a
    read-check-write on rolls can't interleave with another request. Commits anything
    pending first (ensure_rolls commits). Released by the caller's conn.commit()."""
    conn.commit()
    conn.execute("BEGIN IMMEDIATE")
    return _load_job(conn, job_id)


def _set_rolls(job_id, nums, status, who, note="", hold_ok=False, ask_file=False, loaded=None, stop=None, start=None):
    """Roll states: pending (not started) → running (in progress) ⇄ paused → complete.
    Any state can be reset to pending. An optional note (e.g. why it was paused) is
    saved on the roll.
    ask_file: ask for the data file when this one roll resumes, or completes in another file than it started in.
    stop: why it was paused and how many labels were damaged (roll_stops.py).
    start: the request that starts one roll, with its checks (roll_start.py); changing several rolls at once is a
    catch-up, so it asks for none."""
    if status not in ("pending", "running", "paused", "complete"):
        return err("Unknown roll status")
    data_check = _proof_data_check(job_id) if status == "running" else None
    with DB.connect() as conn:
        job = _load_job(conn, job_id)
        if not job:
            return err("Job not found", 404)
        if (blocked := _roll_edit_blocked(job)):
            return blocked
        rolls = ensure_rolls(conn, job)
        starts = [r["roll_number"] for r in rolls if r["roll_number"] in nums and r["status"] != "running"] if status == "running" else []
        file_changed, unread = _file_check(conn, job, rolls, starts)      # before the lock: it reads the file
        checked = _roll_checks(conn, job, nums[0], start) if status == "running" and start is not None else None
        job = _lock_job(conn, job_id)
        if not job:
            return err("Job not found", 404)
        if status != "pending" and (refused := _not_ready(conn, job)):
            return refused
        if status == "running" and conn.execute(
                f"SELECT 1 FROM job_rolls WHERE job_id=? AND status<>'running' AND roll_number IN ({','.join('?' * len(nums))})",
                (job_id, *nums)).fetchone() and (asks := _proof_data_asks(job, data_check) or _hold_asks(conn, job, {"hold_ok": hold_ok}) or _asks_changed_file(file_changed)):
            return asks
        if checked:
            row = conn.execute("SELECT status FROM job_rolls WHERE job_id=? AND roll_number=?", (job_id, nums[0])).fetchone()
            if not row or row["status"] != "pending":
                checked = None                                  # resuming or reopening: only a start is checked
        ts, changed, words = now_str(), [], []
        need = None
        if ask_file and status in ("running", "complete"):
            r = conn.execute("SELECT status, printer FROM job_rolls WHERE job_id=? AND roll_number=?", (job_id, nums[0])).fetchone()
            args = (conn, job, ensure_rolls(conn, job), job_additions(conn, job_id), nums[0], r["printer"] if r else None)
            if r and status == "running" and r["status"] != "running":
                need = LOADS.need_start(*args)
            elif r and status == "complete" and r["status"] in ("running", "paused"):
                need = LOADS.need_complete(*args)
        if checked and (asks := _asks_checks(checked, need, loaded)):
            return asks
        if need:
            if loaded != need["file"]:
                return _asks_file(need)
        if start is not None and (refused := _end_problem(conn, job, nums[0], status, start, who)):
            return refused
        if need:
            LOADS.record(conn, ts, need["printer"], job_id, nums[0], need["file"], who)
        for n in nums:
            row = conn.execute("SELECT status, roll_number, quantity, printer FROM job_rolls WHERE job_id=? AND roll_number=?", (job_id, n)).fetchone()
            if not row or row["status"] == status:
                continue
            before = row["status"]
            if status == "complete":
                conn.execute("""UPDATE job_rolls SET status='complete', completed_at=?, completed_by=?,
                started_at=COALESCE(started_at, ?), started_by=COALESCE(started_by, ?), paused_at=NULL, paused_by=NULL
                WHERE job_id=? AND roll_number=?""", (ts, who, ts, who, job_id, n))
                words.append("done")
            elif status == "running":
                # Start, resume after a pause, or reopen a finished roll.
                conn.execute("""UPDATE job_rolls SET status='running',
                started_at=CASE WHEN status='paused' THEN started_at ELSE ? END,
                started_by=CASE WHEN status='paused' THEN started_by ELSE ? END,
                paused_at=NULL, paused_by=NULL, completed_at=NULL, completed_by=NULL
                WHERE job_id=? AND roll_number=?""", (ts, who, job_id, n))
                words.append({"paused": "resumed", "complete": "reopened"}.get(before, "left in progress"))
            elif status == "paused":
                try:
                    STOPS.add(conn, job_id, row, stop, who, ts)
                except STOPS.StopError as e:
                    conn.rollback()
                    return err(str(e))
                conn.execute("""UPDATE job_rolls SET status='paused', paused_at=?, paused_by=?,
                started_at=COALESCE(started_at, ?), started_by=COALESCE(started_by, ?), completed_at=NULL, completed_by=NULL
                WHERE job_id=? AND roll_number=?""", (ts, who, ts, who, job_id, n))
                words.append("paused" + STOPS.words(stop))
            else:
                conn.execute("""UPDATE job_rolls SET status='pending', started_at=NULL, started_by=NULL,
                paused_at=NULL, paused_by=NULL, completed_at=NULL, completed_by=NULL, printer=NULL
                WHERE job_id=? AND roll_number=?""", (job_id, n))
                LOADS.forget_roll(conn, job_id, n)
                words.append("reset to not started")
            changed.append(n)
        if changed:
            if status != "paused":
                STOPS.end(conn, job_id, changed, who, ts)
            if status != "pending":
                READY.passed(conn, job, datetime.now())
            if status in ("running", "paused", "complete") and job["status"] == "Pending":
                conn.execute("UPDATE jobs SET status='In Progress' WHERE id=?", (job_id,))
            conn.execute("UPDATE jobs SET updated_at=? WHERE id=?", (ts, job_id))
            _reopen_if_rolls_unfinished(conn, job, who)
            if note and len(changed) == 1:
                conn.execute("INSERT INTO job_notes (job_id, roll_number, author, body, important, created_at)"
                             " VALUES (?,?,?,?,0,?)", (job_id, changed[0], who, note, ts))
            word = words[0] if len(set(words)) == 1 else {"complete": "done", "running": "started",
                                                          "paused": "paused", "pending": "reset"}[status]
            label = "roll" if len(changed) == 1 else "rolls"
            kind = {"complete": "roll", "running": "roll_start", "paused": "roll_pause", "pending": "roll_undo"}[status]
            log_activity(conn, kind, job_id, f"{job_label(job)}: {label} {_ranges(changed)} {word}"
                         + (f", {need['label']} loaded" if need else "")
                         + (", started while on hold" if status == "running" and job["status"] == "On Hold" else "")
                         + (checked["words"] if checked else "")
                         + (f" — {note[:80]}" if note else "") + _roll_progress(conn, job_id), who)
            _log_unread(conn, job, unread, who)
        conn.commit()
    return jsonify({"success": True, "changed": changed})


_GO2_MATCHED = set()        # (job id, what was scanned) found in a GO2 data file, so starting the roll doesn't read it again


def _first_tag(conn, job, roll, raw):
    """(True, words for the history) for a tag that belongs to this roll, or (False, what to do)."""
    n, typed = roll["roll_number"], SAMPLE.clean(raw)
    text = " ".join(str(raw or "").split())
    if not text:
        return False, "Scan the first tag, or type the last 5 of its EPC."
    if text.lower() == (job["job_ticket"] or "").strip().lower():
        return False, "That is the job ticket. Scan the first tag printed on the roll."
    if job["data_sheet"] == GO2_SHEET and not job["upc"]:      # random EPCs: the data file knows the job, not the roll
        if not typed:
            return False, "That isn't an EPC. Scan the tag again, or type the last 5 of its EPC."
        if (job["id"], typed) not in _GO2_MATCHED:
            try:
                epcs = read_go2_epcs(job["folder_path"] or "")
            except Exception:                                   # e.g. the file is open in Excel, or the share is down
                epcs = ()
            if not epcs:
                return False, "The job's data file can't be read right now, so the tag can't be checked. Try again."
            if not SAMPLE.in_file(epcs, typed):
                return False, f"{typed[-SAMPLE.MIN:]} is not in this job. Check the data file loaded in BarTender."
            if len(_GO2_MATCHED) > 500:
                _GO2_MATCHED.clear()
            _GO2_MATCHED.add((job["id"], typed))
        return True, f"{typed[-SAMPLE.MIN:]} is in this job's data file"
    if typed and len(typed) < 24:                              # typed by hand, or a short EPC (CDO)
        serial = SAMPLE.find(job, [{"start": roll["serial_start"], "end": roll["serial_end"]}], typed)
        if serial is None:
            other = SAMPLE.find(job, job_serial_ranges(conn, job), typed)
            at = other is not None and conn.execute("SELECT roll_number FROM job_rolls WHERE job_id=? AND serial_start<=? AND serial_end>=?",
                                                    (job["id"], other, other)).fetchone()
            if at:
                return False, f"{typed[-SAMPLE.MIN:]} is on roll {at['roll_number']}, not roll {n}. Check the records loaded in BarTender."
            return False, f"{typed[-SAMPLE.MIN:]} is not in this job. Check the data file loaded in BarTender."
        end = typed[-SAMPLE.MIN:]
    else:
        hit = _lookup(conn, text, job["id"])
        at = hit.get("roll") or {}
        if hit["result"] != "found":
            return False, hit["message"] or "That is a job ticket. Scan the first tag printed on the roll."
        if at["roll_number"] != n:
            return False, f"This tag is on roll {at['roll_number']}, not roll {n}. Check the records loaded in BarTender."
        serial, end = at["serial"], hit["epc"][-SAMPLE.MIN:]
    return True, f"{end} matches, label {serial - roll['serial_start'] + 1:,} of {roll['quantity']:,}"


def _roll_to_start(conn, job_id, roll_number):
    row = conn.execute("SELECT * FROM job_rolls WHERE job_id=? AND roll_number=?", (job_id, roll_number)).fetchone()
    return dict(row) if row else None


def _start_steps(job, roll):
    has_tags = bool(roll["serial_start"] and roll["epc_start"]) or (job["data_sheet"] == GO2_SHEET and not job["upc"])
    return RSTART.steps(RIBBON.with_ribbon(dict(job)).get("ribbon"), has_tags)


def _roll_checks(conn, job, roll_number, data):
    """The checks sent with a roll start. ask: they still have to be asked, see _asks_checks(). words: for the job's history."""
    roll = _roll_to_start(conn, job["id"], roll_number)
    todo = _start_steps(job, roll) if roll and roll["status"] == "pending" and get_settings()["roll_start_checks"] else []
    if not todo:
        return {"ask": False, "words": ""}
    checks = data.get("checks") if isinstance(data.get("checks"), dict) else {}
    missing, reason, tag, bad = RSTART.left(todo, checks), RSTART.skip_reason(checks), "", ""
    if any(s["key"] == "tag" for s in todo) and not any(s["key"] == "tag" for s in missing):
        ok, tag = _first_tag(conn, job, roll, checks["tag"])
        bad = "" if ok else tag
    if bad or (missing and not reason):
        return {"ask": True, "bad": bad, "steps": todo, "left": [s["key"] for s in missing], "words": ""}
    return {"ask": False, "words": "".join(RSTART.words(todo, missing, reason, tag))}


@app.route("/api/jobs/<int:job_id>/rolls/<int:roll_number>/first-tag", methods=["POST"])
def api_roll_first_tag(job_id, roll_number):
    """Does this tag belong to the roll about to start? Read-only; the start itself checks it again."""
    with DB.connect() as conn:
        job = _load_job(conn, job_id)
        if job:
            ensure_rolls(conn, job)
        roll = job and _roll_to_start(conn, job_id, roll_number)
        if not roll:
            return err("Roll not found" if job else "Job not found", 404)
        if not any(s["key"] == "tag" for s in _start_steps(job, roll)):
            return err("This job has no EPCs, so there is no tag to check.")
        ok, message = _first_tag(conn, job, roll, json_body().get("tag"))
    return jsonify({"ok": ok, "message": message})


def _roll_progress(conn, job_id):
    r = conn.execute("""SELECT COUNT(*) t, SUM(status IN ('complete','verified')) d
                        FROM job_rolls WHERE job_id=?""", (job_id,)).fetchone()
    return f" ({r['d'] or 0} of {r['t']})" if r["t"] else ""


@app.route("/api/jobs/<int:job_id>/rolls/done-through", methods=["POST"])
def api_rolls_done_through(job_id):
    """Catch-up: mark every unfinished roll up to and including roll N as done."""
    data = json_body()
    try:
        upto = int(data.get("roll_number"))
    except (TypeError, ValueError, OverflowError):
        return err("Enter a roll number")
    with DB.connect() as conn:
        job = _load_job(conn, job_id)
        if not job:
            return err("Job not found", 404)
        if (blocked := _roll_edit_blocked(job)):
            return blocked
        ensure_rolls(conn, job)
        job = _lock_job(conn, job_id)
        if not job:
            return err("Job not found", 404)
        if (stop := _not_ready(conn, job)):
            return stop
        who = text_of(data, "operator")[:40] or actor()
        ts = now_str()
        # started_at/by filled in too so duration reporting works for caught-up rolls.
        cur = conn.execute("""UPDATE job_rolls SET status='complete', completed_at=?, completed_by=?,
                          started_at=COALESCE(started_at, ?), started_by=COALESCE(started_by, ?)
                          WHERE job_id=? AND roll_number<=? AND status='pending'""",
                           (ts, who, ts, who, job_id, upto))
        if cur.rowcount:
            READY.passed(conn, job, datetime.now())
            if job["status"] == "Pending":
                conn.execute("UPDATE jobs SET status='In Progress' WHERE id=?", (job_id,))
            conn.execute("UPDATE jobs SET updated_at=? WHERE id=?", (now_str(), job_id))
            _reopen_if_rolls_unfinished(conn, job, who)
            log_activity(conn, "roll", job_id, f"{job_label(job)}: {cur.rowcount} rolls done through roll {upto}"
                         + _roll_progress(conn, job_id), who)
        conn.commit()
    return jsonify({"success": True, "marked": cur.rowcount})


# ── Closeout report (closeout.py) ─────────────────────────────────────────────
def _closeout(conn, job):
    """(the report as the job's record has it now, the copies people took of it)."""
    total = job_total_qty(conn, job) if job["quantity"] else None
    text = CLOSE.draft(job, ensure_rolls(conn, job), job_serial_ranges(conn, job), job_additions(conn, job["id"]), _notes(conn, job["id"]), total)
    return text, CLOSE.copies(conn, job["id"])


@app.route("/api/jobs/<int:job_id>/closeout")
def api_closeout(job_id):
    with DB.connect() as conn:
        job = _load_job(conn, job_id)
        if not job:
            return err("Job not found", 404)
        text, copies = _closeout(conn, job)
    complete = job["status"] == "Complete"
    if not complete and not copies:
        return err("The closeout report is written when the job is complete.", 409)
    return jsonify({"ticket": job["job_ticket"] or job["job_number"], "complete": complete, "draft": text, "copies": copies,
                    "fill": CLOSE.FILL, "sent_to": CLOSE.SENT_TO})


@app.route("/api/jobs/<int:job_id>/closeout", methods=["POST"])
def api_closeout_keep(job_id):
    """{body, draft}: keep the report a person just copied, and the text the app had written for them."""
    data = json_body()
    with DB.connect() as conn:
        job = _lock_job(conn, job_id)
        if not job:
            return err("Job not found", 404)
        if job["status"] != "Complete":
            return err("This job is not complete any more. Look at it again first.", 409)
        try:
            kept = CLOSE.keep(conn, job_id, text_of(data, "body"), text_of(data, "draft"), actor(), now_str())
        except CLOSE.CloseoutError as e:
            return err(str(e))
        if kept:
            log_activity(conn, "closeout", job_id, f"{job_label(job)}: closeout report copied for {CLOSE.SENT_TO}")
        conn.commit()
    return jsonify({"success": True, "kept": kept})


# ── Notes ─────────────────────────────────────────────────────────────────────
def _notes(conn, job_id):
    return [dict(r) for r in conn.execute(
        "SELECT * FROM job_notes WHERE job_id=? ORDER BY important DESC, id DESC", (job_id,))]


@app.route("/api/jobs/<int:job_id>/notes", methods=["POST"])
def api_note_add(job_id):
    data = json_body()
    body = text_of(data, "body")
    if not body:
        return err("Write a note first")
    roll = data.get("roll_number") or None
    important = 1 if data.get("important") else 0
    with DB.connect() as conn:
        job = _load_job(conn, job_id)
        if not job:
            return err("Job not found", 404)
        who = text_of(data, "author")[:40] or actor()
        conn.execute("INSERT INTO job_notes (job_id, roll_number, author, body, important, created_at)"
                     " VALUES (?,?,?,?,?,?)", (job_id, roll, who, body[:2000], important, now_str()))
        short = body if len(body) <= 90 else body[:87] + "…"
        log_activity(conn, "note_important" if important else "note", job_id,
                     f"{job_label(job)}{f' roll {roll}' if roll else ''}: {short}", who)
        conn.execute("UPDATE jobs SET updated_at=? WHERE id=?", (now_str(), job_id))
        conn.commit()
        notes = _notes(conn, job_id)
    return jsonify({"success": True, "notes": notes})


@app.route("/api/notes/<int:note_id>", methods=["PATCH", "DELETE"])
def api_note_change(note_id):
    with DB.connect() as conn:
        note = conn.execute("SELECT * FROM job_notes WHERE id=?", (note_id,)).fetchone()
        if not note:
            return err("Note not found", 404)
        if request.method == "DELETE":
            conn.execute("DELETE FROM job_notes WHERE id=?", (note_id,))
        else:
            imp = 1 if json_body().get("important") else 0
            conn.execute("UPDATE job_notes SET important=? WHERE id=?", (imp, note_id))
        conn.execute("UPDATE jobs SET updated_at=? WHERE id=?", (now_str(), note["job_id"]))
        conn.commit()
        notes = _notes(conn, note["job_id"])
    return jsonify({"success": True, "notes": notes})


# ══════════════════════════════════════════════════════════════════════════════
# Quality problem log (quality.py)
# ══════════════════════════════════════════════════════════════════════════════
def _problem_save(fn):
    """fn(conn, who, now) saves something and returns the problem's id. Answers with the problem as it is now."""
    who = text_of(request.form if request.files else json_body(), "operator")[:40] or actor()
    if not who:
        return err("Enter your name")
    with DB.connect() as conn:
        conn.execute("BEGIN IMMEDIATE")          # two people saving the same problem take turns
        try:
            pid = fn(conn, who, now_str())
        except QUALITY.QualityError as e:
            return err(str(e), e.status)
        conn.commit()
        return jsonify({"success": True, "problem": QUALITY.get(conn, pid)})


def _log_problem(conn, pid, words, who):
    p = QUALITY.get(conn, pid)
    log_activity(conn, "quality", p["job_id"], f"{p['customer']} {p['ticket'] or p['job_number'] or ''}".strip() + f" {words}: {p['what']}", who)


def _problem_job(conn, data):
    """The job a problem is about, by id or by its ticket or job number. None when none was named."""
    if data.get("job_id") not in (None, ""):
        jid = row_id(data["job_id"])
        job = _load_job(conn, jid) if jid is not None else None
    else:
        typed = text_of(data, "job")
        if not typed:
            return None
        # A cancelled job can share its ticket with the one that replaced it: the newest live one is meant.
        row = conn.execute("""SELECT * FROM jobs WHERE lower(trim(job_ticket))=lower(?) OR lower(job_number)=lower(?)
                              ORDER BY status='Cancelled', id DESC LIMIT 1""", (typed, typed)).fetchone()
        job = dict(row) if row else None
    if not job:
        raise QUALITY.QualityError("No job has that ticket.", 404)
    return job


@app.route("/api/problems")
def api_problems():
    with DB.connect() as conn:
        return jsonify(QUALITY.listing(conn, request.args.get("status", "open"), request.args.get("q", "")))


@app.route("/api/problems/earlier")
def api_problems_earlier():
    """What went wrong before with this customer, UPC or item code: New job shows it while a job is set up."""
    a = request.args
    with DB.connect() as conn:
        return jsonify(QUALITY.earlier(conn, a.get("customer", ""), a.get("upc", ""), a.get("part", "")))


@app.route("/api/problems/job")
def api_problems_job():
    """The job a problem is about, with its rolls, so the log window can fill in the serials."""
    with DB.connect() as conn:
        try:
            job = _problem_job(conn, request.args)
        except QUALITY.QualityError as e:
            return err(str(e), e.status)
        if not job:
            return err("Enter a ticket")
        rolls = [dict(r) for r in conn.execute("""SELECT roll_number, serial_start, serial_end, epc_start, epc_end FROM job_rolls
                                                  WHERE job_id=? ORDER BY roll_number""", (job["id"],))]
    return jsonify({"job": {k: job[k] for k in ("id", "job_number", "job_ticket", "customer", "title", "upc", "part_number")}, "rolls": rolls})


@app.route("/api/problems/<int:pid>")
def api_problem(pid):
    with DB.connect() as conn:
        try:
            return jsonify({"problem": QUALITY.get(conn, pid)})
        except QUALITY.QualityError as e:
            return err(str(e), e.status)


@app.route("/api/problems", methods=["POST"])
def api_problem_add():
    data = json_body()

    def save(conn, who, now):
        pid = QUALITY.add(conn, data, _problem_job(conn, data), who, now)
        _log_problem(conn, pid, "quality problem logged", who)
        return pid
    return _problem_save(save)


@app.route("/api/problems/<int:pid>", methods=["PATCH"])
def api_problem_change(pid):
    data = json_body()

    def save(conn, who, now):
        jid = QUALITY.get(conn, pid)["job_id"]
        words = QUALITY.change(conn, pid, data, _load_job(conn, jid) if jid else None, who, now)
        if words:
            _log_problem(conn, pid, words, who)
        return pid
    return _problem_save(save)


@app.route("/api/problems/<int:pid>/photos", methods=["POST"])
def api_problem_photo_add(pid):
    f = request.files.get("file")
    data = f.read(QUALITY.PHOTO_MAX + 1) if f else b""

    def save(conn, who, now):
        QUALITY.add_photo(conn, pid, data, who, now)
        _log_problem(conn, pid, "photo added to quality problem", who)
        return pid
    return _problem_save(save)


@app.route("/api/problems/photos/<int:photo_id>", methods=["DELETE"])
def api_problem_photo_remove(photo_id):
    def save(conn, who, now):
        pid = QUALITY.remove_photo(conn, photo_id)
        _log_problem(conn, pid, "photo removed from quality problem", who)
        return pid
    return _problem_save(save)


@app.route("/problems/photo/<int:photo_id>")
def problem_photo(photo_id):
    with DB.connect() as conn:
        img = QUALITY.photo(conn, photo_id)
    if not img:
        abort(404)
    resp = Response(img[1], mimetype=img[0])
    resp.headers["Cache-Control"] = "max-age=86400"
    resp.headers["X-Content-Type-Options"] = "nosniff"
    return resp


# ── Questions on a job (questions.py) ─────────────────────────────────────────
def _question_write(fn):
    """Run fn(conn), which returns (activity kind, job id, words, name) or None for nothing to log, and commit."""
    try:
        with DB.connect() as conn:
            conn.execute("BEGIN IMMEDIATE")
            log = fn(conn)
            if log:
                kind, job_id, words, who = log
                log_activity(conn, kind, job_id, f"{job_label(_load_job(conn, job_id))}{words}", who)
                conn.execute("UPDATE jobs SET updated_at=? WHERE id=?", (now_str(), job_id))
            conn.commit()
    except ASK.QuestionError as e:
        return err(str(e), e.status)
    return jsonify({"success": True})


def _on_roll(q):
    return f" roll {q['roll_number']}" if q["roll_number"] else ""


@app.route("/api/jobs/<int:job_id>/questions", methods=["POST"])
def api_question_ask(job_id):
    data = json_body()
    roll = data.get("roll_number") or None
    if roll is not None and (isinstance(roll, bool) or not isinstance(roll, int) or not 0 < roll < 10**9):
        return err("Enter a roll number")

    def save(conn):
        if not _load_job(conn, job_id):
            raise ASK.QuestionError("Job not found", 404)
        q = ASK.ask(conn, job_id, text_of(data, "to"), text_of(data, "body"), text_of(data, "who") or actor() or "", now_str(), roll)
        return "note_question", job_id, f"{_on_roll(q)}: question for {q['asked_to']}: {ATTN.short(q['body'], 90)}", q["asked_by"]
    return _question_write(save)


@app.route("/api/questions/<int:qid>/answer", methods=["POST"])
def api_question_answer(qid):
    data = json_body()

    def save(conn):
        q = ASK.answer(conn, qid, text_of(data, "answer"), text_of(data, "who") or actor() or "", now_str())
        return "note_answer", q["job_id"], f"{_on_roll(q)}: answer for {q['asked_by']}: {ATTN.short(q['answer'], 90)}", q["answered_by"]
    return _question_write(save)


@app.route("/api/questions/<int:qid>/seen", methods=["POST"])
def api_question_seen(qid):
    """Got it: the person who asked has read the answer. It stays on the job."""
    return _question_write(lambda conn: ASK.seen(conn, qid, now_str()))


@app.route("/api/questions/<int:qid>", methods=["DELETE"])
def api_question_remove(qid):
    answered = json_body().get("answered") is True

    def save(conn):
        q = ASK.remove(conn, qid, answered)
        return "note_question", q["job_id"], f"{_on_roll(q)}: question for {q['asked_to']} removed: {ATTN.short(q['body'], 90)}", None
    return _question_write(save)


# ── Roll tracking page + activity feed ────────────────────────────────────────
@app.route("/api/floor")
def api_floor():
    """Open jobs that have rolls, with progress, next roll and note counts."""
    with DB.connect() as conn:
        rows = [dict(r) for r in conn.execute(f"""
        SELECT j.id, j.job_number, j.job_ticket, j.customer, j.title, j.status, j.due_date,
               j.label_size, j.inlay_type, j.upc, j.created_at, j.notes, {ROLL_SUMMARY},
               (SELECT MIN(roll_number) FROM job_rolls r WHERE r.job_id=j.id AND r.status='pending') AS next_roll,
               (SELECT GROUP_CONCAT(roll_number || ':' || COALESCE(started_by, '') || ':' || COALESCE(printer, ''), ',') FROM job_rolls r
                  WHERE r.job_id=j.id AND r.status='running') AS running_rolls,
               (SELECT COUNT(*) FROM job_rolls r WHERE r.job_id=j.id AND r.status='paused') AS paused_count,
               (SELECT COUNT(*) FROM job_notes n WHERE n.job_id=j.id) AS note_count,
               (SELECT COUNT(*) FROM job_notes n WHERE n.job_id=j.id AND n.important=1) AS important_count,
               (SELECT MAX(ts) FROM activity a WHERE a.job_id=j.id) AS last_activity
        FROM jobs j
        WHERE j.archived_at IS NULL AND j.status IN ('Pending','In Progress','On Hold')
          AND EXISTS (SELECT 1 FROM job_rolls r WHERE r.job_id=j.id)""")]
        READY.attach(conn, HOLDS.attach(conn, rows))
    order = {"In Progress": 0, "On Hold": 1, "Pending": 2}
    # In Progress / On Hold: most recently touched first. Pending: oldest first.
    running = sorted([r for r in rows if r["status"] != "Pending"],
                     key=lambda r: (order[r["status"]], -(_ts_num(r["last_activity"]))))
    queued = sorted([r for r in rows if r["status"] == "Pending"], key=lambda r: r["created_at"])
    return jsonify({"jobs": running + queued})


def _ts_num(ts):
    return int(re.sub(r"\D", "", ts or "") or 0)


@app.route("/api/activity")
def api_activity():
    try:
        limit = min(_int(request.args.get("limit"), "limit") or 40, 200)
        job_id = _int(request.args.get("job_id"), "job_id")
    except ValueError as e:
        return err(str(e))
    sql = """SELECT a.*, j.job_ticket, j.customer, j.job_number FROM activity a
             LEFT JOIN jobs j ON j.id = a.job_id"""
    params = []
    if job_id:
        sql += " WHERE a.job_id=?"; params.append(job_id)
    sql += " ORDER BY a.id DESC LIMIT ?"; params.append(limit)
    with DB.connect() as conn:
        rows = [dict(r) for r in conn.execute(sql, params)]
        for r in rows:
            r["changes"] = CHANGES.read(r["changes"])
        if job_id and (job := _load_job(conn, job_id)):
            CHANGES.mark(conn, job, rows)
    me = client_id()
    for r in rows:
        r["mine"] = bool(me) and _ACTIVITY_CLIENT.get(r["id"]) == me
    return jsonify({"items": rows})


@app.route("/api/changes")
def api_changes():
    """What others did while a PC was not in use (changes.py). ?between=12-40,60-77 are activity ids: after, up to."""
    try:
        between = AWAY.spans(request.args.get("between"))
    except ValueError as e:
        return err(str(e))
    me, name = client_id(), (actor() or "").lower()

    def own(row):
        return (bool(name) and (row["actor"] or "").strip().lower() == name) \
            or (bool(me) and _ACTIVITY_CLIENT.get(row["activity_id"]) == me)
    with DB.connect() as conn:
        return jsonify({"items": AWAY.lines(conn, between, own)})


# ══════════════════════════════════════════════════════════════════════════════
# Jobs, rolls and tag lookup for a handheld. No page here uses these: they are kept for the planned Android app.
# ══════════════════════════════════════════════════════════════════════════════
_REWIND_FIELDS = """j.id, j.job_number, j.job_ticket, j.customer, j.title, j.status, j.job_type, j.upc, j.label_size,
    j.inlay_type, j.quantity, j.lpr, j.overage_pct, j.due_date, j.part_number, j.po_number, j.created_at,
    j.updated_at, j.priority_rank"""


@app.route("/api/rewind/jobs")
def api_rewind_jobs():
    """Every open job in encoding, for a handheld to pick from: priority jobs first, then In Progress,
    then newest first, so a job created a minute ago is near the top."""
    with DB.connect() as conn:
        rows = [dict(r) for r in conn.execute(f"""SELECT {_REWIND_FIELDS},
        (SELECT COUNT(*) FROM job_rolls r WHERE r.job_id=j.id) AS roll_total,
        (SELECT COUNT(*) FROM job_rolls r WHERE r.job_id=j.id AND r.status IN ('complete','verified')) AS roll_done,
        (SELECT COUNT(*) FROM job_rolls r WHERE r.job_id=j.id AND r.status IN ('running','paused')) AS roll_running
        FROM jobs j WHERE j.archived_at IS NULL AND j.status IN ('Pending','In Progress','On Hold')
        ORDER BY (j.priority_rank IS NULL), j.priority_rank,
                 CASE j.status WHEN 'In Progress' THEN 0 WHEN 'Pending' THEN 1 ELSE 2 END, j.created_at DESC""")]
        READY.attach(conn, HOLDS.attach(conn, rows))
    return jsonify({"jobs": rows})


@app.route("/api/rewind/jobs/<int:job_id>")
def api_rewind_job(job_id):
    """One job with its roll data. Light on purpose: no file listing."""
    with DB.connect() as conn:
        row = conn.execute(f"SELECT {_REWIND_FIELDS}, j.archived_at, j.inlay_type, "
                           "j.material, j.ribbon_color, j.ribbon "
                           "FROM jobs j WHERE j.id=?", (job_id,)).fetchone()
        if not row:
            return err("Job not found", 404)
        job = RIBBON.with_ribbon(dict(row))
        full = _load_job(conn, job_id)
        job["hold"] = HOLDS.view(conn, full)
        job["proof"] = JPROOF.view(conn, full)
        job["ready"] = _ready_view(conn, full)
        rolls = ensure_rolls(conn, full)
    keep = ("roll_number", "quantity", "serial_start", "serial_end", "epc_start", "epc_end", "status",
            "started_at", "started_by", "paused_at", "paused_by", "completed_at", "completed_by", "printer")
    return jsonify({"job": job, "rolls": [{k: r.get(k) for k in keep} for r in rolls]})


def _clean_epc(raw):
    t = re.sub(r"[\s:\-_]", "", (raw or "").strip()).upper()
    return t[2:] if t.startswith("0X") else t


def _roll_detail(conn, o, serial=None):
    """One roll as a handheld shows it, plus where a scanned tag sits on it."""
    total = conn.execute("SELECT COUNT(*) FROM job_rolls WHERE job_id=?", (o["job_id"],)).fetchone()[0]
    d = {k: o.get(k) for k in ("job_id", "job_number", "job_ticket", "customer", "title", "upc", "roll_number",
                               "quantity", "serial_start", "serial_end", "epc_start", "epc_end", "status",
                               "started_by", "started_at", "paused_by", "paused_at", "completed_by", "completed_at",
                               "job_status")}
    d["rolls_total"] = total
    d["archived"] = bool(o.get("archived_at"))
    if serial is not None and o.get("serial_start"):
        d.update(serial=serial, label_no=serial - o["serial_start"] + 1,
                 position="first" if serial == o["serial_start"] else "last" if serial == o["serial_end"] else "middle")
    return d


def _seq_serial(sheet, epc):
    """The serial number inside a sequential-sheet EPC (CDO / Venture / Excelta), or None if it doesn't parse."""
    serial_of = SEQ_FORMATS.get(sheet, {}).get("serial_of")     # sheets set up in Tools (custom_sheets.py)
    if serial_of:
        return serial_of(epc)
    try:
        if sheet == CDO_SHEET:
            return int(epc, 16)
        if sheet == VENTURE_SHEET:
            return int(epc[len(VENTURE_PREFIX):])
        return int(epc[-8:])                                    # Excelta: the last 8 digits
    except ValueError:
        return None


def _lookup_sequential(conn, t, job_id, res):
    """A tag from a CDO / Venture / Excelta job. Those EPCs aren't SGTIN, so they're matched against each
    roll's stored epc_start..epc_end (fixed-width, upper-case, so a plain string compare is a range test).
    Returns a result dict when the tag belongs to one of those jobs, else None."""
    sheets = tuple(SEQ_SHEET_KEYS)
    owners = [dict(o) for o in conn.execute(
        """SELECT r.*, j.job_number, j.job_ticket, j.customer, j.title, j.upc, j.archived_at, j.status AS job_status, j.data_sheet
           FROM job_rolls r JOIN jobs j ON j.id=r.job_id
           WHERE j.data_sheet IN (%s) AND r.epc_start IS NOT NULL AND LENGTH(r.epc_start)=?
                 AND r.epc_start<=? AND r.epc_end>=? AND j.status!='Cancelled'
           ORDER BY (j.archived_at IS NULL) DESC, j.id DESC""" % ",".join("?" * len(sheets)),
        (*sheets, len(t), t, t))]
    if not owners:
        return None

    return _pick_owner(owners, job_id, res, lambda o: _roll_detail(conn, o, _seq_serial(o["data_sheet"], t)))


def _pick_owner(owners, job_id, res, detail):
    """The answer for a tag that is on the rolls in `owners`: found, from another job, or on several."""
    if job_id:
        mine = [o for o in owners if o["job_id"] == job_id]
        if mine:
            return res("found", "", roll=detail(mine[0]))
        o = owners[0]
        return res("other_job", f"This tag is from a different job: {o['customer']}, ticket "
                                f"{o['job_ticket'] or o['job_number']}, roll {o['roll_number']}.", roll=detail(o))
    if len(owners) == 1:
        return res("found", "", roll=detail(owners[0]))
    return res("ambiguous", AMBIGUOUS, rolls=[detail(o) for o in owners[:10]])


AMBIGUOUS = "That serial is in more than one job. Open the job first, then scan."


def _lookup_file_rolls(conn, t, job_id, res):
    """A tag on a roll that was cut from a customer's data file. Those EPCs can be anything, so a roll only
    owns the tag when it is the roll's first or last, or when the roll's EPCs count up by one."""
    owners = []
    for r in conn.execute(
            """SELECT r.*, j.job_number, j.job_ticket, j.customer, j.title, j.upc, j.archived_at, j.status AS job_status
               FROM job_rolls r JOIN jobs j ON j.id=r.job_id
               WHERE LENGTH(r.epc_start)=? AND LENGTH(r.epc_end)=? AND j.status!='Cancelled'
                     AND ((UPPER(r.epc_start)<=? AND UPPER(r.epc_end)>=?) OR UPPER(r.epc_start)=? OR UPPER(r.epc_end)=?)
               ORDER BY (j.archived_at IS NULL) DESC, j.id DESC""", (len(t), len(t), t, t, t, t)):
        o = dict(r)
        try:
            first, last, qty = int(o["epc_start"], 16), int(o["epc_end"], 16), o["quantity"] or 0
        except ValueError:
            continue
        at = int(t, 16)
        if last - first + 1 == qty:
            o["label_no"] = at - first + 1
        elif at in (first, last):
            o["label_no"] = 1 if at == first else qty
        else:
            continue
        owners.append(o)

    def detail(o):
        n = o["label_no"]
        return {**_roll_detail(conn, o), "label_no": n,
                "position": "first" if n == 1 else "last" if n == o["quantity"] else "middle"}
    return _pick_owner(owners, job_id, res, detail) if owners else None


def _lookup_go2(conn, t, job_id, res, miss):
    """A GO2 tag (E2004 + 19 random hex). GO2 EPCs are random, so no roll holds a range of them; the only
    record is the Data sheet in the job folder. Finds the job (not the roll) by reading those sheets.
    When no sheet has it, says which ones were not looked in. None when there are no GO2 jobs to look in."""
    unread = []
    jobs = [dict(r) for r in conn.execute(
        """SELECT id, job_number, job_ticket, customer, title, folder_path FROM jobs
           WHERE data_sheet=? AND status!='Cancelled' AND archived_at IS NULL AND folder_path IS NOT NULL
           ORDER BY (id=?) DESC, id DESC LIMIT 25""", (GO2_SHEET, job_id or 0))]
    for j in jobs:
        try:
            if t in read_go2_epcs(j["folder_path"]):
                return res("job", "", job_id=j["id"], job_ticket=j["job_ticket"], job_number=j["job_number"],
                           customer=j["customer"], title=j["title"], status=None)
            if not os.path.isdir(os.path.join(j["folder_path"], "Data")):
                unread.append(j)                                # nothing was read, so it can't be ruled out
        except Exception:                                       # open in Excel, damaged, or the share is down
            unread.append(j)
    if not jobs:
        return None
    if unread:
        names = ", ".join(j["job_ticket"] or j["job_number"] for j in unread[:3]) + (" and others" if len(unread) > 3 else "")
        return miss("tid", f"Not found, but the data file of GO2 ticket {names} can't be read right now, so it was not checked. Try again.")
    return miss("tid", "No open GO2 job has this number. If it isn't a GO2 tag, it is a TID (it starts with E2), "
                       "not an EPC: set the reader to report the EPC.")


def _lookup(conn, raw, job_id=None):
    """What is this tag? Read-only: nothing is recorded. "says" takes the EPC apart, ours or not (epc_read.py)."""
    t = _clean_epc(raw)
    out = {"raw": (raw or "")[:60], "epc": t, "note": None}
    prefix = ""

    def res(result, message, **extra):
        return {**out, "says": EPC_READ.read(out["epc"]), "result": result,
                "message": (prefix + message) if message else message, **extra}

    # Not a tag: it may be a job ticket (scanned from the traveler's barcode, or typed).
    ticket = " ".join((raw or "").split())
    if ticket and not re.fullmatch(r"[0-9A-F]{24}", t):
        jobs = [dict(r) for r in conn.execute(
            """SELECT id, job_number, job_ticket, customer, title, status, archived_at FROM jobs
               WHERE LOWER(TRIM(job_ticket))=? AND status!='Cancelled' ORDER BY id DESC""", (ticket.lower(),))]
        live = [j for j in jobs if not j["archived_at"]]
        if live:
            j = live[0]
            return res("job", "", job_id=j["id"], job_ticket=j["job_ticket"], job_number=j["job_number"],
                       customer=j["customer"], title=j["title"], status=j["status"])
        if jobs:
            j = jobs[0]
            return res("job_archived", f"Ticket {j['job_ticket']} is archived. Restore it in Job Manager first.", job_id=j["id"],
                       job_ticket=j["job_ticket"], job_number=j["job_number"], customer=j["customer"], title=j["title"])
        if not re.fullmatch(r"[0-9A-F]+", t) and len(re.findall(r"(?<![0-9A-F])[0-9A-F]{24}(?![0-9A-F])", t)) != 1:
            return res("invalid", f"No job with ticket {ticket[:40]}.")     # plain text: it can't be a tag either
        prefix = f"No job with ticket {ticket[:40]}. If that was a tag: "

    def miss(result, message):
        """No match by serial number. It can still be on a roll cut from a customer's own data file."""
        return _lookup_file_rolls(conn, t, job_id, res) or res(result, message)

    if not t:
        return res("invalid", "Nothing was scanned.")
    if not re.fullmatch(r"[0-9A-F]+", t):
        runs = re.findall(r"(?<![0-9A-F])[0-9A-F]{24}(?![0-9A-F])", t)
        if len(runs) != 1:
            return res("invalid", "That isn't hex. The scanner may be sending the tag as text or decimal. "
                                  "Set it to send the EPC as hex.")
        t = out["epc"] = runs[0]
        out["note"] = "Extra text around the tag was ignored. Clear the prefix and suffix in the scanner's settings."
    if len(t) == CDO_EPC_LEN:                       # CDO tags are 8 hex digits, not 24
        hit = _lookup_sequential(conn, t, job_id, res)
        if hit:
            return hit
    says = EPC_READ.read(t)
    if len(t) != 24:
        if says:                                    # a longer kind of EPC
            prefix = ""
            return miss("invalid", EPC_READ.not_ours(says))
        return miss("invalid", f"That is {len(t)} characters; an EPC is 24. Check that the scanner sends the full EPC.")
    if not t.startswith("30"):                      # not SGTIN: Venture / Excelta rolls, or a GO2 sheet
        hit = _lookup_sequential(conn, t, job_id, res) or (
            _lookup_go2(conn, t, job_id, res, miss) if t.startswith(GO2_PREFIX) else None)
        if hit:
            return hit
    if t.startswith("E2"):
        return miss("tid", "That looks like a TID (it starts with E2), not an EPC. Set the reader to report the EPC.")
    if says and EPC_READ.not_ours(says):
        return miss("invalid", EPC_READ.not_ours(says))
    if not t.startswith("30"):
        return miss("invalid", "That isn't one of our EPCs (they start with 30).")
    d = decode_epc(t)
    upc, serial = d["upc"], d["serial"]
    owners = [dict(o) for o in conn.execute(
        """SELECT r.*, j.job_number, j.job_ticket, j.customer, j.title, j.upc, j.archived_at, j.status AS job_status,
                  j.epc_filter
           FROM job_rolls r JOIN jobs j ON j.id=r.job_id
           WHERE j.upc=? AND r.serial_start<=? AND r.serial_end>=?
           ORDER BY (j.archived_at IS NULL) DESC, j.id DESC""", (upc, serial, serial))]

    def found(o):
        """This serial is on roll o. The tag is only ours if it also has the job's filter value."""
        want = epc_filter(o["epc_filter"])
        if d["filter"] != want:
            return res("wrong_filter", f"Wrong EPC filter value: this tag has {filter_text(d['filter'])}; "
                                       f"this job is {filter_text(want)}. Check that BarTender has this job's data file.",
                       roll=_roll_detail(conn, o, serial))
        return res("found", "", roll=_roll_detail(conn, o, serial))
    if job_id:
        mine = [o for o in owners if o["job_id"] == job_id]
        if mine:
            return found(mine[0])
        if owners:
            o = owners[0]
            return res("other_job", f"This tag is from a different job: {o['customer']}, ticket "
                                    f"{o['job_ticket'] or o['job_number']}, roll {o['roll_number']}.",
                       roll=_roll_detail(conn, o, serial))
        job = conn.execute("SELECT upc FROM jobs WHERE id=?", (job_id,)).fetchone()
        if job and job["upc"] and job["upc"] != upc:
            return res("wrong_product", f"Wrong product: this tag is for UPC {upc}; this job is UPC {job['upc']}.")
    else:
        if len(owners) == 1:
            return found(owners[0])
        if len(owners) > 1:
            return res("ambiguous", AMBIGUOUS, rolls=[_roll_detail(conn, o, serial) for o in owners[:10]])
    hit = SS.check_range(upc, serial, serial)
    return miss("not_issued", (f"Serial {serial:,} was issued under {', '.join(hit['jobs'])}, but no roll here holds it."
                              if hit["covered"] else f"UPC {upc}, serial {serial:,}: this tag was not made by Job Manager."))


@app.route("/api/rewind/lookup", methods=["POST"])
def api_rewind_lookup():
    data = json_body()
    with DB.connect() as conn:
        return jsonify(_lookup(conn, str(data.get("raw") or ""), row_id(data.get("job_id"))))


@app.route("/jobs/<int:job_id>/roll-sheet")
def roll_sheet(job_id):
    """The QC / roll tracking sheet, same layout as the file in the job folder.
    ?print=1 opens the print dialog."""
    with DB.connect() as conn:
        job = _load_job(conn, job_id)
        if not job:
            abort(404)
        rolls = ensure_rolls(conn, job)
    html, _ = qc_html(job, rolls, auto_print=request.args.get("print") == "1")
    return Response(html, mimetype="text/html")


@app.route("/jobs/<int:job_id>/packing-list")
def packing_list(job_id):
    """A packing list for the customer. ?rolls=1-5,8 lists only those, as a partial shipment. ?print=1 opens the print dialog."""
    with DB.connect() as conn:
        job = _load_job(conn, job_id)
        if not job:
            abort(404)
        rolls = ensure_rolls(conn, job)
    try:
        shown = pick_rolls(request.args.get("rolls", ""), rolls)
    except ValueError:
        return err("Those rolls aren't in this job. Type them like 1-5, 8.")
    return Response(packing_list_html(job, rolls, shown, f"{datetime.now():%m/%d/%Y}", request.args.get("print") == "1"), mimetype="text/html")


@app.route("/jobs/roll-sheets")
def roll_sheets():
    """The roll tracking sheets of several jobs as one page: ?ids=4,9,2, printed in that order.
    Jobs without rolls have no sheet and are left out. ?print=1 opens the print dialog."""
    given = [i for i in request.args.get("ids", "").split(",") if i]
    ids = _job_ids([int(i) if re.fullmatch(r"[0-9]{1,18}", i) else 0 for i in given])
    if not ids:
        return err(f"Pick between 1 and {BULK_MAX} jobs")
    with DB.connect() as conn:
        jobs = [job for job in (_load_job(conn, i) for i in ids) if job]
        sheets = [(job, rolls) for job, rolls in ((job, ensure_rolls(conn, job)) for job in jobs) if rolls]
    if not sheets:
        return err("None of these jobs have rolls, so there is no sheet to print", 404)
    return Response(qc_html_many(sheets, auto_print=request.args.get("print") == "1"), mimetype="text/html")


def regenerate_sheets(job_id) -> list:
    """Rewrite the checklist and QC sheet from the job as it is now, additions included.
    Returns a list of error messages (empty when both were written)."""
    with DB.connect() as conn:
        job = _load_job(conn, job_id)
        rolls = ensure_rolls(conn, job)
        job["po_clean"] = clean_po(job["po_number"])
        job["additions"] = job_additions(conn, job_id)
        job["roll_count"] = len(rolls)
    out = [generate_checklist_html(job["folder_path"], job)]
    if rolls:
        out.append(generate_qc_sheet(job["folder_path"], job, rolls))
    return [r["error"] for r in out if not r.get("success")]


@app.route("/api/jobs/<int:job_id>/regenerate", methods=["POST"])
def api_regenerate(job_id):
    """Rewrite the checklist and QC sheet from current job data. Never touches
    serials or the encoding database files."""
    with DB.connect() as conn:
        job = _load_job(conn, job_id)
        if not job:
            return err("Job not found", 404)
        ensure_rolls(conn, job)
    folder = job["folder_path"]
    if not folder or not os.path.isdir(folder):
        return err("The job folder isn't reachable")
    rebuilt = False
    data_dir = os.path.join(folder, "Data")
    # The original encoding database: any data file that is not an _ADD<n> file.
    has_db = os.path.isdir(data_dir) and any(f.lower().endswith((".xlsx", ".csv")) and "_ADD" not in f
                                             for f in os.listdir(data_dir))
    if job["upc"] and job["start_serial"] and job["quantity"] and not has_db:
        try:     # same serials as recorded for this job; never allocates new ones
            generate_db_files(folder, job["upc"], job["start_serial"],
                              production_qty(job["quantity"], job["overage_pct"] or 0), job["qty_db"],
                              filter_value=job.get("epc_filter"))
            rebuilt = True
        except Exception as e:
            return err(f"Encoding database not rebuilt: {e}", 500)
    errors = regenerate_sheets(job_id)
    return err("; ".join(errors), 500) if errors else jsonify({"success": True, "rebuilt_database": rebuilt})


def _certificate(job_id):
    """(job, what its encoding certificate can say). Raises CertificateError when it can't have one."""
    with DB.connect() as conn:
        job = _load_job(conn, job_id)
        if not job:
            abort(404)
        tick = conn.execute("SELECT * FROM job_ready WHERE job_id=? AND line='encoding'", (job_id,)).fetchone()
        return job, CERT.facts(job, ensure_rolls(conn, job), dict(tick) if tick else None)


@app.route("/api/jobs/<int:job_id>/certificate")
def api_certificate(job_id):
    """What the certificate will say, for the person to look over before making it."""
    try:
        job, facts = _certificate(job_id)
    except CERT.CertificateError as e:
        return err(str(e))
    return jsonify({**facts, "file_name": CERT.file_name(job)})


@app.route("/jobs/<int:job_id>/certificate.pdf")
def certificate_pdf(job_id):
    """The encoding certificate for the customer. ?chip= is the chip as the person making it left it; blank leaves it out."""
    try:
        job, facts = _certificate(job_id)
    except CERT.CertificateError as e:
        return err(str(e))
    chip = request.args.get("chip", facts["chip"]).strip()[:60]
    pdf, problem = PROOF_PDF.make(CERT.page_html(job, facts, chip, f"{datetime.now():%m/%d/%Y}"), what="certificate")
    if problem:
        return err(problem, 500)
    return send_file(io.BytesIO(pdf), mimetype="application/pdf", as_attachment=True, download_name=CERT.file_name(job), max_age=0)


def _job_record(job_id):
    """What Job Manager has on a job, for its record (output/job_record.py)."""
    with DB.connect() as conn:
        job = _load_job(conn, job_id)
        if not job:
            abort(404)
        rolls = ensure_rolls(conn, job)
        if JPROOF.from_folder(conn, job):
            conn.commit()
        ready = _ready_view(conn, job)
        RIBBON.with_ribbon(job)
        return RECORD.facts(conn, job, rolls, job_serial_ranges(conn, job), job_additions(conn, job_id), ready,
                            job_total_qty(conn, job) if job["quantity"] else None)


@app.route("/api/jobs/<int:job_id>/record")
def api_job_record(job_id):
    """What to tell the person before they make the job record: whether there can be a customer copy, and what it leaves out."""
    f = _job_record(job_id)
    p = f["proof"]
    return jsonify({"proof_missing": None if p["data"] else p["problem"], "customer_no": f["customer_no"],
                    "customer_leaves_out": [] if f["customer_no"] else RECORD.customer_leaves_out(f),
                    "file_name": RECORD.file_name(f["job"], False), "customer_file_name": RECORD.file_name(f["job"], True)})


@app.route("/jobs/<int:job_id>/record.pdf")
def job_record_pdf(job_id):
    """The whole job in one PDF. ?copy=customer is the copy that can leave the building."""
    customer = request.args.get("copy") == "customer"
    f = _job_record(job_id)
    if customer and f["customer_no"]:
        return err(f["customer_no"])
    pdf, problem = PROOF_PDF.make(RECORD.page_html(f, customer, datetime.now()), what="job record")
    if problem:
        return err(problem, 503)
    return send_file(io.BytesIO(RECORD.with_proof(pdf, f, customer)), mimetype="application/pdf", as_attachment=True,
                     download_name=RECORD.file_name(f["job"], customer), max_age=0)


def _check_sample(conn, job, typed):
    """The words to save when a printed sample's EPC is this job's. Raises ReadyError with what to do when it isn't."""
    t = SAMPLE.clean(typed)
    if not t:
        raise READY.ReadyError("Type the last 5 characters of the sample's EPC (0 to 9, A to F).")
    end = t[-SAMPLE.MIN:]
    if job["data_sheet"] == GO2_SHEET and not job["upc"]:
        try:
            epcs = read_go2_epcs(job["folder_path"] or "")
        except Exception:                                       # e.g. the file is open in Excel, or the share is down
            epcs = ()
        if not epcs:
            raise READY.ReadyError("The job's data file can't be read right now, so the sample can't be checked. Try again.")
        if not SAMPLE.in_file(epcs, t):
            raise READY.ReadyError(f"{end} is not in this job. Check the sample and that BarTender has this job's data file.")
        return f"Sample {end}: in the job's data file"
    serial = SAMPLE.find(job, job_serial_ranges(conn, job), t)
    if serial is None:
        raise READY.ReadyError(f"{end} is not in this job. Check the sample and that BarTender has this job's data file.")
    roll = conn.execute("SELECT roll_number FROM job_rolls WHERE job_id=? AND serial_start<=? AND serial_end>=?",
                        (job["id"], serial, serial)).fetchone()
    return f"Sample {end}: serial {serial:,}" + (f", roll {roll['roll_number']}" if roll else "")


@app.route("/api/jobs/<int:job_id>/ready", methods=["POST"])
def api_job_ready(job_id):
    """Close (done: true) or open one line of the Ready to run checklist."""
    data = json_body()
    who = text_of(data, "operator")[:40]
    if not who:
        return err("Enter your name first")
    with DB.connect() as conn:
        job = _lock_job(conn, job_id)
        if not job:
            return err("Job not found", 404)
        if job["ready_state"] != "open":
            return err("This job has already started, so its checklist can't change." if job["ready_state"]
                       else "This job has no checklist.", 409)
        if job["archived_at"] or job["status"] == "Cancelled":
            return err(f"This job is {'archived' if job['archived_at'] else 'cancelled'}.", 409)
        try:
            words = (READY.untick(conn, job, data.get("line")) if data.get("done") is False
                     else READY.tick(conn, job, data.get("line"), data.get("answer"), who, datetime.now(),
                                     lambda typed: _check_sample(conn, job, typed)))
        except READY.ReadyError as e:
            return err(str(e))
        if words:
            log_activity(conn, "ready", job_id, f"{job_label(job)}: {words}", who)
            conn.execute("UPDATE jobs SET updated_at=? WHERE id=?", (now_str(), job_id))
        ready = _ready_view(conn, job)
        conn.commit()
    return jsonify({"success": True, "ready": ready})


_OLD_PROOF_STAYS = "The older proof is still in the job's Proof folder, so remove it if it shouldn't be used."


@app.route("/api/jobs/<int:job_id>/proof", methods=["POST"])
def api_job_find_proof(job_id):
    """Find proof / Get approved proof: copy the approved proof into the job. Never prints, and never deletes an older one.
    With proof_id, that proof becomes the job's first (null: no chosen proof), and the PDFs of the one it had move to Proof/Replaced."""
    data = json_body()
    choose, pick = "proof_id" in data, data.get("proof_id")
    if type(pick) not in (int, type(None)):
        return err("Choose a proof from the list")
    with DB.connect() as conn:
        job = _load_job(conn, job_id)
        if not job:
            return err("Job not found", 404)
        if choose:
            if pick and not PJOBS.exists(conn, pick):
                return err("That proof no longer exists. Choose another.", 404)
            conn.execute("UPDATE jobs SET proof_id=?, proof_status=?, proof_pf=NULL, proof_at=NULL, proof_kept=NULL, proof_facts=NULL, updated_at=? WHERE id=?",
                         (pick, "unapproved" if pick else "missing" if job["upc"] else None, now_str(), job_id))
            log_activity(conn, "proof", job_id, f"{job_label(job)}: proof {'chosen' if pick else 'choice removed'}")
            conn.commit()
            job = _load_job(conn, job_id)
            if not pick:
                return jsonify({"success": True, "copied": False, "warnings": []})
    if not job["upc"] and not job["proof_id"]:
        return err("This job has no UPC. Choose its proof.")
    if not job["folder_path"] or not os.path.isdir(job["folder_path"]):
        return err("The job folder isn't reachable")
    p = PROOFS.attach(job["upc"], job["customer"], job["folder_path"], print_it=False, proof_id=job["proof_id"])
    if not (p["found"] and p["file"]):
        if choose and p["status"] == "unapproved":        # saved: it is copied once the customer approves it
            stuck = PJOBS.set_aside(job["folder_path"])
            return jsonify({"success": True, "copied": False, "warnings": p["warnings"] + ([_OLD_PROOF_STAYS] if stuck else [])})
        return err("No approved proof was found" + (f": {'; '.join(p['warnings'])}" if p["warnings"] else "."), 404)
    folder, name = os.path.split(p["file"])
    if choose:
        if PJOBS.set_aside(job["folder_path"], name):
            p["warnings"].append(f"Proof copied. {_OLD_PROOF_STAYS}")
    elif (job["proof_status"] == "revising" or job["proof_pf"] not in (None, p["proof_id"])) and os.path.isdir(folder) and any(f.lower().endswith(".pdf") and f != name for f in os.listdir(folder)):
        p["warnings"].append(f"Proof copied. {_OLD_PROOF_STAYS}")
    clash = RIBBON.proof_mismatch(p.get("color"), job["ribbon_color"])
    with DB.connect() as conn:
        conn.execute("UPDATE jobs SET proof_status=?, updated_at=? WHERE id=?", (p["status"], now_str(), job_id))
        JPROOF.got(conn, job_id, p, now_str())
        log_activity(conn, "proof", job_id, f"{job_label(job)}: proof {p['proof_id']} copied to the job")
        conn.commit()
    return jsonify({"success": True, "copied": True, "proof_id": p["proof_id"], "warnings": p["warnings"] + ([f"Ribbon: {clash}"] if clash else [])})


@app.route("/api/jobs/<int:job_id>/print-proof", methods=["POST"])
def api_job_print_proof(job_id):
    """Print the newest PDF in the job's Proof folder on the host PC."""
    with DB.connect() as conn:
        job = _load_job(conn, job_id)
    if not job:
        return err("Job not found", 404)
    path = PJOBS.newest_pdf(job["folder_path"])
    if not path:
        return err("There is no PDF in this job's Proof folder", 404)
    problem = PROOFS.print_pdf(path)
    if problem:
        return err("The proof could not be printed. Open the PDF and print it from there.", detail=problem)
    with DB.connect() as conn:
        log_activity(conn, "print", job_id, f"{job_label(job)}: proof {os.path.basename(path)} sent to the printer")
        conn.commit()
    return jsonify({"success": True, "file": os.path.basename(path)})


@app.route("/api/jobs/<int:job_id>/proof/keep", methods=["POST"])
def api_job_keep_proof(job_id):
    """The job's proof is outdated or no longer approved, but someone says it is right for this job."""
    who = text_of(json_body(), "operator")[:40]
    if not who:
        return err("Enter your name first")
    with DB.connect() as conn:
        job = _lock_job(conn, job_id)
        if not job:
            return err("Job not found", 404)
        if job["ready_state"] == "open" and (JPROOF.view(conn, job) or {}).get("stale"):       # closes the checklist line too
            conn.execute("INSERT OR REPLACE INTO job_ready (job_id, line, answer, done_by, done_at) VALUES (?,'proof',?,?,?)",
                         (job_id, JPROOF.OPTIONS[0], who, now_str()))
        words = JPROOF.keep(conn, job)
        if not words:
            return err("This job's proof is already up to date or kept. Reload the job.", 409)
        conn.execute("UPDATE jobs SET updated_at=? WHERE id=?", (now_str(), job_id))
        log_activity(conn, "proof", job_id, f"{job_label(job)}: {words}", who)
        conn.commit()
    return jsonify({"success": True})


# ── Customer data sheets (set up in Tools) ───────────────────────────────────
@app.route("/api/custom-sheets")
def api_custom_sheets():
    with DB.connect() as conn:
        CUSTOM.init_schema(conn)
        sheets = CUSTOM.list_sheets(conn)
    built_in = [{"customer": c["customer"], "label": c["label"]} for c in list(DATA_SHEETS.values()) if not c.get("custom")]
    return jsonify({"sheets": sheets, "built_in": built_in})


@app.route("/api/custom-sheets/preview", methods=["POST"])
def api_custom_sheet_preview():
    try:
        return jsonify(CUSTOM.preview(json_body()))
    except CUSTOM.SheetError as e:
        return err(e.args[0])


def _save_sheet(d, who, key=None):
    """A sheet for a joined name would never be picked: jobs use the other name now."""
    name = text_of(d, "customer")
    if NAMES.flat(NAMES.current(name)) != NAMES.flat(name):
        raise CUSTOM.SheetError(f"{name} is joined to {NAMES.current(name)}. Set the sheet up for {NAMES.current(name)}.")
    return CUSTOM.save(d, who=who, key=key)


def _custom_sheet_change(change, message, code=200):
    """Run one change to the customer data sheets and log it under the name that was typed."""
    data = json_body()
    who = (text_of(data, "operator") or actor() or "")[:40] or None
    try:
        sheet = change(data, who)
    except CUSTOM.SheetError as e:
        return err(e.args[0])
    with DB.connect() as conn:
        log_activity(conn, "data_sheet", None, message(sheet), who)
        conn.commit()
    return jsonify({"success": True, "sheet": sheet}), code


@app.route("/api/custom-sheets", methods=["POST"])
def api_custom_sheet_add():
    return _custom_sheet_change(_save_sheet, lambda s: f"{s['customer']} data sheet added", 201)


@app.route("/api/custom-sheets/<key>", methods=["PUT"])
def api_custom_sheet_change(key):
    return _custom_sheet_change(lambda d, who: _save_sheet(d, who, key), lambda s: f"{s['customer']} data sheet changed")


@app.route("/api/custom-sheets/<key>/retire", methods=["POST"])
def api_custom_sheet_retire(key):
    return _custom_sheet_change(lambda d, who: CUSTOM.set_retired(key, d.get("retired", True) is not False, who=who),
                                lambda s: f"{s['customer']} data sheet {'retired' if s['retired'] else 'turned back on'}")


@app.route("/api/custom-sheets/<key>", methods=["DELETE"])
def api_custom_sheet_delete(key):
    return _custom_sheet_change(lambda d, who: {"customer": CUSTOM.delete(key)}, lambda s: f"{s['customer']} data sheet deleted")


# ── Customer names: which ones are the same company (customer_names.py) ──────
def _has_sheet(name):
    """Retired sheets count too: one can be turned back on."""
    return any(NAMES.flat(c["customer"]) == NAMES.flat(name) for c in list(DATA_SHEETS.values()))


@app.route("/api/customer-names")
def api_customer_names():
    """Names that look like the same company, and what people chose before."""
    with DB.connect() as conn:
        counts = CUSTPAGE.names(conn)
        folders = {NAMES.flat(safe_folder_name(n)) for n in [*counts, *CUSTOMERS, *NAMES.lookup()]}     # a name's own job folder is not another name
        others = CUSTOMERS + [f for f in _customer_folders() if NAMES.flat(f) not in folders and not f.startswith("_")]
        return jsonify({"suggestions": NAMES.suggestions(conn, counts, others, _has_sheet), "chosen": NAMES.chosen(conn)})


def _names_change(change, code=200):
    """Run change(conn, data, who, ts), which returns the line for the activity log. One at a time: two people can
    choose at once."""
    data = json_body()
    who = (text_of(data, "operator") or actor() or "")[:40]
    try:
        with DB.connect() as conn:
            conn.execute("BEGIN IMMEDIATE")
            log_activity(conn, "customer", None, change(conn, data, who, now_str()), who)
            conn.commit()
            NAMES.load(conn)
    except NAMES.NameProblem as e:
        return err(str(e), e.status)
    return jsonify({"success": True, "joined_names": NAMES.lookup()}), code


@app.route("/api/customer-names", methods=["POST"])
def api_customer_names_join():
    """{"name", "goes_by"}: use goes_by for name from now on. With "different": true they are not the same customer."""
    def change(conn, d, who, ts):
        name, goes_by = (" ".join(text_of(d, k).split()) for k in ("name", "goes_by"))
        if d.get("different") is True:
            NAMES.keep_apart(conn, name, goes_by, who, ts)
            return f"{name} and {goes_by} marked as different customers"
        known = [*CUSTPAGE.names(conn), *CUSTOMERS, *_customer_folders()]
        NAMES.join(conn, name, goes_by, who, ts, known, _has_sheet)
        return f"Customer name {name} joined to {goes_by}"
    return _names_change(change, 201)


@app.route("/api/customer-names/<int:row_id>/undo", methods=["POST"])
def api_customer_names_undo(row_id):
    def change(conn, d, who, ts):
        r = NAMES.undo(conn, row_id, who, ts)
        return f"{r['name']} is no longer {'joined to' if r['joined'] else 'marked as different from'} {r['goes_by']}"
    return _names_change(change)


@app.route("/api/jobs/<int:job_id>/template", methods=["POST"])
def api_job_template(job_id):
    tid = json_body().get("template_id")
    with DB.connect() as conn:
        job = _load_job(conn, job_id)
    if not job:
        return err("Job not found", 404)
    if not job["folder_path"] or not os.path.isdir(job["folder_path"]):
        return err("The job folder isn't reachable")
    try:
        tid = _int(tid, "Template", required=True)
    except ValueError:
        return err("Choose a template")
    res = copy_template(tid, job["folder_path"], job["job_number"])
    if res.get("error"):
        return err(res["error"])
    with DB.connect() as conn:
        conn.execute("UPDATE jobs SET template_path=?, updated_at=? WHERE id=?",
                     (res["dest_path"], now_str(), job_id))
        READY.reopen(conn, job_id, ["template"])                # even the same template: its file may be a newer one
        log_activity(conn, "template", job_id, f"{job_label(job)}: template {os.path.basename(res['dest_path'])} copied into Print")
        conn.commit()
        JTPL.look_at(conn, _tpl_root(), _load_job(conn, job_id))
    return jsonify({"success": True, "dest_path": res["dest_path"]})


@app.route("/api/jobs/<int:job_id>/template/newest", methods=["POST"])
def api_job_template_newest(job_id):
    """Swap the job's older copy of its template for the one in Master Templates now. The old copy is kept in the job.
    Only before the job starts. A copy that was edited by hand needs edited_ok, so nobody loses those edits unawares."""
    with DB.connect() as conn:
        job = _load_job(conn, job_id)
        if not job:
            return err("Job not found", 404)
        t = JTPL.look_at(conn, _tpl_root(), job)
        if not t:
            return err("This job's template is already the newest, or it can't be compared right now. Reload the job.", 409)
        if JTPL.started(conn, job):
            return err("This job has started with the template it has, so the app won't swap it. To change it anyway, use Add template under Files.", 409)
    if t["edited"] and json_body().get("edited_ok") is not True:
        return err("The job's copy was edited by hand. The new template doesn't have those edits.", 409, edited=True)
    res = copy_template(t["template_id"], job["folder_path"], job["job_number"], old=job["template_path"])
    if res.get("error"):
        return err(res["error"])
    with DB.connect() as conn:
        conn.execute("UPDATE jobs SET template_path=?, updated_at=? WHERE id=?", (res["dest_path"], now_str(), job_id))
        READY.reopen(conn, job_id, ["template"])
        log_activity(conn, "template", job_id, f"{job_label(job)}: swapped in the new {t['name']} template. "
                     f"The old copy{', which was edited by hand,' if t['edited'] else ''} is kept in Print/{JTPL.KEPT}")
        conn.commit()
        JTPL.look_at(conn, _tpl_root(), _load_job(conn, job_id))
    return jsonify({"success": True, "kept": res["kept"]})


@app.route("/api/jobs/<int:job_id>/file/<path:rel>")
def api_job_file(job_id, rel):
    with DB.connect() as conn:
        job = _load_job(conn, job_id)
    if not job or not job["folder_path"]:
        abort(404)
    root = os.path.realpath(job["folder_path"])
    try:
        target = os.path.realpath(inside(job["folder_path"], rel))
    except ValueError:
        abort(404)
    if os.path.commonpath([root, target]) != root or not os.path.isfile(target):
        abort(404)
    return send_file(target, as_attachment=not target.lower().endswith((".html", ".pdf", ".png", ".jpg")))


@app.route("/api/jobs/<int:job_id>/upload", methods=["POST"])
def api_job_upload(job_id):
    """Drop files (proofs, customer art, reports) into the job folder from any PC."""
    sub = request.form.get("folder", "Proof")
    if sub not in ("Proof", "Print", "Data", ""):
        return err("Unknown folder")
    files = request.files.getlist("files")
    if not files:
        return err("Choose at least one file")
    with DB.connect() as conn:
        job = _load_job(conn, job_id)
        if not job or not job["folder_path"] or not os.path.isdir(job["folder_path"]):
            return err("The job folder isn't reachable")
        dest_dir = os.path.join(job["folder_path"], sub)
        os.makedirs(dest_dir, exist_ok=True)
        saved = []
        for f in files:
            name = _safe_name(os.path.basename(f.filename or "").strip())
            if not name:
                continue
            stem, ext = os.path.splitext(name)
            target, n = os.path.join(dest_dir, name), 2
            while os.path.exists(target):          # never overwrite
                target = os.path.join(dest_dir, f"{stem} ({n}){ext}"); n += 1
            f.save(target)
            saved.append(os.path.basename(target))
        if saved:
            log_activity(conn, "upload", job_id,
                         f"{job_label(job)}: added {', '.join(saved[:3])}{' and more' if len(saved) > 3 else ''} to {sub or 'job folder'}")
            conn.execute("UPDATE jobs SET updated_at=? WHERE id=?", (now_str(), job_id))
            if sub == "Proof":
                conn.execute("UPDATE jobs SET proof_status='added' WHERE id=? AND (proof_status IN ('missing','unapproved') "
                             "OR (proof_status IS NULL AND COALESCE(upc,'')=''))", (job_id,))
            conn.commit()
    return jsonify({"success": True, "saved": saved})


_HELPER_VBS = r'''Option Explicit
' Job Manager: opens a job folder from a jobmanager:// link
Dim arg, hexs, p, i, v, roots, r, rr, ok, fso
If WScript.Arguments.Count = 0 Then WScript.Quit
arg = WScript.Arguments(0)
i = InStr(1, arg, "open/", vbTextCompare)
If i = 0 Then WScript.Quit
hexs = Mid(arg, i + 5)
p = ""
For i = 1 To Len(hexs) - 3 Step 4
  v = HexVal(Mid(hexs, i, 4))
  If v < 0 Then Exit For
  p = p & ChrW(v)
Next
roots = Split("__ROOTS__", "|")
ok = False
For Each r In roots
  rr = r
  If Right(rr, 1) <> "\" And Right(rr, 1) <> "/" Then rr = rr & "\"
  If LCase(Left(p, Len(rr))) = LCase(rr) Then ok = True
Next
If InStr(p, "..") > 0 Then ok = False
If Not ok Then
  MsgBox "That folder is outside the job folders:" & vbCrLf & p, 48, "Job Manager"
  WScript.Quit
End If
Set fso = CreateObject("Scripting.FileSystemObject")
If Not fso.FolderExists(p) Then
  MsgBox "Folder not found:" & vbCrLf & p, 48, "Job Manager"
  WScript.Quit
End If
CreateObject("Shell.Application").Explore p
Function HexVal(s)
  Dim k, d
  HexVal = 0
  For k = 1 To Len(s)
    d = InStr("0123456789ABCDEF", UCase(Mid(s, k, 1)))
    If d = 0 Then
      HexVal = -1
      Exit Function
    End If
    HexVal = HexVal * 16 + (d - 1)
  Next
End Function
'''


def _helper_roots() -> list:
    """Folders Open folder may open: the configured job-folder root plus the root every
    existing job folder lives under (layout is root\\customer\\size\\job). This covers
    jobs saved with Z:\\ paths and jobs saved with \\\\server\\share paths."""
    roots = [Z_DRIVE_BASE]
    with DB.connect() as conn:
        paths = [r[0] for r in conn.execute("SELECT folder_path FROM jobs WHERE folder_path IS NOT NULL")]
    seen = {}
    for p in paths:
        parts = re.split(r"[\\/]", p)
        if len(parts) >= 5:
            root = ("\\" if "\\" in p else "/").join(parts[:-3])
            seen[root] = seen.get(root, 0) + 1
    # A root must be shared by several jobs, so one oddly-placed folder can't widen access.
    for root, n in sorted(seen.items(), key=lambda kv: -kv[1]):
        if n >= 5 and root.lower() not in (r.lower() for r in roots):
            roots.append(root)
    return roots[:8]


@app.route("/helper/open-folder-setup.cmd")
def helper_installer():
    """One-time, per-PC setup (no admin rights, no background program): registers a
    jobmanager:// link type so the Open folder button opens Explorer on that PC."""
    roots = "|".join(r.replace('"', '""') for r in _helper_roots())
    vbs = _HELPER_VBS.replace("__ROOTS__", roots)
    def bat_echo(line):
        # cmd.exe: ^-escape special characters outside quotes only; % always doubles.
        out, quoted = [], False
        for ch in line:
            if ch == '"':
                quoted = not quoted
            elif ch == "%":
                ch = "%%"
            elif ch in "^&<>|" and not quoted:
                ch = "^" + ch
            out.append(ch)
        return '>>"%F%" echo(' + "".join(out)
    lines = ["@echo off",
             "echo Setting up Job Manager Open folder for this Windows user...",
             'set "D=%APPDATA%\\JobManager"',
             'if not exist "%D%" mkdir "%D%"',
             'set "F=%D%\\open-folder.vbs"',
             'if exist "%F%" del "%F%"']
    lines += [bat_echo(l) for l in vbs.splitlines()]
    lines += ['reg add "HKCU\\Software\\Classes\\jobmanager" /ve /d "URL:Job Manager folder" /f >nul',
              'reg add "HKCU\\Software\\Classes\\jobmanager" /v "URL Protocol" /d "" /f >nul',
              'reg add "HKCU\\Software\\Classes\\jobmanager\\shell\\open\\command" /ve /d '
              '"wscript.exe \\"%F%\\" \\"%%1\\"" /f >nul',
              "if errorlevel 1 (echo Setup failed. & pause & exit /b 1)",
              "echo.",
              "echo Done. Go back to Job Manager and click Open folder.",
              "echo The browser will ask once whether to open Job Manager links. Tick Always allow.",
              "echo.",
              "echo To remove it later: reg delete HKCU\\Software\\Classes\\jobmanager /f",
              "pause"]
    body = "\r\n".join(lines) + "\r\n"
    return Response(body, mimetype="application/octet-stream",
                    headers={"Content-Disposition": "attachment; filename=JobManager-OpenFolder-setup.cmd"})


# After desktop_icon.FIND_ADDRESS, which leaves the address in $url.
_PRINT_SHORTCUT_PS = r'''$exe = @(
  "${env:ProgramFiles(x86)}\Microsoft\Edge\Application\msedge.exe",
  "$env:ProgramFiles\Microsoft\Edge\Application\msedge.exe",
  "$env:ProgramFiles\Google\Chrome\Application\chrome.exe",
  "${env:ProgramFiles(x86)}\Google\Chrome\Application\chrome.exe",
  "$env:LOCALAPPDATA\Google\Chrome\Application\chrome.exe"
) | Where-Object { Test-Path $_ } | Select-Object -First 1
if (-not $exe) { throw 'Neither Microsoft Edge nor Google Chrome was found on this PC.' }
$dir = Join-Path $dir 'PrintWindow'
New-Item -ItemType Directory -Force -Path $dir | Out-Null
$a = "--user-data-dir=`"$dir`" --kiosk-printing --no-first-run --no-default-browser-check --app=$url"
$lnk = Join-Path $desk 'Job Manager.lnk'
$s = (New-Object -ComObject WScript.Shell).CreateShortcut($lnk)
if ($s.Arguments -match 'launcher\.py') {
  $lnk = Join-Path $desk 'Job Manager Printing.lnk'      # the host PC's own icon starts the app: leave it
  $s = (New-Object -ComObject WScript.Shell).CreateShortcut($lnk)
}
$s.TargetPath = $exe
$s.Arguments = $a
$s.IconLocation = if (Test-Path $ico) { "$ico,0" } else { "$exe,0" }
$s.Description = 'Job Manager: roll tracking sheets print straight to the default printer'
$s.Save()
Remove-Item (Join-Path $desk 'Job Manager.url') -ErrorAction SilentlyContinue      # the plain icon, so there is only one
Write-Host "Shortcut made on the desktop: $lnk"
try {
  $p = (Get-CimInstance Win32_Printer -Filter 'Default=TRUE' | Select-Object -First 1).Name
  if ($p) { Write-Host "Sheets will print to this PC's default printer: $p" }
  else { Write-Host 'This PC has no default printer yet. Set one in Windows Settings, Printers.' }
} catch { }
Start-Process -FilePath $exe -ArgumentList $a
'''


def _setup_address():
    """(the address this PC uses now, the lasting one to try there). On the host PC only the first."""
    host = request.host if re.fullmatch(r"[A-Za-z0-9.\-]+(:\d{1,5})?|\[[0-9A-Fa-f:]+\](:\d{1,5})?", request.host or "") \
        else f"localhost:{PORT}"
    on_host = host.split(":")[0].lower() in ("localhost", "127.0.0.1")
    return f"http://{host}", "" if on_host else APPADDR.lasting(ADDRESS, HOST, PORT)


@app.route("/helper/print-shortcut.cmd")
def helper_print_shortcut():
    """One-time, per-PC setup (no admin rights): a desktop shortcut that opens Job Manager in its own
    Edge (or Chrome) window with silent printing on, so the roll tracking sheet printed when a job is
    created goes straight to this PC's default printer with no print dialog. The window has its own
    browser profile because the silent-printing switch is ignored by a browser that is already open."""
    url, lasting = _setup_address()
    body = ICONS.cmd(ICONS.script(_PRINT_SHORTCUT_PS, url, lasting, "?silentprint=1"),
                     "Making the Job Manager shortcut for this PC (roll sheets print without a dialog)...",
                     ["Done. From now on, open Job Manager with the Job Manager shortcut on the desktop.",
                      "Close other Job Manager tabs. Enter your name once in that window.", "To undo it, delete the shortcut."])
    return Response(body, mimetype="application/octet-stream",
                    headers={"Content-Disposition": "attachment; filename=JobManager-PrintShortcut-setup.cmd"})


@app.route("/helper/desktop-icon.cmd")
def helper_desktop_icon():
    """One-time, per-PC setup: the Job Manager icon on the desktop, opening it in that PC's usual browser."""
    return Response(ICONS.open_cmd(*_setup_address()), mimetype="application/octet-stream",
                    headers={"Content-Disposition": "attachment; filename=JobManager-DesktopIcon-setup.cmd"})


@app.route("/api/jobs/<int:job_id>/open-folder", methods=["POST"])
def api_open_folder(job_id):
    """Opens Explorer only when the browser is on the host PC itself. Everyone
    else gets the path copied instead (the old per-PC agent is gone)."""
    if request.remote_addr not in ("127.0.0.1", "::1"):
        return err("Open folder only works on the host PC", 403)
    with DB.connect() as conn:
        job = _load_job(conn, job_id)
    return _open_folder(job and job["folder_path"])


@app.route("/api/upc/<upc>/range")
def api_upc_range(upc):
    """Can this UPC use `qty` serials from `start`? Lists the earlier ranges it would overlap."""
    v = validate_upc(upc)
    if not v["valid"]:
        return jsonify(v), 400
    try:
        start = _int(request.args.get("start"), "Start serial", required=True)
        qty = _int(request.args.get("qty"), "Quantity", required=True)
    except ValueError as e:
        return jsonify({"error": str(e)}), 400
    return jsonify(SS.range_conflicts(upc, start, qty))


@app.route("/api/upc/<upc>")
def api_upc(upc):
    v = validate_upc(upc)
    if not v["valid"]:
        return jsonify(v)
    h = SS.history(upc)
    rows = h["rows"]
    last = max(rows, key=lambda r: r["end"]) if rows else None
    with DB.connect() as conn:
        prev = conn.execute("""SELECT customer, label_size, inlay_type, lpr, title, part_number, ribbon, epc_filter
        FROM jobs WHERE upc=? ORDER BY id DESC LIMIT 1""", (upc,)).fetchone()
        prev = {**dict(prev), "customer": NAMES.current(prev["customer"])} if prev else None
    proof = None                     # what the approved proof says about the ribbon, for the New Job form
    try:
        p = PROOFS.find(upc, request.args.get("customer"))["proof"]
        if p:
            color = PROOFS.print_color(p)
            want = RIBBON.proof_ribbon(color)
            proof = {"id": p["id"], "print_color": color,
                     "ribbon": want["name"] if want else "", "ribbon_color": want["color"] if want else ""}
    except Exception:
        proof = None
    return jsonify({"valid": True, "next_start": h["next_start"], "is_new": not rows,
                    "default_start": SS.DEFAULT_START, "allocations": h["jobs"],
                    "registry_ok": h["registry_ok"],
                    "last_alloc": ({"job_number": last["job_number"], "end": last["end"],
                                    "date": (last["when"] or "")[:10], "note": last["note"]} if last else None),
                    "last_job": prev, "proof": proof})


# ── Stock list: STK part number -> label size and inlay (stock_parts.py) ───────
@app.route("/api/stock")
def api_stock_list():
    with DB.connect() as conn:
        return jsonify({"parts": STOCK.search(conn, request.args.get("q", ""), request.args.get("status")),
                        "counts": STOCK.counts(conn)})


@app.route("/api/stock/lookup")
def api_stock_lookup():
    with DB.connect() as conn:
        return jsonify(STOCK.lookup(conn, request.args.get("part", "")))


@app.route("/api/stock", methods=["POST"])
def api_stock_add():
    data = json_body()
    try:
        with DB.connect() as conn:
            row = STOCK.add(conn, data, actor())
            log_activity(conn, "stock", None, f"Stock list: added {row['part_number']}"
                         + (f" ({row['label_size']}, {row['inlay']})" if row["status"] == STOCK.REGISTERED
                            else " (waiting for size and inlay)"))
            conn.commit()
    except STOCK.StockError as e:
        return err(str(e), 409 if "already" in str(e) else 400)
    return jsonify({"part": row}), 201


@app.route("/api/stock/<int:pid>", methods=["PATCH"])
def api_stock_edit(pid):
    data = json_body()
    try:
        with DB.connect() as conn:
            row = STOCK.update(conn, pid, data, actor())
            if not row:
                return err("That stock part is no longer on the list.", 404)
            log_activity(conn, "stock", None, f"Stock list: changed {row['part_number']}"
                         f" ({row['label_size'] or 'no size'}, {row['inlay'] or 'no inlay'})")
            conn.commit()
    except STOCK.StockError as e:
        return err(str(e), 409 if "already" in str(e) else 400)
    return jsonify({"part": row})


@app.route("/api/stock/<int:pid>", methods=["DELETE"])
def api_stock_remove(pid):
    with DB.connect() as conn:
        row = STOCK.remove(conn, pid)
        if not row:
            return err("That stock part is no longer on the list.", 404)
        log_activity(conn, "stock", None, f"Stock list: removed {row['part_number']}"
                     f" ({row['label_size'] or 'no size'}, {row['inlay'] or 'no inlay'})")
        conn.commit()
    return jsonify({"removed": row})


@app.route("/api/stock/import", methods=["POST"])
def api_stock_import():
    f = request.files.get("file")
    if not f or not f.filename:
        return err("Choose the stock spreadsheet (.xlsx or .csv).")
    try:
        rows = STOCK.read_rows(f.filename, f.read())
        with DB.connect() as conn:
            res = STOCK.import_rows(conn, rows, actor(), os.path.basename(f.filename))
            if res["added"] or res["filled"]:
                log_activity(conn, "stock", None, f"Stock list: imported {os.path.basename(f.filename)}, "
                             f"{len(res['added'])} added, {len(res['filled'])} filled in")
            conn.commit()
    except STOCK.StockError as e:
        return err(str(e))
    except Exception:                            # a damaged or password-protected workbook
        app.logger.exception("Stock list import failed")
        return err("Couldn't read that file. Check it opens in Excel and isn't password-protected.")
    return jsonify(res)


# ── The Radius schedule next to our jobs (schedule_match.py) ─────────────────────
@app.route("/api/schedule/read", methods=["POST"])
def api_schedule_read():
    """The table in a saved schedule (file) or in copied rows (JSON text), and which column is likely which."""
    f = request.files.get("file")
    try:
        table = SCHEDULE.read_file(f.read(SCHEDULE.MOST_BYTES + 1)) if f else SCHEDULE.read_text(json_body().get("text"))
    except SCHEDULE.ScheduleError as e:
        return err(str(e))
    except Exception:                            # a damaged or password-protected workbook
        app.logger.exception("Schedule could not be read")
        return err("Couldn't read that file. Check it opens in Excel and isn't password-protected.")
    with DB.connect() as conn:
        was = SCHEDULE.saved(conn)
    return jsonify({"table": table, **SCHEDULE.columns(table, was)})


@app.route("/api/schedule/compare", methods=["POST"])
def api_schedule_compare():
    """Compare schedule lines with the jobs. Changes no job; remember keeps the choice of columns for the next file."""
    data = json_body()
    rows, others, given = data.get("rows"), data.get("others") or [], data.get("given") or []
    if not isinstance(rows, list) or not all(isinstance(r, dict) for r in rows) or not isinstance(others, list) or not isinstance(given, list):
        return err("Send the lines of the schedule")
    if len(rows) + len(others) > SCHEDULE.MOST_ROWS:
        return err(f"Compare at most {SCHEDULE.MOST_ROWS:,} rows at a time")
    keep = data.get("remember")
    with DB.connect() as conn:
        out = SCHEDULE.compare(conn, rows, production_qty, others, given)
        if isinstance(keep, dict) and SCHEDULE.save(conn, keep.get("names"), keep.get("only")):
            conn.commit()
    return jsonify(out)


# ── Each customer's items (customer_items.py) ────────────────────────────────
@app.route("/api/customer-items")
def api_customer_items():
    """Every customer with a list. With customer=: that customer's items, or {"list": null} when they have none."""
    with DB.connect() as conn:
        if "customer" in request.args:
            return jsonify({"list": ITEMS.items(conn, request.args["customer"])})
        return jsonify({"lists": ITEMS.lists(conn)})


@app.route("/api/customer-items/read", methods=["POST"])
def api_customer_items_read():
    """The table in a file, or in copied rows (JSON text), and which column is likely which. Saves nothing."""
    f = request.files.get("file")
    try:
        table = TABLE.read_file(f.read(TABLE.MOST_BYTES + 1), ITEMS.FIELDS) if f else TABLE.read_text(json_body().get("text"), ITEMS.FIELDS)
    except TABLE.TableError as e:
        return err(e.args[0])
    except Exception:                            # a damaged or password-protected workbook
        app.logger.exception("A customer's item list could not be read")
        return err("Couldn't read that file. Check it opens in Excel and isn't password-protected.")
    customer = request.form.get("customer") if f else text_of(json_body(), "customer")
    with DB.connect() as conn:
        was = ITEMS.saved_columns(conn, customer)
    return jsonify({"table": table, **TABLE.columns(table, ITEMS.FIELDS, was)})


def _items_rows(data):
    rows = data.get("rows")
    if not isinstance(rows, list) or not rows or not all(isinstance(r, dict) for r in rows):
        raise ITEMS.ItemError("There are no lines under the headings.")
    if len(rows) > TABLE.MOST_ROWS:
        raise ITEMS.ItemError(f"Import at most {TABLE.MOST_ROWS:,} lines at a time.")
    return rows


@app.route("/api/customer-items/check", methods=["POST"])
def api_customer_items_check():
    """What an import would add and change. Saves nothing."""
    data = json_body()
    try:
        with DB.connect() as conn:
            return jsonify(ITEMS.compare(conn, data.get("customer"), _items_rows(data)))
    except ITEMS.ItemError as e:
        return err(e.args[0], e.status)


def _items_change(change, message):
    """Run one change to the customers' items and log it under the name that was typed."""
    data = json_body()
    who = (text_of(data, "operator") or actor() or "")[:40]
    try:
        with DB.connect() as conn:
            conn.execute("BEGIN IMMEDIATE")
            out = change(conn, data, who)
            log_activity(conn, "items", None, message(out), who)
            conn.commit()
    except ITEMS.ItemError as e:
        return err(e.args[0], e.status)
    return jsonify({"success": True, **out})


@app.route("/api/customer-items/import", methods=["POST"])
def api_customer_items_import():
    return _items_change(lambda c, d, who: ITEMS.import_rows(c, d.get("customer"), _items_rows(d), d.get("columns"), text_of(d, "file_name"), who,
                                                             now_str(), d.get("remove_absent") is True),
                         lambda r: f"{r['customer']} item list imported: {r['added']} added, {r['changed']} changed, {r['removed']} removed")


@app.route("/api/customer-items", methods=["POST"])
def api_customer_item_add():
    return _items_change(lambda c, d, who: ITEMS.save_item(c, d, who, now_str()), lambda r: f"{r['customer']} item list: {r['upc']} added")


@app.route("/api/customer-items/<int:item_id>", methods=["PATCH"])
def api_customer_item_change(item_id):
    return _items_change(lambda c, d, who: ITEMS.save_item(c, d, who, now_str(), item_id), lambda r: f"{r['customer']} item list: {r['upc']} changed")


@app.route("/api/customer-items/<int:item_id>", methods=["DELETE"])
def api_customer_item_remove(item_id):
    return _items_change(lambda c, d, who: ITEMS.remove_item(c, item_id, who, now_str()), lambda r: f"{r['customer']} item list: {r['upc']} removed")


@app.route("/api/customer-items", methods=["DELETE"])
def api_customer_items_remove():
    return _items_change(lambda c, d, who: ITEMS.remove_list(c, text_of(d, "customer"), who, now_str()),
                         lambda r: f"{r['customer']} item list removed ({r['items']} items)")


# ── Priority list ─────────────────────────────────────────────────────────────
def _bump_priority(conn):
    conn.execute("INSERT OR REPLACE INTO app_settings (key, value) VALUES ('priority_version', ?)", (now_str(),))


def _renumber_priority(conn):
    ids = [r[0] for r in conn.execute(
        "SELECT id FROM jobs WHERE priority_rank IS NOT NULL AND archived_at IS NULL ORDER BY priority_rank, id")]
    conn.execute("UPDATE jobs SET priority_rank=NULL WHERE archived_at IS NOT NULL")
    for i, jid in enumerate(ids, start=1):
        conn.execute("UPDATE jobs SET priority_rank=? WHERE id=?", (i, jid))


def _add_priority(conn, job, top=False):
    """Put a job that isn't on the priority list at the end of it, or at the top."""
    if top:
        conn.execute("UPDATE jobs SET priority_rank=priority_rank+1 WHERE priority_rank IS NOT NULL")
        conn.execute("UPDATE jobs SET priority_rank=1 WHERE id=?", (job["id"],))
    else:
        last = conn.execute("SELECT COALESCE(MAX(priority_rank), 0) FROM jobs WHERE archived_at IS NULL").fetchone()[0]
        conn.execute("UPDATE jobs SET priority_rank=? WHERE id=?", (last + 1, job["id"]))
    _renumber_priority(conn)
    rank = conn.execute("SELECT priority_rank FROM jobs WHERE id=?", (job["id"],)).fetchone()[0]
    log_activity(conn, "priority", job["id"], f"{job_label(job)} added to priority list at #{rank}")


@app.route("/api/priority")
def api_priority():
    with DB.connect() as conn:
        rows = [dict(r) for r in conn.execute(f"""SELECT j.id, j.job_number, j.job_ticket, j.customer, j.title,
        j.status, j.due_date, j.priority_rank, {ROLL_SUMMARY} FROM jobs j
        WHERE j.priority_rank IS NOT NULL AND j.archived_at IS NULL ORDER BY j.priority_rank""")]
    return jsonify({"jobs": rows})


@app.route("/api/priority", methods=["POST"])
def api_priority_change():
    """{action: add | remove | order, job_id, ids: [...]}"""
    data = json_body()
    action, jid = data.get("action"), data.get("job_id")
    with DB.connect() as conn:
        if action in ("add", "remove"):
            job = _load_job(conn, row_id(jid) or 0)
            if not job:
                return err("Job not found", 404)
            if action == "add":
                if job["archived_at"]:
                    return err("Archived jobs can't be prioritized")
                if job["priority_rank"] is None:
                    _add_priority(conn, job, top=data.get("position") == "top")
            else:
                conn.execute("UPDATE jobs SET priority_rank=NULL WHERE id=?", (job["id"],))
                _renumber_priority(conn)
                log_activity(conn, "priority", job["id"], f"{job_label(job)} removed from priority list")
        elif action == "order":
            sent = data.get("ids")
            ids = [row_id(i) for i in sent] if isinstance(sent, list) else [None]
            if None in ids:
                return err("The new order couldn't be read. Reload the page and try again.")
            current = [r[0] for r in conn.execute(
                "SELECT id FROM jobs WHERE priority_rank IS NOT NULL AND archived_at IS NULL ORDER BY priority_rank, id")]
            ids = [i for i in dict.fromkeys(ids) if i in current]
            ids += [i for i in current if i not in ids]          # jobs the page didn't send keep their order
            for rank, i in enumerate(ids, start=1):
                conn.execute("UPDATE jobs SET priority_rank=? WHERE id=?", (rank, i))
            moved = row_id(data.get("moved_id"))
            if moved in current:
                job = _load_job(conn, moved)
                log_activity(conn, "priority", job["id"], f"{job_label(job)} moved to #{ids.index(moved) + 1} in priority")
        else:
            return err("Unknown action")
        _bump_priority(conn)
        conn.commit()
    return api_priority()


@app.route("/api/priority/together")
def api_priority_together():
    """Open jobs that use the same ribbon, label size and inlay and could sit next to each other in Priority.
    ?skip=1,2 leaves those jobs out."""
    skip = {int(i) for i in request.args.get("skip", "").split(",") if re.fullmatch(r"[0-9]{1,15}", i)}
    with DB.connect() as conn:
        found = TOGETHER.offers(conn, datetime.now(), skip)
    return jsonify({"groups": [{k: v for k, v in o.items() if k != "order"} for o in found]})


@app.route("/api/priority/together", methods=["POST"])
def api_priority_put_together():
    """{ids: [...], skip: [...]}: the jobs of one group from the list above, and the ones left out of it."""
    data = json_body()
    ids, skip = data.get("ids"), data.get("skip") or []
    if not ids or not all(isinstance(v, list) and all(type(i) is int for i in v) for v in (ids, skip)):
        return err("Choose which jobs to put together")
    with DB.connect() as conn:
        conn.execute("BEGIN IMMEDIATE")                      # two PCs pressing at once: the second sees the first one's order
        done = TOGETHER.put(conn, ids, datetime.now(), skip)
        if not done:
            return err("These jobs or the priority list changed just now, so nothing was moved. Look at the list again.", 409)
        for j in done["jobs"]:
            if j["rank"] != j["new_rank"]:
                job = _load_job(conn, j["id"])
                log_activity(conn, "priority", job["id"], f"{job_label(job)} put at #{j['new_rank']} in priority to run with the same "
                                                          f"ribbon, label size and inlay")
        _bump_priority(conn)
        conn.commit()
    return api_priority()


# ══════════════════════════════════════════════════════════════════════════════
# BarTender templates
# ══════════════════════════════════════════════════════════════════════════════
def _find_in_master(file_name):
    """Look for a template by file name in the Master Templates folder."""
    root = get_settings()["btw_template_dir"]
    if not os.path.isdir(root):
        return None
    direct = os.path.join(root, file_name)
    if os.path.isfile(direct):
        return direct
    for dirpath, _dirs, files in os.walk(root):
        for f in files:
            if f.lower() == file_name.lower():
                return os.path.join(dirpath, f)
    return None


def copy_template(tid, job_dir, job_number, old=None):
    """Copy a Master Template into the job's Print folder as '<JOB-####> - <name>.btw'.
    If the indexed path is stale, the file is looked up again in Master Templates.
    The copy is checked against the original before it counts. A different file it would overwrite, and old (the copy it
    takes the place of), are kept in Print/_Previous versions."""
    with DB.connect() as conn:
        row = conn.execute("SELECT file_path FROM btw_templates WHERE id=?", (tid,)).fetchone()
    if not row:
        return {"error": "Template not found"}
    src = row["file_path"]
    if not os.path.isfile(src):
        name = re.split(r"[\\/]", src)[-1]
        found = _find_in_master(name)          # walks Master Templates: no connection held open meanwhile
        if not found:
            return {"error": f"Template not found in Master Templates: {name}"}
        with DB.connect() as conn:
            conn.execute("UPDATE btw_templates SET file_path=?, active=1, updated_at=? WHERE id=?", (found, now_str(), tid))
            conn.commit()
        src = found
    dest = os.path.join(job_dir, "Print", f"{job_number} - {os.path.basename(src)}")
    try:
        kept = JTPL.put(src, dest, old)
    except PermissionError:
        return {"error": "The job's template can't be written right now. If it is open in BarTender, close it and try again."}
    except ValueError:
        return {"error": "The copied template didn't match the original; nothing was kept. Try again."}
    except OSError as e:
        print(f"  [TPL] copying a template failed: {e}")
        return {"error": "The template couldn't be copied. Check that the job folder and Master Templates can be reached and the drive isn't full."}
    return {"dest_path": dest, "source": src, "kept": kept}


# ── Template matching ─────────────────────────────────────────────────────────
# Master Templates are named "<Customer>_<UPC or NoUPC>_<label size>.btw" (the team's naming), "<Customer> - <UPC>.btw" or
# "<Customer> - <size / description>.btw". The UPC decides; customer, size, part #
# and what was used last time for this UPC break ties and cover the rest.
# A template named on the customer's item list (customer_items.py) comes before all of these.
_GENERIC = {"label", "labels", "products", "product", "master", "file", "inc", "llc", "co",
            "corp", "company", "the", "group", "solutions", "systems", "system", "tech", "and"}


def _norm(t):
    return re.sub(r"[^a-z0-9]", "", (t or "").lower())


def _tokens(t):
    return {w for w in re.findall(r"[a-z0-9]+", (t or "").lower()) if len(w) >= 3 and w not in _GENERIC}


def _sizes(text):
    """All 'W x H' sizes in a string, as sorted float pairs."""
    out, nums, i = [], list(re.finditer(r"[\d.]+", text or "")), 0    # numbers first: no backtracking regex
    while i + 1 < len(nums):
        a, b = nums[i], nums[i + 1]
        if text[a.end():b.start()].strip() in ("x", "X", "×"):
            try:
                out.append(tuple(sorted((float(a.group()), float(b.group())))))
                i += 2
                continue
            except ValueError:
                pass
        i += 1
    return out


def _upc_forms(upc):
    """12-digit UPC plus the forms it shows up as in file names. A 14-digit GTIN has only one."""
    if len(upc) == 14:
        return {"exact": [upc], "variant": []}
    return {"exact": [upc], "variant": list({upc.lstrip("0"), "0" + upc, "00" + upc} - {upc, ""})}


def match_templates(upc="", customer="", label_size="", part_number="", limit=8):
    upc, part_number = (upc or "").strip(), (part_number or "").strip()
    called = NAMES.spellings(customer) if (customer or "").strip() else []       # files are still named after a joined name
    c_norms, c_tok = {_norm(n) for n in called} - {""}, set().union(*map(_tokens, called))
    with DB.connect() as conn:
        rows = [dict(r) for r in conn.execute("SELECT id, name, file_path FROM btw_templates WHERE active=1")]
        listed = (ITEMS.find(conn, customer, upc) if upc else None) or {}      # the template the customer's item list names
        named = ITEMS.stem(listed.get("template"))
        used_upc, used_cust = {}, {}
        if upc or customer:
            for r in conn.execute("""SELECT upc, customer, template_path FROM jobs
                                 WHERE template_path IS NOT NULL ORDER BY id DESC"""):
                base = re.split(r"[\\/]", r["template_path"])[-1]
                base = base.split(" - ", 1)[1] if base.startswith("JOB-") and " - " in base else base
                if upc and r["upc"] == upc:
                    used_upc[base.lower()] = used_upc.get(base.lower(), 0) + 1
                if _norm(r["customer"]) in c_norms:
                    used_cust[base.lower()] = used_cust.get(base.lower(), 0) + 1

    forms = _upc_forms(upc) if re.fullmatch(r"\d{12}|\d{14}", upc) else {"exact": [], "variant": []}
    sizes = _sizes(label_size)
    out = []
    for t in rows:
        fname = re.split(r"[\\/]", t["file_path"])[-1]
        stem = fname[:-4] if fname.lower().endswith(".btw") else fname
        t_cust = TGROUPS.underscore(stem) or stem.split(" - ", 1)[0]     # "Customer_UPC_Size" or "Customer - UPC"
        digits = set(re.findall(r"\d{11,14}", stem))
        score, why = 0, []
        if any(f in digits for f in forms["exact"]):
            score += 200; why.append("UPC")
        elif any(f in digits for f in forms["variant"]):
            score += 180; why.append("UPC (other format)")
        elif digits and forms["exact"]:
            score -= 40                 # a template for a different UPC
        if used_upc.get(fname.lower()):
            score += 150; why.append("Used before for this UPC")
        tc = _norm(t_cust)
        if tc and any(tc in c or c in tc for c in c_norms):
            score += 40; why.append("Customer")
        elif c_tok and c_tok & _tokens(t_cust + " " + t["name"]):
            score += 20; why.append("Customer (partial)")
        if sizes and any(abs(a[0] - b[0]) <= 0.03 and abs(a[1] - b[1]) <= 0.03
                         for a in sizes for b in _sizes(stem)):
            score += 30; why.append("Label size")
        if len(part_number) >= 4 and _norm(part_number) in _norm(stem):
            score += 60; why.append("Item code")
        if "customer" in " ".join(why).lower():
            if used_cust.get(fname.lower()):
                score += 15; why.append("Used before for this customer")
            if "master file" in stem.lower():
                score += 5
        if named and stem.strip().lower() == named:
            score += 400; why.insert(0, "Item list")
        if score >= 20 and why:
            out.append({"id": t["id"], "name": t["name"], "file_path": t["file_path"],
                        "file_name": fname, "score": score, "reasons": why})
    out.sort(key=lambda r: (-r["score"], r["file_name"].lower()))
    seen, uniq = {}, []
    for r in out:                       # same file listed twice (old and new path): keep one
        k = r["file_name"].lower()
        if k in seen:
            if not os.path.isfile(seen[k]["file_path"]) and os.path.isfile(r["file_path"]):
                seen[k].update(id=r["id"], file_path=r["file_path"], name=r["name"])
            continue
        seen[k] = r; uniq.append(r)
    out = _prefer_newest(uniq)[:limit]

    settings, mine = get_settings(), PICS.added()
    for r in out:
        r["has_thumb"] = bool(PICS.find(settings, r["id"], r["file_path"], mine))

    auto, confidence, ambiguous = None, None, False
    if out:
        top = out[0]
        tied = len(out) > 1 and out[1]["score"] == top["score"]
        if top["score"] >= 150:
            confidence = "list" if "Item list" in top["reasons"] else "upc" if top["reasons"][0].startswith("UPC") else "history"
            ambiguous = tied
            auto = None if tied else top["id"]
        elif top["score"] >= 70 and not tied:
            confidence, auto = "guess", top["id"]
    return {"candidates": out, "auto_id": auto, "confidence": confidence, "ambiguous": ambiguous}


def _prefer_newest(cands):
    """An older version never ranks above the newest file of the same label: it drops just below it, and the newest is
    added when the matching didn't list it. Each candidate gets "newer": that newest file, or None."""
    if not cands:
        return cands
    with DB.connect() as conn:
        every = _tpl_index(conn)
        who = _tpl_who(conn, every)
    groups, by_id = TGROUPS.by_label(every, who), {r["id"]: r for r in every}
    listed = {c["id"]: c for c in cands}
    for c in list(cands):
        n = TGROUPS.newer(by_id[c["id"]], groups, os.path.isfile, who) if c["id"] in by_id else None
        c["newer"] = _tpl_newer_public(n)
        if not n:
            continue
        top = listed.get(n["id"])
        if not top:
            top = listed[n["id"]] = {"id": n["id"], "name": n["name"], "file_path": n["file_path"], "score": c["score"],
                                     "file_name": re.split(r"[\\/]", n["file_path"])[-1], "newer": None,
                                     "reasons": [w for w in c["reasons"] if not w.startswith("Used before")]}
            cands.append(top)
        if "Newest file" not in top["reasons"]:
            top["reasons"] = top["reasons"] + ["Newest file"]
        top["score"] = max(top["score"], c["score"])
        c["reasons"] = ["Older version"] + c["reasons"]
    for c in cands:                                          # after every score is final
        if c["newer"]:
            c["score"] = min(c["score"], listed[c["newer"]["id"]]["score"] - 1)
    cands.sort(key=lambda r: (-r["score"], r["file_name"].lower()))
    return cands


_last_sync = {"t": 0.0}


def match_templates_fresh(upc="", customer="", label_size="", part_number=""):
    """match_templates, but if the UPC isn't in the index yet, rescan Master Templates
    (at most once a minute) so a template saved there minutes ago is still found."""
    m = match_templates(upc, customer, label_size, part_number)
    upc_hit = any(r.startswith("UPC") for c in m["candidates"] for r in c["reasons"])
    if re.fullmatch(r"\d{12}|\d{14}", upc or "") and not upc_hit and time.time() - _last_sync["t"] > 60:
        _last_sync["t"] = time.time()
        try:
            r = sync_templates()
            if r.get("added") or r.get("repointed"):
                m = match_templates(upc, customer, label_size, part_number)
        except Exception:
            pass
    return m


@app.route("/api/templates/match")
def api_templates_match():
    a = request.args
    return jsonify(match_templates_fresh(a.get("upc", ""), a.get("customer", ""),
                                         a.get("label_size", ""), a.get("part_number", "")))


# ── Template library: browse, view and change the Master Templates files ───────
# Nothing here deletes a template for good. A replaced file is kept in "_Previous versions"
# and a removed one is moved to "_Removed", both inside the Master Templates folder.
TPL_RESERVED = {"_Removed", "_Previous versions"}
_BAD_CHARS = re.compile(r'[<>:"/\\|?*\x00-\x1f]')
TPL_MAX_BYTES = 200 * 1024 * 1024


def _tpl_root():
    return os.path.normpath(get_settings()["btw_template_dir"])


def _same(p):
    return os.path.normcase(os.path.realpath(p))


def _inside(root, p):
    r, q = _same(root), _same(p)
    return q == r or q.startswith(r + os.sep)


def _tpl_rel_dir(root, file_path):
    """Folder of a template relative to Master Templates, with '/' separators ('' = top level)."""
    try:
        rel = os.path.relpath(os.path.dirname(file_path), root)
    except ValueError:
        return ""
    return "" if rel in (".", "") or rel.startswith("..") else rel.replace("\\", "/")


def _tpl_stat_update(conn, path):
    """Save a template's size and date. The row is found by the path it was saved with: on Windows the real path of a
    file on Z: starts with \\\\server, which would match nothing."""
    root = os.path.realpath(_tpl_root())
    real = os.path.realpath(path)
    if not real.startswith(root.rstrip(os.sep) + os.sep):
        return
    try:
        st = os.stat(real)
    except OSError:
        return
    conn.execute("UPDATE btw_templates SET file_size=?, file_mtime=? WHERE file_path=?",
                 (st.st_size, datetime.fromtimestamp(st.st_mtime).strftime("%Y-%m-%d %H:%M"), path))


def _clean_name(name):
    """A template file name without '.btw'. Returns (stem, error)."""
    stem = re.sub(r"\.btw$", "", (name or "").strip(), flags=re.I).strip()
    if not stem:
        return None, "Type a name"
    if _BAD_CHARS.search(stem) or stem.endswith("."):
        return None, 'A name can\'t contain  < > : " / \\ | ? *  or end with a dot'
    if len(stem) > 150:
        return None, "That name is too long"
    return stem, None


def _clean_folder(rel):
    """Validated folder parts for a path under Master Templates. Returns (parts, error)."""
    parts = [p.strip() for p in re.split(r"[\\/]+", rel or "") if p.strip()]
    for p in parts:
        if p in (".", "..") or _BAD_CHARS.search(p) or p.endswith(".") or p in TPL_RESERVED:
            return None, f'"{p}" can\'t be used as a folder name'
    if len(parts) > 4:
        return None, "Folders can go four levels deep at most"
    return parts, None


def _unique_path(path):
    base, ext = os.path.splitext(path)
    n, cand = 2, path
    while os.path.exists(cand):
        cand = f"{base} ({n}){ext}"; n += 1
    return cand


def _tpl_get(tid):
    with DB.connect() as conn:
        row = conn.execute("SELECT * FROM btw_templates WHERE id=? AND active=1", (tid,)).fetchone()
    return dict(row) if row else None


def _tpl_used_counts(conn):
    """How many jobs got a copy of each template, keyed by the template's lower-case file name.
    A job's copy is '<JOB-####> - <template name>.btw'."""
    used = {}
    for r in conn.execute("SELECT template_path FROM jobs WHERE template_path IS NOT NULL AND template_path != ''"):
        base = re.split(r"[\\/]", r["template_path"])[-1]
        m = re.match(r"^JOB-\d+ - (.+)$", base, re.I)
        key = (m.group(1) if m else base).lower()
        used[key] = used.get(key, 0) + 1
    return used


def _tpl_public(r, root, pics, used):
    base = os.path.basename(r["file_path"])
    return {"id": r["id"], "name": r["name"], "file_name": base, "file_path": r["file_path"],
            "folder": _tpl_rel_dir(root, r["file_path"]), "size": r.get("file_size"),
            "modified": r.get("file_mtime"), "has_thumb": bool(PICS.find(pics[0], r["id"], r["file_path"], pics[1])),
            "used": used.get(base.lower(), 0)}


def _tpl_index(conn):
    """Every template with its folder: what template_groups works from."""
    root = _tpl_root()
    return [dict(r, folder=_tpl_rel_dir(root, r["file_path"])) for r in
            conn.execute("SELECT id, name, file_path, file_mtime FROM btw_templates WHERE active=1")]


def _tpl_who(conn, rows):
    """template_groups.Who for these templates: known customers (the starter list, job history and the customer job
    folders on Z:), and what the jobs that used a template, a job number or a UPC say."""
    used, jobs, upcs = {}, {}, {}
    for r in conn.execute("SELECT job_number, customer, upc, template_path FROM jobs WHERE customer IS NOT NULL "
                          "AND customer != '' ORDER BY id"):
        jobs[(r["job_number"] or "").upper()] = r["customer"]
        if r["upc"]:
            upcs.setdefault(r["upc"], {}).setdefault(r["customer"], 0)
            upcs[r["upc"]][r["customer"]] += 1
        if r["template_path"]:
            base = re.split(r"[\\/]", r["template_path"])[-1]
            m = re.match(r"^JOB-\d+ - (.+)$", base, re.I)
            k = (m.group(1) if m else base).lower()
            used.setdefault(k, {}).setdefault(r["customer"], 0)
            used[k][r["customer"]] += 1
    most = lambda d: {k: max(v.items(), key=lambda kv: kv[1])[0] for k, v in d.items()}
    known = CUSTOMERS + [r[0] for r in conn.execute("SELECT DISTINCT customer FROM jobs") if r[0]] + _customer_folders()
    return TGROUPS.Who(known=known, used=most(used), jobs=jobs, upcs=most(upcs), names=[r["name"] for r in rows])


def _tpl_newer_public(r):
    return {"id": r["id"], "name": r["name"], "modified": r["file_mtime"], "folder": r["folder"]} if r else None


def _tpl_with_versions(items):
    """Read the size and date of these templates from disk, so an edit made minutes ago counts, then add "missing",
    "customer" and "newer" to each."""
    changed = []
    for t in items:
        try:
            st = os.stat(t["file_path"])
        except OSError:
            t["missing"] = True
            continue
        t["missing"] = False
        now = (st.st_size, datetime.fromtimestamp(st.st_mtime).strftime("%Y-%m-%d %H:%M"))
        if now != (t["size"], t["modified"]):
            t["size"], t["modified"] = now
            changed.append((*now, t["id"]))
    with DB.connect() as conn:
        if changed:
            conn.executemany("UPDATE btw_templates SET file_size=?, file_mtime=? WHERE id=?", changed)
            conn.commit()
        every = _tpl_index(conn)
        who = _tpl_who(conn, every)
    groups, by_id = TGROUPS.by_label(every, who), {r["id"]: r for r in every}
    for t in items:
        row = by_id.get(t["id"])
        t["customer"] = NAMES.current(who(t["name"], t["folder"], t["file_name"]))
        t["newer"] = _tpl_newer_public(TGROUPS.newer(row, groups, os.path.isfile, who)) if row else None
    return items


def _pics():
    return get_settings(), PICS.added()


@app.route("/api/templates")
def api_templates():
    """List templates. With no `per` it returns the first 40 matches (the job-picker's shape);
    with `per` it pages. `folder` limits to a folder and its subfolders ('.' = top level only),
    `customer` to one customer."""
    a = request.args
    q = a.get("q", "").strip()
    folder = a.get("folder")
    customer = TGROUPS.key(NAMES.current(a.get("customer")))
    sort = a.get("sort") if a.get("sort") in ("name", "modified", "size", "used") else "name"
    desc = a.get("dir") == "desc"
    sql, params = "SELECT * FROM btw_templates WHERE active=1", []
    for w in re.split(r"[\s\-_]+", q):
        if w:
            sql += " AND (name || ' ' || file_path) LIKE ?"; params.append(f"%{w}%")
    root = _tpl_root()
    with DB.connect() as conn:
        rows = [dict(r) for r in conn.execute(sql, params)]
        total = conn.execute("SELECT COUNT(*) FROM btw_templates WHERE active=1").fetchone()[0]
        used = _tpl_used_counts(conn)
        who = _tpl_who(conn, _tpl_index(conn)) if customer else None
    pics = _pics()
    items = [_tpl_public(r, root, pics, used) for r in rows]
    if customer:
        items = [t for t in items if TGROUPS.key(NAMES.current(who(t["name"], t["folder"], t["file_name"]))) == customer]
    if folder is not None:
        if folder == ".":
            items = [t for t in items if t["folder"] == ""]
        else:
            f = folder.strip("/")
            items = [t for t in items if t["folder"] == f or t["folder"].startswith(f + "/")]
    keys = {"name": lambda t: t["name"].lower(), "modified": lambda t: t["modified"] or "",
            "size": lambda t: t["size"] or 0, "used": lambda t: t["used"]}
    items.sort(key=keys["name"])                          # ties fall back to name order
    if sort != "name" or desc:
        items.sort(key=keys[sort], reverse=desc)
    matched = len(items)
    try:
        per = max(1, min(200, int(a.get("per") or 0))) if a.get("per") else 40
        page = max(1, int(a.get("page") or 1))
    except ValueError:
        per, page = 40, 1
    pages = max(1, -(-matched // per))
    page = min(page, pages)
    items = items[(page - 1) * per: page * per]
    _tpl_with_versions(items)
    return jsonify({"templates": items, "total": total, "matched": matched, "page": page, "pages": pages, "per": per})


@app.route("/api/templates/customers")
def api_template_customers():
    root = _tpl_root()
    with DB.connect() as conn:
        rows = _tpl_index(conn)
        who = _tpl_who(conn, rows)
    return jsonify({"root": root, "root_ok": os.path.isdir(root), "total": len(rows),
                    "customers": TGROUPS.customers(rows, who, NAMES.current)})


@app.route("/api/templates/folders")
def api_template_folders():
    root = _tpl_root()
    with DB.connect() as conn:
        paths = [r["file_path"] for r in conn.execute("SELECT file_path FROM btw_templates WHERE active=1")]
    direct = {}
    for p in paths:
        d = _tpl_rel_dir(root, p)
        direct[d] = direct.get(d, 0) + 1
    dirs = {d for d in direct if d}

    def scan(base, rel, depth):
        if depth > 4:
            return
        try:
            with os.scandir(base) as it:
                for e in it:
                    if e.is_dir() and e.name not in TPL_RESERVED:
                        r = f"{rel}/{e.name}" if rel else e.name
                        dirs.add(r); scan(e.path, r, depth + 1)
        except OSError:
            pass
    root_ok = os.path.isdir(root)
    if root_ok:
        scan(root, "", 1)
    for d in list(dirs):                                  # every ancestor of a folder is a folder too
        parts = d.split("/")
        for i in range(1, len(parts)):
            dirs.add("/".join(parts[:i]))
    out = []
    for d in sorted(dirs, key=str.lower):
        n = sum(c for k, c in direct.items() if k == d or k.startswith(d + "/"))
        out.append({"path": d, "name": d.split("/")[-1], "depth": d.count("/"), "count": n})
    return jsonify({"root": root, "root_ok": root_ok, "total": len(paths), "top": direct.get("", 0), "folders": out})


@app.route("/api/templates/<int:tid>")
def api_template_detail(tid):
    row = _tpl_get(tid)
    if not row:
        return err("Template not found", 404)
    root = _tpl_root()
    with DB.connect() as conn:
        used = _tpl_used_counts(conn)
        base = os.path.basename(row["file_path"])
        jobs = [dict(r) for r in conn.execute(
            """SELECT id, job_number, job_ticket, customer, status FROM jobs
           WHERE template_path IS NOT NULL AND lower(template_path) LIKE ? ORDER BY id DESC LIMIT 8""",
            (f"%- {base.lower()}",))]
    t = _tpl_public(row, root, _pics(), used)
    _tpl_with_versions([t])
    t["picture"] = _picture(row)
    pic = PICS.find(get_settings(), tid, row["file_path"])
    t["picture_date"] = datetime.fromtimestamp(os.path.getmtime(pic)).strftime("%Y-%m-%d %H:%M") if pic else None
    t["jobs"] = jobs
    t["old_jobs"] = _tpl_old_jobs(tid)
    t["versions"] = _tpl_versions(root, os.path.splitext(base)[0])
    t["added_picture"] = bool(_added_pictures(tid))
    t["same_label"] = _tpl_same_label(root, tid)
    return jsonify(t)


def _tpl_old_jobs(tid):
    """The open jobs that still have an older copy of this template."""
    with DB.connect() as conn:
        rows = [(_load_job(conn, i), t) for i, t in sorted(JTPL.found().items()) if t["template_id"] == tid]
        return [{"id": j["id"], "ticket": j["job_ticket"] or j["job_number"], "customer": j["customer"], "started": JTPL.started(conn, j),
                 "edited": t["edited"]} for j, t in rows if j and JTPL.for_job(j)]


def _tpl_same_label(root, tid):
    """The other files for this template's label, newest first."""
    with DB.connect() as conn:
        rows = [dict(r, folder=_tpl_rel_dir(root, r["file_path"])) for r in
                conn.execute("SELECT id, name, file_path, file_mtime FROM btw_templates WHERE active=1")]
        who = _tpl_who(conn, rows)
    group = next((g for g in TGROUPS.by_label(rows, who).values() if any(r["id"] == tid for r in g)), [])
    return [{"id": r["id"], "name": r["name"], "folder": r["folder"], "modified": r["file_mtime"]}
            for r in group if r["id"] != tid and os.path.isfile(r["file_path"])]


def _added_pictures(tid):
    """The picture files people added to this template on the Templates page."""
    try:
        return [os.path.join(THUMBNAIL_DIR, f) for f in os.listdir(THUMBNAIL_DIR) if os.path.splitext(f)[0] == str(tid)]
    except OSError:
        return []


def _tpl_versions(root, stem):
    d = os.path.join(root, "_Previous versions")
    out = []
    try:
        for f in os.listdir(d):
            if f.startswith(stem + " (replaced ") and f.lower().endswith(".btw"):
                st = os.stat(os.path.join(d, f))
                out.append({"file": f, "size": st.st_size,
                            "modified": datetime.fromtimestamp(st.st_mtime).strftime("%Y-%m-%d %H:%M")})
    except OSError:
        pass
    return sorted(out, key=lambda v: v["file"], reverse=True)


def _tpl_log(conn, msg):
    log_activity(conn, "template", None, msg)


def _tpl_register(conn, path):
    ts = now_str()
    cur = conn.execute("INSERT INTO btw_templates (name, file_path, active, created_at, updated_at) VALUES (?,?,1,?,?)",
                       (os.path.splitext(os.path.basename(path))[0], path, ts, ts))
    _tpl_stat_update(conn, path)
    return cur.lastrowid


def _tpl_save_upload(f, dest):
    """Write an uploaded .btw to dest through a temp file, so a failed upload never leaves half a template."""
    data = f.read()
    if not data:
        return "That file is empty"
    if len(data) > TPL_MAX_BYTES:
        return "That file is larger than 200 MB"
    try:
        dest = inside(_tpl_root(), dest)
    except ValueError:
        return "That folder is outside Master Templates"
    tmp = dest + ".uploading"
    try:
        with open(tmp, "wb") as fh:
            fh.write(data)
        os.replace(tmp, dest)
    except OSError as e:
        try: os.remove(tmp)
        except OSError: pass
        return str(e)
    return None


@app.route("/api/templates/<int:tid>/rename", methods=["POST"])
def api_template_rename(tid):
    row = _tpl_get(tid)
    if not row:
        return err("Template not found", 404)
    stem, bad = _clean_name(json_body().get("name"))
    if bad:
        return err(bad)
    root = _tpl_root()
    try:
        old = inside(root, row["file_path"])
        new = inside(root, os.path.join(os.path.dirname(old), stem + ".btw"))
    except ValueError:
        return err("That template is outside Master Templates")
    if _same(new) == _same(old):
        return jsonify({"success": True})
    if os.path.exists(new):
        return err(f'A template called "{stem}" is already in that folder')
    if not os.path.isfile(old):
        return err("The file isn't on disk any more. Rescan Master Templates.")
    try:
        os.rename(old, new)
    except OSError as e:
        return err(str(e))
    old_stem = os.path.splitext(os.path.basename(old))[0]
    prev = os.path.realpath(os.path.join(root, "_Previous versions"))
    left = 0
    for v in _tpl_versions(root, old_stem):               # keep the version history with the template
        src = os.path.realpath(os.path.join(prev, v["file"]))
        dst = os.path.realpath(os.path.join(prev, stem + v["file"][len(old_stem):]))
        if src.startswith(prev + os.sep) and dst.startswith(prev + os.sep):
            try:
                os.rename(src, dst)
            except OSError:                               # the template itself is renamed: that is saved either way
                left += 1
    with DB.connect() as conn:
        conn.execute("UPDATE btw_templates SET name=?, file_path=?, updated_at=? WHERE id=?", (stem, new, now_str(), tid))
        _tpl_log(conn, f'Template renamed: "{os.path.basename(old)}" to "{stem}.btw"')
        conn.commit()
    return jsonify({"success": True, "warning": f"{left} previous version{'s' if left > 1 else ''} couldn't be renamed, so "
                    f"{'they stay' if left > 1 else 'it stays'} under the old name in _Previous versions." if left else None})


@app.route("/api/templates/<int:tid>/move", methods=["POST"])
def api_template_move(tid):
    row = _tpl_get(tid)
    if not row:
        return err("Template not found", 404)
    root = _tpl_root()
    parts, bad = _clean_folder(json_body().get("folder"))
    if bad:
        return err(bad)
    dest_dir = os.path.join(root, *parts)
    old = row["file_path"]
    new = os.path.join(dest_dir, os.path.basename(old))
    if not _inside(root, new):
        return err("That folder is outside Master Templates")
    if _same(new) == _same(old):
        return jsonify({"success": True})
    if os.path.exists(new):
        return err("A template with that name is already in that folder")
    if not os.path.isfile(old):
        return err("The file isn't on disk any more. Rescan Master Templates.")
    try:
        os.makedirs(dest_dir, exist_ok=True)
        shutil.move(old, new)
    except OSError as e:
        return err(str(e))
    with DB.connect() as conn:
        conn.execute("UPDATE btw_templates SET file_path=?, updated_at=? WHERE id=?", (new, now_str(), tid))
        _tpl_log(conn, f'Template "{os.path.basename(old)}" moved to {"/".join(parts) or "the top level"}')
        conn.commit()
    return jsonify({"success": True})


@app.route("/api/templates/<int:tid>/duplicate", methods=["POST"])
def api_template_duplicate(tid):
    row = _tpl_get(tid)
    if not row or not os.path.isfile(row["file_path"]):
        return err("Template file not found", 404)
    stem, bad = _clean_name(json_body().get("name") or
                            os.path.splitext(os.path.basename(row["file_path"]))[0] + " copy")
    if bad:
        return err(bad)
    try:
        src = inside(_tpl_root(), row["file_path"])
        new = inside(_tpl_root(), os.path.join(os.path.dirname(src), stem + ".btw"))
    except ValueError:
        return err("That template is outside Master Templates")
    if os.path.exists(new):
        return err(f'A template called "{stem}" is already in that folder')
    if not (src.startswith(os.path.normpath(os.path.abspath(_tpl_root())) + os.sep)
            and new.startswith(os.path.normpath(os.path.abspath(_tpl_root())) + os.sep)):
        return err("That template is outside Master Templates")
    try:
        shutil.copy2(src, new)
    except OSError as e:
        return err(str(e))
    with DB.connect() as conn:
        nid = _tpl_register(conn, new)
        _tpl_log(conn, f'Template "{os.path.basename(row["file_path"])}" duplicated as "{stem}.btw"')
        conn.commit()
    return jsonify({"success": True, "id": nid})


@app.route("/api/templates/<int:tid>/replace", methods=["POST"])
def api_template_replace(tid):
    row = _tpl_get(tid)
    if not row:
        return err("Template not found", 404)
    f = request.files.get("file")
    if not f or not f.filename or not f.filename.lower().endswith(".btw"):
        return err("Choose a BarTender .btw file")
    path, root = row["file_path"], _tpl_root()
    if os.path.isfile(path):                              # keep the file being replaced
        vdir = os.path.join(root, "_Previous versions")
        stem = os.path.splitext(os.path.basename(path))[0]
        try:
            os.makedirs(vdir, exist_ok=True)
            shutil.copy2(path, _unique_path(os.path.join(
                vdir, f"{stem} (replaced {datetime.now().strftime('%Y-%m-%d %H%M%S')}).btw")))
        except OSError as e:
            return err(f"Couldn't keep the old version, so nothing was changed: {e}")
    bad = _tpl_save_upload(f, path)
    if bad:
        return err(bad)
    with DB.connect() as conn:
        conn.execute("UPDATE btw_templates SET updated_at=? WHERE id=?", (now_str(), tid))
        _tpl_stat_update(conn, path)
        _tpl_log(conn, f'Template "{os.path.basename(path)}" replaced with a new file (the old one is kept in _Previous versions)')
        conn.commit()
        JTPL.look(conn, root)
    return jsonify({"success": True, "old_jobs": sum(t["template_id"] == tid for t in JTPL.found().values())})


@app.route("/api/templates/<int:tid>/remove", methods=["POST"])
def api_template_remove(tid):
    """Take a template out of the library by moving the file to _Removed. It can be moved back by hand."""
    row = _tpl_get(tid)
    if not row:
        return err("Template not found", 404)
    root, path = _tpl_root(), row["file_path"]
    if os.path.isfile(path):
        try:
            os.makedirs(os.path.join(root, "_Removed"), exist_ok=True)
            shutil.move(path, _unique_path(os.path.join(root, "_Removed", os.path.basename(path))))
        except OSError as e:
            return err(str(e))
    with DB.connect() as conn:
        conn.execute("UPDATE btw_templates SET active=0, updated_at=? WHERE id=?", (now_str(), tid))
        _tpl_log(conn, f'Template "{os.path.basename(path)}" removed (the file is in _Removed)')
        conn.commit()
    return jsonify({"success": True})


@app.route("/api/templates/<int:tid>/download")
def api_template_download(tid):
    row = _tpl_get(tid)
    if not row or not os.path.isfile(row["file_path"]):
        return err("Template file not found", 404)
    return send_file(row["file_path"], as_attachment=True, download_name=os.path.basename(row["file_path"]))


@app.route("/api/templates/<int:tid>/versions/<path:fname>")
def api_template_version_download(tid, fname):
    row = _tpl_get(tid)
    root = _tpl_root()
    vdir = os.path.join(root, "_Previous versions")
    try:
        p = inside(vdir, os.path.basename(fname))
    except ValueError:
        return err("Version not found", 404)
    stem = os.path.splitext(os.path.basename(row["file_path"]))[0] if row else None
    if not row or not os.path.basename(fname).startswith(stem + " (replaced ") or not os.path.isfile(p):
        return err("Version not found", 404)
    return send_file(p, as_attachment=True, download_name=os.path.basename(p))


@app.route("/api/templates/folders", methods=["POST"])
def api_template_folder_create():
    d = json_body()
    parts, bad = _clean_folder(f"{d.get('parent') or ''}/{d.get('name') or ''}")
    if bad or not parts:
        return err(bad or "Type a folder name")
    root = _tpl_root()
    if not os.path.isdir(root):
        return err("The Master Templates folder isn't reachable")
    path = os.path.join(root, *parts)
    if os.path.exists(path):
        return err("That folder already exists")
    try:
        os.makedirs(path)
    except OSError as e:
        return err(str(e))
    return jsonify({"success": True, "path": "/".join(parts)})


@app.route("/api/templates/upload", methods=["POST"])
def api_template_upload():
    f = request.files.get("file")
    if not f or not f.filename or not f.filename.lower().endswith(".btw"):
        return err("Choose a BarTender .btw file")
    root = _tpl_root()
    parts, bad = _clean_folder(request.form.get("folder"))
    if bad:
        return err(bad)
    stem, bad = _clean_name(os.path.basename(f.filename))
    if bad:
        return err(bad)
    try:
        dest_dir = inside(root, os.path.join(root, *parts)) if parts else os.path.normpath(root)      # no folder = the top level
        dest = inside(root, os.path.join(dest_dir, stem + ".btw"))
    except ValueError:
        return err("That folder is outside Master Templates")
    if os.path.exists(dest):
        return err(f'"{stem}.btw" is already in that folder. Use Replace file on it instead.')
    try:
        os.makedirs(dest_dir, exist_ok=True)
    except OSError as e:
        return err(str(e))
    bad = _tpl_save_upload(f, dest)
    if bad:
        return err(bad)
    with DB.connect() as conn:
        nid = _tpl_register(conn, dest)
        _tpl_log(conn, f'Template "{stem}.btw" added to {"/".join(parts) or "the top level"}')
        conn.commit()
    return jsonify({"success": True, "id": nid})


_template_sync_lock = threading.Lock()


def sync_templates() -> dict:
    """Read the Master Templates folder, one scan at a time: two at once could register the same file twice."""
    with _template_sync_lock:
        return _sync_templates()


def _sync_templates() -> dict:
    """Register every .btw under the Master Templates folder that isn't known yet,
    and hide entries whose file is gone. Runs at startup, every 6 hours, and when a UPC
    isn't found.

    If the folder is reached by a different path than the one a template was indexed
    with (Z:\\ versus \\\\server\\share), an entry whose file name appears exactly once
    among the missing entries and once among the new files is repointed, not duplicated,
    so its preview image and history stay with it."""
    root = get_settings()["btw_template_dir"]
    if not os.path.isdir(root):
        return {"success": False, "error": f"Master Templates folder not reachable: {root}"}
    found = []
    for dirpath, dirs, files in os.walk(root):
        dirs[:] = [d for d in dirs if d not in TPL_RESERVED]      # our own backup folders aren't templates
        found += [os.path.join(dirpath, f) for f in files
                  if f.lower().endswith(".btw") and not f.startswith("~")]
    leaf = lambda p: re.split(r"[\\/]", p)[-1].lower()
    with DB.connect() as conn:
        known = {r["file_path"]: (r["id"], r["active"]) for r in
                 conn.execute("SELECT id, file_path, active FROM btw_templates")}
        ts, added, repointed = now_str(), 0, 0
        found_set = set(found)
        new_paths = [p for p in found if p not in known]
        missing = {p: tid for p, (tid, act) in known.items() if act and p not in found_set}

        by_old, by_new = {}, {}
        for p in missing: by_old.setdefault(leaf(p), []).append(p)
        for p in new_paths: by_new.setdefault(leaf(p), []).append(p)
        for name, olds in by_old.items():
            news = by_new.get(name, [])
            if len(olds) == 1 and len(news) == 1:
                conn.execute("UPDATE btw_templates SET file_path=?, active=1, updated_at=? WHERE id=?",
                             (news[0], ts, missing[olds[0]]))
                repointed += 1
                new_paths.remove(news[0]); del missing[olds[0]]

        for path in new_paths:
            conn.execute("INSERT INTO btw_templates (name, file_path, active, created_at, updated_at)"
                         " VALUES (?, ?, 1, ?, ?)", (os.path.splitext(os.path.basename(path))[0], path, ts, ts))
            added += 1
        for path in found:                                   # bring back entries that reappeared
            if path in known and not known[path][1]:
                conn.execute("UPDATE btw_templates SET active=1, updated_at=? WHERE id=?", (ts, known[path][0]))
                added += 1

        active_n = sum(1 for _, a in known.values() if a)
        # If most known templates still look "missing", the folder is probably the wrong one
        # or temporarily unreachable. Hide nothing in that case.
        skipped = bool(missing) and len(missing) > active_n / 2
        if not skipped:
            for tid in missing.values():
                conn.execute("UPDATE btw_templates SET active=0, updated_at=? WHERE id=?", (ts, tid))
        for path in found:                                   # size and date for sorting and the detail panel
            _tpl_stat_update(conn, path)
        conn.commit()
    return {"success": True, "found": len(found), "added": added, "repointed": repointed,
            "hidden": 0 if skipped else len(missing),
            "warning": (f"{len(missing)} registered templates weren't found under {root}. Nothing was "
                        "hidden. Check that this is the folder the templates were registered from.")
            if skipped else None}


@app.route("/api/templates/sync", methods=["POST"])
def api_templates_sync():
    r = sync_templates()
    if r["success"]:
        threading.Thread(target=_make_pictures, daemon=True, name="template-pictures").start()
    return jsonify(r) if r["success"] else err(r["error"])


def _make_pictures():
    """Have BarTender make pictures for templates that have none, when that is switched on."""
    settings = get_settings()
    if not (settings["template_pictures_make"] and _bartender_on(settings)):
        return
    with DB.connect() as conn:
        rows = [(r["id"], r["file_path"]) for r in conn.execute("SELECT id, file_path FROM btw_templates WHERE active=1 ORDER BY id DESC")]
    try:
        out = PICS.make_missing(settings, rows)
    except PICS.PictureError as e:
        print(f"  [TPL] pictures: {e}")
        return
    if out:
        print(f"  [TPL] pictures: {sum(1 for w in out.values() if not w)} made, {sum(1 for w in out.values() if w)} not")


def start_job_template_look(every=120):
    """Compare the open jobs' templates with Master Templates half a minute after the start, then every two minutes."""
    def run():
        time.sleep(30)
        while True:
            try:
                with DB.connect() as conn:
                    JTPL.look(conn, _tpl_root())
            except Exception as e:
                print(f"  [TPL] comparing job templates failed: {e}")
            time.sleep(every)
    threading.Thread(target=run, daemon=True, name="job-templates").start()


def start_template_sync():
    def run():
        while True:
            try:
                with host_stop.GATE.work() as ok:
                    if ok:
                        r = sync_templates()
                        print(f"  [TPL] {r['found']} templates, {r['added']} new" if r["success"] else f"  [TPL] {r['error']}")
                        if r["success"]:
                            _make_pictures()
            except Exception as e:
                print(f"  [TPL] sync failed: {e}")
            time.sleep(6 * 3600)
    threading.Thread(target=run, daemon=True, name="template-sync").start()


@app.route("/api/templates/<int:tid>/thumbnail")
def api_thumb_get(tid):
    row = _tpl_get(tid)
    p = row and PICS.find(get_settings(), tid, row["file_path"])
    return send_file(p, max_age=0) if p else abort(404)


@app.route("/api/templates/<int:tid>/thumbnail", methods=["DELETE"])
def api_thumb_delete(tid):
    row = _tpl_get(tid)
    if not row:
        return err("Template not found", 404)
    pics = _added_pictures(tid)
    if not pics:
        return err("This template has no added picture", 404)
    try:
        for p in pics:
            os.remove(p)
    except OSError:
        return err("The picture couldn't be removed. Close it if it is open somewhere, then try again.")
    with DB.connect() as conn:
        conn.execute("UPDATE btw_templates SET thumbnail_path=NULL, updated_at=? WHERE id=?", (now_str(), tid))
        _tpl_log(conn, f"Added picture removed from template {row['name']}")
        conn.commit()
    return jsonify({"success": True})


def _bartender_on(settings):
    return settings["template_pictures_bartender"] and PICS.can_make()


def _picture(row):
    """What the pages say about a template's picture: {"id", "name", "has", "older", "making", "why", "can_make", "added"}."""
    settings, mine = get_settings(), PICS.added()
    p, (now, why) = PICS.find(settings, row["id"], row["file_path"], mine), PICS.state(row["file_path"])
    return {"id": row["id"], "name": row["name"], "has": bool(p), "older": bool(p) and PICS.older(p, row["file_path"]), "making": now == "making",
            "why": why, "can_make": _bartender_on(settings), "added": row["id"] in mine}


@app.route("/api/templates/<int:tid>/picture", methods=["GET", "POST"])
def api_template_picture(tid):
    """GET: is there a picture, or is one being made. POST {"replace"}: make one with BarTender on the host PC."""
    row = _tpl_get(tid)
    if not row:
        return err("Template not found", 404)
    if request.method == "GET":
        return jsonify(_picture(row))
    settings = get_settings()
    if not settings["template_pictures_bartender"]:
        return err("Making pictures with BarTender is switched off in Settings.")
    if not PICS.can_make():
        return err("BarTender pictures can only be made when Job Manager runs on a Windows PC with BarTender.")
    if not os.path.isfile(row["file_path"]):
        return err("The template file is no longer on disk", 404)
    replace = json_body().get("replace") is True
    with DB.connect() as conn:
        _tpl_log(conn, f"BarTender asked to {'replace' if replace else 'make'} the picture of template {row['name']}")
        conn.commit()
    PICS.make_soon(settings, row["file_path"], replace)
    return jsonify(_picture(row)), 202


@app.route("/api/jobs/<int:job_id>/label-picture")
def api_job_label_picture(job_id):
    """The print preview while building a proof from a job: its template's picture. Without one, BarTender starts on it."""
    with DB.connect() as conn:
        job = _load_job(conn, job_id)
        rows = [dict(r) for r in conn.execute("SELECT * FROM btw_templates WHERE active=1")]
    if not job:
        return err("Job not found", 404)
    base = re.sub(r"^JOB-\d+ - ", "", re.split(r"[\\/]", job["template_path"] or "")[-1], flags=re.I).lower()
    row = next((r for r in rows if base and re.split(r"[\\/]", r["file_path"])[-1].lower() == base), None)
    if not row and not base:
        best = match_templates(job["upc"] or "", job["customer"], job["label_size"] or "", job["part_number"] or "")["auto_id"]
        row = next((r for r in rows if r["id"] == best), None)
    if not row:
        return jsonify({"id": None})
    p = _picture(row)
    if not p["has"] and not p["making"] and not p["why"] and p["can_make"] and get_settings()["template_pictures_make"] and os.path.isfile(row["file_path"]):
        PICS.make_soon(get_settings(), row["file_path"])
        p["making"] = True
    return jsonify(p)


@app.route("/api/jobs/<int:job_id>/template-check")
def api_job_template_check(job_id):
    """The job's template and proof side by side: the picture, the PDF, and anything to know before saying they match."""
    with DB.connect() as conn:
        job = _load_job(conn, job_id)
        if not job:
            return err("Job not found", 404)
        library = TCHECK.Library(conn)
        ready = _ready_view(conn, job)
        row, why = library.template(job) if job["template_path"] else (None, "No template in the job yet")
        proof = JPROOF.view(conn, job) if job["proof_status"] in TCHECK.HAS_PROOF else None
    line = next((l for l in (ready or {}).get("lines", []) if l["key"] == "template"), None)
    t = {"id": None, "name": os.path.splitext(TCHECK.base_name(job))[0], "has": False, "why": why, "notes": TCHECK.name_notes(job)}
    if row:
        item = {"id": row["id"], "name": row["name"], "file_path": row["file_path"], "size": row["file_size"], "modified": row["file_mtime"],
                "folder": _tpl_rel_dir(_tpl_root(), row["file_path"]), "file_name": os.path.basename(row["file_path"])}
        newer = _tpl_with_versions([item])[0].get("newer")
        t.update({k: v for k, v in _picture(row).items() if k in ("id", "has", "making", "why")})
        t["notes"] += [n for n in (TCHECK.copy_note(job, row),
                                   f"There is a newer file for this label: {newer['name']}." if newer else "",
                                   "This picture is older than the template, so it may not show the last change." if t["has"] and PICS.older(library.picture(row), row["file_path"]) else "") if n]
    pdf = TCHECK.proof_file(job) if job["proof_status"] in TCHECK.HAS_PROOF else None
    return jsonify({"template": t, "proof": {"file": os.path.basename(pdf) if pdf else None, "text": (proof or {}).get("text") or "",
                                              "stale": bool((proof or {}).get("stale"))},
                    "open": bool(ready and ready["state"] == "open"), "line": line})


@app.route("/api/templates/<int:tid>/thumbnail", methods=["POST"])
def api_thumb_put(tid):
    f = request.files.get("file")
    if not f or not f.filename:
        return err("Choose an image")
    ext = os.path.splitext(f.filename)[1].lower()
    if ext not in (".png", ".jpg", ".jpeg", ".gif", ".webp"):
        return err("Use a PNG, JPG, GIF or WEBP image")
    data = f.read()
    if len(data) > 5 * 1024 * 1024:
        return err("Image is larger than 5 MB")
    if not _tpl_get(tid):
        return err("Template not found", 404)
    path = _thumb_save(tid, data, ext)
    with DB.connect() as conn:
        conn.execute("UPDATE btw_templates SET thumbnail_path=?, updated_at=? WHERE id=?", (path, now_str(), tid))
        conn.commit()
    return jsonify({"success": True})


def _thumb_save(tid, data, ext):
    """Store a template's picture and return its path. The old one is only dropped once the new one is on disk."""
    ext = next(e for e in (".png", ".jpg", ".jpeg", ".gif", ".webp") if e == ext)
    old = PICS.added().get(int(tid))
    os.makedirs(THUMBNAIL_DIR, exist_ok=True)
    path = inside(THUMBNAIL_DIR, f"{int(tid)}{ext}")
    tmp = path + ".saving"
    with open(tmp, "wb") as fh:
        fh.write(data)
    os.replace(tmp, path)
    if old and old != path:
        os.remove(old)
    return path


@app.route("/api/templates/pictures/import", methods=["POST"])
def api_template_pictures_import():
    """Pictures for many templates from a zip, matched by name (template_zip.py). Without apply=1 nothing is saved: it
    only says what would happen. A template that has a picture keeps it unless replace=1."""
    f = request.files.get("file")
    if not f or not f.filename:
        return err("Choose a .zip file")
    apply, replace = request.form.get("apply") == "1", request.form.get("replace") == "1"
    with DB.connect() as conn:
        rows = _tpl_index(conn)
    problem, matches, unmatched, bad = TZIP.read(f.stream, rows)
    if problem:
        return err(problem)
    settings, mine, new, had = get_settings(), PICS.added(), [], []
    for file, t, data in matches:
        item = {"file": file, "id": t["id"], "template": t["name"]}
        (had if PICS.find(settings, t["id"], t["file_path"], mine) else new).append((item, data))
    todo = new + had if replace else new
    if apply and todo:
        saved = []
        for item, data in todo:                              # files first, so the database isn't held while they are written
            pic = data()
            saved.append((_thumb_save(item["id"], pic, TZIP.kind(pic)), now_str(), item["id"]))
        with DB.connect() as conn:
            conn.executemany("UPDATE btw_templates SET thumbnail_path=?, updated_at=? WHERE id=?", saved)
            _tpl_log(conn, f"Pictures for {len(todo)} template{'' if len(todo) == 1 else 's'} imported from {f.filename}")
            conn.commit()
    return jsonify({"success": True, "saved": len(todo) if apply else 0, "new": [i for i, _ in new], "had": [i for i, _ in had],
                    "unmatched": unmatched, "bad": bad})


# ══════════════════════════════════════════════════════════════════════════════
# Roll tracker built from a job's data file (Tools, data_rolls.py)
# ══════════════════════════════════════════════════════════════════════════════
def _data_paths(job, names):
    """The chosen files. Only names that are listed in this job's Data folder are accepted, and the
    path is built from the listed name (never from what was sent), so nothing outside it can be read."""
    root = os.path.realpath(os.path.join(job["folder_path"], "Data"))
    listed = {n: n for n in DATA_ROLLS.list_files(job["folder_path"])}
    out = []
    for n in names:
        name = listed.get(str(n))
        if name is None:
            raise DATA_ROLLS.DataFileError("A chosen file isn't in this job's Data folder.")
        out.append(os.path.join(root, name))
    return out


def _sheet_epc_header(job):
    fmt = SEQ_FORMATS.get(job.get("data_sheet") or "")
    if fmt:
        i = next((i for i, v in enumerate(fmt["header"]) if fmt["epc"](1) == fmt["row"](1)[i]), None)
        return fmt["header"][i] if i is not None else None
    return "EPC"


@app.route("/api/jobs/<int:job_id>/data-files")
def api_job_data_files(job_id):
    """The data files in the job's Data folder, with their columns and a guess at which is the EPC."""
    with DB.connect() as conn:
        job = _load_job(conn, job_id)
        if not job:
            return err("Job not found", 404)
        started = _started_rolls(conn, job_id)
        n_rolls = conn.execute("SELECT COUNT(*) FROM job_rolls WHERE job_id=?", (job_id,)).fetchone()[0]
    if not job["folder_path"] or not os.path.isdir(job["folder_path"]):
        return err("The job folder isn't reachable", 503)
    files = []
    for name in DATA_ROLLS.list_files(job["folder_path"]):
        try:
            pk = DATA_ROLLS.peek(_data_paths(job, [name])[0])
            files.append({"name": name, **pk, **DATA_ROLLS.guess_columns(pk["header"], pk["sample"], _sheet_epc_header(job))})
        except DATA_ROLLS.DataFileError as e:
            files.append({"name": name, "error": str(e)})
        except Exception:
            files.append({"name": name, "error": "This file couldn't be read. Is it open in Excel, or damaged?"})
    return jsonify({"files": files, "lpr": job["lpr"], "rolls": n_rolls, "rolls_started": started,
                    "expected": job_total_qty_safe(job_id)})


@app.route("/api/jobs/<int:job_id>/data-files/look")
def api_job_data_file_look(job_id):
    """A data file's first and last rows, row count and serials. Only reads."""
    with DB.connect() as conn:
        job = _load_job(conn, job_id)
    if not job:
        return err("Job not found", 404)
    if not job["folder_path"] or not os.path.isdir(job["folder_path"]):
        return err("The job folder isn't reachable", 503)
    try:
        path = _data_paths(job, [request.args.get("name") or ""])[0]
        saved = datetime.fromtimestamp(os.path.getmtime(path)).strftime("%Y-%m-%d %H:%M")
        return jsonify({"name": os.path.basename(path), "saved": saved, **DATA_ROLLS.look(path, _sheet_epc_header(job))})
    except DATA_ROLLS.DataFileError as e:
        return err(str(e))
    except Exception as e:
        print(f"  [ERROR] Looking inside a data file: {e}")
        return err("This file couldn't be read. It may be damaged, or not a real Excel or CSV file.")


def job_total_qty_safe(job_id):
    with DB.connect() as conn:
        job = _load_job(conn, job_id)
        return job_total_qty(conn, job) if job and job["quantity"] else None


@app.route("/api/jobs/<int:job_id>/data-files/fix", methods=["POST"])
def api_job_data_file_fix(job_id):
    """A data file that was changed: put the original back (action put_back), or keep the file as it is (action keep).
    Neither takes a serial number."""
    data = json_body()
    who = text_of(data, "operator")[:40] or actor()
    if not who:
        return err("Enter your name")
    now, action = datetime.now(), data.get("action")
    if action not in ("put_back", "keep"):
        return err("Choose what to do with the file.")
    with _add_lock(job_id), DB.connect() as conn:
        job = _load_job(conn, job_id)
        if not job:
            return err("Job not found", 404)
        if (blocked := _roll_edit_blocked(job)):
            return blocked
        rec = next((r for r in DFILES.noted(conn, job_id) if r["name"] == data.get("name") and r["seq"] is not None), None)
        if not rec:
            return err("That file isn't one of this job's data files.", 404)
        if not job["folder_path"] or not os.path.isdir(job["folder_path"]):
            return err("The job folder isn't reachable", 503)
        try:
            if action == "put_back":
                aside = DFILES.put_back(conn, job, rec, now)
                words = (f"{rec['name']} made again with the same serials" if rec["source"] == "app" else f"{rec['name']} put back as it was") \
                    + (f". The changed file is in Changed data: {aside}" if aside else "")
            else:
                DFILES.use_as_is(conn, job, rec, data.get("sha"), now_str())
                words = f"{rec['name']} was changed. {who} chose to use it as it is"
        except DFILES.DataFileProblem as e:
            return err(e.args[0], 409)
        conn.execute("UPDATE jobs SET updated_at=? WHERE id=?", (now_str(), job_id))
        log_activity(conn, "data_file", job_id, f"{job_label(job)}: {words}", who)
        conn.commit()
    return jsonify({"success": True})


@app.route("/api/jobs/<int:job_id>/rolls/from-data", methods=["POST"])
def api_rolls_from_data(job_id):
    """Preview (apply false) or replace the job's rolls with rolls cut from its data file(s).
    Refused once any roll has been started, so work on the floor is never thrown away."""
    data = json_body()
    names = data.get("files") or []
    if not isinstance(names, list) or not names:
        return err("Choose the data file(s) to build from.")
    try:
        lpr = _int(data.get("lpr"), "Labels per roll", required=True)
    except ValueError as e:
        return err(str(e))
    try:
        epc_col = int(data.get("epc_column"))
        serial_col = None if data.get("serial_column") in (None, "", -1, "-1") else int(data.get("serial_column"))
        if epc_col < 0 or (serial_col is not None and serial_col < 0):
            raise ValueError
    except (TypeError, ValueError, OverflowError):
        return err("Choose the EPC column.")
    apply = bool(data.get("apply"))
    who = ((str(data.get("operator") or "")).strip() or actor() or "")[:40] or None
    with _add_lock(job_id):
        with DB.connect() as conn:
            job = _load_job(conn, job_id)
        if not job:
            return err("Job not found", 404)
        if job["archived_at"]:
            return err("This job is archived. Move it back to jobs first.", 409)
        if not job["folder_path"] or not os.path.isdir(job["folder_path"]):
            return err("The job folder isn't reachable", 503)
        try:
            p = DATA_ROLLS.plan(_data_paths(job, names), epc_col, serial_col, lpr)
        except DATA_ROLLS.DataFileError as e:
            return err(str(e))
        except Exception:
            return err("The data file couldn't be read. Is it open in Excel, or damaged?", 500)
        expected = job_total_qty_safe(job_id)
        warnings = []
        if expected and p["rows"] != expected:
            warnings.append(f"The file has {p['rows']:,} labels, but the job is for {expected:,}.")
        if p["duplicates"]:
            warnings.append(f"{p['duplicates']:,} EPC(s) appear more than once in the file.")
        if p["blank_epc"]:
            warnings.append(f"{p['blank_epc']:,} row(s) have no EPC.")
        with DB.connect() as conn:
            try:
                now_different = DFILES.check(conn, job, [r for r in DFILES.noted(conn, job_id) if r["name"] in names], datetime.now())
                conn.commit()
            except (OSError, ValueError):
                now_different = None
            noted = DFILES.noted(conn, job_id)
        if now_different:
            warnings.append(f"{now_different['name']} is not as it was. {now_different['text']}")
        out = {"rows": p["rows"], "files": p["files"], "roll_count": len(p["rolls"]), "warnings": warnings,
               "rolls": p["rolls"][:3] + (p["rolls"][-2:] if len(p["rolls"]) > 5 else p["rolls"][3:]),
               "serials": p["serial_numeric"]}
        if not apply:
            return jsonify({"preview": True, **out})
        originals, not_kept = DFILES.keep(job["folder_path"], _data_paths(job, names), [f["rows"] for f in p["files"]], 0, "file", noted)
        with DB.connect() as conn:
            try:
                conn.execute("BEGIN IMMEDIATE")
                started = _started_rolls(conn, job_id)
                if started:
                    conn.rollback()
                    return err(f"{started} roll(s) of this job have been started, so the roll tracker can't be replaced.", 409)
                conn.execute("DELETE FROM job_rolls WHERE job_id=?", (job_id,))
                _insert_rolls(conn, job_id, p["rolls"])
                DFILES.save(conn, job_id, originals, now_str(), replace=True)
                conn.execute("UPDATE jobs SET lpr=?, updated_at=? WHERE id=?", (lpr, now_str(), job_id))
                log_activity(conn, "rolls", job_id, f"{job_label(job)}: roll tracker built from the data file "
                             f"({', '.join(names)}): {len(p['rolls'])} rolls, {p['rows']:,} labels"
                             + (f". {' '.join(warnings)}" if warnings else ""), who,
                             CHANGES.between(job, {"lpr": lpr}))
                conn.commit()
            except Exception:
                conn.rollback()
                raise
        problems = regenerate_sheets(job_id)
        if not_kept:
            warnings.append(f"No copy could be saved of {', '.join(not_kept)}, so it can't be put back if it is changed later.")
        return jsonify({"success": True, **out, "warnings": warnings + [f"Roll sheet not rewritten: {m}" for m in problems]})


# ══════════════════════════════════════════════════════════════════════════════
# Help: how-tos and fixes (help_pages.py, help/)
# ══════════════════════════════════════════════════════════════════════════════
@app.route("/api/help")
def api_help():
    return jsonify({**HELP.load(), "tips": HELP_STORE.list_tips()})


def _help_call(fn, *args):
    try:
        out = fn(*args)
    except HELP_STORE.HelpError as e:
        return err(str(e))
    return jsonify({"success": True, **(out if isinstance(out, dict) else {"id": out} if out is not None else {})})


@app.route("/api/help/tips", methods=["POST"])
def api_help_tip_new():
    d = json_body()
    return _help_call(HELP_STORE.save_tip, None, d.get("title"), d.get("body"), d.get("page_id"), d.get("name"))


@app.route("/api/help/tips/<int:tip_id>", methods=["POST"])
def api_help_tip_save(tip_id):
    d = json_body()
    return _help_call(HELP_STORE.save_tip, tip_id, d.get("title"), d.get("body"), d.get("page_id"), d.get("name"))


@app.route("/api/help/tips/<int:tip_id>/remove", methods=["POST"])
def api_help_tip_remove(tip_id):
    return _help_call(HELP_STORE.remove_tip, tip_id, json_body().get("name"))


@app.route("/api/help/tips/<int:tip_id>/put-back", methods=["POST"])
def api_help_tip_put_back(tip_id):
    return _help_call(HELP_STORE.put_back_tip, tip_id, json_body().get("name"))


@app.route("/api/help/tips/removed")
def api_help_tips_removed():
    return jsonify({"tips": HELP_STORE.removed_tips()})


@app.route("/api/help/tips/<int:tip_id>/history")
def api_help_tip_history(tip_id):
    return jsonify({"versions": HELP_STORE.tip_history(tip_id)})


@app.route("/api/help/tips/<int:tip_id>/restore", methods=["POST"])
def api_help_tip_restore(tip_id):
    d = json_body()
    hid = row_id(d.get("history_id"))
    if hid is None:
        return err("Which version?")
    return _help_call(HELP_STORE.restore_version, tip_id, hid, d.get("name"))


@app.route("/api/help/photos", methods=["POST"])
def api_help_photo():
    f = request.files.get("file")
    return _help_call(HELP_STORE.add_image, f.read(HELP_STORE.IMAGE_MAX + 1) if f else b"", request.form.get("name"))


@app.route("/help/upload/<int:image_id>")
def help_upload(image_id):
    img = HELP_STORE.get_image(image_id)
    if not img:
        abort(404)
    resp = Response(img[1], mimetype=img[0])
    resp.headers["Cache-Control"] = "max-age=86400"
    resp.headers["X-Content-Type-Options"] = "nosniff"
    return resp


@app.route("/api/help/feedback")
def api_help_feedback():
    return jsonify({"pages": HELP_STORE.feedback_summary()})


@app.route("/api/help/feedback", methods=["POST"])
def api_help_feedback_add():
    d = json_body()
    return _help_call(HELP_STORE.add_feedback, d.get("page_id"), bool(d.get("helpful")), d.get("note"), d.get("name"))


@app.route("/api/help/feedback/done", methods=["POST"])
def api_help_feedback_done():
    d = json_body()
    return _help_call(HELP_STORE.feedback_done, str(d.get("page_id") or ""), d.get("name"))


@app.route("/help/img/<name>")
def help_image(name):
    path = HELP.image_path(name)
    if not path:
        abort(404)
    return send_file(path, max_age=3600)


@app.route("/help/work-instructions.pdf")
def help_pdf():
    path = HELP.pdf_path()
    if not path:
        abort(404)
    return send_file(path, mimetype="application/pdf", download_name=HELP.PDF_NAME)


# ── Overtime sign-up (overtime.py) ────────────────────────────────────────────
@app.route("/api/overtime")
def api_overtime():
    with DB.connect() as conn:
        return jsonify(OVERTIME.listing(conn, datetime.now()))


def _overtime_write(change):
    """Run change(conn, now), which returns the words for the activity list or None, and send the new list."""
    try:
        with DB.connect() as conn:
            conn.execute("BEGIN IMMEDIATE")
            words = change(conn, datetime.now())
            if words:
                log_activity(conn, "overtime", None, words)
            conn.commit()
            return jsonify({"success": True, **OVERTIME.listing(conn, datetime.now())})
    except OVERTIME.OvertimeError as e:
        return err(str(e))


@app.route("/api/overtime", methods=["POST"])
def api_overtime_sign_up():
    d = json_body()
    return _overtime_write(lambda conn, now: OVERTIME.sign_up(
        conn, text_of(d, "day"), text_of(d, "shift"), text_of(d, "name"), text_of(d, "why"), actor(), now))


@app.route("/api/overtime/<int:row_id>/take-off", methods=["POST"])
def api_overtime_take_off(row_id):
    return _overtime_write(lambda conn, now: OVERTIME.take_off(conn, row_id, actor(), now))


@app.route("/api/overtime/export.csv")
def api_overtime_export():
    with DB.connect() as conn:
        return _csv_file(OVERTIME.table(conn), "JobManager-overtime")


@app.route("/api/who-ask")
def api_who_ask():
    """Who do I ask?: the roles in order for each subject, the people, and whose shift it is."""
    with DB.connect() as conn:
        return jsonify(CONTACTS.everything(conn, datetime.now()))


@app.route("/api/who-ask/people", methods=["POST"])
def api_who_ask_save():
    """Add, change or remove one person. was: the entry as that screen showed it, now: what it becomes."""
    d = json_body()
    with DB.connect() as conn:
        try:
            c = CONTACTS.change(conn, d.get("was"), d.get("now"))
        except CONTACTS.ContactError as e:
            conn.rollback()
            return err(explain(e), e.status)
        log_activity(conn, "edited", None, f"changed who to ask: {CONTACTS.ROLE_NAMES[c['role']]}")
        conn.commit()
        return jsonify({"success": True, "people": CONTACTS.people(conn)})


@app.route("/api/person-settings")
def api_person_settings():
    """A person's own theme, filters and list layout; null for someone who has none yet."""
    name = PERSONS.clean_name(request.args.get("name"))
    if not name:
        return err("Pick a name first.")
    with DB.connect() as conn:
        return jsonify({"name": name, "settings": PERSONS.read(conn, name)})


@app.route("/api/person-settings", methods=["POST"])
def api_person_settings_save():
    data = json_body()
    name = PERSONS.clean_name(data.get("name"))
    if not name:
        return err("Pick a name first.")
    try:
        with DB.connect() as conn:
            return jsonify({"name": name, "settings": PERSONS.save(conn, name, data.get("changes"), now_str())})
    except ValueError as e:
        return err(str(e))


@app.route("/api/settings", methods=["POST"])
def api_settings_save():
    return _save_settings(json_body())


@app.route("/api/settings/changes")
def api_setting_changes():
    limit = max(1, min(request.args.get("limit", 30, type=int) or 30, 2000))
    with DB.connect() as conn:
        items = SETLOG.lines(conn, _read_settings(conn), limit + 1)
    return jsonify({"items": items[:limit], "more": len(items) > limit})


@app.route("/api/settings/changes/<int:change_id>/put-back", methods=["POST"])
def api_setting_put_back(change_id):
    """Give a setting the value it had before a change. It is saved like any other change, with the same checks."""
    latest = row_id(json_body().get("latest"))
    if latest is None or change_id > MAX_WHOLE:
        return err("Which change?")
    try:
        with DB.connect() as conn:
            old = SETLOG.to_put_back(conn, _read_settings(conn), change_id, latest)
        return _save_settings(old, (change_id, latest))
    except SETLOG.PutBackError as e:
        return err(str(e), e.status)


def _save_settings(data, put_back=None):
    """Save shared settings and keep who changed what. put_back: (change id, latest change id) when an old value is put back."""
    allowed = {"first_run_checks", "btw_template_dir", "template_pictures_dir", "template_pictures_bartender", "template_pictures_make", "default_overage_pct", "backup_dir",
               "backup_interval_hours", "backup_auto", "backup_keep", "printers",
               "encoders", "auto_archive_hours", "auto_archive_cancelled", "proof_files_look", "roll_start_checks", "clean_every", "ask_above_labels", CLOSED.KEY, CREW.KEY}
    for k, label, low in (("backup_interval_hours", "Hours between backups", 1), ("backup_keep", "Backups to keep", 1),
                          ("clean_every", "Labels between cleanings", 0),
                          ("ask_above_labels", "Ask before a job of more than", 1)):
        if data.get(k) not in (None, ""):
            try:
                if isinstance(data[k], bool):
                    raise ValueError(f"{label} must be a whole number")
                _int(data[k], label, minimum=low)
            except ValueError as e:
                return err(str(e))
    try:
        _overage(data.get("default_overage_pct"))
        if CLOSED.KEY in data:
            data[CLOSED.KEY] = json.dumps(CLOSED.clean(data[CLOSED.KEY]))
        if CREW.KEY in data:
            data[CREW.KEY] = CREW.clean_starts(data[CREW.KEY])
    except ValueError as e:
        return err(str(e))
    for k in ("btw_template_dir", "template_pictures_dir", "backup_dir"):
        if not isinstance(data.get(k, ""), (str, type(None))):
            return err("Folders must be text")
    with DB.connect() as conn:
        conn.execute("BEGIN IMMEDIATE")              # so the old values kept are the ones this save replaced
        before = _read_settings(conn)
        if put_back:
            SETLOG.to_put_back(conn, before, *put_back)      # again, now that nobody else can save
        for k, v in data.items():
            if k in allowed:
                v = "" if v is None else v
                if k in ("first_run_checks", "backup_auto", "auto_archive_cancelled", "template_pictures_bartender", "template_pictures_make", "proof_files_look", "roll_start_checks"):
                    v = "1" if v in (True, "1", 1, "true") else "0"
                if k == "printers":
                    v = clean_printers(v)
                if k == "encoders":
                    v = clean_encoders(v)
                if k == "auto_archive_hours":
                    try:
                        v = max(0, min(8760, int(float(v))))
                    except (TypeError, ValueError, OverflowError):
                        v = 32
                conn.execute("INSERT OR REPLACE INTO app_settings (key, value) VALUES (?, ?)", (k, str(v).strip()))
        SETLOG.record(conn, before, _read_settings(conn), allowed & set(data), actor(), now_str(), bool(put_back))
        conn.commit()
    SS.set_journal_dir(get_settings()["backup_dir"])
    start_backup_scheduler()
    return jsonify({"success": True, "settings": get_settings()})


_backup_lock = threading.Lock()
BACKUP_DEFAULT_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "backups")
PROOF_FILES_EVERY = 1800             # seconds between looks for new proof PDFs
BACKUP_STARTUP_DELAY = 30            # seconds after start before an overdue backup is taken
_STARTED = time.time()
_backup_state = {"last_ok_at": None, "last_file": None, "last_error": None, "last_error_at": None, "verify": None}


def backup_dir_effective(s=None):
    """The configured backup folder, or a 'backups' folder next to the app so that a backup
    always exists. A folder on this PC survives a bad edit or a corrupt file but not the loss
    of the PC, so the Data panel warns until a folder on the share is set."""
    s = s or get_settings()
    return s["backup_dir"] or BACKUP_DEFAULT_DIR


def _list_backups(bdir):
    try:
        return sorted(f for f in os.listdir(bdir) if f.startswith("backup_") and f.endswith(".zip"))
    except OSError:
        return []


verify_backup = backup.verify_backup        # kept under this name for the routes below
FAILED_KEEP = 10                           # failed zips kept for inspection


def _unique_name(bdir, label=""):
    base = f"backup_{datetime.now():%Y-%m-%d_%H-%M-%S}{'_' + label if label else ''}"
    name, n = f"{base}.zip", 2
    while os.path.exists(os.path.join(bdir, name)) or os.path.exists(os.path.join(bdir, "failed_" + name)):
        name, n = f"{base}_{n}.zip", n + 1
    return name


def _clean_parts(bdir):
    """Remove half-written zips left by a crash or a dropped share (older than an hour)."""
    try:
        for f in os.listdir(bdir):
            fp = os.path.join(bdir, f)
            if f.endswith(".part") and time.time() - os.path.getmtime(fp) > 3600:
                os.remove(fp)
    except OSError:
        pass


def make_backup(label=""):
    """Snapshot zip of every data source the app owns (see backup.py), written under a
    temporary name and checked before it gets its real name. A zip that fails the check is
    renamed failed_backup_*.zip: kept for inspection, never treated as a good backup, and
    it never causes older good backups to be removed."""
    s = get_settings()
    bdir = backup_dir_effective(s)
    with _backup_lock:
        part = None
        try:
            os.makedirs(bdir, exist_ok=True)
            _clean_parts(bdir)
            if SS.registry_ok(force=True)[0]:          # bring the serial records in step first
                _log_conflicts(SS.sync_pending()["conflicts"])
                SS.repair_all()
            name = _unique_name(bdir, label)
            part = os.path.join(bdir, f".{name}.part")
            backup.write_snapshot(part, db_path=DB_PATH, registry_dir=SERIAL_REGISTRY_DIR,
                                  thumbnail_dir=THUMBNAIL_DIR, config_ini=CONFIG_INI,
                                  journal_path=SS.journal_path(), job_folder_base=Z_DRIVE_BASE,
                                  app_version=APP_VERSION, serial_lock=SS._lock,
                                  sheet_lock=SHEETS_SEQ._lock, sheet_journal_path=SHEETS_SEQ._journal_file())
            check = backup.verify_backup(part)
            check["file"] = name
            if check["ok"]:
                os.replace(part, os.path.join(bdir, name)); part = None
                _backup_state.update(last_file=name, verify=check, last_ok_at=time.time(), last_error=None)
                for old in _list_backups(bdir)[:-max(s["backup_keep"], 5)]:
                    try: os.remove(os.path.join(bdir, old))
                    except OSError: pass
                return {"success": True, "file": name, "verify": check,
                        "size_kb": round(os.path.getsize(os.path.join(bdir, name)) / 1024, 1)}
            failed = "failed_" + name
            check["file"] = failed
            os.replace(part, os.path.join(bdir, failed)); part = None
            for old in sorted(f for f in os.listdir(bdir) if f.startswith("failed_backup_"))[:-FAILED_KEEP]:
                try: os.remove(os.path.join(bdir, old))
                except OSError: pass
            msg = "The backup was written but failed its check: " + str(check.get("error") or "zip error")
            _backup_state.update(verify=check, last_error=msg, last_error_at=time.time())
            return {"success": False, "error": msg, "file": failed, "verify": check}
        except Exception as e:
            _backup_state.update(last_error=str(e), last_error_at=time.time())
            return {"success": False, "error": str(e)}
        finally:
            if part and os.path.exists(part):
                try: os.remove(part)
                except OSError: pass


def _dir_ok(d):
    """True if the folder exists, or can be created because its parent exists (a dropped share
    has neither)."""
    return os.path.isdir(d) or os.path.isdir(os.path.dirname(d.rstrip("\\/")) or ".")


def init_backup_state():
    """At startup, make sure the default backup folder exists and learn when the newest
    existing backup was made."""
    try:
        if not get_settings()["backup_dir"]:
            os.makedirs(BACKUP_DEFAULT_DIR, exist_ok=True)
    except OSError:
        pass
    try:
        zips = _list_backups(backup_dir_effective())
        if zips:
            p = os.path.join(backup_dir_effective(), zips[-1])
            _backup_state.update(last_file=zips[-1], last_ok_at=os.path.getmtime(p))
    except OSError:
        pass


def _backup_age_hours():
    t = _backup_state["last_ok_at"]
    return None if t is None else max(0.0, (time.time() - t) / 3600.0)


def _fmt_age(h):
    if h is None:
        return "never"
    if h < 1 / 12:
        return "just now"
    if h < 1:
        return f"{int(h * 60)} min ago"
    if h < 48:
        return f"{h:.0f} h ago"
    return f"{h / 24:.0f} days ago"


def backup_health(s=None):
    """{level: ok | warn | bad, text}. Cheap: uses only in-memory state and settings."""
    s = s or get_settings()
    st, age = _backup_state, _backup_age_hours()
    if st["last_error_at"] and (st["last_ok_at"] is None or st["last_error_at"] > st["last_ok_at"]):
        return {"level": "bad", "text": "Last backup failed"}
    if age is None:
        if s["backup_auto"] and time.time() - _STARTED < 180:
            return {"level": "warn", "text": "First backup is being made"}
        return {"level": "bad", "text": "No backup yet"}
    if age > s["backup_interval_hours"] * 2 + 1:
        return {"level": "bad", "text": f"Last backup {_fmt_age(age)}"}
    if not s["backup_auto"]:
        return {"level": "warn", "text": "Automatic backups are off"}
    if not s["backup_dir"]:
        return {"level": "warn", "text": "Backups are on this PC only"}
    return {"level": "ok", "text": f"Backed up {_fmt_age(age)}"}


def _fmt_size(n):
    return f"{n / 1048576:.1f} MB" if n >= 1048576 else f"{max(1, round(n / 1024))} KB"


def _file_info(path):
    try:
        st = os.stat(path)
        return {"exists": True, "size": st.st_size, "modified": datetime.fromtimestamp(st.st_mtime).strftime("%Y-%m-%d %H:%M")}
    except OSError:
        return {"exists": False}


@app.route("/api/backups")
def api_backups():
    s = get_settings(); bdir = backup_dir_effective(s)
    files = []
    reachable = _dir_ok(bdir)
    for f in _list_backups(bdir)[:-31:-1]:                 # the newest 30: the only ones shown, so the only ones read
        info = _file_info(os.path.join(bdir, f))
        files.append({"file": f, "size_kb": round(info.get("size", 0) / 1024, 1), "modified": info.get("modified")})
    return jsonify({"dir": bdir, "explicit": bool(s["backup_dir"]), "reachable": reachable, "backups": files})


@app.route("/api/backups", methods=["POST"])
def api_backup_now():
    r = make_backup("manual")
    return jsonify(r) if r["success"] else err(r["error"], 500)


@app.route("/api/backups/verify", methods=["POST"])
def api_backup_verify():
    """Check the newest backup the way a restore would open it."""
    bdir = backup_dir_effective()
    zips = _list_backups(bdir)
    if not zips:
        return err("There is no backup to check yet", 404)
    v = verify_backup(os.path.join(bdir, zips[-1]))
    _backup_state["verify"] = v
    return jsonify(v)


@app.route("/api/data/status")
def api_data_status():
    """Where each kind of data lives, whether it can be reached, and whether it is backed up."""
    s = get_settings(); bdir = backup_dir_effective(s)
    with DB.connect() as conn:
        n = lambda sql: conn.execute(sql).fetchone()[0]
        counts = {"jobs": n("SELECT COUNT(*) FROM jobs"), "rolls": n("SELECT COUNT(*) FROM job_rolls"),
                  "notes": n("SELECT COUNT(*) FROM job_notes"), "activity": n("SELECT COUNT(*) FROM activity"),
                  "serial_ranges": n("SELECT COUNT(*) FROM serial_allocations"),
                  "templates": n("SELECT COUNT(*) FROM btw_templates WHERE active=1")}
    h = SS.health()
    try:
        reg_files = sum(1 for f in os.listdir(SERIAL_REGISTRY_DIR) if f.endswith(".txt"))
    except OSError:
        reg_files = 0
    try:
        previews = len(os.listdir(THUMBNAIL_DIR))
    except OSError:
        previews = 0
    db, jp = _file_info(DB_PATH), SS.journal_path()
    jinfo = _file_info(jp) if jp else {"exists": False}
    tdir = s["btw_template_dir"]
    ok_lv = lambda good: "ok" if good else "bad"
    stores = [
        {"key": "db", "name": "App database", "path": DB_PATH, "level": ok_lv(db["exists"]),
         "holds": "Jobs, rolls, notes, activity, the template index, settings, and a copy of every serial range",
         "status": (f"{_fmt_size(db['size'])}, changed {db['modified']}" if db["exists"] else "Not found"),
         "detail": f"{counts['jobs']:,} jobs, {counts['rolls']:,} rolls, {counts['notes']:,} notes, {counts['activity']:,} activity lines",
         "backup": "Yes, in every backup"},
        {"key": "registry", "name": "Serial registry", "path": SERIAL_REGISTRY_DIR, "level": ok_lv(h["registry_ok"]),
         "holds": "The primary record of every serial range, one text file per UPC",
         "status": (f"{reg_files:,} UPC files" if h["registry_ok"] else "Not reachable"),
         "detail": f"{counts['serial_ranges']:,} ranges also copied in the app database", "backup": "Yes, in every backup"},
        {"key": "journal", "name": "Serial journal", "path": jp or "Off: set a backup folder on the share",
         "level": "ok" if (jp and jinfo["exists"]) else ("warn" if not jp else "bad"),
         "holds": "An off-PC copy of every serial range, appended as it is made",
         "status": (f"{_fmt_size(jinfo['size'])}, changed {jinfo['modified']}" if jinfo["exists"] else ("Not created yet" if jp else "Off")),
         "detail": "", "backup": "It lives in the backup folder; it is not zipped"},
        {"key": "folders", "name": "Job folders", "path": Z_DRIVE_BASE, "level": "ok" if (os.path.isdir(Z_DRIVE_BASE) and not Z_IS_DEFAULT) else ("warn" if os.path.isdir(Z_DRIVE_BASE) else "bad"),
         "holds": "Encoding databases, checklists, QC sheets, template copies, proofs",
         "status": ("Shared" if not Z_IS_DEFAULT else "This PC only") if os.path.isdir(Z_DRIVE_BASE) else "Not reachable",
         "detail": "", "backup": "No: back up the share itself"},
        {"key": "templates", "name": "Master Templates", "path": tdir, "level": ok_lv(os.path.isdir(tdir)),
         "holds": "The BarTender templates the app copies from",
         "status": (f"{counts['templates']:,} indexed" if os.path.isdir(tdir) else "Not reachable"),
         "detail": "", "backup": "No: back up the share itself"},
        {"key": "previews", "name": "Template previews", "path": THUMBNAIL_DIR, "level": "ok",
         "holds": "Preview images added on the Templates page", "status": f"{previews:,} images", "detail": "", "backup": "Yes, in every backup"},
        {"key": "config", "name": "config.ini", "path": CONFIG_INI, "level": ok_lv(os.path.isfile(CONFIG_INI)),
         "holds": "Paths and the port", "status": "Found" if os.path.isfile(CONFIG_INI) else "Not found", "detail": "", "backup": "Yes, in every backup"},
    ]
    zips = _list_backups(bdir)
    newest = None
    if zips:
        info = _file_info(os.path.join(bdir, zips[-1]))
        newest = {"file": zips[-1], "modified": info.get("modified"), "size": _fmt_size(info.get("size", 0))}
    age = _backup_age_hours()
    health = backup_health(s)
    backups = {"dir": bdir, "explicit": bool(s["backup_dir"]), "reachable": _dir_ok(bdir), "auto": s["backup_auto"],
               "interval_hours": s["backup_interval_hours"], "keep": s["backup_keep"], "count": len(zips),
               "newest": newest, "age_text": _fmt_age(age), "verify": _backup_state["verify"],
               "last_error": _backup_state["last_error"]}
    warnings = []
    if health["level"] != "ok":
        txt = {"Backups are on this PC only": "Backups are being saved on this PC only. That protects against a bad edit or a corrupt "
               "file, not against losing the PC. Set a backup folder on the share below; it also switches on the serial journal.",
               "Last backup failed": f"The last backup failed: {_backup_state['last_error']}"}.get(health["text"], health["text"] + ".")
        warnings.append({"level": health["level"], "text": txt})
    if not backups["reachable"]:
        warnings.append({"level": "bad", "text": f"The backup folder can't be reached: {bdir}"})
    if not h["registry_ok"]:
        warnings.append({"level": "bad", "text": f"The serial registry can't be reached: {h['registry_message']}"})
    if _registry_gap_count["n"]:
        warnings.append({"level": "bad", "text": f"{_registry_gap_count['n']} UPC(s) have jobs past the end of their registry file: the old app's serial_registry folder was probably not copied."})
    if h["conflicts"]:
        warnings.append({"level": "bad", "text": f"{len(h['conflicts'])} serial conflict(s) need review on the Tools page."})
    if s["backup_dir"] and not h["journal_ok"]:
        warnings.append({"level": "warn", "text": "The serial journal folder can't be reached, so ranges are not being copied there."})
    if Z_IS_DEFAULT:
        warnings.append({"level": "warn", "text": "Job folders are being created on this PC only. Set z_drive_base in config.ini to the shared folder."})
    return jsonify({"stores": stores, "backups": backups, "warnings": warnings, "health": health, "counts": counts})


_sched = {"stop": threading.Event(), "thread": None}


def _backup_overdue(interval_hours):
    age = _backup_age_hours()
    return age is None or age >= interval_hours


_sched_lock = threading.Lock()


def start_backup_scheduler():
    """(Re)start the backup timer, one restart at a time: two Settings saves at once would leave two timers running."""
    with _sched_lock:
        _start_backup_scheduler()


def _start_backup_scheduler():
    _sched["stop"].set()
    if _sched["thread"]:
        _sched["thread"].join(timeout=2)
    s = get_settings()
    if not (s["backup_auto"] and s["backup_interval_hours"] > 0):
        print("  [BAK] automatic backups are OFF")
        return
    stop = threading.Event(); _sched["stop"] = stop
    interval = s["backup_interval_hours"] * 3600

    def one():
        with host_stop.GATE.work() as ok:
            if ok:
                r = make_backup()
                print(f"  [BAK] {'saved ' + r['file'] if r['success'] else 'FAILED: ' + r['error']}")

    def run():
        if stop.wait(BACKUP_STARTUP_DELAY):
            return
        if _backup_overdue(s["backup_interval_hours"]):
            one()                      # first start, or the app was off for a while: back up now
        while not stop.wait(interval):
            one()
    _sched["thread"] = threading.Thread(target=run, daemon=True, name="backup")
    _sched["thread"].start()
    where = "" if s["backup_dir"] else "  (this PC only: set a folder on the share in Settings)"
    print(f"  [BAK] every {s['backup_interval_hours']}h → {backup_dir_effective(s)}{where}")


# ══════════════════════════════════════════════════════════════════════════════
# Serial records: startup checks, background sync, lookups
# ══════════════════════════════════════════════════════════════════════════════
_registry_gap_count = {"n": 0}


def serial_startup():
    SS.set_journal_dir(get_settings()["backup_dir"])
    ok, msg = SS.registry_ok(force=True)
    if not ok:
        print(f"  [SER] WARNING serial registry not reachable: {msg}")
        return
    gaps = SS.registry_gaps()
    if gaps:
        _registry_gap_count["n"] = len(gaps)
        print("  " + "!" * 62)
        print(f"  [SER] WARNING: {len(gaps)} UPC(s) have jobs that used serials past the end of their")
        print("        registry file. The serial_registry folder from the old app was probably not")
        print("        copied. Stop the app, copy it into this folder, and start again.")
        print("        (Until then the app still starts new jobs after the highest job in the")
        print("        database, so nothing overlaps a recorded job.)")
        print("  " + "!" * 62)
    added = SS.backfill_from_registry()
    fixed = SS.repair_all()
    synced = SS.sync_pending()
    print(f"  [SER] records in step: {added} lines copied to the app database, "
          f"{fixed} restored to the registry, {synced['synced']} waiting ranges written")
    _log_conflicts(synced["conflicts"])


def _log_conflicts(conflicts):
    if not conflicts:
        return
    with DB.connect() as conn:
        for c in conflicts:
            log_activity(conn, "serial_conflict", None,
                         f"SERIAL CONFLICT: {c['job_number']} took {c['start']:,}–{c['end']:,} for UPC {c['upc']} while "
                         f"the registry was offline, and {', '.join(c['clashes_with'])} used an overlapping range. "
                         "Check before encoding.", "System")
        conn.commit()


def auto_archive_completed():
    """Archive jobs that have been Complete for longer than the 'auto_archive_hours' setting (0 = off),
    and, unless 'auto_archive_cancelled' is off, Cancelled jobs untouched for that long.
    Same effect as the Archive button: the record, folder and serials are untouched."""
    st = get_settings()
    hours = st["auto_archive_hours"]
    if hours <= 0:
        return 0
    cutoff = (datetime.now() - timedelta(hours=hours)).strftime("%Y-%m-%d %H:%M:%S")
    with DB.connect() as conn:
        jobs = [dict(r) for r in conn.execute(
            """SELECT * FROM jobs WHERE status='Complete' AND archived_at IS NULL
           AND completed_at IS NOT NULL AND completed_at <= ?
           AND NOT EXISTS (SELECT 1 FROM job_rolls r WHERE r.job_id = jobs.id
                           AND r.status NOT IN ('complete','verified'))""", (cutoff,))]
        if st["auto_archive_cancelled"]:
            # A cancelled job's rolls may never have run, so only a roll still running or paused holds it.
            jobs += [dict(r) for r in conn.execute(
                """SELECT * FROM jobs WHERE status='Cancelled' AND archived_at IS NULL AND updated_at <= ?
               AND NOT EXISTS (SELECT 1 FROM job_rolls r WHERE r.job_id = jobs.id
                               AND r.status IN ('running','paused'))""", (cutoff,))]
        ts, ranked = now_str(), False
        for job in jobs:
            conn.execute("UPDATE jobs SET archived_at=?, updated_at=?, priority_rank=NULL WHERE id=?", (ts, ts, job["id"]))
            ranked = ranked or job["priority_rank"] is not None
            how = "completed" if job["status"] == "Complete" else "cancelled"
            log_activity(conn, "archived", job["id"],
                         f"{job_label(job)} archived automatically ({hours} h after it was {how})", "System")
        if ranked:
            _renumber_priority(conn); _bump_priority(conn)
        conn.commit()
    return len(jobs)


_downtime = {"at": 0.0, "data": None}
_downtime_lock = threading.Lock()
DOWNTIME_FRESH = 30             # seconds one list is shared by all the PCs that ask


def _downtime_shell():
    """The page that shows the copy, and a mark that changes when the page does."""
    html = render_template("downtime_copy.html", old_after=DOWN.OLD_AFTER)
    return html, hashlib.sha256(html.encode()).hexdigest()[:16]


@app.route("/downtime")
def downtime_page():
    """Kept by the browser for a year, so it opens while this PC is off. The app fetches it again when its mark changes."""
    html, mark = _downtime_shell()
    return Response(f"{html}<!-- {mark} -->", mimetype="text/html", headers={"Cache-Control": "private, max-age=31536000"})


@app.route("/api/downtime")
def api_downtime():
    """The open jobs as one piece of HTML. Every PC with the app open keeps the latest one."""
    with _downtime_lock:
        if not _downtime["data"] or time.monotonic() - _downtime["at"] > DOWNTIME_FRESH:
            now = datetime.now()
            with DB.connect() as conn:
                found = DOWN.jobs(conn, now)
            names = [n for n in get_settings()["encoders"].split("\n") if n.strip()]
            _downtime.update(at=time.monotonic(), data={"html": render_template("downtime_jobs.html", jobs=found, names=names),
                                                        "saved": f"{now:%a %m/%d/%Y at %H:%M}", "saved_ms": int(now.timestamp() * 1000)})
        data = _downtime["data"]
    return Response(json.dumps({**data, "page": _downtime_shell()[1]}), mimetype="application/json", headers={"Cache-Control": "no-store"})


def _marks_blocked(conn, job):
    if (stop := _roll_edit_blocked(job) or _not_ready(conn, job)):
        return stop[0].get_json()["error"]
    return ""


@app.route("/api/downtime/rolls", methods=["POST"])
def api_downtime_rolls():
    """Rolls marked done on the copy of the job list while the app was down. Without save=true it only says what would happen.
    Each one is completed the way Roll tracking does it, so sending the same rolls twice changes nothing."""
    data = json_body()
    try:
        marks = DOWN.read_marks(data.get("rolls"))
    except ValueError as e:
        return err(str(e))
    out = []
    for m in marks:
        with DB.connect() as conn:
            line = DOWN.look_at(conn, m, _marks_blocked)
        if line["state"] == "new" and data.get("save") is True:
            r = _set_rolls(m["job"], [m["roll"]], "complete", m["who"], DOWN.mark_note(m))
            r, code = r if isinstance(r, tuple) else (r, 200)
            line = {**line, "state": "saved", "text": "Saved"} if code == 200 else {**line, "state": "no", "text": r.get_json()["error"]}
        out.append(line)
    return jsonify({"rolls": out})


def start_auto_archive():
    def run():
        while True:
            try:
                with host_stop.GATE.work() as ok:
                    n = auto_archive_completed() if ok else 0
                if n:
                    print(f"  [ARCHIVE] {n} finished job(s) archived automatically")
            except Exception as e:
                print(f"  [ARCHIVE] auto-archive failed: {e}")
            time.sleep(600)
    threading.Thread(target=run, daemon=True, name="auto-archive").start()


def start_serial_keeper():
    def run():
        while True:
            time.sleep(60)
            try:
                with host_stop.GATE.work() as ok:
                    if ok and SS.health()["pending"]:
                        _log_conflicts(SS.sync_pending()["conflicts"])
            except Exception as e:
                print(f"  [SER] sync failed: {e}")
    threading.Thread(target=run, daemon=True, name="serial-keeper").start()


@app.route("/api/serials/health")
def api_serials_health():
    return jsonify({**SS.health(), "registry_gaps": _registry_gap_count["n"]})


@app.route("/api/serials/<upc>")
def api_serials_history(upc):
    v = validate_upc(upc)
    if not v["valid"]:
        return err(v["error"])
    return jsonify(SS.history(upc))


@app.route("/api/serials/<upc>", methods=["POST"])
def api_serials_change(upc):
    """kind=reserve: set aside a range (no job). kind=history: record serials used
    outside this app up to last_used. Both are forward-only."""
    v = validate_upc(upc)
    if not v["valid"]:
        return err(v["error"])
    data = json_body()
    who = text_of(data, "operator")[:40] or actor()
    note = text_of(data, "note")[:200]
    if not who:
        return err("Enter your name")
    if not note:
        return err("Add a note saying why")
    try:
        if data.get("kind") == "history":
            last = _int(data.get("last_used"), "Last serial used", required=True)
            r = SS.record_history(upc, last, f"used outside this app: {note}", who)
            msg = f"UPC {upc}: serials up to {last:,} recorded as used outside the app — {note}"
        else:
            qty = _quantity(data.get("qty"), required=True, most=None)     # a range set aside may cover many jobs
            start = _int(data.get("start"), "Start serial")
            a = SS.reserve(upc, "RESERVED", qty, f"reserved: {note}", min_start=start, who=who)
            r = {"changed": True, **a}
            msg = f"UPC {upc}: reserved {a['start']:,}–{a['end']:,} — {note}"
    except SS.SerialsOffline as e:
        return err(f"{e} Nothing was changed.", 423)
    except ValueError as e:
        return err(str(e))
    if r.get("changed"):
        with DB.connect() as conn:
            log_activity(conn, "serials", None, msg, who); conn.commit()
    return jsonify({"success": True, **r, "history": SS.history(upc)})


@app.route("/api/serials/conflicts/<int:row_id>/resolve", methods=["POST"])
def api_serials_resolve(row_id):
    data = json_body()
    who = text_of(data, "operator")[:40]
    note = text_of(data, "note")[:200]
    if not who or not note:
        return err("Enter your name and what you checked")
    try:
        row = SS.resolve_conflict(row_id, who, note)
    except SS.SerialsOffline as e:
        return err(str(e), 423)
    except ValueError as e:
        return err(str(e))
    with DB.connect() as conn:
        log_activity(conn, "serials", None, f"Serial conflict for {row['job_number']} (UPC {row['upc']}, "
                     f"{row['start']:,}–{row['end']:,}) reviewed: {note}. The range stays recorded.", who)
        conn.commit()
    return jsonify({"success": True, "health": SS.health()})


@app.route("/api/serials/<upc>/check")
def api_serials_check(upc):
    try:
        start, end = int(request.args["start"]), int(request.args["end"])
    except (KeyError, ValueError):
        return err("start and end are required")
    return jsonify(SS.check_range(upc, start, end))


# ══════════════════════════════════════════════════════════════════════════════
# Tools: standalone checklist, roll tracker sheet, encoding database
# ══════════════════════════════════════════════════════════════════════════════
def _tool_job(a):
    g = lambda k: (a.get(k) or "").strip()
    def n(k):
        try:
            return int(float(g(k).replace(",", ""))) if g(k) else 0
        except (ValueError, OverflowError):
            return 0
    try:
        overage = _overage(g("overage_pct"))
    except ValueError:
        overage = 0.0
    return {"customer": g("customer"), "job_ticket": g("job_ticket"), "title": g("title"), "upc": g("upc"),
            "po_number": g("po_number"), "part_number": g("part_number"), "inlay_type": g("inlay_type"), "ribbon": g("ribbon"),
            "label_size": g("label_size"), "due_date": g("due_date"), "quantity": n("quantity"),
            "lpr": n("lpr"), "qty_db": n("qty_db") or None, "start_serial": n("start_serial") or None,
            "overage_pct": overage, "job_number": g("job_ticket") or "TOOL"}


@app.route("/tools/roll-sheet")
def tool_roll_sheet():
    """Printable roll tracker / QC sheet from form values (no job, nothing recorded)."""
    j = _tool_job(request.args)
    total = production_qty(j["quantity"], j["overage_pct"])
    if j["upc"] and j["start_serial"] and validate_upc(j["upc"])["valid"]:
        rolls = roll_plan(j["upc"], j["start_serial"], total, j["lpr"])
    else:
        rolls = roll_plan_plain(total, j["lpr"])
    html, _ = qc_html(j, rolls, auto_print=request.args.get("print") == "1")
    return Response(html, mimetype="text/html")


@app.route("/tools/checklist")
def tool_checklist():
    j = _tool_job(request.args)
    tmp = tempfile.mkdtemp()
    try:
        r = generate_checklist_html(tmp, j)
        if not r.get("success"):
            return Response(f"Checklist error: {escape(str(r.get('error')))}", status=500)
        made = [f for f in os.listdir(tmp) if f.endswith(".html")]      # the one checklist just written there
        with open(os.path.join(tmp, made[0]), encoding="utf-8") as fh:
            html = fh.read()
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    if request.args.get("print") == "1":
        html = html.replace("</body>", "<script>addEventListener('load',()=>setTimeout(()=>print(),300))</script></body>")
    return Response(html, mimetype="text/html")


@app.route("/api/tools/database", methods=["POST"])
def tool_database():
    """mode=new: reserve a NEW range for a UPC (recorded like a job) and download the files.
    mode=job: download the encoding files for an existing job's recorded range."""
    data = json_body()
    mode = data.get("mode", "new")
    tmp = tempfile.mkdtemp()
    try:
        if mode == "job":
            with DB.connect() as conn:
                job = _load_job(conn, row_id(data.get("job_id")) or 0)
            if not job or not job["upc"] or not job["start_serial"]:
                return err("That job has no serial range (special jobs have no encoding database)")
            upc, start = job["upc"], job["start_serial"]
            total = production_qty(job["quantity"], job["overage_pct"] or 0)
            qty_db, label, filt = job["qty_db"], job["job_number"], job.get("epc_filter")
        else:
            upc = text_of(data, "upc")
            v = validate_upc(upc)
            if not v["valid"]:
                return err(v["error"])
            try:
                qty = _quantity(data.get("quantity"), required=True)
                qty_db = _int(data.get("qty_db"), "Qty per DB file")
                overage = _overage(data.get("overage_pct"))
                filt = epc_filter(data.get("epc_filter"))
            except ValueError as e:
                return err(str(e))
            who = text_of(data, "operator")[:40] or actor()
            reason = text_of(data, "note")[:120]
            if not who or not reason:
                return err("Enter your name and what the file is for")
            total = production_qty(qty, overage)
            label = f"TOOL-{datetime.now():%y%m%d-%H%M%S}"
            try:
                a = SS.reserve(upc, label, total, f"Tools database: {reason}", who=who)
            except SS.SerialsOffline as e:
                return err(f"{e} The Tools page never gives out serials without the registry.", 423)
            except ValueError as e:
                return err(str(e))
            start = a["start"]
            with DB.connect() as conn:
                log_activity(conn, "serials", None, f"Tools: {total:,} serials {start:,}–{a['end']:,} for UPC {upc} "
                                                     f"recorded as {label} — {reason}"
                             + (f"; EPC filter {filter_text(filt)}" if filt != DEFAULT_FILTER else ""), who)
                conn.commit()
        info = generate_db_files(tmp, upc, start, total, qty_db, filter_value=filt)
        files = info["files"]
        if len(files) == 1:
            made = [os.path.join(d, f) for d, _, fs in os.walk(tmp) for f in fs]   # the one database file just written
            with open(made[0], "rb") as fh:
                buf = io.BytesIO(fh.read())
            name = f"{label} - {os.path.basename(files[0])}"
        else:
            buf = io.BytesIO()
            with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
                for f in files:
                    z.write(f, os.path.basename(f))
            name = f"{label} - {upc} databases.zip"
        buf.seek(0)
        resp = send_file(buf, as_attachment=True, download_name=name)
        resp.headers["X-Serial-Range"] = f"{start}-{start + total - 1}"
        resp.headers["X-File-Name"] = name
        return resp
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


@app.errorhandler(500)
def _err500(e):
    if request.path.startswith("/api/"):
        return err(f"Server error: {getattr(e, 'original_exception', e)}", 500)
    return e


def _lan_ips():
    """This PC's network addresses, for the startup message."""
    import socket
    ips = set()
    try:
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        s.connect(("10.255.255.255", 1)); ips.add(s.getsockname()[0]); s.close()
    except OSError:
        pass
    try:
        for info in socket.getaddrinfo(socket.gethostname(), None, socket.AF_INET):
            ips.add(info[4][0])
    except OSError:
        pass
    return sorted(ip for ip in ips if not ip.startswith("127."))


if __name__ == "__main__":
    validate_and_prepare()
    if "--create-database" in sys.argv:           # new install, asked for on purpose (new_install.bat)
        if os.path.exists(DB_PATH) and os.path.getsize(DB_PATH) > 0:
            print(f"  [STOP] There is already a file at {DB_PATH}")
            print("         Nothing was changed. Start Job Manager with run.bat.")
            raise SystemExit(1)
        init_db(create=True)
        print("  New, empty database created. Start Job Manager with run.bat.")
        raise SystemExit(0)
    try:
        init_db()
    except MIG.SchemaError as e:
        print("-" * 64)
        print(f"  [STOP] {e}")
        print("=" * 64)
        raise SystemExit(1)
    serial_startup()
    host_stop.write_token(os.path.dirname(os.path.abspath(__file__)), HOST, PORT)
    init_backup_state()
    start_backup_scheduler()
    start_template_sync()
    start_job_template_look()
    start_serial_keeper()
    start_auto_archive()
    start_proof_files()
    if UPDATE_CHECK:
        UPDATES.start(APP_VERSION)
    print(f"[APP] Job Manager {APP_VERSION} is running.")
    print(f"      On this PC open:   http://localhost:{PORT}")
    lasting = APPADDR.lasting(ADDRESS, HOST, PORT)
    if ADDRESS and not lasting:
        print(f"      [WARN] config.ini [server] address must be only a name, like jobmanager. Not used: {ADDRESS}")
    if lasting:
        print(f"      From other PCs:    {lasting}   (stays the same)")
    for ip in _lan_ips():
        print(f"      {'If that fails:  ' if lasting else 'From other PCs: '}   http://{ip}:{PORT}{'   (can change)' if lasting else ''}")
    if os.environ.get("JM_LAUNCHER") != "1":             # launcher.py has no command window to leave open
        print("      (Leave this window open. Closing it stops the app for everyone.)")
    if os.environ.get("JM_NO_BROWSER") != "1":
        threading.Timer(2.0, lambda: __import__("webbrowser").open(f"http://localhost:{PORT}")).start()
    try:
        from waitress.server import create_server        # multi-user production server (pure Python, Windows-friendly)
        print("[APP] Serving with waitress")
        host_stop.SERVER = create_server(app, host=HOST, port=PORT, threads=16)
        host_stop.SERVER.run()
    except ImportError:
        print("[APP] waitress not installed; using Flask's built-in server")
        app.run(host=HOST, port=PORT, debug=False, threaded=True)

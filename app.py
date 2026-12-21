"""
Job Manager — encoding team edition
===================================
One job = one Radius ticket. Creating a job:
  1. reserves a job number
  2. allocates a serial range for the UPC (serial_registry, file-locked)
  3. creates  <customer>\\<label size>\\<date> - <PO> - <ticket>\\{Data,Print,Proof}
  4. writes the encoding database file(s), checklist and QC sheet
  5. optionally copies a BarTender template into Print\\
  6. sets up the digital roll tracker

This file starts the app: it makes the Flask app, registers the routes, brings the database up
to date and starts the background work. The work itself lives in two packages:

  services/   what the app does (jobs, rolls, serials, templates, backups). No Flask requests.
  routes/     the HTTP API and pages, one blueprint per area. Each route reads the request,
              calls services/ and answers JSON.

See docs/architecture.md for the map of modules and the rules between them.
"""
import os
import sys
import threading

from flask import Flask, request

from config import DB_PATH, HOST, PORT, validate_and_prepare
from generators import production_qty, roll_plan
import db as DB
import custom_sheets as CUSTOM
import migrations as MIG
import proof_engine as PROOF_ENGINE
import services.common as COMMON

APP_VERSION = "3.9.0"
COMMON.set_app_version(APP_VERSION)          # before anything reads it

import routes                                 # noqa: E402  (needs the version set first)
from routes.common import err, gzip_response  # noqa: E402
from routes.pages import lan_ips             # noqa: E402
from services.archive import start_auto_archive                       # noqa: E402
from services.job_proof import start_proof_watch                      # noqa: E402
from services.backups import init_backup_state, start_backup_scheduler  # noqa: E402
from services.jobs import insert_rolls                               # noqa: E402
from services.serial_upkeep import serial_startup, start_serial_keeper  # noqa: E402
from services.template_library import start_template_sync           # noqa: E402
# Names older callers use as app.<name> (import_old.py, the demo sandbox, the tests). New code
# imports from services/ directly.
from services.common import log_activity, now_str                                 # noqa: E402,F401
from services.settings import clean_encoders, get_settings                         # noqa: E402,F401
from services.job_create import create_job                                         # noqa: E402,F401
from services.job_add import add_data                                              # noqa: E402,F401
from services.jobs import job_serial_ranges, job_total_qty                         # noqa: E402,F401
from services.rolls import set_rolls                                              # noqa: E402,F401
from services.backups import backup_dir_effective, backup_state, list_backups, make_backup             # noqa: E402,F401
from services.archive import auto_archive_completed                                # noqa: E402,F401
from services.template_pictures import thumb_for                                   # noqa: E402,F401
from services.tag_lookup import seq_serial                                        # noqa: E402,F401

app = Flask(__name__)
app.config["MAX_CONTENT_LENGTH"] = 250 * 1024 * 1024   # uploads into job folders
routes.register(app)
app.after_request(gzip_response)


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
        CUSTOM.load_all(conn)                # customer data sheets set up in Tools
        v = MIG.version(conn)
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
                         production_qty(job["quantity"] or 0, job["overage_pct"] or 0), job["lpr"] or 0)
        if plan:
            insert_rolls(conn, job["id"], plan)
    if todo:
        print(f"  [DB]   set up roll tracking for {len(todo)} open jobs")


@app.errorhandler(500)
def _err500(e):
    if request.path.startswith("/api/"):
        return err("Server error. Try again; if it keeps happening, tell your Encoding Lead "
                   "(details are in the Job Manager window on the host PC).", 500)
    return e


def start_background_work():
    """Everything that runs beside the web server. Each one is a daemon thread that logs its own errors."""
    serial_startup()
    init_backup_state()
    start_backup_scheduler()
    start_template_sync()
    start_serial_keeper()
    start_auto_archive()
    start_proof_watch()
    PROOF_ENGINE.start()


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
    start_background_work()
    print(f"[APP] Job Manager {APP_VERSION} is running.")
    print(f"      On this PC open:   http://localhost:{PORT}")
    for ip in lan_ips():
        print(f"      From other PCs:    http://{ip}:{PORT}")
    print("      (Leave this window open. Closing it stops the app for everyone.)")
    if os.environ.get("JM_NO_BROWSER") != "1":
        threading.Timer(2.0, lambda: __import__("webbrowser").open(f"http://localhost:{PORT}")).start()
    try:
        from waitress import serve        # multi-user production server (pure Python, Windows-friendly)
        print("[APP] Serving with waitress")
        serve(app, host=HOST, port=PORT, threads=16)
    except ImportError:
        print("[APP] waitress not installed; using Flask's built-in server")
        app.run(host=HOST, port=PORT, debug=False, threaded=True)

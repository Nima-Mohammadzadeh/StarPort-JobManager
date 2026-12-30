"""
migrations.py — the database knows its own version
==================================================
The version is SQLite's built-in user_version number. It lives in the file itself,
so it travels with every backup and restore.

At startup run() reads the version and applies only the steps above it, in order,
each exactly once:

  * each step and its version number are saved together or not at all, so a step
    that fails leaves the database exactly as it was;
  * before a step changes a database that already holds data, a copy is saved next
    to it as  local.db.before-v<N>-<date>-<time>;
  * a database with a higher version than this app knows is refused, so an old copy
    of the app can never be run against a newer database.

Adding a change to the database
    Write a function that takes the connection and makes the change, then add it to
    the END of MIGRATIONS with the next number. Never edit or reorder a step that
    has shipped: a database that already ran it will not run it again.
"""
import base64
import hashlib
import json
import os
import re
import sqlite3
from datetime import datetime

from jobmanager import holds as HOLDS
from jobmanager import job_proof as JPROOF
from jobmanager import ready as READY
from jobmanager import roll_stops as STOPS
import serial_store as SS
import sheet_serials as SHEETS_SEQ
from jobmanager import stock_parts as STOCK


class SchemaError(Exception):
    """The database can't be brought to the version this app needs."""


class DatabaseMissing(SchemaError):
    """There is no Job Manager database where config.ini points, and none is made unasked."""


def _add_col(conn, table, col, ddl):
    if col not in [r[1] for r in conn.execute(f"PRAGMA table_info({table})")]:
        conn.execute(f"ALTER TABLE {table} ADD COLUMN {ddl}")


def _v1_baseline(conn):
    """Everything the app built up before versions existed. Databases from that time are at
    unknown points along the way, so this step checks for each table and column and adds what
    is missing. It is the only step written that way; later steps just make their change.
    Tables left over from the old app (inventory, audits, rewind, rules) are left alone."""
    conn.execute("CREATE TABLE IF NOT EXISTS _meta (key TEXT PRIMARY KEY, value TEXT NOT NULL)")
    conn.execute("INSERT OR IGNORE INTO _meta VALUES ('created_at', datetime('now'))")
    conn.execute("CREATE TABLE IF NOT EXISTS app_settings (key TEXT PRIMARY KEY, value TEXT NOT NULL)")
    conn.execute("""CREATE TABLE IF NOT EXISTS jobs (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        job_number TEXT NOT NULL UNIQUE, job_ticket TEXT,
        title TEXT NOT NULL, customer TEXT NOT NULL,
        status TEXT NOT NULL DEFAULT 'Pending', priority TEXT NOT NULL DEFAULT 'Medium',
        due_date TEXT, notes TEXT, upc TEXT, quantity INTEGER, lpr INTEGER,
        qty_db INTEGER, start_serial INTEGER, overage_pct REAL NOT NULL DEFAULT 0,
        label_size TEXT, inlay_type TEXT, part_number TEXT, po_number TEXT,
        folder_path TEXT, archived_at TEXT, created_at TEXT NOT NULL, updated_at TEXT NOT NULL)""")
    conn.execute("""CREATE TABLE IF NOT EXISTS job_rolls (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        job_id INTEGER NOT NULL REFERENCES jobs(id) ON DELETE CASCADE,
        roll_number INTEGER NOT NULL, quantity INTEGER NOT NULL,
        serial_start INTEGER, serial_end INTEGER, epc_start TEXT, epc_end TEXT,
        status TEXT NOT NULL DEFAULT 'pending', completed_at TEXT, tag_printed_at TEXT,
        notes TEXT, created_at TEXT NOT NULL, UNIQUE(job_id, roll_number))""")
    conn.execute("""CREATE TABLE IF NOT EXISTS btw_templates (
        id INTEGER PRIMARY KEY AUTOINCREMENT, name TEXT NOT NULL, file_path TEXT NOT NULL,
        description TEXT, notes TEXT, thumbnail_path TEXT,
        active INTEGER NOT NULL DEFAULT 1, created_at TEXT NOT NULL, updated_at TEXT NOT NULL)""")
    conn.execute("""CREATE TABLE IF NOT EXISTS job_notes (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        job_id INTEGER NOT NULL REFERENCES jobs(id) ON DELETE CASCADE,
        roll_number INTEGER, author TEXT, body TEXT NOT NULL,
        important INTEGER NOT NULL DEFAULT 0, created_at TEXT NOT NULL)""")
    conn.execute("CREATE INDEX IF NOT EXISTS ix_notes_job ON job_notes(job_id)")
    SS.init_additions_schema(conn)               # data added to a job after it was made
    conn.execute("""CREATE TABLE IF NOT EXISTS activity (
        id INTEGER PRIMARY KEY AUTOINCREMENT, ts TEXT NOT NULL, job_id INTEGER,
        kind TEXT NOT NULL, actor TEXT, message TEXT NOT NULL)""")
    conn.execute("CREATE INDEX IF NOT EXISTS ix_activity_job ON activity(job_id)")

    _add_col(conn, "jobs", "archived_at", "archived_at TEXT")
    _add_col(conn, "jobs", "template_path", "template_path TEXT")
    _add_col(conn, "jobs", "job_type", "job_type TEXT NOT NULL DEFAULT 'standard'")
    _add_col(conn, "jobs", "priority_rank", "priority_rank INTEGER")
    _add_col(conn, "jobs", "created_by", "created_by TEXT")
    _add_col(conn, "jobs", "completed_at", "completed_at TEXT")
    _add_col(conn, "jobs", "data_sheet", "data_sheet TEXT")      # GO2 / CDO data sheet kind on special jobs
    SS.init_schema(conn)
    SHEETS_SEQ.init_schema(conn)
    _add_col(conn, "job_rolls", "completed_by", "completed_by TEXT")
    _add_col(conn, "job_rolls", "started_at", "started_at TEXT")
    _add_col(conn, "job_rolls", "started_by", "started_by TEXT")
    _add_col(conn, "job_rolls", "paused_at", "paused_at TEXT")
    _add_col(conn, "job_rolls", "paused_by", "paused_by TEXT")
    _add_col(conn, "job_rolls", "printer", "printer TEXT")
    _add_col(conn, "btw_templates", "thumbnail_path", "thumbnail_path TEXT")
    _add_col(conn, "btw_templates", "file_size", "file_size INTEGER")
    _add_col(conn, "btw_templates", "file_mtime", "file_mtime TEXT")
    conn.execute("CREATE INDEX IF NOT EXISTS ix_jobs_ticket ON jobs(job_ticket)")
    conn.execute("CREATE INDEX IF NOT EXISTS ix_jobs_archived ON jobs(archived_at)")


def _v2_ribbon(conn):
    _add_col(conn, "jobs", "ribbon", "ribbon TEXT")


def _v3_stock_parts(conn):
    """The stock list (stock_parts.py): each STK part number's label size and inlay, starting
    from the team's stock spreadsheet."""
    STOCK.init_schema(conn)
    STOCK.seed(conn)


def _v4_material(conn):
    """Label material and ribbon color, so a job can say which ribbon it needs (ribbon.py)."""
    _add_col(conn, "jobs", "material", "material TEXT")
    _add_col(conn, "jobs", "ribbon_color", "ribbon_color TEXT")


def _v5_attention(conn):
    """Needs attention list (attention.py): whether a new job's proof was found, and lines hidden with Later."""
    _add_col(conn, "jobs", "proof_status", "proof_status TEXT")
    conn.execute("""CREATE TABLE IF NOT EXISTS attention_hidden (
        key TEXT PRIMARY KEY, until TEXT, facts TEXT, hidden_by TEXT, hidden_at TEXT NOT NULL)""")


def _v6_proofs(conn):
    """Proofs library (proof_library.py): proofs, their versions, and the log other PCs refresh from."""
    conn.execute("""CREATE TABLE IF NOT EXISTS proofs (
        id INTEGER PRIMARY KEY AUTOINCREMENT, customer TEXT NOT NULL, kind TEXT NOT NULL, item TEXT NOT NULL,
        description TEXT, client_item_code TEXT, label_size TEXT, width REAL, height REAL, inlay TEXT,
        created_at TEXT NOT NULL, updated_at TEXT NOT NULL)""")
    conn.execute("""CREATE TABLE IF NOT EXISTS proof_versions (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        proof_id INTEGER NOT NULL REFERENCES proofs(id) ON DELETE CASCADE,
        n INTEGER NOT NULL, pf_number TEXT NOT NULL UNIQUE, state TEXT NOT NULL, source TEXT NOT NULL,
        pdf_path TEXT, sha256 TEXT, spec TEXT, proof_date TEXT, notes TEXT,
        approved_by TEXT, approved_on TEXT, approval_ref TEXT,
        made_by TEXT, created_at TEXT NOT NULL, superseded_at TEXT, UNIQUE(proof_id, n))""")
    conn.execute("""CREATE TABLE IF NOT EXISTS proof_log (
        id INTEGER PRIMARY KEY AUTOINCREMENT, ts TEXT NOT NULL, proof_id INTEGER, version_id INTEGER,
        kind TEXT NOT NULL, actor TEXT, detail TEXT)""")
    conn.execute("CREATE INDEX IF NOT EXISTS idx_proofs_customer ON proofs(customer)")
    conn.execute("CREATE INDEX IF NOT EXISTS idx_proof_versions_proof ON proof_versions(proof_id)")


INLAY_ART = os.path.join(os.path.dirname(os.path.abspath(__file__)), "static", "proofs", "inlays")


def _inlay_art(name):
    """The antenna drawing that comes with the app (from Tageos's datasheets, in mm), or None."""
    try:
        with open(os.path.join(INLAY_ART, name + ".svg"), "rb") as fh:
            return "data:image/svg+xml;base64," + base64.b64encode(fh.read()).decode()
    except OSError:
        return None


def _v7_inlays(conn):
    """Inlays: the label size each one fits (a key in the proof builder) and its antenna drawing, a data URL."""
    conn.execute("CREATE TABLE IF NOT EXISTS inlays (name TEXT PRIMARY KEY, size_key TEXT, drawing TEXT)")
    conn.executemany("INSERT OR IGNORE INTO inlays (name, size_key, drawing) VALUES (?, ?, ?)", [(n, k, _inlay_art(n)) for n, k in (
        ("EOS-241-M830", "L"), ("EOS-261-M830", "Y"), ("EOS-261-M730", "Y"),
        ("EOS-430", "S"), ("EOS-300-M730", "B"), ("EOS-450-M730", "W"))])


def _v8_holds(conn):
    """Hold asks why (holds.py): one row per hold, with its reason and who it is waiting on."""
    HOLDS.init_schema(conn)


def _v9_ready(conn):
    """Ready to run checklist (ready.py): one row per tick. Jobs made before this have no checklist."""
    READY.init_schema(conn)


def _v10_requests(conn):
    """Who asked for a proof version, when it is needed, and the email's text."""
    have = {r[1] for r in conn.execute("PRAGMA table_info(proof_versions)")}
    for c in ("asked_by", "needed_by", "request"):
        if c not in have:
            conn.execute(f"ALTER TABLE proof_versions ADD COLUMN {c} TEXT")


def _v11_job_proof(conn):
    """Which proof version each job got (job_proof.py), so an outdated one can be noticed."""
    JPROOF.init_schema(conn)


def _v12_proof_facts(conn):
    """What a job's proof said when it was copied (job_proof.py), to compare with the job. Older jobs stay empty and are not compared."""
    if "proof_facts" not in {r[1] for r in conn.execute("PRAGMA table_info(jobs)")}:
        conn.execute("ALTER TABLE jobs ADD COLUMN proof_facts TEXT")


def _v13_followups(conn):
    """Follow-ups on proofs, tracked items that may not have a proof yet, and the follow-up history (proof_followups.py)."""
    conn.execute("""CREATE TABLE IF NOT EXISTS proof_tracked (
        id INTEGER PRIMARY KEY AUTOINCREMENT, customer TEXT NOT NULL, item TEXT NOT NULL, label_size TEXT,
        added_by TEXT, added_at TEXT NOT NULL)""")
    conn.execute("""CREATE TABLE IF NOT EXISTS proof_followups (
        id INTEGER PRIMARY KEY AUTOINCREMENT, proof_id INTEGER UNIQUE, tracked_id INTEGER UNIQUE,
        status TEXT NOT NULL, owner TEXT, next_date TEXT, note TEXT, rev INTEGER NOT NULL DEFAULT 1,
        updated_by TEXT, updated_at TEXT NOT NULL)""")
    conn.execute("""CREATE TABLE IF NOT EXISTS proof_followup_log (
        id INTEGER PRIMARY KEY AUTOINCREMENT, ts TEXT NOT NULL, event TEXT NOT NULL, customer TEXT, item TEXT,
        label_size TEXT, status TEXT, owner TEXT, next_date TEXT, note TEXT, actor TEXT)""")


def _v14_chosen_proof(conn):
    """The proof a person chose for a job (proof_jobs.py)."""
    _add_col(conn, "jobs", "proof_id", "proof_id INTEGER")


def _v15_proof_files(conn):
    """PDFs found in the proofs folder that are not on the Proofs screen (proof_files.py)."""
    conn.execute("""CREATE TABLE IF NOT EXISTS proof_files (
        id INTEGER PRIMARY KEY AUTOINCREMENT, path TEXT NOT NULL UNIQUE, size INTEGER, mtime REAL, sha256 TEXT, problem TEXT, hints TEXT,
        found_at TEXT NOT NULL, hidden_by TEXT, hidden_at TEXT)""")


def _v16_epc_filter(conn):
    """The EPC filter value a job's tags are encoded with. Empty on older jobs, which all used 1."""
    _add_col(conn, "jobs", "epc_filter", "epc_filter INTEGER")


def _v17_replaces(conn):
    """The other item's proof that a proof takes the place of (proof_library.set_replaces)."""
    _add_col(conn, "proofs", "replaces_id", "replaces_id INTEGER")


def _plain(inlay):
    """TX4216 M730, tx 4216-m730 and TX 4216 M730 are one inlay."""
    return re.sub(r"[\s_-]+", "", inlay or "").lower()


def _library_art(file):
    try:
        with open(os.path.join(INLAY_ART, "library", file), "rb") as fh:
            return "data:image/png;base64," + base64.b64encode(fh.read()).decode()
    except OSError:
        return None


def _v18_inlay_library(conn):
    """The inlay library (static/proofs/inlays/library): antenna pictures of the inlays the team has used, by maker's name.
    An inlay already on the list keeps its name, size and drawing; one without a drawing gets it."""
    try:
        with open(os.path.join(INLAY_ART, "library", "library.json"), encoding="utf-8") as fh:
            library = json.load(fh)
    except OSError:
        return
    have = {_plain(n): (n, d) for n, d in conn.execute("SELECT name, drawing FROM inlays")}
    for i in library:
        name, drawing = have.get(_plain(i["name"]), (None, None))
        if drawing:
            continue
        art = _library_art(i["file"])
        if name:
            conn.execute("UPDATE inlays SET drawing=? WHERE name=?", (art, name))
        else:
            conn.execute("INSERT INTO inlays (name, size_key, drawing) VALUES (?, ?, ?)", (i["name"], i["size"], art))


# What step 18 listed twice when 4.2.0 shipped: the name, the start of its drawing's SHA-256, and what it is called now (name, size,
# file), or None when the inlay was already listed under its own name.
_TWICE = (
    ("AD Sonic (one time buy)", "89594eb4a46961b7", ("AD SONIC M830", "Y", "ad-sonic-m830.png")),
    ("ALN-9710 Squig New", "200f9ac171a5a74d", None),
    ("BT508 R9P Chip Trailing", "bb5f8361fcfc83f5", ("BT508 R9P", None, "bt508-r9p.png")),
    ("Dogbone M750 Chip Trailing", "1300905888375ee5", None),
    ("EOS-241 M730-M750 Global", "ebcb13029e92beb3", None),
    ("EOS-241-M750 Chip Trailing", "54e8a298047ffeb2", ("EOS-241-M750", None, "eos-241-m750.png")),
    ("EOS-241-M830 Chip Trailing", "33dafa5c72ee6a5d", None),
    ("EOS-300-M730 Chip Trailing", "edbbb8b55e480c09", None),
    ("EOS-300-U9 Chip Leading", "8683e815f5869b55", ("EOS-300-U9", None, "eos-300-u9.png")),
    ("EOS-300-U9 Chip Trailing", "8683e815f5869b55", ("EOS-300-U9", None, "eos-300-u9.png")),
    ("EOS-340-M730 Chip Leading", "858b8bccce114099", ("EOS-340-M730", None, "eos-340-m730.png")),
    ("EOS-350-U9 Chip Leading", "990e31a4486b89b8", ("EOS-350-U9", None, "eos-350-u9.png")),
    ("EOS-402-U9 Chip Leading", "615c98c7385d2b90", ("EOS-402-U9", None, "eos-402-u9.png")),
    ("EOS-430-U9 Chip Leading", "55710d6ba1e62bc7", ("EOS-430-U9", None, "eos-430-u9.png")),
    ("EOS-500-U9 NEL", "ad23722c0a76cda4", ("EOS-500-U9", None, "eos-500-u9.png")),
    ("EOS-500-U9 WEL", "db7d3c408155d143", ("EOS-500-U9", None, "eos-500-u9.png")),
    ("EOS-510-M730 Chip Leading", "7d497b03a6345c22", ("EOS-510-M730", None, "eos-510-m730.png")),
    ("EOS-791-M730 1C", "a5f71379585a53f0", ("EOS-791-M730", None, "eos-791-m730.png")),
    ("Frog", "7285a636fd4e1790", None),
    ("Nova U8 (no logo)", "8400135dbe5b94fb", None),
    ("SLS-9024 (EOS-791)", "20d0fd701fa7997c", None),
    ("TX 9319A U9 Chip Trailing", "70e5d47939da399a", ("TX 9319A U9", None, "tx-9319a-u9.png")),
)
_OLD_SQUIG = "2d9c211d6df3d9d5"          # ALN-9710 Squig's drawing in 4.2.0; the newer one was listed as "Squig New"


def _v19_inlays_once(conn):
    """4.2.0 listed some inlays twice: turned the other way, or under a second name. Take those off the list. One that a job,
    a proof or the stock list uses stays, and so does one whose size or drawing the team has changed."""
    sha = lambda drawing: hashlib.sha256((drawing or "").encode()).hexdigest()[:16]
    used = {_plain(r[0]) for r in conn.execute("SELECT inlay_type FROM jobs UNION SELECT inlay FROM proofs UNION SELECT inlay FROM stock_parts")}
    for (spec,) in conn.execute("SELECT spec FROM proof_versions WHERE spec IS NOT NULL"):
        try:
            used.add(_plain(json.loads(spec)["fields"].get("inlay")))
        except (ValueError, TypeError, KeyError, AttributeError):
            pass
    rows = {n: (k, d) for n, k, d in conn.execute("SELECT name, size_key, drawing FROM inlays")}
    listed = {_plain(n) for n in rows}
    for name, was, now in _TWICE:
        size, drawing = rows.get(name, ("gone", None))
        if size or sha(drawing) != was or _plain(name) in used:
            continue
        conn.execute("DELETE FROM inlays WHERE name=?", (name,))
        if now and _plain(now[0]) not in listed:
            conn.execute("INSERT INTO inlays (name, size_key, drawing) VALUES (?, ?, ?)", (now[0], now[1], _library_art(now[2])))
            listed.add(_plain(now[0]))
    new = _library_art("aln-9710-squig.png")
    if new and sha(rows.get("ALN-9710 Squig", ("", None))[1]) == _OLD_SQUIG:
        conn.execute("UPDATE inlays SET drawing=? WHERE name='ALN-9710 Squig'", (new,))


def _v20_roll_stops(conn):
    """Why each roll was stopped partway, for how long, and how many labels were damaged (roll_stops.py)."""
    STOPS.init_schema(conn)


# restore_backup.py runs every step on a backup's database, and the app may then run it again: a step must be safe to run twice.
# (version, what it does, function). Add new steps at the end; never change one that has shipped.
MIGRATIONS = [
    (1, "tables and columns as of Job Manager 3.3", _v1_baseline),
    (2, "ribbon saved with each job", _v2_ribbon),
    (3, "stock list: label size and inlay for each stock part number", _v3_stock_parts),
    (4, "label material and ribbon color on jobs", _v4_material),
    (5, "needs attention: proof result on jobs, hidden lines", _v5_attention),
    (6, "proofs library: proofs, versions, log", _v6_proofs),
    (7, "inlays: label size and antenna drawing", _v7_inlays),
    (8, "holds: reason and who the job is waiting on", _v8_holds),
    (9, "ready to run checklist: ticks, and when a job passed", _v9_ready),
    (10, "proof requests: who asked, needed by, and the email", _v10_requests),
    (11, "the proof version each job got", _v11_job_proof),
    (12, "what each job's proof said when it was copied", _v12_proof_facts),
    (13, "proof follow-ups, tracked items and their history", _v13_followups),
    (14, "the proof chosen for a job", _v14_chosen_proof),
    (15, "new proof PDFs found in the folder", _v15_proof_files),
    (16, "the EPC filter value of each job", _v16_epc_filter),
    (17, "proofs that replace another item's proof", _v17_replaces),
    (18, "inlay library: names and antenna drawings", _v18_inlay_library),
    (19, "inlay library: each inlay listed once", _v19_inlays_once),
    (20, "why rolls were stopped", _v20_roll_stops),
]
LATEST = MIGRATIONS[-1][0]


def version(conn) -> int:
    return conn.execute("PRAGMA user_version").fetchone()[0]


def _has_data(conn) -> bool:
    return conn.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='jobs'").fetchone() is not None


def _safety_copy(conn, db_path, target) -> str:
    dest = f"{db_path}.before-v{target}-{datetime.now():%Y%m%d-%H%M%S}"
    out = sqlite3.connect(dest)
    try:
        conn.backup(out)
    finally:
        out.close()
    return dest


def run(conn, db_path=None, after=None, log=print) -> list:
    """Bring the database up to LATEST. Returns the versions applied (empty when up to date).
    after: {version: function(conn)} run inside that step, after its changes and before the version
    is saved (the app uses it for the one-time data repairs that go with version 1)."""
    steps = sorted(MIGRATIONS)
    if [v for v, _, _ in steps] != list(range(1, len(steps) + 1)) or steps[-1][0] != LATEST:
        raise SchemaError("migrations.MIGRATIONS must be numbered 1, 2, 3... with no gaps.")
    have = version(conn)
    if have > LATEST:
        raise SchemaError(
            f"This database is version {have}, but this copy of Job Manager only knows up to version {LATEST}. "
            "It was last used by a newer copy of the app. Start the newer copy; nothing was changed.")
    applied = []
    existed = _has_data(conn)      # a database made in this very run has nothing worth a safety copy
    for v, what, fn in steps:
        if v <= have:
            continue
        if db_path and v > 1 and existed:
            log(f"  [DB]   safety copy before version {v}: {_safety_copy(conn, db_path, v)}")
        try:
            conn.execute("BEGIN IMMEDIATE")
            fn(conn)
            if after and v in after:
                after[v](conn)
            conn.execute(f"PRAGMA user_version={int(v)}")
            conn.commit()
        except Exception as e:
            conn.rollback()
            raise SchemaError(f"Updating the database to version {v} ({what}) failed: {e}. "
                              f"Nothing was changed; the database is still version {version(conn)}.") from e
        applied.append(v)
        log(f"  [DB]   updated to version {v}: {what}")
    return applied

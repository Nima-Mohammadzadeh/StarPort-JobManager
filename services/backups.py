"""
Backups: the snapshot zip (see backup.py), its check, the schedule and the health shown in the header.
"""
import os
import threading
import time
from datetime import datetime

from config import HERE, CONFIG_INI, DB_PATH, SERIAL_REGISTRY_DIR, THUMBNAIL_DIR, Z_DRIVE_BASE
import backup
import serial_store as SS
import sheet_serials as SHEETS_SEQ
from services.serial_upkeep import log_conflicts
from services.settings import get_settings
from services.common import app_version
from safe import explain


_backup_lock = threading.Lock()


BACKUP_DEFAULT_DIR = os.path.join(HERE, "backups")


BACKUP_STARTUP_DELAY = 30            # seconds after start before an overdue backup is taken


_STARTED = time.time()


backup_state = {"last_ok_at": None, "last_file": None, "last_error": None, "last_error_at": None, "verify": None}


def backup_dir_effective(s=None):
    """The configured backup folder, or a 'backups' folder next to the app so that a backup
    always exists. A folder on this PC survives a bad edit or a corrupt file but not the loss
    of the PC, so the Data panel warns until a folder on the share is set."""
    s = s or get_settings()
    return s["backup_dir"] or BACKUP_DEFAULT_DIR


def list_backups(bdir):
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
                log_conflicts(SS.sync_pending()["conflicts"])
                SS.repair_all()
            name = _unique_name(bdir, label)
            part = os.path.join(bdir, f".{name}.part")
            backup.write_snapshot(part, db_path=DB_PATH, registry_dir=SERIAL_REGISTRY_DIR,
                                  thumbnail_dir=THUMBNAIL_DIR, config_ini=CONFIG_INI,
                                  journal_path=SS.journal_path(), job_folder_base=Z_DRIVE_BASE,
                                  app_version=app_version(), serial_lock=SS._lock,
                                  sheet_lock=SHEETS_SEQ._lock, sheet_journal_path=SHEETS_SEQ._journal_file())
            check = backup.verify_backup(part)
            check["file"] = name
            if check["ok"]:
                os.replace(part, os.path.join(bdir, name)); part = None
                backup_state.update(last_file=name, verify=check, last_ok_at=time.time(), last_error=None)
                for old in list_backups(bdir)[:-max(s["backup_keep"], 5)]:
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
            backup_state.update(verify=check, last_error=msg, last_error_at=time.time())
            return {"success": False, "error": msg, "file": failed, "verify": check}
        except Exception as e:
            backup_state.update(last_error=explain(e), last_error_at=time.time())
            return {"success": False, "error": explain(e)}
        finally:
            if part and os.path.exists(part):
                try: os.remove(part)
                except OSError: pass


def dir_ok(d):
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
        zips = list_backups(backup_dir_effective())
        if zips:
            p = os.path.join(backup_dir_effective(), zips[-1])
            backup_state.update(last_file=zips[-1], last_ok_at=os.path.getmtime(p))
    except OSError:
        pass


def backup_age_hours():
    t = backup_state["last_ok_at"]
    return None if t is None else max(0.0, (time.time() - t) / 3600.0)


def fmt_age(h):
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
    st, age = backup_state, backup_age_hours()
    if st["last_error_at"] and (st["last_ok_at"] is None or st["last_error_at"] > st["last_ok_at"]):
        return {"level": "bad", "text": "Last backup failed"}
    if age is None:
        if s["backup_auto"] and time.time() - _STARTED < 180:
            return {"level": "warn", "text": "First backup is being made"}
        return {"level": "bad", "text": "No backup yet"}
    if age > s["backup_interval_hours"] * 2 + 1:
        return {"level": "bad", "text": f"Last backup {fmt_age(age)}"}
    if not s["backup_auto"]:
        return {"level": "warn", "text": "Automatic backups are off"}
    if not s["backup_dir"]:
        return {"level": "warn", "text": "Backups are on this PC only"}
    return {"level": "ok", "text": f"Backed up {fmt_age(age)}"}


def fmt_size(n):
    return f"{n / 1048576:.1f} MB" if n >= 1048576 else f"{max(1, round(n / 1024))} KB"


def file_info(path):
    try:
        st = os.stat(path)
        return {"exists": True, "size": st.st_size, "modified": datetime.fromtimestamp(st.st_mtime).strftime("%Y-%m-%d %H:%M")}
    except OSError:
        return {"exists": False}


_sched = {"stop": threading.Event(), "thread": None}


def _backup_overdue(interval_hours):
    age = backup_age_hours()
    return age is None or age >= interval_hours


_sched_lock = threading.Lock()


def start_backup_scheduler():
    """(Re)start the backup timer with the current settings. Saving Settings calls this too,
    so it is locked: two saves at once can't leave two timers running."""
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

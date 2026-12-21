"""
Settings, backups and the Data panel.
"""
import os

from flask import Blueprint, jsonify, request

from config import CONFIG_INI, DB_PATH, SERIAL_REGISTRY_DIR, THUMBNAIL_DIR, Z_DRIVE_BASE, Z_IS_DEFAULT
import db as DB
import serial_store as SS
from routes.common import err
from services.backups import backup_age_hours, backup_state, dir_ok, file_info, fmt_age, fmt_size, list_backups, backup_dir_effective, backup_health, make_backup, start_backup_scheduler, verify_backup
from services.serial_upkeep import registry_gap_count
from services.settings import clean_encoders, clean_printers, get_settings


bp = Blueprint("settings", __name__)


@bp.route("/api/settings", methods=["POST"])
def api_settings_save():
    data = request.get_json(silent=True) or {}
    allowed = {"btw_template_dir", "default_overage_pct", "backup_dir",
               "backup_interval_hours", "backup_auto", "backup_keep", "rewind_base_url", "printers",
               "encoders", "auto_archive_hours", "auto_archive_cancelled"}
    with DB.connect() as conn:
        for k, v in data.items():
            if k in allowed:
                if k in ("backup_auto", "auto_archive_cancelled"):
                    v = "1" if v in (True, "1", 1, "true") else "0"
                if k == "printers":
                    v = clean_printers(v)
                if k == "encoders":
                    v = clean_encoders(v)
                if k == "auto_archive_hours":
                    try:
                        v = max(0, min(8760, int(float(v))))
                    except (TypeError, ValueError):
                        v = 32
                conn.execute("INSERT OR REPLACE INTO app_settings (key, value) VALUES (?, ?)", (k, str(v).strip()))
        conn.commit()
    SS.set_journal_dir(get_settings()["backup_dir"])
    start_backup_scheduler()
    return jsonify({"success": True, "settings": get_settings()})


@bp.route("/api/backups")
def api_backups():
    s = get_settings(); bdir = backup_dir_effective(s)
    files = []
    reachable = dir_ok(bdir)
    for f in reversed(list_backups(bdir)):
        info = file_info(os.path.join(bdir, f))
        files.append({"file": f, "size_kb": round(info.get("size", 0) / 1024, 1), "modified": info.get("modified")})
    return jsonify({"dir": bdir, "explicit": bool(s["backup_dir"]), "reachable": reachable, "backups": files[:30]})


@bp.route("/api/backups", methods=["POST"])
def api_backup_now():
    r = make_backup("manual")
    return jsonify(r) if r["success"] else err(r["error"], 500)


@bp.route("/api/backups/verify", methods=["POST"])
def api_backup_verify():
    """Check the newest backup the way a restore would open it."""
    bdir = backup_dir_effective()
    zips = list_backups(bdir)
    if not zips:
        return err("There is no backup to check yet", 404)
    v = verify_backup(os.path.join(bdir, zips[-1]))
    backup_state["verify"] = v
    return jsonify(v)


@bp.route("/api/data/status")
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
    db, jp = file_info(DB_PATH), SS.journal_path()
    jinfo = file_info(jp) if jp else {"exists": False}
    tdir = s["btw_template_dir"]
    ok_lv = lambda good: "ok" if good else "bad"
    stores = [
        {"key": "db", "name": "App database", "path": DB_PATH, "level": ok_lv(db["exists"]),
         "holds": "Jobs, rolls, notes, activity, the template index, settings, and a copy of every serial range",
         "status": (f"{fmt_size(db['size'])}, changed {db['modified']}" if db["exists"] else "Not found"),
         "detail": f"{counts['jobs']:,} jobs, {counts['rolls']:,} rolls, {counts['notes']:,} notes, {counts['activity']:,} activity lines",
         "backup": "Yes, in every backup"},
        {"key": "registry", "name": "Serial registry", "path": SERIAL_REGISTRY_DIR, "level": ok_lv(h["registry_ok"]),
         "holds": "The primary record of every serial range, one text file per UPC",
         "status": (f"{reg_files:,} UPC files" if h["registry_ok"] else "Not reachable"),
         "detail": f"{counts['serial_ranges']:,} ranges also copied in the app database", "backup": "Yes, in every backup"},
        {"key": "journal", "name": "Serial journal", "path": jp or "Off: set a backup folder on the share",
         "level": "ok" if (jp and jinfo["exists"]) else ("warn" if not jp else "bad"),
         "holds": "An off-PC copy of every serial range, appended as it is made",
         "status": (f"{fmt_size(jinfo['size'])}, changed {jinfo['modified']}" if jinfo["exists"] else ("Not created yet" if jp else "Off")),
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
    zips = list_backups(bdir)
    newest = None
    if zips:
        info = file_info(os.path.join(bdir, zips[-1]))
        newest = {"file": zips[-1], "modified": info.get("modified"), "size": fmt_size(info.get("size", 0))}
    age = backup_age_hours()
    health = backup_health(s)
    backups = {"dir": bdir, "explicit": bool(s["backup_dir"]), "reachable": dir_ok(bdir), "auto": s["backup_auto"],
               "interval_hours": s["backup_interval_hours"], "keep": s["backup_keep"], "count": len(zips),
               "newest": newest, "age_text": fmt_age(age), "verify": backup_state["verify"],
               "last_error": backup_state["last_error"]}
    warnings = []
    if health["level"] != "ok":
        txt = {"Backups are on this PC only": "Backups are being saved on this PC only. That protects against a bad edit or a corrupt "
               "file, not against losing the PC. Set a backup folder on the share below; it also switches on the serial journal.",
               "Last backup failed": f"The last backup failed: {backup_state['last_error']}"}.get(health["text"], health["text"] + ".")
        warnings.append({"level": health["level"], "text": txt})
    if not backups["reachable"]:
        warnings.append({"level": "bad", "text": f"The backup folder can't be reached: {bdir}"})
    if not h["registry_ok"]:
        warnings.append({"level": "bad", "text": f"The serial registry can't be reached: {h['registry_message']}"})
    if registry_gap_count["n"]:
        warnings.append({"level": "bad", "text": f"{registry_gap_count['n']} UPC(s) have jobs past the end of their registry file: the old app's serial_registry folder was probably not copied."})
    if h["conflicts"]:
        warnings.append({"level": "bad", "text": f"{len(h['conflicts'])} serial conflict(s) need review on the Tools page."})
    if s["backup_dir"] and not h["journal_ok"]:
        warnings.append({"level": "warn", "text": "The serial journal folder can't be reached, so ranges are not being copied there."})
    if Z_IS_DEFAULT:
        warnings.append({"level": "warn", "text": "Job folders are being created on this PC only. Set z_drive_base in config.ini to the shared folder."})
    return jsonify({"stores": stores, "backups": backups, "warnings": warnings, "health": health, "counts": counts})

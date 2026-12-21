"""
Keeping the serial records in step: startup checks, the background sync and conflict logging.
"""
import threading
import time

import db as DB
import serial_store as SS
from services.common import log_activity
from services.settings import get_settings


registry_gap_count = {"n": 0}


def serial_health() -> dict:
    """The serial store's health plus the startup registry-gap count (header light, Data panel, /api/stamp)."""
    return {**SS.health(), "registry_gaps": registry_gap_count["n"]}


def serial_startup():
    SS.set_journal_dir(get_settings()["backup_dir"])
    ok, msg = SS.registry_ok(force=True)
    if not ok:
        print(f"  [SER] WARNING serial registry not reachable: {msg}")
        return
    gaps = SS.registry_gaps()
    if gaps:
        registry_gap_count["n"] = len(gaps)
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
    log_conflicts(synced["conflicts"])


def log_conflicts(conflicts):
    if not conflicts:
        return
    with DB.connect() as conn:
        for c in conflicts:
            log_activity(conn, "serial_conflict", None,
                         f"SERIAL CONFLICT: {c['job_number']} took {c['start']:,}–{c['end']:,} for UPC {c['upc']} while "
                         f"the registry was offline, and {', '.join(c['clashes_with'])} used an overlapping range. "
                         "Check before encoding.", "System")
        conn.commit()


def start_serial_keeper():
    def run():
        while True:
            time.sleep(60)
            try:
                if SS.health()["pending"]:
                    log_conflicts(SS.sync_pending()["conflicts"])
            except Exception as e:
                print(f"  [SER] sync failed: {e}")
    threading.Thread(target=run, daemon=True, name="serial-keeper").start()

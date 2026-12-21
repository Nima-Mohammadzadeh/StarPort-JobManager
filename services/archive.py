"""
Auto-archive: completed jobs move to the archive after the hours set in Settings.
"""
import threading
import time
from datetime import datetime
from datetime import timedelta

import db as DB
from services.common import job_label, log_activity, now_str
from services.jobs import bump_priority, renumber_priority
from services.settings import get_settings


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
            renumber_priority(conn); bump_priority(conn)
        conn.commit()
    return len(jobs)


def start_auto_archive():
    def run():
        while True:
            try:
                n = auto_archive_completed()
                if n:
                    print(f"  [ARCHIVE] {n} finished job(s) archived automatically")
            except Exception as e:
                print(f"  [ARCHIVE] auto-archive failed: {e}")
            time.sleep(600)
    threading.Thread(target=run, daemon=True, name="auto-archive").start()

"""
Roll tracking: starting, pausing, finishing and reopening rolls, and keeping the job status in step.
"""
import db as DB
import db_guide as DBG
from services.common import fail, job_label, log_activity, now_str
from services.jobs import load_job, db_guide, ensure_rolls


def _db_need_answer(problem, need, printer):
    """409 asking the encoder to confirm a database before the roll action goes through."""
    f = need[0]
    seg = f.get("seg") or {}
    recs = f"records {seg['from']:,}\u2013{seg['to']:,}" if seg else ""
    if problem == "db_change":
        msg = (f"Load {DBG.file_words(f)} on {printer or 'the printer'} before roll {f['roll_number']} starts"
               + (f" ({recs})." if recs else "."))
    else:
        msg = (f"Roll {f['roll_number']} crosses into {DBG.file_words(f)} at label {seg.get('at', 1):,}. "
               "Confirm you switched to it before completing the roll.")
    return fail(msg, 409, problem=problem, need=[{k: v for k, v in x.items() if k != "missing"} for x in need])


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


def roll_edit_blocked(job):
    """Roll changes make no sense on a cancelled or archived job. Returns a refusal (body, status), or None."""
    if job.get("archived_at"):
        return fail("This job is archived. Move it back to jobs before changing its rolls.", 409)
    if job["status"] == "Cancelled":
        return fail("This job is cancelled. Reopen it before changing its rolls.", 409)
    return None


def reopen_if_rolls_unfinished(conn, job, who):
    """A Complete job with a roll that is no longer done goes back to In Progress, so it shows up on the
    floor and rewind lists again and auto-archive leaves it alone. (Setting Complete stays the user's job.)"""
    if job["status"] != "Complete":
        return False
    open_rolls = conn.execute("SELECT COUNT(*) FROM job_rolls WHERE job_id=? AND status NOT IN ('complete','verified')",
                              (job["id"],)).fetchone()[0]
    if not open_rolls:
        return False
    conn.execute("UPDATE jobs SET status='In Progress', completed_at=NULL WHERE id=?", (job["id"],))
    log_activity(conn, "status", job["id"], f"{job_label(job)} set to In Progress (a roll was reopened)", who)
    return True


def lock_job(conn, job_id):
    """Take SQLite's write lock now (BEGIN IMMEDIATE) and re-read the job under it, so a
    read-check-write on rolls can't interleave with another request. Commits anything
    pending first (ensure_rolls commits). Released by the caller's conn.commit()."""
    conn.commit()
    conn.execute("BEGIN IMMEDIATE")
    return load_job(conn, job_id)


def set_rolls(job_id, nums, status, who, note="", db_ack=None):
    """Roll states: pending (not started) → running (in progress) ⇄ paused → complete.
    Any state can be reset to pending. An optional note (e.g. why it was paused) is
    saved on the roll.

    db_ack: set by the one-roll Complete. A roll that crosses into the next database file can only be completed once
    the switch is confirmed, here (db_ack lists the file keys) or earlier with Confirm switch. The bulk and catch-up
    tools are for the office and don't ask."""
    if status not in ("pending", "running", "paused", "complete"):
        return fail("Unknown roll status")
    with DB.connect() as conn:
        job = load_job(conn, job_id)
        if not job:
            return fail("Job not found", 404)
        if (blocked := roll_edit_blocked(job)):
            return blocked
        ensure_rolls(conn, job)
        job = lock_job(conn, job_id)
        if not job:
            return fail("Job not found", 404)
        ts, changed, words = now_str(), [], []
        if db_ack is not None and status == "complete" and len(nums) == 1:
            row = conn.execute("SELECT status, printer FROM job_rolls WHERE job_id=? AND roll_number=?",
                               (job_id, nums[0])).fetchone()
            if row and row["status"] not in ("complete", "verified"):
                need = DBG.complete_need(db_guide(conn, job), nums[0])
                acked = {str(k) for k in (db_ack if isinstance(db_ack, list) else [db_ack])}
                if any(f["key"] not in acked for f in need):
                    conn.rollback()
                    return _db_need_answer("db_switch", need, row["printer"])
                for f in need:
                    DBG.record(conn, job_id, "switch", ts, who, nums[0], row["printer"], f["key"], f["name"])
                    log_activity(conn, "db_load", job_id, f"{job_label(job)}: roll {nums[0]} switched to {f['label']}"
                                 + (f" on {row['printer']}" if row["printer"] else ""), who)
        for n in nums:
            row = conn.execute("SELECT status FROM job_rolls WHERE job_id=? AND roll_number=?", (job_id, n)).fetchone()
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
                words.append({"paused": "left in progress", "complete": "reopened"}.get(before, "left in progress"))
            elif status == "paused":
                conn.execute("""UPDATE job_rolls SET status='paused', paused_at=?, paused_by=?,
                started_at=COALESCE(started_at, ?), started_by=COALESCE(started_by, ?), completed_at=NULL, completed_by=NULL
                WHERE job_id=? AND roll_number=?""", (ts, who, ts, who, job_id, n))
                words.append("paused")
            else:
                conn.execute("""UPDATE job_rolls SET status='pending', started_at=NULL, started_by=NULL,
                paused_at=NULL, paused_by=NULL, completed_at=NULL, completed_by=NULL, printer=NULL
                WHERE job_id=? AND roll_number=?""", (job_id, n))
                words.append("reset to not started")
            changed.append(n)
        if changed:
            if status in ("running", "paused", "complete") and job["status"] == "Pending":
                conn.execute("UPDATE jobs SET status='In Progress' WHERE id=?", (job_id,))
            conn.execute("UPDATE jobs SET updated_at=? WHERE id=?", (ts, job_id))
            reopen_if_rolls_unfinished(conn, job, who)
            if note and len(changed) == 1:
                conn.execute("INSERT INTO job_notes (job_id, roll_number, author, body, important, created_at)"
                             " VALUES (?,?,?,?,0,?)", (job_id, changed[0], who, note, ts))
            word = words[0] if len(set(words)) == 1 else {"complete": "done", "running": "started",
                                                          "paused": "paused", "pending": "reset"}[status]
            label = "roll" if len(changed) == 1 else "rolls"
            kind = {"complete": "roll", "running": "roll_start", "paused": "roll_pause", "pending": "roll_undo"}[status]
            log_activity(conn, kind, job_id, f"{job_label(job)}: {label} {_ranges(changed)} {word}"
                         + (f" — {note[:80]}" if note else "") + roll_progress(conn, job_id), who)
        conn.commit()
    return {"success": True, "changed": changed}, 200


def roll_progress(conn, job_id):
    r = conn.execute("""SELECT COUNT(*) t, SUM(status IN ('complete','verified')) d
                        FROM job_rolls WHERE job_id=?""", (job_id,)).fetchone()
    return f" ({r['d'] or 0} of {r['t']})" if r["t"] else ""

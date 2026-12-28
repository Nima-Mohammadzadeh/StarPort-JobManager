"""
job_progress.py: where a job is, from created to archived
=========================================================
Worked out from the job, its rolls, its checklist, its hold and the activity log each time it is asked for. Nothing is
stored and nothing is changed, so the line can't disagree with the job.

view() returns {"now", "label", "next", "outstanding", "rolls", "stages"}. Each stage has a state:
  done      it happened
  active    this is the job's current step
  blocked   the current step, but the job is on hold or cancelled
  pending   not reached yet
  skipped   the job moved on without it, or the app has no record of it
Stages that don't apply to a job are left out: no checklist on older jobs, no encoding or rewind on a job without rolls.
"""
from datetime import datetime, timedelta

from jobmanager import holds as HOLDS

DONE = ("complete", "verified")
# key, title, short name for the line
STAGES = [
    ("created", "Job created", "Created"),
    ("ready", "Production ready", "Ready"),
    ("started", "Job started", "Started"),
    ("encoding", "Encoding", "Encoding"),
    ("check", "Rewind and quality check", "Rewind check"),
    ("complete", "Job complete", "Complete"),
    ("archived", "Archived", "Archived"),
]


def counts(rolls):
    """How far the rolls are. Also for anything else that needs roll progress, so there is one way to count it."""
    n = lambda *st: sum(r["status"] in st for r in rolls)
    done = n(*DONE)
    return {"total": len(rolls), "done": done, "left": len(rolls) - done, "running": n("running"), "paused": n("paused"),
            "verified": n("verified"), "labels_total": sum(r["quantity"] for r in rolls),
            "labels_done": sum(r["quantity"] for r in rolls if r["status"] in DONE)}


# ---------------------------------------------------------------- reading
_START = "(kind IN ('roll_start','roll') OR (kind='status' AND message LIKE '%set to In Progress%'))"


def _started_log(conn, job_id):
    """When the job was first started, from the activity log. Anything before it was last set back to Pending is a start
    that was undone."""
    return conn.execute(f"""SELECT MIN(ts) FROM activity WHERE job_id=? AND {_START} AND id > IFNULL(
                            (SELECT MAX(id) FROM activity WHERE job_id=? AND kind='status' AND message LIKE '%set to Pending%'), 0)""",
                        (job_id, job_id)).fetchone()[0]


def started(conn, job, rolls, hold=None):
    """(has it started, when). The time is None when nothing recorded it, as on some imported jobs."""
    touched, log = any(r["status"] != "pending" for r in rolls), _started_log(conn, job["id"])
    if job["status"] in ("In Progress", "Complete"):
        yes = True
    elif job["status"] == "On Hold" and hold and hold["reason"]:
        yes = HOLDS.resume_to(conn, job) == "In Progress"
    elif job["status"] in ("On Hold", "Cancelled"):
        yes = touched or bool(log)
    else:
        yes = touched
    times = [t for t in [log, *(r["started_at"] for r in rolls if r["status"] != "pending")] if t]
    return yes, (min(times) if times else job.get("ready_at")) if yes else None


def _s(n):
    return "" if n == 1 else "s"


def _numbers(rolls):
    ns = [str(r["roll_number"]) for r in rolls]
    ns = ns if len(ns) <= 3 else [*ns[:3], f"{len(ns) - 3} more"]
    return " and ".join([p for p in (", ".join(ns[:-1]), ns[-1]) if p])


def _next_roll(rolls):
    """What an encoder does next, while rolls are left."""
    of = lambda st: [r for r in rolls if r["status"] == st]
    running, paused = of("running"), of("paused")
    if running:
        return f"Finish roll{_s(len(running))} {_numbers(running)}"
    if paused:
        return f"Finish roll{_s(len(paused))} {_numbers(paused)}, left in progress"
    return f"Start roll {of('pending')[0]['roll_number']}"


def _archive_time(job, hours):
    try:
        t = datetime.fromisoformat(str(job["completed_at"])[:19]) + timedelta(hours=hours)
    except (ValueError, OverflowError):
        return ""
    return f"Moves to the Archive by itself after {t:%m/%d %H:%M}"


def view(conn, job, rolls, hold=None, ready=None, proof=None, archive_hours=0):
    """The job's line. hold, ready and proof are what holds.view, ready.view and job_proof.view gave for this job."""
    status, c = job["status"], counts(rolls)
    archived, complete = bool(job["archived_at"]), status == "Complete"
    is_started, start_time = started(conn, job, rolls, hold)
    left = [l for l in ready["lines"] if not l["done"]] if ready and ready["state"] == "open" else []

    out = {}
    def stage(key, done, detail="", at=None, by=None, go=None):
        out[key] = {"done": bool(done), "detail": detail, "at": at if done else None, "by": by if done else None, "go": go}

    stage("created", True, at=job["created_at"], by=job.get("created_by"))
    if ready:
        ticks = [l["at"] for l in ready["lines"] if l["at"]]
        stage("ready", not left, f"{ready['done']} of {ready['total']} checks closed", go="ready",
              at=ready["at"] or max(ticks, default=None))
    stage("started", is_started, at=start_time)
    if rolls:
        more = [f"{c[k]} {word}" for k, word in (("running", "running"), ("paused", "left in progress")) if c[k]]
        last = max((r for r in rolls if r["status"] in DONE and r["completed_at"]), key=lambda r: r["completed_at"], default=None)
        stage("encoding", not c["left"], ", ".join([f"{c['done']} of {c['total']} roll{_s(c['total'])} done", *more]),
              at=last and last["completed_at"], by=last and last["completed_by"], go="rolls")
        # The rewind page only looks tags up. Nothing records that a roll was checked, so this never says it was;
        # 'verified' rolls come from the old app, which did record it.
        checked = c["verified"] == c["total"]
        stage("check", checked, f"{c['verified']} of {c['total']} rolls checked" if c["verified"]
              else "Job Manager doesn't record this check", go="rewind")
    stage("complete", complete, at=job.get("completed_at"))
    stage("archived", archived, at=job["archived_at"], go="archive" if archived else None,
          detail=_archive_time(job, archive_hours) if complete and not archived and not c["left"] and archive_hours > 0 else "")

    # Where the job is now: the first step that isn't done. A finished or archived job has none.
    now = None if complete or archived else next(k for k, s in out.items() if not s["done"])
    if complete or archived:
        for k, s in out.items():
            if not s["done"] and k != "archived":
                s["skipped"] = True
        if rolls and c["left"]:
            out["encoding"]["detail"] += f". {'Completed' if complete else 'Archived'} with {c['left']} not done"
    stopped = status in ("On Hold", "Cancelled")
    stages = []
    for key, title, short in STAGES:
        if key in out:
            s = out[key]
            state = ("done" if s.pop("done") else "skipped" if s.pop("skipped", False)
                     else ("blocked" if stopped else "active") if key == now else "pending")
            stages.append({"key": key, "title": title, "short": short, "state": state, **s})

    outstanding = []
    if status not in ("Complete", "Cancelled") and not archived:
        if hold:
            outstanding.append(f"On hold: {HOLDS.summary(hold)}")
        outstanding += [l["title"] for l in left]
        if proof and proof.get("stale"):
            outstanding.append(proof["title"])
        if is_started and c["left"]:
            outstanding.append(f"{c['left']} roll{_s(c['left'])} not done")
    elif complete and not archived and c["left"]:
        outstanding.append(f"{c['left']} roll{_s(c['left'])} not done, so it won't move to the Archive by itself")

    return {"now": now, "label": "Archived" if archived else status if stopped or complete else _title(now),
            "next": _next(job, now, rolls, left, hold), "outstanding": outstanding, "rolls": c, "stages": stages}


def _title(key):
    return next(title for k, title, _ in STAGES if k == key)


def _next(job, now, rolls, left, hold):
    """{"text", "go"}: the one thing to do next. None when the job is finished."""
    if not now:
        return None
    if job["status"] == "Cancelled":
        return {"text": "Nothing. Reopen the job if it was cancelled by mistake", "go": None}
    if job["status"] == "On Hold":
        who = f"Waiting on {hold['waiting_on']}. " if hold and hold["reason"] else "Add why it's on hold. "
        return {"text": who + "Press Resume job when it can go on", "go": None}
    return {"ready": lambda: {"text": f"Close {len(left)} check{_s(len(left))}: " + ", ".join(l["title"] for l in left), "go": "ready"},
            "started": lambda: {"text": "Press Start job", "go": None},
            "encoding": lambda: {"text": _next_roll(rolls), "go": "rolls"},
            "check": lambda: {"text": "Check the rewound rolls, then mark the job complete", "go": "rewind"},
            "complete": lambda: {"text": "Mark the job complete" + ("" if rolls else " once the work is finished"), "go": None}}[now]()

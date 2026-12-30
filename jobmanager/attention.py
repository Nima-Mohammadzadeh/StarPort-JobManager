"""
attention.py — the Needs attention list on the Jobs screen
==========================================================
Worked out fresh from the database on every request, so nothing here can go stale. Only the old templates come from
job_template.py, which reads the files every few minutes. Each rule is a function
that returns the lines it finds; items() puts them in order. Later (hiding a line for a while) is stored in
the attention_hidden table and applied by split().

Only open jobs count: Pending, In Progress or On Hold, and not archived (a quality problem counts until it is fixed). A question counts on any job. "Today" is the host PC's local date.
"""
import json
import re
from datetime import datetime, timedelta

from jobmanager import closed_days as CLOSED
from jobmanager import holds as HOLDS
from jobmanager import job_proof as JPROOF
from jobmanager import job_template as JTPL
from jobmanager import quality as QUALITY
from jobmanager import questions as ASK
from jobmanager.proofs import proof_library as PLIB
from jobmanager.holds import next_working_day

KINDS = ["template", "running", "complete", "hold", "due", "proof", "quality", "question", "late"]          # an old template first: it can print wrong labels
NO_LATER = ("question",)                 # stays in sight until it is dealt with
OPEN = "j.status IN ('Pending','In Progress','On Hold') AND j.archived_at IS NULL"
DONE = ("complete", "verified")


def due_iso(s):
    """YYYY-MM-DD from a due date typed either way (2026-12-21 or 12/21/26), like dueIso() in index.html."""
    if not s:
        return None
    s = str(s).strip()
    if re.match(r"^\d{4}-\d{2}-\d{2}", s):
        iso = s[:10]
    else:
        m = re.match(r"^(\d{1,2})[/.](\d{1,2})[/.](\d{2,4})$", s)
        if not m:
            return None
        y = "20" + m.group(3) if len(m.group(3)) == 2 else m.group(3)
        iso = f"{y}-{int(m.group(1)):02d}-{int(m.group(2)):02d}"
    try:
        datetime.strptime(iso, "%Y-%m-%d")
    except ValueError:
        return None
    return iso


def _ts(s):
    """The app writes "YYYY-MM-DD HH:MM:SS"; imported rows may differ. None when it can't be read."""
    try:
        return datetime.fromisoformat(str(s).strip()[:19])
    except ValueError:
        return None


def _when(ts, now):
    t = _ts(ts)
    if t is None:
        return str(ts)
    if t.date() == now.date():
        return f"today {t:%H:%M}"
    if t.date() == now.date() - timedelta(days=1):
        return f"yesterday {t:%H:%M}"
    return f"{t:%m/%d %H:%M}"


def _facts(v):
    return json.dumps(v, sort_keys=True)


def _join(*parts):
    return " · ".join(p for p in parts if p)


def _item(kind, job, text, detail, action, facts):
    return {"key": f"{kind}:{job['id']}", "kind": kind, "job_id": job["id"],
            "ticket": job["job_ticket"] or job["job_number"], "customer": job["customer"],
            "text": text, "detail": detail, "action": action, "facts": _facts(facts),
            "due": due_iso(job["due_date"]), "folder_path": job["folder_path"]}


def _open_jobs(conn):
    return [dict(r) for r in conn.execute(f"SELECT j.* FROM jobs j WHERE {OPEN}")]


def _rolls(conn):
    by = {}
    for r in conn.execute(f"""SELECT r.* FROM job_rolls r JOIN jobs j ON j.id=r.job_id WHERE {OPEN}
                              ORDER BY r.roll_number"""):
        by.setdefault(r["job_id"], []).append(dict(r))
    return by


def _numbers(ns):
    ns = [str(n) for n in ns]
    return ns[0] if len(ns) == 1 else ", ".join(ns[:-1]) + " and " + ns[-1]


def _running(jobs, rolls, conn, now):
    midnight = now.replace(hour=0, minute=0, second=0, microsecond=0)
    out = []
    for j in jobs:
        left = [r for r in rolls.get(j["id"], [])
                if r["status"] in ("running", "paused") and (_ts(r["started_at"]) or midnight) < midnight]
        if any(r["status"] == "running" for r in left) and conn.execute(
                "SELECT 1 FROM activity WHERE job_id=? AND kind='roll_start' AND ts >= ?",
                (j["id"], f"{midnight:%Y-%m-%d %H:%M:%S}")).fetchone():
            # Resume keeps the first started_at: a roll started on this job today means someone is on it.
            left = [r for r in left if r["status"] != "running"]
        if not left:
            continue
        first = left[0]
        since = _when(min(left, key=lambda r: _ts(r["started_at"]))["started_at"], now)
        text = (f"Roll {first['roll_number']} has been in progress since {since}" if len(left) == 1 else
                f"Rolls {_numbers(r['roll_number'] for r in left)} have been in progress since {since}")
        out.append(_item("running", j, text, _join(j["customer"], first["started_by"], first["printer"]),
                         {"type": "roll", "roll": first["roll_number"]},
                         [[r["roll_number"], r["status"], r["started_at"]] for r in left]))
    return out


def _complete(jobs, rolls, conn, now):
    out = []
    for j in jobs:
        rs = rolls.get(j["id"], [])
        if not rs or any(r["status"] not in DONE for r in rs):
            continue
        n = len(rs)
        text = (f"All {n} rolls are done but the job is still {j['status']}" if n > 1 else
                f"All 1 roll is done but the job is still {j['status']}")
        last = max((t for t in (_ts(r["completed_at"]) for r in rs if r["completed_at"]) if t), default=None)
        out.append(_item("complete", j, text, _join(j["customer"], last and f"last roll finished {last:%m/%d %H:%M}"),
                         {"type": "complete"}, [j["status"], n]))
    return out


def _hold(jobs, rolls, conn, now):
    """On hold for a working day or more. A note doesn't hide it: only Later, or ending the hold, does."""
    out, closed = [], CLOSED.load(conn)
    for j in jobs:
        h = HOLDS.view(conn, j)
        start = h and _ts(h["held_at"])
        days = HOLDS.working_days(start, now, closed) if start else 0
        if not days:
            continue
        span = f"{days} working day{'s' if days > 1 else ''}"
        by = f"held by {h['held_by']} {start:%m/%d}" if h["held_by"] else f"held {start:%m/%d}"
        if h["reason"]:
            text, action = f"Waiting on {h['waiting_on']} for {span}", "hold"
            detail = _join(j["customer"], h["reason"], h["note"], by)
        else:
            text, action, detail = f"On hold for {span} with no reason", "hold_add", _join(j["customer"], by)
        out.append(_item("hold", j, text, detail, {"type": action},
                         [h["held_at"], h["reason"], h["waiting_on"], h["note"]]))
    return out


def _due(jobs, rolls, conn, now):
    today, closed, extra = now.date(), CLOSED.load(conn), CLOSED.overtime(conn)
    nxt = next_working_day(today, closed)
    out = []
    for j in jobs:
        due = due_iso(j["due_date"])
        if j["status"] not in ("Pending", "In Progress") or not due:
            continue
        day = datetime.strptime(due, "%Y-%m-%d").date()
        # A range, not a set: a job due on the weekend still shows on Friday. One due on a closed day shows as early
        # as one due on the last working day before it.
        # Overtime days are left out here, so a job due after one still shows before the weekend.
        if day < today or CLOSED.finish_by(day, closed) > nxt:
            continue
        finish = CLOSED.finish_by(day, closed, extra)
        word = "today" if day == today else "tomorrow" if day == today + timedelta(days=1) else f"{day:%A}"
        if (day - today).days > 6:                       # "Monday" alone would be read as the one before
            word += f" {day:%m/%d}"
        if day in closed and day not in extra:
            word += ", a day we are closed,"
        rs = rolls.get(j["id"], [])
        if any(r["status"] != "pending" for r in rs):
            continue
        rank = j["priority_rank"]
        by = "" if finish == day or finish < today else "finish it today" if finish == today else f"finish it by {finish:%A}"
        detail = _join(j["customer"], by, f"{len(rs)} roll{'s' if len(rs) != 1 else ''}" if rs else "",
                       f"#{rank} in Priority" if rank else "not in the Priority list")
        out.append(_item("due", j, f"Due {word} and no roll has started", detail,
                         {"type": "open"} if rank else {"type": "priority"}, [due, rank]))
    return out


def _proof(jobs, rolls, conn, now):
    """Jobs whose proof wasn't found, wasn't approved, or isn't the approved one any more. Says what the Proofs screen knows now."""
    out, proofs = [], None
    for j in jobs:
        status = j["proof_status"]
        has = JPROOF.view(conn, j) if j["proof_pf"] else None
        if has:
            if has["stale"]:
                words, act = (("A newer version of its proof is approved", "getproof") if has["state"] == "outdated"
                              else ("The proof may not be the right one for this job", "open") if has["state"] == "mismatch"
                              else ("Its proof is no longer approved", "open"))
                out.append(_item("proof", j, words, _join(j["customer"], has["text"]), {"type": act}, [has["pf"], has["now"], words]))
            elif status == "revising" and has["waiting"]:
                words = "A newer version of its proof is waiting for approval"
                out.append(_item("proof", j, words, j["customer"], {"type": "open"}, [words]))
            continue
        if status not in ("missing", "unapproved", "revising"):
            continue
        proofs = PLIB.by_upc(conn) if proofs is None else proofs
        mine = PLIB.for_job(proofs, j["upc"], j["customer"], j["proof_id"])
        waiting, approved = any(p["waiting"] for p in mine), any(p["approved"] for p in mine)
        if status == "revising":
            words, act = (("A newer version of its proof is waiting for approval", "open") if waiting
                          else ("A newer version of its proof is approved", "getproof"))
        elif approved:
            words, act = "The proof is approved now, but isn't in the job yet", "getproof"
        elif waiting or j["proof_id"]:
            words, act = "The proof is not approved yet", "open"
        else:
            words, act = "No approved proof was found when the job was made", "folder"
        out.append(_item("proof", j, words, j["customer"], {"type": act}, ["missing" if act == "folder" else words]))
    return out


def _template(jobs, rolls, conn, now):
    """Jobs whose copy of the template is older than the one in Master Templates. One that has started is only warned about."""
    out = []
    for j in jobs:
        t = JTPL.for_job(j)
        if not t:
            continue
        begun = JTPL.started(conn, j)
        text = ("Has started with an older copy of its template. Check it before printing more" if begun else
                "Its template was replaced after it was copied into the job")
        detail = _join(j["customer"], t["name"], f"new one from {_when(t['changed'], now)}", t["edited"] and "the job's copy was edited by hand")
        out.append(_item("template", j, text, detail, {"type": "open"} if begun else {"type": "newtemplate", "edited": t["edited"]}, t["facts"]))
    return out


def _late(jobs, rolls, conn, now):
    today = now.date().isoformat()
    late = sorted(((due_iso(j["due_date"]), j) for j in jobs if (due_iso(j["due_date"]) or "9") < today),
                  key=lambda x: (x[0], x[1]["id"]))
    if not late:
        return []
    n = len(late)
    oldest_due, oldest = late[0]
    days = (now.date() - datetime.strptime(oldest_due, "%Y-%m-%d").date()).days
    return [{"key": "late", "kind": "late", "job_id": None, "ticket": None, "customer": None,
             "text": f"{n} jobs are past their due date" if n > 1 else "1 job is past its due date",
             "detail": f"Oldest: {oldest['job_ticket'] or oldest['job_number']}, {days} days",
             "action": {"type": "late"}, "facts": _facts([n, oldest["id"]]), "due": oldest_due, "folder_path": None}]


def _quality(jobs, rolls, conn, now):
    """Quality problems whose follow-up date has come, or that nobody follows up. Also on jobs that are finished or gone.
    The key has no colon: what follows one is a job's id (see the restore tool)."""
    out = []
    for p in QUALITY.waiting(conn, f"{now:%Y-%m-%d}"):
        if not p["owner"]:
            words = "Nobody is following up"
        else:
            words = f"{p['owner']} to follow up by {datetime.strptime(p['follow_up_by'], '%Y-%m-%d'):%m/%d}"
        out.append({"key": f"quality-{p['id']}", "kind": "quality", "job_id": p["job_id"], "ticket": p["ticket"] or p["job_number"],
                    "customer": p["customer"], "text": p["what"], "detail": _join(p["customer"], words),
                    "action": {"type": "quality", "id": p["id"]}, "facts": _facts([p["id"], p["rev"]]),
                    "due": p["follow_up_by"], "folder_path": None})
    return out


def _question(jobs, rolls, conn, now):
    """Questions on a job (questions.py). The page puts the ones for this PC's name on top, and shows an answer only to who asked."""
    out = []
    for q in ASK.waiting(conn):
        done, roll = bool(q["answered_at"]), q["roll_number"] and f"roll {q['roll_number']}"
        text = f"{q['answered_by']} answered: {short(q['answer'])}" if done else f"{q['asked_by']} asks {q['asked_to']}: {short(q['body'])}"
        detail = (_join(q["customer"], roll, f"you asked: {short(q['body'])}") if done else
                  _join(q["customer"], roll, f"asked {_when(q['asked_at'], now)}"))
        i = _item("question", {**q, "id": q["job_id"]}, text, detail, {"type": "seen" if done else "answer"}, [])
        out.append({**i, "key": f"question:{q['id']}", "question": {k: q[k] for k in (
            "id", "body", "asked_to", "asked_by", "asked_at", "roll_number", "answered_at")}})
    return out


def short(s, n=140):
    s = " ".join(s.split())
    return s if len(s) <= n else s[:n - 1].rstrip() + "…"


RULES = [_template, _running, _complete, _hold, _due, _proof, _quality, _question, _late]


def items(conn, now):
    """Every line that needs attention right now, in kind order, then by due date, then by ticket."""
    jobs = _open_jobs(conn)
    rolls = _rolls(conn)
    out = [i for rule in RULES for i in rule(jobs, rolls, conn, now)]
    out.sort(key=lambda i: (KINDS.index(i["kind"]), i["due"] or "9999", str(i["ticket"] or "")))
    return out


# ---------------------------------------------------------------- Later
MODES = ("tomorrow", "3days", "change")


def hide(conn, item, mode, who, now):
    """Hide a line for everyone: until the next midnight, for 3 days, or until its facts change."""
    if mode not in MODES:
        raise ValueError(mode)
    until = {"tomorrow": (now + timedelta(days=1)).replace(hour=0, minute=0, second=0, microsecond=0),
             "3days": now + timedelta(days=3), "change": None}[mode]
    conn.execute("INSERT OR REPLACE INTO attention_hidden (key, until, facts, hidden_by, hidden_at) VALUES (?,?,?,?,?)",
                 (item["key"], until and f"{until:%Y-%m-%d %H:%M:%S}", item["facts"], who, f"{now:%Y-%m-%d %H:%M:%S}"))


def unhide(conn, key):
    conn.execute("DELETE FROM attention_hidden WHERE key=?", (key,))


def split(conn, items, now):
    """(shown, hidden). A hide that ran out, whose facts changed, or whose line has cleared is deleted."""
    rows = {r["key"]: dict(r) for r in conn.execute("SELECT * FROM attention_hidden")}
    stamp = f"{now:%Y-%m-%d %H:%M:%S}"
    shown, hidden, live = [], [], set()
    for i in items:
        h = rows.get(i["key"])
        if h and (h["until"] is None and h["facts"] == i["facts"] or h["until"] and h["until"] > stamp):
            hidden.append({**i, "hidden_by": h["hidden_by"], "until": h["until"]})
            live.add(i["key"])
        else:
            shown.append(i)
    for key in rows.keys() - live:
        if key.startswith("template:") and not JTPL.looked():
            continue                            # not compared yet since the start
        unhide(conn, key)
    return shown, hidden

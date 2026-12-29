"""
ready.py — the Ready to run checklist
=====================================
Six checks on each new job, and a seventh when its item is new or changed (first_run.py). The job can't start until
all are closed. The app closes proof, layout and template by itself, worked out from the job each time, but someone
compares a template that has a picture with the proof (template_check.py). People close the rest, and each tick is one
row in job_ready.

jobs.ready_state is empty for a job without a checklist, 'open' until it starts, then 'passed'. When a job
passes, the app's own lines are saved too, so later edits don't change what was checked.
"""
from jobmanager import epc_sample as SAMPLE
from jobmanager import first_run as FIRST
from jobmanager import job_proof as JPROOF
from jobmanager import ribbon as RIBBON
from jobmanager import template_check as TCHECK

LOCATIONS = ["Stage 1", "Stage 2", "Shelf"]
# key, title, hold reason, answers a person picks from (None = a plain tick; app lines list their by-hand answers), app line
LINES = [
    ("material", "Material counted", "Material", None, False),
    ("location", "Material location", "Material", LOCATIONS, False),
    ("proof", "Approved proof", "Proof", ["Proof is in the folder", "No proof needed"], True),
    ("layout", "Layout", "Missing info", None, True),
    ("encoding", "Encoding", "Missing info", None, False),          # a person types the last 5 of a printed sample
    ("template", "Template", "Missing info", ["Made a new template", "No template needed"], True),
]
BY_KEY = {l[0]: l for l in LINES}


class ReadyError(ValueError):
    pass


def init_schema(conn):
    """Also used by the restore tool, so a backup made before this existed gets the table and columns too."""
    conn.execute("""CREATE TABLE IF NOT EXISTS job_ready (
        id INTEGER PRIMARY KEY AUTOINCREMENT, job_id INTEGER NOT NULL REFERENCES jobs(id) ON DELETE CASCADE,
        line TEXT NOT NULL, answer TEXT, done_by TEXT, done_at TEXT NOT NULL, UNIQUE(job_id, line))""")
    have = {r[1] for r in conn.execute("PRAGMA table_info(jobs)")}
    for col in ("ready_state", "ready_at"):
        if col not in have:
            conn.execute(f"ALTER TABLE jobs ADD COLUMN {col} TEXT")


# ---------------------------------------------------------------- reading
def _app_line(key, job):
    """(closed, words) for a line the app works out from the job."""
    if key == "encoding":
        return not SAMPLE.has_epcs(job), "No serials to check"
    if key == "proof":
        if job.get("proof_status") in ("found", "revising"):
            p = job.get("proof")                # from _with_proof
            if p and p["state"] in JPROOF.ASK:
                return False, p["text"]
            return True, "The approved proof is in the job folder" + (f" ({p['text']})" if p and p["n"] else "")
        return False, ("A file was added to the Proof folder. Is it the approved proof?" if job.get("proof_status") == "added"
                       else "No proof is chosen for this job" if not job.get("upc") and not job.get("proof_id")
                       else "The proof was not approved yet. Press Find proof once it is" if job.get("proof_status") == "unapproved"
                       else "No approved proof was found")
    if key == "layout":
        ribbon = RIBBON.with_ribbon(dict(job)).get("ribbon")
        missing = [n for n, v in (("label size", job.get("label_size")), ("inlay", job.get("inlay_type"))) if not v]
        if missing:
            return False, "Missing: " + ", ".join(missing)
        return True, f"{job['label_size']}, {job['inlay_type']}" + (f", {ribbon['text']}" if ribbon else ", no ribbon set")
    if not job.get("template_path"):
        return False, "No template in the job yet"
    m = job.get("match")                        # from _with_proof
    if m and m["needed"]:
        return False, "Does it match the approved proof?"
    return True, "Copied into the job" + (". It has no picture to compare with the proof" if m else "")


def _with_proof(conn, job, library=None):
    """The job with its proof compared with the Proofs screen, while the checklist can still change, and what its template
    has to match."""
    return {**job, "proof": JPROOF.view(conn, job), "match": TCHECK.view(conn, job, library or TCHECK.Library(conn))} if job.get("ready_state") == "open" else job


def _to_compare(key, job):
    """The answer that says this template matches this proof, when someone has to look."""
    m = job.get("match") if key == "template" else None
    return m["answer"] if m and m["needed"] else None


def _options(key, job):
    if _to_compare(key, job):
        return [_to_compare(key, job)]
    p = job.get("proof") if key == "proof" else None
    return JPROOF.OPTIONS if p and p["state"] in JPROOF.ASK else BY_KEY[key][3]


def _ticks(conn, job_id):
    return {r["line"]: r for r in conn.execute("SELECT * FROM job_ready WHERE job_id=?", (job_id,))}


def view(conn, job, total=None, serials="", ticks=None, library=None):
    """The checklist as the pages show it, or None for a job without one. library: a template_check.Library, when several jobs share it."""
    state = job.get("ready_state")
    if not state:
        return None
    ticks = _ticks(conn, job["id"]) if ticks is None else ticks
    job = _with_proof(conn, job, library)
    stock = (job.get("part_number") or "").strip()
    detail = {"material": (f"Stock {stock}. " if stock else "No stock number set. ") + (f"Needs {total:,} labels" if total else "No quantity set"),
              "location": "Where is it?", "encoding": "Type the last 5 of a printed sample's EPC" + (f". {serials}" if serials else "")}
    lines = []
    for key, title, reason, _, auto in LINES:
        t, options = ticks.get(key), _options(key, job)
        if key == "proof" and (job.get("proof") or {}).get("stale"):
            t = None                            # ticked before the proof changed: it has to be looked at again
        compare = _to_compare(key, job)
        if compare and t and t["answer"] != compare:
            t = None                            # another template or proof than the ones that were compared
        closed, words = (False, detail.get(key, "")) if not auto or state == "passed" else _app_line(key, job)
        if key == "encoding" and state != "passed" and _app_line(key, job)[0]:
            closed, words = _app_line(key, job)
        elif key == "encoding" and t:
            words = serials                         # checked: no need to ask for the sample any more
        by_app = closed or bool(t and state == "passed" and not t["done_by"])
        lines.append({"key": key, "title": title, "detail": words, "done": closed or bool(t), "app": auto, "by_app": by_app,
                      "answer": t["answer"] if t and not closed else None, "by": t["done_by"] if t and not closed else None,
                      "at": t["done_at"] if t and not closed else None, "options": options, "compare": bool(compare), "input": key == "encoding" and not closed, "hold_reason": reason})
    return FIRST.add(conn, job, {"state": state, "at": job.get("ready_at"), "done": sum(l["done"] for l in lines), "total": len(lines), "lines": lines},
                     ticks.get(FIRST.KEY))


def attach(conn, jobs):
    """Adds {"done", "total"} to each listed job that still has to pass, for the lists, and "first" when its item is new or changed."""
    past = FIRST.Past(conn)
    rows = {r["id"]: {**dict(r), "past": past} for r in conn.execute("SELECT * FROM jobs WHERE ready_state='open' AND archived_at IS NULL")}
    ticks, library = {}, TCHECK.Library(conn, wait=False)
    for r in conn.execute("SELECT r.* FROM job_ready r JOIN jobs j ON j.id=r.job_id WHERE j.ready_state='open'"):
        ticks.setdefault(r["job_id"], {})[r["line"]] = r
    for j in jobs:
        v = view(conn, rows[j["id"]], ticks=ticks.get(j["id"], {}), library=library) if j["id"] in rows else None
        j["ready"] = {"done": v["done"], "total": v["total"], **({"first": v["first"]} if "first" in v else {})} if v else None
    return jobs


def open_titles(v):
    return [l["title"] for l in v["lines"] if not l["done"]]


# ---------------------------------------------------------------- changing
def tick(conn, job, line, answer, who, now, sample=None):
    """Close a line. Returns the words for the activity log. Raises ReadyError when the answer doesn't fit.
    sample(typed) checks a printed sample's EPC: the words to save, or a ReadyError."""
    if line == FIRST.KEY:
        if wrong := FIRST.problem(conn, job, answer, who, _ticks(conn, job["id"]).get("encoding")):
            raise ReadyError(wrong)
        return FIRST.save(conn, job, answer, now)
    if not isinstance(line, str) or line not in BY_KEY:
        raise ReadyError("Unknown checklist line")
    job = _with_proof(conn, job)
    _, title, _, _, auto = BY_KEY[line]
    options = _options(line, job)
    if auto and not options:
        raise ReadyError("Fill in the label size and inlay with Edit. The app closes this line by itself.")
    if (auto or line == "encoding") and _app_line(line, job)[0]:
        raise ReadyError(f"{title} is already filled in by the app")
    if _to_compare(line, job) and answer not in options:
        raise ReadyError(TCHECK.CHANGED)
    if options and answer not in options:
        raise ReadyError(f"{title}: choose {', '.join(options[:-1])} or {options[-1]}")
    answer = sample(answer) if line == "encoding" else answer if options else None
    if line == "proof":
        JPROOF.keep(conn, job)
    if line == "encoding":
        _forget_first(conn, job)
    conn.execute("INSERT OR REPLACE INTO job_ready (job_id, line, answer, done_by, done_at) VALUES (?,?,?,?,?)",
                 (job["id"], line, answer, who, f"{now:%Y-%m-%d %H:%M:%S}"))
    return f"{title} checked" + (f" ({answer})" if answer else "")


def _forget_first(conn, job):
    """Another sample is printed, so the label someone looked at is not the one that counts."""
    return conn.execute("DELETE FROM job_ready WHERE job_id=? AND line=?", (job["id"], FIRST.KEY)).rowcount


def untick(conn, job, line):
    """Open a line again. Returns the words for the activity log, '' when it was not ticked."""
    if line == FIRST.KEY:
        return f"{FIRST.TITLE} unchecked" if _forget_first(conn, job) else ""
    if not isinstance(line, str) or line not in BY_KEY:
        raise ReadyError("Unknown checklist line")
    n = conn.execute("DELETE FROM job_ready WHERE job_id=? AND line=?", (job["id"], line)).rowcount
    if line == "proof":
        JPROOF.unkeep(conn, job)
    first = _forget_first(conn, job) if line == "encoding" else 0
    return f"{BY_KEY[line][1]}{' and ' + FIRST.TITLE if first else ''} unchecked" if n else ""


def reopen(conn, job_id, lines):
    """A change made these checks untrue. Returns the titles that were ticked; does nothing once the job has started."""
    row = conn.execute("SELECT ready_state FROM jobs WHERE id=?", (job_id,)).fetchone()
    if not row or row["ready_state"] != "open":
        return []
    return [BY_KEY[l][1] for l in lines
            if conn.execute("DELETE FROM job_ready WHERE job_id=? AND line=?", (job_id, l)).rowcount]


def passed(conn, job, now):
    """The job starts: keep the checklist as it is now. Call only when every line is closed."""
    if job.get("ready_state") != "open":
        return
    if not FIRST.need(conn, job):
        _forget_first(conn, job)                # a tick nobody needed any more
    job = _with_proof(conn, job)
    ts = f"{now:%Y-%m-%d %H:%M:%S}"
    for key, *_, auto in LINES:
        closed, words = _app_line(key, job) if auto or key == "encoding" else (False, "")
        if closed:
            conn.execute("INSERT OR REPLACE INTO job_ready (job_id, line, answer, done_by, done_at) VALUES (?,?,?,NULL,?)",
                         (job["id"], key, words, ts))
    conn.execute("UPDATE jobs SET ready_state='passed', ready_at=? WHERE id=?", (ts, job["id"]))

"""
printer_problems.py — "Something's wrong at the printer": what to check first, and a record of each problem
==========================================================================================================
The steps are the first checks of WI-ENC-902 and its calibration messages, in short form, and the hard stops of Card B.
When those change, change FAULTS. Settings for the Encoding Lead (heat, speed, pressure, RFID power) are never a step
here, and nothing here says where to restart a job: that is the Encoding Lead's to set (WI-ENC-905).

One row in printer_problems per problem on a roll. It is made with the first thing the operator does, not by opening
the window. A roll has at most one that hasn't ended:

    open     being checked by the operator
    lead     stopped, waiting for the Encoding Lead
    fixed    ended: what fixed it, and who approved going on

The table is made at every start, like printer_loads, so it takes no database version number.
"""
import json

JOB, PRINT, RFID, OTHER = "Job and queue", "How it prints and feeds", "RFID and data", "Not on the list"
# lead: when to stop and get the Encoding Lead. stop: always the lead's, so the steps only make things safe until they come.
# do: how many of the first steps only make things safe, so nobody is asked if they fixed it.
# reason: what the roll's stop is counted as in Tools > Why rolls stopped.
FAULTS = [
    {"key": "nothing", "group": JOB, "title": "Nothing prints",
     "steps": ["Check the printer is online.", "Check the right printer and queue are picked in BarTender.", "Check the job was really sent."],
     "lead": "It's a queue or driver problem, or it keeps happening."},
    {"key": "queue", "group": JOB, "title": "Queue says printed, but nothing came out",
     "steps": ["Check you're at the printer the job was sent to.", "Check Windows doesn't show the printer as offline.",
               "Look at the queue's history for this job.", "Check the printer's network connection."],
     "lead": "The spooler, port or driver needs looking into."},
    {"key": "mid_run", "group": JOB, "title": "Job stopped in the middle", "stop": True,
     "steps": ["Don't send the job again.", "Leave the print queue as it is.", "Count the labels that came out."],
     "lead": "Always. Your Encoding Lead sets where to start again."},
    {"key": "blank", "group": PRINT, "title": "Blank labels",
     "steps": ["Check the printer's thermal mode is right for this job.", "If the job uses ribbon, check it's loaded correctly.",
               "Check the labels are loaded the right way up."],
     "lead": "Good labels and good ribbon still print blank."},
    {"key": "faint", "group": PRINT, "title": "Faint, dark or smeared print",
     "steps": ["Check the ribbon is the right one for these labels and lies flat.", "Look for dirt on the printhead."],
     "lead": "The heat, speed or pressure needs changing."},
    {"key": "white_line", "group": PRINT, "title": "Thin white line down every label",
     "steps": ["Switch the printer off, let the printhead cool, then clean it. Check the next label."],
     "lead": "The line is still there. The printhead has likely failed, and maintenance needs a call."},
    {"key": "shifted", "group": PRINT, "title": "Print cut off or shifted",
     "steps": ["Check the template size, the driver's page size and the loaded labels all match.", "Check the offset and shift settings."],
     "lead": "The printer and BarTender still don't agree."},
    {"key": "feed", "group": PRINT, "title": "Several labels feed at once, or extra blanks",
     "steps": ["Check the sensor sits over the gap or black mark.", "Check the sensor mode is right for these labels.", "Run the auto calibration."],
     "lead": "Calibration keeps failing."},
    {"key": "void", "group": RFID, "title": "RFID VOID or failed write", "do": 1, "reason": "Bad tags",
     "steps": ["Set the failed tags aside.", "Check the inlay lot is the one for this job.", "Calibrate the labels again.",
               "Check the RFID profile is the one for this inlay."],
     "lead": "It fails again, or any tag has a wrong or duplicate EPC."},
    {"key": "wrong_epc", "group": RFID, "title": "Wrong or duplicate EPC", "reason": "Wrong data", "stop": True,
     "steps": ["Stop printing.", "Set aside every label that could be wrong. Keep them away from good ones."],
     "lead": "Always. Your Encoding Lead decides what happens to the labels."},
    {"key": "barcode", "group": RFID, "title": "Barcode scans the wrong data", "reason": "Wrong data",
     "steps": ["Check the right template is open.", "Check what was typed in the template's prompts.", "Check the right records are picked."],
     "lead": "The data file or the template version doesn't match the job."},
    {"key": "cal_not_found", "group": RFID, "title": "Message: Tag Not Found",
     "steps": ["Check the labels are loaded correctly.", "Check where the inlay sits on the label.", "Check the antenna position."],
     "lead": "The message comes back."},
    {"key": "cal_weak", "group": RFID, "title": "Message: Weak Tag Signal",
     "steps": ["Look for metal near the printer and move it away.", "Try another tag from the same lot."],
     "lead": "The message comes back. Only your Encoding Lead changes RFID power."},
    {"key": "cal_failed", "group": RFID, "title": "Message: Calibration Failed",
     "steps": ["Switch the printer off, let it cool, then clean the printer and its sensors.", "Look for damaged tags.", "Try again with a new roll."],
     "lead": "The message comes back."},
    {"key": "other", "group": OTHER, "title": "Something else", "stop": True,
     "steps": ["Set aside any label you're not sure about."],
     "lead": "Always, when it isn't on this list."},
]
_BY_KEY = {f["key"]: f for f in FAULTS}
STOP_REASON = "Printer problem"
UNFINISHED = ("open", "lead")
MOVED_ON = "This problem has changed on another PC. Reload the job and look again."


class ProblemError(ValueError):
    def __init__(self, message, status=400):
        super().__init__(message)
        self.status = status


def init_schema(conn):
    """Also used by the restore tool, so a backup made before this existed gets the table too."""
    conn.execute("""CREATE TABLE IF NOT EXISTS printer_problems (
        id INTEGER PRIMARY KEY AUTOINCREMENT, job_id INTEGER NOT NULL REFERENCES jobs(id) ON DELETE CASCADE,
        roll_number INTEGER NOT NULL, printer TEXT, fault TEXT NOT NULL, what TEXT NOT NULL, message TEXT,
        checks TEXT NOT NULL DEFAULT '[]', result TEXT NOT NULL DEFAULT 'open', fix TEXT, set_aside INTEGER, approved_by TEXT,
        created_at TEXT NOT NULL, created_by TEXT, lead_at TEXT, lead_by TEXT, ended_at TEXT, ended_by TEXT)""")
    conn.execute("CREATE UNIQUE INDEX IF NOT EXISTS ux_printer_problems_open ON printer_problems(job_id, roll_number) WHERE ended_at IS NULL")


def listed():
    """The faults as the page shows them."""
    return [{"key": f["key"], "group": f["group"], "title": f["title"], "steps": f["steps"], "lead": f["lead"], "stop": bool(f.get("stop")),
             "do": f.get("do", 0)}
            for f in FAULTS]


def stop_reason(fault):
    return _BY_KEY.get(fault, {}).get("reason", STOP_REASON)


# ---------------------------------------------------------------- reading
def _view(row):
    d = dict(row)
    d["checks"] = json.loads(d["checks"])
    return d


def for_job(conn, job_id):
    """Every problem on this job, newest first."""
    return [_view(r) for r in conn.execute("SELECT * FROM printer_problems WHERE job_id=? ORDER BY id DESC", (job_id,))]


def unfinished(conn, job_id, roll_number):
    r = conn.execute("SELECT * FROM printer_problems WHERE job_id=? AND roll_number=? AND ended_at IS NULL", (job_id, roll_number)).fetchone()
    return _view(r) if r else None


def blocks(problem, status):
    """Does this unfinished problem have to be ended before the roll goes on? The operator's own can stay open while the roll runs."""
    return bool(problem) and (status == "complete" or (status == "running" and problem["result"] == "lead"))


def asks(problem):
    n = problem["roll_number"]
    return (f"Roll {n} is waiting for the Encoding Lead: {problem['what']}. Say what fixed it and who approved going on."
            if problem["result"] == "lead" else f"Roll {n} still has a printer problem open: {problem['what']}. Say what fixed it.")


# ---------------------------------------------------------------- changing
def _text(data, key, most=300):
    v = data.get(key)
    return " ".join(str(v).split())[:most] if isinstance(v, (str, int, float)) and not isinstance(v, bool) else ""


def note(conn, job_id, roll, data, who, ts):
    """Keep what the operator sees and the step just tried (step: its place in the fault's list). Makes the record if the roll
    has none open. Call with the write lock held; the caller commits. Returns the problem as it is now."""
    fault = _BY_KEY.get(data.get("fault")) if isinstance(data.get("fault"), str) else None
    if not fault:
        raise ProblemError("Pick what you see from the list. Refresh the page if you don't see it.")
    message, step = _text(data, "message"), data.get("step")
    if fault["key"] == "other" and not message:
        raise ProblemError("Say what you see first.")
    if step is not None and (type(step) is not int or not 0 <= step < len(fault["steps"])):
        raise ProblemError("That step isn't on the list any more. Refresh the page.")
    p = unfinished(conn, job_id, roll["roll_number"])
    if (p and p["id"]) != data.get("id"):
        raise ProblemError(MOVED_ON, 409)
    if p and p["result"] == "lead":
        raise ProblemError(asks(p), 409)
    if not p:
        conn.execute("INSERT INTO printer_problems (job_id, roll_number, printer, fault, what, created_at, created_by) VALUES (?,?,?,?,?,?,?)",
                     (job_id, roll["roll_number"], roll["printer"], fault["key"], fault["title"], ts, who))
        p = unfinished(conn, job_id, roll["roll_number"])
    tried = fault["steps"][step] if step is not None else None
    checks = p["checks"] + ([tried] if tried and tried not in p["checks"] else [])
    conn.execute("UPDATE printer_problems SET fault=?, what=?, message=?, checks=? WHERE id=?",
                 (fault["key"], fault["title"], message or None, json.dumps(checks), p["id"]))
    return unfinished(conn, job_id, roll["roll_number"])


def to_lead(conn, problem, damaged, who, ts):
    conn.execute("UPDATE printer_problems SET result='lead', set_aside=?, lead_at=?, lead_by=? WHERE id=?", (damaged, ts, who, problem["id"]))


def end(conn, problem, data, damaged, who, ts):
    """Record what fixed it. One that went to the Encoding Lead also needs the name of who approved going on."""
    fix, approved = _text(data, "fix"), _text(data, "approved_by", 40)
    if data.get("id") != problem["id"]:
        raise ProblemError(MOVED_ON, 409)
    if not fix:
        raise ProblemError("Say what fixed it.")
    if problem["result"] == "lead" and not approved:
        raise ProblemError("Enter which Encoding Lead approved going on.")
    conn.execute("UPDATE printer_problems SET result='fixed', fix=?, approved_by=?, set_aside=?, ended_at=?, ended_by=? WHERE id=?",
                 (fix, approved or None, damaged if damaged is not None else problem["set_aside"], ts, who, problem["id"]))
    return (f"roll {problem['roll_number']} printer problem fixed: {problem['what']}. What fixed it: {fix}"
            + (f" Approved by {approved}" if approved else ""))


def lead_words(problem):
    said = f" ({problem['message']})" if problem["message"] else ""
    tried = f" Tried: {' '.join(problem['checks'])}" if problem["checks"] else ""
    return f"roll {problem['roll_number']} needs the Encoding Lead: {problem['what']}{said}.{tried}"

"""
training.py: who was shown what, who signed it off, and who has read each changed work instruction
==================================================================================================
From section 10 of the Master Work Instructions, revision 2.2: SIGNOFFS is the table in 10.5 and LEVELS the one in 10.2.

Nobody signs in, so a signature is a name somebody picked or typed. Every record also keeps the name set on the PC it was
entered on, and the screen says what that does and doesn't prove. Nothing here stops anyone from working.

A mistake is taken back, never deleted: the row stays with who took it back and when.
The tables are made at every start, so they take no database version number. `uid` finds the same row again after a restore.
"""
import re
import uuid
from datetime import date

NAME_MAX, NOTE_MAX, TEXT_MAX, PLACE_MAX, TITLE_MAX = 40, 200, 2000, 400, 80
PEOPLE_AT_ONCE = 50

# key, short name for the table's column, the demonstration, work instructions it tests, pass when the trainee...
SIGNOFFS = [dict(zip(("key", "short", "name", "wi", "passes"), row)) for row in (
    ("ticket", "Job ticket", "Job ticket review", "WI-ENC-702, WI-ENC-703", "Finds the right work order, count, printer, stock, template and encoding scheme"),
    ("load", "Load and feed", "Load and feed", "WI-ENC-503", "Loads media and ribbon with guides set and feeds without faults"),
    ("calibrate", "Calibrate", "Media calibration", "WI-ENC-504", "Picks the right sensor type and proves one label per FEED"),
    ("bartender", "BarTender", "BarTender job", "WI-ENC-602", "Selects the right template, records and quantity without changing the design"),
    ("first", "First article", "First article", "WI-ENC-705", "Checks visible print, scans the barcode and reads the EPC independently"),
    ("fault", "Faults", "Fault containment", "WI-ENC-901", "Stops, captures the error, quarantines output and hands off accurately"),
    ("recovery", "Recovery", "Safe recovery", "WI-ENC-905", "Identifies the last accepted and next authorized serial and gets release approval"),
    ("jobmanager", "Job Manager", "Job Manager", "WI-ENC-605", "Creates a job, copies its paths into BarTender and marks rolls complete"),
    ("dcu", "Radius DCU", "Radius DCU", "WI-ENC-607", "Logs on, starts the job in Make Ready, records good and bad quantities with the right codes, prints trace tags, and ends or suspends the task"),
)]
KEYS = {s["key"]: s for s in SIGNOFFS}
LEVELS = [{"level": 1, "name": "Foundation"}, {"level": 2, "name": "Independent"}, {"level": 3, "name": "Lead"}]

WHOLE = "All work instructions"                       # a new revision of the whole document. Its wi is ''
WORK_INSTRUCTIONS = {
    "502": "Set up a new printer", "503": "Load media and ribbon (T6000e family)", "504": "Calibrate the media",
    "505": "Calibrate RFID (tag profiling)", "506": "Set up and calibrate TSC printers",
    "507": "Check tags and barcodes with readers and verifiers", "508": "Install, upgrade or remove printer drivers",
    "509": "Set up and use the Zebra MC3300R handheld reader", "510": "Monitor and back up printers in PrintNet Enterprise",
    "511": "Clean the printer", "601": "Build and check the job database", "602": "Print a job from an approved template",
    "603": "Design a new label", "604": "Design and print with NiceLabel", "605": "Create and track jobs in Job Manager",
    "606": "Install, back up and update Job Manager", "607": "Record jobs in the Radius DCU",
    "608": "Update WIP trace and run rework in Radius", "701": "Start the shift", "702": "Read the job ticket",
    "703": "Pre-check the job", "704": "Build the data and set up", "705": "Run the first article and send the proof",
    "706": "Run production", "707": "Rewind and replace labels", "708": "Close out the job",
    "801": "Contain a quality problem in finished labels", "803": "Verify a roll on the GlueLogix machine",
    "901": "Respond to any fault", "902": "Run first checks by symptom", "903": "Isolate an RFID problem",
    "904": "Tell a printer problem from a BarTender problem", "905": "Restart a stopped job",
    "906": "Use advanced tools and control changes", "907": "Fix common Printronix T6304e problems",
    "908": "Clear a Printronix front-panel message",
}

TABLES = ("training_people", "training_signoffs", "training_changes", "training_reads")       # parents before what points at them


class TrainingError(ValueError):
    def __init__(self, message, status=400):
        super().__init__(message)
        self.status = status


def init_schema(conn):
    """Also used by the restore tool, so a backup made before this existed gets the tables too."""
    undone = "undone_by TEXT, undone_at TEXT"
    conn.execute("""CREATE TABLE IF NOT EXISTS training_people (
        id INTEGER PRIMARY KEY AUTOINCREMENT, uid TEXT NOT NULL UNIQUE, name TEXT NOT NULL,
        added_by TEXT, added_at TEXT NOT NULL, left_by TEXT, left_at TEXT)""")
    conn.execute(f"""CREATE TABLE IF NOT EXISTS training_signoffs (
        id INTEGER PRIMARY KEY AUTOINCREMENT, uid TEXT NOT NULL UNIQUE, person_id INTEGER NOT NULL REFERENCES training_people(id),
        item TEXT NOT NULL, passed INTEGER NOT NULL, level INTEGER NOT NULL, trainer TEXT NOT NULL, done_on TEXT NOT NULL,
        note TEXT, entered_by TEXT, entered_at TEXT NOT NULL, {undone})""")
    conn.execute(f"""CREATE TABLE IF NOT EXISTS training_changes (
        id INTEGER PRIMARY KEY AUTOINCREMENT, uid TEXT NOT NULL UNIQUE, wi TEXT NOT NULL, title TEXT NOT NULL, revision TEXT NOT NULL,
        what TEXT NOT NULL, place TEXT, posted_by TEXT NOT NULL, posted_at TEXT NOT NULL, {undone})""")
    conn.execute(f"""CREATE TABLE IF NOT EXISTS training_reads (
        id INTEGER PRIMARY KEY AUTOINCREMENT, uid TEXT NOT NULL UNIQUE, change_id INTEGER NOT NULL REFERENCES training_changes(id),
        person_id INTEGER NOT NULL REFERENCES training_people(id), entered_by TEXT, signed_at TEXT NOT NULL, {undone})""")


# ── small helpers ────────────────────────────────────────────────────────────
def _line(v):
    return " ".join(str(v or "").split())


def _key(name):
    return _line(name).casefold()


def _text(ts):
    return ts.strftime("%Y-%m-%d %H:%M:%S")


def _rows(conn, sql, *args):
    return [dict(r) for r in conn.execute(sql, args)]


def _short(value, most, what):
    """One line, refused when it is too long. Never cut short: that could change what it says."""
    v = _line(value)
    if len(v) > most:
        raise TrainingError(f"{what} is too long. Keep it under {most} characters.")
    return v


def _needed(value, most, what, missing):
    v = _short(value, most, what)
    if not v:
        raise TrainingError(missing)
    return v


def _get(conn, table, row_id, what):
    r = conn.execute(f"SELECT * FROM {table} WHERE id=?", (row_id,)).fetchone()
    if not r:
        raise TrainingError(f"That {what} was not found.", 404)
    return dict(r)


def _add(conn, table, **values):
    values["uid"] = uuid.uuid4().hex
    return conn.execute(f"INSERT INTO {table} ({', '.join(values)}) VALUES ({', '.join('?' * len(values))})", tuple(values.values())).lastrowid


def _take_back(conn, table, row_id, who, now):
    """True the first time. A second press changes nothing."""
    return conn.execute(f"UPDATE {table} SET undone_by=?, undone_at=? WHERE id=? AND undone_at IS NULL", (_line(who)[:NAME_MAX] or None, _text(now), row_id)).rowcount > 0


# ── what the screen shows ────────────────────────────────────────────────────
def current_changes(conn):
    """The changes to read and sign, newest first: the last one of each work instruction, and none from before a new revision
    of the whole document, which has them in it."""
    out, seen = [], set()
    for c in _rows(conn, "SELECT * FROM training_changes WHERE undone_at IS NULL ORDER BY id DESC"):
        if c["wi"] not in seen:
            out.append(c)
        seen.add(c["wi"])
        if c["wi"] == "":
            break
    return out


def _people(conn, here=True):
    return sorted(_rows(conn, f"SELECT * FROM training_people WHERE left_at IS {'' if here else 'NOT'} NULL"), key=lambda p: _key(p["name"]))


def to_read(conn):
    """{name: how many changes that person still has to read and sign}, for the line at the top of every screen."""
    changes = [c["id"] for c in current_changes(conn)]
    if not changes:
        return {}
    done = {(r["person_id"], r["change_id"]) for r in conn.execute("SELECT person_id, change_id FROM training_reads WHERE undone_at IS NULL")}
    left = {p["name"]: sum((p["id"], c) not in done for c in changes) for p in _people(conn)}
    return {name: n for name, n in left.items() if n}


def listing(conn):
    signed = _rows(conn, "SELECT * FROM training_signoffs WHERE undone_at IS NULL ORDER BY done_on DESC, id DESC")
    reads = _rows(conn, "SELECT * FROM training_reads WHERE undone_at IS NULL ORDER BY id")
    current = {c["id"] for c in current_changes(conn)}
    people, left = _people(conn), _people(conn, here=False)
    names = {p["id"]: p["name"] for p in people + left}
    for p in people + left:
        mine = [s for s in signed if s["person_id"] == p["id"]]
        p["signoffs"] = {k: [s for s in mine if s["item"] == k] for k in KEYS}             # newest first: the first one counts
        p["passed"] = sum(1 for rows in p["signoffs"].values() if rows and rows[0]["passed"])
        have = {r["change_id"] for r in reads if r["person_id"] == p["id"]}
        p["to_read"] = sorted(current - have, reverse=True) if p["left_at"] is None else []
    changes = _rows(conn, "SELECT * FROM training_changes WHERE undone_at IS NULL ORDER BY id DESC")
    for c in changes:
        c["current"] = c["id"] in current
        c["reads"] = [{**r, "name": names[r["person_id"]]} for r in reads if r["change_id"] == c["id"]]
        c["waiting"] = [{"id": p["id"], "name": p["name"]} for p in people if c["id"] in p["to_read"]]
    return {"signoffs": SIGNOFFS, "levels": LEVELS, "people": people, "left": left, "changes": changes,
            "work_instructions": [WHOLE] + [f"WI-ENC-{n} {t}" for n, t in WORK_INSTRUCTIONS.items()]}


# ── people ───────────────────────────────────────────────────────────────────
def _name_free(conn, name, but=None):
    for p in _rows(conn, "SELECT * FROM training_people"):
        if _key(p["name"]) == _key(name) and p["id"] != but:
            raise TrainingError(f"{p['name']} is already on the list." if p["left_at"] is None
                                else f"{p['name']} is under No longer here. Bring them back there, so their record stays together.", 409)


def add_people(conn, names, who, now):
    """One name per line. All of them or none. Returns the names added."""
    new = {}
    for part in str(names or "").splitlines():
        name = _short(part, NAME_MAX, "A name")
        if name:
            new.setdefault(_key(name), name)
    if not new:
        raise TrainingError("Enter at least one name.")
    if len(new) > PEOPLE_AT_ONCE:
        raise TrainingError(f"Add at most {PEOPLE_AT_ONCE} people at a time.")
    for name in new.values():
        _name_free(conn, name)
        _add(conn, "training_people", name=name, added_by=who or None, added_at=_text(now))
    return list(new.values())


def rename(conn, person_id, name):
    p = _get(conn, "training_people", person_id, "person")
    name = _needed(name, NAME_MAX, "The name", "Enter a name.")
    _name_free(conn, name, but=person_id)
    conn.execute("UPDATE training_people SET name=? WHERE id=?", (name, person_id))
    return f"{p['name']} is now {name} in Training" if name != p["name"] else None


def set_here(conn, person_id, here, who, now):
    """Take someone off the list, or bring them back. Their record is kept either way."""
    p = _get(conn, "training_people", person_id, "person")
    if here == (p["left_at"] is None):
        return None
    conn.execute("UPDATE training_people SET left_by=?, left_at=? WHERE id=?", (None, None, person_id) if here else (who or None, _text(now), person_id))
    return f"{p['name']} is back on the Training list" if here else f"{p['name']} was taken off the Training list"


# ── the nine hands-on sign-offs ──────────────────────────────────────────────
def sign_off(conn, person_id, item, passed, level, trainer, done_on, note, who, now):
    p = _get(conn, "training_people", person_id, "person")
    if p["left_at"]:
        raise TrainingError(f"{p['name']} is no longer on the list.", 409)
    if item not in KEYS:
        raise TrainingError("Choose what was shown.")
    if not isinstance(passed, bool):
        raise TrainingError("Choose Pass or Retrain.")
    if str(level) not in {str(x["level"]) for x in LEVELS}:
        raise TrainingError("Choose the level.")
    trainer = _needed(trainer, NAME_MAX, "The trainer's name", "Enter the name of the trainer who watched.")
    if _key(trainer) == _key(p["name"]):
        raise TrainingError("Someone else has to sign this off. Enter the name of the trainer who watched.")
    try:
        day = date.fromisoformat(str(done_on or ""))
    except ValueError:
        raise TrainingError("Enter the date it was shown.") from None
    if day > now.date():
        raise TrainingError("That date is in the future.")
    if day.year < 2000:
        raise TrainingError("Check the year of that date.")
    note = _short(note, NOTE_MAX, "The note")
    row = dict(person_id=person_id, item=item, passed=int(passed), level=int(level), trainer=trainer, done_on=day.isoformat(), note=note or None)
    same = " AND ".join(f"{k} IS ?" for k in row)
    if conn.execute(f"SELECT 1 FROM training_signoffs WHERE undone_at IS NULL AND {same}", tuple(row.values())).fetchone():
        return None                                                                         # sent twice after a lost answer
    _add(conn, "training_signoffs", **row, entered_by=who or None, entered_at=_text(now))
    return f"Training: {KEYS[item]['name']} recorded for {p['name']}"         # not the result: this goes in the list everyone sees on Jobs


def undo_sign_off(conn, signoff_id, who, now):
    s = _get(conn, "training_signoffs", signoff_id, "sign-off")
    if not _take_back(conn, "training_signoffs", signoff_id, who, now):
        return None
    p = _get(conn, "training_people", s["person_id"], "person")
    return f"Training: {KEYS.get(s['item'], {}).get('name', s['item'])} taken back for {p['name']}"


# ── work instructions to read and sign ───────────────────────────────────────
def label(change):
    name = f"WI-ENC-{change['wi']} {change['title']}".strip() if change["wi"] else WHOLE
    return f"{name}, revision {change['revision']}"


def _which(text):
    """(number, title) of what was typed. '' is the whole document."""
    v = _needed(text, TITLE_MAX + 12, "The work instruction", "Choose the work instruction that changed.")
    if v.casefold() == WHOLE.casefold():
        return "", WHOLE
    m = re.fullmatch(r"(?:WI-ENC-|WI\s*)?(\d{3})(?:[\s:.,-]+(.*))?", v, re.I)
    if not m:
        raise TrainingError("Choose a work instruction from the list, or type its number, such as WI-ENC-504.")
    return m[1], WORK_INSTRUCTIONS.get(m[1]) or _line(m[2])


def post_change(conn, which, revision, what, place, who, now):
    wi, title = _which(which)
    revision = _needed(revision, 20, "The revision", "Enter the revision, such as 2.3.")
    what = str(what or "").strip()
    if not what:
        raise TrainingError("Write what changed, so people know what to look for.")
    if len(what) > TEXT_MAX:
        raise TrainingError(f"What changed is too long. Keep it under {TEXT_MAX} characters.")
    place = _short(place, PLACE_MAX, "Where to read it")
    who = _needed(who, NAME_MAX, "Your name", "Enter your name, so people know who to ask.")
    if any(c["wi"] == wi and c["revision"].casefold() == revision.casefold() for c in current_changes(conn)):
        raise TrainingError("That revision is already here to read and sign.", 409)         # also: sent twice after a lost answer
    change = {"wi": wi, "title": title, "revision": revision}
    _add(conn, "training_changes", **change, what=what, place=place or None, posted_by=who, posted_at=_text(now))
    return f"To read and sign: {label(change)}"


def undo_change(conn, change_id, who, now):
    c = _get(conn, "training_changes", change_id, "change")
    return f"No longer to read and sign: {label(c)}" if _take_back(conn, "training_changes", change_id, who, now) else None


def sign_read(conn, change_id, person_id, who, now):
    c = _get(conn, "training_changes", change_id, "change")
    if change_id not in {x["id"] for x in current_changes(conn)}:
        raise TrainingError("This was replaced by a newer revision or taken back. Read the newest one.", 409)
    p = _get(conn, "training_people", person_id, "person")
    if p["left_at"]:
        raise TrainingError(f"{p['name']} is no longer on the list.", 409)
    if conn.execute("SELECT 1 FROM training_reads WHERE change_id=? AND person_id=? AND undone_at IS NULL", (change_id, person_id)).fetchone():
        return None                                                                         # the first time stays
    _add(conn, "training_reads", change_id=change_id, person_id=person_id, entered_by=who or None, signed_at=_text(now))
    return f"{p['name']} read and signed {label(c)}"


def undo_read(conn, read_id, who, now):
    r = _get(conn, "training_reads", read_id, "signature")
    if not _take_back(conn, "training_reads", read_id, who, now):
        return None
    return f"Signature of {_get(conn, 'training_people', r['person_id'], 'person')['name']} taken back: {label(_get(conn, 'training_changes', r['change_id'], 'change'))}"


# ── restoring a backup ───────────────────────────────────────────────────────
def restore(cur, new):
    """What is here now wins, so nothing signed or taken back since the backup is lost. What only the backup has is kept.
    On a new PC the same person may have been typed in again: they become one."""
    if any(not cur.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name=?", (t,)).fetchone() for t in TABLES):
        return
    ids = {t: {} for t in TABLES}
    points = {"person_id": "training_people", "change_id": "training_changes"}
    here = {p["uid"] for p in _rows(cur, "SELECT uid FROM training_people")}
    in_backup = {_key(p["name"]): p for p in _rows(new, "SELECT * FROM training_people") if p["uid"] not in here}
    for t in TABLES:
        for r in _rows(cur, f"SELECT * FROM {t} ORDER BY id"):
            row = {k: v for k, v in r.items() if k != "id"}
            row.update({k: ids[parent][row[k]] for k, parent in points.items() if k in row})
            old = new.execute(f"SELECT id, uid FROM {t} WHERE uid=?", (r["uid"],)).fetchone()
            if not old and t == "training_people":
                old = in_backup.get(_key(r["name"]))
                row["uid"] = old["uid"] if old else r["uid"]
            if old:
                ids[t][r["id"]] = old["id"]
                new.execute(f"UPDATE {t} SET {', '.join(k + '=?' for k in row)} WHERE id=?", (*row.values(), old["id"]))
            else:
                ids[t][r["id"]] = new.execute(f"INSERT INTO {t} ({', '.join(row)}) VALUES ({', '.join('?' * len(row))})", tuple(row.values())).lastrowid

"""
crew.py: who works where on each shift
======================================
The Who is on what screen, and the one place the app looks up who is on shift: current(), on_shift() and lead().

    crew_plan    one row per person and place, for one day and shift

A place is a printer from Settings, the rewind station or the shift lead. One person can have several places. The people are
the ones in Training (training.py), the rolls come from the printer line-up (lineup.py), and closed and overtime days from
closed_days.py and overtime.py. A night shift belongs to the day it starts.

Only a plan: it starts nothing and stops nobody. Someone who isn't signed off for a place gets a warning there, no more.
The table is made at every start, so it takes no database version number.
"""
import re
from datetime import date, datetime, time, timedelta

from jobmanager import closed_days as CLOSED
from jobmanager import lineup as LINEUP
from jobmanager import overtime as OVERTIME
from jobmanager import training as TRAINING

SHIFTS = OVERTIME.SHIFT_NAMES
KEY = "shift_starts"                      # the shared setting with both start times
LEAD, PRINTER, REWIND = "lead", "printer", "rewind"
ORDER = (LEAD, PRINTER, REWIND)
PLACE_NAMES = {LEAD: "Shift lead", REWIND: "Rewind"}
# The sign-offs (training.SIGNOFFS) someone needs to run a printer. The work instructions have none for rewinding.
NEEDED = ("ticket", "load", "calibrate", "bartender", "first", "fault")
LEAD_LEVEL = 3
AHEAD_DAYS = 366


class CrewError(ValueError):
    def __init__(self, message, status=400):
        super().__init__(message)
        self.status = status


def init_schema(conn):
    """Also used by the restore tool. printer is '' for the lead and the rewind station. Needs training_people."""
    conn.execute("""CREATE TABLE IF NOT EXISTS crew_plan (
        day TEXT NOT NULL, shift TEXT NOT NULL, place TEXT NOT NULL, printer TEXT NOT NULL COLLATE NOCASE,
        person_id INTEGER NOT NULL REFERENCES training_people(id), added_by TEXT, added_at TEXT NOT NULL,
        PRIMARY KEY (day, shift, place, printer, person_id))""")


# ── when each shift starts ───────────────────────────────────────────────────
def clean_starts(value):
    """The start times as they are saved: "06:00 / 18:00", Day shift first, or "" for not entered. One setting, so Put back in
    Settings, Changes puts both back together. Raises ValueError with a message."""
    v = "".join(value.split()) if isinstance(value, str) else "" if value is None else "?"
    if v in ("", "/"):
        return ""
    day, _, night = v.partition("/")
    if not day or not night:
        raise ValueError("Enter when both shifts start, or leave both empty")
    if not all(re.fullmatch(r"([01][0-9]|2[0-3]):[0-5][0-9]", t) for t in (day, night)):
        raise ValueError("Enter the start of each shift as a time, such as 06:00")
    if day == night:
        raise ValueError("Day shift and Night shift can't start at the same time")
    return f"{day} / {night}"


def starts(conn):
    """{"day": "06:00", "night": "18:00"}, or None while they are not entered."""
    row = conn.execute("SELECT value FROM app_settings WHERE key=?", (KEY,)).fetchone()
    try:
        saved = clean_starts(row and row["value"])
    except ValueError:
        return None
    return dict(zip(SHIFTS, saved.split(" / "))) if saved else None


def current(conn, now):
    """(day as YYYY-MM-DD, "day" or "night") of the shift that is on now, or None while the start times are not entered.
    A shift lasts until the other one starts."""
    at = starts(conn)
    if not at:
        return None
    begun = [(datetime.combine(d, time.fromisoformat(at[s])), d.isoformat(), s)
             for d in (now.date(), now.date() - timedelta(days=1)) for s in SHIFTS]
    return max(b for b in begun if b[0] <= now)[1:]


# ── who is on a shift ────────────────────────────────────────────────────────
def _rows(conn, day, shift):
    """The places taken that shift. Someone who has left the list by then no longer counts; an earlier shift keeps them."""
    return [dict(r) for r in conn.execute("""SELECT c.place, c.printer, c.person_id, p.name FROM crew_plan c
        JOIN training_people p ON p.id=c.person_id
        WHERE c.day=? AND c.shift=? AND (p.left_at IS NULL OR substr(p.left_at, 1, 10) > c.day)
        ORDER BY c.added_at, c.rowid""", (day, shift))]


def _place_name(place, printer):
    return printer if place == PRINTER else PLACE_NAMES[place]


def on_shift(conn, day, shift):
    """[{person_id, name, places: ["Shift lead", "106-504", ...]}]: the lead first, then the printers, then rewind."""
    out = {}
    for r in sorted(_rows(conn, day, shift), key=lambda r: (ORDER.index(r["place"]), r["printer"].lower())):
        out.setdefault(r["person_id"], {"person_id": r["person_id"], "name": r["name"], "places": []})["places"].append(_place_name(r["place"], r["printer"]))
    return list(out.values())


def lead(conn, day, shift):
    """The names of that shift's lead. Usually one; empty when nobody was put there."""
    return [r["name"] for r in _rows(conn, day, shift) if r["place"] == LEAD]


# ── sign-offs ────────────────────────────────────────────────────────────────
def _signed(conn):
    """{person id: {sign-off key: its newest record}}."""
    out = {}
    for r in conn.execute("SELECT person_id, item, passed, level FROM training_signoffs WHERE undone_at IS NULL ORDER BY done_on, id"):
        out.setdefault(r["person_id"], {})[r["item"]] = r
    return out


def warning(signed, place):
    """What someone with these sign-offs is missing for a place, in words, or ''."""
    if place == PRINTER:
        missing = [TRAINING.KEYS[k]["short"] for k in NEEDED if not (k in signed and signed[k]["passed"])]
        return f"Not signed off: {', '.join(missing)}" if missing else ""
    if place == LEAD and not any(r["passed"] and r["level"] == LEAD_LEVEL for r in signed.values()):
        return "No Lead (level 3) sign-off"
    return ""


# ── the screen ───────────────────────────────────────────────────────────────
def pick(day, shift, now):
    """The day and shift somebody asked for, checked."""
    try:
        d = date.fromisoformat(day) if isinstance(day, str) and re.fullmatch(r"\d{4}-\d{2}-\d{2}", day) else None
    except ValueError:
        d = None
    if not d or abs((d - now.date()).days) > AHEAD_DAYS:
        raise CrewError("Pick a day within a year of today.")
    if not isinstance(shift, str) or shift not in SHIFTS:
        raise CrewError("Pick Day shift or Night shift.")
    return d.isoformat(), shift


def _can_change(day, now):
    """Yesterday's night shift may still be on. Anything older stays as it was."""
    return day >= (now.date() - timedelta(days=1)).isoformat()


def _calendar(conn, day, shift):
    """{closed, overtime, why}: what Settings says about this shift. A weekend is closed unless it is overtime."""
    on = [r for r in CLOSED.entries(conn) if r["from"] <= day <= r["to"] and r["shift"] in ("both", shift)]
    extra = [r["name"] for r in on if r["kind"] == "overtime"]
    if extra:
        return {"closed": False, "overtime": True, "why": extra[0]}
    off = [r["name"] for r in on if r["kind"] == "closed"]
    weekend = date.fromisoformat(day).weekday() > 4
    return {"closed": bool(off) or weekend, "overtime": False, "why": next(filter(None, off), "" if off or not weekend else "Weekend")}


def _last(conn, day, shift):
    """The day of the last plan for this shift before `day`, or None."""
    return conn.execute("SELECT MAX(day) FROM crew_plan WHERE day<? AND shift=?", (day, shift)).fetchone()[0]


def board(conn, day, shift, printers, now):
    """Everything the screen shows. A printer taken out of Settings keeps its card while it has people or rolls."""
    line = LINEUP.board(conn, printers)
    places = [{"place": LEAD, "printer": "", "name": PLACE_NAMES[LEAD], "listed": True, "people": [], "now": [], "next": []}]
    places += [{"place": PRINTER, "printer": p["name"], "name": p["name"], "listed": p["listed"], "people": [],
                "now": p["now"], "next": p["next"]} for p in line["printers"]]
    places.append({"place": REWIND, "printer": "", "name": PLACE_NAMES[REWIND], "listed": True, "people": [], "now": [], "next": []})
    by_key = {(p["place"], p["printer"].lower()): p for p in places}
    signed, rows = _signed(conn), _rows(conn, day, shift)
    for r in rows:
        key = r["place"], r["printer"].lower()
        if key not in by_key:
            by_key[key] = {"place": r["place"], "printer": r["printer"], "name": r["printer"], "listed": False, "people": [], "now": [], "next": []}
            places.insert(-1, by_key[key])
        by_key[key]["people"].append({"id": r["person_id"], "name": r["name"], "warning": warning(signed.get(r["person_id"], {}), r["place"])})
    calendar = _calendar(conn, day, shift)
    names = {r["name"].casefold(): r["name"] for r in conn.execute(
        "SELECT name FROM overtime_signups WHERE day=? AND shift=? AND removed_at IS NULL ORDER BY id", (day, shift))}
    people = [{"id": r["id"], "name": r["name"], "overtime": bool(names.pop(r["name"].casefold(), None)),
               "places": [_place_name(x["place"], x["printer"]) for x in rows if x["person_id"] == r["id"]],
               "warnings": {p: warning(signed.get(r["id"], {}), p) for p in ORDER}}
              for r in conn.execute("SELECT id, name FROM training_people WHERE left_at IS NULL ORDER BY name COLLATE NOCASE")]
    used = {r["job_id"] for p in places for r in p["now"] + p["next"]}
    on = current(conn, now)
    return {"day": day, "shift": shift, "now": on and {"day": on[0], "shift": on[1]}, "starts": starts(conn), "today": now.date().isoformat(),
            "calendar": calendar, "can_change": _can_change(day, now), "places": places, "people": people,
            "signed_up_only": list(names.values()), "last": None if rows else _last(conn, day, shift),
            "jobs": {i: {k: j[k] for k in ("id", "job_ticket", "job_number", "customer")} for i, j in line["jobs"].items() if i in used}}


def _where(raw, printers, new):
    """(place, printer) somebody named. A new one has to be in Settings; an old one may be gone from there."""
    place = raw.get("place") if isinstance(raw, dict) else None
    if place not in (LEAD, PRINTER, REWIND):
        raise CrewError("Pick a place.")
    if place != PRINTER:
        return place, ""
    name = " ".join(raw["printer"].split()) if isinstance(raw.get("printer"), str) else ""
    known = next((p for p in printers if p.lower() == name.lower()), None)
    if new and not known:
        raise CrewError(f"{name or 'That printer'} is not in the printer list. Add it in Settings, Printers.")
    return place, known or name


def _shift_words(day, shift):
    d = date.fromisoformat(day)
    return f"{SHIFTS[shift]} {d:%a} {d:%m/%d}"


def move(conn, day, shift, person_id, to, take_from, printers, who, now):
    """Put someone at a place, take them away from one, or both in one go. Call with the write lock held.
    Returns the words for the activity list, or None when nothing changed."""
    day, shift = pick(day, shift, now)
    if not _can_change(day, now):
        raise CrewError("That shift is over, so its plan can't be changed.", 409)
    p = conn.execute("SELECT id, name, left_at FROM training_people WHERE id=?", (person_id,)).fetchone() if type(person_id) is int and 0 < person_id < 2 ** 63 else None
    if not p:
        raise CrewError("That person is not on the list in Training.", 404)
    if to is None and take_from is None:
        raise CrewError("Pick a place.")
    new = _where(to, printers, True) if to is not None else None
    old = _where(take_from, printers, False) if take_from is not None else None
    if new and p["left_at"]:
        raise CrewError(f"{p['name']} is no longer on the list in Training.", 409)
    if new and old and (new[0], new[1].lower()) == (old[0], old[1].lower()):
        return None
    gone = put = 0
    if old:
        gone = conn.execute("DELETE FROM crew_plan WHERE day=? AND shift=? AND place=? AND printer=? AND person_id=?", (day, shift, *old, p["id"])).rowcount
    if new:
        put = conn.execute("INSERT OR IGNORE INTO crew_plan (day, shift, place, printer, person_id, added_by, added_at) VALUES (?,?,?,?,?,?,?)",
                           (day, shift, *new, p["id"], who, f"{now:%Y-%m-%d %H:%M:%S}")).rowcount
    if not gone and not put:
        return None
    if not put:
        what = f"taken off {_place_name(*old)}"
    else:
        what = f"moved from {_place_name(*old)} to {_place_name(*new)}" if gone else f"put on {_place_name(*new)}"
    return f"{p['name']} {what}, {_shift_words(day, shift)}"


def copy_last(conn, day, shift, printers, who, now):
    """Fill an empty shift with the last plan for the same shift: people who are still here, places that still exist.
    Returns the words for the activity list."""
    day, shift = pick(day, shift, now)
    if not _can_change(day, now):
        raise CrewError("That shift is over, so its plan can't be changed.", 409)
    if _rows(conn, day, shift):
        raise CrewError("Somebody has already been put on this shift, so nothing was copied.", 409)
    last = _last(conn, day, shift)
    known = {p.lower() for p in printers}
    rows = [r for r in _rows(conn, last, shift) if r["place"] != PRINTER or r["printer"].lower() in known] if last else []
    here = {r["id"] for r in conn.execute("SELECT id FROM training_people WHERE left_at IS NULL")}
    rows = [r for r in rows if r["person_id"] in here]
    if not rows:
        raise CrewError("There is no earlier plan for this shift to copy.", 409)
    conn.executemany("INSERT OR IGNORE INTO crew_plan (day, shift, place, printer, person_id, added_by, added_at) VALUES (?,?,?,?,?,?,?)",
                     [(day, shift, r["place"], r["printer"], r["person_id"], who, f"{now:%Y-%m-%d %H:%M:%S}") for r in rows])
    return f"{_shift_words(day, shift)} planned like {_shift_words(last, shift)}"


# ── restoring a backup ───────────────────────────────────────────────────────
def restore(cur, new):
    """The plan here now wins from its first day on; older days that only the backup has stay. Call after TRAINING.restore:
    a person can have another id in the backup, and is found again by uid or name."""
    if not cur.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='crew_plan'").fetchone():
        return
    rows = cur.execute("""SELECT c.*, p.uid, p.name FROM crew_plan c JOIN training_people p ON p.id=c.person_id ORDER BY c.rowid""").fetchall()
    if not rows:
        return
    people = list(new.execute("SELECT id, uid, name FROM training_people"))
    uids, names = {p["uid"]: p["id"] for p in people}, {p["name"].casefold(): p["id"] for p in people}
    new.execute("DELETE FROM crew_plan WHERE day>=?", (min(r["day"] for r in rows),))
    for r in rows:
        person = uids.get(r["uid"]) or names.get(r["name"].casefold())
        if person:
            new.execute("INSERT OR IGNORE INTO crew_plan (day, shift, place, printer, person_id, added_by, added_at) VALUES (?,?,?,?,?,?,?)",
                        (r["day"], r["shift"], r["place"], r["printer"], person, r["added_by"], r["added_at"]))

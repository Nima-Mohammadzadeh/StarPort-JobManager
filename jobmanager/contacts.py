"""
contacts.py — "Who do I ask?": who to go to about a proof, the schedule, quality and so on, and who comes next
================================================================================================================
TOPICS gives the order for each subject. It names roles, never people: it follows "Who to go to" in section 2 of the
work instructions. The people are typed in Settings and kept as one shared setting (KEY), so they are in every backup
and a restore keeps the newest. The list starts empty.

Who is on shift comes from the shift board (jobmanager/crew.py) when this copy of the app has it. Without it, or while
the board has no shift times, now() says None and the page shows both shifts.

This file sends nothing. The page only copies a message.
"""
import json

try:
    from jobmanager import crew as CREW
except ImportError:                       # the shift board is its own pull request
    CREW = None

KEY = "contacts"
LIST_MAX, NAME_MAX, NOTE_MAX = 100, 60, 80
SHIFTS = ("both", "day", "night")

ROLES = [("lead", "Encoding Lead"), ("supervisor", "Production supervisor"), ("engineer", "Label engineer"),
         ("vendor", "Printer support"), ("graphics", "Graphics coordinator"), ("prepress", "Prepress graphics"),
         ("service", "Customer Service"), ("service_manager", "Customer Service manager"),
         ("scheduler", "Production scheduler"), ("quality_tech", "Quality technician"),
         ("quality_manager", "Quality manager"), ("quality_head", "Head of quality"), ("sales", "Sales")]
ROLE_NAMES = dict(ROLES)

TOPICS = [
    {"key": "proof", "name": "Proof", "about": "The ticket, the artwork or an approval",
     "steps": ["graphics", "service", "service_manager", "prepress"]},
    {"key": "quality", "name": "Quality", "about": "Labels that look wrong, don't scan or don't match",
     "steps": ["lead", "quality_tech", "quality_manager", "quality_head"]},
    {"key": "schedule", "name": "Schedule", "about": "What runs next, or a due date that won't be met",
     "steps": ["scheduler", "lead", "supervisor"]},
    {"key": "printer", "name": "Printer or encoding", "about": "A printer fault, the data file or serial numbers",
     "steps": ["lead", "supervisor", "engineer", "vendor"]},
    {"key": "order", "name": "Customer or order", "about": "What the customer ordered or wants changed",
     "steps": ["service", "service_manager", "sales"]},
]


class ContactError(ValueError):
    def __init__(self, message, status=400):
        super().__init__(message)
        self.status = status


def _text(raw, key, limit, what):
    v = raw.get(key)
    if v is None:
        return ""
    if not isinstance(v, str):
        raise ContactError(f"{what} must be text")
    v = " ".join(v.split())
    if len(v) > limit:
        raise ContactError(f"{what} can be at most {limit} characters")
    return v


def clean(raw) -> dict:
    """One person as saved. Raises ContactError with a message."""
    if not isinstance(raw, dict):
        raise ContactError("That contact could not be read")
    role, shift = raw.get("role"), raw.get("shift") or "both"
    if not isinstance(role, str) or role not in ROLE_NAMES:
        raise ContactError("Pick what this person does")
    if shift not in SHIFTS:
        raise ContactError("Pick Day shift, Night shift or both")
    c = {"role": role, "name": _text(raw, "name", NAME_MAX, "The name"), "shift": shift,
         "phone": _text(raw, "phone", 40, "The phone number"), "email": _text(raw, "email", 120, "The email"),
         "note": _text(raw, "note", NOTE_MAX, "The note")}
    if not c["name"]:
        raise ContactError("Enter a name")
    before, _, after = c["email"].partition("@")
    if c["email"] and (not before or not after or any(x in before + after for x in "@,; ")):
        raise ContactError("That email doesn't look right. Enter one address.")
    return c


def people(conn) -> list:
    """Everyone on the list, in the order they were added. An entry that can't be read is left out."""
    row = conn.execute("SELECT value FROM app_settings WHERE key=?", (KEY,)).fetchone()
    try:
        saved = json.loads(row[0]) if row and row[0] else []
    except (ValueError, RecursionError):
        return []
    out = []
    for raw in saved if isinstance(saved, list) else []:
        try:
            out.append(clean(raw))
        except ContactError:
            pass
    return out


def change(conn, was, now) -> dict:
    """Add (was None), change, or remove (now None) one person. The caller commits. `was` is the entry as that screen
    showed it: if someone changed it since, nothing is saved, so two people editing never undo each other."""
    if was is None and now is None:
        raise ContactError("Nothing to save")
    conn.execute("BEGIN IMMEDIATE")
    have = people(conn)
    new = None if now is None else clean(now)
    at = None
    if was is not None:
        was = clean(was)
        if was not in have:
            raise ContactError("Someone else just changed this contact. The list is up to date again.", 409)
        at = have.index(was)
    if new and any(i != at and (c["role"], c["name"].casefold(), c["shift"]) == (new["role"], new["name"].casefold(), new["shift"])
                   for i, c in enumerate(have)):
        raise ContactError(f"{new['name']} is already listed as {ROLE_NAMES[new['role']]}")
    if at is None:
        if len(have) >= LIST_MAX:
            raise ContactError(f"At most {LIST_MAX} contacts can be listed. Remove some first.")
        have.append(new)
    elif new is None:
        have.pop(at)
    else:
        have[at] = new
    conn.execute("INSERT OR REPLACE INTO app_settings (key, value) VALUES (?, ?)", (KEY, json.dumps(have)))
    return new or was


def now(conn, when):
    """{"day", "shift", "leads"} from the shift board, or None when it can't say which shift it is."""
    current = CREW.current(conn, when) if CREW else None
    if not current:
        return None
    day, shift = current
    return {"day": day, "shift": shift, "leads": list(CREW.lead(conn, day, shift))}


def everything(conn, when) -> dict:
    return {"roles": [{"key": k, "name": n} for k, n in ROLES], "topics": TOPICS, "people": people(conn), "now": now(conn, when)}

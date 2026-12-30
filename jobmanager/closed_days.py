"""
closed_days.py: the days the team is closed, and overtime days
==============================================================
One list for everyone, kept in app_settings as JSON: [{"from": "2027-01-01", "to": "2027-01-01", "kind": "closed",
"shift": "both", "name": ""}], in date order. It starts empty; nothing is assumed. Weekends are never working days and don't need to be
listed. shift says who is off: both, day or night. A day with one shift working is still a working day; it is only
closed when both are off. A night shift belongs to the day it starts.

kind "overtime" is a day a shift works although it is a weekend or a closed day. It can be the day to finish a job by,
but it never makes a reminder show later: Needs attention and hold times go by the regular days. name is then why it is needed, and it can't be blank. Who works it is in overtime.py.
"""
import json
import re
from datetime import date, datetime, timedelta

KEY = "closed_days"
KINDS = ("closed", "overtime")
SHIFTS = ("both", "day", "night")
NAME_MAX, LIST_MAX, SPAN_MAX = 120, 300, 60          # SPAN_MAX: days in one entry, so a wrong year is caught


def _day(value):
    if not isinstance(value, str) or not re.fullmatch(r"\d{4}-\d{2}-\d{2}", value.strip()):
        raise ValueError("Pick the day")
    try:
        return date.fromisoformat(value.strip())
    except ValueError:
        raise ValueError(f"{value} isn't a date") from None


def clean(raw):
    """The list as it is saved. Raises ValueError with a message for one that can't be used."""
    if not isinstance(raw, list) or not all(isinstance(r, dict) for r in raw):
        raise ValueError("The closed days could not be read")
    if len(raw) > LIST_MAX:
        raise ValueError(f"At most {LIST_MAX} closed days can be listed. Remove some old ones first.")
    out = []
    for r in raw:
        first = _day(r.get("from"))
        last = _day(r["to"]) if r.get("to") else first
        if last < first:
            raise ValueError("The last day closed is before the first one")
        if (last - first).days >= SPAN_MAX:
            raise ValueError(f"One entry can be at most {SPAN_MAX} days. Check the year.")
        kind = r.get("kind") or "closed"
        if kind not in KINDS:
            raise ValueError("Pick Closed or Overtime")
        shift = r.get("shift") or "both"
        if shift not in SHIFTS:
            raise ValueError("Pick Day shift, Night shift or both")
        name = " ".join(r["name"].split())[:NAME_MAX] if isinstance(r.get("name"), str) else ""
        if kind == "overtime" and not name:
            raise ValueError("Say why the overtime is needed")
        out.append({"from": first.isoformat(), "to": last.isoformat(), "kind": kind, "shift": shift, "name": name})
    out.sort(key=lambda r: (r["from"], r["to"], r["shift"]))
    for i, a in enumerate(out):
        for b in out[i + 1:]:
            if b["from"] > a["to"]:
                break
            if a["kind"] == b["kind"] and ("both" in (a["shift"], b["shift"]) or a["shift"] == b["shift"]):
                d = date.fromisoformat(b["from"])
                who = "" if a["shift"] == "both" else f" for {a['shift'].title()} shift"
                raise ValueError(f"{d:%B} {d.day}, {d.year} is already on the list{' as overtime' if a['kind'] == 'overtime' else ''}{who}")
    return out


def parse(saved):
    """The saved text as a list. One that can't be read counts as empty, so it never breaks a page."""
    try:
        return clean(json.loads(saved or "[]"))
    except (ValueError, RecursionError):
        return []


def entries(conn):
    """The saved list."""
    row = conn.execute("SELECT value FROM app_settings WHERE key=?", (KEY,)).fetchone()
    return parse(row and row["value"])


def _shifts(conn, kind):
    """{date: the shifts listed as kind that day}."""
    out = {}
    for r in entries(conn):
        if r["kind"] != kind:
            continue
        d, last = date.fromisoformat(r["from"]), date.fromisoformat(r["to"])
        while d <= last:
            out.setdefault(d, set()).update(("day", "night") if r["shift"] == "both" else (r["shift"],))
            d += timedelta(days=1)
    return out


def load(conn):
    """The days listed as closed for both shifts, as a set of dates, for next_working_day() and working_days()."""
    return {d for d, shifts in _shifts(conn, "closed").items() if len(shifts) == 2}


def overtime(conn):
    """The days at least one shift works overtime, as a set of dates."""
    return set(_shifts(conn, "overtime"))


def is_working(day, closed=()):
    """day may be a date or a datetime."""
    return day.weekday() < 5 and (day.date() if isinstance(day, datetime) else day) not in closed


def finish_by(due, closed, extra=()):
    """The day the work has to be done for a due date: the last working day before it when a listed closed day is
    in the way, else the due date itself. A plain weekend stays as it is. extra: overtime days that count too."""
    d, hit = due, False
    while d not in extra and not is_working(d, closed):
        hit = hit or d in closed
        d -= timedelta(days=1)
    return d if hit else due

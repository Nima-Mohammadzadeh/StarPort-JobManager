"""
forecast.py — will each open job be done on time?
=================================================
The only place that estimates finish times. all_open() works out every open job in one pass from what the app
already records: roll start and done times, printers, pauses (activity log), holds and due dates. It only reads.
Nothing here changes a job, its priority or its rolls.

Pace is labels per hour on one printer. It comes from the job's own finished rolls when there are enough, then
finished jobs with the same label size and inlay, then all recent finished jobs. Time left is spread over the
production hours typed in Settings. Without those hours, a pace or a due date the state is "insufficient":
nothing is assumed in their place.

Only encoding is timed. Rewind and quality checks aren't recorded, so they aren't in the estimate.
"""
import json
import re
from datetime import date, datetime, timedelta
from statistics import median

from jobmanager import holds as HOLDS
from jobmanager import job_progress as PROGRESS
from jobmanager import ready as READY
from jobmanager.attention import OPEN, _open_jobs, _rolls, _ts, due_iso

SETTING = "production_hours"
LABELS = {"ahead": "Ahead of Schedule", "on_track": "On Track", "at_risk": "At Risk", "behind": "Behind Schedule",
          "insufficient": "Insufficient Data"}
DONE = PROGRESS.DONE
CHANGEOVER = timedelta(minutes=60)       # a shorter gap between two rolls on a printer counts as working time
MIN_SPAN = timedelta(minutes=2)          # Start and Done pressed together (catch-up) says nothing about pace
MAX_SPAN = timedelta(days=60)
OWN_ROLLS = 3                            # finished rolls before a job's own pace is trusted
SIMILAR_JOBS, ANY_JOBS = 2, 5            # finished jobs needed before their pace is used
HISTORY_DAYS = 180
MARGIN = {"high": 1.15, "medium": 1.25, "low": 1.5}      # how much longer it could take: late then = At Risk
DAYS = ("Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday")


# ---------------------------------------------------------------- production hours
def _minutes(text):
    m = re.fullmatch(r"(\d{1,2}):(\d{2})", str(text or "").strip())
    if not m or int(m[1]) > 23 or int(m[2]) > 59:
        raise ValueError("Enter shift times like 07:00")
    return int(m[1]) * 60 + int(m[2])


def clean_hours(data):
    """The production hours from Settings as JSON text to store, '' to clear them. Raises ValueError with a message."""
    if not data:
        return ""
    if not isinstance(data, dict) or not all(isinstance(data.get(k) or [], list) for k in ("days", "shifts", "closed")):
        raise ValueError("Production hours could not be read")
    days = data.get("days") or []
    if any(isinstance(d, bool) or d not in range(7) for d in days):
        raise ValueError("Choose the work days again")
    shifts, used = [], set()
    for s in data.get("shifts") or []:
        if not isinstance(s, list) or len(s) != 2:
            raise ValueError("Each shift needs a start and an end")
        if not any(s):
            continue
        start, end = _minutes(s[0]), _minutes(s[1])
        if start == end:
            raise ValueError("A shift can't start and end at the same time")
        mine = {m % 1440 for m in range(start, end if end > start else end + 1440)}
        if mine & used:
            raise ValueError("Two shifts overlap")
        used |= mine
        shifts.append([f"{m // 60:02d}:{m % 60:02d}" for m in (start, end)])
    closed = []
    for c in data.get("closed") or []:
        if str(c).strip():
            iso = due_iso(c)
            if not iso:
                raise ValueError(f"{str(c)[:20]} isn't a date. Use MM/DD/YY.")
            closed.append(iso)
    if not days and not shifts and not closed:
        return ""
    if not days or not shifts:
        raise ValueError("Choose at least one work day and one shift")
    return json.dumps({"days": sorted(set(days)), "shifts": sorted(shifts), "closed": sorted(set(closed))})


def read_hours(raw):
    """The stored setting as a dict, or None when it is empty or unreadable."""
    try:
        return json.loads(clean_hours(json.loads(raw))) if raw else None
    except (ValueError, TypeError):
        return None


class Hours:
    """The shop's working time. A shift that ends at or before its start runs past midnight and belongs to the day it starts."""

    def __init__(self, setting):
        self.days, self.closed = set(setting["days"]), set(setting["closed"])
        self.shifts = [(_minutes(a), _minutes(b)) for a, b in setting["shifts"]]

    def windows(self, day):
        if day.weekday() not in self.days or day.isoformat() in self.closed:
            return []
        t0 = datetime(day.year, day.month, day.day)
        return [(t0 + timedelta(minutes=a), t0 + timedelta(minutes=b if b > a else b + 1440)) for a, b in self.shifts]

    def between(self, a, b):
        """Working hours between two times."""
        total, day = timedelta(), a.date() - timedelta(days=1)
        while day <= b.date():
            for s, e in self.windows(day):
                total += max(timedelta(), min(e, b) - max(s, a))
            day += timedelta(days=1)
        return total.total_seconds() / 3600

    def add(self, t, hours):
        """The time when that many working hours have passed, or None when it is over a year away."""
        left, day = timedelta(hours=min(hours, 24 * 400)), t.date() - timedelta(days=1)
        for _ in range(400):
            for s, e in self.windows(day):
                s = max(s, t)
                if e > s:
                    if left <= e - s:
                        return s + left
                    left -= e - s
            day += timedelta(days=1)
        return None

    def end_of(self, day):
        """When work ends on that day, or on the last work day before it."""
        for n in range(400):
            w = self.windows(day - timedelta(days=n))
            if w:
                return max(e for _, e in w)
        return None


# ---------------------------------------------------------------- pace
def _worked(hours, a, b):
    """Hours worked between two times. The same day counts in full, so overtime isn't lost; None when it can't be told."""
    if b - a > MAX_SPAN:
        return None
    if a.date() == b.date():
        return (b - a).total_seconds() / 3600
    return hours.between(a, b) if hours else None


def _minus(span, gaps):
    """The parts of a (start, end) span outside the gaps."""
    parts = [span]
    for gs, ge in gaps:
        parts = [p for s, e in parts for p in ((s, min(e, gs)), (max(s, ge), e)) if p[1] > p[0]]
    return parts


def _roll_numbers(text):
    out = set()
    for part in text.split(","):
        a, _, b = part.strip().partition("–")
        out.update(range(int(a), int(b or a) + 1))
    return out


_ROLL_LINE = re.compile(r": rolls? (\d[\d–, ]*) (paused|resumed|left in progress|started|reopened|done|marked done|reset)\b")


def _pauses(conn, which, params=()):
    """{(job, roll): [(paused, resumed or None)]} from the activity log, the only place finished pauses are kept."""
    out = {}
    for r in conn.execute(f"""SELECT a.job_id, a.ts, a.message FROM activity a JOIN jobs j ON j.id=a.job_id
            WHERE {which} AND a.kind IN ('roll_pause','roll_start','roll','roll_undo')
              AND EXISTS (SELECT 1 FROM activity p WHERE p.job_id=a.job_id AND p.kind='roll_pause')
            ORDER BY a.id""", params):
        m, t = _ROLL_LINE.search(r["message"]), _ts(r["ts"])
        if not m or not t:
            continue
        for n in _roll_numbers(m[1]):
            spans = out.setdefault((r["job_id"], n), [])
            if spans and spans[-1][1] is None:
                spans[-1] = (spans[-1][0], t)
            if m[2] == "paused":
                spans.append((t, None))
    return out


def _held(conn, which, params=()):
    """{job: [(held, ended or None)]}"""
    out = {}
    for r in conn.execute(f"SELECT h.job_id, h.held_at, h.ended_at FROM job_holds h JOIN jobs j ON j.id=h.job_id WHERE {which}", params):
        start = _ts(r["held_at"])
        if start:
            out.setdefault(r["job_id"], []).append((start, _ts(r["ended_at"]) if r["ended_at"] else None))
    return out


def _downtime(job_id, roll, start, pauses, held, now):
    """When this roll stood still. A hold only counts for a roll that was started before it."""
    gaps = pauses.get((job_id, roll), []) + [h for h in held.get(job_id, []) if h[0] >= start]
    return [(s, e or now) for s, e in gaps]


def _pace(job_id, rolls, hours, pauses, held, now):
    """(labels per hour on one printer, rolls it is based on) from a job's finished rolls, or (None, 0)."""
    printers = {}
    for r in rolls:
        s, e = _ts(r["started_at"]), _ts(r["completed_at"])
        if r["status"] in DONE and s and e and MIN_SPAN <= e - s <= MAX_SPAN:
            printers.setdefault((r["printer"] or "").lower(), []).append((s, e, r))
    labels = worked = n = 0
    for done in printers.values():
        # Rolls started together overlap, so time is counted once per printer, not once per roll.
        parts, gaps = [], []
        for s, e, r in done:
            down = _downtime(job_id, r["roll_number"], s, pauses, held, now)
            gaps += down
            parts += _minus((s, e), down)
            labels += r["quantity"]; n += 1
        merged = []
        for s, e in sorted(parts):
            if merged and (s <= merged[-1][1] or s - merged[-1][1] <= CHANGEOVER
                           and not any(gs < s and ge > merged[-1][1] for gs, ge in gaps)):
                merged[-1][1] = max(merged[-1][1], e)
            else:
                merged.append([s, e])
        times = [_worked(hours, s, e) for s, e in merged]
        if None in times:
            labels -= sum(r["quantity"] for _, _, r in done); n -= len(done)
        else:
            worked += sum(times)
    return (labels / worked, n) if n and worked > 0 else (None, 0)


_HISTORY = {"key": None, "jobs": []}


def _history(conn, hours, raw, now):
    """[(pace, label size, inlay)] of recently finished jobs. Read again only when a finished job or the hours change."""
    which = "j.status='Complete' AND j.completed_at >= ?"
    since = (f"{now - timedelta(days=HISTORY_DAYS):%Y-%m-%d}",)
    key = (raw, since, *conn.execute(f"SELECT COUNT(*), MAX(j.completed_at), MAX(j.updated_at) FROM jobs j WHERE {which}", since).fetchone())
    if _HISTORY["key"] == key:
        return _HISTORY["jobs"]
    rolls = {}
    for r in conn.execute(f"""SELECT r.job_id, r.roll_number, r.quantity, r.status, r.started_at, r.completed_at, r.printer,
                                     j.label_size, j.inlay_type
                              FROM job_rolls r JOIN jobs j ON j.id=r.job_id WHERE {which}""", since):
        rolls.setdefault(r["job_id"], []).append(r)
    pauses, held = _pauses(conn, which, since), _held(conn, which, since)
    jobs = []
    for job_id, rs in rolls.items():
        pace, _ = _pace(job_id, rs, hours, pauses, held, now)
        if pace:
            jobs.append((pace, _same(rs[0]["label_size"]), _same(rs[0]["inlay_type"])))
    _HISTORY.update(jobs=jobs, key=key)
    return jobs


def _same(text):
    return re.sub(r"\s+", "", str(text or "")).lower()


# ---------------------------------------------------------------- one job
def _plural(n, word):
    return f"{n} {word}{'' if n == 1 else 's'}"


def _choose_pace(own, n, similar, every):
    """(pace, confidence, what it is based on)"""
    if n >= OWN_ROLLS:
        return own, "high", f"this job's {n} finished rolls"
    if len(similar) >= SIMILAR_JOBS:
        return median(similar), "medium", f"{len(similar)} finished jobs with the same label size and inlay"
    if n:
        return own, "low", f"this job's {_plural(n, 'finished roll')}"
    if len(every) >= ANY_JOBS:
        return median(every), "low", f"{len(every)} finished jobs of all kinds"
    return None, None, None


def _left(job_id, rolls, pace, hours, pauses, held, now):
    """(labels left, the most any one roll has left), taking off what running rolls have likely done.
    Rolls started together on one printer run one after another, so they share that printer's time."""
    waiting = [r["quantity"] for r in rolls if r["status"] == "pending"]
    total, biggest = sum(waiting), max(waiting, default=0)
    printers = {}
    for r in rolls:
        if r["status"] in ("running", "paused"):
            printers.setdefault((r["printer"] or "").lower(), []).append(r)
    for name, busy in printers.items():
        qty = sum(r["quantity"] for r in busy)
        ran = 0
        for r in busy:
            start = _ts(r["started_at"])
            if not start or not pace or start > now:
                continue
            last = [t for x in rolls if x["status"] in DONE and (x["printer"] or "").lower() == name and (t := _ts(x["completed_at"]))]
            start = max([start] + last)
            parts = _minus((start, now), _downtime(job_id, r["roll_number"], start, pauses, held, now)) if now > start else []
            ran = max(ran, sum((hours.between(s, e) if hours else _worked(None, s, e) or 0) for s, e in parts))
        left = max(qty * 0.1, qty - ran * pace) if pace else qty      # never call a roll done before someone does
        total += left
        biggest = max(biggest, min(left, max(r["quantity"] for r in busy)))
    return total, biggest


def _job(job, rolls, history, hours, pauses, held, hold, ready, ahead, now):
    open_rolls = [r for r in rolls if r["status"] not in DONE]
    busy = [r for r in rolls if r["status"] in ("running", "paused")]
    count = PROGRESS.counts(rolls)
    started = bool(count["done"] or busy)
    due = due_iso(job["due_date"])
    due_end = hours.end_of(date.fromisoformat(due)) if hours and due else None
    out = {"rolls_done": count["done"], "rolls_total": count["total"], "labels_left": 0, "hours_left": None,
           "finish": None, "due_by": due_end and f"{due_end:%Y-%m-%d %H:%M}", "confidence": None, "pace": None,
           "based_on": None, "assumes": None, "reasons": [], "missing": []}
    reasons, missing = out["reasons"], out["missing"]

    def finish(state):
        return {**out, "state": state, "label": LABELS[state]}

    if hours is None:
        missing.append("Production hours aren't set. Add them in Settings, Production hours.")
    if not rolls:
        missing.append("This job has no rolls to count.")
        return finish("insufficient")
    if not due:
        missing.append("The due date can't be read." if job["due_date"] else "The job has no due date.")
    past = bool(due_end and now > due_end)
    if past:
        reasons.append("The due date has passed")
    if not open_rolls:
        reasons.append("All rolls are done. The job isn't marked complete yet")
        out["hours_left"] = 0
        return finish("insufficient" if missing else "behind" if past else "on_track")

    own, n = _pace(job["id"], rolls, hours, pauses, held, now)
    similar = [p for p, size, inlay in history if size and (size, inlay) == (_same(job["label_size"]), _same(job["inlay_type"]))]
    pace, confidence, based_on = _choose_pace(own, n, similar, [h[0] for h in history])

    if hold:
        reasons.append(f"On hold: {HOLDS.summary(hold)}")
    if count["paused"]:
        reasons.append(f"{_plural(count['paused'], 'roll')} paused")
    if not started:
        reasons.append("No roll has started")
        if ready:
            reasons.append(f"Ready to run checklist: {ready['done']} of {ready['total']} done")
        if ahead:
            reasons.append(f"{_plural(ahead, 'job')} ahead of it in Priority")
    elif not busy and not hold:
        reasons.append("No roll is running")
    if own and n >= OWN_ROLLS and len(similar) >= SIMILAR_JOBS and own < 0.8 * median(similar):
        reasons.append(f"Running {round(100 - own / median(similar) * 100)}% slower than similar jobs")
    stopped = {(s, e or now) for (j, _), spans in pauses.items() if j == job["id"] for s, e in spans} \
        | {(s, e or now) for s, e in held.get(job["id"], [])}
    stood = _union_hours(stopped, hours)
    if stood >= 1:
        reasons.append(f"{stood:.0f} working hour{'' if round(stood) == 1 else 's'} lost to pauses and holds so far")

    labels, biggest = _left(job["id"], rolls, pace, hours, pauses, held, now)
    out["labels_left"] = round(labels)
    if not pace:
        missing.append(f"Not enough finished rolls to know the pace. It needs {OWN_ROLLS} on this job, or finished jobs like it.")
        return finish("behind" if past and hours else "insufficient")

    # Printers this job is on now. One that finished a roll minutes ago is being loaded again, not gone.
    recent = [r for r in rolls if r["status"] in DONE and (t := _ts(r["completed_at"])) and timedelta() <= now - t <= CHANGEOVER]
    lines = max(1, min(len({(r["printer"] or "").lower() for r in busy + recent}), len(open_rolls)))
    need = max(labels / lines, biggest) / pace
    if hold or not started:
        confidence = "low"
    on = _plural(lines, "printer")
    out.update(pace=round(pace), confidence=confidence, based_on=based_on, hours_left=round(need, 1),
               assumes=f"the hold ends now, on {on}" if hold else f"it keeps running on {on}" if busy else f"it runs from now on {on}")
    if hours is None:
        return finish("insufficient")
    end, slow = hours.add(now, need), hours.add(now, need * MARGIN[confidence])
    out["finish"] = end and f"{end:%Y-%m-%d %H:%M}"
    if not due_end:
        return finish("insufficient")
    if end is None or end > due_end:
        return finish("behind")
    if hold or slow is None or slow > due_end:
        if not hold:
            reasons.append("Little time to spare before the due date")
        return finish("at_risk")
    day_before = hours.end_of(date.fromisoformat(due) - timedelta(days=1))
    return finish("ahead" if started and day_before and slow <= day_before else "on_track")


def _union_hours(spans, hours):
    """Working hours covered by the spans, counting an overlap once."""
    total, last = 0, None
    for s, e in sorted(spans):
        s = max(s, last) if last else s
        if e > s:
            total += (hours.between(s, e) if hours and e - s <= MAX_SPAN else _worked(hours, s, e) or 0)
            last = e
    return total


# ---------------------------------------------------------------- all open jobs
def all_open(conn, now):
    """{"calculated_at", "hours_set", "jobs": {job id: forecast}} for every open job."""
    row = conn.execute("SELECT value FROM app_settings WHERE key=?", (SETTING,)).fetchone()
    setting = read_hours(row["value"]) if row else None
    hours = Hours(setting) if setting else None
    jobs, rolls = _open_jobs(conn), _rolls(conn)
    history = _history(conn, hours, row["value"] if row else "", now)
    pauses, held = _pauses(conn, OPEN), _held(conn, OPEN)
    READY.attach(conn, HOLDS.attach(conn, jobs))
    ranks = [j["priority_rank"] for j in jobs if j["priority_rank"]]
    out = {j["id"]: _job(j, rolls.get(j["id"], []), history, hours, pauses, held, j["hold"], j["ready"],
                         sum(r < j["priority_rank"] for r in ranks) if j["priority_rank"] else 0, now) for j in jobs}
    return {"calculated_at": f"{now:%Y-%m-%d %H:%M:%S}", "hours_set": hours is not None, "jobs": out}

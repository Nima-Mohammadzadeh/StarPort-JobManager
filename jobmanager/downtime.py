"""
downtime.py — a copy of the open jobs on every PC, for when the app is down
============================================================================
While Job Manager is open on a PC, the page fetches the list of open jobs every two minutes and keeps it in that browser's storage.
/downtime shows it. The browser keeps that page as well, so it opens with the app stopped, the host PC off and the browser restarted.
(A service worker would be the usual way, but browsers only allow one over https or on the host PC itself.)

Two things are kept apart on purpose. The page is only fetched again when it changed, because a browser throws a kept page away when
fetching it again fails halfway. The list is only replaced by a whole new one.

Rolls finished meanwhile are marked done on the page and stay in the browser. When the app answers again it shows them, and a person
looks them over before they are saved. This module only reads the database.
"""
from datetime import datetime

from jobmanager import attention as ATTN
from jobmanager import holds as HOLDS
from jobmanager import job_proof as JPROOF
from jobmanager import ready as READY
from jobmanager import ribbon as RIBBON

OLD_AFTER = 10                  # minutes until the page warns that it is no longer kept up to date
DONE = ("complete", "verified")
MARKS_MAX = 500                 # rolls sent in one go
ORDER = {"In Progress": 0, "On Hold": 1, "Pending": 2}


# ---------------------------------------------------------------- what is in it
def spans(nums):
    """[1,2,3,7] as "1–3, 7"."""
    out = []
    for n in sorted(nums):
        if out and n == out[-1][1] + 1:
            out[-1][1] = n
        else:
            out.append([n, n])
    return ", ".join(f"{a}–{b}" if b > a else f"{a}" for a, b in out)


def records(job, rolls, additions):
    """{roll number: record range to type into BarTender}. The same numbers as recMap() in index.html: each addition has its
    own data file, and numbering starts again in every file of qty_db rows."""
    seq, groups, out = {a["id"]: a["seq"] for a in additions}, {}, {}
    for r in rolls:
        groups.setdefault(r["addition_id"] or 0, []).append(r)
    for g, rs in groups.items():
        total, per, first = sum(r["quantity"] for r in rs), job["qty_db"] or 0, 1
        per = per if per and per < total else 0
        tag = f"ADD{seq.get(g, '')}" if g else "Original" if additions else ""
        for r in rs:
            end, parts = first + r["quantity"] - 1, []
            while first <= end:
                n = (first - 1) // per if per else 0
                last = min(end, (n + 1) * per) if per else end
                name = " ".join(x for x in (tag, f"DB{n + 1}" if per else "") if x)
                parts.append((f"{name}: " if name else "") + f"{first - n * per:,}–{last - n * per:,}")
                first = last + 1
            out[r["roll_number"]] = ", ".join(parts)
    return out


def _when(ts):
    t = ATTN._ts(ts)
    return f"{t:%m/%d %H:%M}" if t else ""


def _date(s):
    iso = ATTN.due_iso(s)
    return f"{iso[5:7]}/{iso[8:]}/{iso[:4]}" if iso else (s or "")


def _roll(r, recs, note):
    if r["status"] in ("running", "paused"):
        run = r["status"] == "running"
        who, at = (r["started_by"], r["started_at"]) if run else (r["paused_by"] or r["started_by"], r["paused_at"])
        words = " · ".join(x for x in ("Running" if run else "Stopped partway", r["printer"], who, _when(at)) if x)
    else:
        words = "Not started"
    return {"n": r["roll_number"], "first": r["serial_start"] or 0, "state": r["status"], "words": words, "quantity": r["quantity"],
            "records": recs.get(r["roll_number"], ""), "note": note,
            "serials": f"{r['serial_start']:,}–{r['serial_end']:,}" if r["serial_start"] and r["serial_end"] else ""}


def _job(conn, j, today):
    rolls = [dict(r) for r in conn.execute("SELECT * FROM job_rolls WHERE job_id=? ORDER BY roll_number", (j["id"],))]
    adds = [dict(r) for r in conn.execute("SELECT id, seq FROM job_additions WHERE job_id=?", (j["id"],))]
    notes = [dict(r) for r in conn.execute("SELECT * FROM job_notes WHERE job_id=? ORDER BY id", (j["id"],))]
    on_roll = {n["roll_number"]: n["body"] for n in notes if n["roll_number"]}          # the newest one wins
    recs, done = records(j, rolls, adds), [r for r in rolls if r["status"] in DONE]
    hold, proof = HOLDS.view(conn, j), JPROOF.view(conn, j)
    left = READY.open_titles(READY.view(conn, j)) if j["ready_state"] == "open" else []
    ribbon = RIBBON.with_ribbon(dict(j))["ribbon"]
    due = ATTN.due_iso(j["due_date"])
    stop = []                                                                           # what has to be sorted out before it runs
    if hold:
        stop.append("On hold: " + HOLDS.summary(hold) + (f". {hold['note']}" if hold["note"] else ""))
    if left:
        stop.append("Not ready to run. Still open: " + ", ".join(left))
    if proof and proof["stale"]:
        stop.append(f"{proof['title']}. {proof['text']}")
    return {**{k: j[k] for k in ("id", "customer", "title", "job_number", "status", "priority_rank", "folder_path", "template_path", "notes")},
            "ticket": j["job_ticket"] or j["job_number"], "due": _date(j["due_date"]), "late": bool(due and due < today), "stop": stop,
            "facts": [(k, v) for k, v in (
                ("Item code", j["part_number"]), ("UPC", j["upc"]), ("PO", j["po_number"]), ("Label size", j["label_size"]),
                ("Inlay", j["inlay_type"]), ("Ribbon", ribbon["text"] if ribbon else ""),
                ("Ordered", f"{j['quantity']:,}" if j["quantity"] else ""),
                ("Labels per roll", f"{j['lpr']:,}" if j["lpr"] else "")) if v],
            "important": [n["body"] + (f" ({n['author']})" if n["author"] else "") for n in notes if n["important"]],
            "rolls": [_roll(r, recs, on_roll.get(r["roll_number"], "")) for r in rolls if r["status"] not in DONE],
            "running": spans(r["roll_number"] for r in rolls if r["status"] == "running"),
            "done": spans(r["roll_number"] for r in done), "roll_total": len(rolls), "roll_done": len(done),
            "labels": sum(r["quantity"] for r in rolls), "labels_done": sum(r["quantity"] for r in done)}


def jobs(conn, now):
    """The open jobs: the Priority list in its order, then running, held and waiting jobs, soonest due first."""
    rows = [dict(r) for r in conn.execute(f"SELECT j.* FROM jobs j WHERE {ATTN.OPEN}")]
    rows.sort(key=lambda j: (j["priority_rank"] is None, j["priority_rank"] or 0, ORDER[j["status"]],
                             ATTN.due_iso(j["due_date"]) or "9999", j["id"]))
    return [_job(conn, j, f"{now:%Y-%m-%d}") for j in rows]


# ---------------------------------------------------------------- rolls marked done on the page
def read_marks(rows):
    """The marks as sent, cleaned. Raises ValueError when they can't be read."""
    if not isinstance(rows, list) or not rows or len(rows) > MARKS_MAX or not all(isinstance(m, dict) for m in rows):
        raise ValueError("The marked rolls can't be read. Enter them in Roll tracking by hand.")
    text = lambda m, k, n: " ".join(m[k].split())[:n] if isinstance(m.get(k), str) else ""
    out = {}
    for m in rows:
        nums = [m.get(k) for k in ("job", "roll", "quantity", "first")]
        at = ATTN._ts(m.get("at"))
        if not all(type(n) is int and 0 <= n < 2 ** 53 for n in nums) or not at or not text(m, "who", 40):
            raise ValueError("One of the rolls can't be read. Enter them in Roll tracking by hand.")
        out[nums[0], nums[1]] = {"job": nums[0], "roll": nums[1], "quantity": nums[2], "first": nums[3], "number": text(m, "number", 40),
                                 "ticket": text(m, "ticket", 60), "who": text(m, "who", 40), "note": text(m, "note", 300), "at": f"{at:%Y-%m-%d %H:%M:%S}"}
    return list(out.values())


def look_at(conn, m, blocked):
    """What saving a mark would do: state is new (can be saved), done (nothing to do) or no, with the reason in text.
    blocked(conn, job) gives the reason this job's rolls can't be completed, or "". """
    job = conn.execute("SELECT * FROM jobs WHERE id=?", (m["job"],)).fetchone()
    if not job or job["job_number"] != m["number"]:
        return {**m, "state": "no", "text": "This job isn't in Job Manager any more"}
    r = conn.execute("SELECT * FROM job_rolls WHERE job_id=? AND roll_number=?", (m["job"], m["roll"])).fetchone()
    m = {**m, "ticket": job["job_ticket"] or job["job_number"], "customer": job["customer"]}
    if not r or r["quantity"] != m["quantity"] or (r["serial_start"] or 0) != m["first"]:
        return {**m, "state": "no", "text": "The job's rolls have changed since the copy was saved"}
    if r["status"] in DONE:
        return {**m, "state": "done", "text": "Already done" + (f", by {r['completed_by']}" if r["completed_by"] else "")}
    if r["started_at"] and r["started_at"] > m["at"]:
        return {**m, "state": "no", "text": "Started again in Job Manager after this"}
    why = blocked(conn, dict(job))
    return {**m, "state": "no", "text": why} if why else {**m, "state": "new", "text": ""}


def mark_note(m):
    """Goes on the roll, because Job Manager's own time is when it was sent in."""
    return f"Done {_when(m['at'])} while Job Manager was down." + (f" {m['note']}" if m["note"] else "")

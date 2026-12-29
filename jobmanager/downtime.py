"""
downtime.py — a copy of the open jobs for when the app is down
==============================================================
Every two minutes the host PC writes one web page with the open jobs to the top of the job folders. It opens from any PC that
has the share, with the app stopped or the host PC off. Browsers can't keep a page for later from a plain http address, which
is why it is a file on the share and not something each browser saves.

It only reads the database. The page is written under another name and then swapped in, so nobody opens half a page. It runs in
its own thread, which nothing waits for: a slow or missing share only makes the copy older, and the page always says how old it is.
"""
import os
import threading
import time
from datetime import datetime

from jobmanager import attention as ATTN
from jobmanager import holds as HOLDS
from jobmanager import job_proof as JPROOF
from jobmanager import ready as READY
from jobmanager import ribbon as RIBBON

FILE_NAME = "Job list for when the app is down.html"
EVERY = 120                     # seconds between copies
OLD_AFTER = 10                  # minutes until the page warns that it is no longer kept up to date
DONE = ("complete", "verified")
ORDER = {"In Progress": 0, "On Hold": 1, "Pending": 2}
_state = {"path": None, "at": None, "error": None}


def state():
    """Where the copy is, when it was last saved, and why the latest try failed (None when it didn't). Reads no files."""
    return _state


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
    return {"n": r["roll_number"], "state": r["status"], "words": words, "quantity": r["quantity"],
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


# ---------------------------------------------------------------- saving it
def write(folder, html):
    """Swap the new page in. The folder is never made here: when it isn't there, the share isn't either."""
    path = os.path.join(folder, FILE_NAME)
    tmp = path + ".tmp"                      # always the same name, so one left by a crash is used again
    try:
        with open(tmp, "w", encoding="utf-8") as fh:
            fh.write(html)
            fh.flush()
            os.fsync(fh.fileno())
        os.replace(tmp, path)
    except OSError:
        try:
            os.remove(tmp)
        except OSError:
            pass
        raise
    return path


def save(connect, render, folder, explain, now=None):
    """One copy. Never raises: the result goes in state(), and a failure leaves the last good copy where it is."""
    global _state
    now = now or datetime.now()
    try:
        with connect() as conn:
            found = jobs(conn, now)
        path = write(folder, render(jobs=found, saved=now, saved_ms=int(now.timestamp() * 1000), old_after=OLD_AFTER))
    except Exception as e:
        _state = {**_state, "error": explain(e)}
        return False
    _state = {"path": path, "at": f"{now:%Y-%m-%d %H:%M:%S}", "error": None}
    return True


def start(*args):
    def run():
        while True:
            before = _state["error"]
            if not save(*args) and not before:
                print(f"  [COPY] the job list for downtime couldn't be saved: {_state['error']}")
            time.sleep(EVERY)
    threading.Thread(target=run, daemon=True, name="downtime-copy").start()

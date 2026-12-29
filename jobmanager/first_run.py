"""
first_run.py: the first time an item runs, a second person looks at the first label
===================================================================================
An item is "new" when no finished work for it is found in Job Manager, and "changed" when its size, inlay or proof is not
what it was last time. Both are worked out from past jobs each time and never stored. Imported old jobs may lack details:
a blank never counts as different.

Such a job gets one more line at the end of Ready to run (ready.py). Its tick is a row in job_ready like any other: done_by
is the person who looked, or QA for someone working alone, and the answer names the size, inlay and proof they saw, so changing one of those asks again.
"""
import re

from jobmanager import epc_sample as SAMPLE
from jobmanager.proofs import proof_library as PLIB

KEY, TITLE, HOLD_REASON = "first", "First label", "Quality"
SETTING = "first_run_checks"            # on unless switched off in Settings

_words = lambda s: " ".join(str(s or "").lower().split())


def _item(job):
    """The UPC an item is known by, whatever its leading zeros. Empty for a job without one."""
    return PLIB.upc_key(job.get("upc")) or _words(job.get("upc"))


def _name(job):
    return job.get("job_ticket") or job["job_number"]


class Past:
    """Every job that has run, newest first by item. Read once, and only when a job asks."""

    def __init__(self, conn):
        self.conn, self._by, self._on = conn, None, None

    def on(self):
        if self._on is None:
            row = self.conn.execute("SELECT value FROM app_settings WHERE key=?", (SETTING,)).fetchone()
            self._on = not row or row[0] == "1"
        return self._on

    def _load(self):
        self._by = {}
        for r in self.conn.execute("""
                SELECT j.id, j.job_number, j.job_ticket, j.customer, j.title, j.upc, j.data_sheet, j.proof_id, j.label_size, j.inlay_type,
                       j.proof_pf, COALESCE(j.completed_at, r.last, j.updated_at) AS ran
                  FROM jobs j LEFT JOIN (SELECT x.job_id, MAX(COALESCE(x.completed_at, '')) AS last FROM jobs o JOIN job_rolls x ON x.job_id=o.id
                                          WHERE o.status NOT IN ('Complete','Cancelled') AND x.status IN ('complete','verified') GROUP BY x.job_id) r ON r.job_id=j.id
                 WHERE j.status='Complete' OR r.job_id IS NOT NULL
                 ORDER BY ran DESC, j.id DESC"""):
            self._by.setdefault(_item(r := dict(r)), []).append(r)

    def runs(self, job):
        """This customer's earlier jobs for the item, newest first. Without a UPC, an item is known by its chosen proof or its
        title, else by its customer's data sheet."""
        if self._by is None:
            self._load()
        upc = _item(job)
        mine = [r for r in self._by.get(upc, []) if r["id"] != job["id"] and PLIB.customers_fit(r["customer"], job["customer"])]
        if upc:
            return mine
        return ([r for r in mine if (job.get("proof_id") and r["proof_id"] == job["proof_id"]) or _words(r["title"]) == _words(job["title"])]
                or [r for r in mine if job.get("data_sheet") and r["data_sheet"] == job["data_sheet"]])


def _proof_change(conn, now, was):
    v = {r["pf_number"]: r for r in conn.execute("SELECT pf_number, proof_id, n FROM proof_versions WHERE pf_number IN (?,?)", (now, was))}
    if now in v and was in v and v[now]["proof_id"] == v[was]["proof_id"]:
        return f"The proof is v{v[now]['n']}, it was v{v[was]['n']}"
    return f"The proof is {now}, it was {was}"


def need(conn, job):
    """Why someone else has to look at this job's first label: {"kind", "title", "text"}, or None. job["past"] shares one Past
    between the jobs of a list."""
    past = job.get("past") or Past(conn)
    if not past.on():
        return None
    runs = past.runs(job)
    if not runs:
        return {"kind": "new", "title": "First run", "text": f"This item was not found in Job Manager for {job['customer']}"}
    out = []
    # compared with the last job that has the detail filled in
    for field, words, same in (("label_size", "size", PLIB.sizes_fit), ("inlay_type", "inlay", PLIB.inlays_fit), ("proof_pf", "proof", lambda a, b: a == b)):
        last = next((r for r in runs if (r[field] or "").strip()), None)
        now = (job.get(field) or "").strip()
        if last and now and not same(last[field], now):
            shown = PLIB.shown_size if field == "label_size" else str
            text = _proof_change(conn, now, last[field]) if field == "proof_pf" else f"The {words} is {shown(now)}, it was {shown(last[field])}"
            out.append(f"{text} on {_name(last)}")
    return {"kind": "changed", "title": "Changed since last time", "text": ". ".join(out)} if out else None


def _seen(job):
    """What a tick is about."""
    parts = [PLIB.shown_size(job["label_size"]) if job.get("label_size") else "", job.get("inlay_type") or "",
             f"proof {job['proof_pf']}" if job.get("proof_pf") else ""]
    return "Looks right" + (": " + ", ".join(p for p in parts if p) if any(parts) else "")


def add(conn, job, v, tick):
    """Puts the line at the end of a checklist that needs it. v["first"] says why, for the job screen and the lists."""
    is_open = v["state"] == "open"
    why = need(conn, job) if is_open else None
    if not (why if is_open else tick):
        return v
    done = bool(tick and (not is_open or tick["answer"] == _seen(job)))
    v["lines"].append({
        "key": KEY, "title": TITLE, "done": done, "app": False, "by_app": False, "options": None, "input": False, "second": True, "hold_reason": HOLD_REASON,
        "detail": f"{why['title']}. {why['text']}. A second person or QA looks at the printed sample" if why else "",
        "answer": tick["answer"] if done else None, "by": tick["done_by"] if done else None, "at": tick["done_at"] if done else None})
    if why:
        v["first"] = {**why, "done": done}
    v["total"] += 1
    v["done"] += done
    return v


def problem(conn, job, second, who, encoding):
    """What is wrong with this tick, or None. encoding is the tick of whoever printed the sample, when there is one."""
    if not need(conn, job):
        return "This item ran before with the same details, so nobody else has to look"
    if not isinstance(second, str) or not second.strip():
        return "Enter the name of the person who looked at the label"
    if SAMPLE.has_epcs(job) and not encoding:
        return "Close Encoding first. Its printed sample is the label to look at"
    printed = encoding["done_by"] if encoding else who
    if _words(printed) == _words(second):
        return f"{printed} printed this label. Someone else has to look at it" if encoding else "Someone other than you has to look at it"
    return None


def save(conn, job, second, now):
    """Returns the words for the activity log."""
    second = " ".join(re.sub(r"[\x00-\x1f]", " ", second).split())[:40]
    why = need(conn, job)
    conn.execute("INSERT OR REPLACE INTO job_ready (job_id, line, answer, done_by, done_at) VALUES (?,?,?,?,?)",
                 (job["id"], KEY, _seen(job), second, f"{now:%Y-%m-%d %H:%M:%S}"))
    return f"{TITLE} checked by {second} ({why['title'].lower()}. {why['text']})"

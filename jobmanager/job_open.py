"""
job_open.py — who has a job open, and what was saved while someone was editing
==============================================================================
Each open page says every few seconds which job it shows. That is kept in memory only: nothing goes in the
database or the activity log, and a page that goes quiet drops off by itself. It warns; it never locks a job.
"""
import re
import threading
import time

GONE_AFTER = 90          # seconds without word from a page. Browsers slow a page in the background to one call a minute.
DOING = ("open", "rolls", "editing")      # looking at it, in Roll tracking, changing it; the last one wins for a PC

_pages = {}              # page id -> {job, doing, name, pc, at}
_lock = threading.Lock()
_clock = time.monotonic


def seen(page, pc, name, job_id, doing):
    """Note what this page shows (doing None: nothing to tell the others) and answer who else has job_id open:
    one line per PC and name, the ones editing first."""
    now, others = _clock(), {}
    with _lock:
        for key in [k for k, p in _pages.items() if now - p["at"] > GONE_AFTER]:
            del _pages[key]
        if job_id and doing in DOING:
            _pages[page] = {"job": job_id, "doing": doing, "name": name, "pc": pc, "at": now}
        else:
            _pages.pop(page, None)
        for key, p in _pages.items():
            if not job_id or p["job"] != job_id or key == page or p["pc"] == pc:      # another tab on the same PC is no one else
                continue
            who = (p["pc"], p["name"])
            others[who] = max(others.get(who, "open"), p["doing"], key=DOING.index)
    out = [{"name": name, "doing": what} for (_pc, name), what in others.items()]
    return sorted(out, key=lambda o: (-DOING.index(o["doing"]), o["name"].lower()))


def _text(v):
    return str(v if v is not None else "").strip()


def saved_since(conn, job, was, fields):
    """What someone else saved in `job` since a page read it. `was` is {field: value} as that page got it.
    None when nothing differs, else the new values with who saved them and when."""
    now = {f: _text(job.get(f)) for f in fields if f in was and _text(job.get(f)) != _text(was[f])}
    if not now:
        return None
    names = [f.replace("_", " ") for f in now]
    for r in conn.execute("SELECT ts, actor, message FROM activity WHERE job_id=? AND kind='edited' ORDER BY id DESC LIMIT 20", (job["id"],)):
        said = re.search(r": (?:changed|put back) ([^;]*)", r["message"])
        if said and set(names) & set(said[1].split(", ")):
            return {"now": now, "by": r["actor"], "at": r["ts"]}
    return {"now": now, "by": None, "at": None}

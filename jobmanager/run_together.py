"""
run_together.py — jobs worth running one after another, offered under Priority on the Jobs screen
=================================================================================================
Jobs match when they use the same ribbon, label size and inlay (and the same material, when it is filled in: BOPP and
HDPE take the same ribbon but are different rolls of labels). A job with one of the three blank is left out.

Nothing moves by itself: offers() works out what could move, and put() does one offer when someone presses its button.
The app doesn't know how long a job takes, so due dates are kept by order:
  * a job is never put behind one that is due later than it, and no due date counts as the latest;
  * nothing new goes in front of a job that is due today or late.
Only the jobs in the offer change places. The others stay in the order the team put them in.
"""
import re

from jobmanager import ribbon as RIBBON
from jobmanager.attention import OPEN, due_iso
from jobmanager.stock_parts import clean_size

NO_DATE = "9999-12-31"
_WIDTH_AT_END = re.compile(r"\s+(\d+(?:\.\d+)?|\.\d+)\s*(?:\"|''|in\.?)$", re.I)


def setup(job):
    """What has to be on the printer: {"ribbon", "size", "inlay", "key"}, or None when one of the three isn't filled in."""
    job = RIBBON.with_ribbon(dict(job))
    rb, inlay = job["ribbon"], " ".join(str(job["inlay_type"] or "").split())
    size = clean_size(job["label_size"])
    if not rb or not size or not inlay:
        return None
    code, width = " ".join(rb["code"].split()), rb["width"]
    typed = _WIDTH_AT_END.search(code)
    if typed:                                                # "AXR1 4.33 in" typed by hand is AXR1, 4.33"
        code, width = code[:typed.start()], f'{float(typed[1]):g}"'
    return {"ribbon": f"{code} {width}" if width else code, "size": size, "inlay": inlay,
            "key": (code.lower(), width, re.sub(r"\s", "", size.lower()), re.sub(r"[\W_]", "", inlay.lower()), rb["material"])}


def _jobs(conn, today):
    """(the priority list in order, the open jobs that aren't on it). "setup" is None for a job with nothing to run now."""
    rows = [dict(r) for r in conn.execute(f"""SELECT j.id, j.job_number, j.job_ticket, j.customer, j.status, j.due_date,
        j.priority_rank, j.label_size, j.inlay_type, j.material, j.ribbon_color, j.ribbon, ({OPEN}) AS is_open,
        EXISTS (SELECT 1 FROM job_rolls r WHERE r.job_id=j.id) AND NOT EXISTS (SELECT 1 FROM job_rolls r
            WHERE r.job_id=j.id AND r.status NOT IN ('complete','verified')) AS rolls_done
        FROM jobs j WHERE j.archived_at IS NULL AND (j.priority_rank IS NOT NULL OR {OPEN}) ORDER BY j.priority_rank, j.id""")]
    for j in rows:
        j["runs"] = j["status"] in ("Pending", "In Progress") and not j["rolls_done"]
        j["setup"] = setup(j) if j["runs"] else None
        due = due_iso(j["due_date"]) or NO_DATE
        j["due"] = "" if due <= today else due               # due today and late come first, in the order they are in
    return ([j for j in rows if j["priority_rank"] is not None],
            sorted((j for j in rows if j["priority_rank"] is None), key=lambda j: j["due"]))


def _stays_ahead(a, b):
    """a is in front of b now. True when it has to stay there."""
    return bool(a["is_open"] and b["is_open"]) and (a["due"] < b["due"] or a["due"] == "")


def _setups(listed):
    """How many times the printer is set up to run this list from top to bottom. A job we can't compare counts as its own."""
    keys = [j["setup"]["key"] if j["setup"] else j["id"] for j in listed if j["runs"]]
    return sum(1 for i, k in enumerate(keys) if i == 0 or k != keys[i - 1])


def _together(listed, members):
    """The priority list with `members` in one block near the first of them, or None when a due date is in the way."""
    ids = {m["id"] for m in members}
    line = listed + [m for m in members if m["priority_rank"] is None]
    at = {j["id"]: i for i, j in enumerate(line)}
    others = [j for j in listed if j["id"] not in ids]
    first = min(at[i] for i in ids)
    slot, last = sum(1 for o in others if at[o["id"]] < first), len(others)
    for i, o in enumerate(others):
        if any(at[o["id"]] < at[m["id"]] and _stays_ahead(o, m) for m in members):
            slot = max(slot, i + 1)
        if any(at[m["id"]] < at[o["id"]] and _stays_ahead(m, o) for m in members):
            last = min(last, i)
    if slot > last:
        return None
    return others[:slot] + sorted(members, key=lambda m: (m["due"], at[m["id"]])) + others[slot:]


def _offer(listed, members):
    new = _together(listed, members)
    ids = {m["id"] for m in members}
    added = [m for m in members if m["priority_rank"] is None]
    saves = _setups(listed) + len(added) - _setups(new)      # a job not on the list yet would be a setup of its own
    if saves < 1:
        return None
    was = {j["id"]: i for i, j in enumerate(listed)}
    now = {j["id"]: i for i, j in enumerate(new)}
    passed = [o for o in listed if o["is_open"] and o["id"] not in ids and any(
        now[i] < now[o["id"]] and was.get(i, len(listed)) > was[o["id"]] for i in ids)]
    s = members[0]["setup"]
    return {"ribbon": s["ribbon"], "size": s["size"], "inlay": s["inlay"], "saves": saves,
            "jobs": [{"id": j["id"], "ticket": j["job_ticket"] or j["job_number"], "customer": j["customer"],
                      "due_date": j["due_date"], "rank": j["priority_rank"], "new_rank": now[j["id"]] + 1}
                     for j in new if j["id"] in ids],
            "passed": [o["job_ticket"] or o["job_number"] for o in passed],
            "order": [j["id"] for j in new]}


def offers(conn, now, skip=()):
    """Groups that can be put together, most saved first. Each stands alone: after one is done, work them out again.
    skip = ids of jobs someone left out; they keep their place like any other job."""
    listed, rest = _jobs(conn, f"{now:%Y-%m-%d}")
    same = {}
    for j in listed + rest:
        if j["setup"] and j["id"] not in skip:
            same.setdefault(j["setup"]["key"], []).append(j)
    out = []
    for jobs in same.values():
        blocks = []                                          # a due date in between can split a group into two blocks
        for j in jobs:
            block = next((b for b in blocks if _together(listed, b + [j])), None)
            if block:
                block.append(j)
            else:
                blocks.append([j])
        out += [o for o in (_offer(listed, b) for b in blocks if len(b) > 1) if o]
    return sorted(out, key=lambda o: -o["saves"])


def put(conn, ids, now, skip=()):
    """Do the offer made of exactly these jobs and return it, or None when it isn't on offer any more."""
    offer = next((o for o in offers(conn, now, skip) if {j["id"] for j in o["jobs"]} == set(ids)), None)
    if offer:
        for rank, jid in enumerate(offer["order"], start=1):
            conn.execute("UPDATE jobs SET priority_rank=? WHERE id=?", (rank, jid))
    return offer

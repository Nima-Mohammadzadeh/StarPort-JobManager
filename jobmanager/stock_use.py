"""
stock_use.py — ribbon and inlays taken off the Inventory as rolls are completed
===============================================================================
A completed roll takes off the ribbon and inlays its labels used, damaged ones (roll_stops.py) included. Reopening or
resetting it puts the same back. needs() adds up what the open jobs still take, and who runs short.

Only something counted in Inventory is taken off, and only when what a full roll holds is known: a count nobody made
can't be kept right. Damaged labels count when the roll is completed, not at the stop.

    ribbon   labels x (label length + gap) against the meters on a ribbon roll
    inlays   one per label against the inlays on a roll
"""
from jobmanager import inventory as INVENTORY
from jobmanager import ribbon as RIBBON
from jobmanager.attention import DONE, OPEN, due_iso
from jobmanager.output.generators import production_qty

COUNTED = "counted"             # the history's word for a typed count (inventory.change)
SAME = "section=? AND item=? COLLATE NOCASE AND width=?"


def _uses(job):
    """What one label of the job takes: [(section key, item, width, amount in the unit a full roll is measured in)]."""
    out, inlay = [], " ".join(str(job.get("inlay_type") or "").split())
    ribbon = RIBBON.stocked(RIBBON.with_ribbon(dict(job)).get("ribbon"))
    feed = RIBBON.label_feed(job.get("label_size"), job.get("title"), job.get("part_number"))
    if ribbon and feed:
        out.append(("ribbon", *ribbon, feed * 0.0254))
    if inlay:
        out.append(("inlays", inlay, "", 1))
    return out


def _stock(conn, section, item, width):
    """(rolls on hand, what a full roll holds, its name as listed there) of something counted, or None when it never was."""
    where = (section, item, width)
    row = conn.execute(f"SELECT * FROM inventory_stock WHERE {SAME}", where).fetchone()
    if not row or not conn.execute(f"SELECT 1 FROM inventory_log WHERE {SAME} LIMIT 1", where).fetchone():
        return None
    return row["on_hand"], row["per_roll"] or INVENTORY.SECTIONS[section].roll_holds(item), row["item"]


def _damaged(conn, where="1=1", args=()):
    return {(r[0], r[1]): r[2] for r in conn.execute(
        f"SELECT job_id, roll_number, SUM(damaged) FROM roll_stops WHERE damaged > 0 AND {where} GROUP BY job_id, roll_number", args)}


def _move(conn, section, item, width, change, on_hand, who, ts, note):
    conn.execute(f"UPDATE inventory_stock SET on_hand=?, updated_at=?, updated_by=? WHERE {SAME}", (on_hand, ts, who, section, item, width))
    conn.execute("INSERT INTO inventory_log (ts, section, item, width, change, on_hand, who, note) VALUES (?,?,?,?,?,?,?,?)",
                 (ts, section, item, width, round(change, 4), on_hand, who, note))


def _rolls_words(job, nums):
    return f"{job['job_ticket'] or job['job_number']} roll{'s' if len(nums) > 1 else ''} " + (
        str(nums[0]) if len(nums) == 1 else f"{nums[0]} to {nums[-1]}" if nums[-1] - nums[0] == len(nums) - 1 else ", ".join(map(str, nums)))


# ---------------------------------------------------------------- changing
def take(conn, job, nums, who, ts):
    """These rolls were just completed: take off what they used. The caller holds the write lock and commits."""
    INVENTORY.init_schema(conn)
    damaged = _damaged(conn, "job_id=?", (job["id"],))
    qty = {r[0]: r[1] or 0 for r in conn.execute("SELECT roll_number, quantity FROM job_rolls WHERE job_id=?", (job["id"],))}
    for section, item, width, each in _uses(job):
        stock = _stock(conn, section, item, width)
        if not stock or not stock[1]:
            continue
        had = {r[0] for r in conn.execute("SELECT roll_number FROM inventory_use WHERE job_id=? AND section=?", (job["id"], section))}
        rolls = sorted(n for n in set(nums) if n in qty and n not in had)       # one already taken off (kept by a restore) is not taken twice
        before = left = stock[0]
        labels, short = 0, False
        for n in rolls:
            count = qty[n] + damaged.get((job["id"], n), 0)
            used = round(count * each / stock[1], 4)
            took = min(used, left)
            short, left, labels = short or took < used, round(left - took, 4), labels + count
            conn.execute("INSERT INTO inventory_use (job_id, roll_number, section, item, width, rolls, ts) VALUES (?,?,?,?,?,?,?)",
                         (job["id"], n, section, item, width, took, ts))
        if left != before:
            _move(conn, section, item, width, left - before, left, who, ts,
                  f"{_rolls_words(job, rolls)}, {labels:,} labels" + (", more than was counted" if short else ""))


def give_back(conn, job, nums, who, ts):
    """These rolls are no longer complete: put back what they took. A count typed since then stands as it is."""
    INVENTORY.init_schema(conn)
    back = {}
    for n in sorted(nums):
        for r in conn.execute("SELECT * FROM inventory_use WHERE job_id=? AND roll_number=?", (job["id"], n)).fetchall():
            counted = conn.execute(f"SELECT 1 FROM inventory_log WHERE {SAME} AND note=? AND ts>?",
                                   (r["section"], r["item"], r["width"], COUNTED, r["ts"])).fetchone()
            if r["rolls"] and not counted:
                back.setdefault((r["section"], r["item"], r["width"]), []).append((n, r["rolls"]))
        conn.execute("DELETE FROM inventory_use WHERE job_id=? AND roll_number=?", (job["id"], n))
    for key, took in back.items():
        stock = _stock(conn, *key)
        if stock:
            total = round(sum(x for _, x in took), 4)
            _move(conn, *key, total, round(stock[0] + total, 4), who, ts, f"{_rolls_words(job, [n for n, _ in took])} reopened")


# ---------------------------------------------------------------- reading
def needs(conn):
    """What the open jobs still need of everything they use, keyed (section, item as inventory._key gives it, width):
    {"labels", "rolls" (None when a full roll isn't known), "on_hand", "per_roll", "short" (rolls), "jobs": [{job_id, ticket, labels, rolls, short, left}]}.
    Jobs get stock in Priority order, then by due date. "short" is set only for something counted."""
    INVENTORY.init_schema(conn)
    jobs = [dict(r) for r in conn.execute(f"SELECT j.* FROM jobs j WHERE {OPEN}")]
    jobs.sort(key=lambda j: (j["priority_rank"] is None, j["priority_rank"] or 0, due_iso(j["due_date"]) or "9999", j["id"]))
    open_ = f"job_id IN (SELECT j.id FROM jobs j WHERE {OPEN})"
    damaged, left, has_rolls = _damaged(conn, open_), {}, set()
    for r in conn.execute(f"SELECT job_id, roll_number, quantity, status FROM job_rolls WHERE {open_}"):
        has_rolls.add(r["job_id"])
        if r["status"] not in DONE:
            left[r["job_id"]] = left.get(r["job_id"], 0) + (r["quantity"] or 0) + damaged.get((r["job_id"], r["roll_number"]), 0)
    out = {}
    for j in jobs:
        labels = left.get(j["id"], 0) if j["id"] in has_rolls else production_qty(j["quantity"] or 0, j["overage_pct"] or 0)
        if labels <= 0:                                     # rolls are made when a job is first opened: until then, its quantity
            continue
        for section, item, width, each in _uses(j):
            key = (section, INVENTORY._key(item), width)
            if key not in out:
                stock = _stock(conn, section, item, width)
                per = stock[1] if stock else INVENTORY.SECTIONS[section].roll_holds(item)
                if not per:
                    per = None
                out[key] = {"item": stock[2] if stock else item, "section": section, "width": width, "per_roll": per, "labels": 0, "rolls": 0 if per else None,
                            "short": 0, "jobs": [], "on_hand": stock[0] if stock else 0, "_left": stock[0] if stock and per else None}
            n = out[key]
            rolls = labels * each / n["per_roll"] if n["per_roll"] else None
            one = {"job_id": j["id"], "ticket": j["job_ticket"] or j["job_number"], "labels": int(labels), "rolls": rolls, "short": 0, "left": n["_left"]}
            if n["_left"] is not None:
                one["short"] = max(0, round(rolls - n["_left"], 4))
                n["_left"] = max(0, n["_left"] - rolls)
            n["labels"] += int(labels)
            n["rolls"] = None if rolls is None else n["rolls"] + rolls
            n["short"] = round(n["short"] + one["short"], 4)
            n["jobs"].append(one)
    return out


def _amount(rolls):
    n = 0.01 if 0 < rolls < 0.01 else round(rolls, 2)
    return f"{n:g} roll{'' if n == 1 else 's'}"


def words(section, labels, rolls, left, per_roll):
    """"needs 4,500, 1,200 left": inlays are thought of one by one, ribbon by the roll."""
    if section == "inlays":
        have = int(left * per_roll + 0.5)
        return f"needs {labels:,}, {f'{have:,}' if have else 'none'} left"
    return f"needs {_amount(rolls)}, {_amount(left) if left else 'none'} left"


def short_jobs(conn):
    """{job id: [text]}: what each open job will run out of, in plain words. What is left is after the jobs before it."""
    out = {}
    for n in needs(conn).values():
        for j in n["jobs"]:
            if j["short"]:
                out.setdefault(j["job_id"], []).append(f"{n['item']} {n['width']}".strip() + ": "
                                                       + words(n["section"], j["labels"], j["rolls"], j["left"], n["per_roll"]) + " for it")
    return out


def overview(conn):
    """The Inventory page's sections (inventory.overview), each row with what the open jobs still need of it:
    "need" {labels, rolls, short, jobs: the tickets that run short}, or None."""
    sections, need = INVENTORY.overview(conn), needs(conn)
    for s in sections:
        for r in s["rows"]:
            n = need.get((s["key"], INVENTORY._key(r["item"]), r["width"]))
            r["need"] = n and {"labels": n["labels"], "rolls": None if n["rolls"] is None else round(n["rolls"], 2),
                               "short": round(n["short"], 2), "jobs": [j["ticket"] for j in n["jobs"] if j["short"]]}
    return sections

"""
packing.py: which box each finished roll was packed in
======================================================
The box is kept on the roll itself (job_rolls.box, packed_at, packed_by, packed_how). Only a roll that is done can be
packed, and a roll that is reopened or reset comes out of its box. Boxes are numbers a person picks; an empty box isn't kept.
"""
import re

BOX_MAX = 999
DONE = ("complete", "verified")
FIELDS = ("roll_number", "quantity", "serial_start", "serial_end", "epc_start", "epc_end", "status",
          "box", "packed_at", "packed_by", "packed_how")


class PackError(ValueError):
    def __init__(self, message, **extra):
        super().__init__(message)
        self.extra = extra


def _whole(v):
    """v as a whole number, or None. True, 1.5 and "x" are not."""
    if isinstance(v, int) and not isinstance(v, bool):
        return v
    return int(v) if isinstance(v, str) and re.fullmatch(r"[0-9]{1,6}", v.strip()) else None


def box_number(v):
    n = _whole(v)
    if n is None or not 1 <= n <= BOX_MAX:
        raise PackError(f"Enter a box number from 1 to {BOX_MAX}.")
    return n


def roll_numbers(v):
    nums = [_whole(n) for n in v] if isinstance(v, list) else []
    if not nums or None in nums:
        raise PackError("Pick at least one roll.")
    return sorted(set(nums))


def rolls_word(nums):
    return "roll" if len(nums) == 1 else "rolls"


def _list(nums):
    return ", ".join(map(str, nums[:8])) + (f" and {len(nums) - 8} more" if len(nums) > 8 else "")


def typed(raw):
    """The rolls typed by hand, such as "6" or "1-5", or None when it is something else (a tag)."""
    m = re.fullmatch(r"\s*([0-9]{1,4})\s*(?:[-\u2013]\s*([0-9]{1,4})\s*)?", raw, re.ASCII)
    if not m:
        return None
    a, b = int(m[1]), int(m[2] or m[1])
    if a > b:
        raise PackError(f"Type the lower roll number first, such as {b}-{a}.")
    return list(range(a, b + 1))


def scanned(conn, job, epc, lookup):
    """The roll of this job that a scanned tag is on. lookup() is the app's tag lookup for this job."""
    # Rolls cut from a customer's own data file: only their first and last tag are known.
    row = conn.execute("SELECT roll_number FROM job_rolls WHERE job_id=? AND ? IN (epc_start, epc_end)", (job["id"], epc)).fetchall()
    if len(row) == 1:
        return row[0]["roll_number"]
    hit = lookup()
    if hit["result"] == "found":
        return hit["roll"]["roll_number"]
    if hit["result"] == "job":
        name = hit["job_ticket"] or hit["job_number"]
        raise PackError("That shows the job but not the roll. Type the roll number instead." if hit["job_id"] == job["id"]
                        else f"That is from a different job: {hit['customer']}, ticket {name}. Don't pack it here.")
    if re.fullmatch(r"[0-9]{12,14}", epc):
        raise PackError("That is the label's barcode, which is the same on every roll. Scan the RFID tag, or type the roll number.")
    raise PackError(hit["message"] or "That tag wasn't recognized. Type the roll number instead.")


def put(conn, job_id, nums, box, how, who, now, move=False):
    """Put rolls in a box, or take them out (box None). All of them or none. Returns the rolls that changed."""
    have = {r["roll_number"]: r for r in conn.execute("SELECT roll_number, status, box FROM job_rolls WHERE job_id=?", (job_id,))}
    missing = [n for n in nums if n not in have]
    if missing:
        raise PackError(f"This job has no {rolls_word(missing)} {_list(missing)}.")
    if box is None:
        changed = [n for n in nums if have[n]["box"] is not None]
        _set(conn, job_id, changed, None, None, None, None)
        return changed
    todo = [n for n in nums if have[n]["status"] not in DONE]
    if todo:
        raise PackError(f"{rolls_word(todo).capitalize()} {_list(todo)} {'is' if len(todo) == 1 else 'are'} not done yet. "
                        f"Complete {'it' if len(todo) == 1 else 'them'} in Roll tracking first.")
    elsewhere = [n for n in nums if have[n]["box"] not in (None, box)]
    if elsewhere and not move:
        boxes = sorted({have[n]["box"] for n in elsewhere})
        raise PackError(f"{rolls_word(elsewhere).capitalize()} {_list(elsewhere)} {'is' if len(elsewhere) == 1 else 'are'} already in "
                        f"box {_list(boxes)}.", move=nums)
    changed = [n for n in nums if have[n]["box"] != box]
    _set(conn, job_id, changed, box, now, who, how)
    return changed


def _set(conn, job_id, nums, box, at, by, how):
    conn.executemany("UPDATE job_rolls SET box=?, packed_at=?, packed_by=?, packed_how=? WHERE job_id=? AND roll_number=?",
                     [(box, at, by, how, job_id, n) for n in nums])


def take_out_open(conn, job_id):
    """A roll that is no longer done comes out of its box. Returns those rolls."""
    nums = [r["roll_number"] for r in conn.execute(
        "SELECT roll_number FROM job_rolls WHERE job_id=? AND box IS NOT NULL AND status NOT IN ('complete','verified') ORDER BY roll_number", (job_id,))]
    _set(conn, job_id, nums, None, None, None, None)
    return nums


def box_words(conn, job_id, box, ranges):
    """'rolls 1-5 (5 of 12 packed)' for the activity log."""
    rows = conn.execute("SELECT roll_number, box FROM job_rolls WHERE job_id=? ORDER BY roll_number", (job_id,)).fetchall()
    mine = [r["roll_number"] for r in rows if r["box"] == box]
    return f"{rolls_word(mine)} {ranges(mine)} ({sum(r['box'] is not None for r in rows)} of {len(rows)} packed)"

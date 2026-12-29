"""overage.py — the overage New job suggests, from the damaged labels counted under Stop (roll_stops.py)

Looks at the newest completed jobs with the same material and label size. A damaged count may be left blank, and blank
is not zero: a job counts only when every one of its stops has a count. A job with no stops says nothing either way, so
it is left out too. With fewer than MIN_JOBS there is no suggestion.
"""
import math

from jobmanager.stock_parts import clean_size

MIN_JOBS = 5
NEWEST = 20             # older jobs say less about how the printers run now
COVERS = 0.8            # the suggestion is enough for 8 in 10 of the jobs, so one bad job doesn't set it
STEP = 0.5              # the Overage box moves in halves. Also the lowest suggestion: small losses often aren't counted


def size_key(value):
    return clean_size(value).lower()


def _needed(loss):
    """The overage that makes up for losing this share of the labels printed."""
    return 100 * loss / (1 - loss) if loss < 1 else 100


def suggest(conn, material, label_size):
    """{jobs, average, most, overage}, in percent, or None with too few jobs to go on. material: as listed in ribbon.py."""
    size = size_key(label_size)
    if not material or not size:
        return None
    losses = []
    for r in conn.execute("""SELECT j.label_size, SUM(s.damaged) AS damaged,
            (SELECT SUM(quantity) FROM job_rolls WHERE job_id = j.id) AS printed
            FROM jobs j JOIN roll_stops s ON s.job_id = j.id
            WHERE j.status = 'Complete' AND j.material = ?
            GROUP BY j.id HAVING COUNT(*) = COUNT(s.damaged) ORDER BY j.completed_at DESC, j.id DESC""", (material,)):
        if r["printed"] and size_key(r["label_size"]) == size:
            losses.append(min(1, r["damaged"] / r["printed"]))
            if len(losses) == NEWEST:
                break
    if len(losses) < MIN_JOBS:
        return None
    enough = _needed(sorted(losses)[math.ceil(len(losses) * COVERS) - 1])
    steps = math.ceil(round(enough / STEP, 6))          # rounded first, so 3.0000000001 stays 3
    return {"jobs": len(losses), "average": round(100 * sum(losses) / len(losses), 1), "most": round(100 * max(losses), 1),
            "overage": min(100, max(STEP, steps * STEP))}

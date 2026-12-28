"""
roll_start.py: the checks before a roll starts
==============================================
Starting a roll asks for the job's ribbon and for the first tag printed, which has to belong to that roll. Only what the
job knows is asked: no ribbon on the job means no ribbon check, no EPCs means no tag to scan. A check that can't be done
is skipped with a reason. What was checked is written in the job's history with the start, so there is no table for it.
"""
SKIP_REASONS = ["No scanner here", "Tag won't read", "Already checked"]
SKIP_MAX = 80


def steps(ribbon, has_tags):
    """The checks for one roll, in order. ribbon: the job's call-out (ribbon.py) or None. Empty when there is nothing to check.
    A new check is a new line here, plus its words in words()."""
    out = []
    if ribbon and ribbon.get("text"):
        out.append({"key": "ribbon", "title": "Ribbon", "detail": ribbon["text"], "value": ribbon["text"], "scan": False})
    if has_tags:
        out.append({"key": "tag", "title": "First tag", "scan": True, "value": None,
                    "detail": "Print the first label and scan it, or type the last 5 of its EPC."})
    return out


def skip_reason(checks):
    v = checks.get("skip")
    return " ".join(v.split())[:SKIP_MAX] if isinstance(v, str) else ""


def left(todo, checks):
    """The checks not answered yet. A ribbon tick only counts for the ribbon it was given for."""
    return [s for s in todo if (not str(checks.get(s["key"]) or "").strip() if s["scan"] else checks.get(s["key"]) != s["value"])]


def words(todo, missing, reason, tag):
    """What the job's history says: (what was skipped, for every list; what was checked, for the full history)."""
    gone = [s["key"] for s in missing]
    names = {"ribbon": "ribbon", "tag": "first tag"}
    skipped = f", {' and '.join(names[k] for k in gone)} not checked ({reason})" if gone else ""
    done = [f"ribbon {s['value']} loaded" if s["key"] == "ribbon" else f"first tag {tag}" for s in todo if s["key"] not in gone]
    return skipped, f" — {', '.join(done)}" if done else ""

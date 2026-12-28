"""
template_groups.py: whose template is it, and is there a newer file for the same label?
========================================================================================
Works from the names and dates in the template index; it never opens a template. Master Templates are named
"<Customer> - <UPC or description>.btw". Two files are versions of the same label only when the customer is the same and
the rest of the name is the same once words like "old", "copy" or "v2" and dates are left out. So "(blue)" and "(red)", or
two sizes with one UPC, stay separate labels.
"""
import re

OTHER = "Other"
_DATE = re.compile(r"(?<![\d-])(?:20\d\d-\d{1,2}-\d{1,2}|(?:0?[1-9]|1[0-2])-(?:0?[1-9]|[12]\d|3[01])-(?:20)?[12]\d)(?![\d-])")
_COPY_NUMBER = re.compile(r"\(\d{1,2}\)")                    # "Tag (2)": how Windows and this app name a second copy
_VERSION = re.compile(r"(?:v|ver|version|rev)\d+")
_VERSION_WORDS = {"v", "ver", "version", "rev"}
_NOISE = {"old", "new", "copy", "latest", "final", "layout"}


def customer(name, folder=""):
    """The part before the first " - ". A name without one goes under its top folder."""
    first, dash, _ = (name or "").partition(" - ")
    if dash and first.strip():
        return first.strip()
    return (folder or "").split("/")[0].strip() or OTHER


def key(text):
    """A customer name as it is compared: capitals and extra spaces don't matter."""
    return " ".join((text or "").split()).casefold()


def label(name, folder=""):
    """What two versions of one label have in common, or None when the name says nothing."""
    first, dash, rest = (name or "").partition(" - ")
    rest = rest if dash and first.strip() else name or ""
    rest = _COPY_NUMBER.sub(" ", _DATE.sub(" ", rest.lower()))
    words = [w for w in re.split(r"[^a-z0-9.]+", rest) if w.strip(".")]
    kept, skip = [], False
    for i, w in enumerate(words):
        if skip:                                            # the number after "rev"
            skip = False
            continue
        if w in _VERSION_WORDS and i + 1 < len(words) and words[i + 1].isdigit():
            skip = True
        elif w not in _NOISE and not _VERSION.fullmatch(w):
            kept.append(w.lstrip("0") if re.fullmatch(r"\d{12,14}", w) else w)   # a UPC with or without its leading zeros
    return (key(customer(name, folder)), " ".join(kept)) if kept else None


def by_label(rows):
    """{label: its templates, newest first}. Rows need name, folder and file_mtime; ones without a date are left out."""
    out = {}
    for r in rows:
        k = label(r["name"], r["folder"])
        if k and r.get("file_mtime"):
            out.setdefault(k, []).append(r)
    for group in out.values():
        group.sort(key=lambda r: (r["file_mtime"], r["id"]), reverse=True)
    return out


def newer(row, groups, exists=lambda path: True):
    """The newest template of the same label that was changed after this one, or None. `exists` skips files that are gone."""
    if not row.get("file_mtime"):
        return None
    for r in groups.get(label(row["name"], row["folder"]), []):
        if r["file_mtime"] <= row["file_mtime"]:
            return None
        if r["id"] != row["id"] and exists(r["file_path"]):
            return r
    return None


def customers(rows):
    """The customer list: name as most files spell it, how many templates, last change, how many are older versions,
    and the folder most of them are in."""
    groups, by = by_label(rows), {}
    for r in rows:
        who = customer(r["name"], r["folder"])
        c = by.setdefault(key(who), {"names": {}, "folders": {}, "count": 0, "older": 0, "latest": None})
        c["names"][who] = c["names"].get(who, 0) + 1
        c["folders"][r["folder"]] = c["folders"].get(r["folder"], 0) + 1
        c["count"] += 1
        c["older"] += newer(r, groups) is not None
        c["latest"] = max(c["latest"] or "", r.get("file_mtime") or "") or None
    most = lambda counts: max(counts.items(), key=lambda kv: (kv[1], kv[0]))[0]
    out = [{"name": most(c["names"]), "folder": most(c["folders"]), "count": c["count"], "older": c["older"],
            "latest": c["latest"]} for c in by.values()]
    return sorted(out, key=lambda c: (c["name"] == OTHER, c["name"].casefold()))

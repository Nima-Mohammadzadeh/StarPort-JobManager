"""
data_files.py — has a job's data file changed since it was made?
================================================================
Opening a data file in Excel and saving it can drop zeros or change EPCs. When the app writes a data file, or a roll
tracker is built from a customer's file, keep() notes its fingerprint (SHA-256) and puts a copy in the job's
"Original data" folder. Before a roll starts, check() compares the files that roll prints from.

Saving a file again without changing a cell changes its fingerprint but not its data, so check() then compares the
cells with the copy, and only a real difference stops the roll.

put_back() copies the original over the changed file. It never works out or takes a serial number: the file comes back
byte for byte, and only when the copy still has the fingerprint noted when it was made. The changed file is moved to
"Changed data", never deleted.

One row per file in data_files. seq is the addition the file belongs to (0 = the original order), pos its place in it,
and seq is empty for a file the roll tracker no longer uses. A file without a row (made before this existed, or added by
hand) is not checked. The table is made at every start, like custom_sheets, so it takes no database version number.
"""
import csv
import hashlib
import os
import re
import shutil
from datetime import datetime
from itertools import zip_longest

from openpyxl import load_workbook

from safe import PlainError, inside

ORIGINALS, CHANGED = "Original data", "Changed data"
SHOWN = 3                               # differences shown to the person
BUSY = "{} couldn't be replaced. Close it in Excel and BarTender, then try again."
_diffs = {}                             # (original, file on disk) -> what differs, so a second try doesn't read both again


class DataFileProblem(PlainError):
    """A refusal, worded for the person at the printer."""


def init_schema(conn):
    """Also used by the restore tool, so a backup made before this existed gets the table too."""
    conn.execute("""CREATE TABLE IF NOT EXISTS data_files (
        id INTEGER PRIMARY KEY AUTOINCREMENT, job_id INTEGER NOT NULL REFERENCES jobs(id) ON DELETE CASCADE,
        seq INTEGER, pos INTEGER NOT NULL, name TEXT NOT NULL, rows INTEGER NOT NULL, source TEXT NOT NULL,
        sha TEXT NOT NULL, seen_sha TEXT NOT NULL, copy TEXT, noted_at TEXT NOT NULL, UNIQUE(job_id, name))""")


# ---------------------------------------------------------------- reading
def fingerprint(path):
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for part in iter(lambda: fh.read(1 << 20), b""):
            h.update(part)
    return h.hexdigest()


def _cell(v):
    """A cell with its kind, so the text 012 and the number 12 are different. A formula stays a formula."""
    if v is None or v == "":
        return ("", "")
    if isinstance(v, float) and v.is_integer():
        v = int(v)
    return ("number" if isinstance(v, (int, float)) and not isinstance(v, bool) else "text", str(v))


def _cells(path, sheet=None):
    """(sheet name, rows), every row in order. Empty cells at the end of a row and empty rows at the end don't count."""
    wb = None
    try:
        if path.lower().endswith((".xlsx", ".xlsm")):
            wb = load_workbook(path, read_only=True)
            ws = wb[sheet] if sheet in wb.sheetnames else wb.worksheets[0]
            title, raw = ws.title, ws.iter_rows(values_only=True)
        else:
            with open(path, encoding="utf-8-sig", errors="replace", newline="") as fh:
                title, raw = None, list(csv.reader(fh))

        def rows():
            empty = 0
            for r in raw:
                r = [_cell(v) for v in r]
                while r and not r[-1][1]:
                    r.pop()
                if not r:
                    empty += 1
                    continue
                yield from ([] for _ in range(empty))
                empty = 0
                yield r
        yield title
        yield from rows()
    finally:
        if wb:
            wb.close()


def _difference(original, path):
    """What differs from the original: {rows, was, different, examples, sheet}, or None when every cell is the same."""
    old = _cells(original)
    title = next(old)
    new = _cells(path, title)
    now_title = next(new)
    header, examples, different, was, rows = [], [], 0, 0, 0
    try:
        for n, (a, b) in enumerate(zip_longest(old, new), start=1):
            if n == 1:
                header = [c[1] for c in a or []]
            else:
                was, rows = was + (a is not None), rows + (b is not None)
            if a == b:
                continue
            different += 1
            if len(examples) < SHOWN and a is not None and b is not None:
                i, x, y = next((i, x, y) for i, (x, y) in enumerate(zip_longest(a, b, fillvalue=("", ""))) if x != y)
                examples.append({"row": n, "column": header[i] if i < len(header) and header[i] else f"column {i + 1}",
                                 "was": x[1], "now": y[1], "kind": y[0] if x[1] == y[1] else ""})
    finally:
        old.close(); new.close()
    renamed = now_title if now_title != title else None
    return {"rows": rows, "was": was, "different": different, "examples": examples, "sheet": renamed} if different or renamed else None


# ---------------------------------------------------------------- noting
def _copy_name(name, sha):
    stem, ext = os.path.splitext(name)
    return f"{stem} ({sha[:8]}){ext}"


def _copy_path(folder, rec):
    """The original's copy, only when it is still exactly the file that was noted. Else None."""
    try:
        path = inside(folder, ORIGINALS, rec["copy"]) if rec["copy"] else None
        return path if path and fingerprint(path) == rec["sha"] else None
    except (OSError, ValueError):
        return None


def keep(folder, paths, rows, seq=0, source="app", known=()):
    """Note the files as they are now and copy each to "Original data". rows: how many labels each holds.
    known: rows of data_files already noted for the job; a file that hasn't changed since keeps its row's original.
    Returns (rows for save(), names that could not be noted). Never raises for a file that can't be read or copied."""
    out, failed = [], []
    known = {r["name"]: r for r in known}
    for pos, (path, n) in enumerate(zip(paths, rows)):
        name = os.path.basename(path)
        rec = {"seq": seq, "pos": pos, "name": name, "rows": n, "source": source, "copy": None}
        try:
            sha = fingerprint(path)
            had = known.get(name)
            if had and had["seen_sha"] == sha:
                out.append({**rec, **{k: had[k] for k in ("source", "sha", "seen_sha", "copy")}})
                continue
            rec.update(sha=sha, seen_sha=sha)
        except OSError:
            failed.append(name)
            continue
        try:
            os.makedirs(os.path.join(folder, ORIGINALS), exist_ok=True)
            shutil.copyfile(path, inside(folder, ORIGINALS, _copy_name(name, sha)))
            rec["copy"] = _copy_name(name, sha)
        except (OSError, ValueError):
            failed.append(name)                 # still noted: a change is noticed, but the file can't be put back
        out.append(rec)
    return out, failed


def forget_copies(folder, recs):
    """Undo keep() for data that was not saved."""
    for r in recs:
        if r["copy"]:
            try:
                os.remove(inside(folder, ORIGINALS, r["copy"]))
            except (OSError, ValueError):
                pass


def save(conn, job_id, recs, ts, replace=False):
    """replace: the roll tracker is now built from these files only. The caller commits."""
    if replace:
        conn.execute("UPDATE data_files SET seq=NULL WHERE job_id=?", (job_id,))
    for r in recs:
        conn.execute("""INSERT OR REPLACE INTO data_files (job_id, seq, pos, name, rows, source, sha, seen_sha, copy, noted_at)
                        VALUES (?,?,?,?,?,?,?,?,?,?)""",
                     (job_id, *(r[k] for k in ("seq", "pos", "name", "rows", "source", "sha", "seen_sha", "copy")), ts))


def noted(conn, job_id):
    return [dict(r) for r in conn.execute("SELECT * FROM data_files WHERE job_id=? ORDER BY seq, pos", (job_id,))]


# ---------------------------------------------------------------- checking
def for_rolls(recs, rolls, additions, nums):
    """The noted files the given rolls print from. Rolls take the rows in order, within the original order and within each
    addition. When the files and rolls of one don't add up, all its files count."""
    seq_of = {a["id"]: a["seq"] for a in additions}
    want = set()
    for seq in {r["seq"] for r in recs if r["seq"] is not None}:
        files = [r for r in recs if r["seq"] == seq]
        group = [r for r in rolls if seq_of.get(r["addition_id"], 0) == seq]
        mine = [r for r in group if r["roll_number"] in nums]
        if not mine:
            continue
        if sum(f["rows"] for f in files) != sum(r["quantity"] for r in group):
            want.update(f["id"] for f in files)
            continue
        spans, at = {}, 0
        for r in sorted(group, key=lambda r: r["roll_number"]):
            spans[r["roll_number"]] = (at, at + r["quantity"])
            at += r["quantity"]
        at = 0
        for f in files:
            if any(spans[r["roll_number"]][0] < at + f["rows"] and at < spans[r["roll_number"]][1] for r in mine):
                want.add(f["id"])
            at += f["rows"]
    return [r for r in recs if r["id"] in want]


def _label(name):
    add, db = re.search(r"_ADD(\d+)", name, re.I), re.search(r"_DB(\d+)", name, re.I)
    return " ".join(x for x in (f"Added data #{add[1]}" if add else "", f"DB{db[1]}" if db else "") if x) or "The data file"


def _when(path, now):
    t = datetime.fromtimestamp(os.path.getmtime(path))
    return f"{'today' if t.date() == now.date() else f'on {t:%Y-%m-%d}'} at {t:%H:%M}"


def _words(d):
    if d is None:
        return "It is not the same file any more, and there is no copy to compare it with."
    said = [f"The sheet in it is now called {d['sheet']}."] if d["sheet"] else []
    if d["rows"] != d["was"]:
        said.append(f"It has {d['rows']:,} rows and should have {d['was']:,}.")
    if d["different"]:
        said.append(f"{d['different']:,} of {max(d['rows'], d['was']):,} rows {'is' if d['different'] == 1 else 'are'} different.")
    return " ".join(said)


def check(conn, job, recs, now):
    """The first file that isn't as it was made, as {name, label, state, text, examples, source, can_put_back, sha}, else None.
    Raises OSError when a file is there but can't be read, or the job folder can't be reached.
    Writes the new fingerprint of a file saved again with the same data; the caller commits."""
    folder = job["folder_path"] or ""
    if recs and not os.path.isdir(folder):
        raise FileNotFoundError(folder)
    for rec in recs:
        path = inside(folder, "Data", rec["name"])
        out = {"name": rec["name"], "label": _label(rec["name"]), "source": rec["source"], "examples": [], "sha": None}
        by = "Job Manager made it" if rec["source"] == "app" else "the roll tracker was made from it"
        if not os.path.isfile(path):
            return {**out, "state": "missing", "can_put_back": bool(_copy_path(folder, rec)),
                    "text": "It is not in the job's Data folder any more."}
        sha = fingerprint(path)
        if sha in (rec["seen_sha"], rec["sha"]):
            continue
        original, d = _copy_path(folder, rec), None
        if original:
            if (rec["sha"], sha) not in _diffs:
                if len(_diffs) > 200:
                    _diffs.clear()
                try:
                    _diffs[rec["sha"], sha] = _difference(original, path)
                except OSError:
                    raise
                except Exception:               # not a workbook any more, or damaged
                    _diffs[rec["sha"], sha] = {"rows": 0, "was": rec["rows"], "different": 0, "examples": [], "sheet": None, "broken": True}
            d = _diffs[rec["sha"], sha]
            if d is None:
                conn.execute("UPDATE data_files SET seen_sha=? WHERE id=?", (sha, rec["id"]))
                continue
        words = "It can't be opened any more." if d and d.get("broken") else _words(d)
        return {**out, "state": "changed", "can_put_back": bool(original), "sha": sha, "examples": d["examples"] if d else [],
                "text": f"Saved again {_when(path, now)}, after {by}. {words}"}
    return None


# ---------------------------------------------------------------- fixing
def put_back(conn, job, rec, now):
    """Copy the original over the file. The changed one goes to "Changed data". Returns its name there, or None when there was none."""
    folder, name = job["folder_path"], rec["name"]
    original = _copy_path(folder, rec)
    if not original:
        raise DataFileProblem(f"The saved copy of {name} is missing or damaged, so it can't be put back.")
    path = inside(folder, "Data", name)
    tmp, aside = inside(folder, "Data", f"~{name}.tmp"), None
    try:
        os.makedirs(os.path.dirname(path), exist_ok=True)
        shutil.copyfile(original, tmp)
        if fingerprint(tmp) != rec["sha"]:
            raise OSError("copy differs")
        if os.path.exists(path):
            os.makedirs(os.path.join(folder, CHANGED), exist_ok=True)
            stem, ext = os.path.splitext(name)
            aside = inside(folder, CHANGED, f"{stem} (changed {now:%Y-%m-%d %H%M%S}){ext}")
            os.rename(path, aside)
        try:
            os.replace(tmp, path)
        except OSError:
            if aside:
                os.rename(aside, path)
            raise
    except OSError:
        try:
            os.remove(tmp)
        except OSError:
            pass
        raise DataFileProblem(BUSY.format(name))
    conn.execute("UPDATE data_files SET seen_sha=sha WHERE id=?", (rec["id"],))
    return os.path.basename(aside) if aside else None


def use_as_is(conn, job, rec, sha, ts):
    """From now on the file as it is counts as the right one. sha: the version the person was shown.
    Not for a file the app made and can put back: its serials are the job's."""
    folder = job["folder_path"]
    if rec["source"] == "app" and _copy_path(folder, rec):
        raise DataFileProblem(f"Job Manager made {rec['name']}, so it can only be made again.")
    path = inside(folder, "Data", rec["name"])
    if not os.path.isfile(path):
        conn.execute("UPDATE data_files SET seq=NULL WHERE id=?", (rec["id"],))      # gone, and no copy: nothing left to check
        return
    recs, _ = keep(folder, [path], [rec["rows"]], rec["seq"], "file")
    if not recs or recs[0]["sha"] != sha:
        raise DataFileProblem(f"{rec['name']} was saved again just now. Press Start to check it again.")
    save(conn, job["id"], [{**recs[0], "pos": rec["pos"]}], ts)

"""Database guide: which encoding database (data file) each roll prints from, and when the encoder has to load the next one.

A job's labels are written into data files of at most Qty/DB records each (generate_db_files and friends):
<UPC>_DB1.xlsx, <UPC>_DB2.xlsx ... and, for data added later, <UPC>_ADD1_DB1.xlsx and so on. Rolls take records in
order, so a roll either sits inside one file or crosses from one file into the next part way through.

This module works that plan out from the rolls (no file is read unless a check is asked for), records what encoders
confirm they loaded (table db_events), and words the status, the next change and the next action for the roll tracker
and the floor page. It never changes serials, rolls or data files.

Event kinds in db_events:
  loaded   an encoder confirmed a file is loaded on a printer before starting (or moving) a roll
  switch   an encoder confirmed the switch to the next file inside a roll that crosses two files
  issue    a problem report on a roll (partial roll, damaged labels, reprint, quantity change, database mismatch)
  check    the result of "Check files" (rows and serials in each data file compared with the plan)
"""
import os
import re

DATA_EXT = (".xlsx", ".csv")
ISSUES = {
    "partial":  "Partial roll",
    "damaged":  "Damaged labels",
    "reprint":  "Reprint",
    "quantity": "Quantity change",
    "mismatch": "Database does not match",
    "other":    "Other problem",
}
SOON_ROLLS = 1      # amber when the next change is within this many rolls of the next roll to print


def ensure_schema(conn):
    """Made on first use, so it needs no migration number (open pull requests add their own)."""
    conn.execute("""CREATE TABLE IF NOT EXISTS db_events (
        id INTEGER PRIMARY KEY AUTOINCREMENT, ts TEXT NOT NULL, job_id INTEGER NOT NULL,
        roll_number INTEGER, printer TEXT, file_key TEXT, file_name TEXT,
        kind TEXT NOT NULL, issue TEXT, count INTEGER, actor TEXT, note TEXT)""")
    conn.execute("CREATE INDEX IF NOT EXISTS ix_db_events_job ON db_events(job_id)")


def events(conn, job_id, limit=200):
    ensure_schema(conn)
    return [dict(r) for r in conn.execute(
        "SELECT * FROM db_events WHERE job_id=? ORDER BY id DESC LIMIT ?", (job_id, limit))]


def record(conn, job_id, kind, ts, actor, roll_number=None, printer=None, file_key=None, file_name=None,
           issue=None, count=None, note=None):
    ensure_schema(conn)
    conn.execute("""INSERT INTO db_events (ts, job_id, roll_number, printer, file_key, file_name, kind, issue, count, actor, note)
                    VALUES (?,?,?,?,?,?,?,?,?,?,?)""",
                 (ts, job_id, roll_number, printer, file_key, file_name, kind, issue, count, actor, note))


# ── The plan ──────────────────────────────────────────────────────────────────
def _done(r):
    return r["status"] in ("complete", "verified")


def _match_file(names, add_seq, db_no, multi):
    """The data file in the Data folder for one database, by the tokens the generators put in its name."""
    add_re = re.compile(r"_ADD(\d+)(?!\d)", re.I)
    db_re = re.compile(rf"_DB{db_no}(?!\d)", re.I)
    hits = []
    for n in names:
        a = add_re.search(n)
        if (int(a.group(1)) if a else 0) != add_seq:
            continue
        has_db = re.search(r"_DB\d+", n, re.I)
        if multi and not db_re.search(n):
            continue
        if not multi and has_db:
            continue
        hits.append(n)
    hits.sort(key=lambda n: (not n.lower().endswith(".xlsx"), n.lower()))
    return hits[0] if hits else None


def data_files(folder):
    """Names of the data files in <job folder>/Data, or None when the folder can't be read."""
    if not folder:
        return None
    d = os.path.join(folder, "Data")
    try:
        return sorted(e.name for e in os.scandir(d)
                      if e.is_file() and e.name.lower().endswith(DATA_EXT) and not e.name.startswith(("~$", ".")))
    except OSError:
        return None


def build_plan(job, rolls, additions, names):
    """Files and, for every roll, the record ranges it prints from each file.

    Mirrors recMap in static/js/app.js: the original rolls and each addition have their own files, and inside a
    group the records are split every qty_db (when qty_db is smaller than the group's total)."""
    seq_of = {a["id"]: a["seq"] for a in additions or []}
    groups = {}
    for r in sorted(rolls, key=lambda r: r["roll_number"]):
        groups.setdefault(r.get("addition_id") or 0, []).append(r)
    files, per_roll = [], {}
    qdb_job = int(job.get("qty_db") or 0)
    for gid, rs in groups.items():
        total = sum(int(r["quantity"]) for r in rs)
        qdb = qdb_job if 0 < qdb_job < total else 0
        seq = seq_of.get(gid, 0) if gid else 0
        n_files = -(-total // qdb) if qdb else 1
        tag = f"ADD{seq}" if gid else ""
        for i in range(1, n_files + 1):
            key = f"{tag or 'O'}:{i}"
            label = (f"{tag} DB {i}" if tag else f"DB {i}") if qdb else (tag or "Database")
            name = _match_file(names, seq, i, bool(qdb)) if names is not None else None
            recs = min(qdb, total - (i - 1) * qdb) if qdb else total
            files.append({"key": key, "label": label, "short": (f"{tag} DB{i}" if tag else f"DB{i}") if qdb else (tag or "DB"),
                          "index": len(files) + 1, "name": name, "missing": names is not None and name is None,
                          "records": recs, "produced": 0, "printing": 0, "first_roll": None, "last_roll": None,
                          "serial_start": None, "serial_end": None})
        by_key = {f["key"]: f for f in files}
        cum = 0
        for r in rs:
            segs, a, end = [], cum + 1, cum + int(r["quantity"])
            while a <= end:
                fi = (a - 1) // qdb + 1 if qdb else 1
                b = min(end, fi * qdb) if qdb else end
                f = by_key[f"{tag or 'O'}:{fi}"]
                seg = {"key": f["key"], "from": (a - 1) % qdb + 1 if qdb else a, "to": (b - 1) % qdb + 1 if qdb else b,
                       "count": b - a + 1, "at": a - cum}
                if r.get("serial_start"):
                    seg["serial_from"] = int(r["serial_start"]) + (a - cum - 1)
                    seg["serial_to"] = int(r["serial_start"]) + (b - cum - 1)
                    f["serial_start"] = f["serial_start"] if f["serial_start"] is not None else seg["serial_from"]
                    f["serial_end"] = seg["serial_to"]
                f["first_roll"] = f["first_roll"] or r["roll_number"]
                f["last_roll"] = r["roll_number"]
                if _done(r):
                    f["produced"] += seg["count"]
                elif r["status"] in ("running", "paused"):
                    f["printing"] += seg["count"]
                segs.append(seg)
                a = b + 1
            per_roll[r["roll_number"]] = segs
            cum = end
    return files, per_roll


# ── What the encoder has confirmed ────────────────────────────────────────────
def printer_files(evts):
    """The file each printer last had loaded for this job, from the newest loaded / switch event."""
    out = {}
    for e in sorted(evts, key=lambda e: e["id"]):
        if e["kind"] in ("loaded", "switch") and e.get("printer") and e.get("file_key"):
            out[e["printer"].lower()] = e["file_key"]
    return out


def confirmed(evts, roll_number, key):
    return any(e["kind"] in ("loaded", "switch") and e.get("roll_number") == roll_number and e.get("file_key") == key
               for e in evts)


def roll_file_now(segs, evts, roll_number):
    """The file a roll is printing from now: its last file the encoder has confirmed, else its first."""
    now = segs[0]["key"] if segs else None
    for s in segs[1:]:
        if confirmed(evts, roll_number, s["key"]):
            now = s["key"]
    return now


def start_need(guide, roll_number, printer):
    """The file to confirm before this roll goes on this printer, or None.

    Asked only when the job has more than one file: a one-file job has nothing to mix up. The printer's own history
    decides, so the first roll of a job on a printer always asks, and the next roll in the same file does not."""
    if not guide or not guide["multi"]:
        return None
    segs = guide["rolls"].get(roll_number) or []
    if not segs:
        return None
    key = guide["roll_now"].get(roll_number) or segs[0]["key"]
    if guide["printer_files"].get((printer or "").lower()) == key:
        return None
    return dict(guide["file_by_key"][key], roll_number=roll_number, printer=printer, seg=_seg_of(segs, key))


def complete_need(guide, roll_number):
    """Files inside this roll whose switch nobody has confirmed (a roll crossing into the next file)."""
    if not guide:
        return []
    segs = guide["rolls"].get(roll_number) or []
    return [dict(guide["file_by_key"][s["key"]], roll_number=roll_number, seg=s)
            for s in segs[1:] if not confirmed(guide["events"], roll_number, s["key"])]


def _seg_of(segs, key):
    return next((s for s in segs if s["key"] == key), segs[0] if segs else None)


# ── Status and words ──────────────────────────────────────────────────────────
def fmt(n):
    return f"{int(n):,}"


def file_words(f):
    return f"{f['label']}" + (f" ({f['name']})" if f.get("name") else "")


def build(job, rolls, additions, names, evts):
    """Everything the roll tracker and floor page show about databases for one job, or None when the job has no data
    files to load (a special job with no UPC and no data sheet)."""
    if not rolls or not (job.get("upc") or job.get("data_sheet")):
        return None
    files, per_roll = build_plan(job, rolls, additions, names)
    by_key = {f["key"]: f for f in files}
    multi = len(files) > 1
    ordered = sorted(rolls, key=lambda r: r["roll_number"])
    roll_now = {n: roll_file_now(s, evts, n) for n, s in per_roll.items()}

    # Change points, in print order: a roll that starts in a new file, or a file boundary inside a roll.
    changes, prev = [], None
    for r in ordered:
        segs = per_roll[r["roll_number"]]
        for i, s in enumerate(segs):
            if (i == 0 and prev is not None and s["key"] != prev) or i > 0:
                inside = i > 0
                done = _done(r) or confirmed(evts, r["roll_number"], s["key"]) or (
                    not inside and r["status"] in ("running", "paused"))
                changes.append({"roll_number": r["roll_number"], "at": s["at"], "inside": inside, "from_key": prev,
                                "to_key": s["key"], "done": done, "from_record": s["from"]})
            prev = s["key"]

    open_rolls = [r for r in ordered if not _done(r)]
    running = [r for r in ordered if r["status"] in ("running", "paused")]
    pending = [r for r in ordered if r["status"] == "pending"]
    if running:
        current_key = roll_now[running[0]["roll_number"]]
    elif pending:
        current_key = per_roll[pending[0]["roll_number"]][0]["key"]
    else:
        current_key = files[-1]["key"]
    nxt = next((c for c in changes if not c["done"]), None)

    produced = sum(int(r["quantity"]) for r in ordered if _done(r))
    total = sum(int(r["quantity"]) for r in ordered)
    cur = by_key[current_key]
    for f in files:
        f["left"] = f["records"] - f["produced"]
        f["state"] = ("done" if f["produced"] >= f["records"] else
                      "active" if f["printing"] or f["key"] == current_key else
                      "waiting")
    warnings, problems = [], []

    # Problems: things that should stop printing until someone looks.
    if names is None and (job.get("folder_path")):
        warnings.append("The job's Data folder can't be reached right now, so the file names can't be shown.")
    for f in files:
        if f["missing"]:
            problems.append(f"{f['label']} is not in the Data folder. Don't print from another file: tell your lead.")
    last_check = next((e for e in evts if e["kind"] == "check"), None)
    if last_check and last_check.get("issue") == "bad":
        problems.append("The last file check found a data file that doesn't match the plan: " + (last_check.get("note") or "")[:300])
    # A reported mismatch stands until a file check passes after it.
    bad = next((e for e in evts if e["kind"] == "issue" and e.get("issue") == "mismatch"
                and not (last_check and last_check.get("issue") == "ok" and last_check["id"] > e["id"])), None)
    if bad:
        problems.append((f"Roll {bad['roll_number']}: " if bad.get("roll_number") else "") + "the database was reported as not matching"
                        + (f" ({(bad.get('note') or '')[:200]})" if bad.get("note") else "")
                        + ". Stop and tell your lead. Check files clears this once every file matches the plan.")
    # Running rolls on a file that was never confirmed (started before this existed, or by a catch-up tool).
    unconfirmed = []
    pf = printer_files(evts)
    if multi:
        for r in running:
            mine = any(e["kind"] in ("loaded", "switch") and e.get("roll_number") == r["roll_number"] for e in evts)
            # a roll that went on a printer already holding its file was confirmed by that printer's earlier load
            on_printer = pf.get((r.get("printer") or "").lower()) in [x["key"] for x in per_roll[r["roll_number"]]]
            if r.get("printer") and not mine and not on_printer:
                unconfirmed.append(r["roll_number"])
    # Skipped records: a roll started while an earlier roll in the same file hasn't.
    started_nos = [r["roll_number"] for r in ordered if r["status"] != "pending"]
    skipped = []
    if started_nos:
        hi = max(started_nos)
        for r in pending:
            if r["roll_number"] < hi:
                later = [n for n in started_nos if n > r["roll_number"]
                         and per_roll[n][0]["key"] == per_roll[r["roll_number"]][-1]["key"]]
                if later:
                    skipped.append(r["roll_number"])
    if skipped:
        warnings.append(f"Roll{'s' if len(skipped) > 1 else ''} {_ranges(skipped)} "
                        f"{'have' if len(skipped) > 1 else 'has'} not started, but a later roll in the same database has. "
                        "Check that no records were skipped.")
    issues_open = [e for e in evts if e["kind"] == "issue"]

    # Mid-roll switches waiting on a running roll.
    switches = []
    for r in running:
        for s in per_roll[r["roll_number"]][1:]:
            if not confirmed(evts, r["roll_number"], s["key"]):
                switches.append({"roll_number": r["roll_number"], "at": s["at"], "key": s["key"],
                                 "printer": r.get("printer"), "from_record": s["from"], "to_record": s["to"]})

    # Labels before the next change, counted from the rolls not done yet.
    until = None
    if nxt:
        until = 0
        for r in open_rolls:
            if r["roll_number"] == nxt["roll_number"]:
                until += nxt["at"] - 1
                break
            until += int(r["quantity"])
        nxt["labels_until"] = until
        nxt["to"] = by_key[nxt["to_key"]]
        nxt["rolls_until"] = sum(1 for r in open_rolls if r["roll_number"] < nxt["roll_number"])

    if problems:
        status = "error"
    elif switches or unconfirmed:
        status = "action"
    elif nxt and (nxt["rolls_until"] <= SOON_ROLLS or (open_rolls and nxt["roll_number"] == open_rolls[0]["roll_number"])):
        status = "soon"
    else:
        status = "ok"

    # Headline and the one next action.
    if not open_rolls:
        headline, action = "Every roll is done.", problems[0] if problems else "Nothing to load."
    else:
        headline = f"Print from {file_words(cur)}: {fmt(cur['left'])} of {fmt(cur['records'])} records left."
        if problems:
            action = problems[0]
        elif switches:
            s = switches[0]
            f = by_key[s["key"]]
            action = (f"Roll {s['roll_number']}{' on ' + s['printer'] if s.get('printer') else ''}: at label {fmt(s['at'])}, "
                      f"load {file_words(f)} and print records {fmt(s['from_record'])}\u2013{fmt(s['to_record'])}. "
                      "Confirm the switch before completing the roll.")
        elif unconfirmed:
            action = (f"Roll {_ranges(unconfirmed)} started without a database confirmation. "
                      "Check the printer has the right file loaded, then confirm it on the roll.")
        elif nxt:
            f = nxt["to"]
            where = (f"part way through roll {nxt['roll_number']} (at label {fmt(nxt['at'])})" if nxt["inside"]
                     else f"when roll {nxt['roll_number']} starts")
            action = (f"Keep printing from {cur['label']}. Load {file_words(f)} {where}." if status != "soon" else
                      f"Get {file_words(f)} ready: it is needed {where}, in {fmt(until)} labels.")
        else:
            action = f"Keep printing from {cur['label']}. No more database changes on this job."
    clear = status in ("ok", "soon")
    return {
        "multi": multi, "status": status, "clear": clear, "headline": headline, "action": action,
        "current": cur, "next": nxt, "files": files, "rolls": per_roll, "roll_now": roll_now,
        "file_by_key": by_key, "changes": changes, "switches": switches, "unconfirmed": unconfirmed,
        "problems": problems, "warnings": warnings, "issues": len(issues_open),
        "produced": produced, "total": total, "printer_files": pf, "events": evts[:50],
    }


def public(guide):
    """The guide as JSON for the pages (roll keys become strings; the lookup tables stay server side)."""
    if not guide:
        return None
    g = {k: v for k, v in guide.items() if k not in ("file_by_key",)}
    g["rolls"] = {str(k): v for k, v in guide["rolls"].items()}
    g["roll_now"] = {str(k): v for k, v in guide["roll_now"].items()}
    return g


def _ranges(nums):
    out, start, prev = [], None, None
    for n in sorted(nums) + [None]:
        if start is None:
            start = prev = n
        elif n is not None and n == prev + 1:
            prev = n
        else:
            out.append(f"{start}\u2013{prev}" if prev != start else str(start))
            start = prev = n
    return ", ".join(out)


# ── Checking the files against the plan ───────────────────────────────────────
def check_files(folder, guide, serials=True):
    """Read each data file and compare its record count (and, when it has serials, the first and last serial) with
    the plan. Read only. Returns (ok, lines)."""
    lines, ok = [], True
    d = os.path.join(folder or "", "Data")
    for f in guide["files"]:
        if not f["name"]:
            ok = False
            lines.append(f"{f['label']}: not found")
            continue
        try:
            rows = _read_rows(os.path.join(d, f["name"]))
        except Exception as e:     # an unreadable file is a mismatch, never a crash
            ok = False
            lines.append(f"{f['label']}: could not be read ({e.__class__.__name__})")
            continue
        n = len(rows)
        bad = []
        if n != f["records"]:
            bad.append(f"{fmt(n)} records, plan says {fmt(f['records'])}")
        if serials and f["serial_start"] is not None and rows:
            first, last = _serial(rows[0]), _serial(rows[-1])
            if first is not None and (first != f["serial_start"] or last != f["serial_end"]):
                bad.append(f"serials {fmt(first)}\u2013{fmt(last or 0)}, plan says "
                           f"{fmt(f['serial_start'])}\u2013{fmt(f['serial_end'])}")
        if bad:
            ok = False
            lines.append(f"{f['label']}: " + "; ".join(bad))
        else:
            lines.append(f"{f['label']}: {fmt(n)} records match")
    return ok, lines


def _serial(row):
    v = row[0] if row else None
    try:
        return int(str(v).strip())
    except (TypeError, ValueError):
        return None


def _read_rows(path):
    """Data rows (header skipped, blank rows dropped)."""
    if path.lower().endswith(".csv"):
        import csv
        with open(path, newline="", encoding="utf-8-sig") as fh:
            rows = [r for r in csv.reader(fh) if any(str(c).strip() for c in r)]
        return rows[1:]
    from openpyxl import load_workbook
    wb = load_workbook(path, read_only=True, data_only=True)
    try:
        ws = wb.worksheets[0]
        rows = [r for r in ws.iter_rows(values_only=True) if any(c not in (None, "") for c in r)]
    finally:
        wb.close()
    return rows[1:]

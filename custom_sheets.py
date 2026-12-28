"""
custom_sheets.py — customer data sheets set up in the app, without code
=======================================================================
GO2, CDO, Venture Research and Excelta have their data sheets written in generators.py.
Every other customer that needs its own sheet is set up here instead, from Tools >
Customer data sheets: the columns, what goes in each, and where the running series starts.

A sheet is a list of columns, written left to right for every label:

    text     the same text on every row             {"type": "text", "value": "2853"}
    serial   the running number, padded or as hex   {"type": "serial", "digits": 8, "base": "dec"}
    combine  other columns (to its left) joined     {"type": "combine", "template": "{Prefix}{Serial}"}
             {Name:first 4} / {Name:last 4} take part of a column, like Excel's LEFT / RIGHT.

One column is the EPC: the value shown on the roll tracker (first and last per roll) and
used for tag checks. The serial counts up in one series per sheet, kept by sheet_serials.py
exactly like the built-in sheets, so a number is never handed out twice. Two sheets can't
make the same EPC either: _check_overlap refuses a sheet that would run into another one.

Sheets are saved in the app database (table custom_sheets) and registered into the same
tables the built-in sheets use (generators.DATA_SHEETS / SEQ_FORMATS, sheet_serials.SEQ_SHEETS),
so New job, Add data, roll plans and file checks treat them the same way.
A sheet that jobs have used is never deleted, only retired: it is hidden from New job and takes
no more numbers. How its EPC is built can't change any more either.
"""
import json
import re
import secrets
import sqlite3
import threading
from datetime import datetime

import db as DB
from jobmanager.output import generators as G
import sheet_serials as SHEETS_SEQ

KEY_PREFIX = "custom_"
MAX_COLUMNS = 20
MAX_DIGITS = 30
MAX_SERIAL = 2 ** 53 - 1               # the largest whole number the browser and the database both hold exactly
_BRACES = re.compile(r"\{([^{}]*)\}")          # {...}: linear, no nested repeats
_KEY = re.compile(r"custom_[0-9a-f]{1,16}")
_lock = threading.Lock()                # one change to the sheets at a time


class _Part:
    """One {Name} / {Name:first N} / {Name:last N} in a combine template, parsed without backtracking."""

    def __init__(self, m):
        name, _, opt = m.group(1).partition(":")
        self.name, self.side, self.n = name.strip(), None, None
        words = opt.split()
        if opt and not (len(words) == 2 and words[0].lower() in ("first", "last") and words[1].isdigit()):
            raise SheetError(f"{{{m.group(1)}}}: after the colon write first N or last N, e.g. {{Serial:last 4}}.")
        if words:
            self.side, self.n = words[0].lower(), int(words[1])


def _parts(tpl):
    return [(m, _Part(m)) for m in _BRACES.finditer(tpl)]


class SheetError(ValueError):
    """A refusal, worded for the person setting up the sheet."""


def init_schema(conn):
    conn.execute("""CREATE TABLE IF NOT EXISTS custom_sheets (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        sheet_key TEXT UNIQUE, customer TEXT NOT NULL, definition TEXT NOT NULL,
        retired INTEGER NOT NULL DEFAULT 0,
        created_by TEXT, created_at TEXT NOT NULL, updated_by TEXT, updated_at TEXT NOT NULL)""")


def _now():
    return datetime.now().strftime("%Y-%m-%d %H:%M:%S")


# ── checking a definition ────────────────────────────────────────────────────
def _int(v, what, lo, hi):
    try:
        n = int(str(v if v is not None else "").replace(",", "").strip() or 0)
    except ValueError:
        raise SheetError(f"{what} must be a whole number.")
    if not lo <= n <= hi:
        raise SheetError(f"{what} must be between {lo:,} and {hi:,}.")
    return n


def clean(defn) -> dict:
    """Check a sheet definition and return it tidied. Raises SheetError with a plain message."""
    if not isinstance(defn, dict):
        raise SheetError("Send the sheet as JSON.")
    customer = str(defn.get("customer") or "").strip()
    if not customer:
        raise SheetError("Customer is required.")
    if len(customer) > 80:
        raise SheetError("Customer name is too long.")
    cols_in = defn.get("columns")
    if not isinstance(cols_in, list) or not cols_in:
        raise SheetError("Add at least one column.")
    if len(cols_in) > MAX_COLUMNS:
        raise SheetError(f"A sheet can have at most {MAX_COLUMNS} columns.")
    cols, seen = [], {}
    for i, c in enumerate(cols_in, start=1):
        if not isinstance(c, dict):
            raise SheetError(f"Column {i} is not set up.")
        header = str(c.get("header") or "").strip()
        if not header:
            raise SheetError(f"Column {i} needs a name (its header in the file).")
        if len(header) > 100:
            raise SheetError(f"Column {i}: the name is too long.")
        if any(ch in header for ch in "{}:"):
            raise SheetError(f"Column name \"{header}\" can't contain {{, }} or :.")
        if header.lower() in seen:
            raise SheetError(f"Two columns are named \"{header}\".")
        kind = str(c.get("type") or "").strip().lower()
        out = {"header": header, "type": kind}
        if kind == "text":
            out["value"] = str(c.get("value") if c.get("value") is not None else "")
            if not out["value"].strip():
                raise SheetError(f"Column \"{header}\": type the text that goes on every row.")
            if len(out["value"]) > 200:
                raise SheetError(f"Column \"{header}\": text is too long.")
        elif kind == "serial":
            out["digits"] = _int(c.get("digits"), f"Column \"{header}\": digits", 0, MAX_DIGITS)
            out["base"] = "hex" if str(c.get("base") or "dec").lower() == "hex" else "dec"
        elif kind == "combine":
            tpl = str(c.get("template") or "")
            if not tpl.strip():
                raise SheetError(f"Column \"{header}\": say what to join, e.g. {{Prefix}}{{Serial}}.")
            for _, pt in _parts(tpl):
                if pt.name.lower() not in seen:
                    raise SheetError(f"Column \"{header}\" uses {{{pt.name}}}, but there is no column "
                                     "with that name to its left.")
            rest = _BRACES.sub("", tpl)
            if "{" in rest or "}" in rest:
                raise SheetError(f"Column \"{header}\": a {{ or }} doesn't match. Use {{Name}}, {{Name:first 4}} or {{Name:last 4}}.")
            out["template"] = tpl
        else:
            raise SheetError(f"Column \"{header}\": choose text, serial or combine.")
        seen[header.lower()] = out
        cols.append(out)
    if not any(c["type"] == "serial" for c in cols):
        raise SheetError("Add a serial column: it is the number that counts up on every label.")
    epc = str(defn.get("epc_column") or "").strip()
    if epc.lower() not in seen:
        raise SheetError("Choose which column is the EPC (it goes on the roll tracker).")
    epc = seen[epc.lower()]["header"]
    if defn.get("first_serial") in (None, ""):
        raise SheetError("First serial is required: the last number this customer ever used, plus 1.")
    out = {"customer": customer, "columns": cols, "epc_column": epc,
           "description": str(defn.get("description") or "").strip()[:200],
           "first_serial": _int(defn.get("first_serial"), "First serial", 1, 16 ** MAX_DIGITS)}
    if out["first_serial"] > max_serial(out):
        raise SheetError(f"First serial {out['first_serial']:,} doesn't fit: the serial column holds at most {max_serial(out):,}.")
    f = epc_fn(out)
    if f(out["first_serial"]) == f(out["first_serial"] + 1):
        raise SheetError(f"The EPC column ({epc}) would be the same on every label. Put the serial in it.")
    _check_epc_rules(out)
    _check_cells(out)
    return out


EPC_LEN = 24


def _sample_serials(defn):
    first, top = defn["first_serial"], max_serial(defn)
    ns = {first, top, top - 1, (first + top) // 2}
    for base in (10, 16):                        # every place where a digit rolls over
        p = 1
        while p <= top:
            for n in (p - 1, p, p * 2 - 1):
                if first <= n <= top:
                    ns.add(n)
            p *= base
    for k in range(1, 200):
        if first + k <= top:
            ns.add(first + k)
    return sorted(n for n in ns if first <= n <= top)


def _check_epc_rules(defn):
    """What the floor's scan lookup needs from every EPC (same rules as the built-in sheets):
    24 upper-case hex characters, not starting with 30 (that is a UPC/SGTIN tag), text order
    equal to serial order, because each roll is matched as epc_start <= tag <= epc_end, and the
    serial at the end, because a printed sample is checked by the last characters of its EPC."""
    f = epc_fn(defn)
    ns = _sample_serials(defn)
    epcs = [f(n) for n in ns]
    for n, e in zip(ns, epcs):
        if len(e) != EPC_LEN:
            raise SheetError(f"The EPC must be {EPC_LEN} characters on every label; at serial {n:,} it is {len(e)} ({e}). "
                             "Pad the serial to a fixed number of digits.")
        if not re.fullmatch(r"[0-9A-F]+", e):
            raise SheetError(f"The EPC must be hex (0-9, A-F, upper case); at serial {n:,} it is {e}.")
    if epcs[0].startswith("30"):
        raise SheetError("The EPC can't start with 30: that is how UPC (SGTIN) tags start, so scans would be read as a UPC tag.")
    if epcs != sorted(epcs) or len(set(epcs)) != len(epcs):
        raise SheetError("The EPC doesn't count up with the serial (it can repeat or go backwards). "
                         "Put the full, padded serial in it, not just part of it.")
    if not epc_tail(defn):
        raise SheetError("The EPC must end with the serial, so a printed sample can be checked by its last characters.")


def epc_tail(defn):
    """(base, digits): the end of every EPC is the serial's last `digits` digits in that base. None if it isn't."""
    f, ns = epc_fn(defn), _sample_serials(defn)
    for c in defn["columns"]:
        if c["type"] == "serial" and c["digits"]:
            k = min(c["digits"], 5)
            if all(f(n)[-k:] == _serial_text(n, c)[-k:] for n in ns):
                return (16 if c["base"] == "hex" else 10), k
    return None


def _check_cells(defn):
    """Every cell must come back from Excel exactly as written: never blank, a formula or a control character."""
    row = row_fn(defn)
    heads = [c["header"] for c in defn["columns"]]
    for cells in (heads, row(defn["first_serial"]), row(max_serial(defn))):
        for h, v in zip(heads, cells):
            if not v:
                raise SheetError(f"Column \"{h}\" would be blank.")
            if v.startswith("="):
                raise SheetError(f"Column \"{h}\" can't start with =, because Excel would read it as a formula.")
            if not v.isprintable():
                raise SheetError(f"Column \"{h}\" has a character that can't go in an Excel file.")


def serial_fn(defn):
    """EPC -> serial (or None). EPCs sort like serials, so a binary search over the series finds it. Numbers below the
    first serial come second: it can be raised after labels were made, and those labels are still scanned."""
    f, first, top = epc_fn(defn), defn["first_serial"], max_serial(defn)

    def serial_of(epc):
        t = (epc or "").upper()
        for lo, hi in ((first, top), (1, first - 1)):
            while lo <= hi:
                mid = (lo + hi) // 2
                e = f(mid)
                if e == t:
                    return mid
                # shorter first: a serial without leading zeros makes a shorter EPC when it is small
                lo, hi = (mid + 1, hi) if (len(e), e) < (len(t), t) else (lo, mid - 1)
        return None
    return serial_of


# ── turning a definition into rows ───────────────────────────────────────────
def _serial_text(n, col):
    s = format(int(n), "X") if col["base"] == "hex" else str(int(n))
    return s.zfill(col["digits"]) if col["digits"] else s


def row_fn(defn):
    """serial -> the row's values, in column order (all text, so leading zeros stay)."""
    cols = defn["columns"]

    def row(n):
        vals, out = {}, []
        for c in cols:
            if c["type"] == "text":
                v = c["value"]
            elif c["type"] == "serial":
                v = _serial_text(n, c)
            else:
                def part(m):
                    pt = _Part(m)
                    src = vals[pt.name.lower()]
                    k = pt.n
                    return src if k is None else (src[:k] if pt.side == "first" else src[-k:] if k else "")
                v = _BRACES.sub(part, c["template"])
            vals[c["header"].lower()] = v
            out.append(v)
        return out
    return row


def epc_fn(defn):
    i = [c["header"] for c in defn["columns"]].index(defn["epc_column"])
    f = row_fn(defn)
    return lambda n: f(n)[i]


def max_serial(defn) -> int:
    caps = [MAX_SERIAL]
    for c in defn["columns"]:
        if c["type"] == "serial" and c["digits"]:
            caps.append((16 if c["base"] == "hex" else 10) ** c["digits"] - 1)
    return min(caps)


def _limit_text(defn):
    c = min((c for c in defn["columns"] if c["type"] == "serial" and c["digits"]),
            key=lambda c: (16 if c["base"] == "hex" else 10) ** c["digits"])
    if max_serial(defn) == MAX_SERIAL:
        return "the app can count to"
    return f"a {c['digits']}-digit {'hex ' if c['base'] == 'hex' else ''}serial holds"


def _epc_desc(defn):
    c = next(c for c in defn["columns"] if c["header"] == defn["epc_column"])
    if c["type"] == "serial":
        return f"EPC = the serial{' as hex' if c['base'] == 'hex' else ''}" + (f", {c['digits']} digits" if c["digits"] else "")
    if c["type"] == "combine":
        return f"EPC = {c['template']}"
    return "EPC = fixed text"


def preview(defn, rows=5) -> dict:
    """The header and the first few rows, as the file would hold them."""
    defn = clean(defn)
    start, top = defn["first_serial"], max_serial(defn)
    f = row_fn(defn)
    return {"header": [c["header"] for c in defn["columns"]],
            "rows": [f(n) for n in range(start, min(start + rows, top + 1))],
            "epc_column": defn["epc_column"], "max_serial": top}


# ── registering into the tables the app already uses ────────────────────────
def _register(key, defn, retired=False):
    G.SEQ_FORMATS[key] = {"header": [c["header"] for c in defn["columns"]], "row": row_fn(defn), "epc": epc_fn(defn),
                          "serial_of": serial_fn(defn), "tail": epc_tail(defn)}
    G.DATA_SHEETS[key] = {"customer": defn["customer"],
                          "label": f"{defn['customer']}: " + (defn.get("description") or ", ".join(c["header"] for c in defn["columns"]))
                                   + ", counts up, never repeats",
                          "detail": f"{defn['customer']} custom data sheet", "sequential": True,
                          "epc_note": _epc_desc(defn), "custom": True, "retired": bool(retired)}
    SHEETS_SEQ.SEQ_SHEETS[key] = {"first": defn["first_serial"], "max": max_serial(defn), "limit": _limit_text(defn),
                                   "retired": bool(retired)}


def _unregister(key):
    for d in (G.SEQ_FORMATS, G.DATA_SHEETS, SHEETS_SEQ.SEQ_SHEETS):
        d.pop(key, None)


def register_all(conn):
    """Make the app's tables match the saved sheets. Only reads the database (restore_backup.py uses it too)."""
    gone = {k for k, v in list(G.DATA_SHEETS.items()) if v.get("custom")}
    try:
        rows = conn.execute("SELECT sheet_key, definition, retired FROM custom_sheets ORDER BY id").fetchall()
    except sqlite3.OperationalError:
        rows = []                       # a database from before there were any
    for r in rows:
        try:
            _register(r["sheet_key"], clean(json.loads(r["definition"])), r["retired"])
            gone.discard(r["sheet_key"])
        except (ValueError, KeyError, TypeError):
            pass                        # a damaged row must not stop the app; it shows as broken in the list
    for k in gone:
        _unregister(k)


def load_all(conn):
    """At start-up and after every change."""
    init_schema(conn)
    conn.commit()
    register_all(conn)


def _jobs_using(conn, key) -> int:
    return conn.execute("SELECT COUNT(*) FROM jobs WHERE data_sheet=?", (key,)).fetchone()[0]


def _used(conn, key) -> bool:
    return bool(_jobs_using(conn, key)) or SHEETS_SEQ.last_end(key, conn) is not None


def _customer_taken(customer, key):
    """Another sheet that New job would pick for this customer (built-in or custom, not retired)."""
    for k, c in G.DATA_SHEETS.items():
        if k != key and not c.get("retired") and c["customer"].strip().lower() == customer.strip().lower():
            return c["customer"]
    return None


def _check_overlap(conn, defn, key=None):
    """Refuse a sheet whose EPCs from its next number up could meet another sheet's: numbers that one has used,
    or, while it isn't retired, numbers it will use. A retired sheet takes no more, so a new one can carry on after it."""
    f = epc_fn(defn)
    last = SHEETS_SEQ.last_end(key, conn) if key else None
    lo, hi = f(max(defn["first_serial"], (last or 0) + 1)), f(max_serial(defn))
    if lo <= G.GO2_PREFIX + "F" * G.GO2_RAND_LEN and hi >= G.GO2_PREFIX + "0" * G.GO2_RAND_LEN:
        raise SheetError(f"EPCs that start with {G.GO2_PREFIX} belong to GO2. Use another prefix.")
    for k, cfg in sorted(SHEETS_SEQ.SEQ_SHEETS.items(), key=lambda x: bool(x[1].get("retired"))):   # those in use first
        if k == key:
            continue
        sheet, epc, used = G.DATA_SHEETS[k], G.SEQ_FORMATS[k]["epc"], SHEETS_SEQ.last_end(k, conn)
        top = used if sheet.get("retired") else cfg["max"]
        if top is None or len(epc(top)) != EPC_LEN or lo > epc(top) or hi < epc(cfg["first"]):
            continue
        if sheet.get("retired"):
            raise SheetError(f"These EPCs run into ones already used by the retired {sheet['customer']} data sheet. "
                             f"To carry on its numbers, start at {used + 1:,} or later.")
        raise SheetError(f"These EPCs would run into the {sheet['customer']} data sheet's. Use another prefix.")
    # Rolls remember what was printed even when the sheet that made them can't be read any more.
    hit = conn.execute("""SELECT j.job_number, j.customer FROM job_rolls r JOIN jobs j ON j.id = r.job_id
                          WHERE j.data_sheet IS NOT NULL AND j.data_sheet NOT IN ('', ?) AND LENGTH(r.epc_start) = ?
                                AND r.epc_start <= ? AND r.epc_end >= ? LIMIT 1""", (key or "", EPC_LEN, hi, lo)).fetchone()
    if hit:
        raise SheetError(f"These EPCs run into ones already used on {hit['job_number']} ({hit['customer']}). "
                         "Start after its last serial, or use another prefix.")


def _same_epcs(a, b) -> bool:
    """Do both definitions make the same EPC for every serial? A used sheet must keep its EPCs."""
    fa, fb = epc_fn(a), epc_fn(b)
    return max_serial(a) == max_serial(b) and all(fa(n) == fb(n) for n in _sample_serials({**a, "first_serial": 1}))


def _new_key():
    """Random, never a counter: a number could come round again after the database is lost or restored,
    and the new sheet would share a series with an old one."""
    return KEY_PREFIX + secrets.token_hex(4)


def list_sheets(conn) -> list:
    out = []
    for r in conn.execute("SELECT * FROM custom_sheets ORDER BY retired, customer COLLATE NOCASE"):
        d = dict(r)
        try:
            d["definition"] = json.loads(d["definition"])
        except ValueError:
            d["definition"] = {}
        d["jobs"] = _jobs_using(conn, d["sheet_key"])
        d["used"] = _used(conn, d["sheet_key"])
        d["next_serial"] = SHEETS_SEQ.next_start(d["sheet_key"]) if d["sheet_key"] in SHEETS_SEQ.SEQ_SHEETS else None
        d["broken"] = d["sheet_key"] not in G.DATA_SHEETS
        out.append(d)
    return out


def _row(conn, key):
    row = conn.execute("SELECT * FROM custom_sheets WHERE sheet_key=?", (key,)).fetchone() if _KEY.fullmatch(str(key)) else None
    if not row:
        raise SheetError("That data sheet doesn't exist.")
    return row


def _reload(conn, key):
    conn.commit()
    load_all(conn)
    return next(s for s in list_sheets(conn) if s["sheet_key"] == key)


# Changes hold the series lock too (SHEETS_SEQ._lock), so no job can take numbers between the checks and the save.
def save(defn, who=None, key=None) -> dict:
    """Add a sheet (key None) or change one. Returns the saved row as list_sheets shows it."""
    defn = clean(defn)
    ts = _now()
    with _lock, SHEETS_SEQ._lock, DB.connect() as conn:
        init_schema(conn)
        row = _row(conn, key) if key else None
        if not (row and row["retired"]):
            if _customer_taken(defn["customer"], key):
                raise SheetError(f"{defn['customer']} already has a data sheet. Change that one, or retire it first.")
            _check_overlap(conn, defn, key)
        if row:
            if _used(conn, key):
                try:
                    old = clean(json.loads(row["definition"]))
                except (ValueError, TypeError):
                    raise SheetError("Jobs use this sheet and its saved setup can't be read, so it can't be changed.") from None
                if old["customer"].lower() != defn["customer"].lower():
                    raise SheetError("Jobs already use this sheet, so its customer can't change. Retire it and add a new one.")
                if not _same_epcs(old, defn):
                    raise SheetError("Jobs already use this sheet, so how its EPC is built can't change. Retire it and add a new one.")
            conn.execute("UPDATE custom_sheets SET customer=?, definition=?, updated_by=?, updated_at=? WHERE sheet_key=?",
                         (defn["customer"], json.dumps(defn), who, ts, key))
        else:
            key = _new_key()
            conn.execute("INSERT INTO custom_sheets (sheet_key, customer, definition, created_by, created_at, updated_by, updated_at)"
                         " VALUES (?,?,?,?,?,?,?)", (key, defn["customer"], json.dumps(defn), who, ts, who, ts))
        return _reload(conn, key)


def set_retired(key, retired: bool, who=None) -> dict:
    with _lock, SHEETS_SEQ._lock, DB.connect() as conn:
        init_schema(conn)
        row = _row(conn, key)
        if not retired:
            if _customer_taken(row["customer"], key):
                raise SheetError(f"{row['customer']} already has another data sheet. Retire that one first.")
            _check_overlap(conn, clean(json.loads(row["definition"])), key)
        conn.execute("UPDATE custom_sheets SET retired=?, updated_by=?, updated_at=? WHERE sheet_key=?",
                     (1 if retired else 0, who, _now(), key))
        return _reload(conn, key)


def delete(key) -> str:
    """Only a sheet no job has used and no serial was taken from: otherwise retire it. Returns its customer."""
    with _lock, SHEETS_SEQ._lock, DB.connect() as conn:
        init_schema(conn)
        row = _row(conn, key)
        if _used(conn, key):
            raise SheetError("Jobs have used this sheet, so it can't be deleted. Retire it instead.")
        conn.execute("DELETE FROM custom_sheets WHERE sheet_key=?", (key,))
        conn.commit()
        load_all(conn)
        return row["customer"]


def restore(cur, new):
    """For restore_backup.py: bring the sheets here now (database `cur`) into the backup's database `new`. The ones
    here win. A sheet only the backup has is kept, but retired when there are sheets here, so it can only be turned
    back on after the usual checks."""
    init_schema(new)
    try:
        rows = [dict(r) for r in cur.execute("SELECT * FROM custom_sheets ORDER BY id")]
    except sqlite3.OperationalError:
        return                                  # the database here is from before there were any
    if not rows:
        return
    have = {r["sheet_key"] for r in rows}
    kept = [dict(r) for r in new.execute("SELECT * FROM custom_sheets ORDER BY id") if r["sheet_key"] not in have]
    new.execute("DELETE FROM custom_sheets")
    for r in rows + [{**r, "retired": 1} for r in kept]:
        r.pop("id")
        new.execute(f"INSERT INTO custom_sheets ({', '.join(r)}) VALUES ({', '.join('?' * len(r))})", list(r.values()))

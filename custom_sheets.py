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
exactly like the built-in sheets, so a number is never handed out twice.

Sheets are saved in the app database (table custom_sheets) and registered into the same
tables the built-in sheets use (generators.DATA_SHEETS / SEQ_FORMATS, sheet_serials.SEQ_SHEETS),
so New job, Add data, roll plans and file checks treat them the same way.
A sheet that jobs have used is never deleted, only retired (hidden from New job).
"""
import json
import re
from datetime import datetime

import db as DB
import generators as G
import sheet_serials as SHEETS_SEQ

KEY_PREFIX = "custom_"
MAX_COLUMNS = 20
MAX_DIGITS = 30
NO_DIGITS_MAX = 10 ** 15 - 1           # a serial with no fixed width still has to stop somewhere
_BRACES = re.compile(r"\{([^{}]*)\}")          # {...}: linear, no nested repeats
_KEY = re.compile(r"custom_\d{1,9}")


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
    pass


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
        if any(ch in header for ch in "{}:"):
            raise SheetError(f"Column name \"{header}\" can't contain {{, }} or :.")
        if header.lower() in seen:
            raise SheetError(f"Two columns are named \"{header}\".")
        kind = str(c.get("type") or "").strip().lower()
        out = {"header": header, "type": kind}
        if kind == "text":
            out["value"] = str(c.get("value") if c.get("value") is not None else "")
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
    out = {"customer": customer, "columns": cols, "epc_column": epc,
           "description": str(defn.get("description") or "").strip()[:200],
           "first_serial": _int(defn.get("first_serial"), "First serial", 0, 16 ** MAX_DIGITS)}
    if out["first_serial"] > max_serial(out):
        raise SheetError(f"First serial {out['first_serial']:,} doesn't fit: the serial column holds at most {max_serial(out):,}.")
    f = epc_fn(out)
    if f(out["first_serial"]) == f(out["first_serial"] + 1):
        raise SheetError(f"The EPC column ({epc}) would be the same on every label. Put the serial in it.")
    _check_epc_rules(out)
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
    24 upper-case hex characters, not starting with 30 (that is a UPC/SGTIN tag), and text order
    equal to serial order, because each roll is matched as epc_start <= tag <= epc_end."""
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


def serial_fn(defn):
    """EPC -> serial (or None). EPCs sort like serials, so a binary search over the series finds it."""
    f, lo0, hi0 = epc_fn(defn), defn["first_serial"], max_serial(defn)

    def serial_of(epc):
        t = (epc or "").upper()
        lo, hi = lo0, hi0
        while lo <= hi:
            mid = (lo + hi) // 2
            e = f(mid)
            if e == t:
                return mid
            lo, hi = (mid + 1, hi) if e < t else (lo, mid - 1)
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
    caps = []
    for c in defn["columns"]:
        if c["type"] == "serial" and c["digits"]:
            caps.append((16 if c["base"] == "hex" else 10) ** c["digits"] - 1)
    return min(caps) if caps else NO_DIGITS_MAX


def _limit_text(defn):
    for c in defn["columns"]:
        if c["type"] == "serial" and c["digits"]:
            return f"a {c['digits']}-digit {'hex ' if c['base'] == 'hex' else ''}serial holds"
    return "this sheet allows"


def _epc_desc(defn):
    c = next(c for c in defn["columns"] if c["header"] == defn["epc_column"])
    if c["type"] == "serial":
        return f"EPC = the serial{' as hex' if c['base'] == 'hex' else ''}" + (f", {c['digits']} digits" if c["digits"] else "")
    if c["type"] == "combine":
        return f"EPC = {c['template']}"
    return "EPC = fixed text"


def preview(defn, start=None, rows=5) -> dict:
    """The header and the first few rows, as the file would hold them."""
    defn = clean(defn)
    start = defn["first_serial"] if start is None else int(start)
    f = row_fn(defn)
    body = [f(n) for n in range(start, start + rows)]
    epc = epc_fn(defn)(start)
    hexish = bool(re.fullmatch(r"[0-9A-Fa-f]+", epc))
    return {"header": [c["header"] for c in defn["columns"]], "rows": body, "epc": epc,
            "epc_length": len(epc), "epc_is_hex": hexish, "max_serial": str(max_serial(defn)),
            "warnings": ([] if hexish else ["The EPC column has characters that aren't hex (0-9, A-F). Encoders usually need hex."])
                        + ([] if len(epc) % 4 == 0 or not hexish else [f"The EPC is {len(epc)} hex digits. Tags usually take a multiple of 4 (24 for 96-bit)."])
                        + (["The EPC uses only part of a column (first/last). Check it can't repeat: the full serial should be in it."]
                           if _epc_uses_part(defn) else [])}


def _epc_uses_part(defn) -> bool:
    c = next(c for c in defn["columns"] if c["header"] == defn["epc_column"])
    return c["type"] == "combine" and any(pt.side for _, pt in _parts(c["template"]))


# ── registering into the tables the app already uses ────────────────────────
def _register(key, defn, retired=False):
    G.SEQ_FORMATS[key] = {"header": [c["header"] for c in defn["columns"]], "row": row_fn(defn), "epc": epc_fn(defn),
                          "serial_of": serial_fn(defn)}
    G.DATA_SHEETS[key] = {"customer": defn["customer"],
                          "label": f"{defn['customer']}: " + (defn.get("description") or ", ".join(c["header"] for c in defn["columns"]))
                                   + ", counts up, never repeats",
                          "detail": f"{defn['customer']} custom data sheet", "sequential": True,
                          "epc_note": _epc_desc(defn), "custom": True, "retired": bool(retired)}
    SHEETS_SEQ.SEQ_SHEETS[key] = {"first": defn["first_serial"], "max": max_serial(defn), "limit": _limit_text(defn)}


def _unregister(key):
    for d in (G.SEQ_FORMATS, G.DATA_SHEETS, SHEETS_SEQ.SEQ_SHEETS):
        d.pop(key, None)


def load_all(conn=None):
    """Register every saved sheet. Called at start-up and after every change."""
    own = conn is None
    conn = conn or DB.open()
    try:
        init_schema(conn)
        conn.commit()
        for k in [k for k, v in G.DATA_SHEETS.items() if v.get("custom")]:
            _unregister(k)
        for r in conn.execute("SELECT sheet_key, definition, retired FROM custom_sheets ORDER BY id"):
            try:
                _register(r["sheet_key"], clean(json.loads(r["definition"])), r["retired"])
            except (ValueError, KeyError, TypeError):
                pass            # a damaged row must not stop the app; it shows as broken in the list
    finally:
        if own:
            conn.close()


def _jobs_using(conn, key) -> int:
    return conn.execute("SELECT COUNT(*) FROM jobs WHERE data_sheet=?", (key,)).fetchone()[0]


def _customer_taken(conn, customer, key):
    """Another sheet that New job would pick for this customer (built-in or custom, not retired)."""
    for k, c in G.DATA_SHEETS.items():
        if k != key and not c.get("retired") and c["customer"].strip().lower() == customer.strip().lower():
            return c["customer"]
    return None


def list_sheets(conn) -> list:
    out = []
    for r in conn.execute("SELECT * FROM custom_sheets ORDER BY retired, customer COLLATE NOCASE"):
        d = dict(r)
        try:
            d["definition"] = json.loads(d["definition"])
        except ValueError:
            d["definition"] = {}
        d["jobs"] = _jobs_using(conn, d["sheet_key"])
        d["next_serial"] = SHEETS_SEQ.next_start(d["sheet_key"]) if d["sheet_key"] in SHEETS_SEQ.SEQ_SHEETS else None
        d["broken"] = d["sheet_key"] not in G.DATA_SHEETS
        out.append(d)
    return out


def save(defn, who=None, key=None) -> dict:
    """Add a sheet (key None) or change one. Returns the saved row as list_sheets shows it."""
    defn = clean(defn)
    ts = _now()
    if key:
        key = _check_key(key)
    with DB.connect() as conn:
        init_schema(conn)
        if key:
            row = conn.execute("SELECT * FROM custom_sheets WHERE sheet_key=?", (key,)).fetchone()
            if not row:
                raise SheetError("That data sheet doesn't exist.")
            if not row["retired"] and _customer_taken(conn, defn["customer"], key):
                raise SheetError(f"{defn['customer']} already has a data sheet. Retire that one first.")
            used = _jobs_using(conn, key)
            old = json.loads(row["definition"])
            if used and old.get("customer", "").strip().lower() != defn["customer"].strip().lower():
                raise SheetError(f"{used} job(s) already use this sheet, so its customer can't change. Retire it and add a new one.")
            conn.execute("UPDATE custom_sheets SET customer=?, definition=?, updated_by=?, updated_at=? WHERE sheet_key=?",
                         (defn["customer"], json.dumps(defn), who, ts, key))
        else:
            if _customer_taken(conn, defn["customer"], None):
                raise SheetError(f"{defn['customer']} already has a data sheet. Change that one, or retire it first.")
            cur = conn.execute("INSERT INTO custom_sheets (customer, definition, created_by, created_at, updated_by, updated_at)"
                               " VALUES (?,?,?,?,?,?)", (defn["customer"], json.dumps(defn), who, ts, who, ts))
            key = f"{KEY_PREFIX}{cur.lastrowid}"
            conn.execute("UPDATE custom_sheets SET sheet_key=? WHERE id=?", (key, cur.lastrowid))
        conn.commit()
        load_all(conn)
        return next(s for s in list_sheets(conn) if s["sheet_key"] == key)


def _check_key(key):
    if not (isinstance(key, str) and _KEY.fullmatch(key)):
        raise SheetError("That data sheet doesn't exist.")
    return key


def set_retired(key, retired: bool, who=None) -> dict:
    key = _check_key(key)
    with DB.connect() as conn:
        init_schema(conn)
        row = conn.execute("SELECT * FROM custom_sheets WHERE sheet_key=?", (key,)).fetchone()
        if not row:
            raise SheetError("That data sheet doesn't exist.")
        if not retired and _customer_taken(conn, row["customer"], key):
            raise SheetError(f"{row['customer']} already has another data sheet. Retire that one first.")
        conn.execute("UPDATE custom_sheets SET retired=?, updated_by=?, updated_at=? WHERE sheet_key=?",
                     (1 if retired else 0, who, _now(), key))
        conn.commit()
        load_all(conn)
        return next(s for s in list_sheets(conn) if s["sheet_key"] == key)


def delete(key) -> None:
    """Only a sheet no job has used and no serial was taken from: otherwise retire it."""
    key = _check_key(key)
    with DB.connect() as conn:
        init_schema(conn)
        if _jobs_using(conn, key) or SHEETS_SEQ.last_end(key, conn) is not None:
            raise SheetError("Jobs have used this sheet, so it can't be deleted. Retire it instead.")
        conn.execute("DELETE FROM custom_sheets WHERE sheet_key=?", (key,))
        conn.commit()
        load_all(conn)

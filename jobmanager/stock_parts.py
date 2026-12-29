"""stock_parts.py — the stock list: each stock (STK) part number's label size and inlay.

Typing a part number on the New Job form looks it up here and fills in the label size and
inlay. A part number that isn't on the list can be added from the form or from Tools:

  * with its size and inlay   -> "registered": later jobs fill in from it straight away
  * without them (not known yet) -> "pending": the number is saved so it isn't lost, and
    shows as waiting for its details until someone fills them in.

The list starts from the encoding team's "Encoding Stock Radius" spreadsheet (SEED below, loaded
once by database version 3; kept in this file so it ships with the code) and can be topped up from an updated copy of that sheet.

Part numbers are matched loosely, because the shop writes them several ways: case, spaces and
dashes don't count, "SKT" is read as "STK" (a common slip, three rows of the sheet have it),
and the "106-" prefix may be left off ("STK006E" finds 106-STK006E).
"""
import csv
import io
import re
from datetime import datetime

PREFIX = "106"
REGISTERED, PENDING = "registered", "pending"
MAX_LEN = {"part_number": 40, "label_size": 40, "inlay": 60, "notes": 300}


class StockError(ValueError):
    """Something the user typed can't be saved; the message says what."""


def init_schema(conn):
    conn.execute("""CREATE TABLE IF NOT EXISTS stock_parts (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        part_number TEXT NOT NULL,
        match_key TEXT NOT NULL UNIQUE,
        label_size TEXT, inlay TEXT, notes TEXT,
        status TEXT NOT NULL DEFAULT 'registered',
        source TEXT, created_by TEXT, created_at TEXT NOT NULL,
        updated_by TEXT, updated_at TEXT NOT NULL)""")


def _now():
    return datetime.now().strftime("%Y-%m-%d %H:%M:%S")


def clean_part(value):
    """The part number as it is shown: trimmed, upper case, inner spaces removed."""
    return re.sub(r"\s+", "", str(value or "")).upper()


def match_key(value):
    """What two part numbers have to share to be the same part (see the module notes)."""
    k = re.sub(r"[^A-Z0-9]", "", clean_part(value)).replace("SKT", "STK")
    return k


def _short_key(key):
    """The key without the 106 prefix, so "STK006E" and "106-STK006E" meet."""
    return key[len(PREFIX):] if key.startswith(PREFIX) and len(key) > len(PREFIX) + 2 else key


_NUMBER = re.compile(r"\d+(?:\.\d+)?|\.\d+")


def _num(s):
    try:
        v = float(s)
    except ValueError:
        return s
    return f"{v:g}" if abs(v) < 1e6 else s


def clean_size(value):
    """Label size written the way the rest of the app writes it: '2.126 X 1.339' -> '2.126 x 1.339',
    '4.00 X 6.00' -> '4 x 6', '3.81 X 0.50' -> '3.81 x 0.5'. Anything else is only trimmed."""
    v = re.sub(r"\s+", " ", str(value or "")).strip()
    parts = v.replace('"', "").replace("×", "x").replace("X", "x").split("x")
    nums = [p.strip() for p in parts]
    if len(nums) == 2 and all(_NUMBER.fullmatch(n) for n in nums):
        return f"{_num(nums[0])} x {_num(nums[1])}"
    return v


def clean_text(value, field):
    return re.sub(r"\s+", " ", str(value or "")).strip()[:MAX_LEN[field]]


# Which ribbon material each stock material runs as (Brett, 2026-12-18: White Wet is Paper
# unless the ticket says otherwise). Plain stocks aren't set, so the operator picks.
RIBBON_MATERIAL = {"Clear Wet": "Clear Wet", "White Wet": "Paper"}
_SUFFIX = re.compile(r"STK\d+([A-Z]*)$")


def decode(part):
    """What the letters after the stock number say (Brett, 2026-12-18): CW = Clear Wet, WW = White Wet,
    R = removable adhesive, E = encoded (every stock here has it, so it says nothing extra).
    106-STK037CWE -> Clear Wet; 106-STK051WWRE -> White Wet, removable. The letters may come in
    any order (106-STK052CEW is Clear Wet)."""
    m = _SUFFIX.search(match_key(part))
    letters = m.group(1).replace("E", "") if m else ""
    material = "Clear Wet" if "CW" in letters else "White Wet" if "WW" in letters else None
    return {"material": material, "ribbon_material": RIBBON_MATERIAL.get(material),
            "removable": "R" in letters.replace("CW", "").replace("WW", "")}


def _row(r):
    if r is None:
        return None
    d = dict(r)
    d.update(decode(d.get("part_number")))
    return d


def get(conn, part):
    """The stock row for a part number, or None."""
    key = match_key(part)
    if not key:
        return None
    r = conn.execute("SELECT * FROM stock_parts WHERE match_key=?", (key,)).fetchone()
    if r is None and not key.startswith(PREFIX):
        r = conn.execute("SELECT * FROM stock_parts WHERE match_key=?", (PREFIX + key,)).fetchone()
    return _row(r)


def lookup(conn, part, limit=6):
    """{"part": row or None, "suggestions": [rows that start with or contain what was typed]}."""
    row = get(conn, part)
    key = match_key(part)
    sugg = []
    if not row and len(key) >= 3:
        short = _short_key(key)
        like = f"%{short}%"
        sugg = [_row(r) for r in conn.execute(
            "SELECT * FROM stock_parts WHERE match_key LIKE ? ORDER BY match_key LIMIT ?", (like, limit))]
    return {"part": row, "suggestions": sugg}


def search(conn, q="", status=None, limit=500):
    sql, args = "SELECT * FROM stock_parts WHERE 1=1", []
    q = (q or "").strip()
    if q:
        k = _short_key(match_key(q))
        sql += " AND (match_key LIKE ? OR label_size LIKE ? OR inlay LIKE ? OR notes LIKE ?)"
        args += [f"%{k}%" if k else f"%{q}%", f"%{q}%", f"%{q}%", f"%{q}%"]
    if status in (REGISTERED, PENDING):
        sql += " AND status=?"
        args.append(status)
    sql += " ORDER BY status='pending' DESC, match_key LIMIT ?"
    args.append(limit)
    return [_row(r) for r in conn.execute(sql, args)]


# The team's own order for its most used codes. It only settles ties, such as a new install with no jobs yet.
USUAL_FIRST = ("106-STK052E", "106-STK051E", "106-STK018CWRE", "106-STK018")


def by_usage(conn):
    """[(part number, size, inlay)] for the item code list: the codes on the most jobs first. Cancelled jobs don't count."""
    used = {}
    for part, n in conn.execute("""SELECT part_number, COUNT(*) FROM jobs
            WHERE part_number IS NOT NULL AND status!='Cancelled' GROUP BY part_number"""):
        key = _short_key(match_key(part))
        used[key] = used.get(key, 0) + n
    usual = [_short_key(match_key(p)) for p in USUAL_FIRST]

    def order(row):
        key = _short_key(row[0])
        return -used.get(key, 0), usual.index(key) if key in usual else len(usual), row[0]
    rows = conn.execute("SELECT match_key, part_number, label_size, inlay FROM stock_parts")
    return [(part, size or "", inlay or "") for _, part, size, inlay in sorted(map(tuple, rows), key=order)]


def counts(conn):
    c = dict(conn.execute("SELECT status, COUNT(*) FROM stock_parts GROUP BY status").fetchall())
    return {"registered": c.get(REGISTERED, 0), "pending": c.get(PENDING, 0)}


def _fields(data):
    size = clean_size(clean_text(data.get("label_size"), "label_size"))
    inlay = clean_text(data.get("inlay"), "inlay")
    notes = clean_text(data.get("notes"), "notes")
    status = REGISTERED if size and inlay else PENDING
    return size or None, inlay or None, notes or None, status


def add(conn, data, who=None, source="app"):
    """Add a part number. Size and inlay may be blank: the part is then saved as pending."""
    part = clean_part(data.get("part_number"))[:MAX_LEN["part_number"]]
    key = match_key(part)
    if len(key) < 3:
        raise StockError("Enter the stock part number (for example 106-STK006E).")
    have = get(conn, part)
    if have:
        raise StockError(f"{have['part_number']} is already on the stock list.")
    size, inlay, notes, status = _fields(data)
    now = _now()
    cur = conn.execute("""INSERT INTO stock_parts (part_number, match_key, label_size, inlay, notes, status,
        source, created_by, created_at, updated_by, updated_at) VALUES (?,?,?,?,?,?,?,?,?,?,?)""",
                       (part, key, size, inlay, notes, status, source, who, now, who, now))
    return _row(conn.execute("SELECT * FROM stock_parts WHERE id=?", (cur.lastrowid,)).fetchone())


def update(conn, pid, data, who=None):
    """Change a part's number, size, inlay or notes. Only the fields sent are changed."""
    cur = _row(conn.execute("SELECT * FROM stock_parts WHERE id=?", (pid,)).fetchone())
    if not cur:
        return None
    merged = {k: data.get(k, cur.get(k)) for k in ("part_number", "label_size", "inlay", "notes")}
    part = clean_part(merged["part_number"])[:MAX_LEN["part_number"]]
    key = match_key(part)
    if len(key) < 3:
        raise StockError("The part number can't be blank.")
    other = conn.execute("SELECT part_number FROM stock_parts WHERE match_key=? AND id<>?", (key, pid)).fetchone()
    if other:
        raise StockError(f"{other[0]} is already on the stock list.")
    size, inlay, notes, status = _fields(merged)
    conn.execute("""UPDATE stock_parts SET part_number=?, match_key=?, label_size=?, inlay=?, notes=?, status=?,
        updated_by=?, updated_at=? WHERE id=?""", (part, key, size, inlay, notes, status, who, _now(), pid))
    return _row(conn.execute("SELECT * FROM stock_parts WHERE id=?", (pid,)).fetchone())


def remove(conn, pid):
    row = _row(conn.execute("SELECT * FROM stock_parts WHERE id=?", (pid,)).fetchone())
    if row:
        conn.execute("DELETE FROM stock_parts WHERE id=?", (pid,))
    return row


# ── Spreadsheet in ───────────────────────────────────────────────────────────
_HEAD = {"part_number": ("part #", "part#", "part", "part number", "part no", "stock #", "stk", "stock number"),
         "label_size": ("size", "label size"),
         "inlay": ("inlay", "inlay type")}


def _columns(header):
    h = [re.sub(r"\s+", " ", str(c or "")).strip().lower() for c in header]
    out = {}
    for field, names in _HEAD.items():
        for i, c in enumerate(h):
            if c in names:
                out[field] = i
                break
    return out if "part_number" in out else None


def read_rows(filename, data):
    """Rows {part_number, label_size, inlay} from an .xlsx or .csv shaped like the stock sheet
    (a header row with Part #, Size and Inlay, in any order)."""
    name = (filename or "").lower()
    if name.endswith(".csv"):
        text = data.decode("utf-8-sig", errors="replace")
        table = list(csv.reader(io.StringIO(text)))
    elif name.endswith((".xlsx", ".xlsm")):
        import openpyxl
        wb = openpyxl.load_workbook(io.BytesIO(data), read_only=True, data_only=True)
        table = [list(r) for r in wb.worksheets[0].iter_rows(values_only=True)]
    else:
        raise StockError("Choose an .xlsx or .csv file.")
    for i, header in enumerate(table[:10]):
        cols = _columns(header)
        if cols:
            break
    else:
        raise StockError("No header row with a Part # column was found in the first 10 rows.")
    rows = []
    for r in table[i + 1:]:
        get_ = lambda f: (r[cols[f]] if f in cols and cols[f] < len(r) and r[cols[f]] is not None else "")
        if clean_part(get_("part_number")):
            rows.append({"part_number": str(get_("part_number")), "label_size": str(get_("label_size")),
                         "inlay": str(get_("inlay"))})
    return rows


def import_rows(conn, rows, who=None, source="import"):
    """Add the rows that are new; fill in pending parts the sheet has details for. A registered part
    is never changed by an import, so edits made in the app are kept; a difference is only reported."""
    added, filled, same, differ, skipped = [], [], 0, [], 0
    for r in rows:
        part = clean_part(r.get("part_number"))
        if len(match_key(part)) < 3:
            skipped += 1
            continue
        have = get(conn, part)
        size, inlay, _, status = _fields(r)
        if not have:
            add(conn, r, who, source)
            added.append(part)
        elif have["status"] == PENDING and status == REGISTERED:
            update(conn, have["id"], {"label_size": size, "inlay": inlay}, who)
            filled.append(have["part_number"])
        elif (have["label_size"] or "", have["inlay"] or "") == (size or "", inlay or "") or status == PENDING:
            same += 1
        else:
            differ.append({"part_number": have["part_number"], "list": [have["label_size"], have["inlay"]],
                           "sheet": [size, inlay]})
    return {"added": added, "filled": filled, "unchanged": same, "different": differ, "skipped": skipped}


# The encoding team's "Encoding Stock Radius" sheet (Brett, 2026-12-16), as written there:
# Part #, Size, Inlay. Cleaned the same way as anything typed in when it is loaded.
SEED = [
    ('106-STK006E', '1.764 x 0.7188', 'EOS-241-M730'),
    ('106-STK007E', '1.85 x 0.91', 'EOS-261-M730'),
    ('106-STK012E', '3.81 x 0.50', 'Nova M730'),
    ('106-STK018CWE', '2.126 x 1.339', 'EOS-300-M730'),
    ('106-STK018E', '2.126 X 1.339', 'EOS-300-M730'),
    ('106-STK019E', '2.91 X 0.47', 'EOS-430-M730'),
    ('106-STK031E', '2.126 X 1.339', 'EOS-300-M830'),
    ('106-STK032E', '2.91 X 0.47', 'EOS-430-M830'),
    ('106-STK033E', '1.764 X 0.7188', 'TX 4216 M730'),
    ('106-STK034E', '1.85 X 0.91', 'EOS-261-M830'),
    ('106-STK035E', '1.85 X 0.91', 'AD SONIC M830'),
    ('106-STK037CWE', '2.126 X 1.339', 'TX 5030 M730'),
    ('106-STK037E', '2.126 x 1.339', 'TX 5030 M730'),
    ('106-STK043E', '3.00 X 1.00', 'TX 7010 U9'),
    ('106-STK045E', '3.81 X 0.50', 'Nova M730'),
    ('106-STK046E', '3.82 X 1.065', 'EOS-500-M830'),
    ('106-STK051E', '1.764 X 0.7188', 'EOS-241-M830'),
    ('106-STK051WWRE', '1.764 X 0.7188', 'EOS-241-M830'),
    ('106-STK052CEW', '1.85 X 0.91', 'EOS-261-M830'),
    ('106-STK052E', '1.85 X 0.91', 'EOS-261-M830'),
    ('106-STK52WWRE', '1.85 X 0.91', 'EOS-261-M830'),
    ('106-STK055E', '4.00 X 6.00', 'Nova M730'),
    ('106-STK057E', '4.00 X 6.00', 'Nova M730'),
]


def seed(conn):
    """Load SEED (the team's stock sheet). Safe to run more than once."""
    rows = [{"part_number": p, "label_size": s, "inlay": i} for p, s, i in SEED]
    return import_rows(conn, rows, None, "Encoding Stock Radius sheet")

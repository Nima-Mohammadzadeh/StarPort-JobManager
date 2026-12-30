"""schedule_match.py — the Radius schedule next to our jobs: tickets with no job yet, quantities that differ, due dates
that moved.

Nobody on the project had seen a real Radius export when this was written, so nothing here depends on its layout. Any
table is read (.xlsx, .csv, tab-separated text or copied rows), the headings are only guessed at, and a person says which
column is which. That choice is saved by heading, so the next file with the same headings needs no questions.

Only reads jobs. Jobs are made in New job and changed through the job itself, each by a person.
"""
import csv
import io
import json
import re
from datetime import date, datetime, time

from jobmanager.attention import due_iso
from jobmanager.stock_parts import clean_size

KEY = "schedule_columns"            # app_settings: {"names": {field: heading}, "only": {"heading", "text"}}
MOST_ROWS, MOST_COLUMNS, MOST_BYTES = 10_000, 100, 20 * 1024 * 1024
HEADER_WITHIN = 30                  # a report may start with a title and a date before its headings
OPEN = ("Pending", "In Progress", "On Hold")

# Headings to guess from, in lower case without punctuation. A guess only pre-selects a column: a person checks it.
FIELDS = {
    "ticket": ("ticket", "job ticket", "ticket no", "ticket number", "job", "job no", "job number", "job id",
               "work order", "work order no", "work order number", "wo", "wo no", "order no", "order number"),
    "quantity": ("quantity", "qty", "order qty", "order quantity", "qty ordered", "quantity ordered", "ordered qty", "job qty", "job quantity"),
    "due_date": ("due", "due date", "date due", "ship date", "required date", "date required", "delivery date", "promise date"),
    "customer": ("customer", "customer name", "cust", "cust name", "sold to", "client"),
    "title": ("item", "description", "item description", "job description", "item name", "product", "product description", "title"),
    "po_number": ("po", "po no", "po number", "customer po", "cust po", "purchase order"),
    "part_number": ("item code", "stock", "stock no", "stock number", "stock code", "part", "part no", "part number", "material code"),
    "label_size": ("size", "label size", "die size"),
    "upc": ("upc", "upc code", "gtin", "upc no"),
}


class ScheduleError(ValueError):
    """The file or the choice of columns can't be used; the message says why."""


def _heading(value):
    v = re.sub(r"\bnum\b|#", " no ", str(value or "").lower().replace("p.o.", "po"))
    return re.sub(r"\s+", " ", re.sub(r"[^a-z0-9 ]", " ", v)).strip()


# ── Reading a file or copied rows ────────────────────────────────────────────
def _cell(v):
    if v is None:
        return ""
    if isinstance(v, datetime):
        return f"{v:%Y-%m-%d}" if v.time() == time() else f"{v:%Y-%m-%d %H:%M}"
    if isinstance(v, date):
        return f"{v:%Y-%m-%d}"
    if isinstance(v, float) and v.is_integer() and abs(v) < 1e15:
        v = int(v)                                          # Excel keeps ticket 40162 as 40162.0
    return re.sub(r"\s+", " ", str(v)).strip()


def _tidy(rows):
    """Text cells, without empty rows and without columns that are empty all the way down."""
    out = []
    for r in rows:
        cells = [_cell(v) for v in r]
        if any(cells):
            out.append(cells)
        if len(out) > MOST_ROWS:
            raise ScheduleError(f"That is more than {MOST_ROWS:,} rows. Save a shorter schedule from Radius, for example only the coming weeks.")
    used = sorted({i for r in out for i, v in enumerate(r) if v})
    if len(used) > MOST_COLUMNS:
        raise ScheduleError(f"That is more than {MOST_COLUMNS} columns.")
    return [[r[i] if i < len(r) else "" for i in used] for r in out]


def _text_rows(text):
    """Rows of delimited text. The separator is the one that gives headings we know, then the most cells per row."""
    text = text.replace("\0", "")
    best, best_score = [], (0, 0)
    for sep in "\t,;|":
        try:
            rows = list(csv.reader(io.StringIO(text, newline=""), delimiter=sep))
        except csv.Error:
            continue
        sizes = sorted(len(r) for r in rows[:200] if any(c.strip() for c in r))
        score = (max((len(guess(r)) for r in rows[:HEADER_WITHIN]), default=0), sizes[len(sizes) // 2] if sizes else 0)
        if score > best_score:
            best, best_score = rows, score
    return best


def _decode(data):
    if data[:2] in (b"\xff\xfe", b"\xfe\xff"):
        return data.decode("utf-16", errors="replace")
    try:
        return data.decode("utf-8-sig")
    except UnicodeDecodeError:
        return data.decode("cp1252", errors="replace")


def _sheets(data):
    import openpyxl
    wb = openpyxl.load_workbook(io.BytesIO(data), read_only=True, data_only=True)
    try:
        for ws in wb.worksheets:
            if ws.sheet_state != "visible":
                continue
            ws.reset_dimensions()                            # some programs save a wrong size, and rows would go missing
            yield ws.iter_rows(values_only=True)
    finally:
        wb.close()


def read_file(data):
    """The table in a saved schedule, as rows of text. What it is comes from its content: programs often save
    text or a web page under an Excel name."""
    if len(data) > MOST_BYTES:
        raise ScheduleError("That file is larger than 20 MB. Save a shorter schedule from Radius.")
    start = data[:2048].lstrip().lower()
    if start.startswith(b"%pdf"):
        raise ScheduleError("That is a PDF. Save the schedule as Excel or CSV, or copy the rows and paste them here.")
    if data.startswith(b"\xd0\xcf\x11\xe0") or b"<html" in start or b"<table" in start or start.startswith(b"<?xml"):
        raise ScheduleError("That kind of Excel file can't be read here. Open it in Excel, use Save As, pick .xlsx and drop that file.")
    if data.startswith(b"PK"):
        fallback = None
        for rows in _sheets(data):
            table = _tidy(rows)
            if len(table) > 1 and any(len(guess(r)) > 1 for r in table[:HEADER_WITHIN]):
                return table
            fallback = fallback or table
        return _enough(fallback or [])
    return read_text(_decode(data))


def read_text(text):
    return _enough(_tidy(_text_rows(text if isinstance(text, str) else "")))


def _enough(table):
    if len(table) < 2 or len(table[0]) < 2:
        raise ScheduleError("No table was found there. It needs a row of headings and at least one ticket under it.")
    return table


# ── Which column is which ────────────────────────────────────────────────────
def guess(cells):
    """{field: column} for a row that may be the headings."""
    names, out = [_heading(c) for c in cells], {}
    for field, words in FIELDS.items():
        found = [(words.index(n), i) for i, n in enumerate(names) if n in words and i not in out.values()]
        if found:
            out[field] = min(found)[1]
    return out


def saved(conn):
    row = conn.execute("SELECT value FROM app_settings WHERE key=?", (KEY,)).fetchone()
    try:
        v = json.loads(row["value"]) if row else None
    except ValueError:
        return None
    return v if isinstance(v, dict) and isinstance(v.get("names"), dict) and v["names"].get("ticket") else None


def save(conn, names, only):
    """Keep the choice for the next file. names: {field: heading}; only: {"heading", "text"} or None."""
    text = lambda v: str(v or "").strip()[:200]
    names = {f: text(names.get(f)) for f in FIELDS if text(names.get(f))} if isinstance(names, dict) else {}
    only = {"heading": text(only.get("heading")), "text": text(only.get("text"))} if isinstance(only, dict) else {}
    if not names.get("ticket"):
        return False
    new = {"names": names, "only": only if only.get("heading") and only.get("text") else None}
    if new == saved(conn):
        return False
    conn.execute("INSERT OR REPLACE INTO app_settings (key, value) VALUES (?, ?)", (KEY, json.dumps(new)))
    return True


def columns(table, was=None):
    """Where the headings are and which column is which: the saved choice when this file has all its headings,
    otherwise a guess. {"header", "columns": {field: column}, "only": {"column", "text"} or None, "known"}."""
    if was:
        only = was.get("only") or None
        for i, r in enumerate(table[:HEADER_WITHIN]):
            heads = [_heading(c) for c in r]
            at = {h: n for n, h in enumerate(heads) if h and heads.count(h) == 1}      # two columns called Qty: ask which
            want = {f: at.get(_heading(h)) for f, h in was["names"].items() if f in FIELDS}
            col = at.get(_heading(only["heading"])) if only else None
            if None not in want.values() and (not only or col is not None):
                return {"header": i, "columns": want, "only": {"column": col, "text": only["text"]} if only else None, "known": True}
    guesses = [guess(r) for r in table[:HEADER_WITHIN]]
    best = max(range(len(guesses)), key=lambda i: (len(guesses[i]), -i))
    return {"header": best, "columns": guesses[best], "only": None, "known": False}


# ── Comparing ────────────────────────────────────────────────────────────────
def ticket_key(value):
    """What two ways of writing a ticket have to share: capitals, spaces around it and zeros in front don't count."""
    k = re.sub(r"\s+", " ", str(value or "")).strip().lower()
    return k.lstrip("0") or k if k.isdigit() else k


def quantity(value):
    """A whole number of labels, or None when it can't be read for certain ("15 M" might be thousands)."""
    m = re.fullmatch(r"(\d{1,3}(?:,\d{3})+|\d+)(?:\.0+)?\s*(?:ea|each|labels?|pcs?)?\.?", str(value or "").strip().lower())
    n = int(m[1].replace(",", "")) if m else 0
    return n if 0 < n < 10**10 else None


_DATES = ("%Y-%m-%d", "%Y/%m/%d", "%Y%m%d", "%m/%d/%Y", "%m/%d/%y", "%m-%d-%Y", "%m-%d-%y", "%m.%d.%Y", "%m.%d.%y",
          "%d-%b-%Y", "%d-%b-%y", "%d %b %Y", "%d %B %Y", "%b %d, %Y", "%b %d %Y", "%B %d, %Y", "%B %d %Y")


def day(value):
    """YYYY-MM-DD, or None when it isn't a date this can read. Numbers are month first, as in the rest of the app."""
    v = re.sub(r"[ T]\d{1,2}:\d{2}.*$", "", str(value or "").strip())
    v = re.sub(r"^(mon|tue|wed|thu|fri|sat|sun)[a-z]*[ ,]+", "", v, flags=re.I)
    for f in _DATES:
        try:
            d = datetime.strptime(v, f)
        except ValueError:
            continue
        return f"{d:%Y-%m-%d}" if 2000 <= d.year < 2100 else None
    return None


def _jobs(conn):
    """{ticket key: [jobs]} for every job with a ticket, cancelled and archived ones too, and the labels added later."""
    added = dict(conn.execute("SELECT job_id, SUM(quantity) FROM job_additions GROUP BY job_id").fetchall())
    out = {}
    for r in conn.execute("""SELECT id, job_number, job_ticket, customer, title, status, quantity, overage_pct, due_date, archived_at,
                             upc, data_sheet FROM jobs WHERE TRIM(COALESCE(job_ticket,'')) <> '' ORDER BY id"""):
        j = dict(r)
        j["added"] = int(added.get(j["id"]) or 0)
        j["archived"] = bool(j.pop("archived_at"))
        upc, sheet = j.pop("upc"), j.pop("data_sheet")
        j["can_add"] = bool(upc or sheet) and not j["archived"]
        out.setdefault(ticket_key(j["job_ticket"]), []).append(j)
    return out


def _one(lines, field, read):
    """(value, problem) for one field over every line a ticket has in the file. Lines that disagree give no value."""
    raw = list(dict.fromkeys(v for v in (str(r.get(field) or "").strip() for r in lines) if v))
    if not raw:
        return None, None
    vals = list(dict.fromkeys(read(v) for v in raw))
    if None in vals:
        return None, f'can\'t be read: "{next(v for v in raw if read(v) is None)[:40]}"'
    if len(vals) > 1:
        return None, "is not the same on every line: " + ", ".join(f"{v:,}" if isinstance(v, int) else v for v in vals[:4])
    return vals[0], None


def compare(conn, rows, production_qty, others=(), given=()):
    """Every ticket in the file next to its job.

    rows    [{field: text}] for the lines to look at
    others  tickets on lines that were left out, so their jobs aren't reported as missing from the file
    given   the fields that have a column. A blank cell in one is pointed out; a field without a column isn't mentioned
    Each ticket gets "kinds": "missing", "quantity", "due", "check" (a person has to look), or none when it matches."""
    jobs, tickets, skipped = _jobs(conn), {}, 0
    for r in rows:
        t = re.sub(r"\s+", " ", str(r.get("ticket") or "")).strip()
        if not re.search(r"\d", t):                          # a total line, a page footer, a blank
            skipped += 1
            continue
        tickets.setdefault(ticket_key(t), []).append({**r, "ticket": t[:60]})
    out = []
    for key, lines in tickets.items():
        first = lambda f: next((str(r[f]).strip()[:300] for r in lines if str(r.get(f) or "").strip()), "")
        qty, qty_bad = _one(lines, "quantity", quantity)
        due, due_bad = _one(lines, "due_date", day)
        notes = [f"Quantity {qty_bad}"] if qty_bad else []
        notes += [f"Due date {due_bad}"] if due_bad else []
        if "quantity" in given and qty is None and not qty_bad:
            notes.append("No quantity in the file")
        t = {"ticket": lines[0]["ticket"], "customer": first("customer"), "title": first("title"), "po_number": first("po_number"),
             "part_number": first("part_number"), "label_size": clean_size(first("label_size")), "upc": re.sub(r"\D", "", first("upc")),
             "quantity": qty, "due_date": due, "kinds": [], "notes": notes, "job": None}
        have = [j for j in jobs.get(key, []) if j["status"] != "Cancelled"]
        if not have:
            t["kinds"].append("missing")
            gone = jobs.get(key, [])
            if gone:
                notes.append(f"{', '.join(j['job_number'] for j in gone)} for this ticket was cancelled")
        else:
            j = t["job"] = next((j for j in have if not j["archived"]), have[0])
            if len(have) > 1:
                notes.append(f"{len(have)} jobs have this ticket: {', '.join(x['job_number'] for x in have)}")
            if qty and qty not in (j["quantity"], (j["quantity"] or 0) + j["added"]):
                t["kinds"].append("quantity")
                if j["quantity"] and qty == production_qty(j["quantity"], j["overage_pct"] or 0) + j["added"]:
                    notes.append("The file's number is this job's total with overage")
            j["due_iso"] = due_iso(j["due_date"])
            if due and j["status"] in OPEN and not j["archived"] and due != j["due_iso"]:
                t["kinds"].append("due")
            if notes and not t["kinds"]:
                t["kinds"].append("check")
            if "due_date" in given and due is None and not due_bad:      # common, so it is only mentioned
                notes.append("No due date in the file")
        out.append(t)
    order = {"missing": 0, "quantity": 1, "due": 2, "check": 3}
    out.sort(key=lambda t: (order.get(t["kinds"][0] if t["kinds"] else "", 4), t["due_date"] or "9", t["ticket"]))
    seen = tickets.keys() | {ticket_key(o) for o in others}
    absent = [j for key, js in jobs.items() if key not in seen for j in js if j["status"] in OPEN and not j["archived"]]
    absent.sort(key=lambda j: (due_iso(j["due_date"]) or "9", j["job_ticket"]))
    return {"tickets": out, "absent": absent, "skipped": skipped}

"""table_file.py: a table out of a file or copied rows, and which of its columns is likely which.

For files whose layout nobody here decides (a customer's item list). Any table is read (.xlsx, .csv, tab-separated text or
copied rows). The headings are only guessed at: a person says which column is which.
"""
import csv
import io
import re
from datetime import date, datetime, time

MOST_ROWS, MOST_COLUMNS, MOST_BYTES = 10_000, 100, 20 * 1024 * 1024
HEADER_WITHIN = 30                  # a report may start with a title and a date before its headings


class TableError(ValueError):
    """The file can't be used; the message says why."""


def heading(value):
    """A heading as it is compared: lower case, without punctuation, # and Num read as "no"."""
    v = re.sub(r"\bnum\b|#", " no ", str(value or "").lower())
    return re.sub(r"\s+", " ", re.sub(r"[^a-z0-9 ]", " ", v)).strip()


def _cell(v):
    if v is None:
        return ""
    if isinstance(v, datetime):
        return f"{v:%Y-%m-%d}" if v.time() == time() else f"{v:%Y-%m-%d %H:%M}"
    if isinstance(v, date):
        return f"{v:%Y-%m-%d}"
    if isinstance(v, float) and v.is_integer() and abs(v) < 1e15:
        v = int(v)                                          # Excel keeps 614141007349 as 614141007349.0
    return re.sub(r"\s+", " ", str(v)).strip()


def _tidy(rows):
    """Text cells, without empty rows and without columns that are empty all the way down."""
    out = []
    for r in rows:
        cells = [_cell(v) for v in r]
        if any(cells):
            out.append(cells)
        if len(out) > MOST_ROWS:
            raise TableError(f"That is more than {MOST_ROWS:,} rows. Split the file and import it in parts.")
    used = sorted({i for r in out for i, v in enumerate(r) if v})
    if len(used) > MOST_COLUMNS:
        raise TableError(f"That is more than {MOST_COLUMNS} columns.")
    return [[r[i] if i < len(r) else "" for i in used] for r in out]


def _text_rows(text, fields):
    """Rows of delimited text. The separator is the one that gives headings we know, then the most cells per row."""
    text = text.replace("\0", "")
    best, best_score = [], (0, 0)
    for sep in "\t,;|":
        try:
            rows = list(csv.reader(io.StringIO(text, newline=""), delimiter=sep))
        except csv.Error:
            continue
        sizes = sorted(len(r) for r in rows[:200] if any(c.strip() for c in r))
        score = (max((len(guess(r, fields)) for r in rows[:HEADER_WITHIN]), default=0), sizes[len(sizes) // 2] if sizes else 0)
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


def read_file(data, fields):
    """The table in a file, as rows of text. What it is comes from its content: programs often save text or a web page
    under an Excel name. In a workbook it is the first sheet with headings we know, else the first with anything on it."""
    if len(data) > MOST_BYTES:
        raise TableError("That file is larger than 20 MB.")
    start = data[:2048].lstrip().lower()
    if start.startswith(b"%pdf"):
        raise TableError("That is a PDF. Use an Excel or CSV file, or copy the rows and paste them here.")
    if data.startswith(b"\xd0\xcf\x11\xe0") or b"<html" in start or b"<table" in start or start.startswith(b"<?xml"):
        raise TableError("That kind of Excel file can't be read here. Open it in Excel, use Save As, pick .xlsx and use that file.")
    if data.startswith(b"PK"):
        fallback = None
        for rows in _sheets(data):
            table = _tidy(rows)
            if len(table) > 1 and any(len(guess(r, fields)) > 1 for r in table[:HEADER_WITHIN]):
                return table
            fallback = fallback or table
        return _enough(fallback or [])
    return read_text(_decode(data), fields)


def read_text(text, fields):
    return _enough(_tidy(_text_rows(text if isinstance(text, str) else "", fields)))


def _enough(table):
    if len(table) < 2:
        raise TableError("No table was found there. It needs a row of headings and at least one line under it.")
    return table


def guess(cells, fields):
    """{field: column} for a row that may be the headings. fields: {field: headings to look for, the likeliest first}."""
    names, out = [heading(c) for c in cells], {}
    for field, words in fields.items():
        found = [(words.index(n), i) for i, n in enumerate(names) if n in words and i not in out.values()]
        if found:
            out[field] = min(found)[1]
    return out


def columns(table, fields, was=None):
    """Where the headings are and which column is which. was: {field: heading} from last time, used when this file has all
    of those headings, once each; otherwise it is a guess. {"header", "columns": {field: column}, "known"}."""
    if was:
        for i, r in enumerate(table[:HEADER_WITHIN]):
            heads = [heading(c) for c in r]
            want = {f: heads.index(heading(h)) if heads.count(heading(h)) == 1 else None for f, h in was.items() if f in fields}
            if want and None not in want.values():
                return {"header": i, "columns": want, "known": True}
    guesses = [guess(r, fields) for r in table[:HEADER_WITHIN]]
    best = max(range(len(guesses)), key=lambda i: (len(guesses[i]), -i))
    return {"header": best, "columns": guesses[best], "known": False}

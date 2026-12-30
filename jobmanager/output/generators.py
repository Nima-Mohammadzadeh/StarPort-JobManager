"""
generators.py — everything that turns job numbers into encoding data
====================================================================
  • SGTIN-96 EPC encoding (one copy, used everywhere)
  • UPC-12 validation
  • Roll plan (serial / EPC range per roll)
  • Encoding database files (Data/*.xlsx)
  • Quality Control sheet (job folder root)
"""
from safe import inside
import os
import csv
import math
from html import escape

try:
    from openpyxl import Workbook
    from openpyxl.styles import Font, PatternFill, Alignment, Border, Side
    XLSX_AVAILABLE = True
except ImportError:          # pragma: no cover
    XLSX_AVAILABLE = False


# ── EPC ───────────────────────────────────────────────────────────────────────
# The filter value says what the tag is on (GS1 Tag Data Standard, SGTIN). It is 3 bits, so 0 to 7 is all of them.
EPC_FILTERS = {
    0: "all others",
    1: "item sold at checkout",
    2: "full case",
    3: "reserved by GS1",
    4: "inner pack",
    5: "reserved by GS1",
    6: "unit load (pallet)",
    7: "part inside an item",
}
DEFAULT_FILTER = 1


def epc_filter(value) -> int:
    """The filter value as a number, 1 when blank (every job made before there was a choice). ValueError if it isn't 0 to 7."""
    t = "" if value is None else str(value).strip()
    if not t:
        return DEFAULT_FILTER
    if t not in {str(k) for k in EPC_FILTERS}:
        raise ValueError("EPC filter value must be a number from 0 to 7")
    return int(t)


def filter_text(value) -> str:
    n = epc_filter(value)
    return f"{n} - {EPC_FILTERS[n]}"


def generate_epc(upc: str, serial: int, filter_value: int | None = None) -> str:
    """12-digit UPC or 14-digit GTIN + serial → 24-char hex SGTIN-96 (7-digit company prefix, partition 5).
    Filter 1 unless another is given. A GTIN's first digit goes in front of the item number."""
    gtin    = upc.zfill(14)
    company = int(gtin[1:8])
    item    = int(gtin[0] + gtin[8:13])
    bits = ("00110000" + format(epc_filter(filter_value), "03b") + "101"
            + format(company, "024b")
            + format(item,    "020b")
            + format(int(serial), "038b"))
    return format(int(bits, 2), "024X")


def decode_epc(epc_hex: str) -> dict:
    bits = format(int(epc_hex, 16), "096b")
    company = str(int(bits[14:38], 2)).zfill(7)
    item    = str(int(bits[38:58], 2)).zfill(6)
    body    = item[0] + company + item[1:]
    body    = body[2:] if body.startswith("00") else body          # a plain 12-digit UPC
    return {"upc": body + str(upc_check_digit(body)), "serial": int(bits[58:], 2), "filter": int(bits[8:11], 2)}


def upc_check_digit(body: str) -> int:
    """The check digit for a UPC's first 11 digits or a GTIN-14's first 13. It counts from the right."""
    d = [int(c) for c in reversed(body)]
    return (10 - ((sum(d[0::2]) * 3 + sum(d[1::2])) % 10)) % 10


def validate_upc(upc: str) -> dict:
    """{valid, error, corrected_upc?} for a 12-digit UPC or a 14-digit GTIN (case number). Includes an encode→decode
    round trip. A GTIN that is only a UPC with 00 in front is refused: one product must have one serial series."""
    upc = (upc or "").strip()
    if not upc:
        return {"valid": False, "error": "Enter a UPC"}
    if not (upc.isascii() and upc.isdigit()):
        return {"valid": False, "error": "UPC can only contain digits"}
    if len(upc) not in (12, 14):
        return {"valid": False, "error": f"UPC needs 12 digits, or 14 for a case GTIN ({len(upc)} entered)"}
    expected = upc_check_digit(upc[:-1])
    if expected != int(upc[-1]):
        fixed = upc[:-1] + str(expected)
        return {"valid": False, "corrected_upc": fixed,
                "error": f"Check digit should be {expected}. Did you mean {fixed}?"}
    if len(upc) == 14 and upc.startswith("00"):
        return {"valid": False, "corrected_upc": upc[2:],
                "error": f"This is UPC {upc[2:]} with 00 in front. Enter the 12 digits."}
    if decode_epc(generate_epc(upc, 1))["upc"] != upc:
        return {"valid": False, "error": "This UPC does not survive EPC encoding"}
    return {"valid": True, "error": None}


# ── Quantities ────────────────────────────────────────────────────────────────
def production_qty(quantity: int, overage_pct: float) -> int:
    if overage_pct and overage_pct > 0:
        return int(round(quantity * (1 + overage_pct / 100.0)))
    return int(quantity)


def roll_plan(upc: str, start_serial: int, total_qty: int, lpr: int, first_roll: int = 1,
              filter_value: int | None = None) -> list:
    """Split total_qty into rolls of lpr. Returns list of dicts. first_roll: number of the first roll
    (data added to a job continues the job's numbering)."""
    if not (upc and start_serial and total_qty and lpr and lpr > 0):
        return []
    rolls, cur, n, left = [], int(start_serial), int(first_roll), int(total_qty)
    while left > 0:
        q = min(lpr, left)
        rolls.append({
            "roll_number":  n,
            "quantity":     q,
            "serial_start": cur,
            "serial_end":   cur + q - 1,
            "epc_start":    generate_epc(upc, cur, filter_value),
            "epc_end":      generate_epc(upc, cur + q - 1, filter_value),
        })
        cur += q; left -= q; n += 1
    return rolls


def roll_plan_plain(total_qty: int, lpr: int, first_roll: int = 1) -> list:
    """Rolls by quantity only, for special jobs without a UPC / serials."""
    if not (total_qty and lpr and lpr > 0):
        return []
    rolls, n, left = [], int(first_roll), int(total_qty)
    while left > 0:
        q = min(lpr, left)
        rolls.append({"roll_number": n, "quantity": q, "serial_start": None, "serial_end": None,
                      "epc_start": None, "epc_end": None})
        left -= q; n += 1
    return rolls


def db_file_split(total_qty: int, qty_db: int | None) -> list:
    """Row counts per DB file. Blank/zero qty_db = one file with everything."""
    if not qty_db or qty_db <= 0 or qty_db >= total_qty:
        return [total_qty]
    return [min(qty_db, total_qty - i * qty_db) for i in range(math.ceil(total_qty / qty_db))]


# ── Encoding database files ───────────────────────────────────────────────────
def generate_db_files(job_dir: str, upc: str, start_serial: int,
                      total_qty: int, qty_db: int | None, tag: str = "",
                      filter_value: int | None = None) -> dict:
    data_dir = os.path.join(job_dir, "Data")
    os.makedirs(data_dir, exist_ok=True)
    split   = db_file_split(total_qty, qty_db)
    serial  = int(start_serial)
    files   = []
    for idx, rows in enumerate(split, start=1):
        records = []
        for _ in range(rows):
            records.append((serial, upc, generate_epc(upc, serial, filter_value)))
            serial += 1
        suffix = tag + (f"_DB{idx}" if len(split) > 1 else "")
        if XLSX_AVAILABLE:
            path = inside(data_dir, f"{upc}{suffix}.xlsx")
            _write_xlsx(path, records, f"DB{idx}" if len(split) > 1 else "Database")
        else:
            path = inside(data_dir, f"{upc}{suffix}.csv")
            with open(path, "w", newline="", encoding="utf-8") as fh:
                w = csv.writer(fh); w.writerow(["Serial #", "UPC", "EPC"]); w.writerows(records)
        files.append(path)
    return {"files": files, "file_count": len(files), "split": split,
            "start_serial": int(start_serial), "end_serial": serial - 1}


def _write_xlsx(path, records, sheet_title):
    wb = Workbook(write_only=False)
    ws = wb.active
    ws.title = sheet_title
    thin   = Side(style="thin", color="CBD5E0")
    border = Border(left=thin, right=thin, top=thin, bottom=thin)
    for col, (head, width) in enumerate(zip(["Serial #", "UPC", "EPC"], [14, 16, 28]), start=1):
        c = ws.cell(row=1, column=col, value=head)
        c.font = Font(bold=True, color="FFFFFF"); c.border = border
        c.fill = PatternFill("solid", fgColor="1F4E79")
        c.alignment = Alignment(horizontal="center")
        ws.column_dimensions[c.column_letter].width = width
    mono = Font(name="Courier New", size=10)
    for r, (serial, upc, epc) in enumerate(records, start=2):
        ws.cell(row=r, column=1, value=serial)
        ws.cell(row=r, column=2, value=upc)
        ws.cell(row=r, column=3, value=epc).font = mono
    ws.freeze_panes = "A2"
    wb.save(path)


# ── GO2 data sheet ────────────────────────────────────────────────────────────
# GO2 orders tag data without a UPC: EPC = "E2004" + 19 random hex digits (24 hex = 96 bits).
# Everything is written as plain values, never formulas. The old Excel sheet used
# RANDBETWEEN formulas (the numbers changed on every open) and a drag-filled Prefix column
# that counted up (E2004, E2005, ...) past row 100,000. Both are impossible here: the prefix
# is a constant, the random digits are drawn once, and every file is re-read and checked
# after it is written. A file that fails the check is deleted and the job is not created.
GO2_SHEET = "go2_rand"
GO2_PREFIX = "E2004"
GO2_RAND_LEN = 19
GO2_EPC_LEN = len(GO2_PREFIX) + GO2_RAND_LEN       # 24


def go2_random_epcs(count: int, exclude=()) -> list:
    """`count` unique EPCs: fixed prefix + uniformly random hex (not RANDBETWEEN-style)."""
    import secrets
    seen, out = set(exclude), []
    while len(out) < count:
        epc = GO2_PREFIX + format(secrets.randbits(4 * GO2_RAND_LEN), f"0{GO2_RAND_LEN}X")
        if epc not in seen:
            seen.add(epc); out.append(epc)
    return out


def read_go2_epcs(job_dir: str) -> set:
    """Every GO2 EPC already written under <job_dir>/Data, so added data can avoid repeating one."""
    out = set()
    data_dir = os.path.join(job_dir, "Data")
    if not (XLSX_AVAILABLE and os.path.isdir(data_dir)):
        return out
    from openpyxl import load_workbook
    for name in os.listdir(data_dir):
        if not name.lower().endswith(".xlsx") or name.startswith("~"):
            continue
        wb = load_workbook(os.path.join(data_dir, name), read_only=True)
        try:
            for ws in wb.worksheets:
                for row in ws.iter_rows(values_only=True):
                    for v in row:
                        if isinstance(v, str) and len(v) == 24 and v.startswith(GO2_PREFIX):
                            out.add(v.upper())
        finally:
            wb.close()
    return out


def go2_file_names(label: str, parts: int) -> list:
    base = _safe_name(label) or "GO2"
    return [f"{base}_DB{i}_Serials.xlsx" if parts > 1 else f"{base}_Serials.xlsx"
            for i in range(1, parts + 1)]


def generate_go2_files(job_dir: str, label: str, total_qty: int, qty_db: int | None, exclude=()) -> dict:
    """Write the GO2 data sheet(s) into <job_dir>/Data and verify each one."""
    if not XLSX_AVAILABLE:
        raise RuntimeError("openpyxl is needed to write the GO2 data sheet")
    total_qty = int(total_qty)
    data_dir = os.path.join(job_dir, "Data")
    os.makedirs(data_dir, exist_ok=True)
    split = db_file_split(total_qty, qty_db)
    epcs = go2_random_epcs(total_qty, exclude=exclude)
    files, pos = [], 0
    try:
        for idx, (rows, name) in enumerate(zip(split, go2_file_names(label, len(split))), start=1):
            path = os.path.join(data_dir, name)
            files.append(path)
            _write_go2_xlsx(path, epcs[pos:pos + rows], f"DB{idx}" if len(split) > 1 else "Data")
            pos += rows
            verify_go2_file(path, rows)
    except Exception:
        for p in files:
            try: os.remove(p)
            except OSError: pass
        raise
    return {"files": files, "file_count": len(files), "split": split}


def _write_go2_xlsx(path, epcs, sheet_title):
    wb = Workbook(write_only=True)
    ws = wb.create_sheet(sheet_title)
    ws.append(["Prefix", "Random Gen", "EPC"])
    for epc in epcs:
        ws.append([GO2_PREFIX, epc[len(GO2_PREFIX):], epc])
    wb.save(path)


def verify_go2_file(path: str, expected_rows: int) -> None:
    """Re-open a written GO2 sheet and check every row. Raises ValueError on any problem."""
    import re
    from openpyxl import load_workbook
    wb = load_workbook(path, read_only=True)
    try:
        rows = list(wb.active.iter_rows(min_row=2, values_only=True))
    finally:
        wb.close()
    name = os.path.basename(path)
    if len(rows) != expected_rows:
        raise ValueError(f"{name}: expected {expected_rows:,} rows, found {len(rows):,}")
    hexre, seen = re.compile(r"[0-9A-F]+"), set()
    for i, (prefix, rnd, epc) in enumerate((r[:3] for r in rows), start=2):
        if (prefix != GO2_PREFIX or not isinstance(rnd, str) or len(rnd) != GO2_RAND_LEN
                or epc != prefix + rnd or len(epc) != GO2_EPC_LEN or not hexre.fullmatch(epc)):
            raise ValueError(f"{name}: row {i} has a bad prefix or EPC ({prefix!r}, {epc!r})")
        if epc in seen:
            raise ValueError(f"{name}: row {i} repeats an EPC")
        seen.add(epc)


# ── CDO data sheet ────────────────────────────────────────────────────────────
# CDO orders a sheet that counts up in one running series: Serial (decimal) and EPC = the
# serial as 8 hex digits, the same as the Excel formula =DEC2HEX(serial, 8). The numbers come
# from sheet_serials.py, which never hands the same one out twice. Written as plain values.
CDO_SHEET = "cdo_seq"
CDO_EPC_LEN = 8


def cdo_epc(serial: int) -> str:
    return format(int(serial), f"0{CDO_EPC_LEN}X")


# Venture Research orders a sheet that also counts up in one running series, but its columns are
# Prefix | Serial | EPC: a fixed 14-hex-digit prefix, the serial as 10 decimal digits (leading zeros),
# and EPC = prefix + serial (the old sheet's =A&B formula, written here as values). The last sheet
# we ran ended at serial 0000380020, so the series continues at 380021 (see sheet_serials.py).
VENTURE_SHEET = "venture_seq"
VENTURE_PREFIX = "34083328448A2E"
VENTURE_SERIAL_LEN = 10


def venture_serial(serial: int) -> str:
    return str(int(serial)).zfill(VENTURE_SERIAL_LEN)


def venture_epc(serial: int) -> str:
    return VENTURE_PREFIX + venture_serial(serial)


# Excelta Corporation orders a sheet with five columns: leading | filler | serial | barcode hr | rfid & barcode.
# Their proof (one row) was serial 00015034: leading 2853, filler "-0000-0000-0000-", serial as 8 digits,
# "barcode hr" = leading + filler + first 4 and last 4 serial digits joined by "-"
#     (=A&B&LEFT(C,4)&"-"&RIGHT(C,4)  ->  2853-0000-0000-0000-0001-5034)
# "rfid & barcode" = leading + 12 zeros + serial (=A&"000000000000"&C -> 285300000000000000015034, 24 chars).
# The old sheet's formulas are written here as plain values.
EXCELTA_SHEET = "excelta_seq"
EXCELTA_LEADING = 2853
EXCELTA_FILLER = "-0000-0000-0000-"
EXCELTA_SERIAL_LEN = 8


def excelta_serial(serial: int) -> str:
    return str(int(serial)).zfill(EXCELTA_SERIAL_LEN)


def excelta_epc(serial: int) -> str:
    return f"{EXCELTA_LEADING}{'0' * 12}{excelta_serial(serial)}"


def excelta_row(serial: int) -> list:
    s = excelta_serial(serial)
    return [EXCELTA_LEADING, EXCELTA_FILLER, s, f"{EXCELTA_LEADING}{EXCELTA_FILLER}{s[:4]}-{s[-4:]}", excelta_epc(serial)]


# What each sequential sheet writes: its header, one row for a serial, and the roll EPC for a serial.
SEQ_FORMATS = {
    CDO_SHEET: {"header": ["Serial", "EPC"], "row": lambda n: [n, cdo_epc(n)], "epc": cdo_epc},
    VENTURE_SHEET: {"header": ["Prefix", "Serial", "EPC"],
                    "row": lambda n: [VENTURE_PREFIX, venture_serial(n), venture_epc(n)], "epc": venture_epc},
    EXCELTA_SHEET: {"header": ["leading", "filler", "serial", "barcode hr", "rfid & barcode"],
                    "row": excelta_row, "epc": excelta_epc},
}


def _write_seq_xlsx(sheet, path, start, rows, sheet_title):
    fmt = SEQ_FORMATS[sheet]
    wb = Workbook(write_only=True)
    ws = wb.create_sheet(sheet_title)
    ws.append(fmt["header"])
    for n in range(start, start + rows):
        ws.append(fmt["row"](n))
    wb.save(path)


def _generate_seq_files(sheet, verify, job_dir, label, start_serial, total_qty, qty_db) -> dict:
    """Write the sequential data sheet(s) for serials start..start+total-1 into <job_dir>/Data and verify each."""
    if not XLSX_AVAILABLE:
        raise RuntimeError("openpyxl is needed to write the data sheet")
    total_qty, serial = int(total_qty), int(start_serial)
    data_dir = os.path.join(job_dir, "Data")
    os.makedirs(data_dir, exist_ok=True)
    split = db_file_split(total_qty, qty_db)
    files = []
    try:
        for idx, (rows, name) in enumerate(zip(split, go2_file_names(label, len(split))), start=1):
            path = os.path.join(data_dir, name)
            files.append(path)
            _write_seq_xlsx(sheet, path, serial, rows, f"DB{idx}" if len(split) > 1 else "Sheet1")
            verify(path, serial, rows)
            serial += rows
    except Exception:
        for p in files:
            try: os.remove(p)
            except OSError: pass
        raise
    return {"files": files, "file_count": len(files), "split": split,
            "start_serial": int(start_serial), "end_serial": serial - 1}


def _verify_seq_file(sheet, path: str, start_serial: int, expected_rows: int) -> None:
    """Re-open a written sequential sheet and check every row. Raises ValueError on any problem."""
    from openpyxl import load_workbook
    fmt = SEQ_FORMATS[sheet]
    wb = load_workbook(path, read_only=True)
    try:
        rows = list(wb.active.iter_rows(min_row=2, values_only=True))
    finally:
        wb.close()
    name = os.path.basename(path)
    if len(rows) != expected_rows:
        raise ValueError(f"{name}: expected {expected_rows:,} rows, found {len(rows):,}")
    for i, r in enumerate(rows):
        want = int(start_serial) + i
        if list(r[:len(fmt["header"])]) != fmt["row"](want):
            raise ValueError(f"{name}: row {i + 2} should be {fmt['row'](want)}, found {list(r)}")


def generate_cdo_files(job_dir: str, label: str, start_serial: int, total_qty: int, qty_db: int | None) -> dict:
    return _generate_seq_files(CDO_SHEET, lambda *a: verify_cdo_file(*a), job_dir, label, start_serial, total_qty, qty_db)


def verify_cdo_file(path: str, start_serial: int, expected_rows: int) -> None:
    _verify_seq_file(CDO_SHEET, path, start_serial, expected_rows)


def generate_seq_files(sheet: str, job_dir: str, label: str, start_serial: int, total_qty: int, qty_db) -> dict:
    """Any sequential data sheet (CDO, Venture Research, Excelta), written and verified."""
    return _generate_seq_files(sheet, lambda *a: _verify_seq_file(sheet, *a), job_dir, label, start_serial, total_qty, qty_db)


# Limits for a data sheet job, so one request can't tie the PC up writing files nobody can open.
SHEET_MAX_LABELS = 20_000_000          # one job
EXCEL_MAX_DATA_ROWS = 1_048_575        # Excel holds 1,048,576 rows per sheet, one of them the header


def sheet_size_error(total_qty: int, qty_db) -> str | None:
    """Why a data sheet of this size can't be written, or None if it can."""
    if total_qty > SHEET_MAX_LABELS:
        return f"A data sheet job can have at most {SHEET_MAX_LABELS:,} labels (this one has {total_qty:,})."
    biggest = max(db_file_split(total_qty, qty_db))
    if biggest > EXCEL_MAX_DATA_ROWS:
        return (f"One data file would hold {biggest:,} rows, more than Excel can open ({EXCEL_MAX_DATA_ROWS:,}). "
                "Set Qty per DB file to split it into several files.")
    return None


# ── Customer data sheets (which sheet belongs to which customer) ─────────────
# Typing the customer in New job picks the matching sheet; the server refuses a sheet for
# any other customer. Add a sheet here (and generate/verify it above) to add a customer.
DATA_SHEETS = {
    GO2_SHEET: {"customer": "GO2", "label": "GO2: random EPC (E2004 + 19 random hex)",
                "detail": "GO2 random EPC (E2004…)", "sequential": False,
                "epc_note": ""},
    CDO_SHEET: {"customer": "CDO", "label": "CDO: serial + 8-digit hex EPC, counts up, never repeats",
                "detail": "CDO sequential serial + 8-digit hex EPC", "sequential": True,
                "epc_note": "EPC = 8 hex digits"},
    VENTURE_SHEET: {"customer": "Venture Research", "label": "Venture Research: prefix + 10-digit serial, counts up, never repeats",
                    "detail": "Venture Research sequential prefix + 10-digit serial", "sequential": True,
                    "epc_note": f"Prefix {VENTURE_PREFIX} + 10-digit serial"},
    EXCELTA_SHEET: {"customer": "Excelta Corporation", "label": "Excelta Corporation: 8-digit serial, barcode + RFID columns, counts up, never repeats",
                    "detail": "Excelta Corporation sequential 8-digit serial", "sequential": True,
                    "epc_note": "8-digit serial, barcode text and RFID EPC from it"},
}
SEQ_SHEET_KEYS = SEQ_FORMATS.keys()       # data sheets that count up in one running series (a live view: sheets
                                          # set up in Tools join it when they are saved, see custom_sheets.py)


def sheet_columns(sheet, serial, last) -> list:
    """What a data sheet writes in each column, for people: its header, how it is filled and its value for `serial`.
    A column that is the same for the serials `serial`, the next one and `last` (the largest) is fixed text."""
    fmt = SEQ_FORMATS.get(sheet)
    if not fmt:                                     # GO2: random, there is no next number to show
        return []
    now, later = fmt["row"](serial), [fmt["row"](serial + 1), fmt["row"](last)]
    epc = fmt["epc"](serial)
    return [{"header": h, "value": str(v),
             "kind": "fixed" if all(r[i] == v for r in later) else "epc" if str(v) == epc else "counts"}
            for i, (h, v) in enumerate(zip(fmt["header"], now))]


def sheet_customer(name):
    """Canonical customer name ("GO2", "CDO") for a name typed in any capitalization, else None."""
    k = sheet_for_customer(name)
    return DATA_SHEETS[k]["customer"] if k else None


def sheet_for_customer(name):
    n = (name or "").strip().lower()
    return next((k for k, c in list(DATA_SHEETS.items()) if c["customer"].lower() == n and not c.get("retired")), None)


def roll_plan_seq(start_serial: int, total_qty: int, lpr: int, first_roll: int = 1, sheet: str = CDO_SHEET) -> list:
    """Rolls for a sequential data sheet: a serial range and 8-hex EPC range per roll."""
    if not (start_serial and total_qty and lpr and lpr > 0):
        return []
    epc = SEQ_FORMATS[sheet]["epc"]
    rolls, cur, n, left = [], int(start_serial), int(first_roll), int(total_qty)
    while left > 0:
        q = min(lpr, left)
        rolls.append({"roll_number": n, "quantity": q, "serial_start": cur, "serial_end": cur + q - 1,
                      "epc_start": epc(cur), "epc_end": epc(cur + q - 1)})
        cur += q; left -= q; n += 1
    return rolls


# ── Quality Control sheet ─────────────────────────────────────────────────────
# Same layout as the original QC sheet the floor already uses. The only addition:
# a blank write-in area under each roll for the rewinders. If that space would push
# the printout past QC_MAX_PAGES sheets, the sheet is printed without it.
QC_MAX_PAGES = 4

# Rolls per letter sheet, measured from Chrome's print output (0.5in margins).
# With write-in space: 4 on the first sheet (title + job info), 8 per sheet after.
_QC_FIT = {True: (4, 8), False: (13, 26)}


def _safe_name(s: str) -> str:
    for ch in '\\/:*?"<>|':
        s = s.replace(ch, "-")
    return s.strip()


_WIN_DEVICES = {"con", "prn", "aux", "nul", *(f"com{i}" for i in range(1, 10)), *(f"lpt{i}" for i in range(1, 10))}
FOLDER_NAME_MAX = 100


def safe_folder_name(s: str) -> str:
    """One folder name that can never be a path step: no separators, no "." / ".." / "...", no
    trailing dots or spaces, no control characters, no Windows device names (CON, NUL, ...), and
    not so long that the job path passes the Windows limit."""
    s = "".join(ch for ch in _safe_name(str(s or "")) if ch >= " ")
    s = s.rstrip(". ")[:FOLDER_NAME_MAX].rstrip(". ")
    if not s:
        return "_"
    if s.split(".")[0].strip().lower() in _WIN_DEVICES:
        s = "_" + s
    return s


def qc_page_estimate(n_rolls: int, write_in: bool) -> int:
    first, later = _QC_FIT[write_in]
    if n_rolls <= first:
        return 1
    return 1 + -(-(n_rolls - first) // later)


def sheet_css(extra="", print_extra="") -> str:
    """The look of the Quality Control sheet, shared with the packing list."""
    return f"""* {{ margin: 0; padding: 0; box-sizing: border-box; }}
body {{
    font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, Arial, sans-serif;
    font-size: 12pt; line-height: 1.4; color: #333; background: white;
}}
.qc-sheet {{ width: 100%; max-width: none; margin: 0 auto; padding: 0.3in; background: white; }}
.header {{
    text-align: center; margin-bottom: 0.1in;
    border-bottom: 3px solid #333; padding-bottom: 0.1in;
}}
.header h1 {{ font-size: 24pt; font-weight: bold; color: #333; margin-bottom: 0.1in; }}
.job-info-section, .roll-tracking-section {{ margin-bottom: 0.3in; }}
h2 {{
    font-size: 16pt; font-weight: bold; color: #333;
    margin-bottom: 0.15in; border-bottom: 1px solid #ccc; padding-bottom: 0.05in;
}}
.info-grid {{
    display: grid; grid-template-columns: 1fr 1fr 1fr;
    gap: 0.1in; margin-bottom: 0.2in;
}}
.info-item {{ display: flex; padding: 0.05in 0; }}
.label {{ font-weight: bold; width: 1.5in; flex-shrink: 0; }}
.value {{ border-bottom: 1px dotted #999; flex-grow: 1; min-height: 1.2em; }}
.roll-table {{
    width: 100%; border-collapse: collapse;
    font-size: 11pt; margin-bottom: 0.2in;
}}
.roll-table th, .roll-table td {{
    border: 1px solid #333; padding: 0.08in;
    text-align: center; vertical-align: middle;
}}
.roll-table th {{ background-color: #f5f5f5; font-weight: bold; font-size: 10pt; }}
.roll-number {{ font-weight: bold; background-color: #fafafa; }}
.serial-range {{ font-family: 'Courier New', monospace; font-size: 10pt; }}
.epc {{ font-family: 'Courier New', monospace; font-size: 9pt; }}{extra}
@page {{ size: letter; margin: 0.5in; }}
@media print {{
    body {{ font-size: 11pt; }}
    .qc-sheet {{ max-width: none; margin: 0; padding: 0; }}
    .header h1 {{ font-size: 20pt; }}
    h2 {{ font-size: 14pt; }}
    .roll-table {{ font-size: 10pt; }}
    .roll-table th {{ font-size: 9pt; }}{print_extra}
}}
"""


def qc_html(job: dict, rolls: list, auto_print: bool = False) -> tuple[str, bool]:
    """Returns (html, has_write_in_space)."""
    base  = int(job.get("quantity") or 0)
    total = production_qty(base, float(job.get("overage_pct") or 0))
    added_qty = sum(int(a.get("quantity") or 0) for a in (job.get("additions") or []))
    total += added_qty
    write_in = bool(rolls) and qc_page_estimate(len(rolls), True) <= QC_MAX_PAGES
    e = lambda v: escape(str(v or ""))

    info_items = [
        ("Customer",         job.get("customer")),
        ("Job Ticket #:",    job.get("job_ticket")),
        ("PO #:",            job.get("po_number")),
        ("Item code:",       job.get("part_number")),
        ("Item:",            job.get("title")),
        ("Due Date:",        job.get("due_date")),
        ("UPC Number:",      job.get("upc")),
        ("Inlay Type:",      job.get("inlay_type")),
        ("Label Size:",      job.get("label_size")),
        ("Base Quantity:",   f"{base:,}"),
        ("Total Quantity:",  f"{total:,}" + (f" (incl. {added_qty:,} added)" if added_qty else "")),
        ("Labels Per Roll:", f"{int(job.get('lpr') or 0):,}"),
    ]
    if job.get("upc") and epc_filter(job.get("epc_filter")) != DEFAULT_FILTER:
        info_items.append(("EPC Filter:", filter_text(job["epc_filter"])))
    info_html = "".join(
        f'<div class="info-item"><span class="label">{e(k)}</span> <span class="value">{e(v)}</span></div>\n'
        for k, v in info_items)

    rows = ""
    for r in rolls:
        row = f"""
<tr>
  <td class="roll-number">{r['roll_number']}{' <small>(added)</small>' if r.get('addition_id') else ''}</td>
  <td class="quantity">{r['quantity']:,}</td>
  <td class="serial-range">{f"{r['serial_start']:,} - {r['serial_end']:,}" if r.get('serial_start') else ""}</td>
  <td class="epc">{e((r.get('epc_start') or '')[-5:])}</td>
  <td class="epc">{e((r.get('epc_end') or '')[-5:])}</td>
</tr>"""
        if write_in:
            row += """
<tr class="write-in"><td colspan="5"><div class="lines"><span></span><span></span><span></span></div></td></tr>"""
            rows += f"\n<tbody class=\"roll\">{row}\n</tbody>"
        else:
            rows += row
    body = rows if write_in else f"\n      <tbody>{rows}\n      </tbody>"

    extra_css = ""
    if write_in:
        extra_css = """
/* write-in space under each roll for the rewinders */
.roll-table tr.write-in td { padding: 0.04in 0.12in 0.06in; border-top: none; text-align: left; }
.roll-table tbody.roll tr:first-child td { border-bottom: 1px solid #bbb; }
.write-in .lines span { display: block; height: 0.22in; border-bottom: 1px dotted #aaa; }
.roll-table tbody.roll { break-inside: avoid; page-break-inside: avoid; }"""
    # The original sheet kept the whole table on one page, which pushed longer tables
    # to page 2 and left page 1 mostly blank. Rows still never split across pages.
    section_avoid = "\n    .roll-table tr { break-inside: avoid; page-break-inside: avoid; }"
    printer = ("\n<script>window.addEventListener('load',()=>setTimeout(()=>window.print(),300));</script>"
               if auto_print else "")

    html = f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width, initial-scale=1.0">
<title>Quality Control Sheet - {e(job.get('customer'))} - {e(job.get('job_ticket') or job.get('job_number'))}</title>
<style>
{sheet_css(extra_css, section_avoid)}</style>
</head>
<body>
<div class="qc-sheet">

  <div class="header">
    <h1>QUALITY CONTROL</h1>
  </div>

  <div class="job-info-section">
    <h2>Job Information</h2>
    <div class="info-grid">
{info_html}    </div>
  </div>

  <div class="roll-tracking-section">
    <h2>Roll Tracking &amp; Quality Control</h2>
    <table class="roll-table">
      <thead>
        <tr>
          <th>Roll #</th>
          <th>Quantity</th>
          <th>Serial Range</th>
          <th>Start EPC</th>
          <th>End EPC</th>
        </tr>
      </thead>{body}
    </table>
  </div>

</div>{printer}
</body>
</html>"""
    return html, write_in


def qc_html_many(sheets: list, auto_print: bool = False) -> str:
    """The sheets of several jobs as one page to print, each starting on a new sheet of paper.
    sheets is [(job, rolls), ...] with at least one job."""
    pages = [qc_html(job, rolls) for job, rolls in sheets]
    # A sheet with write-in space has every style the others have, plus its own.
    head = next((html for html, write_in in pages if write_in), pages[0][0]).partition("<body>")[0]
    before, _, rest = head.partition("<title>")
    head = f"{before}<title>Quality Control Sheets - {len(pages)} jobs</title>{rest.partition('</title>')[2]}"
    head = head.replace("</style>", ".qc-sheet + .qc-sheet { break-before: page; page-break-before: always; }\n</style>", 1)
    bodies = "".join(html.partition("<body>")[2].rpartition("</body>")[0] for html, _ in pages)
    printer = ("<script>window.addEventListener('load',()=>setTimeout(()=>window.print(),300));</script>\n" if auto_print else "")
    return f"{head}<body>{bodies}{printer}</body>\n</html>"


def qc_file_name(job: dict) -> str:
    parts = [job.get("customer"), job.get("part_number") or job.get("job_ticket"),
             job.get("po_clean") or job.get("job_number")]
    return _safe_name("-".join(str(p) for p in parts if p) + "-QualityControl.html")


def generate_qc_sheet(job_dir: str, job: dict, rolls: list) -> dict:
    """Printable QC / roll tracking sheet saved to the job folder root."""
    try:
        html, write_in = qc_html(job, rolls)
        path = os.path.join(job_dir, qc_file_name(job))
        with open(path, "w", encoding="utf-8") as fh:
            fh.write(html)
        return {"success": True, "path": path, "write_in": write_in, "error": None}
    except Exception as e:
        return {"success": False, "path": None, "error": str(e)}

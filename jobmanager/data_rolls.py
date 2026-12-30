"""
data_rolls.py — build a job's roll tracker from the data file the encoders will load
====================================================================================
The roll tracker normally comes from the numbers the app handed out. When the data comes
from somewhere else (the customer sends the file, or it was made by hand) the plan can be off.
This reads the actual file(s) in the job's Data folder, cuts the rows into rolls of
"labels per roll", and takes each roll's first and last EPC (and serial, when the file has
one) straight from the rows, so the tracker matches what will really be encoded.

Nothing here writes to the database; app.py does that after the person confirms.
"""
import csv
import io
import os
import re

from openpyxl import load_workbook

DATA_EXTS = (".xlsx", ".xlsm", ".csv", ".txt")
_HEX = re.compile(r"[0-9A-Fa-f]{8,}")
_ADD = re.compile(r"_ADD(\d+)", re.I)


class DataFileError(ValueError):
    pass


def _cell(v):
    if v is None:
        return ""
    if isinstance(v, float) and v.is_integer():
        v = int(v)
    return str(v).strip()


def iter_rows(path, raw=None):
    """Every row of the file's first sheet as text, header first. Fully blank rows are skipped.
    raw: the file's bytes, when they are already read; path then only says what kind of file it is."""
    ext = os.path.splitext(path)[1].lower()
    if ext in (".xlsx", ".xlsm"):
        wb = load_workbook(path if raw is None else io.BytesIO(raw), read_only=True, data_only=True)
        try:
            ws = wb.worksheets[0]
            ws.reset_dimensions()       # some programs write a wrong sheet size, and rows past it would be left out
            for row in ws.iter_rows(values_only=True):
                vals = [_cell(v) for v in row]
                if any(vals):
                    yield vals
        finally:
            wb.close()
    elif ext in (".csv", ".txt"):
        with io.TextIOWrapper(open(path, "rb") if raw is None else io.BytesIO(raw), encoding="utf-8-sig", newline="") as fh:
            sample = fh.read(4096)
            fh.seek(0)
            try:
                dialect = csv.Sniffer().sniff(sample, delimiters=",\t;|")
            except csv.Error:
                dialect = csv.excel
            for row in csv.reader(fh, dialect):
                vals = [_cell(v) for v in row]
                if any(vals):
                    yield vals
    else:
        raise DataFileError(f"{os.path.basename(path)}: only Excel (.xlsx) and CSV files can be read.")


def sort_key(name):
    """Original files first, then _ADD1, _ADD2...; within each, DB1, DB2... in number order."""
    m = _ADD.search(name)
    parts = re.split(r"(\d+)", name.lower())
    return (int(m.group(1)) if m else 0, [int(p) if p.isdigit() else p for p in parts])


def list_files(job_dir) -> list:
    d = os.path.join(job_dir or "", "Data")
    if not os.path.isdir(d):
        return []
    names = [n for n in os.listdir(d) if n.lower().endswith(DATA_EXTS) and not n.startswith(("~", "."))]
    return sorted(names, key=sort_key)


def peek(path, rows=3) -> dict:
    """Header and the first few rows, for picking columns."""
    it = iter_rows(path)
    header = next(it, None)
    if header is None:
        raise DataFileError(f"{os.path.basename(path)} is empty.")
    sample = []
    for r in it:
        sample.append(r)
        if len(sample) >= rows:
            break
    return {"header": header, "sample": sample}


def guess_columns(header, sample, epc_header=None) -> dict:
    """Which column holds the EPC, and which the serial (None when there isn't one)."""
    low = [h.lower() for h in header]
    epc = None
    if epc_header and epc_header.lower() in low:
        epc = low.index(epc_header.lower())
    if epc is None:
        epc = next((i for i, h in enumerate(low) if "epc" in h), None)
    if epc is None:
        epc = next((i for i, h in enumerate(low) if "rfid" in h), None)
    if epc is None:      # the widest all-hex column in the sample
        best = 0
        for i in range(len(header)):
            vals = [r[i] if i < len(r) else "" for r in sample]
            if vals and all(_HEX.fullmatch(v) for v in vals) and len(vals[0]) > best:
                epc, best = i, len(vals[0])
    serial = next((i for i, h in enumerate(low) if "serial" in h and i != epc), None)
    return {"epc": epc, "serial": serial}


def plan(paths, epc_col, serial_col, lpr, first_roll=1) -> dict:
    """Cut the rows of `paths` (in order) into rolls of `lpr`. Each file's first row is its header.
    Returns {rolls, rows, files, duplicates, blank_epc, serial_numeric}."""
    lpr = int(lpr or 0)
    if lpr <= 0:
        raise DataFileError("Labels per roll is needed to cut the data into rolls.")
    rolls, cur, seen = [], None, set()
    dup = blank = total = 0
    serial_numeric = serial_col is not None
    per_file = []

    def close():
        if cur and cur["quantity"]:
            rolls.append(cur)

    for path in paths:
        it = iter_rows(path)
        header = next(it, None)
        n_file = 0
        if header is None:
            per_file.append({"file": os.path.basename(path), "rows": 0})
            continue
        if epc_col >= len(header):
            raise DataFileError(f"{os.path.basename(path)} has no column {epc_col + 1}. "
                                "Files built together must have the same columns.")
        for row in it:
            epc = row[epc_col] if epc_col < len(row) else ""
            ser = row[serial_col] if serial_col is not None and serial_col < len(row) else ""
            if not epc:
                blank += 1
            elif epc.upper() in seen:
                dup += 1
            else:
                seen.add(epc.upper())
            if serial_numeric and not ser.isdigit():
                serial_numeric = False
            if cur is None or cur["quantity"] >= lpr:
                close()
                cur = {"roll_number": first_roll + len(rolls), "quantity": 0, "epc_start": epc,
                       "_ser_start": ser, "file": os.path.basename(path)}
            cur["quantity"] += 1
            cur["epc_end"] = epc
            cur["_ser_end"] = ser
            total += 1
            n_file += 1
        per_file.append({"file": os.path.basename(path), "rows": n_file})
    close()
    for r in rolls:
        a, b = r.pop("_ser_start"), r.pop("_ser_end")
        r["serial_start"] = int(a) if serial_numeric and a else None
        r["serial_end"] = int(b) if serial_numeric and b else None
    if not total:
        raise DataFileError("The file has a header but no rows of data.")
    return {"rolls": rolls, "rows": total, "files": per_file, "duplicates": dup,
            "blank_epc": blank, "serial_numeric": serial_numeric}

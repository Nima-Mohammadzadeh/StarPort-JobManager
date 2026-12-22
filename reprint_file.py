"""
reprint_file.py — a new data file holding only the labels marked for reprint
============================================================================
Finds each label by its full EPC in the job's Data files and copies those rows, values
unchanged and in label order, into <job>/Reprints. A row that was not marked would put a
duplicate EPC on a real label, so each file is read back and checked before it gets its name.

No database access; the Data files are only read.
"""
import csv
import itertools
import os
import uuid
from contextlib import closing

from openpyxl import Workbook, load_workbook

import data_rolls

EXCEL_EXTS = (".xlsx", ".xlsm")
MAX_ROLLS_LISTED = 8
_BOM = b"\xef\xbb\xbf"


class ReprintFileError(Exception):
    """Its text is shown to people."""


def _trimmed(cells):
    """Cell values as trimmed text, without trailing blank columns: what "the same row" means."""
    out = [data_rolls._cell(v) for v in cells]
    while out and not out[-1]:
        out.pop()
    return tuple(out)


def _key(epc):
    return data_rolls._cell(epc).upper()


def _delimiter(header_line):
    """The separator that cuts the header line into the most columns (comma on a tie)."""
    return max(",\t;|", key=lambda d: len(next(csv.reader([header_line], delimiter=d), [])))


def _raw_rows(path, info):
    """Every non-blank row of the first sheet with its values as stored, header first.
    `info` receives what a copy needs: the sheet's title, or the delimiter and byte order mark."""
    if path.lower().endswith(EXCEL_EXTS):
        wb = load_workbook(path, read_only=True, data_only=True)
        try:
            ws = wb.worksheets[0]
            ws.reset_dimensions()       # some programs store a wrong sheet size, which would cut off columns
            info["title"] = ws.title
            for row in ws.iter_rows(values_only=True):
                if any(v not in (None, "") for v in row):
                    yield list(row)
        finally:
            wb.close()
    else:
        with open(path, "rb") as fh:
            info["bom"] = fh.read(len(_BOM)) == _BOM
        with open(path, "r", encoding="utf-8-sig", newline="") as fh:
            info["delimiter"] = _delimiter(next((line for line in fh if line.strip()), ""))
            fh.seek(0)
            for row in csv.reader(fh, delimiter=info["delimiter"]):
                if any(v.strip() for v in row):
                    yield row


def _find_in_file(path, wanted, found):
    """{EPC: row} for the wanted labels this file holds that `found` does not have yet.
    Raises when a row differs from another one for the same label."""
    name, new, info = os.path.basename(path), {}, {}
    with closing(_raw_rows(path, info)) as rows:
        header = next(rows, None)
        if header is None:
            return new
        sample = list(itertools.islice(rows, 3))
        text = lambda r: [data_rolls._cell(v) for v in r]
        col = data_rolls.guess_columns(text(header), [text(r) for r in sample], "EPC")["epc"]
        if col is None:
            return new
        columns = _trimmed(header)
        for row in itertools.chain(sample, rows):
            epc = _key(row[col]) if col < len(row) else ""
            if epc not in wanted:
                continue
            same = (columns, _trimmed(row))
            other = found.get(epc) or new.get(epc)
            if other is None:
                new[epc] = {"same": same, "header": header, "row": row, "col": col, "file": name, "info": info}
            elif other["same"] != same:
                where = f"{name}" if other["file"] == name else f"{other['file']} and {name}"
                raise ReprintFileError(f"Label …{epc[-5:]} has two different rows in {where}. "
                                       "Fix the Data folder, then Retry.")
    return new


def _find(job_dir, wanted):
    """{EPC: row} for every wanted label, from all the files in the job's Data folder."""
    data_dir = os.path.join(job_dir, "Data")
    try:
        if not os.path.isdir(data_dir):
            raise ReprintFileError(f"Can't open the job's Data folder: {data_dir}")
        names = data_rolls.list_files(job_dir)
    except OSError as e:
        raise ReprintFileError(f"Can't open the job's Data folder: {data_dir} ({e.strerror})") from e
    found, unreadable = {}, []
    for name in names:
        try:
            found.update(_find_in_file(os.path.join(data_dir, name), wanted, found))
        except ReprintFileError:
            raise
        except Exception:        # damaged, locked or not text: only matters if a label is then missing
            unreadable.append(name)
    missing = [e for e in wanted if e not in found]
    if missing:
        ends = ", ".join("…" + e[-5:] for e in missing[:5]) + (" and more" if len(missing) > 5 else "")
        msg = f"{len(missing)} of {len(wanted)} labels not found in the Data folder: {ends}."
        if unreadable:
            msg += f" Could not read: {', '.join(unreadable)}."
        raise ReprintFileError(msg)
    return found


def _write_xlsx(path, header, rows, title):
    wb = Workbook()
    ws = wb.active
    ws.title = title or "Reprint"
    for r, row in enumerate([header, *rows], start=1):
        for c, value in enumerate(row, start=1):
            cell = ws.cell(row=r, column=c, value=value)
            if isinstance(value, str):
                cell.data_type = "s"            # text that starts with "=" is not a formula
    wb.save(path)


def _write_text(path, header, rows, delimiter, bom):
    with open(path, "w", newline="", encoding="utf-8-sig" if bom else "utf-8") as fh:
        w = csv.writer(fh, delimiter=delimiter)
        for row in [header, *rows]:
            w.writerow([data_rolls._cell(v) if isinstance(v, float) else v for v in row])


def _stem(seq, rolls):
    nums = sorted(set(rolls))
    if len(nums) > MAX_ROLLS_LISTED:
        which = f"{nums[0]} to {nums[-1]}"
    else:
        which = ", ".join(str(n) for n in nums)
    return f"Reprint {seq} - rolls {which}"


def _write_checked(path, epcs, items):
    """Write one group of rows to `path`, read it back and compare its EPCs with `epcs`."""
    first = items[0]
    header, rows, info = first["header"], [i["row"] for i in items], first["info"]
    if path.lower().endswith(EXCEL_EXTS):
        _write_xlsx(path, header, rows, info.get("title"))
    else:
        _write_text(path, header, rows, info["delimiter"], info["bom"])
    with closing(_raw_rows(path, {})) as back:
        next(back, None)
        col = first["col"]
        if [_key(r[col]) if col < len(r) else "" for r in back] != epcs:
            raise ValueError("the labels read back are not the marked ones")


def build(job_dir: str, seq: int, epcs: list, rolls: list) -> list:
    """Write the reprint file(s) for `epcs` (in label order) and return their full paths.
    Labels whose files have different columns go to separate files."""
    wanted = [_key(e) for e in epcs]
    if not wanted or not all(wanted):
        raise ReprintFileError("There are no labels to reprint, or one has no EPC.")
    wanted = dict.fromkeys(wanted)                      # in order, each label once
    found = _find(job_dir, wanted)

    groups = {}                                         # header -> EPCs; ordered by each group's first label
    for epc in wanted:
        groups.setdefault(found[epc]["same"][0], []).append(epc)

    out_dir = os.path.join(job_dir, "Reprints")
    stem, outputs, done, name = _stem(seq, rolls), [], [], "Reprints"
    try:
        os.makedirs(out_dir, exist_ok=True)
        # Write and check every file first, then give them their names.
        for n, group in enumerate(groups.values(), start=1):
            ext = os.path.splitext(found[group[0]]["file"])[1].lower()
            ext = ".xlsx" if ext == ".xlsm" else ext
            name = stem + (f" ({n})" if n > 1 else "") + ext
            temp = os.path.join(out_dir, f"~{uuid.uuid4().hex}{ext}")
            outputs.append((temp, os.path.join(out_dir, name)))
            _write_checked(temp, group, [found[e] for e in group])
        for temp, path in outputs:
            name = os.path.basename(path)
            try:
                os.replace(temp, path)
            except PermissionError as e:
                raise ReprintFileError(f"Close {name}, then Retry.") from e
            done.append(path)
    except BaseException as e:
        _remove(done)
        if isinstance(e, ReprintFileError) or not isinstance(e, Exception):
            raise
        raise ReprintFileError(f"Could not write {name}: {getattr(e, 'strerror', None) or e}") from e
    finally:
        _remove(temp for temp, _ in outputs)
    return done


def _remove(paths):
    for path in paths:
        try:
            os.remove(path)
        except OSError:
            pass

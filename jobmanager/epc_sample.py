"""
epc_sample.py: is this printed sample from this job?
====================================================
People read the last 5 characters of the EPC off a printed sample, or scan the whole EPC. Both are checked against the
job's own serial numbers. GO2 EPCs are random, so those are looked up in the job's data file instead.
"""
import re

from jobmanager.output.generators import CDO_SHEET, GO2_SHEET, SEQ_FORMATS, generate_epc

MIN = 5


def clean(typed):
    """The characters typed, upper case with no spaces or dashes, or "" when they can't be the end of an EPC."""
    t = re.sub(r"[\s:\-_]", "", typed if isinstance(typed, str) else "").upper()
    return t if re.fullmatch(r"[0-9A-F]{%d,24}" % MIN, t) else ""


def has_epcs(job):
    """False for a job that prints no EPCs, so there is no sample to check."""
    return bool(job.get("start_serial")) and bool(job.get("upc") or job.get("data_sheet") in SEQ_FORMATS) or job.get("data_sheet") == GO2_SHEET


def epc_of(job, serial):
    """The EPC the job prints for a serial."""
    sheet = None if job.get("upc") else job.get("data_sheet")
    return SEQ_FORMATS[sheet]["epc"](serial) if sheet in SEQ_FORMATS else generate_epc(job["upc"], serial, job.get("epc_filter"))


def find(job, ranges, typed):
    """The serial in the job's ranges whose EPC ends with what was typed, or None."""
    t = clean(typed)
    if not t:
        return None
    sheet = None if job.get("upc") else job.get("data_sheet")
    # The end of an EPC is the end of its serial: in hex, except on the sheets that write the serial in decimal.
    # Sheets set up in Tools say how their EPC ends (custom_sheets.py).
    base, digits = SEQ_FORMATS.get(sheet, {}).get("tail") or (16 if sheet in (None, CDO_SHEET) else 10, MIN)
    try:
        end = int(t[-digits:], base)
    except ValueError:
        return None
    step = base ** digits
    for r in ranges:
        for serial in range(r["start"] + (end - r["start"]) % step, r["end"] + 1, step):
            if epc_of(job, serial).upper().endswith(t):
                return serial
    return None


def in_file(epcs, typed):
    """The EPC in the job's data file that ends with what was typed, or None."""
    t = clean(typed)
    return next((e for e in epcs if t and e.upper().endswith(t)), None)

"""
Taking serial / sheet numbers and writing the data files the encoders load.
Shared by new jobs (job_create.py) and added data (job_add.py), so both follow the same rules.
"""
from generators import CDO_SHEET, SEQ_SHEET_KEYS, generate_cdo_files, generate_db_files, generate_go2_files, generate_seq_files, roll_plan, roll_plan_plain, roll_plan_seq
import serial_registry as R
import serial_store as SS
import sheet_serials as SHEETS_SEQ


NUMBERS_RECORDED = "numbers recorded under the job number"


# Raised before anything is written, so the job number may still be given back. Any other error
# (a plain ValueError too: the range-limit check runs after the registry line is written) may not be.
_REFUSED_BEFORE_WRITING = (SS.SerialsOffline, R.SerialOverlap, SHEETS_SEQ.SheetSerialError)


def reserve_numbers(build, kind, upc, job_number, qty, note, who, **serial_opts):
    """Take the numbers this kind of job encodes (new job and added data both come through here).
    Returns the allocation (it has "start"), or None when the kind takes none. Errors are passed up
    so each caller can word them.

    standard   UPC serials: recorded in registry + database + journal, never given back. From here on
               the job number and folder stay too, because the serials are recorded under them.
    CDO sheet  the customer's running series. Undo marks the numbers VOID (a gap, never a repeat).
    Either way the job number is never given back once numbers may be recorded under it, including a
    reservation that fails part way (the registry, sheet log or journal may already name it). Only the
    refusals in _REFUSED_BEFORE_WRITING leave the number free."""
    if kind not in ("standard", *SEQ_SHEET_KEYS):
        return None
    try:
        if kind == "standard":
            alloc = SS.reserve(upc, job_number, qty, note, who=who, **serial_opts)
        else:
            alloc = SHEETS_SEQ.reserve(kind, job_number, qty, who=who, note=note)
    except _REFUSED_BEFORE_WRITING:
        raise
    except BaseException:
        build.took(NUMBERS_RECORDED)
        raise
    build.took(NUMBERS_RECORDED)
    if kind == "standard":
        build.took("serials")
        build.keep()
    else:
        build.took("sheet numbers", undo=lambda why: SHEETS_SEQ.void(alloc, why))
    return alloc


def plan_rolls(kind, upc, start, qty, lpr, first_roll=1):
    if kind == "standard":
        return roll_plan(upc, start, qty, lpr, first_roll)
    if kind in SEQ_SHEET_KEYS:
        return roll_plan_seq(start, qty, lpr, first_roll, kind)
    return roll_plan_plain(qty, lpr, first_roll)


def write_data_files(kind, folder, upc, label, start, qty, qty_db, **opts):
    """Write the data the encoders load: the UPC encoding database, or the customer's data sheet."""
    if kind == "standard":
        return generate_db_files(folder, upc, start, qty, qty_db, **opts)
    if kind == CDO_SHEET:
        return generate_cdo_files(folder, label, start, qty, qty_db)
    if kind in SEQ_SHEET_KEYS:
        return generate_seq_files(kind, folder, label, start, qty, qty_db)
    return generate_go2_files(folder, label, qty, qty_db, **opts)

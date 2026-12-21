"""
What is this tag? Finds the job and roll a scanned EPC or ticket belongs to (rewind and floor pages).
Read-only: nothing is recorded.
"""
import re

from generators import CDO_EPC_LEN, CDO_SHEET, GO2_PREFIX, GO2_SHEET, SEQ_FORMATS, SEQ_SHEET_KEYS, VENTURE_PREFIX, VENTURE_SHEET, decode_epc, read_go2_epcs
import serial_store as SS


def _clean_epc(raw):
    t = re.sub(r"[\s:\-_]", "", (raw or "").strip()).upper()
    return t[2:] if t.startswith("0X") else t


def _roll_detail(conn, o, serial=None):
    """One roll as the rewind page shows it, plus where a scanned tag sits on it."""
    total = conn.execute("SELECT COUNT(*) FROM job_rolls WHERE job_id=?", (o["job_id"],)).fetchone()[0]
    d = {k: o.get(k) for k in ("job_id", "job_number", "job_ticket", "customer", "title", "upc", "roll_number",
                               "quantity", "serial_start", "serial_end", "epc_start", "epc_end", "status",
                               "started_by", "started_at", "paused_by", "paused_at", "completed_by", "completed_at")}
    d["rolls_total"] = total
    if serial is not None and o.get("serial_start"):
        d.update(serial=serial, label_no=serial - o["serial_start"] + 1,
                 position="first" if serial == o["serial_start"] else "last" if serial == o["serial_end"] else "middle")
    return d


def seq_serial(sheet, epc):
    """The serial number inside a sequential-sheet EPC (CDO / Venture / Excelta), or None if it doesn't parse."""
    custom = SEQ_FORMATS.get(sheet, {}).get("serial_of")      # sheets set up in Tools (custom_sheets.py)
    if custom:
        return custom(epc)
    try:
        if sheet == CDO_SHEET:
            return int(epc, 16)
        if sheet == VENTURE_SHEET:
            return int(epc[len(VENTURE_PREFIX):])
        return int(epc[-8:])                                    # Excelta: the last 8 digits
    except ValueError:
        return None


def _lookup_sequential(conn, t, job_id, res):
    """A tag from a CDO / Venture / Excelta job. Those EPCs aren't SGTIN, so they're matched against each
    roll's stored epc_start..epc_end (fixed-width, upper-case, so a plain string compare is a range test).
    Returns a result dict when the tag belongs to one of those jobs, else None."""
    owners = [dict(o) for o in conn.execute(
        """SELECT r.*, j.job_number, j.job_ticket, j.customer, j.title, j.upc, j.archived_at, j.data_sheet
           FROM job_rolls r JOIN jobs j ON j.id=r.job_id
           WHERE j.data_sheet IN (%s) AND r.epc_start IS NOT NULL AND LENGTH(r.epc_start)=?
                 AND r.epc_start<=? AND r.epc_end>=? AND j.status!='Cancelled'
           ORDER BY (j.archived_at IS NULL) DESC, j.id DESC""" % ",".join("?" * len(SEQ_SHEET_KEYS)),
        (*SEQ_SHEET_KEYS, len(t), t, t))]
    if not owners:
        return None

    def detail(o):
        return _roll_detail(conn, o, seq_serial(o["data_sheet"], t))
    if job_id:
        mine = [o for o in owners if o["job_id"] == job_id]
        if mine:
            return res("found", "", roll=detail(mine[0]))
        o = owners[0]
        return res("other_job", f"This tag is from a different job: {o['customer']}, ticket "
                                f"{o['job_ticket'] or o['job_number']}, roll {o['roll_number']}.", roll=detail(o))
    if len(owners) == 1:
        return res("found", "", roll=detail(owners[0]))
    return res("ambiguous", "That serial is in more than one job. Open the job first, then scan.")


def _lookup_go2(conn, t, job_id, res):
    """A GO2 tag (E2004 + 19 random hex). GO2 EPCs are random, so no roll holds a range of them; the only
    record is the Data sheet in the job folder. Finds the job (not the roll) by reading those sheets."""
    jobs = [dict(r) for r in conn.execute(
        """SELECT id, job_number, job_ticket, customer, title, folder_path FROM jobs
           WHERE data_sheet=? AND status!='Cancelled' AND archived_at IS NULL AND folder_path IS NOT NULL
           ORDER BY (id=?) DESC, id DESC LIMIT 25""", (GO2_SHEET, job_id or 0))]
    for j in jobs:
        try:
            if t in read_go2_epcs(j["folder_path"]):
                return res("job", "", job_id=j["id"], job_ticket=j["job_ticket"], job_number=j["job_number"],
                           customer=j["customer"], title=j["title"], status=None)
        except OSError:
            continue                                            # folder not reachable: try the next job
    return None


def lookup_tag(conn, raw, job_id=None):
    """What is this tag? Read-only: nothing is recorded."""
    t = _clean_epc(raw)
    out = {"raw": (raw or "")[:60], "epc": t, "note": None}
    prefix = ""

    def res(result, message, **extra):
        return {**out, "result": result, "message": (prefix + message) if message else message, **extra}

    # Not a tag: it may be a job ticket (scanned from the traveler's barcode, or typed).
    ticket = " ".join((raw or "").split())
    if ticket and not re.fullmatch(r"[0-9A-F]{24}", t):
        jobs = [dict(r) for r in conn.execute(
            """SELECT id, job_number, job_ticket, customer, title, status, archived_at FROM jobs
               WHERE LOWER(TRIM(job_ticket))=? AND status!='Cancelled' ORDER BY id DESC""", (ticket.lower(),))]
        live = [j for j in jobs if not j["archived_at"]]
        if live:
            j = live[0]
            return res("job", "", job_id=j["id"], job_ticket=j["job_ticket"], job_number=j["job_number"],
                       customer=j["customer"], title=j["title"], status=j["status"])
        if jobs:
            return res("job_archived", f"Ticket {jobs[0]['job_ticket']} is archived. Restore it in Job Manager first.")
        if not re.fullmatch(r"[0-9A-F]+", t) and len(re.findall(r"(?<![0-9A-F])[0-9A-F]{24}(?![0-9A-F])", t)) != 1:
            return res("invalid", f"No job with ticket {ticket[:40]}.")     # plain text: it can't be a tag either
        prefix = f"No job with ticket {ticket[:40]}. If that was a tag: "

    if not t:
        return res("invalid", "Nothing was scanned.")
    if not re.fullmatch(r"[0-9A-F]+", t):
        runs = re.findall(r"(?<![0-9A-F])[0-9A-F]{24}(?![0-9A-F])", t)
        if len(runs) != 1:
            return res("invalid", "That isn't hex. Serial Magic may be sending the tag as text or decimal. "
                                  "Set it to send the EPC as hex.")
        t = out["epc"] = runs[0]
        out["note"] = "Extra text around the tag was ignored. Clear the prefix and suffix in Serial Magic Keys settings."
    if len(t) == CDO_EPC_LEN:                       # CDO tags are 8 hex digits, not 24
        hit = _lookup_sequential(conn, t, job_id, res)
        if hit:
            return hit
    if len(t) != 24:
        return res("invalid", f"That is {len(t)} characters; an EPC is 24. Check that Serial Magic sends the full EPC.")
    if not t.startswith("30"):                      # not SGTIN: Venture / Excelta rolls, or a GO2 sheet
        hit = _lookup_sequential(conn, t, job_id, res) or (_lookup_go2(conn, t, job_id, res) if t.startswith(GO2_PREFIX) else None)
        if hit:
            return hit
    if t.startswith("E2"):
        return res("tid", "That looks like a TID (it starts with E2), not an EPC. Set the reader to report the EPC.")
    if not t.startswith("30") or format(int(t, 16), "096b")[11:14] != "101":
        return res("invalid", "That isn't one of our EPCs (they start with 30).")
    d = decode_epc(t)
    upc, serial = d["upc"], d["serial"]
    owners = [dict(o) for o in conn.execute(
        """SELECT r.*, j.job_number, j.job_ticket, j.customer, j.title, j.upc, j.archived_at
           FROM job_rolls r JOIN jobs j ON j.id=r.job_id
           WHERE j.upc=? AND r.serial_start<=? AND r.serial_end>=?
           ORDER BY (j.archived_at IS NULL) DESC, j.id DESC""", (upc, serial, serial))]
    if job_id:
        mine = [o for o in owners if o["job_id"] == job_id]
        if mine:
            return res("found", "", roll=_roll_detail(conn, mine[0], serial))
        if owners:
            o = owners[0]
            return res("other_job", f"This tag is from a different job: {o['customer']}, ticket "
                                    f"{o['job_ticket'] or o['job_number']}, roll {o['roll_number']}.",
                       roll=_roll_detail(conn, o, serial))
        job = conn.execute("SELECT upc FROM jobs WHERE id=?", (job_id,)).fetchone()
        if job and job["upc"] and job["upc"] != upc:
            return res("wrong_product", f"Wrong product: this tag is for UPC {upc}; this job is UPC {job['upc']}.")
    else:
        if len(owners) == 1:
            return res("found", "", roll=_roll_detail(conn, owners[0], serial))
        if len(owners) > 1:
            return res("ambiguous", "That serial is in more than one job. Open the job first, then scan.")
    hit = SS.check_range(upc, serial, serial)
    return res("not_issued", (f"Serial {serial:,} was issued under {', '.join(hit['jobs'])}, but no roll here holds it."
                              if hit["covered"] else f"UPC {upc}, serial {serial:,}: this tag was not made by Job Manager."))

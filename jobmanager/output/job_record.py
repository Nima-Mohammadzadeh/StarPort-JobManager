"""job_record.py: everything Job Manager has on one job, as one PDF with the job's proof behind it. Nothing is stored.
Two copies. Ours has all of it and is marked internal. The customer copy has the order, the approved proof, the sample check and
the completed rolls. Like the packing list it is blind: no company name, and none of our names, printers, notes or changes.
Where a job has no record of something, our copy says so instead of leaving a gap that looks like "nothing happened"."""
import hashlib
import io
import json
import os
import re
from datetime import datetime
from html import escape

from jobmanager import job_proof as JPROOF
from jobmanager.output.generators import DATA_SHEETS, GO2_SHEET
from jobmanager.proofs import proof_jobs as PJOBS
from jobmanager.proofs import proof_library as PLIB

DONE = ("complete", "verified")
ROLL_WORDS = {"pending": "Not started", "running": "Running", "paused": "Paused", "complete": "Done", "verified": "Done"}
NOT = "Not recorded"


class RecordError(ValueError):
    pass


def when(ts, clock=True) -> str:
    """A saved time the way people read it, or the text as it is when it isn't a time."""
    if not ts:
        return ""
    try:
        t = datetime.fromisoformat(str(ts))
    except ValueError:
        return str(ts)
    return f"{t:%m/%d/%Y}" + (f" {t.hour % 12 or 12}:{t:%M %p}" if clock and len(str(ts)) > 10 else "")


# ---------------------------------------------------------------- the proof
def _read_pdf(path):
    """(the PDF's bytes ready to go behind the record, its pages, signed on screen, fingerprint of the file, None) or why it can't."""
    from pypdf import PdfReader, PdfWriter
    try:
        with open(path, "rb") as fh:
            raw = fh.read()
    except OSError:
        return None, 0, False, None, "The proof PDF can't be read right now"
    sha = hashlib.sha256(raw).hexdigest()
    try:
        reader = PdfReader(io.BytesIO(raw))
        if reader.is_encrypted and not reader.decrypt(""):
            return None, 0, False, sha, "The proof PDF has a password"
        signed = any(f.get("/FT") == "/Sig" and f.get("/V") for f in (reader.get_fields() or {}).values())
        out = io.BytesIO()
        PdfWriter(clone_from=reader).write(out)
        pages = len(PdfReader(io.BytesIO(out.getvalue())).pages)
        return (out.getvalue(), pages, signed, sha, None) if pages else (None, 0, False, sha, "The proof PDF has no pages")
    except Exception:                                       # pypdf raises all sorts on a damaged file
        return None, 0, False, sha, "The proof PDF is damaged and can't be opened"


def _proof_path(job, pf, version):
    """The PDF the job ran with: the one in its Proof folder with the proof's number, else the library's own copy of that version.
    A job with no known proof number has only what is in its folder."""
    folder = os.path.join(job["folder_path"], "Proof") if job.get("folder_path") else None
    if pf:
        try:
            mine = [os.path.join(folder, n) for n in os.listdir(folder)
                    if n.lower().endswith(".pdf") and (m := JPROOF._IN_NAME.search(n)) and m[0].lower() == pf.lower()] if folder else []
            if mine:
                return max(mine, key=os.path.getmtime)
        except OSError:
            pass
        return version["pdf_path"] if version and version["pdf_path"] and os.path.isfile(version["pdf_path"]) else None
    return PJOBS.newest_pdf(job.get("folder_path"))


def _proof(conn, job) -> dict:
    """What is known about the job's proof. customer_no: why the customer copy leaves it out, or None."""
    pf = job.get("proof_pf")
    v = conn.execute("""SELECT v.*, p.customer FROM proof_versions v JOIN proofs p ON p.id=v.proof_id WHERE v.pf_number=?""", (pf,)).fetchone() if pf else None
    try:
        copied = json.loads(job.get("proof_facts") or "{}")
    except ValueError:
        copied = {}
    path = _proof_path(job, pf, v)
    data, pages, signed, sha, problem = _read_pdf(path) if path else (None, 0, False, None, "There is no PDF of it in the job folder or the proofs folder" if pf
                                                                     else "There is no PDF in the job's Proof folder")
    changed = bool(copied.get("altered") or (v and v["sha256"] and sha and sha != v["sha256"].lower()))
    said = JPROOF.view(conn, job) or {}
    logged = conn.execute("SELECT ts, actor FROM proof_log WHERE version_id=? AND kind='approved' ORDER BY id DESC LIMIT 1", (v["id"],)).fetchone() if v else None
    whose = (v["customer"] if v else copied.get("customer")) or ""
    approved = bool(v and (v["approved_on"] or v["state"] == "approved")) or bool(pf and not v and copied)     # the old workbook lists approved ones only
    no = (problem if not data else "It isn't recorded which proof this job used" if not pf
          else f"The proof is for {whose or 'a customer that is not recorded'}, not {job['customer']}" if not whose or not PLIB.customers_fit(whose, job["customer"])
          else "Its approval isn't recorded" if not approved else "The PDF was changed after it was saved with the proof" if changed else None)
    return {"pf": pf, "n": v["n"] if v else None, "from_book": bool(pf and not v), "file": os.path.basename(path) if path else None, "data": data, "pages": pages,
            "problem": problem, "changed": changed, "signed": signed, "copied_at": job.get("proof_at"), "approved": approved,
            "on": v["approved_on"] if v else None, "by": v["approved_by"] if v else None, "ref": v["approval_ref"] if v else None,
            "logged_by": logged["actor"] if logged else None, "logged_at": logged["ts"] if logged else None,
            "remark": said.get("text") if said.get("state") in JPROOF.ASK else "", "customer_no": no}


# ---------------------------------------------------------------- the rest of the job
def _sample(tick, rolls):
    """The printed sample checked before the run, when it is on a completed roll: {"end", "at"}. Random EPCs don't say which roll."""
    m = re.match(r"Sample ([0-9A-F]{5}): (?:serial ([\d,]+)|in the job's data file)", (tick or {}).get("answer") or "") if (tick or {}).get("done_by") else None
    if not m:
        return None
    if m[2]:
        n = int(m[2].replace(",", ""))
        fits = any(r["status"] in DONE and r["serial_start"] and r["serial_start"] <= n <= r["serial_end"] for r in rolls)
    else:
        fits = all(r["status"] in DONE for r in rolls)
    return {"end": m[1], "at": tick["done_at"]} if fits else None


def _roll(r) -> dict:
    """Marking a roll done without pressing Start fills in the start with the same time and name, so those were never recorded."""
    guessed = r["started_at"] and r["started_at"] == r["completed_at"] and r["started_by"] == r["completed_by"]
    return {**r, "started_at": None if guessed else r["started_at"], "started_by": None if guessed else r["started_by"]}


def _history(conn, job):
    label = f"{job.get('customer') or ''} {job.get('job_ticket') or job.get('job_number')}".strip()
    out = []
    for r in conn.execute("SELECT * FROM activity WHERE job_id=? ORDER BY id", (job["id"],)):
        r, words = dict(r), r["message"]
        if words.startswith(label):
            words = words[len(label):].lstrip(": ") or words
        try:                                                # old and new values, where the app keeps them
            changes = json.loads(r.get("changes") or "[]")
            was = [f"{c['label']}: {c['old'] or 'empty'} to {c['new'] or 'empty'}" for c in changes]
        except (ValueError, KeyError, TypeError):
            was = []
        out.append({"at": r["ts"], "who": r["actor"], "words": words[:1].upper() + words[1:], "was": was})
    return out


def facts(conn, job, rolls, ranges, additions, ready, total) -> dict:
    """Everything the record can say. rolls, ranges, additions, ready and total come from the job as the app shows it."""
    tick = conn.execute("SELECT * FROM job_ready WHERE job_id=? AND line='encoding'", (job["id"],)).fetchone()
    done = [r for r in rolls if r["status"] in DONE]
    f = {"job": job, "rolls": [_roll(r) for r in rolls], "done": len(done), "done_labels": sum(r["quantity"] for r in done), "ranges": ranges, "additions": additions,
         "ready": ready, "total": total, "proof": _proof(conn, job), "sample": _sample(dict(tick) if tick else None, rolls),
         "random": job.get("data_sheet") == GO2_SHEET and not job.get("upc") and not any(r["epc_start"] for r in rolls),
         "holds": [dict(r) for r in conn.execute("SELECT * FROM job_holds WHERE job_id=? ORDER BY id", (job["id"],))],
         "notes": [dict(r) for r in conn.execute("SELECT * FROM job_notes WHERE job_id=? ORDER BY id", (job["id"],))], "history": _history(conn, job)}
    f["customer_no"] = ("This job is cancelled, so there is no customer copy." if job["status"] == "Cancelled"
                        else "No roll of this job is marked complete, so there is no customer copy." if not done else None)
    return f


def customer_leaves_out(f) -> list:
    """What the person should know before sending the customer copy."""
    left = [r["roll_number"] for r in f["rolls"] if r["status"] not in DONE]
    return [w for w in (f"It covers {f['done']:,} of {len(f['rolls']):,} rolls, the ones marked complete, and says so." if left else "",
                        f"The proof is left out. {f['proof']['customer_no']}." if f["proof"]["customer_no"] else "",
                        "" if f["sample"] else "No sample check that fits the completed rolls is recorded, so it doesn't mention one.") if w]


# ---------------------------------------------------------------- the page
CSS = """
* { margin: 0; padding: 0; box-sizing: border-box; }
body { font: 10pt/1.4 "Segoe UI", Arial, sans-serif; color: #222; -webkit-print-color-adjust: exact; print-color-adjust: exact; }
.flag { background: #222; color: #fff; font-weight: bold; text-align: center; padding: 0.06in; margin-bottom: 0.12in; }
h1 { font-size: 20pt; border-bottom: 3px solid #333; padding-bottom: 0.06in; }
.lead { margin: 0.07in 0 0; }
h2 { font-size: 13pt; border-bottom: 1px solid #ccc; padding-bottom: 0.03in; margin: 0.25in 0 0.09in; break-after: avoid; }
.info { display: grid; grid-template-columns: 1.55in 1fr; gap: 0.04in 0.1in; }
.info dt { font-weight: bold; }
.info dd, td { overflow-wrap: anywhere; }
.info dd { white-space: pre-wrap; }
table { width: 100%; border-collapse: collapse; font-size: 9pt; }
thead { display: table-header-group; }
th, td { border: 1px solid #999; padding: 0.04in 0.06in; text-align: left; vertical-align: top; }
th { background: #f0f0f0; }
th.n { text-align: right; }
tr { break-inside: avoid; }
.n { text-align: right; white-space: nowrap; }
.c { font-family: "Courier New", monospace; font-size: 8.5pt; white-space: nowrap; }
.w { white-space: pre-wrap; }
.t { white-space: nowrap; }
.who { width: 1in; }
.not { color: #666; font-style: italic; }
p + p, table + p, dl + p, p + table { margin-top: 0.07in; }
.small { font-size: 9pt; color: #444; }"""


def _e(v):
    return escape(str(v if v is not None else ""))


def _or(v):
    """The value, or that it was never recorded."""
    return _e(v) if v not in (None, "") else f'<span class="not">{NOT}</span>'


def _info(items):
    return '<dl class="info">' + "".join(f"<dt>{k}</dt><dd>{v}</dd>" for k, v in items) + "</dl>"


def _table(head, rows):
    """head: (words, class) per column. rows: ready-made cells."""
    return ("<table><thead><tr>" + "".join(f'<th class="{"n" if c == "n" else ""}">{h}</th>' for h, c in head) + "</tr></thead><tbody>"
            + "".join("<tr>" + "".join(f'<td class="{c}">{cell}</td>' for cell, (_, c) in zip(r, head)) + "</tr>" for r in rows) + "</tbody></table>")


def _none(words):
    return f'<p class="not">{words}</p>'


def _span(a, b):
    return "" if a in (None, "") else _e(a) + ("" if b in (None, "") or b == a else f"<br>{_e(b)}")


def _by(at, who):
    return f"{_or(when(at))}<br>{_e(who) if who else '<span class=not>No name</span>'}" if at else _or("")


def _order(f, customer):
    j, upc = f["job"], str(f["job"].get("upc") or "")
    number = ("GTIN" if len(upc) == 14 else "UPC", _e(upc) if upc else "None")
    if customer:
        items = [("Customer", j["customer"]), ("PO number", j.get("po_number")), ("Item", j.get("title")), (number[0], upc), ("Label size", j.get("label_size")),
                 ("Ordered", f"{j['quantity']:,} labels" if j.get("quantity") else ""), ("On completed rolls", f"{f['done_labels']:,} labels"),
                 ("Our job number", j.get("job_ticket") or j["job_number"]), ("Completed", when(j.get("completed_at"), False) if j["status"] == "Complete" else "")]
        return _info([(k, _e(v)) for k, v in items if v])
    ribbon = j["ribbon"]["text"] if isinstance(j.get("ribbon"), dict) else j.get("ribbon")
    made = f"{_or(when(j['created_at']))}, {_e(j['created_by']) if j.get('created_by') else '<span class=not>by whom is not recorded</span>'}"
    over = f", with {j['overage_pct']:g}% overage" if j.get("overage_pct") else ""
    items = [("Customer", _e(j["customer"])), ("Ticket", _or(j.get("job_ticket"))), ("Job number", _e(j["job_number"])), ("PO number", _or(j.get("po_number"))),
             ("Item", _or(j.get("title"))), ("Item code", _or(j.get("part_number"))), number, ("Data sheet", _e(DATA_SHEETS.get(j["data_sheet"], {}).get("detail") or j["data_sheet"]) if j.get("data_sheet") else "Standard"),
             ("Ordered", f"{j['quantity']:,} labels" if j.get("quantity") else _or("")), ("To encode", f"{f['total']:,} labels{over}" if f["total"] else _or("")),
             ("Labels per roll", f"{j['lpr']:,}" if j.get("lpr") else _or("")), ("Label size", _or(j.get("label_size"))), ("Inlay", _or(j.get("inlay_type"))),
             ("Ribbon", _or(ribbon)), ("Template", _or(os.path.basename(str(j.get("template_path") or "").replace("\\", "/")))), ("Due", _or(when(j.get("due_date"), False))),
             ("Status", _e(j["status"]) + (f", archived {_e(when(j['archived_at']))}" if j.get("archived_at") else "")), ("Made", made),
             ("Completed", _or(when(j.get("completed_at"))) if j["status"] == "Complete" else "Not completed"),
             ("Ticket notes", _e(j["notes"]) if j.get("notes") else "None")]
    if upc:
        items.insert(7, ("EPC filter value", _e(j["epc_filter"] if j.get("epc_filter") is not None else 1)))
    return _info(items)


def _proof_part(f, customer):
    p = f["proof"]
    behind = f"The proof follows this record, {p['pages']} page{'' if p['pages'] == 1 else 's'}."
    if customer:
        items = [("Proof", p["pf"] + (f", version {p['n']}" if p["n"] else "")), ("Approved on", when(p["on"], False)), ("Approved by", p["by"])]
        return _info([(k, _e(v)) for k, v in items if v]) + f"<p>{behind}</p>"
    if not p["pf"]:
        words = "No proof number is recorded on this job, so its approval can't be shown." + ("" if p["data"] else f" {p['problem']}.")
        return _none(words) + (f"<p>The newest PDF in the job's Proof folder, {_e(p['file'])}, follows this record. Nothing here says it is the approved proof.</p>" if p["data"] else "")
    if p["from_book"]:
        ok = "In the old proof workbook, which lists approved proofs. " if p["approved"] else ""
        approval = [("Approval", f'{ok}<span class="not">Who approved it and when is not recorded</span>')]
    elif p["on"]:
        typed = f"{when(p['logged_at'])}, {p['logged_by'] or 'no name'}" if p["logged_at"] else ""
        approval = [("Approved on", _e(when(p["on"], False))), ("Approved by", _or(p["by"])), ("How", _or(p["ref"])), ("Entered in the app", _or(typed))]
    elif p["approved"]:
        approval = [("Approval", 'Approved. <span class="not">Who approved it and when is not recorded</span>')]
    else:
        approval = [("Approval", '<span class="not">No approval is on record for this version now</span>')]
    say = [w for w in (f"{p['remark']}." if p["remark"] else "", "The PDF was changed after it was saved with the proof." if p["changed"] else "",
                       "The proof was signed on screen. Combining it with this record breaks that signature, so check it in the original file in the job folder." if p["signed"] and p["data"] else "",
                       behind if p["data"] else f"The proof is not in this file. {p['problem']}.") if w]
    return _info([("Proof", _e(p["pf"]) + (f", version {p['n']}" if p["n"] else ""))] + approval + [("Copied to the job", _or(when(p["copied_at"])))]) + "".join(f"<p>{_e(w)}</p>" for w in say)


def _checks(f):
    v = f["ready"]
    if not v:
        return _none("This job has no Ready to run checklist, so no checks before the run are recorded.")
    rows = [(_e(l["title"]), (_e(l["answer"] or ("Checked" if not l["by_app"] else l["detail"] or "Checked")) if l["done"] else '<span class="not">Not checked</span>'),
             (_e(l["by"]) if l["by"] else "Job Manager" if l["by_app"] else _or("")) if l["done"] else "", _or(when(l["at"] or v["at"])) if l["done"] else "") for l in v["lines"]]
    done = f"<p>All checks were closed and the job started {_e(when(v['at']))}.</p>" if v["state"] == "passed" and v["at"] else "<p>The job has not started, so these can still change.</p>"
    return _table([("Check", ""), ("Result", "w"), ("Who", "who"), ("When", "t")], rows) + done


def _rolls(f, customer):
    rolls = [r for r in f["rolls"] if r["status"] in DONE] if customer else f["rolls"]
    if not rolls:
        return _none("No rolls are recorded for this job.")
    has_serials, has_epcs = any(r["serial_start"] for r in rolls), any(r["epc_start"] for r in rolls)
    head = [("Roll", "n"), ("Labels", "n")] + ([("Serials", "n")] if has_serials else []) + ([("First and last EPC", "c")] if has_epcs else [])
    head += [("Completed", "t")] if customer else [("Printer", ""), ("Started", "t"), ("Completed", "t")]
    rows = []
    for r in rolls:
        cells = [r["roll_number"], f"{r['quantity']:,}"]
        if has_serials:
            cells.append(_span(r["serial_start"], r["serial_end"]) or _or(""))
        if has_epcs:
            cells.append(_span(r["epc_start"], r["epc_end"]) or _or(""))
        done = r["status"] in DONE
        cells += ([_e(when(r["completed_at"], False))] if customer else
                  [_or(r["printer"]) if r["status"] != "pending" else "", _by(r["started_at"], r["started_by"]) if r["status"] != "pending" else "",
                   _by(r["completed_at"], r["completed_by"]) if done else ROLL_WORDS.get(r["status"], _e(r["status"]))])
        rows.append(cells)
    say = []
    if f["random"]:
        say.append("The EPCs on this job are random, so they have no first and last number." + ("" if customer else " They are in the job's data file."))
    elif not has_epcs and not customer:
        say.append("No EPCs are recorded for these rolls.")
    if customer:
        if f["done"] < len(f["rolls"]):
            say.insert(0, f"This record covers {f['done']:,} of the {len(f['rolls']):,} rolls in this order.")
    else:
        say.insert(0, f"{f['done']:,} of {len(f['rolls']):,} rolls are complete, {f['done_labels']:,} labels.")
        if f["job"]["status"] == "Complete" and f["done"] < len(f["rolls"]):
            say.append("The job was completed without marking every roll complete. For those rolls it is not recorded who ran them or when.")
        say.append("Times are from the last time each roll was run. Stops and reopened rolls are in the history.")
    return _table(head, rows) + "".join(f'<p class="small">{w}</p>' for w in say)


def _serials(f):                                            # without commas, so a serial can be searched for and copied
    rows = [(_e(r["label"]), r["start"], r["end"], f"{r['end'] - r['start'] + 1:,}") for r in f["ranges"]]
    out = _table([("Range", ""), ("First serial", "n"), ("Last serial", "n"), ("Labels", "n")], rows) if rows else _none("No serial numbers are recorded for this job.")
    if f["additions"]:
        out += "<p><b>Labels added after the job was made</b></p>" + _table([("Added", "n"), ("Labels", "n"), ("Rolls", "n"), ("Reason", "w"), ("Who and when", "t")], [
            (f"#{a['seq']}", f"{a['quantity']:,}", f"{a['first_roll']} to {a['last_roll']}" if a["first_roll"] else "", _or(a["reason"]), _by(a["created_at"], a["added_by"])) for a in f["additions"]])
    return out


def _holds(f):
    if not f["holds"]:
        return _none("No holds with a reason are recorded. Earlier holds, if any, are in the history.")
    return _table([("Reason", ""), ("Waiting on", ""), ("Note", "w"), ("Held", "t"), ("Ended", "t")], [
        (_e(h["reason"]), _e(h["waiting_on"]), _e(h["note"]), _by(h["held_at"], h["held_by"]), _by(h["ended_at"], h["ended_by"]) if h["ended_at"] else "Still on hold") for h in f["holds"]])


def _notes(f):
    if not f["notes"]:
        return _none("No notes on this job.")
    return _table([("When", "t"), ("Who", "who"), ("Roll", "n"), ("Note", "w")], [
        (_e(when(n["created_at"])), _or(n["author"]), n["roll_number"] or "", ("<b>Important.</b> " if n["important"] else "") + _e(n["body"])) for n in f["notes"]])


def _history_part(f):
    if not f["history"]:
        return _none("No history is recorded for this job.")
    return _table([("When", "t"), ("Who", "who"), ("What", "w")], [
        (_e(when(h["at"])), _or(h["who"]), _e(h["words"]) + "".join(f"<br>{_e(w)}" for w in h["was"])) for h in f["history"]]) \
        + '<p class="small">An edit that lists only the names of details was saved without their old values.</p>'


def page_html(f, customer, now) -> str:
    j = f["job"]
    name = j.get("job_ticket") or j["job_number"]
    if customer:
        s = f["sample"]
        parts = [("Order", _order(f, True)), ("Approved Proof", _proof_part(f, True) if not f["proof"]["customer_no"] else ""),
                 ("Sample Check", f'<p>One printed label was checked on {_e(when(s["at"], False))}, before the run. The last 5 characters of its EPC are '
                                  f'<span class="c">{s["end"]}</span>, which is an EPC of this order. The check covers that one label.</p>' if s else ""),
                 ("Rolls", _rolls(f, True))]
        top, title, foot = "", "Order Record", "Order record"
    else:
        parts = [("Job", _order(f, False)), ("Proof and Approval", _proof_part(f, False)), ("Checks Before the Run", _checks(f)), ("Serial Ranges", _serials(f)),
                 ("Rolls", _rolls(f, False)), ("Holds", _holds(f)), ("Notes", _notes(f)), ("History", _history_part(f))]
        top, title, foot = '<div class="flag">INTERNAL. Has names, notes and changes. Do not send to a customer.</div>', "Job Record", "INTERNAL. Job record"
    foot = re.sub(r"[^\w .,#-]", " ", f"{foot}, {name}")
    page = ('@page { size: letter; margin: 0.6in 0.55in 0.65in; @bottom-left { content: "%s"; font: 8.5pt Arial, sans-serif; } '
            '@bottom-right { content: "Page " counter(page) " of " counter(pages); font: 8.5pt Arial, sans-serif; } }' % foot)
    made = f"Made {when(f'{now:%Y-%m-%d %H:%M:%S}', not customer)}" + ("." if customer else f". It says what Job Manager had recorded then. \"{NOT}\" means the app has nothing on it.")
    body = "".join(f"<h2>{h}</h2>{b}" for h, b in parts if b)
    return f"""<!DOCTYPE html>
<html lang="en"><head><meta charset="UTF-8"><title>{title}</title>
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; style-src 'unsafe-inline'">
<style>{page}{CSS}</style></head><body>
{top}<h1>{title}: {_e(j['customer'])} {_e(name)}</h1><p class="lead">{_e(made)}</p>
{body}
</body></html>"""


def file_name(job, customer) -> str:
    of = f"PO {job['po_number']}" if customer and job.get("po_number") else str(job.get("job_ticket") or job["job_number"])
    of = re.sub(r"[^A-Za-z0-9 ._-]+", "-", of)[:80].strip(" .-")
    return f"Order Record - {of}.pdf" if customer else f"Job Record - {of} - INTERNAL.pdf"


def with_proof(record, f, customer) -> bytes:
    """The record's PDF with the proof's own pages behind it. The proof is the base, so filled-in form boxes on it still show."""
    from pypdf import PdfReader, PdfWriter
    first = PdfReader(io.BytesIO(record))
    has = f["proof"]["data"] and not (customer and f["proof"]["customer_no"])
    out = PdfWriter(clone_from=PdfReader(io.BytesIO(f["proof"]["data"]))) if has else PdfWriter(clone_from=first)
    if has:
        for k in ("/OpenAction", "/AA", "/Outlines", "/PageMode", "/PageLabels", "/Dests", "/StructTreeRoot", "/MarkInfo"):     # they were made for the proof's own page order
            out.root_object.pop(k, None)
        for i, page in enumerate(first.pages):
            out.insert_page(page, i)
    out.metadata = None                                     # the proof's author and program are nobody's business here
    out.add_metadata({"/Title": file_name(f["job"], customer)[:-4]})
    buf = io.BytesIO()
    out.write(buf)
    return buf.getvalue()

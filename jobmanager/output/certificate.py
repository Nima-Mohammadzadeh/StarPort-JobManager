"""certificate.py: a one-page encoding certificate the customer can file. Nothing is recorded.
The customer relies on it, so it says only what the job's record holds: the rolls marked complete, their EPCs, and the
printed sample checked on the Ready to run checklist, when there was one. Most shipments are blind, so it never has our
name, logo or address, or the name of anyone here."""
import re
from datetime import datetime
from html import escape

from jobmanager import epc_sample as SAMPLE
from jobmanager.output.generators import GO2_SHEET

DONE = ("complete", "verified")
CHIPS = [(r"(M[78]\d0)", "Impinj {}"), (r"R6-?P", "Impinj Monza R6-P"), (r"R6(?!-?P)", "Impinj Monza R6"), (r"(?:MONZA ?|M)4(D|E|QT)", "Impinj Monza 4{}"),
         (r"(?:MONZA ?|M)5", "Impinj Monza 5"), (r"7XM\+", "NXP UCODE 7xm+"), (r"7XM", "NXP UCODE 7xm"), (r"(?:UCODE ?|U)([789])", "NXP UCODE {}"),
         (r"(?:HIGGS ?|H)9", "Alien Higgs 9")]


class CertificateError(ValueError):
    pass


def chip_of(inlay) -> str:
    """The chip an inlay's name gives ("EOS-241-M730" is an Impinj M730), or "" when it names none, or more than one."""
    name = (inlay or "").upper()
    found = {words.format(*m.groups()) for pattern, words in CHIPS for m in re.finditer(rf"(?<![A-Z]){pattern}(?![A-Z0-9+])", name)}
    return found.pop() if len(found) == 1 else ""


def _runs(rolls):
    """(first and last EPC and serial per run of labels, True when the EPCs count up by serial).
    Finished rolls that follow each other are one run: next serial when the serials count up, else next roll."""
    counts_up = all(r["serial_start"] and r["serial_end"] and r["serial_end"] - r["serial_start"] + 1 == r["quantity"] for r in rolls)
    runs, before = [], None
    for r in rolls:
        follows = before and (r["serial_start"] == before["serial_end"] + 1 if counts_up else r["roll_number"] == before["roll_number"] + 1)
        if follows:
            runs[-1].update(epc_end=r["epc_end"], serial_end=r["serial_end"], quantity=runs[-1]["quantity"] + r["quantity"])
        else:
            runs.append({k: r[k] for k in ("epc_start", "epc_end", "serial_start", "serial_end", "quantity")})
        before = r
    return runs, counts_up


def _sample(job, runs, counts_up, whole, tick):
    """({end, epc, on}, None) for the recorded sample check when it still fits these labels, or (None, why it is left out)."""
    m = re.match(r"Sample ([0-9A-F]{5}): (?:serial ([\d,]+)|in the job's data file)", (tick or {}).get("answer") or "") if (tick or {}).get("done_by") else None
    if not m:
        return None, "No sample check is recorded on this job, so the certificate doesn't mention one."
    end, on = m[1], f"{datetime.fromisoformat(tick['done_at']):%m/%d/%Y}"
    if not m[2]:                                            # random EPCs: the record doesn't say which roll the sample is from
        return ({"end": end, "epc": None, "on": on}, None) if whole else (
            None, "The record doesn't say which roll the checked sample is from, so it is left out until every roll is complete.")
    serial = int(m[2].replace(",", ""))
    ranges = [{"start": r["serial_start"], "end": r["serial_end"]} for r in runs] if counts_up else []
    mine = [{"start": serial, "end": serial}] if any(r["start"] <= serial <= r["end"] for r in ranges) else []
    if SAMPLE.find(job, mine, end) is None:
        return None, "The checked sample is not on a completed roll, so the certificate doesn't mention it."
    # In a very long job more than one EPC can end the same way. Then the record doesn't say which one the sample was.
    others = [{"start": a, "end": b} for r in ranges for a, b in ((r["start"], min(r["end"], serial - 1)), (max(r["start"], serial + 1), r["end"])) if a <= b]
    return {"end": end, "epc": None if SAMPLE.find(job, others, end) is not None else SAMPLE.epc_of(job, serial), "on": on}, None


def facts(job, rolls, tick) -> dict:
    """What the certificate can say about a job. tick: the checklist's Encoding line, or None. Raises CertificateError."""
    if job["status"] == "Cancelled":
        raise CertificateError("This job is cancelled, so it can't have a certificate.")
    done = [r for r in rolls if r["status"] in DONE]
    if not done:
        raise CertificateError("No roll of this job is complete yet. A certificate covers completed rolls only.")
    is_random = job.get("data_sheet") == GO2_SHEET and not job.get("upc") and not any(r["epc_start"] for r in done)
    if not is_random and not all(r["epc_start"] and r["epc_end"] for r in done):
        raise CertificateError("Job Manager has no EPCs recorded for this job's rolls, so there is nothing to certify.")
    runs, counts_up = ([], False) if is_random else _runs(done)
    left = [r["roll_number"] for r in rolls if r["status"] not in DONE]
    sample, no_sample = _sample(job, runs, counts_up, not left, tick)
    return {"quantity": sum(r["quantity"] for r in done), "rolls": len(done), "rolls_total": len(rolls), "rolls_left": left,
            "runs": runs, "counts_up": counts_up, "sample": sample, "no_sample": no_sample, "chip": chip_of(job.get("inlay_type"))}


CSS = """
@page { size: letter; margin: 0.6in; }
* { margin: 0; padding: 0; box-sizing: border-box; }
body { font: 11.5pt/1.4 "Segoe UI", Arial, sans-serif; color: #222; -webkit-print-color-adjust: exact; print-color-adjust: exact; }
h1 { font-size: 23pt; text-align: center; border-bottom: 3px solid #333; padding-bottom: 0.1in; margin-bottom: 0.15in; }
h2 { font-size: 14pt; border-bottom: 1px solid #ccc; padding-bottom: 0.04in; margin: 0.28in 0 0.1in; break-after: avoid; }
.lead { text-align: center; }
.info { display: grid; grid-template-columns: 1.6in 1fr; gap: 0.07in 0.1in; }
.info dt { font-weight: bold; }
.info dd { overflow-wrap: anywhere; border-bottom: 1px dotted #999; }
table { width: 100%; border-collapse: collapse; }
th, td { border: 1px solid #333; padding: 0.07in; text-align: center; }
th { background: #f5f5f5; font-size: 10pt; }
tr, .box { break-inside: avoid; }
.num { font-family: "Courier New", monospace; font-size: 10pt; white-space: nowrap; }
.box { border: 1px solid #333; padding: 0.1in 0.15in; }
.small { font-size: 9.5pt; color: #555; margin-top: 0.07in; }"""


def page_html(job, f, chip, date) -> str:
    e = lambda v: escape(str(v if v is not None else ""))
    upc = str(job.get("upc") or "")
    items = [("Customer", job["customer"]), ("PO Number", job.get("po_number")), ("Item", job.get("title")),
             ("GTIN" if len(upc) == 14 else "UPC", upc), ("Quantity", f"{f['quantity']:,} label{'' if f['quantity'] == 1 else 's'}"),
             ("Encoding", "SGTIN-96" if upc else ""), ("Chip", chip), ("Our Job Number", job.get("job_ticket") or job["job_number"]), ("Date", date)]
    info = "".join(f"<dt>{k}</dt><dd>{e(v)}</dd>" for k, v in items if v)
    lead = "The labels below were encoded for this order."
    if f["rolls"] < f["rolls_total"]:
        lead = f"This certificate covers {f['rolls']:,} of the {f['rolls_total']:,} rolls in this order."
    if f["runs"]:
        many = len(f["runs"]) > 1
        rows = "".join("<tr>" + (f"<td>{r['quantity']:,}</td>" if many else "")
                       + f"<td class=\"num\">{e(r['epc_start'])}</td><td class=\"num\">{e(r['epc_end'])}</td></tr>" for r in f["runs"])
        epcs = (f"<table><thead><tr>{'<th>Labels</th>' if many else ''}<th>First EPC</th><th>Last EPC</th></tr></thead><tbody>{rows}</tbody></table>"
                + ("" if f["counts_up"] else '<p class="small">These are the EPCs of the first and last label, in the order the labels were printed.</p>'))
    else:
        epcs = "<p>The EPCs on this order are random, so they have no first and last number.</p>"
    s, check = f["sample"], ""
    if s:
        match = f"match EPC <span class=\"num\">{e(s['epc'])}</span> on this order" if s["epc"] else "match an EPC on this order"
        check = (f'<h2>Sample Check</h2><div class="box"><p>One printed label was checked on {s["on"]}, before the run. '
                 f'The last 5 characters of its EPC, <span class="num">{s["end"]}</span>, {match}.</p>'
                 '<p class="small">This check covers that one label, not every label.</p></div>')
    return f"""<!DOCTYPE html>
<html lang="en"><head><meta charset="UTF-8"><title>Encoding Certificate</title>
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; style-src 'unsafe-inline'">
<style>{CSS}</style></head><body>
<h1>ENCODING CERTIFICATE</h1>
<p class="lead">{lead}</p>
<h2>Order</h2><dl class="info">{info}</dl>
<h2>EPCs</h2>{epcs}
{check}
</body></html>"""


def file_name(job) -> str:
    of = f"PO {job['po_number']}" if job.get("po_number") else str(job.get("job_ticket") or job["job_number"])
    return f"Encoding Certificate - {re.sub(r'[^A-Za-z0-9 ._-]+', '-', of)[:80].strip(' .-')}.pdf"

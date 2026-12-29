"""packing_list.py: a packing list to print and send along with the job. It looks like the Quality Control sheet.
Nothing is recorded: it lists the job's rolls, or the ones picked for a partial shipment."""
import re
from html import escape

from jobmanager.output.generators import sheet_css

ROW_WHOLE = "\n    .roll-table tr { break-inside: avoid; page-break-inside: avoid; }"


def pick_rolls(text: str, rolls: list) -> list:
    """The rolls named by text such as "1-5, 8". Empty means all of them. Raises ValueError when it can't be read
    or names a roll the job doesn't have."""
    if not text.strip():
        return rolls
    if len(text) > 2000:
        raise ValueError("too long")
    have, picked = {r["roll_number"] for r in rolls}, set()
    for part in text.replace("\u2013", "-").split(","):
        ends = [t.strip() for t in part.split("-")]
        if len(ends) > 2 or not all(re.fullmatch(r"[0-9]{1,5}", t) for t in ends):
            raise ValueError(text)
        picked.update(range(int(ends[0]), int(ends[-1]) + 1) or [0])     # 5-1 names nothing: refused below
    if not picked <= have:
        raise ValueError(text)
    return [r for r in rolls if r["roll_number"] in picked]


def _serials(r) -> str:
    return f"{r['serial_start']:,} - {r['serial_end']:,}" if r.get("serial_start") else ""


def packing_list_html(job: dict, rolls: list, shown: list, date: str, auto_print: bool = False) -> str:
    """rolls: all of the job's rolls. shown: the ones in this shipment."""
    e = lambda v: escape(str(v or ""))
    partial = len(shown) < len(rolls)
    serials, epcs = any(r.get("serial_start") for r in shown), any(r.get("epc_start") for r in shown)
    items = [("Customer:", job.get("customer")), ("Job Ticket #:", job.get("job_ticket") or job.get("job_number")), ("PO #:", job.get("po_number")),
             ("Item code:", job.get("part_number")), ("Item:", job.get("title")), ("UPC Number:", job.get("upc")),
             ("Label Size:", job.get("label_size")), ("Date:", date), ("Labels Per Roll:", f"{int(job.get('lpr') or 0):,}"),
             ("Rolls:", f"{len(shown):,} of {len(rolls):,}" if partial else f"{len(rolls):,}"),
             ("Total Labels:", f"{sum(r['quantity'] for r in shown):,}")]
    info = "".join(f'<div class="info-item"><span class="label">{k}</span> <span class="value">{e(v)}</span></div>\n' for k, v in items)
    heads = ["Roll #", "Quantity"] + ["Serial Range"] * serials + ["Start EPC", "End EPC"] * epcs
    rows = "".join(
        f'<tr><td class="roll-number">{r["roll_number"]}</td><td class="quantity">{r["quantity"]:,}</td>'
        + (f'<td class="serial-range">{_serials(r)}</td>' if serials else "")
        + (f'<td class="epc">{e((r.get("epc_start") or "")[-5:])}</td><td class="epc">{e((r.get("epc_end") or "")[-5:])}</td>' if epcs else "")
        + "</tr>\n" for r in shown)
    go = "\n<script>window.addEventListener('load',()=>setTimeout(()=>window.print(),300));</script>" if auto_print else ""
    return f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width, initial-scale=1.0">
<title>Packing List - {e(job.get('customer'))} - {e(job.get('job_ticket') or job.get('job_number'))}</title>
<style>
{sheet_css(print_extra=ROW_WHOLE)}</style>
</head>
<body>
<div class="qc-sheet">
  <div class="header"><h1>PACKING LIST{' - PARTIAL SHIPMENT' if partial else ''}</h1></div>
  <div class="job-info-section"><h2>Job Information</h2><div class="info-grid">
{info}</div></div>
  <div class="roll-tracking-section"><h2>Rolls</h2>
<table class="roll-table"><thead><tr>{"".join(f"<th>{h}</th>" for h in heads)}</tr></thead><tbody>
{rows}</tbody></table></div>
</div>{go}
</body>
</html>"""

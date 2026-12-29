"""packing_list.py: a packing list for the customer, printed and sent along with the job. It has the Quality Control sheet's
look, but only what a customer needs: no blank lines, no words of ours, and serials and EPCs written out in full.
Nothing is recorded: it lists the job's rolls, or the ones picked for a partial shipment."""
import re
from html import escape

from jobmanager.output.generators import sheet_css

CSS = """
.header { margin-bottom: 0.15in; }
.partial { border: 2px solid #333; padding: 0.08in 0.15in; margin-bottom: 0.2in; text-align: center; font-size: 12pt; }
.totals { display: flex; gap: 0.2in; margin-bottom: 0.2in; }
.totals div { flex: 1; border: 1px solid #333; background: #f5f5f5; padding: 0.08in; text-align: center; }
.totals b { display: block; font-size: 20pt; line-height: 1.2; }
.info-grid { grid-template-columns: 1fr 1fr; gap: 0.02in 0.35in; }
.value { overflow-wrap: anywhere; }
.roll-table .num { font-family: 'Courier New', monospace; font-size: 9pt; white-space: nowrap; }
.roll-table th, .roll-table td { padding: 0.06in 0.05in; }
.roll-table .sum td { font-weight: bold; background: #f5f5f5; border-top: 2px solid #333; }"""
PRINT_CSS = "\n    .roll-table tr { break-inside: avoid; page-break-inside: avoid; }\n    .partial, .totals div, .roll-table th { print-color-adjust: exact; -webkit-print-color-adjust: exact; }"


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


def packing_list_html(job: dict, rolls: list, shown: list, date: str, auto_print: bool = False) -> str:
    """rolls: all of the job's rolls. shown: the ones in this shipment."""
    e = lambda v: escape(str(v or ""))
    count = lambda k, what: f"{k:,} {what}{'' if k == 1 else 's'}"
    partial, labels, upc = len(shown) < len(rolls), sum(r["quantity"] for r in shown), str(job.get("upc") or "")
    ticket = job.get("job_ticket") or job.get("job_number")
    items = [("Customer:", job.get("customer")), ("PO Number:", job.get("po_number")), ("Item:", job.get("title")),
             ("Item Number:", job.get("part_number")), ("GTIN:" if len(upc) == 14 else "UPC:", upc), ("Label Size:", job.get("label_size")),
             ("Our Job Number:", ticket), ("Date:", date)]
    info = "".join(f'<div class="info-item"><span class="label">{k}</span> <span class="value">{e(v)}</span></div>\n' for k, v in items if v)
    cols = [("Roll", "roll-number", lambda r: r["roll_number"]), ("Labels", "quantity", lambda r: f"{r['quantity']:,}")]
    # Serials without commas: that is how they are in the tags and in the customer's own system.
    for key, first, last in (("serial", "First Serial", "Last Serial"), ("epc", "First EPC", "Last EPC")):
        if any(r.get(f"{key}_start") for r in shown):
            cols += [(first, "num", lambda r, k=f"{key}_start": r.get(k)), (last, "num", lambda r, k=f"{key}_end": r.get(k))]
    heads = "".join(f"<th>{name}</th>" for name, _, _ in cols)
    rows = "".join("<tr>" + "".join(f'<td class="{css}">{e(value(r))}</td>' for _, css, value in cols) + "</tr>\n" for r in shown)
    rest = f'<td colspan="{len(cols) - 2}"></td>' if len(cols) > 2 else ""
    band = (f'<div class="partial"><b>Partial shipment.</b> This list covers {len(shown):,} of the {count(len(rolls), "roll")} in the order.</div>'
            if partial else "")
    foot = re.sub(r'[^A-Za-z0-9 ._/-]', "", str(ticket))          # goes inside a CSS string
    page = ('@page { @bottom-left { content: "Packing list, job %s"; font: 9pt Arial, sans-serif; } '
            '@bottom-right { content: "Page " counter(page) " of " counter(pages); font: 9pt Arial, sans-serif; } }' % foot)
    go = "\n<script>window.addEventListener('load',()=>setTimeout(()=>window.print(),300));</script>" if auto_print else ""
    return f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width, initial-scale=1.0">
<title>Packing List - {e(job.get('customer'))} - {e(ticket)}</title>
<style>
{sheet_css(CSS, PRINT_CSS)}{page}
</style>
</head>
<body>
<div class="qc-sheet">
  <div class="header"><h1>PACKING LIST</h1></div>
  {band}
  <div class="job-info-section"><h2>Order</h2><div class="info-grid">
{info}</div></div>
  <div class="totals"><div><b>{len(shown):,}</b>{'roll' if len(shown) == 1 else 'rolls'}</div><div><b>{labels:,}</b>{'label' if labels == 1 else 'labels'}</div></div>
  <div class="roll-tracking-section"><h2>Rolls In This Shipment</h2>
<table class="roll-table"><thead><tr>{heads}</tr></thead><tbody>
{rows}<tr class="sum"><td>Total</td><td>{labels:,}</td>{rest}</tr>
</tbody></table></div>
</div>{go}
</body>
</html>"""

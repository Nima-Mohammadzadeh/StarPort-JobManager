"""packing_list.py: the packing list that goes with a job's boxes, as a page to print."""
from html import escape


def _numbers(r):
    if r.get("serial_start"):
        return f"{r['serial_start']:,} \u2013 {r['serial_end']:,}"
    if r.get("epc_start"):
        return f"{escape(r['epc_start'])} \u2013 {escape(r['epc_end'] or '')}"
    return ""


def packing_list_html(job: dict, rolls: list, box: int | None, date: str, auto_print: bool = False) -> str:
    """Every packed roll by box, or only one box's."""
    e = lambda v: escape(str(v or ""))
    n = lambda count, what, many=None: f"{count:,} {what if count == 1 else many or what + 's'}"
    packed = [r for r in rolls if r["box"] is not None]
    shown = [r for r in packed if box in (None, r["box"])]
    boxes = sorted({r["box"] for r in shown})
    head = "Serial numbers" if any(r.get("serial_start") for r in shown) else "First and last EPC" if any(r.get("epc_start") for r in shown) else ""
    info = "".join(f"<div><dt>{k}</dt><dd>{e(v)}</dd></div>" for k, v in [
        ("Customer", job.get("customer")), ("Job ticket", job.get("job_ticket") or job.get("job_number")), ("PO number", job.get("po_number")),
        ("Item", job.get("title")), ("Item code", job.get("part_number")), ("UPC", job.get("upc")),
        ("Label size", job.get("label_size")), ("Date", date),
        ("Packed by", ", ".join(dict.fromkeys(r["packed_by"] for r in shown if r["packed_by"])))] if v)
    body = ""
    for b in boxes:
        mine = [r for r in shown if r["box"] == b]
        rows = "".join(f"<tr><td>{r['roll_number']}</td><td>{r['quantity']:,}</td>" + (f"<td class=\"num\">{_numbers(r)}</td>" if head else "") + "</tr>"
                       for r in mine)
        body += (f"<table><thead><tr><th colspan=\"{3 if head else 2}\" class=\"box\">Box {b}<span>{n(len(mine), 'roll')}, "
                 f"{n(sum(r['quantity'] for r in mine), 'label')}</span></th></tr>"
                 f"<tr><th>Roll</th><th>Labels</th>{f'<th>{head}</th>' if head else ''}</tr></thead><tbody>{rows}</tbody></table>")
    if not shown:
        body = f"<p class=\"none\">{'Box ' + str(box) + ' is empty.' if box else 'Nothing is packed yet.'}</p>"
    total = f"<p class=\"total\">{n(len(boxes), 'box', 'boxes')}, {len(shown):,} of {n(len(rolls), 'roll')}, {n(sum(r['quantity'] for r in shown), 'label')}</p>"
    go = "<script>window.addEventListener('load',()=>setTimeout(()=>window.print(),300));</script>" if auto_print and shown else ""
    return f"""<!DOCTYPE html>
<html lang="en"><head><meta charset="UTF-8"><meta name="viewport" content="width=device-width, initial-scale=1.0">
<title>Packing list - {e(job.get('customer'))} - {e(job.get('job_ticket') or job.get('job_number'))}</title>
<style>
* {{ margin: 0; padding: 0; box-sizing: border-box; }}
body {{ font: 11pt/1.4 -apple-system, "Segoe UI", Roboto, Arial, sans-serif; color: #222; background: #fff; padding: 0.4in; max-width: 8.5in; margin: 0 auto; }}
h1 {{ font-size: 20pt; border-bottom: 3px solid #333; padding-bottom: 0.08in; }}
dl {{ display: grid; grid-template-columns: 1fr 1fr 1fr; gap: 0.1in 0.25in; margin: 0.15in 0 0.1in; }}
dt {{ font-size: 9pt; color: #555; }} dd {{ font-weight: 600; overflow-wrap: anywhere; }}
.total {{ font-size: 13pt; font-weight: 700; border-top: 1px solid #999; padding-top: 0.08in; }}
table {{ width: 100%; border-collapse: collapse; margin-top: 0.2in; }}
th, td {{ border: 1px solid #666; padding: 0.05in 0.1in; text-align: left; font-variant-numeric: tabular-nums; }}
th {{ background: #f2f2f2; font-size: 9.5pt; }}
th.box {{ font-size: 13pt; background: #fff; border-width: 0 0 1px; padding-left: 0; }} th.box span {{ float: right; font-weight: 400; font-size: 11pt; }}
td.num {{ font-family: Consolas, "Courier New", monospace; font-size: 10pt; }}
.none {{ margin-top: 0.3in; }}
tr {{ break-inside: avoid; }} thead {{ display: table-header-group; break-after: avoid; }}
@page {{ size: letter; margin: 0.5in; }} @media print {{ body {{ padding: 0; max-width: none; }} }}
</style></head>
<body><h1>Packing list</h1><dl>{info}</dl>{total}{body}{go}</body></html>"""

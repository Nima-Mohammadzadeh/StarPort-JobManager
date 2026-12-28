"""The proof a customer sees (proof_pdf.py): a US Letter page in the MCC layout, made into a PDF by the host's Edge or Chrome.
A second page has the tag passwords, the print settings and the notes, when the label has them."""
import base64
import os
import re
import shutil
import tempfile
from html import escape

from jobmanager.output import rollprint
from safe import explain

ART_LIMIT = 4_000_000        # characters; a label's pictures are already held to proof_library.SPEC_LIMIT

# The drawing comes from a browser, so it goes in as an image: an image can't run script or load files.
_PAGE = """<!doctype html>
<html lang="en"><head><meta charset="utf-8"><title>Proof</title>
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; img-src data:; style-src 'unsafe-inline'">
<style>
@page{{size:8.5in 11in;margin:0}}
*{{box-sizing:border-box;margin:0}}
html,body{{width:8.5in}}
body{{font:15pt/1.4 Arial,Helvetica,sans-serif;color:#000;-webkit-print-color-adjust:exact;print-color-adjust:exact}}
.page{{position:relative;width:8.5in;height:11in;overflow:hidden;display:flex;flex-direction:column;padding:.4in}}
.page+.page{{break-before:page}}
.bar{{flex:none;background:#d0d0d0;text-align:center;font-weight:700;font-size:20pt;padding:.13in .2in;margin-bottom:.25in}}
.art{{flex:0 1 {art_h:.2f}in;min-height:1in}}
.art img{{display:block;width:100%;height:100%;object-fit:contain}}
.line{{flex:none;text-align:center;font-weight:700;font-style:italic;font-size:10.5pt;padding:.22in 0 .2in}}
table{{flex:none;border-collapse:collapse;table-layout:fixed;width:7.7in}}
th{{width:3in;text-align:right;font-weight:700;padding:0 .15in 0 0;vertical-align:top}}
td{{text-align:left;overflow-wrap:anywhere;vertical-align:top}}
.foot{{flex:none;margin-top:auto;border-top:1.5pt solid #b0b0b0;padding-top:.05in;font-size:9pt;color:#777}}
.two table{{font-size:12pt;line-height:1.35}}
.notes{{margin-top:.15in;font-size:9.5pt;line-height:1.35}}.notes b{{font-size:12pt}}.notes p{{white-space:pre-wrap;overflow-wrap:anywhere}}
</style></head><body><div class="page">
<div class="bar">RFID Tag: {tag}</div>
<div class="art"><img alt="" src="data:image/svg+xml;base64,{art}"></div>
<div class="line">TAG PLACEMENT AS SEEN THROUGH THE FACE OF THE LABEL. TAG ORIENTATION MAY VARY.</div>
<table>{rows}</table>
<div class="foot">{pf} · v{n}</div>
</div>{two}</body></html>
"""

def _second_page(two, pf, n):
    if not two:
        return ""
    notes = f'<div class="notes"><b>Notes</b><p>{escape(two["notes"])}</p></div>' if two["notes"] else ""
    return f'<div class="page two"><div class="bar">Production details</div><table>{_table(two["rows"])}</table>{notes}<div class="foot">{escape(pf)} · v{int(n)}</div></div>'


def _rows_ok(rows, least):
    return isinstance(rows, list) and least <= len(rows) <= 20 and all(
        isinstance(r, list) and len(r) == 2 and all(isinstance(x, str) and len(x) <= 500 for x in r) for r in rows)


def problem(art, rows, two=None):
    """What is wrong with the drawing, rows and second page the browser sent, or None."""
    if not isinstance(art, str) or not art.startswith("<svg") or len(art) > ART_LIMIT:
        return "The label drawing did not arrive. Reload the page and try again."
    if not _rows_ok(rows, 1) or two is not None and not (
            isinstance(two, dict) and _rows_ok(two.get("rows"), 0) and isinstance(two.get("notes"), str) and len(two["notes"]) <= 2000):
        return "The proof's details did not arrive. Reload the page and try again."
    return None


def tag_name(inlay):
    """"EOS-241-M830" reads "EOS 241" on the proof; any other name is shown as it is."""
    m = re.fullmatch(r"([A-Za-z]+)-(\d+)(?:-\w+)?", (inlay or "").strip())
    return f"{m[1]} {m[2]}" if m else (inlay or "").strip() or "-"


def _art_height(svg):
    """How tall the drawing is, in inches, when it fills the 7.7 in between the page margins. At most 5.5, so the rows fit."""
    m = re.match(r'<svg\b[^>]*\bviewBox="0 0 (\d+(?:\.\d+)?) (\d+(?:\.\d+)?)"', svg)
    return min(5.5, 7.7 * float(m[2]) / float(m[1])) if m and float(m[1]) else 5.5


def _table(rows):
    return "".join(f"<tr><th>{escape(k)}</th><td>{escape(v)}</td></tr>" for k, v in rows)


def page_html(art_svg, rows, inlay, pf_number, n, two=None):
    return _PAGE.format(art_h=_art_height(art_svg), tag=escape(tag_name(inlay)), art=base64.b64encode(art_svg.encode("utf-8")).decode(),
                        rows=_table(rows), pf=escape(pf_number), n=int(n), two=_second_page(two, pf_number, n))


def make(html):
    """(PDF bytes, None) or (None, what went wrong)."""
    tmp = tempfile.mkdtemp(prefix="jm_proof_")
    try:
        page, pdf = os.path.join(tmp, "proof.html"), os.path.join(tmp, "proof.pdf")
        with open(page, "w", encoding="utf-8") as f:
            f.write(html)
        problem = rollprint.to_pdf(page, pdf, what="proof")
        if problem:
            return None, problem
        with open(pdf, "rb") as f:
            return f.read(), None
    except OSError as e:
        return None, f"The proof PDF could not be made: {explain(e)}"
    finally:
        shutil.rmtree(tmp, ignore_errors=True)

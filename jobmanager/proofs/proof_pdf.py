"""The proof a customer sees (proof_pdf.py): a US Letter page in the MCC layout, made into a PDF by the host's Edge or Chrome.
A label with a rewind orientation also gets a picture of how it comes off the roll.
A faint "RFID" lies in the middle of the page, behind everything else.
It is always one page: the tag passwords, the print settings and the notes go under the other details when the label has them."""
import base64
import math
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
.page{{position:relative;isolation:isolate;width:8.5in;height:11in;overflow:hidden;display:flex;flex-direction:column;padding:.4in}}
.bar{{flex:none;background:#d0d0d0;text-align:center;font-weight:700;font-size:20pt;padding:.13in .2in;margin-bottom:.25in}}
.art{{flex:0 1 {art_h:.2f}in;min-height:1in}}
.art img{{display:block;width:100%;height:100%;object-fit:contain}}
.line{{flex:none;text-align:center;font-weight:700;font-style:italic;font-size:10.5pt;padding:.22in 0 .2in}}
.roll{{flex:none;height:{roll_h:.2f}in;margin-bottom:.1in}}.roll img{{display:block;width:100%;height:100%;object-fit:contain}}
table{{flex:none;margin-bottom:.1in;font-size:{pt:g}pt;border-collapse:collapse;table-layout:fixed;width:7.7in}}
th{{width:3in;text-align:right;font-weight:700;padding:0 .15in 0 0;vertical-align:top}}
td{{text-align:left;overflow-wrap:anywhere;vertical-align:top}}
.foot{{flex:none;margin-top:auto;border-top:1.5pt solid #b0b0b0;padding-top:.05in;font-size:9pt;color:#777}}
.notes{{flex:none;margin:.05in 0 .1in;font-size:9.5pt;line-height:1.35}}.notes b{{font-size:12pt}}.notes p{{white-space:pre-wrap;overflow-wrap:anywhere}}
.mark{{position:absolute;z-index:-1;inset:0;display:flex;align-items:center;justify-content:center;font-weight:700;font-size:210pt;line-height:1;opacity:.05}}
</style></head><body><div class="page">
<div class="bar">RFID Tag: {tag}</div>
<div class="art">{art}</div>
<div class="line">TAG PLACEMENT AS SEEN THROUGH THE FACE OF THE LABEL.{vary}</div>{roll}
<table>{rows}</table>{notes}
<div class="foot">{pf} · v{n}</div>
<div class="mark" aria-hidden="true">RFID</div>
</div></body></html>
"""


def _lines(text, pt):
    """How many lines a value takes in its 4.7 in column, with some room for words that wrap early."""
    wide = sum(.95 if c in "WM@%" else .56 if c.islower() or c in " .,-1" else .74 for c in text) * pt
    return max(1, math.ceil(wide / 338 * 1.1)) if wide > 338 else 1


def _row_size(rows, notes, art_h, roll_h=0):
    """The rows' text size in points: 15, or smaller (down to 10) when more rows or notes have to fit on the one page and
    the drawing would get under 3 in. The lines are counted generously, so nothing runs off the page. The builder refuses
    notes that would not fit even at 10 (label-engine.js, noteRoom)."""
    room = 8 - max(1, min(art_h, 3)) - (roll_h and roll_h + .1)      # inches left by the margins, the bar, the placement line and the footer
    if notes:
        room -= .4 + .178 * sum(max(1, math.ceil(len(x) / 85)) for x in notes.split("\n"))
    pt = 15
    while pt > 10 and sum(_lines(v, pt) for _, v in rows) * pt * 1.4 / 72 > room:
        pt -= .5
    return pt


def _rows_ok(rows, least):
    return isinstance(rows, list) and least <= len(rows) <= 20 and all(
        isinstance(r, list) and len(r) == 2 and all(isinstance(x, str) and len(x) <= 500 for x in r) for r in rows)


def problem(art, rows, two=None, roll=""):
    """What is wrong with the drawing, rows, passwords, print settings and notes (`two`), or roll picture the browser sent, or None."""
    if not all(isinstance(x, str) and x.startswith("<svg") and len(x) <= ART_LIMIT for x in ([art, roll] if roll else [art])):
        return "The label drawing did not arrive. Reload the page and try again."
    if not _rows_ok(rows, 1) or two is not None and not (
            isinstance(two, dict) and _rows_ok(two.get("rows"), 0) and isinstance(two.get("notes"), str) and len(two["notes"]) <= 2000):
        return "The proof's details did not arrive. Reload the page and try again."
    return None


def tag_name(inlay):
    """"EOS-241-M830" reads "EOS 241" on the proof; any other name is shown as it is."""
    m = re.fullmatch(r"([A-Za-z]+)-(\d+)(?:-\w+)?", (inlay or "").strip())
    return f"{m[1]} {m[2]}" if m else (inlay or "").strip() or "-"


def _art_height(svg, most=5.5):
    """How tall a drawing is, in inches, when it fills the 7.7 in between the page margins. At most `most`, so the rows fit."""
    m = re.match(r'<svg\b[^>]*\bviewBox="0 0 (\d+(?:\.\d+)?) (\d+(?:\.\d+)?)"', svg)
    return min(most, 7.7 * float(m[2]) / float(m[1])) if m and float(m[1]) else most


def _image(svg):
    return f'<img alt="" src="data:image/svg+xml;base64,{base64.b64encode(svg.encode("utf-8")).decode()}">'


def _table(rows):
    return "".join(f"<tr><th>{escape(k)}</th><td>{escape(v)}</td></tr>" for k, v in rows)


def page_html(art_svg, rows, inlay, pf_number, n, two=None, roll="", flipped=False):
    """`flipped`: the inlay's orientation was chosen (label-engine.js, placementLine), so the page doesn't say it may vary."""
    more = two or {"rows": [], "notes": ""}
    rows, art_h = [*rows, *more["rows"]], _art_height(art_svg)
    roll_h = _art_height(roll, 1.5) if roll else 0
    notes = f'<div class="notes"><b>Notes</b><p>{escape(more["notes"])}</p></div>' if more["notes"] else ""
    return _PAGE.format(art_h=art_h, tag=escape(tag_name(inlay)), vary="" if flipped else " TAG ORIENTATION MAY VARY.",
                        art=_image(art_svg), roll_h=roll_h, roll=f'<div class="roll">{_image(roll)}</div>' if roll else "",
                        rows=_table(rows), notes=notes, pt=_row_size(rows, more["notes"], art_h, roll_h), pf=escape(pf_number), n=int(n))


def make(html, what="proof"):
    """(PDF bytes, None) or (None, what went wrong)."""
    tmp = tempfile.mkdtemp(prefix="jm_proof_")
    try:
        page, pdf = os.path.join(tmp, "proof.html"), os.path.join(tmp, "proof.pdf")
        with open(page, "w", encoding="utf-8") as f:
            f.write(html)
        problem = rollprint.to_pdf(page, pdf, what=what)
        if problem:
            return None, problem
        with open(pdf, "rb") as f:
            return f.read(), None
    except OSError as e:
        return None, f"The {what} PDF could not be made: {explain(e)}"
    finally:
        shutil.rmtree(tmp, ignore_errors=True)

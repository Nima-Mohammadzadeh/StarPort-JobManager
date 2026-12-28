"""The proof a customer sees (proof_pdf.py): a US Letter page in the MCC layout, made into a PDF by the host's Edge or Chrome.
A second page has how the tags are printed and locked, and boxes for the customer to sign, when the label asks for them."""
import base64
import io
import os
import re
import shutil
import tempfile
from html import escape

from jobmanager.output import rollprint
from pypdf import PdfReader, PdfWriter
from pypdf.errors import PyPdfError
from pypdf.generic import (ArrayObject, DecodedStreamObject, DictionaryObject, FloatObject, NameObject,
                           NumberObject, TextStringObject)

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
.sign{{position:absolute;left:0;top:0;width:8.5in;height:11in;font-size:11pt;line-height:1.3}}.sign *{{position:absolute}}
.sign i{{border:1pt solid #555}}
</style></head><body><div class="page">
<div class="bar">RFID Tag: {tag}</div>
<div class="art"><img alt="" src="data:image/svg+xml;base64,{art}"></div>
<div class="line">TAG PLACEMENT AS SEEN THROUGH THE FACE OF THE LABEL. TAG ORIENTATION MAY VARY.</div>
<table>{rows}</table>
<div class="foot">{pf} · v{n}</div>
</div>{two}</body></html>
"""

# The customer's answer, in inches from the page's top left: (field name, what is printed by it, box left, top, width, height).
# The page draws the boxes and add_form lays the PDF's own fields over them, so it can be answered on paper or on screen.
_SIGN_TOP = 7.3
_TICKS = [("Approved", "Approved as shown", .5, 7.95, .17, .17), ("Changes needed", "Changes needed", 2.9, 7.95, .17, .17)]
_TEXTS = [("Approved By", "Name", 1.3, 8.3, 3.3, .3), ("Approval Date", "Date", 5.6, 8.3, 2.5, .3),
          ("Changes", "Changes", 1.3, 8.7, 6.8, .55)]
_SIGNATURE = ("Signature", "Signature", 1.3, 9.35, 6.8, .6)


def _second_page(two, pf, n):
    if not two:
        return ""
    title = " and ".join([t for t, on in (("Production details", two["rows"] or two["notes"]), ("approval" if two["rows"] or two["notes"] else "Approval", two["sign"])) if on])
    at = lambda tag, x, y, w, h, text="": f'<{tag} style="left:{x:.2f}in;top:{y:.2f}in;width:{w:.2f}in;height:{h:.2f}in">{escape(text)}</{tag}>'
    sign = ""
    if two["sign"]:
        sign = '<div class="sign">' + at("b", .4, _SIGN_TOP, 7.7, .3, "Customer approval") + at(
            "span", .4, _SIGN_TOP + .27, 7.7, .3, "Check the label and every detail on this proof before you approve it.")
        for _, text, x, y, w, h in _TICKS:
            sign += at("i", x, y, w, h) + at("span", x + .27, y - .02, 2, .25, text)
        for _, text, x, y, w, h in [*_TEXTS, _SIGNATURE]:
            sign += at("i", x, y, w, h) + at("span", x - .9 if x < 2 else x - .6, y + .05, .9, .25, text)
        sign += "</div>"
    notes = f'<div class="notes"><b>Notes</b><p>{escape(two["notes"])}</p></div>' if two["notes"] else ""
    return f'<div class="page two"><div class="bar">{title}</div><table>{_table(two["rows"])}</table>{notes}{sign}<div class="foot">{escape(pf)} · v{int(n)}</div></div>'


def add_form(pdf):
    """The PDF with fields the customer can fill in and sign on the second page."""
    out = PdfWriter(clone_from=PdfReader(io.BytesIO(pdf)))
    page, k = out.pages[1], 72
    name, num = NameObject, FloatObject
    fields = ArrayObject()

    def field(title, kind, x, y, w, h, **more):
        top = float(page.mediabox.height)
        f = DictionaryObject({name("/Type"): name("/Annot"), name("/Subtype"): name("/Widget"), name("/FT"): name(kind),
                              name("/T"): TextStringObject(title), name("/F"): NumberObject(4), name("/P"): page.indirect_reference,
                              name("/Rect"): ArrayObject([num(x * k), num(top - (y + h) * k), num((x + w) * k), num(top - y * k)])})
        f.update({name("/" + a): b for a, b in more.items()})
        fields.append(out._add_object(f))

    def mark(draw, side):
        s = DecodedStreamObject()
        s.set_data(draw)
        s.update({name("/Type"): name("/XObject"), name("/Subtype"): name("/Form"), name("/BBox"): ArrayObject([num(0), num(0), num(side), num(side)])})
        return out._add_object(s)

    for title, _, x, y, w, h in _TICKS:
        side = w * k
        cross = f"1.4 w 2.5 2.5 m {side - 2.5:.2f} {side - 2.5:.2f} l S 2.5 {side - 2.5:.2f} m {side - 2.5:.2f} 2.5 l S".encode()
        field(title, "/Btn", x, y, w, h, V=name("/Off"), AS=name("/Off"), DA=TextStringObject("/ZaDb 0 Tf 0 g"),
              MK=DictionaryObject({name("/CA"): TextStringObject("8")}),
              AP=DictionaryObject({name("/N"): DictionaryObject({name("/Yes"): mark(cross, side), name("/Off"): mark(b"", side)})}))
    for title, _, x, y, w, h in _TEXTS:
        field(title, "/Tx", x, y, w, h, DA=TextStringObject("/Helv 11 Tf 0 g"), Ff=NumberObject(4096 if title == "Changes" else 0))
    title, _, x, y, w, h = _SIGNATURE
    field(title, "/Sig", x, y, w, h)
    page[name("/Annots")] = ArrayObject([*(page.get("/Annots") or []), *fields])
    font = lambda base: out._add_object(DictionaryObject({name("/Type"): name("/Font"), name("/Subtype"): name("/Type1"), name("/BaseFont"): name(base)}))
    out._root_object[name("/AcroForm")] = out._add_object(DictionaryObject({
        name("/Fields"): fields, name("/DA"): TextStringObject("/Helv 11 Tf 0 g"),
        name("/DR"): DictionaryObject({name("/Font"): DictionaryObject({name("/Helv"): font("/Helvetica"), name("/ZaDb"): font("/ZapfDingbats")})})}))
    buf = io.BytesIO()
    out.write(buf)
    return buf.getvalue()


def _rows_ok(rows, least):
    return isinstance(rows, list) and least <= len(rows) <= 20 and all(
        isinstance(r, list) and len(r) == 2 and all(isinstance(x, str) and len(x) <= 500 for x in r) for r in rows)


def problem(art, rows, two=None):
    """What is wrong with the drawing, rows and second page the browser sent, or None."""
    if not isinstance(art, str) or not art.startswith("<svg") or len(art) > ART_LIMIT:
        return "The label drawing did not arrive. Reload the page and try again."
    if not _rows_ok(rows, 1) or two is not None and not (
            isinstance(two, dict) and _rows_ok(two.get("rows"), 0) and isinstance(two.get("notes"), str) and len(two["notes"]) <= 2000
            and isinstance(two.get("sign"), bool)):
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


def make(html, form=False):
    """(PDF bytes, None) or (None, what went wrong). `form` adds the fields the customer fills in."""
    tmp = tempfile.mkdtemp(prefix="jm_proof_")
    try:
        page, pdf = os.path.join(tmp, "proof.html"), os.path.join(tmp, "proof.pdf")
        with open(page, "w", encoding="utf-8") as f:
            f.write(html)
        problem = rollprint.to_pdf(page, pdf, what="proof")
        if problem:
            return None, problem
        with open(pdf, "rb") as f:
            made = f.read()
        return (add_form(made) if form else made), None
    except (OSError, PyPdfError, IndexError) as e:
        return None, f"The proof PDF could not be made: {explain(e)}"
    finally:
        shutil.rmtree(tmp, ignore_errors=True)

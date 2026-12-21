"""Build the fillable Printing & Encoding Proof template (templates/Proof_Template.pdf).

Two landscape Letter pages:
  1. Proof: label snippet, job details, print & encoding specifications, customer approval.
  2. Encoding Breakdown: EPC, bit map, bit-field table, sample tag sequence.
Field names are what Proof Library reads (app/proof_info.py FORM_FIELDS) and what
app/proof_builder.py fills. Do not rename them.

Dev tool only (needs reportlab and pypdf): python3 tools/build_proof_template.py [out.pdf]
"""
import io, sys
from pathlib import Path
from reportlab.lib.colors import Color, HexColor, black, white
from reportlab.pdfgen import canvas
from pypdf import PdfReader, PdfWriter
from pypdf.generic import (ArrayObject, BooleanObject, DecodedStreamObject, DictionaryObject, FloatObject,
                           NameObject, NumberObject, TextStringObject)

OUT = Path(sys.argv[1]) if len(sys.argv) > 1 else Path(__file__).resolve().parents[1] / 'templates' / 'Proof_Template.pdf'
W, H = 792, 612
NAVY = HexColor('#102c3d'); ACCENT = HexColor('#1f7a8c'); INK = HexColor('#1b1f23'); MUTED = HexColor('#5f6b76')
RULE = HexColor('#c9d2da'); FILL = HexColor('#eef4f8'); RED = HexColor('#c62828')
M = 30                      # page margin
ENC_ROWS, SEQ_ROWS = 8, 5
BUTTONS = []                # (page index, name, caption, rect)
SIGS = []                   # (page index, name, rect)


def header(c, title, sub):
    c.setFillColor(NAVY); c.rect(0, H - 64, W, 64, stroke=0, fill=1)
    c.setFillColor(ACCENT); c.rect(0, H - 68, W, 4, stroke=0, fill=1)
    c.setFillColor(white); c.setFont('Helvetica-Bold', 20); c.drawString(M, H - 38, title)
    c.setFont('Helvetica', 9); c.setFillColor(HexColor('#b8c7d1')); c.drawString(M, H - 53, sub)
    c.setFillColor(INK)


def footer(c, page):
    c.setStrokeColor(RULE); c.setLineWidth(0.5); c.line(M, 30, W - M, 30)
    c.setFont('Helvetica', 7); c.setFillColor(MUTED)
    c.drawString(M, 19, 'Please review all text, barcode and encoding data carefully. Production begins only after signed approval. '
                        'On-screen colors may vary from the printed label.')
    c.drawRightString(W - M, 19, f'Page {page} of 2'); c.setFillColor(INK)


def section(c, x, y, w, title):
    c.setFont('Helvetica-Bold', 9); c.setFillColor(ACCENT); c.drawString(x, y, title.upper())
    c.setStrokeColor(RULE); c.setLineWidth(0.75); c.line(x, y - 4, x + w, y - 4); c.setFillColor(INK)


def build_pages():
    buf = io.BytesIO()
    c = canvas.Canvas(buf, pagesize=(W, H))
    c.setTitle('Printing & Encoding Proof'); c.setAuthor('Proof Library'); c.setSubject('Proof template V2')
    form = c.acroForm

    def field(name, x, y, w, h=16, size=10, tip='', font='Helvetica', multiline=False, align=0, color=INK, fill=FILL):
        form.textfield(name=name, tooltip=tip or name, x=x, y=y, width=w, height=h, fontName=font, fontSize=size,
                       borderWidth=0, fillColor=fill, textColor=color, forceBorder=False,
                       fieldFlags='multiline' if multiline else '')

    def stacked(label, name, x, y, w, tip='', size=10):
        """Small caps label above a field; y is the field bottom."""
        c.setFont('Helvetica-Bold', 6.5); c.setFillColor(MUTED); c.drawString(x, y + 19, label.upper()); c.setFillColor(INK)
        field(name, x, y, w, tip=tip, size=size)

    # ---------------- Page 1: the proof ----------------
    header(c, 'PRINTING & ENCODING PROOF', 'Please review and approve. Reference the Proof ID on all reorders.')
    # Proof ID block in the header
    c.setFillColor(HexColor('#b8c7d1')); c.setFont('Helvetica-Bold', 7)
    c.drawString(W - M - 250, H - 22, 'PROOF ID'); c.drawString(W - M - 100, H - 22, 'PROOF DATE')
    field('Proof ID', W - M - 250, H - 46, 140, h=18, size=12, font='Helvetica-Bold', color=white, fill=HexColor('#1d4459'),
          tip='Proof ID customers quote on reorders')
    field('Proof Date', W - M - 100, H - 46, 100, h=18, size=11, color=white, fill=HexColor('#1d4459'), tip='Date of this proof')

    top = H - 92
    lx, lw = M, 452                      # left column
    rx = M + lw + 18; rw = W - M - rx    # right column

    section(c, lx, top, lw, 'Label')
    snip = (lx, 268, lx + lw, top - 12)
    BUTTONS.append((0, 'Label Snippet', 'Click to add the label snippet (image or PDF)', snip))

    section(c, lx, 248, lw, 'Print & Encoding Specifications')
    specs = [('Encoding Scheme', 'Encoding Scheme'), ('Inlay', 'Inlay'), ('Barcode Type', 'Barcode Type'),
             ('Human Readable', 'Human Readable'), ('Font Type and Size', 'Font Type and Size'), ('Print', 'Print'),
             ('Print Color (colored ribbon)', 'Print Color'),
             ('Printer Speed', 'Printer Speed'), ('Printer Darkness', 'Printer Darkness'),
             ('Starting Serial', 'Starting Serial'), ('Rewind Orientation', 'Rewind Orientation')]
    tips = {'Print Color': 'Colored ribbon: Blue, Silver, Gold, Red or White. Blank = standard black ribbon'}
    cw = (lw - 24) / 3
    for i, (label, name) in enumerate(specs):
        col, row = i % 3, i // 3
        x = lx + col * (cw + 12)
        stacked(label, name, x, 208 - row * 36, lx + lw - x if i == len(specs) - 1 else cw, tip=tips.get(name, ''))
    # RFID tag lock: lock state plus the kill and access passwords the encoder writes (Brett, 2026-12-18)
    lock = [('Tag Lock', 'Tag Lock', 'Locked or Unlocked, Permanent or Non-permanent, e.g. Locked - Permanent'),
            ('Kill Password (hex)', 'Kill Password', 'Kill password, 8 hex digits, e.g. 00000000'),
            ('Access Password (hex)', 'Access Password', 'Access password, 8 hex digits, e.g. 1A2B3C4D')]
    for col, (label, name, tip) in enumerate(lock):
        stacked(label, name, lx + col * (cw + 12), 208 - 4 * 36, cw, tip=tip)

    section(c, rx, top, rw, 'Job Details')
    job = [('Customer', 'Customer', 'Customer name as used in Proof Library'),
           ('Part Description', 'Part Description', 'Short item description'),
           ('Item Number / UPC', 'UPC or Item Number', 'UPC (8-14 digits) or the item / part number'),
           ('Label Size', 'Label Size', 'Actual printed label size, e.g. 4 x 6 in'),
           ('PO Number', 'PO', 'Customer purchase order')]
    y = top - 40
    for label, name, tip in job:
        stacked(label, name, rx, y, rw, tip); y -= 34
    stacked('EPC (first tag)', 'EPC Hex', rx, y, rw, 'First tag EPC in hex; full breakdown on page 2', size=9)
    c.setFont('Helvetica-Oblique', 7); c.setFillColor(MUTED); c.drawString(rx, y - 10, 'Full encoding breakdown on page 2.'); c.setFillColor(INK)

    # Approval box
    bx, by, bw, bh = rx, 40, rw, y - 58
    c.setStrokeColor(ACCENT); c.setLineWidth(1); c.setFillColor(HexColor('#f7fafc')); c.roundRect(bx, by, bw, bh, 4, stroke=1, fill=1)
    c.setFillColor(ACCENT); c.setFont('Helvetica-Bold', 9); c.drawString(bx + 10, by + bh - 16, 'CUSTOMER APPROVAL'); c.setFillColor(INK)
    oy = by + bh - 34
    for i, (val, text) in enumerate([('Approved', 'Approved as shown'), ('Approved with changes', 'Approved with changes noted'),
                                     ('Not approved', 'Not approved, please revise')]):
        form.radio(name='Approval Status', value=val.replace(' ', '_'), selected=False, x=bx + 10, y=oy - i * 15, size=10,
                   buttonStyle='circle', borderColor=ACCENT, fillColor=white, textColor=ACCENT, borderWidth=1,
                   tooltip='Approval decision')
        c.setFont('Helvetica', 9); c.drawString(bx + 26, oy - i * 15 + 2, text)
    iy = oy - 2 * 15 - 30
    stacked('Changes requested', 'Changes Requested', bx + 10, iy, bw - 20, 'Describe any changes', size=9)
    iy -= 32
    half = (bw - 30) / 2
    stacked('Approved by', 'Approved By', bx + 10, iy, half, 'Name of the customer contact who approved this proof')
    stacked('Date approved', 'Approval Date', bx + 20 + half, iy, half, 'Date approved (mm/dd/yyyy)')
    iy -= 34
    c.setFont('Helvetica-Bold', 6.5); c.setFillColor(MUTED); c.drawString(bx + 10, iy + 23, 'SIGNATURE'); c.setFillColor(INK)
    c.setStrokeColor(INK); c.setLineWidth(0.5); c.line(bx + 10, iy, bx + bw - 10, iy)
    SIGS.append((0, 'Customer Signature', (bx + 10, iy, bx + bw - 10, iy + 20)))
    # Internal fields, small, inside the approval box
    c.setStrokeColor(RULE); c.setLineWidth(0.5); c.line(bx + 10, by + 40, bx + bw - 10, by + 40)
    c.setFont('Helvetica-Bold', 6); c.setFillColor(MUTED)
    c.drawString(bx + 10, by + 30, 'INTERNAL: ITEM TYPE'); c.drawString(bx + 104, by + 30, 'REPLACES PROOF ID')
    c.setFillColor(INK)
    form.choice(name='Item Type', tooltip='UPC or Non-UPC', value=' ', options=[' ', 'UPC', 'Non-UPC'],
                x=bx + 10, y=by + 12, width=84, height=13, fontName='Helvetica', fontSize=8, borderWidth=0, fillColor=FILL,
                fieldFlags='combo')
    field('Replaces Proof ID', bx + 104, by + 12, bw - 114, h=13, size=8, tip='Proof ID this proof updates. Blank for a new item')
    footer(c, 1)
    c.showPage()

    # ---------------- Page 2: encoding breakdown ----------------
    header(c, 'ENCODING BREAKDOWN', 'How each RFID tag in this order is encoded. The EPC is what a reader returns from the tag, in hex.')
    c.setFillColor(HexColor('#b8c7d1')); c.setFont('Helvetica-Bold', 7); c.drawString(W - M - 250, H - 22, 'SCHEME')
    field('Breakdown Scheme', W - M - 250, H - 46, 250, h=18, size=12, font='Helvetica-Bold', color=white,
          fill=HexColor('#1d4459'), tip='Encoding scheme, e.g. SGTIN-96')
    top = H - 92
    tx, tw = M, W - 2 * M
    section(c, tx, top, tw, 'EPC (first tag)')
    field('Breakdown EPC', tx, top - 32, tw, h=20, size=14, font='Courier-Bold', tip='EPC in hexadecimal')
    stacked('Tag URI', 'Breakdown URI', tx, top - 70, tw * 0.62, size=8)
    stacked('GS1 key / ID', 'Breakdown GTIN', tx + tw * 0.62 + 10, top - 70, tw * 0.38 - 10, size=9)
    # Bit map area (drawn by the proof builder)
    c.setFont('Helvetica-Bold', 6.5); c.setFillColor(MUTED); c.drawString(tx, top - 86, 'BIT MAP'); c.setFillColor(INK)
    c.setStrokeColor(RULE); c.setDash(2, 2); c.rect(tx, top - 112, tw, 20, stroke=1, fill=0); c.setDash()
    BITMAP = (tx, top - 112, tw, 20)

    ty = top - 130
    section(c, tx, ty, tw, 'Bit Fields')
    cols = [('Field', 110), ('Bits', 34), ('Binary', 290), ('Value', 120), ('Meaning', tw - 554 - 8)]
    hx = tx; c.setFillColor(NAVY); c.rect(tx, ty - 24, tw, 14, stroke=0, fill=1); c.setFillColor(white); c.setFont('Helvetica-Bold', 7.5)
    for name, wcol in cols:
        c.drawString(hx + 4, ty - 20, name.upper()); hx += wcol + 2
    c.setFillColor(INK)
    ry = ty - 42
    for r in range(1, ENC_ROWS + 1):
        if r % 2 == 0:
            c.setFillColor(HexColor('#f4f7f9')); c.rect(tx, ry - 2, tw, 18, stroke=0, fill=1); c.setFillColor(INK)
        hx = tx
        for (name, wcol), font, size in zip(cols, ['Helvetica-Bold', 'Helvetica', 'Courier', 'Courier', 'Helvetica'], [8.5, 8.5, 7, 8.5, 8]):
            field(f'Enc {name} {r}', hx + 2, ry, wcol, h=14, size=size, font=font, fill=white if r % 2 else HexColor('#f4f7f9'))
            hx += wcol + 2
        ry -= 19
    ty = ry - 8
    section(c, tx, ty, tw, 'Sample Tag Sequence')
    c.setFont('Helvetica-Bold', 6.5); c.setFillColor(MUTED); c.drawString(tx, ty - 16, 'TAG'); c.drawString(tx + 30, ty - 16, 'SERIAL')
    c.drawString(tx + 130, ty - 16, 'EPC (HEX)'); c.setFillColor(INK)
    sy = ty - 34
    for r in range(1, SEQ_ROWS + 1):
        c.setFont('Helvetica', 8); c.drawString(tx + 4, sy + 4, str(r))
        field(f'Seq Serial {r}', tx + 30, sy, 92, h=13, size=8)
        field(f'Seq EPC {r}', tx + 130, sy, tw - 130, h=13, size=8, font='Courier')
        sy -= 16
    # V2.24: production notes from the Label Spec Builder (special instructions to finish the job)
    section(c, tx, sy - 1, tw, 'Production Notes')
    field('Production Notes', tx, 36, tw, h=sy - 36 - 10, size=8, multiline=True,
          tip='Special instructions needed to finish this job (packing, roll size, core, cores per box, etc.)')

    footer(c, 2)
    c.showPage(); c.save()
    return buf.getvalue(), BITMAP


def js(code):
    return DictionaryObject({NameObject('/S'): NameObject('/JavaScript'), NameObject('/JS'): TextStringObject(code)})


def helv():
    return DictionaryObject({NameObject('/Type'): NameObject('/Font'), NameObject('/Subtype'): NameObject('/Type1'),
                             NameObject('/BaseFont'): NameObject('/Helvetica'), NameObject('/Encoding'): NameObject('/WinAnsiEncoding')})


def xobject(w, content, bbox):
    s = DecodedStreamObject(); s.set_data(content.encode('latin-1'))
    s.update({NameObject('/Type'): NameObject('/XObject'), NameObject('/Subtype'): NameObject('/Form'),
              NameObject('/BBox'): ArrayObject([FloatObject(v) for v in bbox]),
              NameObject('/Resources'): DictionaryObject({NameObject('/Font'): DictionaryObject({NameObject('/Helv'): helv()})})})
    return w._add_object(s)


def build():
    data, bitmap = build_pages()
    w = PdfWriter(clone_from=PdfReader(io.BytesIO(data)))
    acro = w._root_object['/AcroForm']; fields = acro['/Fields']
    # Default resources: every font the fields' /DA use, so any viewer or pypdf can draw values.
    dr = acro.setdefault(NameObject('/DR'), DictionaryObject()).get_object()
    fonts = dr.setdefault(NameObject('/Font'), DictionaryObject()).get_object()
    for key, base in (('/Helv', '/Helvetica'), ('/HeBo', '/Helvetica-Bold'), ('/Cour', '/Courier'), ('/CoBo', '/Courier-Bold'),
                      ('/ZaDb', '/ZapfDingbats')):
        if key not in fonts:
            f = helv(); f[NameObject('/BaseFont')] = NameObject(base)
            if base == '/ZapfDingbats':
                del f['/Encoding']
            fonts[NameObject(key)] = w._add_object(f)
    for pg in w.pages:
        for a in pg.get('/Annots', []):
            f = a.get_object()
            if f.get('/T') in ('Approval Date', 'Proof Date'):
                f[NameObject('/AA')] = DictionaryObject({NameObject('/F'): js('AFDate_FormatEx("mm/dd/yyyy");'),
                                                         NameObject('/K'): js('AFDate_KeystrokeEx("mm/dd/yyyy");')})
    for pi, name, caption, (x0, y0, x1, y1) in BUTTONS:
        pg = w.pages[pi]; bw, bh = x1 - x0, y1 - y0
        tw = len(caption) * 4.4
        ap = (f'0.965 0.976 0.984 rg 0 0 {bw} {bh} re f 0.62 0.69 0.75 RG 1 w [5 4] 0 d 1 1 {bw-2} {bh-2} re S '
              f'BT /Helv 9 Tf 0.37 0.42 0.46 rg {max(4, (bw - tw) / 2):.1f} {bh / 2 - 3:.1f} Td ({caption}) Tj ET')
        btn = DictionaryObject({
            NameObject('/Type'): NameObject('/Annot'), NameObject('/Subtype'): NameObject('/Widget'),
            NameObject('/FT'): NameObject('/Btn'), NameObject('/Ff'): NumberObject(65536),
            NameObject('/T'): TextStringObject(name), NameObject('/TU'): TextStringObject(caption),
            NameObject('/Rect'): ArrayObject([FloatObject(v) for v in (x0, y0, x1, y1)]),
            NameObject('/F'): NumberObject(4), NameObject('/P'): pg.indirect_reference,
            NameObject('/DA'): TextStringObject('/Helv 9 Tf 0.37 0.42 0.46 rg'),
            NameObject('/MK'): DictionaryObject({
                NameObject('/CA'): TextStringObject(caption), NameObject('/TP'): NumberObject(0),
                NameObject('/IF'): DictionaryObject({NameObject('/SW'): NameObject('/A'), NameObject('/S'): NameObject('/P'),
                                                     NameObject('/A'): ArrayObject([FloatObject(0.5), FloatObject(0.5)]),
                                                     NameObject('/FB'): BooleanObject(True)})}),
            NameObject('/AP'): DictionaryObject({NameObject('/N'): xobject(w, ap, (0, 0, bw, bh))}),
            NameObject('/A'): js('if (event.target.buttonImportIcon() == 0) event.target.buttonPosition = position.iconOnly;'),
        })
        ref = w._add_object(btn); pg['/Annots'].append(ref); fields.append(ref)
    for pi, name, rect in SIGS:
        pg = w.pages[pi]
        sig = DictionaryObject({
            NameObject('/Type'): NameObject('/Annot'), NameObject('/Subtype'): NameObject('/Widget'),
            NameObject('/FT'): NameObject('/Sig'), NameObject('/T'): TextStringObject(name),
            NameObject('/TU'): TextStringObject('Customer signature'), NameObject('/F'): NumberObject(4),
            NameObject('/Rect'): ArrayObject([FloatObject(v) for v in rect]), NameObject('/P'): pg.indirect_reference})
        ref = w._add_object(sig); pg['/Annots'].append(ref); fields.append(ref)
    # Where the proof builder draws the bit map (page 2), stored for app/proof_builder.py.
    w._root_object[NameObject('/ProofLibraryBitMap')] = ArrayObject([FloatObject(v) for v in bitmap])
    w.set_need_appearances_writer(True)
    w.add_metadata({'/Title': 'Printing & Encoding Proof', '/Subject': 'Proof Library proof template V2'})
    OUT.parent.mkdir(parents=True, exist_ok=True)
    with OUT.open('wb') as f:
        w.write(f)
    print(OUT)


if __name__ == '__main__':
    build()

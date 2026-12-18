"""V2.23 proof builder: fills templates/Proof_Template.pdf into a finished proof.

build_proof(values, out, label_image=None, scan_images=(), encoding=None)
  values      {field name: text}, e.g. {'Customer': 'Acme Foods', 'Label Size': '4 x 2 in'}
  label_image JPEG, PNG or PDF of the label snippet (page 1)
  scan_images kept for compatibility; the current template has no photo boxes on page 2
  encoding    inputs for encoding_breakdown.breakdown() (EPC hex, or UPC + serial)
The result stays a fillable PDF: Proof Library reads its fields, and the team
or the customer can still edit it in Acrobat. Uses only the bundled pypdf.
"""
from __future__ import annotations
import struct, zlib
from datetime import date
from pathlib import Path

HERE = Path(__file__).resolve().parent
TEMPLATE = HERE.parent / 'templates' / 'Proof_Template.pdf'
ENC_ROWS, SEQ_ROWS = 8, 5
# Bit map colours per field (header, filter, partition, prefix, item, serial, extra...)
COLOURS = ['0.063 0.173 0.239', '0.122 0.478 0.549', '0.4 0.6 0.69', '0.85 0.55 0.2', '0.55 0.35 0.65', '0.3 0.6 0.35',
           '0.6 0.6 0.6', '0.45 0.45 0.45']


# ---------- images (no Pillow on the host: JPEG and PNG are embedded directly) ----------
def _jpeg(data):
    i = 2
    while i < len(data):
        if data[i] != 0xFF:
            raise ValueError('Not a valid JPEG file')
        marker = data[i + 1]
        if marker in (0xD8, 0x01) or 0xD0 <= marker <= 0xD7:
            i += 2; continue
        length = struct.unpack('>H', data[i + 2:i + 4])[0]
        if marker in (0xC0, 0xC1, 0xC2):
            h, w = struct.unpack('>HH', data[i + 5:i + 9]); comps = data[i + 9]
            space = {1: '/DeviceGray', 3: '/DeviceRGB', 4: '/DeviceCMYK'}[comps]
            extra = {'/Decode': [1, 0, 1, 0, 1, 0, 1, 0]} if comps == 4 else {}
            return w, h, space, data, '/DCTDecode', None, extra
        i += 2 + length
    raise ValueError('JPEG size not found')


def _png(data):
    if data[:8] != b'\x89PNG\r\n\x1a\n':
        raise ValueError('Not a valid PNG file')
    i, idat, plte, trns = 8, b'', None, None
    while i < len(data):
        n = struct.unpack('>I', data[i:i + 4])[0]; kind = data[i + 4:i + 8]; body = data[i + 8:i + 8 + n]; i += 12 + n
        if kind == b'IHDR':
            w, h, depth, ctype, _, _, interlace = struct.unpack('>IIBBBBB', body)
        elif kind == b'PLTE':
            plte = body
        elif kind == b'IDAT':
            idat += body
    if depth != 8 or interlace:
        raise ValueError('Use an 8-bit, non-interlaced PNG or a JPEG')
    channels = {0: 1, 2: 3, 3: 1, 4: 2, 6: 4}[ctype]
    if ctype in (0, 2, 3):  # no alpha: PNG data is already PDF Flate with PNG predictors
        parms = {'/Predictor': 15, '/Colors': channels, '/BitsPerComponent': 8, '/Columns': w}
        space = '/DeviceGray' if ctype == 0 else '/DeviceRGB' if ctype == 2 else ('/Indexed', plte)
        return w, h, space, idat, '/FlateDecode', parms, {}
    # Alpha: unfilter, drop alpha onto white.
    raw = zlib.decompress(idat); stride = w * channels; out = bytearray(); prev = bytearray(stride); p = 0
    for _ in range(h):
        f = raw[p]; line = bytearray(raw[p + 1:p + 1 + stride]); p += 1 + stride
        for x in range(stride):
            a = line[x - channels] if x >= channels else 0; b = prev[x]; c = prev[x - channels] if x >= channels else 0
            if f == 1: line[x] = (line[x] + a) & 255
            elif f == 2: line[x] = (line[x] + b) & 255
            elif f == 3: line[x] = (line[x] + (a + b) // 2) & 255
            elif f == 4:
                pa, pb, pc = abs(b - c), abs(a - c), abs(a + b - 2 * c)
                line[x] = (line[x] + (a if pa <= pb and pa <= pc else b if pb <= pc else c)) & 255
        prev = line
        for x in range(0, stride, channels):
            alpha = line[x + channels - 1]
            for k in range(channels - 1):
                out.append((line[x + k] * alpha + 255 * (255 - alpha)) // 255)
    return w, h, '/DeviceGray' if ctype == 4 else '/DeviceRGB', zlib.compress(bytes(out)), '/FlateDecode', None, {}


def _image_xobject(writer, path):
    from pypdf.generic import (ArrayObject, ByteStringObject, DictionaryObject, NameObject, NumberObject, StreamObject)
    data = Path(path).read_bytes()
    w, h, space, stream, filt, parms, extra = (_png if data[:4] == b'\x89PNG' else _jpeg)(data)
    s = StreamObject(); s._data = stream
    if isinstance(space, tuple):
        pal = space[1]
        space = ArrayObject([NameObject('/Indexed'), NameObject('/DeviceRGB'), NumberObject(len(pal) // 3 - 1), ByteStringObject(pal)])
    else:
        space = NameObject(space)
    s.update({NameObject('/Type'): NameObject('/XObject'), NameObject('/Subtype'): NameObject('/Image'),
              NameObject('/Width'): NumberObject(w), NameObject('/Height'): NumberObject(h),
              NameObject('/ColorSpace'): space, NameObject('/BitsPerComponent'): NumberObject(8),
              NameObject('/Filter'): NameObject(filt)})
    if parms:
        s[NameObject('/DecodeParms')] = DictionaryObject({NameObject(k): NumberObject(v) for k, v in parms.items()})
    for k, v in extra.items():
        s[NameObject(k)] = ArrayObject([NumberObject(x) for x in v])
    return writer._add_object(s), w, h


def _pdf_xobject(writer, path):
    """First page of a PDF as a form XObject (for a label snippet exported as PDF)."""
    from pypdf import PdfReader
    from pypdf.generic import ArrayObject, FloatObject, NameObject, StreamObject
    src = PdfReader(str(path)).pages[0]
    box = [float(v) for v in src.mediabox]
    s = StreamObject(); s._data = src.get_contents().get_data() if src.get_contents() else b''
    s.update({NameObject('/Type'): NameObject('/XObject'), NameObject('/Subtype'): NameObject('/Form'),
              NameObject('/BBox'): ArrayObject([FloatObject(v) for v in box]),
              NameObject('/Resources'): writer._add_object(src['/Resources'].get_object().clone(writer)) if '/Resources' in src else ArrayObject()})
    return writer._add_object(s), box[2] - box[0], box[3] - box[1], box[0], box[1]


def place_image(writer, widget, path):
    """Show the picture in a photo button, scaled to fit and centred."""
    from pypdf.generic import DecodedStreamObject, DictionaryObject, FloatObject, ArrayObject, NameObject, NumberObject
    x0, y0, x1, y1 = [float(v) for v in widget['/Rect']]; bw, bh = x1 - x0, y1 - y0
    if Path(path).suffix.lower() == '.pdf':
        ref, iw, ih, ox, oy = _pdf_xobject(writer, path); kind = 'form'
    else:
        ref, iw, ih = _image_xobject(writer, path); ox = oy = 0; kind = 'image'
    pad = 4; scale = min((bw - 2 * pad) / iw, (bh - 2 * pad) / ih)
    dw, dh = iw * scale, ih * scale; dx, dy = (bw - dw) / 2, (bh - dh) / 2
    if kind == 'image':
        content = f'q {dw:.3f} 0 0 {dh:.3f} {dx:.3f} {dy:.3f} cm /Im0 Do Q'
    else:
        content = f'q {scale:.5f} 0 0 {scale:.5f} {dx - ox * scale:.3f} {dy - oy * scale:.3f} cm /Im0 Do Q'
    ap = DecodedStreamObject(); ap.set_data(content.encode())
    ap.update({NameObject('/Type'): NameObject('/XObject'), NameObject('/Subtype'): NameObject('/Form'),
               NameObject('/BBox'): ArrayObject([FloatObject(0), FloatObject(0), FloatObject(bw), FloatObject(bh)]),
               NameObject('/Resources'): DictionaryObject({NameObject('/XObject'): DictionaryObject({NameObject('/Im0'): ref})})})
    apref = writer._add_object(ap)
    widget[NameObject('/AP')] = DictionaryObject({NameObject('/N'): apref})
    mk = widget.setdefault(NameObject('/MK'), DictionaryObject())
    mk[NameObject('/I')] = apref; mk[NameObject('/TP')] = NumberObject(1)


def _bitmap(writer, rows):
    """Coloured 96-bit bar on page 2, one block per field, drawn into the page."""
    from pypdf.generic import DecodedStreamObject, DictionaryObject, NameObject
    box = writer._root_object.get('/ProofLibraryBitMap')
    total = sum(int(r.get('bits') or 0) for r in rows)
    if not box or not total:
        return
    x, y, w, h = [float(v) for v in box]; ops = []; cx = x
    for i, r in enumerate(rows):
        bw = w * int(r.get('bits') or 0) / total
        ops.append(f'{COLOURS[i % len(COLOURS)]} rg {cx:.2f} {y:.2f} {bw:.2f} {h:.2f} re f')
        label = f"{r.get('field', '')} ({r.get('bits')})"
        size = 6.5
        if len(label) * size * 0.5 > bw - 4:
            label = str(r.get('bits'))
        if len(label) * size * 0.5 <= bw - 2:
            ops.append(f'BT /PLHelv {size} Tf 1 g {cx + 3:.2f} {y + h / 2 - 2.2:.2f} Td ({_esc(label)}) Tj ET')
        cx += bw
    page = writer.pages[1]
    res = page['/Resources'].get_object()
    fonts = res.setdefault(NameObject('/Font'), DictionaryObject())
    fonts.get_object()[NameObject('/PLHelv')] = DictionaryObject({
        NameObject('/Type'): NameObject('/Font'), NameObject('/Subtype'): NameObject('/Type1'),
        NameObject('/BaseFont'): NameObject('/Helvetica-Bold'), NameObject('/Encoding'): NameObject('/WinAnsiEncoding')})
    from pypdf.generic import ArrayObject
    before = DecodedStreamObject(); before.set_data(b'q\n')
    s = DecodedStreamObject(); s.set_data(('\nQ q ' + ' '.join(ops) + ' Q').encode('latin-1'))
    raw = page.raw_get('/Contents')
    original = list(raw.get_object()) if isinstance(raw.get_object(), ArrayObject) else [raw]
    page[NameObject('/Contents')] = ArrayObject([writer._add_object(before), *original, writer._add_object(s)])


def _esc(s):
    return str(s).replace('\\', '\\\\').replace('(', '\\(').replace(')', '\\)').encode('latin-1', 'replace').decode('latin-1')


def encoding_values(encoding):
    """Form values for page 2 (and the first EPC on page 1) from encoding_breakdown."""
    import encoding_breakdown
    b = encoding_breakdown.breakdown(encoding)
    v = {'Breakdown Scheme': b.get('scheme', ''), 'Encoding Scheme': b.get('scheme', ''),
         'Breakdown EPC': b.get('epc_hex', ''), 'EPC Hex': b.get('epc_hex', ''),
         'Breakdown URI': b.get('uri', ''), 'Breakdown GTIN': b.get('gtin', '')}
    for i, r in enumerate(b.get('rows', [])[:ENC_ROWS], 1):
        v.update({f'Enc Field {i}': r.get('field', ''), f'Enc Bits {i}': str(r.get('bits', '')),
                  f'Enc Binary {i}': r.get('binary', ''), f'Enc Value {i}': r.get('value', ''),
                  f'Enc Meaning {i}': r.get('meaning', '')})
    for i, t in enumerate(b.get('tags', [])[:SEQ_ROWS], 1):
        v.update({f'Seq Serial {i}': t.get('serial', ''), f'Seq EPC {i}': t.get('epc_hex', '')})
    if b.get('scheme') == 'SGTIN-96' and b.get('gtin'):
        g = b['gtin']; v['UPC or Item Number'] = g[2:] if g.startswith('00') else g; v['Item Type'] = 'UPC'
    if b.get('tags') and not encoding.get('keep_starting_serial'):
        v['Starting Serial'] = b['tags'][0]['serial']
    return v, b


def build_proof(values, out, label_image=None, scan_images=(), encoding=None, template=TEMPLATE):
    from pypdf import PdfReader, PdfWriter
    values = {k: str(v) for k, v in (values or {}).items() if v not in (None, '')}
    breakdown = None
    if encoding:
        enc, breakdown = encoding_values(encoding)
        values = {**enc, **values}
    values.setdefault('Proof Date', date.today().strftime('%m/%d/%Y'))
    w = PdfWriter(clone_from=PdfReader(str(template)))
    names = set(PdfReader(str(template)).get_fields())
    unknown = sorted(set(values) - names)
    if unknown:
        raise ValueError('Not fields on the proof template: ' + ', '.join(unknown))
    for page in w.pages:
        w.update_page_form_field_values(page, values, auto_regenerate=False)
    pics = {'Label Snippet': label_image}
    for i, p in enumerate(list(scan_images)[:2], 1):
        pics[f'Scan Photo {i}'] = p
    for page in w.pages:
        for a in page.get('/Annots', []):
            f = a.get_object()
            if pics.get(f.get('/T')):
                place_image(w, f, pics[f['/T']])
    if breakdown:
        _bitmap(w, breakdown.get('rows', []))
    w.set_need_appearances_writer(True)
    out = Path(out); out.parent.mkdir(parents=True, exist_ok=True)
    tmp = out.with_name(out.name + '.part')
    with tmp.open('wb') as f:
        w.write(f)
    tmp.replace(out)
    return out

"""Encoding breakdown for the proof builder, using Brett's EPC engine (epc_engine.py).

The proof builder only calls breakdown(inputs) and uses the dictionary it returns.
Encoding and decoding rules live in epc_engine.py; this file only lays the result
out as proof rows.

inputs (strings, any may be blank):
    epc_hex                 EPC of the first tag in hex (decoded as-is), or else:
    scheme                  SGTIN-96 (default), SSCC-96, USDOD-96, GRAI-96, GRAI-170, GIAI-96, GIAI-202
    identifier / upc        GTIN or UPC (SGTIN), SSCC, GRAI, GIAI, or CAGE / DODAAC (USDOD)
    company_prefix_length   GS1 company prefix digits, 6 to 12 (default 7; not used by USDOD)
    filter                  filter value (default 1 for GS1 schemes, 0 for USDOD)
    starting_serial         first serial number (schemes with a serial; default 1)
    count                   sample tags to list (default 5)

returns {'scheme', 'epc_hex', 'uri', 'gtin', 'bit_length',
         'rows': [{'field', 'bits', 'binary', 'value', 'meaning'}], 'tags': [{'serial', 'epc_hex'}]}
Raises ValueError (epc_engine.EPCError) with a plain message when the input cannot be encoded.
"""
from __future__ import annotations
import epc_engine as epc

SGTIN_FILTERS = {0: 'All others', 1: 'Point of sale (POS) item', 2: 'Full case for transport', 3: 'Reserved',
                 4: 'Inner pack trade item', 5: 'Reserved', 6: 'Unit load', 7: 'Unit inside trade item / component'}
DOD_FILTERS = {0: 'Pallet', 1: 'Case', 2: 'Unit pack'}
SERIAL_SCHEMES = {'SGTIN-96', 'GRAI-96', 'USDOD-96'}
BINARY_MAX = 64


def _short(bits):
    return bits if len(bits) <= BINARY_MAX else bits[:BINARY_MAX - 1] + '…'


def _layout(d):
    """(field, bits, value, meaning) in tag order for a decoded EPC."""
    s, f = d['scheme'], d['filter']
    head = [('Header', 8, '0x' + d['header'], s)]
    if s == 'USDOD-96':
        return head + [('Filter', 4, str(f), DOD_FILTERS.get(f, 'Reserved')),
                       ('Government ID', 48, d['government_id'], 'CAGE code' if d.get('cage') else 'DODAAC'),
                       ('Serial Number', 36, d['serial'], 'Unique per tag')]
    cb = epc.CP_BITS[d['partition']]; n = d['gcp_length']
    rows = head + [('Filter', 3, str(f), SGTIN_FILTERS.get(f, '') if s == 'SGTIN-96' else ''),
                   ('Partition', 3, str(d['partition']), f'{n}-digit company prefix'),
                   ('Company Prefix', cb, d['company_prefix'], 'GS1 company prefix')]
    if s == 'SGTIN-96':
        ref = d['item_reference']
        rows += [('Item Reference', 44 - cb, ref, f'Indicator {ref[0]} + item reference'),
                 ('Serial Number', 38, d['serial'], 'Unique per tag')]
    elif s == 'SSCC-96':
        rows += [('Serial Reference', 58 - cb, d['extension_digit'] + d['serial_reference'],
                  f"Extension {d['extension_digit']} + serial reference"), ('Reserved', 24, '0', 'Always zero')]
    elif s.startswith('GRAI-'):
        rows += [('Asset Type', 44 - cb, d['asset_type'], 'GRAI asset type'),
                 ('Serial Number', d['bit_length'] - 58, d['serial'], 'Unique per asset')]
    else:
        rows += [('Asset Reference', d['bit_length'] - 14 - cb, d['asset_reference'], 'Individual asset reference')]
    return rows


def _rows(d):
    out, i, bits = [], 0, d['binary']
    for field, width, value, meaning in _layout(d):
        out.append({'field': field, 'bits': width, 'binary': _short(bits[i:i + width]), 'value': value, 'meaning': meaning})
        i += width
    return out


def _int(v, default):
    v = str(v if v is not None else '').strip()
    return int(v) if v else default


def _again(d, serial):
    """Encode the same item with another serial (for the sample tag sequence)."""
    s = d['scheme']
    if s == 'SGTIN-96':
        return epc.encode(s, d['gtin14'], filter_value=d['filter'], gcp_length=d['gcp_length'], serial=str(serial))
    if s == 'GRAI-96':
        return epc.encode(s, d['grai_base'], filter_value=d['filter'], gcp_length=d['gcp_length'], serial=str(serial))
    return epc.encode(s, d['government_id'], filter_value=d['filter'], serial=str(serial))


def breakdown(inputs):
    inputs = inputs or {}
    hexv = ''.join(str(inputs.get('epc_hex') or '').split())
    count = max(1, min(_int(inputs.get('count'), 5), 10))
    if hexv:
        d = epc.decode(hexv)
    else:
        scheme = epc.scheme_name(inputs.get('scheme') or 'SGTIN-96')
        ident = ''.join(str(inputs.get('identifier') or inputs.get('upc') or '').split())
        if not ident:
            raise epc.EPCError('Enter an EPC hex value, or the UPC / identifier to encode')
        if scheme in ('SGTIN-96', 'SSCC-96', 'GRAI-96', 'GRAI-170', 'GIAI-96', 'GIAI-202'):
            ident = ident.replace('-', '')
        kw = {'filter_value': _int(inputs.get('filter'), 0 if scheme == 'USDOD-96' else 1)}
        if scheme != 'USDOD-96':
            kw['gcp_length'] = _int(inputs.get('company_prefix_length'), 7)
        if scheme in SERIAL_SCHEMES or (scheme == 'GRAI-170' and len(ident) == 14):
            kw['serial'] = str(inputs.get('starting_serial') or '1').strip()
        d = epc.encode(scheme, ident, **kw)
    tags = [{'serial': d.get('serial') or '', 'epc_hex': d['hex']}]
    if d['scheme'] in SERIAL_SCHEMES:
        start = int(d['serial'])
        for s in range(start + 1, start + count):
            try:
                tags.append({'serial': str(s), 'epc_hex': _again(d, s)['hex']})
            except epc.EPCError:
                break
    return {'scheme': d['scheme'], 'epc_hex': d['hex'], 'uri': d['tag_uri'], 'gtin': d.get('gtin14') or d.get('sscc') or d.get('grai')
            or d.get('giai') or d.get('government_id') or '', 'bit_length': d['bit_length'], 'rows': _rows(d), 'tags': tags,
            'warnings': d.get('warnings', [])}

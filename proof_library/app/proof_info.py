"""V2.22 PROOF INFO block reader (V2.22.1: also reads the fillable proof template fields).

The artwork template carries a small labelled text block, for example:

    PROOF INFO
    Customer: Acme Foods
    Type: UPC
    UPC / Item Number: 012345678905
    Item Description: 16 oz Peanut Butter
    Label Size: 4 x 6 in
    Replaces Proof ID: PF-1A2B3C4D5E6F7A8B
    Approval Date: 2026-12-10
    Approval Reference: Email from J. Smith 12/10

The monitor reads it from the PDF text to pre-fill the review. Values are
suggestions only: an operator still checks them and confirms the customer
approval before anything is published. The block must stay live text in the
PDF (not converted to outlines) or it cannot be read.
"""
from __future__ import annotations
import re
from datetime import date

from proof_lookup import ID_RE

MARKER = re.compile(r'(?i)PROOF\s*INFO(?:RMATION)?\b')
# Longest labels first so "Customer Approval Date" is not read as "Customer".
LABELS = [
    ('approval_date', r'(?:Customer\s+)?Approval\s+Date'),
    ('approval_reference', r'Approval\s+(?:Reference|Ref\.?|Evidence)'),
    ('replaces', r'Replaces(?:\s+Proof\s+ID)?'),
    ('item', r'UPC\s*/\s*Item\s+(?:Number|No\.?|#)'),
    ('description', r'Item\s+Description'),
    ('size', r'Label\s+Size'),
    ('customer', r'Customer(?:\s+Name)?'),
    ('classification', r'(?:Item\s+)?Type'),
]
# Without the PROOF INFO heading only labels too specific to appear in artwork are trusted.
SPECIFIC = {'approval_date', 'approval_reference', 'replaces', 'item'}
LABEL_RE = re.compile(r'(?im)(?<![A-Za-z])(' + '|'.join(f'(?P<{k}>{p})' for k, p in LABELS) + r')\s*:')
NUM_RE = re.compile(r'\d+(?:\.\d+)?')   # always matches once it starts, so a search can't backtrack badly
_SIZE_UNITS = ('inches', 'inch', 'in', 'mm', 'cm', '"', '″')


def _unit_at(text, i):
    """The unit starting at text[i] (case-insensitive), or ''."""
    low = text[i:i + 6].casefold()
    return next((u for u in _SIZE_UNITS if low.startswith(u)), '')


def _size_match(v):
    """First '<a> [unit] x <b> [unit]' in v as (a, b, unit or None), like the old SIZE_RE, without a backtracking regex."""
    nums = list(NUM_RE.finditer(v))
    for m1, m2 in zip(nums, nums[1:]):
        mid = v[m1.end():m2.start()].lstrip()
        u = _unit_at(mid, 0)
        if u:
            mid = mid[len(u):].lstrip()
        if not mid[:1] in ('x', 'X', '×') or mid[1:].strip():
            continue
        rest = v[m2.end():]
        tail = rest.lstrip()
        u2 = _unit_at(tail, 0)
        after = tail[len(u2):] if u2 else rest
        if after[:1] and (after[0].isalnum() or after[0] in '_.'):
            if not u2:
                continue
            # "6 inchesX": the unit isn't a whole word; try without it, as the regex would
            if rest[:1] and (rest[0].isalnum() or rest[0] in '_.'):
                continue
            u2 = ''
        return m1.group(), m2.group(), (tail[:len(u2)] if u2 else None)
    return None
UNITS = {'"': 'in', '″': 'in', 'in': 'in', 'inch': 'in', 'inches': 'in', 'mm': 'mm', 'cm': 'cm'}


def _clean(v):
    v = ' '.join((v or '').replace('\x00', '').split()).strip(' :;|')
    return '' if v.casefold() in ('', 'n/a', 'na', 'none', '-', 'tbd') else v[:180]


def extract(text):
    """Raw labelled values from PDF text, or {} if no usable block."""
    text = text or ''
    m = MARKER.search(text)
    region = text[m.end():m.end() + 2500] if m else text
    hits = [(x, next(k for k, _ in LABELS if x.group(k))) for x in LABEL_RE.finditer(region)]
    found = {}
    for i, (x, key) in enumerate(hits):
        if not m and key not in SPECIFIC:
            continue
        end = hits[i + 1][0].start() if i + 1 < len(hits) else len(region)
        chunk = region[x.end():end]
        lines = [l for l in chunk.splitlines() if l.strip()]
        # Value is on the label's own line, or on the next line when extraction split them.
        first = chunk.split('\n', 1)[0]
        value = _clean(first) if first.strip() else (_clean(lines[0]) if lines else '')
        found.setdefault(key, set()).add(value)
    result = {}
    for k, values in found.items():
        values = values - {''}
        if len(values) == 1:
            result[k] = values.pop()
    return result


def _size(v):
    m = _size_match(v)
    if not m:
        return v
    a, b, u = m
    u = UNITS.get((u or '').casefold(), '')
    if not u:
        tail = re.search(r'(?i)\b(mm|cm|in(?:ch(?:es)?)?)\b|["″]', v)
        u = UNITS.get(tail.group(0).casefold(), '') if tail else ''
    return f'{a} x {b}' + (f' {u}' if u else '')


def normalise(raw):
    out = {k: raw[k] for k in ('customer', 'item', 'description', 'approval_reference') if raw.get(k)}
    if out.get('item'):
        digits = re.sub(r'[\s-]', '', out['item'])
        if re.fullmatch(r'\d{8,14}', digits):
            out['item'] = digits
    t = raw.get('classification', '').replace(' ', '').casefold()
    if t in ('upc', 'non-upc', 'nonupc'):
        out['classification'] = 'UPC' if t == 'upc' else 'Non-UPC'
    elif re.fullmatch(r'\d{8,14}', out.get('item', '')):
        out['classification'] = 'UPC'
    if out.get('classification') == 'UPC' and not re.fullmatch(r'\d{8,14}', out.get('item', '')):
        out.pop('classification')  # inconsistent: let the operator decide
    if raw.get('size'):
        out['size'] = _size(raw['size'])
    rep = ID_RE.search(raw.get('replaces', ''))
    if rep:
        out['replaces'] = rep.group(0).upper()
    # V2.24: a proof made by the Label Spec Builder carries its Proof ID (PF-...) in the form.
    pid = ID_RE.fullmatch(raw.get('proof_id', '').strip().upper())
    if pid:
        out['form_id'] = pid.group(0)
    try:
        out['approval_date'] = date.fromisoformat(raw.get('approval_date', '')).isoformat()
    except ValueError:
        pass
    return out


# V2.22.1: fillable proof form (templates/Proof_Template.pdf). Field names, compared
# without case, spaces or punctuation, map to the same values as the text block.
FORM_FIELDS = {
    'customer': ('Customer', 'Customer Name'),
    'description': ('Part Description', 'Item Description'),
    'item': ('UPC or Item Number', 'UPC / Item Number', 'Item Number', 'Part Number', 'UPC'),
    'size': ('Label Size',),
    'classification': ('Item Type', 'Type'),
    'replaces': ('Replaces Proof ID', 'Replaces'),
    'approval_date': ('Approval Date', 'Date Approved'),
    'approval_reference': ('Approval Reference',),
    'approved_by': ('Approved By',),
    'proof_id': ('Proof ID',),
}
_FORM_KEYS = {re.sub(r'[^a-z0-9]', '', n.casefold()): k for k, names in FORM_FIELDS.items() for n in names}
US_DATE = re.compile(r'(\d{1,2})/(\d{1,2})/(\d{4})')


def from_fields(fields):
    """Raw values from fillable form fields {name: value}, or None if no proof form fields exist."""
    raw, known = {}, False
    for name, value in (fields or {}).items():
        key = _FORM_KEYS.get(re.sub(r'[^a-z0-9]', '', str(name).casefold()))
        if not key:
            continue
        known = True
        v = _clean(str(value if value is not None else '').lstrip('/'))
        if v:
            raw[key] = v
    if not known:
        return None
    d = US_DATE.fullmatch(raw.get('approval_date', ''))
    if d:
        try:
            raw['approval_date'] = date(int(d[3]), int(d[1]), int(d[2])).isoformat()
        except ValueError:
            pass
    who = raw.pop('approved_by', '')
    if who and not raw.get('approval_reference'):
        raw['approval_reference'] = f'Signed proof, approved by {who}'[:180]
    return raw


def read(text, fields=None):
    """Return (values, source); source is 'form' when proof form fields were read,
    'text' when a PROOF INFO block was read, else ''. Form fields win: a proof
    made from the fillable template is read from its fields only."""
    raw = from_fields(fields)
    if raw is not None:
        values = normalise(raw)
        if values:
            return values, 'form'
    values = normalise(extract(text))
    return (values, 'text') if values else ({}, '')


def apply(c, values, source):
    """Block values win over the generic PDF text hints."""
    for k, v in values.items():
        setattr(c, k, v)
    return source

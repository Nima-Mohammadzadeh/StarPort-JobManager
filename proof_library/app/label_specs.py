"""V2.23 Label Spec Builder: bundled page plus shared spec storage on the host.

The builder itself is a self-contained page (web/label-spec/label_spec_builder.html) with a
small integration script (web/label-spec/label_spec_bridge.js). Desktop users open the file
directly; the shared browser host serves it at /label-spec and stores saved specs as
one .json file each in <proof root>/_Label_Specs, the same format the builder writes
when someone picks a shared folder on their own PC. Specs are working documents for
new labels; they never publish proofs or touch the registry workbook.
"""
from __future__ import annotations
import base64, hashlib, json, os, re, shutil
from datetime import datetime
from pathlib import Path

from branding import ASSETS
from safe_path import inside

APP_NAME = 'Label Spec Builder'
WEB = Path(__file__).resolve().parent / 'web' / 'label-spec'
BUILDER = WEB / 'label_spec_builder.html'
BRIDGE = WEB / 'label_spec_bridge.js'
FOLDER_NAME = '_Label_Specs'
DELETED = '_Deleted'
MAX_SPEC = 1024 * 1024
MAX_LIST = 2000
NAME_RE = re.compile(r'[\w][\w .()\-]{0,150}\.json', re.ASCII)

_page_cache = {}


def _inline_scripts(text):
    """The builder page's own inline <script> blocks, so the CSP can allow exactly those (not an HTML filter)."""
    out, i = [], 0
    while True:
        a = text.find('<script>', i)
        if a < 0:
            return out
        b = text.find('</script>', a)
        if b < 0:
            return out
        out.append(text[a + 8:b]); i = b + 9


def builder_page():
    """(html bytes, Content-Security-Policy) for the hosted builder.

    The page keeps its own inline scripts, so they are allowed by hash only; anything
    else must come from this host. Inline styles are allowed because the builder
    positions label items with style attributes.
    """
    stat = BUILDER.stat()
    key = (stat.st_mtime_ns, stat.st_size)
    if _page_cache.get('key') != key:
        text = BUILDER.read_text(encoding='utf-8')
        hashes = ' '.join("'sha256-" + base64.b64encode(hashlib.sha256(s.encode('utf-8')).digest()).decode() + "'"
                          for s in _inline_scripts(text))
        csp = ("default-src 'none'; script-src 'self' " + hashes + "; style-src 'unsafe-inline'; "
               "img-src 'self' data: blob:; font-src 'self' data:; connect-src 'self'; form-action 'none'; base-uri 'none'; frame-ancestors 'self'")
        _page_cache.update(key=key, body=text.encode('utf-8'), csp=csp)
    return _page_cache['body'], _page_cache['csp']


def folder(root):
    return Path(root) / FOLDER_NAME


def safe_name(name):
    name = str(name or '')
    if not NAME_RE.fullmatch(name) or '..' in name:
        raise ValueError('Invalid spec file name.')
    return name


def _mod_ms(path):
    return int(path.stat().st_mtime * 1000)


def validate(body):
    if len(body) > MAX_SPEC:
        raise ValueError('Spec is too large.')
    try:
        data = json.loads(body.decode('utf-8-sig'))
    except (UnicodeDecodeError, ValueError):
        raise ValueError('Spec is not valid JSON.') from None
    if not isinstance(data, dict) or data.get('app') != APP_NAME:
        raise ValueError('Not a Label Spec Builder spec.')
    state = data.get('state')
    if not isinstance(state, dict) or not isinstance(state.get('fields'), dict):
        raise ValueError('Spec has no label fields.')
    return data


def list_specs(root):
    """Newest first: [{'name','mod','text'}]. Unreadable or foreign files are skipped."""
    base = folder(root)
    if not base.is_dir():
        return []
    out = []
    for path in base.glob('*.json'):
        try:
            if not path.is_file() or not NAME_RE.fullmatch(path.name) or path.stat().st_size > MAX_SPEC:
                continue
            raw = path.read_bytes()
            validate(raw)
            out.append({'name': path.name, 'mod': _mod_ms(path), 'text': raw.decode('utf-8-sig')})
        except (OSError, ValueError):
            continue
    out.sort(key=lambda s: s['mod'], reverse=True)
    return out[:MAX_LIST]


def read_spec(root, name):
    path = inside(folder(root), safe_name(name))
    raw = path.read_bytes()
    return raw.decode('utf-8-sig'), _mod_ms(path)


def save_spec(root, name, body):
    """Write atomically so a reader never sees half a spec. Returns modified time in ms."""
    validate(body)
    base = folder(root)
    base.mkdir(parents=True, exist_ok=True)
    path = inside(base, safe_name(name))
    tmp = inside(base, f'.{path.name}.{os.getpid()}.tmp')
    tmp.write_bytes(body)
    os.replace(tmp, path)
    return _mod_ms(path)


def delete_spec(root, name):
    """Move the spec to _Label_Specs/_Deleted so it can be recovered."""
    path = inside(folder(root), safe_name(name))
    if not path.is_file():
        raise FileNotFoundError(name)
    bin_ = folder(root) / DELETED
    bin_.mkdir(exist_ok=True)
    target = inside(bin_, f"{datetime.now().strftime('%Y%m%d-%H%M%S')}_{path.name}")
    shutil.move(str(path), str(target))
    return target


TEMPLATE = Path(__file__).resolve().parent.parent / 'templates' / 'Proof_Template.pdf'
# Fields the builder may fill; everything else on the template is left for the operator.
TEMPLATE_FIELDS = ('Customer', 'Part Description', 'UPC or Item Number', 'Label Size', 'PO', 'Inlay', 'Barcode Type',
                   'Encoding Scheme', 'Human Readable', 'Starting Serial', 'Item Type', 'Approved By', 'Approval Date',
                   # V2.24: everything else the proof needs, so nothing is left to type in Acrobat
                   'Font Type and Size', 'Print', 'Print Color', 'Printer Speed', 'Printer Darkness', 'Rewind Orientation',
                   'Replaces Proof ID', 'Production Notes',
                   # RFID tag lock: how the tag is locked and its kill / access passwords
                   'Tag Lock', 'Kill Password', 'Access Password')
MULTILINE = ('Production Notes',)
ITEM_TYPES = ('UPC', 'Non-UPC')
LOCK_STATES = ('Locked - Permanent', 'Locked - Non-permanent', 'Unlocked - Permanent', 'Unlocked - Non-permanent')
PASSWORDS = ('Kill Password', 'Access Password')


def tag_lock_value(name, value):
    """Tidy a Tag Lock or password value; raises ValueError for a password that is not 8 hex digits."""
    v = ' '.join(str(value or '').split())
    if name == 'Tag Lock':
        key = re.sub(r'[^a-z]', '', v.casefold())
        return next((s for s in LOCK_STATES if re.sub(r'[^a-z]', '', s.casefold()) == key), '')
    v = re.sub(r'^0x', '', v.replace(' ', ''), flags=re.I).upper()
    if v and not re.fullmatch(r'[0-9A-F]{8}', v):
        raise ValueError(f'{name} must be 8 hex digits (0-9, A-F), e.g. 00000000.')
    return v


MAX_SNIPPET = 3 * 1024 * 1024


def fill_template(values, template=None, epc_hex='', label_png=b'', proof_id=''):
    """Return (pdf bytes, filled field names): the Proof Template with the builder's values,
    the label preview as the Label Snippet and, when the spec has an EPC, the Encoding
    Breakdown page. Uses proof_builder.build_proof so it matches proofs made in the Proof Builder."""
    import tempfile
    import proof_builder
    template = Path(template or TEMPLATE)
    if not isinstance(values, dict):
        raise ValueError('Send the template fields as an object.')
    clean = {}
    for k in TEMPLATE_FIELDS:
        if k in MULTILINE:
            v = '\n'.join(' '.join(line.split()) for line in str(values.get(k) or '').splitlines()).strip()[:600]
        else:
            v = ' '.join(str(values.get(k) or '').split())[:200]
        if k == 'Item Type' and v not in ITEM_TYPES:
            v = ''
        if k == 'Tag Lock' or k in PASSWORDS:
            v = tag_lock_value(k, v)
        if v:
            clean[k] = v
    # The Proof ID is only ever assigned by Proof Library (proof_handoff), never typed in the builder.
    from proof_lookup import ID_RE
    if proof_id and ID_RE.fullmatch(proof_id):
        clean['Proof ID'] = proof_id.upper()
    from pypdf import PdfReader
    names = set(PdfReader(str(template)).get_fields() or {})
    clean = {k: v for k, v in clean.items() if k in names}
    epc_hex = ''.join(str(epc_hex or '').split())
    if epc_hex and not re.fullmatch(r'[0-9A-Fa-f]{24,64}', epc_hex):
        epc_hex = ''
    if label_png and (len(label_png) > MAX_SNIPPET or not label_png.startswith(b'\x89PNG\r\n\x1a\n')):
        raise ValueError('Label preview must be a PNG under 3 MB.')
    with tempfile.TemporaryDirectory() as td:
        snippet = None
        if label_png:
            snippet = Path(td) / 'label.png'; snippet.write_bytes(label_png)
        out = Path(td) / 'proof.pdf'
        encoding = {'epc_hex': epc_hex, 'count': 5} if epc_hex else None
        try:
            proof_builder.build_proof(clean, out, label_image=snippet, encoding=encoding, template=template)
        except Exception:
            if not encoding:
                raise
            # An EPC the engine can't decode must not block the proof; the breakdown page stays blank.
            proof_builder.build_proof(clean, out, label_image=snippet, template=template)
        return out.read_bytes(), sorted(clean)


def prefill_link(p):
    """Builder link that starts a new spec from a proof record."""
    from urllib.parse import urlencode
    args = {'pl': '1', 'customer': p.customer, 'item': p.item, 'size': p.size, 'type': p.classification, 'proof': p.id,
            'desc': p.description}
    return '/label-spec#' + urlencode({k: v for k, v in args.items() if v})


def builder_uri():
    """file:// URI for opening the bundled builder on a desktop."""
    return BUILDER.resolve().as_uri()

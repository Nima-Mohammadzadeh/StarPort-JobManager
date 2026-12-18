"""V2.24 Spec Builder to Proof Library handoff: proofs on hold until the customer approves.

When the Label Spec Builder sends a finished proof, the host:
  1. gives it its Proof ID (the same ID is printed on the proof and later used in the registry),
  2. fills the proof template, including "Replaces Proof ID" and the extra job details,
  3. stores it in <proof root>/_Proofs_On_Hold/<Proof ID>/ with a job.json.

Folders starting with "_" are never scanned, so a proof on hold is invisible to QA search,
the PDF routes and the new-proof monitor. When the customer approves, an administrator
records the customer approval date and confirms (desktop Proof Monitor or Proof
Management). release() then puts the PDF in the customer folder and publishes it with the
normal publish(): the proof it replaces is archived in _Superseded_Proofs, never deleted.
Nothing is published without that confirmation, and nothing in the hold folder is deleted:
older versions move to versions/ and cancelled jobs keep their files.
"""
from __future__ import annotations
import json, os, re, secrets, shutil, tempfile, threading
from datetime import datetime, date
from pathlib import Path

from proof_lookup import ID_RE, SHA_RE, load_library, map_path, normal, sha256
from registry_source import approved as active
from safe_path import inside

FOLDER = '_Proofs_On_Hold'
JOB = 'job.json'
PROOF = 'proof.pdf'
VERSIONS = 'versions'
HOLDING, PUBLISHED, CANCELLED = 'holding', 'published', 'cancelled'
STATUS_TEXT = {HOLDING: 'On hold, waiting for customer approval', PUBLISHED: 'Published to the Proof Library',
               CANCELLED: 'Cancelled'}
# What the proof must have before it can be finished. Core fields block sending; the rest are listed
# as missing so the operator can fill them in, but a proof can still go on hold without them.
CORE = ('Customer', 'UPC or Item Number', 'Label Size', 'Item Type')
COMPLETE = ('Customer', 'Part Description', 'UPC or Item Number', 'Label Size', 'Item Type', 'Inlay', 'Encoding Scheme',
            'Barcode Type', 'Human Readable', 'Font Type and Size', 'Print', 'Printer Speed', 'Printer Darkness',
            'Starting Serial', 'Rewind Orientation')
# Printer and print settings carried over from the proof being replaced when the builder leaves them blank.
CARRY = ('Font Type and Size', 'Print', 'Print Color', 'Printer Speed', 'Printer Darkness', 'Rewind Orientation', 'Inlay',
         'Barcode Type', 'Human Readable', 'Production Notes', 'Tag Lock', 'Kill Password', 'Access Password')
MAX_JOBS = 500
_lock = threading.Lock()


def folder(root):
    return Path(root) / FOLDER


def job_dir(root, pid):
    pid = str(pid or '').upper()
    if not ID_RE.fullmatch(pid):
        raise ValueError('Invalid Proof ID.')
    return inside(folder(root), pid)


def _now():
    return datetime.now().strftime('%Y-%m-%d %H:%M:%S')


def _write_json(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(prefix='.job_', suffix='.tmp', dir=path.parent)
    try:
        with os.fdopen(fd, 'w', encoding='utf-8') as f:
            json.dump(data, f, indent=2, ensure_ascii=False)
        os.replace(tmp, path)
    finally:
        Path(tmp).unlink(missing_ok=True)


def _write_bytes(path, data):
    fd, tmp = tempfile.mkstemp(prefix='.proof_', suffix='.tmp', dir=path.parent)
    try:
        with os.fdopen(fd, 'wb') as f:
            f.write(data)
        os.replace(tmp, path)
    finally:
        Path(tmp).unlink(missing_ok=True)


def get(root, pid):
    path = job_dir(root, pid) / JOB
    try:
        job = json.loads(path.read_text(encoding='utf-8'))
    except FileNotFoundError:
        raise LookupError(f'No proof job {pid}.') from None
    if not isinstance(job, dict) or job.get('id') != str(pid).upper():
        raise ValueError(f'Proof job {pid} is damaged.')
    return job


def list_jobs(root, status=None):
    """Newest first. Unreadable folders are skipped."""
    base = folder(root)
    out = []
    if base.is_dir():
        for d in base.iterdir():
            if not d.is_dir() or not ID_RE.fullmatch(d.name):
                continue
            try:
                job = get(root, d.name)
            except (OSError, ValueError, LookupError):
                continue
            if status is None or job.get('status') == status:
                out.append(job)
    out.sort(key=lambda j: j.get('updated_at', ''), reverse=True)
    return out[:MAX_JOBS]


def proof_path(root, pid):
    return job_dir(root, pid) / PROOF


def missing(values):
    return [k for k in COMPLETE if not str(values.get(k) or '').strip()]


def new_id(root, lib):
    taken = {p.id.upper() for p in lib.records} | set(lib.inventory)
    while True:
        pid = 'PF-' + secrets.token_hex(8).upper()
        if pid not in taken and not job_dir(root, pid).exists():
            return pid


# ---------------- talking to the builder: lookups ----------------
def _summary(p):
    from customer_policy import approval
    on, ref = approval(p)
    return {'id': p.id, 'customer': p.customer, 'item': p.item, 'size': p.size, 'type': p.classification,
            'description': p.description, 'date': p.date, 'approved': on.isoformat() if on else '', 'reference': ref}


def library_matches(lib, item='', customer='', limit=20):
    """Active reviewed proofs for an item (and customer), so the builder can pick what a new proof replaces."""
    item, customer = normal(item), normal(customer)
    if not item and not customer:
        return []
    digits = re.sub(r'\D', '', item)
    out = []
    for p in lib.records:
        if not active(p) or not ID_RE.fullmatch(p.id):
            continue
        same_item = item and (normal(p.item) == item or (len(digits) >= 8 and re.sub(r'\D', '', p.item) == digits))
        if item and not same_item:
            continue
        if not item and normal(p.customer) != customer:
            continue
        out.append(p)
    # Same customer first, then newest.
    out.sort(key=lambda p: p.date or '', reverse=True)
    out.sort(key=lambda p: normal(p.customer) != customer)
    return [_summary(p) for p in out[:limit]]


def active_record(lib, pid):
    hits = [p for p in lib.records if p.id.upper() == str(pid or '').upper()]
    return hits[0] if len(hits) == 1 and active(hits[0]) else None


def form_values(path):
    """Text field values of a proof made from the template ({} if it has none)."""
    from pypdf import PdfReader
    try:
        fields = PdfReader(str(path), strict=False).get_fields() or {}
    except Exception:
        return {}
    out = {}
    for k, v in fields.items():
        val = v.get('/V')
        if isinstance(val, str) and val.strip() and not val.startswith('/'):
            out[k] = ' '.join(val.split())[:200]
    return out


def record_details(lib, root, pid):
    """The proof being replaced, plus the printer settings on its PDF, for the builder."""
    from proof_lookup import resolve_pdf
    p = active_record(lib, pid)
    if p is None:
        raise LookupError(f'{pid} is not an active reviewed proof.')
    settings = {}
    try:
        path, _ = resolve_pdf(p, lib, root)
        values = form_values(path)
        settings = {k: values[k] for k in CARRY if values.get(k)}
    except (OSError, ValueError):
        pass
    return {**_summary(p), 'settings': settings}


# ---------------- creating and updating a hold ----------------
class ConfirmSupersede(ValueError):
    """V3.4.1: the proof named in Replaces is for another item or type. The sender may confirm and send again."""
    def __init__(self, message, old):
        super().__init__(message); self.old = old


def _other_item(old, values):
    """Why old is not the same item as this proof ('' when it is)."""
    if normal(old.item) != normal(values.get('UPC or Item Number')):
        return f'{old.id} is for item {old.item}, but this proof is for {values.get("UPC or Item Number")}.'
    if values.get('Item Type') and values['Item Type'] != old.classification:
        return f'{old.id} is a {old.classification} proof, but this proof is marked {values["Item Type"]}.'
    return ''


def _check_replaces(lib, values, confirm_other=False):
    """Returns the record being replaced (or None) and fixes customer/type to match it.

    V3.4.1: a proof for a different item or type may still supersede it when the sender confirms
    (confirm_other=True); it then keeps its own item and type."""
    rep = str(values.get('Replaces Proof ID') or '').strip().upper()
    if not rep:
        return None
    if not ID_RE.fullmatch(rep):
        raise ValueError(f'"{rep}" is not a Proof ID. Use the PF-... number shown in Proof Library.')
    old = active_record(lib, rep)
    if old is None:
        raise ValueError(f'{rep} is not an active proof in the library (it may already be replaced). Pick the current proof, or leave Replaces Proof ID blank for a new item.')
    why = _other_item(old, values)
    if why and not confirm_other:
        raise ConfirmSupersede(why + ' Confirm only if this proof really supersedes it.', old)
    values['Replaces Proof ID'] = old.id
    values['Customer'] = old.customer  # the library's spelling keeps it in the same customer folder
    if not why:
        values['Item Type'] = old.classification
    return old


def validate(lib, values, confirm_other=False):
    for k in CORE:
        if not str(values.get(k) or '').strip():
            raise ValueError('Fill in ' + ', '.join(x for x in CORE if not str(values.get(x) or '').strip()) + ' before sending the proof.')
    if values['Item Type'] not in ('UPC', 'Non-UPC'):
        raise ValueError('Item Type must be UPC or Non-UPC.')
    item = re.sub(r'[\s-]', '', values['UPC or Item Number']) if values['Item Type'] == 'UPC' else values['UPC or Item Number']
    if values['Item Type'] == 'UPC' and not re.fullmatch(r'\d{8,14}', item):
        raise ValueError('A UPC must be 8 to 14 digits.')
    values['UPC or Item Number'] = item
    from proof_info import _size
    values['Label Size'] = _size(values['Label Size'])
    if ID_RE.search(values['Customer']):
        raise ValueError('The customer name must not contain a Proof ID.')
    return _check_replaces(lib, values, confirm_other)


def submit(book, root, values, *, job_id='', spec_name='', epc_hex='', label_png=b'', sender='', fill=None, confirm_other=False):
    """Create a hold, or add a new version to one still on hold. Returns (job, pdf bytes).

    values are Proof Template field values from the builder. fill(values, epc_hex, label_png) -> pdf bytes
    defaults to label_specs.fill_template."""
    if fill is None:
        import label_specs
        fill = lambda v, e, p: label_specs.fill_template(v, epc_hex=e, label_png=p, proof_id=v.get('Proof ID', ''))[0]
    lib = load_library(book)
    values = {k: ' '.join(str(v or '').split())[:200] if k != 'Production Notes' else str(v or '').strip()[:600]
              for k, v in (values or {}).items()}
    old = validate(lib, values, confirm_other)
    other = _other_item(old, values) if old else ''
    with _lock:
        job = None
        if job_id:
            try:
                job = get(root, job_id)
            except LookupError:
                job = None
            if job and job.get('status') != HOLDING:
                job = None  # published or cancelled: the new proof gets its own Proof ID
        pid = job['id'] if job else new_id(root, lib)
        values['Proof ID'] = pid
        pdf = fill(values, epc_hex, label_png)
        d = job_dir(root, pid)
        d.mkdir(parents=True, exist_ok=True)
        now = _now()
        proof = d / PROOF
        if job and proof.is_file():
            v = d / VERSIONS
            v.mkdir(exist_ok=True)
            shutil.move(str(proof), str(v / f"proof_v{job.get('version', 1)}_{datetime.now():%Y%m%d-%H%M%S}.pdf"))
        _write_bytes(proof, pdf)
        made = proof.stat().st_mtime
        history = (job or {}).get('history', [])
        history.append({'at': now, 'event': 'Updated proof sent from the Label Spec Builder' if job else 'Proof sent from the Label Spec Builder',
                        'by': sender})
        job = {'app': 'Proof Library', 'kind': 'proof job', 'id': pid, 'status': HOLDING,
               'customer': values['Customer'], 'item': values['UPC or Item Number'], 'type': values['Item Type'],
               'size': values['Label Size'], 'description': values.get('Part Description', ''),
               'replaces': old.id if old else '', 'replaces_summary': _summary(old) if old else None,
               'replaces_other_item': other, 'replaces_confirmed_by': sender if other else '',
               'spec_name': spec_name or (job or {}).get('spec_name', ''), 'fields': values, 'missing': missing(values),
               'approval_date': '', 'approval_reference': '', 'approved_by': values.get('Approved By', ''),
               'created_at': (job or {}).get('created_at', now), 'updated_at': now, 'proof_made_at': made,
               'version': (job or {}).get('version', 0) + 1, 'sha256': sha256(proof), 'history': history[-50:]}
        ref = values.get('Approval Reference', '')
        on = _iso(values.get('Approval Date', ''))
        if on:
            job['approval_date'] = on
        if ref:
            job['approval_reference'] = ref
        _write_json(d / JOB, job)
    return job, pdf


def _iso(text):
    text = str(text or '').strip()
    m = re.fullmatch(r'(\d{1,2})/(\d{1,2})/(\d{4})', text)
    try:
        return (date(int(m[3]), int(m[1]), int(m[2])) if m else date.fromisoformat(text)).isoformat()
    except (ValueError, TypeError):
        return ''


def public_status(job):
    """What the builder may see. No paths, no PDF."""
    out = {k: job.get(k) for k in ('id', 'status', 'customer', 'item', 'type', 'size', 'replaces', 'replaces_other_item', 'missing', 'created_at',
                                   'updated_at', 'version', 'approval_date')}
    out['status_text'] = STATUS_TEXT.get(job.get('status'), job.get('status'))
    if job.get('status') == PUBLISHED:
        out['published'] = {k: (job.get('published') or {}).get(k) for k in ('at', 'proof_id', 'replaced')}
    if job.get('status') == CANCELLED:
        out['cancelled'] = {k: (job.get('cancelled') or {}).get(k) for k in ('at', 'reason')}
    return out


def note(root, pid, event, by=''):
    with _lock:
        job = get(root, pid)
        job.setdefault('history', []).append({'at': _now(), 'event': event, 'by': by})
        job['updated_at'] = _now()
        _write_json(job_dir(root, pid) / JOB, job)
        return job


def cancel(root, pid, reason='', by=''):
    """Take a proof off hold. Its files stay in the hold folder."""
    with _lock:
        job = get(root, pid)
        if job.get('status') != HOLDING:
            raise ValueError(f'{pid} is not on hold ({job.get("status")}).')
        reason = ' '.join(str(reason or '').split())[:300]
        job['status'] = CANCELLED
        job['cancelled'] = {'at': _now(), 'reason': reason, 'by': by}
        job['updated_at'] = _now()
        job.setdefault('history', []).append({'at': _now(), 'event': 'Cancelled' + (f': {reason}' if reason else ''), 'by': by})
        _write_json(job_dir(root, pid) / JOB, job)
        return job


# ---------------- releasing a hold once the customer approves ----------------
def _customer_folder(root, lib, customer):
    """Existing folder used by this customer's proofs, else a folder named after the customer."""
    root = Path(root).resolve()
    seen = {}
    for p in lib.records:
        if normal(p.customer) != normal(customer):
            continue
        try:
            rel = map_path(p.path, root).relative_to(root)
        except (OSError, ValueError):
            continue
        if len(rel.parts) > 1:
            seen[rel.parts[0]] = seen.get(rel.parts[0], 0) + 1
    if seen:
        return root / max(seen, key=seen.get)
    name = re.sub(r'[<>:"/\\|?*\x00-\x1f]', '_', customer.strip()).rstrip(' .')
    if not name or name.startswith(('_', '.')):
        raise ValueError('Customer name cannot be used as a folder name.')
    for d in root.iterdir():
        if d.is_dir() and d.name.casefold() == name.casefold():
            return d
    return root / name


def _stamp_approval(data, on, ref, by):
    """Write the approval into the proof's own fields, so the published PDF shows it."""
    import io
    from pypdf import PdfReader, PdfWriter
    reader = PdfReader(io.BytesIO(data))
    names = set(reader.get_fields() or {})
    values = {k: v for k, v in {'Approval Date': date.fromisoformat(on).strftime('%m/%d/%Y'), 'Approved By': by}.items()
              if v and k in names}
    if not values:
        return data
    w = PdfWriter(clone_from=reader)
    for page in w.pages:
        w.update_page_form_field_values(page, values, auto_regenerate=False)
    w.set_need_appearances_writer(True)
    out = io.BytesIO(); w.write(out)
    return out.getvalue()


def release(book, root, pid, *, approval_date, approval_reference='', approved_by='', confirmed=False, signed_pdf=None,
            by='', on_warning=None):
    """Customer approved: publish the held proof, replacing the proof it names. Returns the updated job.

    confirmed must be True: an operator has checked this exact proof and the customer's approval.
    signed_pdf: bytes of the customer's signed copy, published as it is instead of the held proof."""
    from new_proof_scanner import Candidate, publish, replacement_matches
    from customer_policy import validate_approval
    notes = []
    warn = on_warning or notes.append
    if not confirmed:
        raise ValueError('Confirm that the customer approved this exact proof before publishing.')
    root = Path(root).resolve()
    job = get(root, pid)
    if job.get('status') != HOLDING:
        raise ValueError(f'{pid} is not on hold ({job.get("status")}).')
    held = proof_path(root, pid)
    if not held.is_file() or (SHA_RE.fullmatch(job.get('sha256', '')) and sha256(held) != job['sha256']):
        raise ValueError('The proof on hold is missing or was changed outside Proof Library. Send it again from the Label Spec Builder.')
    made = float(job.get('proof_made_at') or held.stat().st_mtime)
    made_day = datetime.fromtimestamp(made).strftime('%Y-%m-%d')
    on, ref = validate_approval(approval_date, approval_reference, made_day)
    by_name = ' '.join(str(approved_by or '').split())[:120]
    lib = load_library(book)
    old = None
    if job.get('replaces'):
        old = active_record(lib, job['replaces'])
        if old is None:
            raise ValueError(f"{job['replaces']} is no longer an active proof (it may have been replaced already). Send the proof again from the builder and pick what it replaces.")
    if signed_pdf is not None:
        data = bytes(signed_pdf)
        if not data.startswith(b'%PDF-'):
            raise ValueError('The signed copy is not a PDF.')
        printed = form_values_bytes(data).get('Proof ID', '')
        if printed and printed.upper() != pid:
            raise ValueError(f'The signed copy shows Proof ID {printed}, not {pid}. Pick the signed copy of this proof.')
    else:
        data = _stamp_approval(held.read_bytes(), on, ref, by_name)
    customer = old.customer if old else job['customer']
    if old:
        try:
            dest_dir = map_path(old.path, root).parent
            dest_dir.relative_to(root)
        except (OSError, ValueError):
            dest_dir = _customer_folder(root, lib, customer)
    else:
        dest_dir = _customer_folder(root, lib, customer)
    if dest_dir.resolve() == root:
        dest_dir = _customer_folder(root, lib, customer)
    dest_dir.mkdir(parents=True, exist_ok=True)
    safe = re.sub(r'[<>:"/\\|?*\x00-\x1f]', '_', customer.strip()).rstrip(' .')
    dest = dest_dir / f'{safe} - {pid}.pdf'
    fd = os.open(dest, os.O_CREAT | os.O_EXCL | os.O_WRONLY)  # never overwrite
    try:
        with os.fdopen(fd, 'wb') as f:
            f.write(data)
        os.utime(dest, (made, made))  # the proof's own date, so the approval date can follow it
        other = bool(old and job.get('replaces_other_item'))  # V3.4.1: confirmed when sent
        c = Candidate(str(dest), id=pid, customer=customer, item=old.item if old and not other else job['item'],
                      size=job['size'], classification=old.classification if old and not other else job['type'],
                      description=job.get('description') or (old.description if old else ''), sha=sha256(dest),
                      date=made_day, status='New', approval_date=on, approval_reference=ref,
                      replaces=old.id if old else '', form='form')
        if old is not None and not other and old not in replacement_matches(lib, c):
            raise ValueError(f'{old.id} no longer matches this customer, item and type.')
        backup = publish(book, root, c, replacement=old, on_warning=warn, approval_confirmed=True, supersede_confirmed=other)
    except BaseException:
        # Our own copy only: remove it unless the registry now lists it.
        try:
            if dest.exists() and not any(p.id == pid for p in load_library(book).records):
                dest.unlink()
        except Exception as e:
            warn(f'Could not remove {dest}: {e}')
        raise
    with _lock:
        job = get(root, pid)
        job['status'] = PUBLISHED
        job['approval_date'], job['approval_reference'], job['approved_by'] = on, ref, by_name
        job['published'] = {'at': _now(), 'proof_id': pid, 'replaced': old.id if old else '', 'backup': str(backup),
                            'by': by, 'signed_copy': signed_pdf is not None, 'notes': notes}
        job['updated_at'] = _now()
        job.setdefault('history', []).append({'at': _now(), 'by': by, 'event': f'Customer approved {on}' + (f' ({ref})' if ref else '') + '. Published'
                                              + (f', replacing {old.id}' if old else ' as a new item')})
        _write_json(job_dir(root, pid) / JOB, job)
    return job


def form_values_bytes(data):
    import io
    from pypdf import PdfReader
    try:
        fields = PdfReader(io.BytesIO(data), strict=False).get_fields() or {}
    except Exception:
        return {}
    return {k: str(v.get('/V')).strip() for k, v in fields.items() if isinstance(v.get('/V'), str)}


def counts(root):
    jobs = list_jobs(root)
    return {s: sum(j.get('status') == s for j in jobs) for s in (HOLDING, PUBLISHED, CANCELLED)}

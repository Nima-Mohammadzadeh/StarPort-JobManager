"""V3.0 JSON API for the single HTML app (app/web).

Every administrator screen in the browser app talks to these endpoints. They reuse the
exact same checks as the older server-rendered pages: sign-in, CSRF token, same-origin
requests, the approval-date rules, the "confirm this exact proof" tick boxes, a fresh
review before publishing, and archiving (never deleting) replaced PDFs.

GET  /manage/api/<name>   -> get(name, ...)
POST /manage/api/<name>   -> post(name, ...)   JSON body, header X-CSRF-Token
"""
from __future__ import annotations
import secrets
from dataclasses import replace
from pathlib import Path

PAGE = 50


class ApiError(Exception):
    def __init__(self, message, status=409):
        super().__init__(message); self.status = status


def _int(value, default=1):
    value = str(value or '')
    return int(value) if value.isdigit() and len(value) < 8 else default


def _text(data, key, limit=500):
    value = data.get(key, '')
    return str(value if value is not None else '')[:limit]


def _yes(data, key):
    return data.get(key) in (True, 'yes', 'true', 1)


# ---------------------------------------------------------------- New PDFs queue

def queue(m, q='', page=1):
    from proof_age import counts as age_counts
    with m.lock:
        rows = list(m.candidates.items()); last = m.last_scan; err = m.error
        known, total = m.counts; issues = list(m.issues); revision = m.queue_revision
    q = q[:200]
    shown = sorted((pair for pair in rows if q.casefold() in (pair[1].customer + ' ' + Path(pair[1].path).name + ' ' + pair[1].id).casefold()),
                   key=lambda pair: (pair[1].customer.casefold(), pair[1].path.casefold()))
    pages = max(1, (len(shown) + PAGE - 1) // PAGE); page = max(1, min(page, pages))
    try:
        lib, _ = m.cache.snapshot(); ac = age_counts(lib.records); aging = dict(due=ac['due'], unknown=ac['unknown'])
    except Exception:
        aging = None
    return dict(
        pending=[dict(token=t, customer=c.customer, file=Path(c.path).name, id=c.id, historical=c.historical)
                 for t, c in shown[(page - 1) * PAGE:page * PAGE]],
        matching=len(shown), waiting=len(rows), page=page, pages=pages,
        issues=[dict(status=c.status, file=Path(c.path).name, issue=c.issue) for c in issues[:100]], issue_count=len(issues),
        known=known, checked=total, last=last, error=err, interval=m.interval, revision=revision, aging=aging)


def candidate(m, session, token):
    c = m.candidate(token)
    with m.lock:
        draft = dict(session.get('drafts', {}).get(token, {}))
    fields = {k: draft.get(k, getattr(c, k)) for k in ('customer', 'item', 'size', 'classification', 'description')}
    return dict(token=token, file=Path(c.path).name, id=c.id, detected_customer=c.customer, historical=c.historical,
                modified=c.date, fields=fields, pdf='/manage/pdf?t=' + token)


def preview(m, session, data):
    """Step 1 of 2: check the typed fields and list existing proofs this one could replace."""
    token = _text(data, 'token', 100)
    m.candidate(token)
    values = {k: _text(data, k) for k in ('customer', 'item', 'size', 'classification', 'description')}
    with m.lock:
        drafts = session.setdefault('drafts', {}); drafts[token] = values
        while len(drafts) > 32:
            drafts.pop(next(iter(drafts)))
    try:
        c, old = m.plan(token, values)
    except ValueError as exc:
        raise ApiError(str(exc), 400)
    with m.lock:
        session['plan'] = (token, c, old); session['plan_nonce'] = secrets.token_urlsafe(24)
        nonce = session['plan_nonce']
    replaces = getattr(c, 'replaces', '')
    default = next((str(i) for i, p in enumerate(old) if replaces and p.id == replaces), '')
    return dict(plan=nonce, proof=dict(customer=c.customer, item=c.item, size=c.size, classification=c.classification, id=c.id, modified=c.date),
                matches=[dict(choice=str(i), id=p.id, customer=p.customer, item=p.item, size=p.size) for i, p in enumerate(old)],
                default_choice=default, approval_date=(c.approval_date or '')[:10], approval_reference=c.approval_reference or '')


def publish(m, session, data):
    """Step 2 of 2. Same rules as the classic confirmation page."""
    import hmac
    from customer_policy import validate_approval
    from new_proof_scanner import replacement_matches
    from proof_lookup import load_library
    with m.lock:
        plan = session.get('plan')
        if not plan or not hmac.compare_digest(session.get('plan_nonce', ''), _text(data, 'plan', 100)):
            raise ApiError('Review publication again.')
        session['plan'] = None
    token, c, old = plan

    def keep_plan():
        # Keep what was entered, but every retry needs a new explicit confirmation and reruns all checks.
        with m.lock:
            session['plan'] = plan; session['plan_nonce'] = secrets.token_urlsafe(24)
            return session['plan_nonce']

    if not _yes(data, 'artwork_confirmed'):
        err = ApiError('Confirm customer approval for this exact new proof before publishing.', 400); err.plan = keep_plan(); raise err
    choice = _text(data, 'choice', 10)
    try:
        approved_on, evidence = validate_approval(_text(data, 'approval_date', 20), _text(data, 'approval_reference', 400), c.date)
        c = replace(c, approval_date=approved_on, approval_reference=evidence)
        if choice == 'keep':
            previous = None
        elif choice.isdigit() and len(choice) < 8 and int(choice) < len(old):
            previous = old[int(choice)]
        else:
            raise ValueError('Select a publication action.')
        if replacement_matches(load_library(m.cache.book), c) != old:
            raise ValueError('Existing matching proofs changed; review again.')
        _, notes = m.commit(token, c, previous, old)
    except (ValueError, OSError, RuntimeError) as exc:
        err = ApiError(str(exc)); err.plan = keep_plan(); raise err
    with m.lock:
        session.get('drafts', {}).pop(token, None)
    return dict(message='Published ' + c.id + '. ' + ' '.join(notes), id=c.id)


# ---------------------------------------------------------------- Proofs on hold

def holds(m):
    import proof_handoff as ph
    try:
        jobs = ph.list_jobs(m.cache.root)
    except OSError:
        raise ApiError('The proofs on hold folder is unavailable.', 503)
    held = [j for j in jobs if j.get('status') == ph.HOLDING]
    done = [j for j in jobs if j.get('status') != ph.HOLDING][:25]

    def card(j):
        return dict(id=j['id'], customer=j.get('customer', ''), item=j.get('item', ''), type=j.get('type', ''), size=j.get('size', ''),
                    description=j.get('description', ''), replaces=j.get('replaces') or '', replaces_other_item=j.get('replaces_other_item') or '',
                    updated=j.get('updated_at', ''),
                    version=j.get('version', 1), missing=j.get('missing') or [], approval_date=j.get('approval_date', ''),
                    approved_by=j.get('approved_by', ''), spec_name=j.get('spec_name', ''),
                    pdf='/manage/holding/pdf?id=' + j['id'])
    return dict(held=[card(j) for j in held],
                done=[dict(id=j['id'], customer=j.get('customer', ''), item=j.get('item', ''),
                           status=ph.STATUS_TEXT.get(j.get('status'), j.get('status')),
                           replaced=(j.get('published') or {}).get('replaced') or '', updated=j.get('updated_at', '')) for j in done])


def release(m, data):
    pid = _text(data, 'id', 60)
    if not _yes(data, 'confirmed'):
        raise ApiError('Tick the box to confirm the customer approved this exact proof.', 400)
    try:
        job, notes = m.release(pid, approval_date=_text(data, 'approval_date', 20), approval_reference=_text(data, 'approval_reference', 350),
                               approved_by=_text(data, 'approved_by', 120), confirmed=True, by='Proof Management')
    except (ValueError, OSError, RuntimeError, LookupError, PermissionError) as exc:
        raise ApiError(f'{pid}: {exc}')
    rep = job['published'].get('replaced')
    return dict(message=f'Published {pid}' + (f', replacing {rep} (old PDF archived)' if rep else ' as a new item') + '. QA can use it now. ' + ' '.join(notes))


def cancel(m, data):
    import proof_handoff as ph
    pid = _text(data, 'id', 60)
    try:
        ph.cancel(m.cache.root, pid, _text(data, 'reason', 300), by='Proof Management')
    except (ValueError, OSError, LookupError) as exc:
        raise ApiError(f'{pid}: {exc}')
    return dict(message=f'{pid} taken off hold. Its files stay in the proofs on hold folder.')


# ---------------------------------------------------------------- Customer follow-ups

def followups(m, q='', scope='actions', page=1, selected=''):
    from collections import Counter
    from customer_control import read_state, rows, filtered, SCOPES, STATES
    from proof_lookup import SHA_RE
    lib, _ = m.cache.snapshot(); state = read_state(m.cache.book)
    data = rows(lib, state); scope = scope if scope in SCOPES else 'actions'
    shown = filtered(data, q[:200], scope)
    pages = max(1, (len(shown) + PAGE - 1) // PAGE); page = max(1, min(page, pages))
    counts = Counter(r['policy'] for r in data if r['source'] == 'Registry')

    def row(r):
        f = r['followup']
        return dict(key=r['key'], customer=r['customer'], item=r['item'], size=r['size'], pid=r['pid'], source=r['source'],
                    policy=r['policy'], due=r['due'], days=r['days_remaining'], approval=r['approval'], reference=r['reference'],
                    status=f.get('status', 'To do'), owner=f.get('owner', ''), next_date=f.get('next_date', ''), note=f.get('note', ''),
                    can_record_approval=bool(r['pid'] and r['policy'] == 'Approval date not recorded' and SHA_RE.fullmatch(r['sha'] or '')),
                    sha=r['sha'] if r['pid'] else '', tracked=r['source'] == 'Active item list')
    pick = [r for r in data if r['key'] == selected]
    return dict(rows=[row(r) for r in shown[(page - 1) * PAGE:page * PAGE]], total=len(shown), page=page, pages=pages,
                scope=scope, scopes=SCOPES, states=list(STATES), revision=state['revision'],
                counts=dict(renewal=counts['Renewal required'], approval=counts['Approval date not recorded'], items=len(state['items'])),
                selected=row(pick[0]) if len(pick) == 1 else None)


def followup_post(m, name, data):
    from customer_control import add_items, item_record, save_followup, remove_item
    from customer_policy import record_existing_approval
    revision = _text(data, 'revision', 12)
    try:
        if name == 'followups/save':
            save_followup(m.cache.book, revision, _text(data, 'key', 80), _text(data, 'status', 80), _text(data, 'owner', 120),
                          _text(data, 'next_date', 20), _text(data, 'note', 600))
            return dict(message='Follow-up saved.')
        if name == 'followups/item':
            add_items(m.cache.book, revision, [item_record(_text(data, 'customer', 400), _text(data, 'item', 400), _text(data, 'size', 400))])
            return dict(message='Active item saved. No proof was published.')
        if name == 'followups/remove':
            if not _yes(data, 'confirmed'):
                raise ApiError('Confirm removal from active tracking only.', 400)
            remove_item(m.cache.book, revision, _text(data, 'key', 80))
            return dict(message='Active item tracking removed. Proofs and workbook unchanged.')
        if name == 'followups/approval':
            if not _yes(data, 'confirmed'):
                raise ApiError('Confirm the exact artwork and evidence first.', 400)
            record_existing_approval(m.cache.book, m.cache.root, _text(data, 'pid', 60), _text(data, 'sha', 80),
                                     _text(data, 'approval_date', 20), _text(data, 'approval_reference', 350))
            m.cache.invalidate()
            return dict(message='Existing approval documented. PDF and modification date unchanged.')
    except (ValueError, OSError, LookupError) as exc:
        raise ApiError(str(exc))
    raise ApiError('Not found', 404)


# ---------------------------------------------------------------- Routing

def get(m, session, name, params):
    def p(key, default=''):
        return params.get(key, [default])[0]
    if name == 'session':
        return dict(signed_in=True, csrf=session['csrf'])
    if name == 'queue':
        return queue(m, p('q'), _int(p('page')))
    if name == 'candidate':
        try:
            return candidate(m, session, p('t')[:100])
        except ValueError as exc:
            raise ApiError(str(exc), 404)
    if name == 'holds':
        return holds(m)
    if name == 'followups':
        return followups(m, p('q'), p('scope', 'actions'), _int(p('page')), p('selected')[:150])
    raise ApiError('Not found', 404)


def post(m, session, name, data):
    if name == 'scan':
        m.wake.set(); return dict(message='Check requested. The list updates shortly.')
    if name == 'preview':
        try:
            return preview(m, session, data)
        except ValueError as exc:
            raise ApiError(str(exc))
    if name == 'publish':
        return publish(m, session, data)
    if name == 'holds/release':
        return release(m, data)
    if name == 'holds/cancel':
        return cancel(m, data)
    if name.startswith('followups/'):
        return followup_post(m, name, data)
    raise ApiError('Not found', 404)

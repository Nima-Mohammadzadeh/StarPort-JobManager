"""Data behind the browser app's Find a proof tab (the page itself is app/web, since V3.0).

JSON for /api/search, /api/proof/<id> and /manage/api/summary. Same rules as the classic
QA search: approved proofs only, and a PDF modification date is never shown as approval.
"""
from __future__ import annotations
from datetime import date
from urllib.parse import quote

PAGE_SIZE = 50
SORTS = ('customer', 'item', 'size', 'id')


def _val(params, key, limit=250):
    v = params.get(key, '')
    if isinstance(v, list):
        v = v[0] if v else ''
    return str(v)[:limit]


def search(lib, params, today=None, root=None):
    """Same rules as the QA search page: approved proofs only, same filters, sorting and paging.

    V3.3: the search box also takes a job number (or ?job=). Jobs are linked to proofs in
    <proof root>\\_Job_Links\\Job_Links.csv until Job Manager sends them (see job_links.py)."""
    from proof_lookup import matches, ID_RE
    from registry_source import approved
    from proof_age import AGE_LABELS, age_status, counts as age_counts
    from qa_workflow import FILTERS, signal, included
    today = today or date.today()
    q, customer, size, cls = (_val(params, k) for k in ('q', 'customer', 'size', 'classification'))
    age = _val(params, 'age'); age = age if age in AGE_LABELS else ''
    review = _val(params, 'review'); review = review if review in FILTERS else 'all'
    sort = _val(params, 'sort'); sort = sort if sort in SORTS else 'customer'
    direction = 'desc' if _val(params, 'dir') == 'desc' else 'asc'
    visible = [p for p in lib.records if approved(p)]
    signals = {p.row: signal(p, today) for p in visible}
    import job_links
    job_ask = _val(params, 'job') or (q if job_links.looks_like_job(q) else '')
    links = job_links.find(root, job_ask or q) if root is not None and (job_ask or q) else []
    if links:
        job = dict(number=job_links.job_key(job_ask or q), linked=True)
        hit = lambda p: job_links.matches(p, links) and matches(p, '', customer, size, cls)
    elif job_ask:
        job = dict(number=job_links.job_key(job_ask), linked=False)
        hit = lambda p: False
    else:
        job = None
        hit = lambda p: matches(p, q, customer, size, cls)
    results = [p for p in visible if hit(p)
               and (not age or age_status(p.date, today) == age) and included(signals[p.row], review)]
    results.sort(key=lambda p: (getattr(p, sort).casefold(), p.id), reverse=direction == 'desc')
    try:
        page = max(1, int(_val(params, 'page') or '1'))
    except ValueError:
        page = 1
    pages = max(1, (len(results) + PAGE_SIZE - 1) // PAGE_SIZE); page = min(page, pages)
    ids = {}
    for p in lib.records:
        ids[p.id] = ids.get(p.id, 0) + 1
    rows = []
    for p in results[(page - 1) * PAGE_SIZE:page * PAGE_SIZE]:
        sig = signals[p.row]
        rows.append(dict(customer=p.customer, item=p.item, size=p.size, classification=p.classification, id=p.id,
                         status=sig['label'], tone=sig['tone'],
                         open=bool(ID_RE.fullmatch(p.id) and ids[p.id] == 1)))
    buckets = {k: sum(signals[p.row]['bucket'] == k for p in visible) for k in ('renewal', 'approval', 'upcoming')}
    ac = age_counts(visible, today)
    return dict(results=rows, total=len(results), reviewed=len(visible), all=len(lib.records), page=page, pages=pages, job=job,
                sort=sort, dir=direction, review=review, age=age,
                counts=dict(buckets, due=ac['due'], unknown=ac['unknown']),
                customers=sorted({p.customer for p in visible if p.customer}, key=str.casefold),
                sizes=sorted({p.size for p in visible if p.size}, key=str.casefold),
                filters=dict(FILTERS), ages=dict(AGE_LABELS))


def job(lib, root, number):
    """GET /api/job/<number>: the reviewed proofs linked to a job, for Job Manager."""
    out = search(lib, {'job': number}, root=root)
    return dict(job=out['job'], total=out['total'], proofs=[dict(r, pdf='/pdf/' + quote(r['id']) if r['open'] else None) for r in out['results']])


LOCK_FIELDS = (('lock', 'Tag Lock'), ('kill', 'Kill Password'), ('access', 'Access Password'))
_lock_cache = {}


def tag_lock(lib, root, p):
    """The RFID tag lock written on the proof PDF: {'lock', 'kill', 'access'} ('' when blank or unreadable)."""
    out = {k: '' for k, _ in LOCK_FIELDS}
    if lib is None or root is None:
        return out
    try:
        from proof_lookup import resolve_pdf
        from proof_handoff import form_values
        path, _ = resolve_pdf(p, lib, root)
        st = path.stat()
        key = (str(path), st.st_mtime_ns, st.st_size)
        if key not in _lock_cache:
            values = form_values(path)
            if len(_lock_cache) > 500:
                _lock_cache.clear()
            _lock_cache[key] = {k: values.get(name, '') for k, name in LOCK_FIELDS}
        out.update(_lock_cache[key])
    except Exception:                       # a missing or odd PDF never blocks the details
        pass
    return out


def lock_rows(lock):
    """(label, value) rows for a details screen; one 'Not on the proof' row when the proof has none."""
    rows = [(label, lock.get(k, '')) for k, label in (('lock', 'Tag lock'), ('kill', 'Kill password'), ('access', 'Access password'))]
    rows = [r for r in rows if r[1]]
    return rows or [('Tag lock', 'Not on the proof')]


def details(p, lib=None, root=None):
    """Read-only proof details. A PDF modification date is never shown as approval."""
    from qa_workflow import signal
    from customer_policy import approval
    from label_specs import prefill_link
    sig = signal(p); approved_on, _ = approval(p)
    return dict(customer=p.customer, item=p.item, size=p.size, classification=p.classification, id=p.id,
                description=p.description, modified=p.date or 'Unknown',
                approved=str(approved_on) if approved_on else 'Not documented',
                review=str(sig['due']) if sig['due'] else 'Requires date verification',
                status=sig['label'], tone=sig['tone'],
                pdf='/pdf/' + quote(p.id), builder=prefill_link(p), **tag_lock(lib, root, p))


def summary(m):
    """Counts for the admin menu. Only sent to a signed-in administrator."""
    out = dict(signed_in=True, holds=None, pending=0, followups=None, last=m.last_scan)
    with m.lock:
        out['pending'] = len(m.candidates); out['last'] = m.last_scan
    try:
        import proof_handoff
        out['holds'] = proof_handoff.counts(m.cache.root)[proof_handoff.HOLDING]
    except Exception:
        pass
    try:
        from customer_control import read_state, rows, filtered
        lib, _ = m.cache.snapshot()
        out['followups'] = len(filtered(rows(lib, read_state(m.cache.book)), '', 'followup'))  # overdue follow-ups
    except Exception:
        pass
    return out


# Runs inside every server-rendered page: when a page is shown in a workspace panel,
# hide its own header so the workspace looks like one page.
EMBED_JS = ("if(window.top!==window.self){document.documentElement.classList.add('embedded');"
            "document.addEventListener('click',function(e){var a=e.target.closest&&e.target.closest('a[href]');if(!a)return;"
            "var h=a.getAttribute('href');if(h==='/'||h.indexOf('/?')===0||h.indexOf('/search')===0||h.indexOf('/proof/')===0){a.target='_top'}},true)}")

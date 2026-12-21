"""Job numbers -> proofs (V3.3), ready for Job Manager.

Job Manager does not send job numbers yet. Until it does, a job is linked to its proof by a row in
<proof root>\\_Job_Links\\Job_Links.csv (Job Manager can write this file later, or someone can fill it in):

    Job Number,Proof ID,UPC / Item,Customer,Label Size
    12345,PF-87CC81B2C2E6CBFE,,,
    12346,,087818100634,,
    12347,,,AB&R,4 x 2

Only Job Number is required. A row finds proofs by Proof ID if it has one, otherwise by UPC / Item, otherwise by
Customer and Label Size together. The host only reads this file. Job Manager can also open the app straight at a job:
http://<host>:<port>/?job=12345, or ask GET /api/job/12345 for the matching proofs as JSON.
"""
from __future__ import annotations
import csv, re, threading
from pathlib import Path

FOLDER = '_Job_Links'
FILE = 'Job_Links.csv'
HEADERS = ['Job Number', 'Proof ID', 'UPC / Item', 'Customer', 'Label Size']
MAX_ROWS = 200_000
_ALIASES = {'job number': 'job', 'job': 'job', 'job no': 'job', 'job #': 'job', 'proof id': 'proof', 'upc / item': 'item',
            'upc': 'item', 'item': 'item', 'item number': 'item', 'customer': 'customer', 'label size': 'size', 'size': 'size'}
_cache = {'key': None, 'rows': {}}
_lock = threading.Lock()


def path(root):
    return Path(root) / FOLDER / FILE


def job_key(value):
    """'Job #12345', 'job 12345', ' 12345 ' -> '12345'."""
    v = re.sub(r'^\s*job\s*(?:no\.?|number|#)?\s*[:#-]?\s*', '', str(value or ''), flags=re.I)
    return ' '.join(v.casefold().lstrip('#').split())


def looks_like_job(value):
    return bool(re.match(r'^\s*job\b', str(value or ''), re.I))


def load(root):
    """{job key: [row, ...]} from the links file; {} if there is none. Re-read only when the file changes."""
    p = path(root)
    try:
        st = p.stat(); key = (str(p), st.st_mtime_ns, st.st_size)
    except OSError:
        return {}
    with _lock:
        if _cache['key'] == key:
            return _cache['rows']
    rows = {}
    try:
        with p.open(newline='', encoding='utf-8-sig') as f:
            for i, raw in enumerate(csv.DictReader(f)):
                if i >= MAX_ROWS:
                    break
                row = {_ALIASES.get(' '.join(str(k or '').casefold().split())): str(v or '').strip() for k, v in raw.items()}
                row.pop(None, None)
                k = job_key(row.get('job', ''))
                if k:
                    rows.setdefault(k, []).append(row)
    except (OSError, UnicodeDecodeError, csv.Error):
        return {}
    with _lock:
        _cache.update(key=key, rows=rows)
    return rows


def find(root, query):
    """The link rows for a job number, or [] when it is not a linked job."""
    k = job_key(query)
    return load(root).get(k, []) if k else []


def matches(p, rows):
    """Does proof p belong to any of these link rows?"""
    from proof_lookup import normal, size_key
    for r in rows:
        if r.get('proof'):
            if r['proof'].upper() == p.id.upper():
                return True
            continue
        item = r.get('item', '')
        if item:
            a, b = re.sub(r'[\s-]', '', item), re.sub(r'[\s-]', '', p.item)
            if (a.isdigit() and b.isdigit() and a.lstrip('0') == b.lstrip('0')) or normal(item) == normal(p.item):
                return True
            continue
        cust, size = r.get('customer', ''), r.get('size', '')
        if cust and normal(cust) == normal(p.customer) and (not size or size_key(size)[0] == size_key(p.size)[0]):
            return True
    return False

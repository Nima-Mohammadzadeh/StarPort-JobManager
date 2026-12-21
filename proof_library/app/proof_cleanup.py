"""V2.21 operator cleanup: move redundant PDF copies out of customer folders.

Nothing is deleted. A file is only moved when another verified copy of the exact
same bytes remains, either the registered proof (or its superseded archive), or a
kept sibling in the same customer folder. Moved files go to
<proof root>/_Cleanup/<timestamp>/<original relative path>, with a log that
restore() uses to put them back. Folders starting with "_" are never scanned,
so cleaned copies stop appearing in the monitor and QA lookups.
"""
from __future__ import annotations
import collections, csv, os, re, stat, zipfile
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

from proof_lookup import load_library, map_path, sha256, SHA_RE

CLEANUP_DIR = '_Cleanup'
LOG_NAME = 'cleanup_log.csv'
LOG_HEADERS = ['Moved At', 'Original Path', 'Cleanup Path', 'PDF SHA-256', 'Reason', 'Verified Copy Kept']
COPY_HINT = re.compile(r'(?i)(\bcopy\b|\(\d+\)\s*$|\s-\s*copy|_copy\b)')


@dataclass
class CleanupItem:
    path: str
    sha: str
    reason: str
    kept: str


def _references(lib, root):
    """Every registered location for each content hash: active, inventory and revisions."""
    from new_proof_scanner import revision_rows
    refs = collections.defaultdict(list)
    active = set()

    def add(stored, digest, is_active=False):
        digest = (digest or '').lower()
        if not SHA_RE.fullmatch(digest):
            return
        if is_active:
            active.add(digest)
        try:
            refs[digest].append(map_path(stored, root))
        except (OSError, ValueError):
            pass

    for p in lib.records:
        add(p.path, p.sha, True)
    for rows in lib.inventory.values():
        for stored, digest in rows:
            add(stored, digest)
    with zipfile.ZipFile(lib.source) as z:
        for _, r in revision_rows(z):
            for key in ('J', 'X', 'Y'):
                add(r.get(key, ''), r.get('M', ''))
    return refs, active


def _same(a, b):
    try:
        return os.path.samefile(a, b)
    except OSError:
        return os.path.normcase(str(a)) == os.path.normcase(str(b))


def _verified_copy(candidates, digest, exclude):
    for ref in candidates:
        try:
            if _same(ref, exclude) or not ref.is_file():
                continue
            if sha256(ref) == digest:
                return ref
        except OSError:
            continue
    return None


def _keeper_rank(path):
    p = Path(path)
    try:
        mtime = p.stat().st_mtime_ns
    except OSError:
        mtime = 0
    return (bool(COPY_HINT.search(p.stem)), mtime, len(p.name), p.name.casefold())


def plan(book, root, results):
    """Choose redundant copies from scan() results. Read-only."""
    root = Path(root).resolve()
    items = []
    known = [c for c in results if c.status == 'Known copy' and c.path and c.sha]
    if known:
        refs, active = _references(load_library(book), root)
        for c in known:
            kept = _verified_copy(refs.get(c.sha.lower(), []), c.sha.lower(), Path(c.path))
            if kept is None:
                continue  # only copy left: never move it
            reason = 'Copy of the current registered proof' if c.sha.lower() in active else 'Copy of old or superseded artwork'
            items.append(CleanupItem(c.path, c.sha.lower(), reason, str(kept)))
    # Identical new files in the same customer folder: keep one, move the rest.
    groups = collections.defaultdict(list)
    for c in results:
        if c.status == 'Conflict' and c.sha and c.path and 'share an ID or content hash' in c.issue:
            groups[c.sha.lower()].append(c)
    for digest, group in groups.items():
        if len(group) < 2 or len({c.customer.casefold() for c in group}) != 1:
            continue  # different customer folders need a person to decide
        ordered = sorted(group, key=lambda c: _keeper_rank(c.path))
        keep = ordered[0]
        for c in ordered[1:]:
            items.append(CleanupItem(c.path, digest, 'Duplicate of a new file in the same folder', keep.path))
    return items


def _move(src, dest):
    dest.parent.mkdir(parents=True, exist_ok=True)
    if os.name == 'nt':
        os.rename(src, dest)  # fails rather than overwrite
    else:
        os.link(src, dest)  # exclusive; never overwrites
        os.unlink(src)


def apply(book, root, items, *, now=None):
    """Move planned copies under the publish lock. Returns (moved, skipped_messages)."""
    if not items:
        return [], []
    root = Path(root).resolve()
    book = Path(book)
    lock = book.with_name(book.name + '.publish.lock')
    try:
        fd = os.open(lock, os.O_CREAT | os.O_EXCL | os.O_WRONLY)
    except FileExistsError:
        return [], ['Publishing is in progress; cleanup will run on the next check.']
    moved, skipped = [], []
    try:
        os.write(fd, str(os.getpid()).encode()); os.close(fd); fd = None
        stamp = (now or datetime.now()).strftime('%Y-%m-%d_%H%M%S')
        batch = root / CLEANUP_DIR / stamp
        for it in items:
            src = Path(it.path)
            try:
                st = src.lstat()
                if not stat.S_ISREG(st.st_mode) or getattr(st, 'st_file_attributes', 0) & 0x400:
                    raise ValueError('not a regular file')
                rel = src.resolve().relative_to(root)
                if rel.parts and rel.parts[0].startswith(('_', '.')):
                    raise ValueError('already outside customer folders')
                if sha256(src) != it.sha:
                    raise ValueError('file changed since the scan')
                kept = Path(it.kept)
                if _same(kept, src) or not kept.is_file() or sha256(kept) != it.sha:
                    raise ValueError('kept copy could not be verified')
                dest = batch / rel
                if dest.exists():
                    raise ValueError('cleanup destination already exists')
                _move(src, dest)
                if sha256(dest) != it.sha:
                    raise ValueError(f'moved file failed verification; it is at {dest}')
                _log(batch, [datetime.now().strftime('%Y-%m-%d %H:%M:%S'), str(src), str(dest), it.sha, it.reason, str(kept)])
                moved.append((it, dest))
            except Exception as e:
                skipped.append(f'{src.name}: {e}')
    finally:
        if fd is not None:
            os.close(fd)
        lock.unlink(missing_ok=True)
    return moved, skipped


def _log(batch, row):
    log = batch / LOG_NAME
    new = not log.exists()
    with open(log, 'a', newline='', encoding='utf-8') as f:
        w = csv.writer(f)
        if new:
            w.writerow(LOG_HEADERS)
        w.writerow(row)


def batches(root):
    base = Path(root) / CLEANUP_DIR
    return sorted((p for p in base.iterdir() if (p / LOG_NAME).is_file()), reverse=True) if base.is_dir() else []


def restore(batch):
    """Put every file from one cleanup batch back where it was. Returns (restored, skipped)."""
    batch = Path(batch)
    restored, skipped = [], []
    with open(batch / LOG_NAME, newline='', encoding='utf-8') as f:
        rows = list(csv.DictReader(f))
    for r in rows:
        src, dest = Path(r['Cleanup Path']), Path(r['Original Path'])
        try:
            if not src.is_file():
                raise ValueError('no longer in the cleanup folder')
            if dest.exists():
                raise ValueError('a file already exists at the original location')
            if sha256(src) != r['PDF SHA-256']:
                raise ValueError('cleanup copy changed')
            _move(src, dest)
            restored.append(str(dest))
        except Exception as e:
            skipped.append(f'{dest.name}: {e}')
    return restored, skipped


def run(book, root, results):
    """Plan and apply in one step, for the monitor and the hosted manager."""
    return apply(book, root, plan(book, root, results))

"""Read-only registry diagnosis and explicit shared source configuration."""
from __future__ import annotations
from collections import Counter
from pathlib import Path
import json, os, tempfile
from proof_lookup import DEFAULT_ROOT, DEMO_BOOK, load_library, normal
CONFIG=Path(__file__).resolve().parent.parent/'Host_Configuration.json'

def source(config=CONFIG):
    cfg=json.loads(Path(config).read_text(encoding='utf-8-sig'))
    root=Path(cfg.get('proof_root') or DEFAULT_ROOT)
    book=Path(cfg.get('workbook') or root/'_Proof_Registry'/'Proof_Registry.xlsx')
    return root,book

def approved(p): return normal(p.status)=='reviewed'

def inspect(root,book):
    lib=load_library(book)
    baseline=load_library(DEMO_BOOK)
    old={p.id for p in baseline.records if approved(p)}
    current={p.id for p in lib.records}
    reviewed={p.id for p in lib.records if approved(p)}
    statuses=Counter(p.status or '(blank)' for p in lib.records)
    return dict(root=str(root),workbook=str(book),total=len(lib.records),reviewed=sum(approved(p) for p in lib.records),statuses=dict(statuses),baseline=len(old),missing=len(old-current),not_reviewed=len((old&current)-reviewed),warnings=len(lib.warnings),sample=Path(book).resolve()==DEMO_BOOK.resolve())

def report(info):
    return ('Proof folder: '+info['root']+'\nMaster workbook: '+info['workbook']+'\n'
        f"Master records: {info['total']}\nReviewed / browser visible: {info['reviewed']}\n"
        f"Review statuses: {info['statuses']}\nRegistry warnings: {info['warnings']}\n\n"
        f"Compared with the bundled completed snapshot ({info['baseline']} reviewed IDs):\n"
        f"Missing IDs: {info['missing']}\nPresent but no longer Reviewed: {info['not_reviewed']}\n"
        + ('WARNING: bundled offline sample, not a live publishing target.\n' if info['sample'] else '')
        +'Comparison is diagnostic only; intentional removals are possible. No workbook changes made.')

def save_source(root,book,config=CONFIG):
    config=Path(config);root=Path(root);book=Path(book)
    if not root.is_dir():raise ValueError('Proof folder unavailable: '+str(root))
    if not book.is_file() or book.suffix.lower()!='.xlsx':raise ValueError('Select an existing XLSX master.')
    info=inspect(root,book)
    if info['sample']:raise ValueError('The bundled sample cannot be the shared live master.')
    cfg=json.loads(config.read_text(encoding='utf-8-sig'))
    cfg.update(proof_root=str(root.resolve()),workbook=str(book.resolve()))
    fd,name=tempfile.mkstemp(dir=config.parent,suffix='.tmp');os.close(fd)
    try:
        Path(name).write_text(json.dumps(cfg,indent=2)+'\n',encoding='utf-8');os.replace(name,config)
    finally:Path(name).unlink(missing_ok=True)
    return info

if __name__=='__main__':
    root,book=source();print(report(inspect(root,book)))

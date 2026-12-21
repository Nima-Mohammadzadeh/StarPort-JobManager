"""Read-only registry coverage audit. Missing-at-path is not proof of nonexistence."""
from __future__ import annotations
import csv,io,os,stat,sys,datetime
from pathlib import Path, PureWindowsPath
from proof_lookup import load_library,normal,dimensions_match,map_path,SHA_RE,registry_stamp
from proof_age import age_status, renewal_warning

FIELDS=['Category','Customer','UPC / Item Number','Label Size','Proof ID','Recorded PDF Path','Detail']

def csv_text(rows):
    f=io.StringIO();w=csv.writer(f);w.writerow(FIELDS)
    for row in rows:
        w.writerow(["'"+str(v) if str(v).startswith(('=','+','-','@','\t','\r')) else v for v in row])
    return '\ufeff'+f.getvalue()

def inventory_rows(lib,root,check_paths=False):
    def check(path):
        if not check_paths:return 'Location not checked'
        try:
            p=map_path(path,root);s=p.stat()
            return 'File present; content not verified' if stat.S_ISREG(s.st_mode) else 'Not a regular file'
        except FileNotFoundError:return 'Not found at recorded path'
        except (OSError,ValueError) as e:return 'Cannot check location: '+str(e)
    rows=[]
    for p in lib.records:
        outcome=check(p.path)
        if check_paths and outcome!='File present; content not verified':
            aliases=[path for path,h in lib.inventory.get(p.id,[]) if SHA_RE.fullmatch(p.sha) and h.lower()==p.sha.lower() and normal(path)!=normal(p.path)]
            fallback=any(check(a)=='File present; content not verified' for a in aliases)
            rows.append(('Active link needs verification',p.customer,p.item,p.size,p.id,p.path,outcome+('; matching-hash historical path present; verify contents' if fallback else '')))
        if normal(p.status)!='reviewed':rows.append(('Registered, not reviewed',p.customer,p.item,p.size,p.id,p.path,'Not available to QA'))
        if normal(p.status)=='reviewed' and age_status(p.date)!='current':
            rows.append(('Artwork renewal required' if age_status(p.date)=='due' else 'Date needs verification',p.customer,p.item,p.size,p.id,p.path,renewal_warning(p.date)))
    return sorted(rows,key=lambda r:(r[0],normal(r[1]),r[4],r[5]))

def expected_rows(lib,source):
    """Compare a user-supplied active item list; no fuzzy UPC matching or guessed sizes."""
    from collections import Counter
    counts=Counter(p.id for p in lib.records);customers={normal(p.customer) for p in lib.records}
    result=[]
    with open(source,encoding='utf-8-sig',newline='') as f:
        rd=csv.DictReader(f);headers={normal(x):x for x in (rd.fieldnames or [])}
        customer=headers.get('customer') or headers.get('customer name');item=headers.get('upc / item number') or headers.get('item number') or headers.get('upc');size=headers.get('label size')
        if not customer or not item:raise ValueError('CSV needs Customer and UPC / Item Number columns; Label Size optional.')
        bykey={}
        for p in lib.records:bykey.setdefault((normal(p.customer),normal(p.item)),[]).append(p)
        for n,r in enumerate(rd,2):
            c=(r.get(customer) or '').strip();i=(r.get(item) or '').strip();s=(r.get(size) or '').strip() if size else ''
            if not c or not i:result.append(('Item list needs correction',c,i,s,'','',f'Input row {n}: missing customer or item'));continue
            matches=bykey.get((normal(c),normal(i)),[]);approved=[p for p in matches if normal(p.status)=='reviewed'];exact=[p for p in approved if not s or dimensions_match(s,p)]
            if len(exact)==1 and counts[exact[0].id]==1:
                found=exact[0];age=age_status(found.date);category={'current':'Within review window','due':'Artwork renewal required','unknown':'Date needs verification'}[age];detail=renewal_warning(found.date)+' Registry match only; verify PDF and approval.'
            elif exact:category='Multiple reviewed matches';detail='Confirm correct revision and size'
            elif approved:category='Label size needs review';detail='Reviewed item exists, but no exact size/unit match'
            elif matches:category='Item pending review';detail='Item is registered but not reviewed'
            else:category='New customer — proof needed' if normal(c) not in customers else 'New item — proof needed';detail='No active registry match. Create a current proof and obtain customer approval; do not restore removed historical artwork.'
            result.append((category,c,i,s,'; '.join(p.id for p in (exact or matches)),'',detail))
    return result

def main():
    import argparse
    from registry_source import source
    ap=argparse.ArgumentParser();ap.add_argument('--workbook');ap.add_argument('--root');ap.add_argument('--expected');ap.add_argument('--output');ap.add_argument('--no-path-check',action='store_true');a=ap.parse_args()
    root,book=source();root=Path(a.root or root);book=Path(a.workbook or book)
    stamp=registry_stamp(book);lib=load_library(book)
    if not a.no_path_check and not root.is_dir():raise FileNotFoundError('Proof root unavailable: '+str(root))
    rows=inventory_rows(lib,root,not a.no_path_check)
    if a.expected:rows+=expected_rows(lib,a.expected)
    if registry_stamp(book)!=stamp:raise RuntimeError('Workbook changed while auditing; repeat before relying on report')
    out=Path(a.output) if a.output else Path(os.environ.get('LOCALAPPDATA',str(Path.home())))/'Proof_Library'/'Coverage'/('Coverage_'+datetime.datetime.now().strftime('%Y%m%d_%H%M%S_%f')+'.csv')
    out.parent.mkdir(parents=True,exist_ok=True)
    # Never overwrite input or a pre-existing report.
    with out.open('x',encoding='utf-8',newline='') as f:f.write(csv_text(rows))
    from collections import Counter
    print('Coverage report:',out);print('Categories:',dict(Counter(r[0] for r in rows)));print('Read-only: no registry or PDF changes.')
    if os.name=='nt':os.startfile(str(out.parent))
    return 0

if __name__=='__main__':raise SystemExit(main())

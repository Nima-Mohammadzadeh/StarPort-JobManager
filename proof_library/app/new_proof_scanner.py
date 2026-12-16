"""Incremental discovery and reviewed append with safe canonical PDF naming."""
from __future__ import annotations
import os, sys, re, csv, shutil, tempfile, uuid, threading, queue, stat, zipfile, collections, time
from monitor_state import MonitorState, identity, fingerprint, INTERVAL_SECONDS
import xml.etree.ElementTree as ET
import posixpath
import warnings
from proof_lookup import S,R
from dataclasses import dataclass, asdict, replace
from datetime import datetime
from proof_age import age_status, renewal_warning
from customer_policy import validate_approval, approval_note
from pathlib import Path, PureWindowsPath
from copy import copy
from proof_lookup import DEFAULT_BOOK, DEFAULT_ROOT, HERE, load_library, map_path, sha256, ID_RE, SHA_RE, normal, read_sheet, resolve_pdf
sys.path.insert(0,str(HERE/'_vendor'))

@dataclass
class Candidate:
    path: str
    id: str=''
    customer: str=''
    item: str=''
    size: str=''
    classification: str='Review'
    description: str=''
    sha: str=''
    date: str=''
    status: str='New'
    issue: str=''
    historical: bool=False
    approval_date: str=""
    approval_reference: str=""
    replaces: str=''
    form: str=''
    form_id: str=''


def index_path(stored,root):
    # Lexical mapping for discovery only. Do not resolve thousands of known paths
    # across SMB on each poll. Opening and publishing still resolve actual paths.
    w=PureWindowsPath(stored); parts=w.parts
    if not w.is_absolute() or len(parts)<3 or parts[1].casefold()!='proofs' or w.suffix.lower()!='.pdf': raise ValueError('Invalid proof path')
    if any(':' in a or a in ('.','..') for a in parts[2:]): raise ValueError('Unsafe proof path')
    return Path(root).joinpath(*parts[2:])


def indexes(lib,root):
    paths={}; ids=set(); hashes=set()
    def add(pid,path,h):
        ids.add(pid.upper())
        if SHA_RE.fullmatch(h): hashes.add(h.lower())
        try: paths.setdefault(str(index_path(path,root)).casefold(),set()).add(h.lower())
        except (OSError,ValueError): pass
    for p in lib.records: add(p.id,p.path,p.sha)
    for pid,rows in lib.inventory.items():
        for path,h in rows: add(pid,path,h)
    # Superseded files are deliberately excluded from active QA search but remain known to discovery.
    with zipfile.ZipFile(lib.source) as z:
        for _,r in revision_rows(z):
            add(r.get('A',''),r.get('X',''),r.get('M',''))
            add(r.get('A',''),r.get('J',''),r.get('M',''))
    return paths,ids,hashes


def historical_candidates(lib,root):
    """Only unique historical identities, never active or superseded records.
    A candidate still has to match the actual PDF bytes and filename at scan/publish.
    """
    blocked_ids={p.id.upper() for p in lib.records}; blocked_hashes={p.sha.lower() for p in lib.records if SHA_RE.fullmatch(p.sha)}
    blocked_paths=set()
    def pathkey(path):
        try:return str(index_path(path,root)).casefold()
        except (OSError,ValueError):return None
    for p in lib.records:blocked_paths.add(pathkey(p.path))
    with zipfile.ZipFile(lib.source) as z:
        for _,r in revision_rows(z):
            blocked_ids.add(r.get('A','').upper());blocked_ids.add(r.get('W','').upper())
            blocked_hashes.add(r.get('M','').lower())
            for key in ('J','X','Y'):blocked_paths.add(pathkey(r.get(key,'')))
    counts=collections.Counter();pathcounts=collections.Counter()
    for pid,rows in lib.inventory.items():
        for path,h in rows:
            counts[h.lower()]+=1;pathcounts[pathkey(path)]+=1
    result={}
    for pid,rows in lib.inventory.items():
        if pid.upper() in blocked_ids or len(rows)!=1 or not ID_RE.fullmatch(pid):continue
        path,h=rows[0];h=h.lower();key=pathkey(path)
        if (key is not None and key not in blocked_paths and SHA_RE.fullmatch(h) and h not in blocked_hashes
                and counts[h]==1 and pathcounts[key]==1):result[key]=(pid.upper(),h)
    return result


CACHED_FIELDS=('item','size','classification','description','customer','approval_date','approval_reference','replaces','form','form_id')


def _record_folders(cache,root):
    """Customer folder of each active reviewed record, computed once per registry stamp."""
    if cache.get('folders') is None:
        folders=collections.defaultdict(list)
        for p in cache['lib'].records:
            if normal(p.status)!='reviewed':continue
            try:rel=map_path(p.path,root).relative_to(root)
            except (OSError,ValueError):continue
            if len(rel.parts)>1:folders[rel.parts[0].casefold()].append(p)
        cache['folders']=dict(folders)
    return cache['folders']


def suggest_existing(cache,root,c):
    """V2.21: recognise a new PDF as an updated version of one existing proof.
    Fills only blank fields from that proof; the operator still confirms everything.
    V2.22: "Replaces Proof ID" in the PROOF INFO block is used when it names an active
    reviewed proof in the same customer folder."""
    try:folder=Path(c.path).resolve().relative_to(root).parts[0].casefold()
    except (OSError,ValueError,IndexError):return None
    pool=_record_folders(cache,root).get(folder,[])
    note=''
    if c.replaces:
        hits=[p for p in pool if p.id.upper()==c.replaces.upper()]
        if not hits:note=f'PROOF INFO says it replaces {c.replaces}, but that is not an active proof in this customer folder. '
        c.replaces=''
    else:hits=[]
    if not hits and pool:
        if c.item:hits=[p for p in pool if normal(p.item)==normal(c.item)]
        else:
            stem=' '+' '.join(re.findall(r'[0-9a-z]+',Path(c.path).stem.casefold()))+' '
            def found(item):
                tokens=re.findall(r'[0-9a-z]+',normal(item));key=''.join(tokens)
                if len(key)<4:return False
                if key.isdigit():return len(key)>=6 and re.search(r'(?<!\d)'+key+r'(?!\d)',stem) is not None
                return ' '+' '.join(tokens)+' ' in stem
            hits=[p for p in pool if found(p.item)]
    lead={'form':'Proof form fields read. ','text':'PROOF INFO block read. '}.get(c.form,'')
    if len(hits)!=1:
        if c.status=='New' and (lead or note):c.issue=lead+note+'Check the pre-filled details and customer approval before publishing.'
        return None
    old=hits[0]
    c.customer=old.customer
    for field,value in (('item',old.item),('classification',old.classification),('size',old.size),('description',old.description)):
        if not getattr(c,field) or (field=='classification' and c.classification=='Review'):setattr(c,field,value)
    c.replaces=old.id
    if c.status=='New':c.issue=lead+note+f'Updated version of {old.id}. Check the details, then publish to replace it; the old PDF is archived.'
    return old


def read_pdf(path):
    """(text of the first pages, fillable form field values); validates the PDF."""
    return validate_pdf(path,fields=True)


def validate_pdf(path,extract=True,fields=False):
    """Validate the PDF; return its text, or (text, form field values) when fields=True."""
    from pypdf import PdfReader
    with open(path,'rb') as f:
        if f.read(5)!=b'%PDF-': raise ValueError('Missing PDF signature')
        f.seek(0)
        reader=PdfReader(f,strict=False)
        if reader.is_encrypted: raise ValueError('Encrypted PDF; review manually')
        if not len(reader.pages): raise ValueError('PDF has no pages')
        if not extract: return ('',{}) if fields else ''
        try: text='\n'.join(p.extract_text() or '' for p in reader.pages[:5])
        except Exception: text=''
        if not fields: return text
        try: values={k:v.get('/V') for k,v in (reader.get_fields() or {}).items()}
        except Exception: values={}
        return text,values


def hints(c,txt):
    # Suggestions only: actual label dimensions are not PDF page dimensions.
    upcs=set(re.findall(r'(?im)^\s*(?:UPC(?:\s*(?:number|#))?|GTIN)\s*[:#]?\s*([0-9]{8,14})\s*$',txt))
    if len(upcs)==1: c.item=next(iter(upcs)); c.classification='UPC'
    else:
        items=set(re.findall(r'(?im)^\s*(?:Item (?:Number|No\.?|#)|Part Number)\s*[:#]?\s*([^\r\n]{1,100})$',txt))
        if len(items)==1: c.item=next(iter(items)).strip()
    desc=re.findall(r'(?im)^\s*Item Description\s*[:]?\s*([^\r\n]{1,180})$',txt)
    if len(set(desc))==1: c.description=desc[0].strip()
    lines=re.findall(r'(?im)^\s*(?:Label Size|Dimensions|Item Description)\s*[:]?\s*([^\r\n]{1,180})$',txt)
    pattern=r'(?<![\d.])(\d+(?:\.\d+)?)\s*["″]?\s*[x×]\s*(\d+(?:\.\d+)?)\s*(mm|cm|in(?:ches)?|["″])?(?![\d.])'
    sizes=set()
    for line in lines:
        for m in re.finditer(pattern,line,re.I):
            if re.match(r'\s*[x×]\s*\d',line[m.end():]): continue
            a,b,u=m.groups(); sizes.add(f'{a} x {b}'+(' '+('in' if u in ('"','″','inches') else u.lower()) if u else ''))
    if len(sizes)==1: c.size=next(iter(sizes))


def scan(book,root,progress=lambda *a:None,stop=lambda:False,verify_known=False,optimization=None,include_historical=False):
    # Removed historical proofs are deliberately never eligible again.
    include_historical=False
    root=Path(root).resolve()
    if not root.is_dir(): raise FileNotFoundError(root)
    from proof_lookup import registry_stamp
    stamp=(str(Path(book).resolve()),str(root),registry_stamp(book),bool(include_historical))
    cache=optimization if optimization is not None else {}
    if cache.get('stamp')!=stamp or verify_known:
        lib=load_library(book); paths,ids,hashes=indexes(lib,root)
        if registry_stamp(book)!=stamp[2]:raise RuntimeError('Registry changed during scan; retry')
        # Reuse unchanged signatures after publication, never across roots or full verification.
        retained=cache.get('pdf',{}) if not verify_known and cache.get('stamp',())[:2]==stamp[:2] else {}
        cache.update(stamp=stamp,index=(paths,ids,hashes),historical={},pdf=retained,lib=lib,folders=None)
    else:paths,ids,hashes=cache['index']
    recoverable=cache.get('historical',{});previous=cache.get('pdf',{});next_pdf={}
    results=[]; files=[]; errors=[]
    def walk_error(e): errors.append(str(e))
    for folder,dirs,names in os.walk(root,followlinks=False,onerror=walk_error):
        if stop(): raise InterruptedError('Scan cancelled; no changes')
        keep=[]
        for d in dirs:
            try:
                st=(Path(folder)/d).lstat()
                if d.startswith(('_','.')) or stat.S_ISLNK(st.st_mode) or getattr(st,'st_file_attributes',0)&0x400: continue
                keep.append(d)
            except OSError as e: errors.append(str(e))
        dirs[:]=keep
        for n in names:
            if n.startswith(('~$','.')): continue
            p=Path(folder)/n
            if p.suffix.lower() in ('.pdf','.docx','.dox','.doc','.docm'): files.append(p)
        progress(0,0,f'Discovering: {len(files):,} files found')
    known=0
    for i,p in enumerate(files,1):
        if stop(): raise InterruptedError('Scan cancelled; no changes')
        progress(i,len(files),p.name)
        rel=p.relative_to(root); c=Candidate(str(p),customer=rel.parts[0] if len(rel.parts)>1 else '')
        try:
            if p.suffix.lower()=='.pdf' and str(p).casefold() in paths and str(p).casefold() not in recoverable and not verify_known: known+=1; continue
            st=p.lstat()
            if stat.S_ISLNK(st.st_mode) or getattr(st,'st_file_attributes',0)&0x400: raise ValueError('Link/reparse point not processed')
            resolved=p.resolve();resolved.relative_to(root)
            if p.suffix.lower()!='.pdf':
                if not p.with_suffix('.pdf').is_file(): c.status='Word only'; c.issue='Convert to PDF before registration'; results.append(c)
                continue
            key=str(resolved).casefold()
            if key in paths and key not in recoverable and not verify_known: known+=1; continue
            signature=(st.st_size,st.st_mtime_ns,st.st_ctime_ns,st.st_ino)
            saved=previous.get(key) if not verify_known else None
            cached=saved is not None and saved[0]==signature
            c.sha=saved[1] if cached else sha256(p)
            checked=p.stat()
            if (checked.st_size,checked.st_mtime_ns,checked.st_ctime_ns,checked.st_ino)!=signature: raise ValueError('File changed during scan')
            if len(next_pdf)<5000:next_pdf[key]=(signature,c.sha,saved[2] if cached else None)
            c.date=datetime.fromtimestamp(st.st_mtime).strftime('%Y-%m-%d')
            matches=ID_RE.findall(p.stem); c.id=matches[0].upper() if len(matches)==1 else 'PF-'+c.sha[:16].upper()
            historical=key in recoverable
            if historical and (recoverable[key]!=(c.id,c.sha) or len(matches)!=1):
                c.status='Conflict';c.issue='Historical PDF changed or filename ID differs; reconcile before registration'
            elif key in paths and not historical:
                if c.sha in paths[key]: known+=1; continue
                c.status='Conflict'; c.issue='Known PDF path has a different or unrecorded hash'
            elif len(matches)>1:
                c.status='Conflict'; c.issue='Multiple Proof IDs in filename'
            elif c.sha in hashes and not historical:
                c.status='Known copy'; c.issue='Content already in master or historical inventory'
            elif c.id in ids and not historical:
                c.status='Conflict'; c.issue='Existing Proof ID with different or unrecorded hash'
            elif not c.customer:
                c.status='Review location'; c.issue='File must be inside a customer folder'
            else:
                if cached and saved[2] is not None:
                    for field,value in saved[2].items():setattr(c,field,value)
                else:
                    txt,fields=validate_pdf(p,fields=True);hints(c,txt)
                    import proof_info
                    form,source=proof_info.read(txt,fields);proof_info.apply(c,form,source)
                    if source:c.form=source
                after=p.stat()
                if (after.st_size,after.st_mtime_ns,after.st_ctime_ns,after.st_ino)!=signature:raise ValueError('File changed during extraction')
                if len(next_pdf)<5000:next_pdf[key]=(signature,c.sha,{field:getattr(c,field) for field in CACHED_FIELDS})
                # V2.24: keep the Proof ID printed on a builder proof when the filename has none and it is unused.
                if c.form_id and not matches and c.form_id not in ids and not historical:c.id=c.form_id
                c.historical=historical
                c.issue='Confirm customer approval, item, classification and actual label size before publishing'
                if age_status(c.date)!='current':c.status='Renewal required';c.issue=renewal_warning(c.date)
        except Exception as e: c.status='Error'; c.issue=str(e)
        results.append(c)
    # Refuse ambiguous newly discovered IDs or duplicate content until reviewed separately.
    new=[c for c in results if c.status=='New']; counts=collections.Counter(c.id for c in new); hashes2=collections.Counter(c.sha for c in new)
    for c in new:
        if counts[c.id]>1 or hashes2[c.sha]>1: c.status='Conflict'; c.issue='Multiple new files share an ID or content hash; reconcile first'
    for c in new:
        if c.status=='New':suggest_existing(cache,root,c)
    for e in errors: results.append(Candidate('',status='Error',issue=e))
    if registry_stamp(book)!=stamp[2]:raise RuntimeError('Registry changed during scan; retry')
    cache['pdf']=next_pdf
    return results,known,len(files)


def report(rows):
    out=Path(os.environ.get('LOCALAPPDATA',str(Path.home())))/'Proof_Library'/'Discovery'; out.mkdir(parents=True,exist_ok=True)
    path=out/f'New_Proofs_{datetime.now():%Y%m%d_%H%M%S}_{uuid.uuid4().hex[:6]}.csv'
    with path.open('w',newline='',encoding='utf-8-sig') as f:
        w=csv.DictWriter(f,fieldnames=list(Candidate.__dataclass_fields__)); w.writeheader()
        for c in rows:
            w.writerow({k:("'"+v if isinstance(v,str) and v.startswith(('=','+','-','@','\t','\r')) else v) for k,v in asdict(c).items()})
    return path


HEADERS=['Proof ID','Customer','UPC / Non-UPC','UPC / Item Number','Label Size','Width','Height','Units','Date Last Modified','PDF Path','Source Path','Source Type','PDF SHA-256','Extraction Quality','Review Status','Notes','Conversion Status','Last Scanned','Duplicate Status','Item Description','Size Source']
SEARCH=['Customer Name','UPC / Item Number','Label Size','Item Description','Proof ID','UPC / Non-UPC','Date Last Modified','Review Status','PDF Path','Size Source','Duplicate Status']


HISTORY='Proof Revisions'
REV_HEADERS=HEADERS+['Superseded At','Replacement Proof ID','Previous Actual PDF Path','Archived PDF Path']

def revision_rows(z):
    wb=ET.fromstring(z.read('xl/workbook.xml'))
    if not any(x.get('name')==HISTORY for x in wb.find(S+'sheets')): return []
    rows=read_sheet(z,HISTORY)
    from openpyxl.utils import get_column_letter
    if not rows or rows[0][0]!=1 or [rows[0][1].get(get_column_letter(i),'') for i in range(1,len(REV_HEADERS)+1)]!=REV_HEADERS:
        raise ValueError('Unexpected Proof Revisions schema; no changes')
    return rows[1:]

def same_item(p,c):
    return (normal(p.customer)==normal(c.customer) and normal(p.item)==normal(c.item)
            and normal(p.classification)==normal(c.classification))

def historical_item_matches(lib,c):
    # Do not let a classification correction bypass historical recovery safeguards.
    return [p for p in lib.records if normal(p.customer)==normal(c.customer) and normal(p.item)==normal(c.item)]

def replacement_matches(lib,c):
    return [p for p in lib.records if same_item(p,c) and normal(p.status)=='reviewed']

def restore_numeric_payload(source,stage,exclude_row=None):
    """Preserve original exact numeric serialization.
    Excel's Python writer otherwise rounds some of the original dimension values.
    """
    def sheetpath(z,name):
        wb=ET.fromstring(z.read('xl/workbook.xml')); sh=next(x for x in wb.find(S+'sheets') if x.get('name')==name)
        rel=next(x.get('Target') for x in ET.fromstring(z.read('xl/_rels/workbook.xml.rels')) if x.get('Id')==sh.get(R+'id'))
        return rel.lstrip('/') if rel.startswith('/') else posixpath.normpath(posixpath.join('xl',rel))
    fd,tmpname=tempfile.mkstemp(prefix='.proof_exact_',suffix='.xlsx',dir=stage.parent);os.close(fd);tmp=Path(tmpname)
    try:
        with zipfile.ZipFile(source) as a,zipfile.ZipFile(stage) as b,zipfile.ZipFile(tmp,'w',zipfile.ZIP_DEFLATED) as out:
            oldxml=ET.fromstring(a.read(sheetpath(a,'Proof Registry')))
            values={c.get('r'):c.findtext(S+'v') for c in oldxml.iter(S+'c') if c.get('t','n')=='n' and c.findtext(S+'v') is not None}
            key=sheetpath(b,'Proof Registry')
            for info in b.infolist():
                payload=b.read(info.filename)
                if info.filename==key:
                    xml=payload.decode('utf-8')
                    def repl(m):
                        address=m.group(2)
                        if address not in values or (exclude_row is not None and int(re.search(r'\d+',address).group())==exclude_row):return m.group(0)
                        return m.group(1)+values[address]+m.group(4)
                    xml=re.sub(r'(<c\b[^>]*\br="([A-Z]+\d+)"[^>]*>\s*<v>)([^<]*)(</v>\s*</c>)',repl,xml)
                    payload=xml.encode('utf-8')
                out.writestr(info,payload)
        os.replace(tmp,stage)
    finally:tmp.unlink(missing_ok=True)


def synchronize_search(m,s,last):
    """Repair only the derived Search table, preserving the master and backup."""
    from openpyxl.utils.cell import range_boundaries
    st=s.tables['ProofSearchTable']
    a,b,c,d=range_boundaries(st.ref)
    if (a,b,c)!=(1,4,11): raise ValueError('Unexpected Proof Search table shape; no changes')
    # Refuse unexpected user content outside the known derived table.
    if any(cell.value is not None for rr in s.iter_rows(min_row=5,max_row=s.max_row) for cell in rr if cell.column>11 or cell.row>d):
        raise ValueError('Unexpected content outside Proof Search table; no changes')
    cols='BDETA CIOJUS'.replace(' ','')
    # Rewrite all linked values even if the row count already matches: an old
    # search table can be in a different row order or contain stale snapshots.
    for r in range(5,last+1):
        for i,col in enumerate(cols,1):
            cell=s.cell(r,i); cell.value=f'=IF(\'Proof Registry\'!${col}${r}="","",\'Proof Registry\'!${col}${r})'
    if d>last:
        for rr in s.iter_rows(min_row=last+1,max_row=d,max_col=11):
            for cell in rr: cell.value=None
    st.ref=f'A4:K{last}'
    if st.autoFilter: st.autoFilter.ref=st.ref; st.autoFilter.sortState=None
    st.sortState=None


def canonical_pdf(p,c,date):
    """Use reviewed customer text, preserving the folder and the assigned ID."""
    customer=re.sub(r'[<>:"/\\|?*\x00-\x1f]', '_', c.customer.strip()).rstrip(' .')
    if not customer or ID_RE.search(customer):
        raise ValueError('Customer name is empty or contains a Proof ID; correct it before publishing')
    name=f'{customer} - {c.id.upper()} - {date}.pdf'
    if len(name.encode('utf-16-le'))//2>255:
        raise ValueError('Canonical PDF name is too long; shorten the reviewed customer name')
    target=p.with_name(name)
    if target==p: return p
    # Windows treats differently cased spellings as the same existing path.
    if os.name=='nt' and target.name.casefold()==p.name.casefold(): return p
    if any(x.name.casefold()==name.casefold() for x in p.parent.iterdir()):
        raise FileExistsError(f'Canonical PDF already exists: {target}. No files overwritten; reconcile first.')
    return target


def install_pdf_copy(source,target,digest,mtime_ns):
    """Copy locally on the share, validate, then expose the new name without overwrite.
    Source remains intact until the workbook commit is verified.
    """
    fd,name=tempfile.mkstemp(prefix='.proof_filename_',suffix='.tmp',dir=source.parent)
    os.close(fd); stage=Path(name)
    try:
        shutil.copy2(source,stage)
        if sha256(stage)!=digest or stage.stat().st_mtime_ns!=mtime_ns:
            raise ValueError('Staged PDF content or last-modified timestamp did not match original')
        # Windows rename fails when the destination exists. POSIX rename overwrites,
        # so use an exclusive hard link for non-Windows development/test hosts.
        if os.name=='nt': os.rename(stage,target)
        else: os.link(stage,target)
    finally:
        stage.unlink(missing_ok=True)


def unchanged_pdf(path,digest,mtime_ns):
    st=path.lstat()
    return (stat.S_ISREG(st.st_mode) and not getattr(st,'st_file_attributes',0)&0x400
            and st.st_mtime_ns==mtime_ns and sha256(path)==digest)


def publish_warning(message):
    warnings.warn(message,RuntimeWarning)


def publish(book,root,c,*,replacement=None,on_warning=publish_warning,expected_matches=None,approval_confirmed=False,supersede_confirmed=False):
    """Serialise administrator publishing across workstations using an exclusive lock."""
    path=Path(book); lock=path.with_name(path.name+".publish.lock")
    try: fd=os.open(lock,os.O_CREAT|os.O_EXCL|os.O_WRONLY)
    except FileExistsError: raise PermissionError("Another publish is in progress (or a previous lock remains). Confirm no admin is publishing before removing the .publish.lock file.")
    try:
        os.write(fd,str(os.getpid()).encode()); os.close(fd); fd=None
        return _publish(book,root,c,replacement=replacement,on_warning=on_warning,expected_matches=expected_matches,approval_confirmed=approval_confirmed,supersede_confirmed=supersede_confirmed)
    finally:
        if fd is not None: os.close(fd)
        lock.unlink(missing_ok=True)


def _publish(book,root,c,*,replacement=None,on_warning=publish_warning,expected_matches=None,approval_confirmed=False,supersede_confirmed=False):
    """Append a single explicitly reviewed proof; stage, validate, backup, replace."""
    import openpyxl
    book=Path(book); root=Path(root).resolve(); source=Path(c.path)
    try: source_stat=source.lstat()
    except FileNotFoundError as e: raise ValueError('Source PDF no longer exists; scan again') from e
    if not stat.S_ISREG(source_stat.st_mode) or getattr(source_stat,'st_file_attributes',0)&0x400: raise ValueError('Source must be a regular PDF, not a link')
    p=source.resolve()
    rel=p.relative_to(root)
    if c.status!='New' or len(rel.parts)<2 or p.suffix.lower()!='.pdf': raise ValueError('Only unambiguous new PDFs can be published')
    if not all(str(x).strip() for x in (c.customer,c.item,c.size)) or c.classification not in ('UPC','Non-UPC'): raise ValueError('Confirm customer, item, label size and classification')
    if c.classification=='UPC' and not re.fullmatch(r'\d{8,14}',c.item.strip()): raise ValueError('UPC/GTIN must contain 8–14 digits; confirm classification')
    if not ID_RE.fullmatch(c.id): raise ValueError('Invalid proof ID')
    if book.with_name('~$'+book.name).exists(): raise PermissionError('Close Excel before publishing')
    original=sha256(book); lib=load_library(book); paths,ids,hashes=indexes(lib,root)
    if expected_matches is not None and replacement_matches(lib,c)!=expected_matches:raise ValueError("Matching records changed after confirmation; review again")
    if c.historical:raise ValueError('Removed historical artwork is excluded. Create a new customer-approved proof.')
    if not approval_confirmed:raise ValueError('Confirm customer approval before publishing.')
    if c.id in ids or c.sha in hashes or str(p).casefold() in paths: raise ValueError('Already indexed or now conflicting; scan again')
    if not unchanged_pdf(p,c.sha,source_stat.st_mtime_ns): raise ValueError('PDF changed since scan; scan again')
    date=datetime.fromtimestamp(source_stat.st_mtime).strftime('%Y-%m-%d')
    if c.date!=date: raise ValueError('PDF modification date changed since scan; scan again')
    if age_status(date)!='current':raise ValueError(renewal_warning(date))
    approved_on, evidence = validate_approval(c.approval_date,c.approval_reference,date)
    target=canonical_pdf(p,c,date)
    if target!=p and str(target).casefold() in paths: raise ValueError('Canonical PDF path already registered or historical; reconcile first')
    validate_pdf(p,False)
    old_pdf=None; archive=None; old_stamp=None; archived=False
    if replacement is not None:
        # Require the exact record shown to the administrator, not merely an ID.
        current=[x for x in lib.records if x.id==replacement.id]
        # V3.4.1: supersede_confirmed = a person confirmed this proof replaces a different item (still the exact record).
        if current!=[replacement] or (not supersede_confirmed and replacement not in replacement_matches(lib,c)):
            raise ValueError('Selected previous proof changed or does not match customer, item and type. Review again.')
        if not SHA_RE.fullmatch(replacement.sha): raise ValueError('Previous proof has no verified hash; cannot safely replace it.')
        old_pdf,_=resolve_pdf(replacement,lib,root)
        old_stamp=old_pdf.stat().st_mtime_ns
        if not unchanged_pdf(old_pdf,replacement.sha.lower(),old_stamp): raise ValueError('Previous PDF changed; no replacement.')
        if old_pdf==p or old_pdf==target: raise ValueError('New and previous paths must be different. Save the revision as a separate PDF first.')
        # Never remove a PDF shared by another active record, including fallback paths.
        for x in lib.records:
            if x==replacement: continue
            if x.sha.lower()==replacement.sha.lower(): raise ValueError('Previous PDF content is shared by another active proof; reconcile before replacing.')
            try: xp=map_path(x.path,root)
            except (ValueError,OSError): continue
            if xp==old_pdf: raise ValueError('Previous PDF is shared by another active proof; reconcile first.')
        archive=root/'_Superseded_Proofs'/f'{replacement.id}_{uuid.uuid4().hex}'/old_pdf.name
        archive.resolve().relative_to(root)
    def stored_path(path): return 'Z:\\Proofs\\'+'\\'.join(path.relative_to(root).parts)
    w=openpyxl.load_workbook(book)
    temp=None; installed=False
    try:
        m=w['Proof Registry']; s=w['Proof Search']
        if [m.cell(4,i).value for i in range(1,22)]!=HEADERS or [s.cell(4,i).value for i in range(1,12)]!=SEARCH: raise ValueError('Install/use the optimized V2 workbook first; no changes')
        last=max(p.row for p in lib.records); row=replacement.row if replacement else last+1; end=last if replacement else row
        mt=m.tables['ProofRegistryTable']; st=s.tables['ProofSearchTable']
        if mt.ref!=f'A4:U{last}': raise ValueError('Master table range does not match registry records; no changes')
        if any(cell.value is not None for rr in m.iter_rows(min_row=last+1,max_row=max(last+1,m.max_row),max_col=21) for cell in rr): raise ValueError('Rows exist outside registry table; stop to preserve them')
        synchronize_search(m,s,last)
        # Store canonical relative mapping; root can be Z: or corresponding UNC share.
        stored='Z:\\Proofs\\'+'\\'.join(target.relative_to(root).parts)
        if replacement:
            from openpyxl.utils import get_column_letter
            from openpyxl.styles import Font, PatternFill
            with zipfile.ZipFile(book) as z:
                old_history=revision_rows(z)
                raw_old=dict(read_sheet(z,'Proof Registry'))[row]
            h=w[HISTORY] if HISTORY in w.sheetnames else w.create_sheet(HISTORY)
            if not old_history and h.cell(1,1).value is None:
                for i,header in enumerate(REV_HEADERS,1): h.cell(1,i,header)
                h.freeze_panes='C2'
                for cell in h[1]:cell.font=Font(bold=True,color='FFFFFF');cell.fill=PatternFill('solid',fgColor='123B50')
            hist=[raw_old.get(get_column_letter(i),'') for i in range(1,22)]+[datetime.now().strftime('%Y-%m-%d %H:%M:%S'),c.id,stored_path(old_pdf),stored_path(archive)]
            hr=h.max_row+1
            for i,v in enumerate(hist,1):
                cell=h.cell(hr,i);cell.value=str(v) if v!='' else None
                if v!='':cell.data_type='s'
                h.column_dimensions[get_column_letter(i)].width=42 if i in (10,11,13,24,25) else 23
            h.auto_filter.ref=f'A1:Y{hr}'
        size=c.size.strip(); dims=re.fullmatch(r'\s*(\d+(?:\.\d+)?)\s*[x×]\s*(\d+(?:\.\d+)?)\s*(in|mm|cm)?\s*',size,re.I)
        width,height,unit=dims.groups() if dims else ('','','')
        vals=[c.id,c.customer.strip(),c.classification,c.item.strip(),size,width,height,unit or '',c.date,stored,stored,'PDF',c.sha,'Manual','Reviewed',approval_note(approved_on,evidence),'PDF Ready',datetime.now().strftime('%Y-%m-%d %H:%M:%S'),'Unique',c.description.strip(),'QA reviewed']
        for i,v in enumerate(vals,1):
            dest=m.cell(row,i); dest._style=copy(m.cell(last,i)._style) if not replacement else dest._style; dest.value=v or None
            if v: dest.data_type='s'
        m.cell(row,4).number_format='@'
        for i,col in enumerate('BDETA CIOJUS'.replace(' ',''),1):
            dest=s.cell(row,i); dest._style=copy(s.cell(last,i)._style); dest.value=f'=IF(\'Proof Registry\'!${col}${row}="","",\'Proof Registry\'!${col}${row})'
        for table,col in ((mt,'U'),(st,'K')):
            table.ref=f'A4:{col}{end}'
            if table.autoFilter: table.autoFilter.ref=table.ref; table.autoFilter.sortState=None
            table.sortState=None
        for rr in w['Dashboard'].iter_rows():
            for cell in rr:
                if cell.data_type=='f': cell.value=re.sub(r'(\$[A-Z]+\$)'+str(last)+r'\b',lambda x:x.group(1)+str(end),cell.value)
        from openpyxl.workbook.properties import CalcProperties
        if w.calculation is None: w.calculation=CalcProperties()
        w.calculation.fullCalcOnLoad=True; w.calculation.forceFullCalc=True; w.calculation.calcMode='auto'
        fd,name=tempfile.mkstemp(prefix='.proof_publish_',suffix='.xlsx',dir=book.parent); os.close(fd); temp=Path(name); w.save(temp); restore_numeric_payload(book,temp,exclude_row=row if replacement else None)
        new=load_library(temp)
        actual=[x for x in new.records if x.row==row]
        if ([x for x in new.records if x.row!=row]!=[x for x in lib.records if x.row!=row]
                or new.inventory!=lib.inventory or len(new.records)!=len(lib.records)+(0 if replacement else 1)
                or len(actual)!=1 or actual[0].id!=c.id or actual[0].item!=c.item.strip() or actual[0].sha!=c.sha or actual[0].path!=stored):
            raise ValueError('Staged workbook validation failed; no changes')
        with zipfile.ZipFile(book) as a,zipfile.ZipFile(temp) as b:
            if b.testzip(): raise ValueError('Staged ZIP invalid')
            if [r for r in read_sheet(a,'Proof Registry') if r[0]>=5 and r[0]!=row] != [r for r in read_sheet(b,'Proof Registry') if 5<=r[0]<=last and r[0]!=row]: raise ValueError('Existing master rows changed; no changes')
            a_hist=revision_rows(a); b_hist=revision_rows(b)
            if replacement:
                if b_hist[:-1]!=a_hist or len(b_hist)!=len(a_hist)+1 or b_hist[-1][1].get('A')!=replacement.id or b_hist[-1][1].get('W')!=c.id or b_hist[-1][1].get('Y')!=stored_path(archive): raise ValueError('Revision history validation failed')
            elif a_hist!=b_hist: raise ValueError('Revision history changed unexpectedly')
            for sheet in ('PDF Inventory','Scan Issues'):
                if read_sheet(a,sheet)!=read_sheet(b,sheet): raise ValueError(f'{sheet} changed; no changes')
        if sha256(book)!=original or book.with_name('~$'+book.name).exists() or not unchanged_pdf(p,c.sha,source_stat.st_mtime_ns): raise ValueError('Workbook or PDF changed during publish; retry')
        backup=book.with_name(f'{book.stem}_Backup_{datetime.now():%Y%m%d_%H%M%S}_{uuid.uuid4().hex[:6]}.xlsx'); shutil.copy2(book,backup)
        if sha256(backup)!=original or sha256(book)!=original or book.with_name('~$'+book.name).exists(): raise ValueError('Backup or concurrent edit check failed')
        if replacement:
            if not unchanged_pdf(old_pdf,replacement.sha.lower(),old_stamp): raise ValueError('Previous PDF changed before archive; retry')
            archive.parent.mkdir(parents=True,exist_ok=False)
            install_pdf_copy(old_pdf,archive,replacement.sha.lower(),old_stamp); archived=True
        if target!=p:
            install_pdf_copy(p,target,c.sha,source_stat.st_mtime_ns); installed=True
        if not unchanged_pdf(target,c.sha,source_stat.st_mtime_ns) or not unchanged_pdf(p,c.sha,source_stat.st_mtime_ns) or sha256(book)!=original or book.with_name('~$'+book.name).exists():
            raise ValueError('Workbook or PDF changed before commit; retry')
        if replacement and (not unchanged_pdf(archive,replacement.sha.lower(),old_stamp) or not unchanged_pdf(old_pdf,replacement.sha.lower(),old_stamp)):
            raise ValueError('Previous PDF or archive changed before commit; retry')
        expected=sha256(temp)
        os.replace(temp,book); temp=None
        # Do not remove the original unless we know the new workbook and PDF
        # are both present and verified. A crash can leave two copies, never a
        # registry pointing exclusively to a name that has not been created.
        try:
            if sha256(book)!=expected or not unchanged_pdf(target,c.sha,source_stat.st_mtime_ns):
                raise ValueError('Post-commit verification failed')
            if replacement:
                try:
                    if not unchanged_pdf(archive,replacement.sha.lower(),old_stamp) or not unchanged_pdf(old_pdf,replacement.sha.lower(),old_stamp): raise ValueError('Previous PDF or archive changed; retained')
                    old_pdf.unlink()
                except Exception as e: on_warning(f'Revision saved; previous PDF may remain at {old_pdf}. Verified archive: {archive}. Cleanup warning: {e}')
            if target!=p:
                if not unchanged_pdf(p,c.sha,source_stat.st_mtime_ns): raise ValueError('Original changed; retained')
                p.unlink()
        except Exception as e:
            on_warning(f'Workbook replacement completed, but final verification/old-name cleanup was not confirmed: {e}. Original may remain at {p}. Verify the registry and both paths before removing anything.')
        return backup
    except Exception:
        # Roll back only our own verified copy, and only when the old workbook
        # and source are still intact. If an SMB commit is uncertain, keep both.
        if installed:
            try:
                if sha256(book)==original and unchanged_pdf(p,c.sha,source_stat.st_mtime_ns) and unchanged_pdf(target,c.sha,source_stat.st_mtime_ns):
                    target.unlink()
                else: on_warning(f'Publish interrupted; retained both PDF paths for recovery: {p} | {target}')
            except Exception as e: on_warning(f'Publish interrupted; normalized PDF may remain at {target}: {e}')
        if archived:
            try:
                if sha256(book)==original and unchanged_pdf(old_pdf,replacement.sha.lower(),old_stamp) and unchanged_pdf(archive,replacement.sha.lower(),old_stamp):
                    archive.unlink(); archive.parent.rmdir()
                else: on_warning(f'Revision archive retained for recovery: {archive}')
            except Exception as e: on_warning(f'Revision archive retained at {archive}: {e}')
        raise
    finally:
        w.close()
        if temp: temp.unlink(missing_ok=True)


def gui(interval=INTERVAL_SECONDS, *, parent=None, book_var=None, root_var=None, on_review=lambda:None, on_publish=lambda:None, on_status=lambda *_:None, allow_publish=True, automatic=True):
    import tkinter as tk
    from tkinter import ttk, messagebox, filedialog, simpledialog
    standalone=parent is None
    win=tk.Tk() if standalone else parent.winfo_toplevel()
    if standalone:
        win.title(__import__('version').title('Proof Monitor')); from branding import set_window_icon; set_window_icon(win); win.geometry('1200x800'); win.minsize(950,650)
    frame=ttk.Frame(win if standalone else parent,padding=16); frame.pack(fill='both',expand=True)
    title_row=ttk.Frame(frame); title_row.pack(fill='x')
    ttk.Label(title_row,text='New proofs',font=('Segoe UI',17,'bold')).pack(side='left')
    ttk.Label(title_row,text=('Review and publish new PDFs here. Monitoring continues while you search.' if allow_publish else 'New files are detected automatically. An administrator must publish them.'),wraplength=620,style='Muted.TLabel').pack(side='left',padx=12)
    book=book_var if book_var is not None else tk.StringVar(value=DEFAULT_BOOK); root=root_var if root_var is not None else tk.StringVar(value=DEFAULT_ROOT); verify=tk.BooleanVar(value=False); tidy=tk.BooleanVar(value=allow_publish); auto=tk.BooleanVar(value=automatic); recover=tk.BooleanVar(value=False)
    for label,var,func in [('Master workbook',book,lambda:filedialog.askopenfilename(filetypes=[('Excel','*.xlsx')])),('Proof folder',root,filedialog.askdirectory)] if standalone else []:
        r=ttk.Frame(frame); r.pack(fill='x',pady=3); ttk.Label(r,text=label,width=18).pack(side='left'); ttk.Entry(r,textvariable=var).pack(side='left',fill='x',expand=True)
        def browse(v=var,f=func):
            x=f()
            if x:v.set(x)
        ttk.Button(r,text='Browse',command=browse).pack(side='left')
    tools=ttk.Frame(frame); tools.pack(fill='x',pady=3)
    if allow_publish:
        def control():
            from customer_control import desktop
            desktop(win,book.get(),root.get())
        ttk.Button(tools,text='Customer control',command=control).pack(side='right',padx=4)
        def holds():
            # V2.24: proofs sent from the Label Spec Builder, waiting for customer approval
            from handoff_gui import desktop as hold_window
            hold_window(win,book.get(),root.get(),on_publish=on_publish)
        ttk.Button(tools,text='Proofs on hold',command=holds).pack(side='right',padx=4)
    monitor_text=tk.StringVar(value='Monitor starting…'); ttk.Label(frame,textvariable=monitor_text,foreground='#156082',font=('Segoe UI',10,'bold')).pack(anchor='w')
    msg=tk.StringVar(value='Ready'); summary=tk.StringVar(value='Ready to check for new PDFs.')
    def concise_message(*_):
        m=msg.get(); summary.set(m.split(' | report:')[0] if ' | report:' in m else (m[:135]+'…' if len(m)>135 else m))
    msg.trace_add('write',concise_message)
    ttk.Label(frame,textvariable=summary,wraplength=960,style='Muted.TLabel').pack(fill='x'); bar=ttk.Progressbar(frame); bar.pack(fill='x',pady=(3,5))
    cols=('status','id','customer','name','issue')
    workspace=ttk.Frame(frame); workspace.pack(fill='both',expand=True)
    form=ttk.Frame(workspace,style='Card.TFrame',padding=14,width=345); form.pack(side='right',fill='y'); form.pack_propagate(False)
    tableframe=ttk.Frame(workspace);tableframe.pack(side='left',fill='both',expand=True,padx=(0,12))
    tree=ttk.Treeview(tableframe,columns=cols,displaycolumns=('status','customer','name'),show='headings',height=8,selectmode='browse');tree.grid(row=0,column=0,sticky='nsew')
    ys=ttk.Scrollbar(tableframe,orient='vertical',command=tree.yview);ys.grid(row=0,column=1,sticky='ns')
    xs=ttk.Scrollbar(tableframe,orient='horizontal',command=tree.xview);xs.grid(row=1,column=0,sticky='ew')
    tree.configure(yscrollcommand=ys.set,xscrollcommand=xs.set);tableframe.rowconfigure(0,weight=1);tableframe.columnconfigure(0,weight=1)
    for col,w in zip(cols,(100,175,155,330,420)): tree.heading(col,text={'name':'PDF File'}.get(col,col.title())); tree.column(col,width=w,minwidth=75)
    tree.tag_configure('odd',background='#F5F8FA');tree.tag_configure('even',background='#FFFFFF')
    actions=ttk.Frame(form,style='Card.TFrame'); actions.pack(side='bottom',fill='x')
    ttk.Label(form,text='REVIEW SELECTED PROOF',style='CardMuted.TLabel',font=('Segoe UI',9,'bold')).pack(anchor='w',pady=(0,5))
    fields={k:tk.StringVar() for k in ('customer','item','size','classification','description')}
    ui=ttk.Style(win); ui.configure('Review.TEntry',padding=5); ui.configure('Review.TCombobox',padding=5)
    grid=ttk.Frame(form,style='Card.TFrame'); grid.pack(fill='x')
    for k,label,row,col,span in [('customer','Customer name',0,0,2),('item','UPC / Item number',2,0,2),('size','Label size',4,0,1),('classification','Type',4,1,1),('description','Item description',6,0,2)]:
        ttk.Label(grid,text=label,style='CardMuted.TLabel').grid(row=row,column=col,columnspan=span,sticky='w',padx=(0,4),pady=(2,0))
        control=ttk.Combobox(grid,textvariable=fields[k],values=['UPC','Non-UPC','Review'],style='Review.TCombobox',width=9,state='readonly' if allow_publish else 'disabled') if k=='classification' else ttk.Entry(grid,textvariable=fields[k],style='Review.TEntry',width=14,state='normal' if allow_publish else 'readonly')
        control.grid(row=row+1,column=col,columnspan=span,sticky='ew',padx=(0,4),pady=(0,1))
    grid.columnconfigure(0,weight=1); grid.columnconfigure(1,weight=1)
    candidate_info=tk.StringVar(value='Select a file to review.'); ttk.Label(form,textvariable=candidate_info,style='CardMuted.TLabel',wraplength=280,justify='left').pack(anchor='w',fill='x',pady=(4,3))
    rows=[]; q=queue.Queue(); cancelled=threading.Event(); busy=False; scanning=False; scanned=None; state=MonitorState(); drafts={}; active_key=None; next_run=time.monotonic()+0.5; prompt_open=False; last_report_path=None; queued=None
    def scope():return (book.get().strip(),root.get().strip())
    def chosen():
        sel=tree.selection(); return rows[int(sel[0])] if sel and int(sel[0])<len(rows) else None
    def save_draft():
        if active_key is not None: drafts[active_key]={k:v.get() for k,v in fields.items()}
    def publish_reason(c):
        if not allow_publish:return 'QA read-only mode. Open Proof Management to register.'
        if queued is not None:return 'Registration queued. Waiting for the current check to finish.'
        if busy and not scanning:return 'Registration in progress. Please wait.'
        if not c:return 'Select a new proof to register.'
        if c.status!='New':return 'Cannot publish: '+c.status+' — '+c.issue
        if c.historical:return 'Historical artwork is excluded.'
        if age_status(c.date)!='current':return renewal_warning(c.date)
        if scanned!=scope():return 'Run Scan Now to confirm this workbook and proof folder.'
        # The sample path is a local bundled file, not an administrator registry.
        if os.path.normcase(os.path.abspath(book.get().strip()))==os.path.normcase(str(HERE/'Proof_Registry_Optimized.xlsx')):return 'Offline sample is read-only. Select the live registry.'
        values={k:v.get().strip() for k,v in fields.items()}
        missing=[label for k,label in [('customer','customer'),('item','UPC / item'),('size','label size')] if not values[k]]
        if missing:return 'Complete: '+', '.join(missing)+'.'
        if values['classification'] not in ('UPC','Non-UPC'):return 'Choose UPC or Non-UPC as the type.'
        if values['classification']=='UPC' and not re.fullmatch(r'\d{8,14}',values['item']):return 'UPC must contain 8–14 digits. Select Non-UPC for other items.'
        return ''
    def update_publish(*_):
        c=chosen();reason=publish_reason(c)
        add.configure(state='disabled' if reason else 'normal')
        publish_help.set(reason or ('Ready. Click Publish to register after this background check.' if scanning else 'Ready to publish.'))
    def select(event=None):
        nonlocal active_key
        c=chosen(); key=identity(c) if c else None
        if key!=active_key:
            save_draft(); active_key=key
            for k,v in fields.items(): v.set(drafts.get(key,{}).get(k,getattr(c,k) if c else ''))
        candidate_info.set((c.id+'  /  '+('Historical recovery — confirm current artwork' if c.historical else c.status)) if c else 'Select a file to review.')
        update_publish()
    def workmode(active,is_scan=False):
        nonlocal busy,scanning
        busy=active; scanning=active and is_scan; start.configure(state='disabled' if active else 'normal'); stop.configure(state='normal' if scanning else 'disabled'); select()
    scan_cache={}
    def start_scan(automatic=False):
        nonlocal next_run,last_report_path
        if busy or prompt_open or queued is not None:return
        b,r=scope(); v=verify.get() and not automatic; include_history=False; clean=allow_publish and tidy.get()
        if state.scope!=(b,r):
            state.switch((b,r)); last_report_path=None; drafts.clear()
        old_signature=state.last_report; cancelled.clear(); workmode(True,True); msg.set('Checking for new proofs…')
        def worker():
            try:
                # Throttle progress messages; do not flood the Tk queue on a large share.
                last=[0.0]
                def progress(i,n,t):
                    now=time.monotonic()
                    if now-last[0]>=0.15 or (n and i==n):q.put(('progress',(i,n,t)));last[0]=now
                data,known,total=scan(b,r,progress,cancelled.is_set,v,optimization=scan_cache,include_historical=include_history)
                cleaned=0
                if clean:
                    import proof_cleanup
                    moved,_=proof_cleanup.run(b,r,data)
                    if moved:
                        cleaned=len(moved)
                        data,known,total=scan(b,r,progress,cancelled.is_set,False,optimization=scan_cache,include_historical=include_history)
                signature=fingerprint(data); path=None; report_error=None
                if not automatic or signature!=old_signature:
                    try:path=report(data)
                    except Exception as e:report_error=str(e)
                q.put(('scan',(data,known,total,path,signature,report_error,(b,r),automatic,cleaned)))
            except Exception as e:q.put(('scan_error',(str(e),automatic,(b,r))))
        threading.Thread(target=worker,daemon=True).start()
    def toggle_auto():
        nonlocal next_run
        if auto.get():next_run=time.monotonic()+0.5
        else:
            if scanning:cancelled.set()
            monitor_text.set('Monitor paused. Scan Now remains available.')
    def stop_scan():
        auto.set(False); toggle_auto(); cancelled.set(); msg.set('Stopping scan; waiting for current network operation…')
    def begin_publish(c,d,b,r,previous=None):
        save_draft(); workmode(True); msg.set('Validating and staging workbook…')
        def worker():
            notes=[]
            try:
                target=canonical_pdf(Path(d.path).resolve(),d,d.date)
                backup=publish(b,r,d,replacement=previous,on_warning=notes.append,approval_confirmed=True)
                q.put(('published',(c,backup,notes,target,d,previous)))
            except Exception as e:q.put(('publish_error',str(e)+('\n'+'\n'.join(notes) if notes else '')))
        threading.Thread(target=worker,daemon=True).start()
    def add_one():
        nonlocal prompt_open,queued
        c=chosen(); reason=publish_reason(c)
        if reason:return
        d=replace(c,**{k:v.get().strip() for k,v in fields.items()}); b,r=scanned
        prompt_open=True; previous=None
        try:
            candidates=replacement_matches(load_library(b),d)
            if d.historical and historical_item_matches(load_library(b),d):
                messagebox.showwarning('Existing active item','Historical recovery cannot replace an active proof. Verify current artwork and use a new PDF for revisions.',parent=win);return
            if len(candidates)==1 and d.replaces and candidates[0].id==d.replaces:
                previous=candidates[0]
            elif len(candidates)==1:
                old=candidates[0]
                choice=messagebox.askyesnocancel('Existing item found',f'{old.customer} | {old.item}\nCurrent size: {old.size} | New size: {d.size}\nCurrent ID: {old.id}\n\nYES: Replace this proof and archive the previous PDF.\nNO: Keep both only for independently required, customer-approved versions. For renewals, choose Replace.\nCANCEL: Do not publish.',parent=win)
                if choice is None:return
                if choice:previous=old
            elif candidates:
                listing='\n'.join(f'{x.id} | {x.size} | {x.date}' for x in candidates[:25])
                choice=simpledialog.askstring('Multiple existing proofs',f'Select the exact previous Proof ID (check size/date), or enter NEW to keep all existing proofs.\n\n{listing}'+('\nMore entries exist; use Proof Search to find the full ID.' if len(candidates)>25 else ''),parent=win)
                if choice is None:return
                if choice.strip().upper()!='NEW':
                    chosen_old=[x for x in candidates if x.id==choice.strip().upper()]
                    if len(chosen_old)!=1:messagebox.showwarning('Not published','Choose a unique matching Proof ID.',parent=win);return
                    previous=chosen_old[0]
            if previous:
                confirmed=messagebox.askyesno('Confirm proof replacement',f'Replace {previous.id} with {d.id}?\n{d.customer} | {d.item}\nPrevious size: {previous.size} | New size: {d.size}\n\nConfirm the customer approved this exact NEW proof and all specifications are correct. The previous PDF and registry row will be archived; QA will see the new active proof. Close Excel first.',parent=win)
            else:confirmed=messagebox.askyesno('Publish reviewed proof' ,('Historical recovery: confirm the customer has authorized this exact artwork for current use. Do not publish an obsolete revision.\n\n' if d.historical else '')+f'Confirm you opened the PDF, verified all fields, and obtained customer approval for this exact proof. Register {d.id} as Reviewed and rename the PDF to Customer - Proof ID - Date Last Modified? Existing master records remain unchanged; the derived Search table is synchronized. Close desktop Excel first.',parent=win)
        except Exception as e:
            messagebox.showerror('Cannot check existing items',str(e),parent=win);return
        finally: prompt_open=False
        if not confirmed:return
        prompt_open=True
        try:
            approved_on=simpledialog.askstring('Customer approval date','Enter the actual customer approval date (YYYY-MM-DD). Do not use today unless approved today.'+(' Pre-filled from the PROOF INFO block; check it.' if d.approval_date else ''),initialvalue=d.approval_date,parent=win)
            if approved_on is None:return
            try:approved_on,evidence=validate_approval(approved_on,d.approval_reference,d.date)
            except ValueError as e:messagebox.showwarning('Approval information required',str(e),parent=win);return
            d=replace(d,approval_date=approved_on,approval_reference=evidence)
        finally:prompt_open=False
        if (b,r)!=scope() or scanned!=(b,r):
            messagebox.showwarning('Registration not started','Source changed. Scan and select the proof again.',parent=win);return
        match=next((x for x in rows if identity(x)==identity(d)),None)
        if match is None:
            messagebox.showwarning('Registration not started','The proof changed or is no longer new. Scan again.',parent=win);return
        if scanning:
            queued=(d,b,r,previous);save_draft();update_publish();msg.set('Registration queued; finishing the current background check.')
        else:begin_publish(match,d,b,r,previous)
    def finish_queued(data,why=''):
        nonlocal queued
        if queued is None:return False
        d,b,r,previous=queued;queued=None
        match=next((c for c in data if identity(c)==identity(d)),None)
        if why or (b,r)!=scope() or match is None:
            update_publish();msg.set('Registration not started — '+(why or 'Proof or source changed. Scan and select it again.')+' Review information retained when the same proof is available.')
            messagebox.showwarning('Registration not started',msg.get(),parent=win);return False
        begin_publish(match,d,b,r,previous);return True
    def open_file():
        c=chosen()
        if not c or not c.path or scanned!=scope():return
        try:
            if os.name=='nt':os.startfile(c.path)
            else: __import__('subprocess').Popen(['xdg-open',c.path])
        except OSError as e:messagebox.showerror('Open failed',str(e))
    ttk.Checkbutton(tools,text='Monitor automatically',variable=auto,command=toggle_auto).pack(side='left')
    start=ttk.Button(tools,text='Scan Now',command=start_scan); start.pack(side='left',padx=4)
    stop=ttk.Button(tools,text='Pause / Stop Scan',command=stop_scan,state='disabled');stop.pack(side='left')
    advanced=ttk.Frame(frame); advanced_open=False
    def toggle_advanced():
        nonlocal advanced_open
        advanced_open=not advanced_open
        if advanced_open: advanced.pack(fill='x',before=workspace,pady=(0,4))
        else: advanced.pack_forget()
    ttk.Button(tools,text='Options',command=toggle_advanced).pack(side='right')
    ttk.Checkbutton(advanced,text='Verify existing hashes (manual scan only)',variable=verify).pack(side='left')
    def details():
        c=chosen(); messagebox.showinfo('Monitor details',msg.get()+('\n\n'+c.path+'\n'+c.issue if c else ''),parent=win)
    ttk.Button(advanced,text='Scan report / file details',command=details).pack(side='left',padx=8)
    if allow_publish:
        ttk.Checkbutton(advanced,text='Move duplicate copies to the _Cleanup folder automatically',variable=tidy).pack(side='left',padx=8)
        def undo_cleanup():
            import proof_cleanup
            found=proof_cleanup.batches(root.get().strip())
            if not found:messagebox.showinfo('Restore cleanup','No cleanup batches found in this proof folder.',parent=win);return
            if not messagebox.askyesno('Restore cleanup',f'Put every file from the most recent cleanup ({found[0].name}) back where it was?',parent=win):return
            done,skipped=proof_cleanup.restore(found[0])
            messagebox.showinfo('Restore cleanup',f'{len(done)} file(s) restored.'+('\n\nNot restored:\n'+'\n'.join(skipped[:15]) if skipped else ''),parent=win)
        ttk.Button(advanced,text='Restore last cleanup',command=undo_cleanup).pack(side='left')
    ttk.Button(actions,text='Open Selected File',command=open_file).pack(fill='x',pady=(4,3))
    add=ttk.Button(actions,text='Publish Selected Reviewed Proof',style='Primary.TButton',command=add_one,state='disabled');add.pack(fill='x',pady=(3,0))
    publish_help=tk.StringVar(value='Select a new proof to register.'); ttk.Label(actions,textvariable=publish_help,style='CardMuted.TLabel',wraplength=280,justify='left').pack(anchor='w',fill='x',pady=(4,0))
    for var in fields.values():var.trace_add('write',update_publish)
    recover.trace_add('write',update_publish)
    tree.bind('<<TreeviewSelect>>',select);tree.bind('<Double-1>',lambda e:open_file())
    def replace_rows(data):
        nonlocal active_key
        if data==rows and len(tree.get_children())==len(rows):
            update_publish();return
        previous=active_key;save_draft();active_key=None
        rows[:]=data;tree.delete(*tree.get_children());selected=None
        for i,c in enumerate(rows):
            tree.insert('','end',iid=str(i),values=('Historical' if c.historical else c.status,c.id,c.customer,Path(c.path).name,c.issue),tags=('odd' if i%2 else 'even',))
            if identity(c)==previous:selected=str(i)
        # Keep drafts for temporarily missing/conflicting files until the source changes.
        if selected is not None:tree.selection_set(selected);tree.see(selected)
        else:
            for v in fields.values():v.set('')
        select()
    def notify(fresh):
        nonlocal prompt_open
        if not fresh:return
        names='\n'.join('• '+Path(c.path).name+(f'  (update to {c.replaces})' if c.replaces else '') for c in fresh[:5]);more=f'\n…and {len(fresh)-5} more.' if len(fresh)>5 else ''
        prompt_open=True
        try:
            win.deiconify();win.lift()
            if messagebox.askyesno('New proofs detected',f'{len(fresh)} new PDF proof(s) detected.\n\n{names}{more}\n\nReview now? Nothing is published automatically. Choose No to review later.',parent=win):
                on_review();win.deiconify();win.lift();win.focus_force()
                if active_key is None:
                    idx=next((i for i,c in enumerate(rows) if identity(c)==identity(fresh[0])),None)
                    if idx is not None:tree.selection_set(str(idx));tree.see(str(idx));select()
        finally:prompt_open=False
    def poll():
        nonlocal scanned,next_run,last_report_path
        try:
            while True:
                kind,val=q.get_nowait()
                if kind=='progress':
                    i,n,t=val;bar.configure(maximum=max(n,1),value=i);msg.set(f'Checking {i:,} / {n:,} files' if n else t)
                elif kind=='scan':
                    data,known,total,path,signature,report_error,which,automatic,cleaned=val
                    next_run=time.monotonic()+interval
                    if automatic and not auto.get():
                        workmode(False);msg.set('Automatic check paused — pending list retained.');finish_queued([], 'Background check paused.');continue
                    if which!=scope():
                        workmode(False);msg.set('Source changed during scan. Results discarded; checking new location next.');next_run=time.monotonic()+0.5;finish_queued([], 'Source changed.');continue
                    scanned=which;replace_rows(data);workmode(False)
                    if path:state.last_report=signature;last_report_path=path
                    fresh=state.new_alerts(rows) if queued is None and not prompt_open and (not automatic or auto.get()) else []
                    pending=sum(c.status=='New' for c in rows); other=len(rows)-pending
                    msg.set((f'Moved {cleaned} duplicate cop{"y" if cleaned==1 else "ies"} to _Cleanup | ' if cleaned else '')+f'Checked {total:,} files | {known:,} known PDFs skipped | {pending} new pending | {other} issues/other | report: {last_report_path or "none"}'+(f' | Report error: {report_error}' if report_error else ''))
                    if finish_queued(data):continue
                    if fresh:notify(fresh)
                elif kind=='published':
                    c,backup,notes,target,d,previous=val; drafts.pop(identity(c),None);
                    if c in rows:
                        i=rows.index(c);c.status='Published';c.path=str(target)
                        for k in fields: setattr(c,k,getattr(d,k))
                        tree.set(str(i),'status','Published');tree.set(str(i),'name',target.name);tree.set(str(i),'customer',c.customer)
                    workmode(False);msg.set(f'Published. Backup: {backup}.');next_run=time.monotonic()+interval;on_publish();messagebox.showinfo('Published',('Previous proof archived; replacement registered.\n' if previous else 'Reviewed proof added.\n')+'PDF: '+target.name+'\nThe integrated lookup reloads automatically. Excel recalculates Search on opening.'+('\n\nWARNING: '+'\n'.join(notes) if notes else ''),parent=win)
                elif kind=='scan_error':
                    text,automatic,which=val
                    if which!=scope() or not cancelled.is_set():scanned=None
                    workmode(False);next_run=time.monotonic()+interval;msg.set('Check stopped: '+text+' — no workbook changes.')
                    finish_queued([], 'Background check did not complete: '+text)
                    if not automatic:messagebox.showerror('Stopped safely',text)
                elif kind=='publish_error':workmode(False);next_run=time.monotonic()+interval;msg.set('Publish stopped: '+val+' — review draft retained.');messagebox.showerror('Registration not saved',val+'\n\nYour review fields are still here. Close Excel if open, then retry publishing.',parent=win)
        except queue.Empty:pass
        if auto.get():
            if busy:monitor_text.set('Monitor ON • '+('Registration queued; finishing check…' if queued is not None else 'Checking in background…' if scanning else 'Publishing; automatic check deferred'))
            elif prompt_open:monitor_text.set('Monitor ON • Waiting for response')
            else:
                remain=max(0,int(next_run-time.monotonic()+0.999));monitor_text.set(f'Monitor ON • Next check in {remain}s • Keep this window open')
                if time.monotonic()>=next_run:start_scan(True)
        else:monitor_text.set('Monitor paused. Use Scan Now or enable automatic monitoring.')
        on_status(monitor_text.get(),sum(c.status=='New' for c in rows) if scanned==scope() else 0,msg.get() if scanned!=scope() else '')
        win.after(150,poll)
    def close():
        if busy:
            if scanning:stop_scan();msg.set('Stopping. Close again once the scan has stopped.')
            else:messagebox.showwarning('Publishing','Wait for publishing to finish before closing.')
            return
        win.destroy()
    def source_changed(*_):
        nonlocal scanned,next_run,active_key
        scanned=None; next_run=time.monotonic()+0.5; active_key=None; drafts.clear();rows.clear();tree.delete(*tree.get_children());select()
        for v in fields.values():v.set('')
        if scanning:cancelled.set()
    # Keep a publish scope fixed until the operation returns. UI changes do not
    # redirect an in-flight write, and a changed source clears the old candidates.
    book.trace_add('write',source_changed);root.trace_add('write',source_changed)
    win.protocol('WM_DELETE_WINDOW',close);win.after(150,poll)
    if standalone:win.mainloop()
    return {'busy':lambda:busy,'scanning':lambda:scanning,'close':close}
if __name__=='__main__':gui()

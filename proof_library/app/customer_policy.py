"""Customer approval metadata and conservative two-year rules.
A file timestamp is not customer approval. Never infer historical approval dates.
"""
from datetime import date,timedelta
import json
from proof_age import parse_date, anniversary, age_status
PREFIX='Customer approval record: '

def validate_approval(approved_on, evidence, modified, today=None):
    today=today or date.today(); d=parse_date(approved_on); m=parse_date(modified)
    evidence=str(evidence or '').strip()
    if not d or d>today:raise ValueError('Enter the actual customer approval date (YYYY-MM-DD), not a future date.')
    if not m or m>today or d<m:raise ValueError('Approval date must be on or after the recorded proof modification date. Verify the exact approved PDF.')
    if age_status(d,today)!='current' or age_status(m,today)!='current':raise ValueError('Artwork renewal required: the proof and approval must both be within two years.')
    # V2.24.1: the approval date is what is required; a reference is optional (kept when one is given).
    if len(evidence)>350 or any(ord(x)<32 for x in evidence):raise ValueError('Approval reference must be one line of up to 350 characters.')
    return d.isoformat(),evidence

def approval_note(approved_on,evidence):
    return PREFIX+json.dumps({'date':approved_on,'reference':evidence},ensure_ascii=False,separators=(',',':'))

def approval(p):
    notes=p.notes or ''
    if PREFIX not in notes:return None,''
    try:
        d=json.loads(notes.rsplit(PREFIX,1)[1]);dt=parse_date(d['date']);ref=d['reference']
        if dt and isinstance(ref,str):return dt,ref.strip()
    except (ValueError,KeyError,TypeError,AttributeError):pass
    return None,''

def assessment(p,today=None):
    today=today or date.today(); modified=parse_date(p.date); approved,ref=approval(p)
    if p.status.strip().casefold()!='reviewed':return 'Pending review',None
    if not modified or modified>today:return 'Date needs verification',None
    due=anniversary(modified) # policy: old PDF must be replaced, even if someone reconfirms it later
    if approved and (approved>today or approved<modified):return 'Approval date needs verification',due
    if approved:due=min(due,anniversary(approved))
    days=(due-today).days
    if days<=0:return 'Renewal required',due
    if not approved:return 'Approval date not recorded',due
    if days<=30:return 'Due within 30 days',due
    if days<=60:return 'Due within 60 days',due
    if days<=90:return 'Due within 90 days',due
    return 'Current — approval documented',due


def record_existing_approval(book,root,pid,expected_hash,approved_on,evidence):
    """Record an actual existing approval without changing artwork, dates or other rows."""
    import os,uuid,shutil,tempfile,zipfile
    from pathlib import Path
    from datetime import datetime
    from proof_lookup import load_library, resolve_pdf, sha256, read_sheet, SHA_RE, DEMO_BOOK
    from proof_lookup import S,R,get_mapping
    from xml.dom import minidom
    import xml.etree.ElementTree as ET
    import posixpath
    book=Path(book);root=Path(root)
    if book.resolve()==DEMO_BOOK.resolve():raise ValueError('Bundled sample is read-only.')
    lock=book.with_name(book.name+'.publish.lock');fd=os.open(lock,os.O_CREAT|os.O_EXCL|os.O_WRONLY);os.close(fd)
    stage=None
    try:
        if book.with_name('~$'+book.name).exists():raise PermissionError('Close Excel first.')
        digest=sha256(book);lib=load_library(book);matches=[p for p in lib.records if p.id==pid]
        if len(matches)!=1:raise ValueError('Select a unique active Proof ID.')
        p=matches[0]
        if p.status.casefold()!='reviewed' or not SHA_RE.fullmatch(p.sha) or p.sha!=expected_hash:raise ValueError('Proof changed or is not verified; refresh.')
        if approval(p)[0]:raise ValueError('Approval already documented. Do not reset the approval date; create a new proof for renewal.')
        d,ref=validate_approval(approved_on,evidence,p.date);resolve_pdf(p,lib,root)
        # Patch the single notes cell in the original sheet XML. Do not rewrite
        # formula caches, shared strings, other worksheets or exact numeric cells.
        fd,name=tempfile.mkstemp(dir=book.parent,suffix='.xlsx',prefix='.approval_');os.close(fd);stage=Path(name)
        with zipfile.ZipFile(book) as original,zipfile.ZipFile(stage,'w',zipfile.ZIP_DEFLATED) as output:
            original_rows=read_sheet(original,'Proof Registry');head,mapping=get_mapping(original_rows,('id','notes'))
            if head!=4 or mapping['notes']!='P' or mapping['id']!='A':raise ValueError('Unexpected master layout; no changes.')
            raw=dict(original_rows)[p.row];old=raw.get('P','');new=(old+'\n' if old else '')+approval_note(d,ref)
            if len(new)>32000:raise ValueError('Notes too long; contact administrator.')
            wb=ET.fromstring(original.read('xl/workbook.xml'));sheet=next(x for x in wb.find(S+'sheets') if x.get('name')=='Proof Registry');target=next(x.get('Target') for x in ET.fromstring(original.read('xl/_rels/workbook.xml.rels')) if x.get('Id')==sheet.get(R+'id'))
            sheet_path=target.lstrip('/') if target.startswith('/') else posixpath.normpath(posixpath.join('xl',target))
            ns=S[1:-1];doc=minidom.parseString(original.read(sheet_path));row=next(r for r in doc.getElementsByTagNameNS(ns,'row') if r.getAttribute('r')==str(p.row));cells=[x for x in row.childNodes if x.nodeType==x.ELEMENT_NODE and x.localName=='c'];addr='P'+str(p.row)
            cell=next((x for x in cells if x.getAttribute('r')==addr),None)
            def make(tag):return doc.createElementNS(ns,(row.prefix+':' if row.prefix else '')+tag)
            if cell is None:
                cell=make('c');cell.setAttribute('r',addr)
                after=next((x for x in cells if x.getAttribute('r').rstrip('0123456789') in ('Q','R','S','T','U')),None)
                if after:row.insertBefore(cell,after)
                else:row.appendChild(cell)
            if cell.getElementsByTagNameNS(ns,'f'):raise ValueError('Notes contain a formula; no changes.')
            while cell.firstChild:cell.removeChild(cell.firstChild)
            cell.setAttribute('t','inlineStr');inline=make('is');t=make('t');t.setAttributeNS('http://www.w3.org/XML/1998/namespace','xml:space','preserve');t.appendChild(doc.createTextNode(new));inline.appendChild(t);cell.appendChild(inline)
            for info in original.infolist():output.writestr(info,doc.toxml(encoding='UTF-8') if info.filename==sheet_path else original.read(info.filename))
            doc.unlink()
        with zipfile.ZipFile(book) as a,zipfile.ZipFile(stage) as b:
            if b.testzip():raise ValueError('Invalid staged workbook.')
            before=dict(read_sheet(a,'Proof Registry'));after=dict(read_sheet(b,'Proof Registry'))
            before[p.row]['P']=new
            if before!=after:raise ValueError('Other registry fields changed; no changes.')
            for sheet in ('PDF Inventory','Scan Issues','Proof Search','Proof Revisions'):
                try:old_rows=read_sheet(a,sheet)
                except ValueError:continue
                if old_rows!=read_sheet(b,sheet):raise ValueError(sheet+' changed; no changes.')
        if approval(next(x for x in load_library(stage).records if x.id==pid))[0].isoformat()!=d:raise ValueError('Approval verification failed.')
        if sha256(book)!=digest or book.with_name('~$'+book.name).exists():raise ValueError('Workbook changed; retry.')
        backup=book.with_name(book.stem+'_Approval_Backup_'+uuid.uuid4().hex+'.xlsx');shutil.copy2(book,backup)
        if sha256(backup)!=digest or sha256(book)!=digest or book.with_name('~$'+book.name).exists():raise ValueError('Backup or concurrency check failed.')
        resolve_pdf(p,lib,root);expected=sha256(stage);os.replace(stage,book);stage=None
        if sha256(book)!=expected:raise ValueError('Save not confirmed; inspect workbook and backup.')
        return backup
    finally:
        if stage:stage.unlink(missing_ok=True)
        lock.unlink(missing_ok=True)

"""Proof Library V2.20: streamlined integrated lookup, passive monitoring and administrator review."""
from __future__ import annotations
import argparse
import collections
import hashlib
import ntpath
import os
from pathlib import Path, PureWindowsPath
import posixpath
import re
import subprocess
import sys
import threading
import zipfile
import xml.etree.ElementTree as ET
from decimal import Decimal, InvalidOperation
from functools import lru_cache
from dataclasses import dataclass
from datetime import date
from proof_age import AGE_LABELS, age_status, age_label, counts as age_counts, csv_report, renewal_warning

HERE = Path(__file__).resolve().parent
DEFAULT_ROOT = r'Z:\Proofs'
DEFAULT_BOOK = r'Z:\Proofs\_Proof_Registry\Proof_Registry.xlsx'
DEMO_BOOK = HERE/'Proof_Registry_Optimized.xlsx'
S = '{http://schemas.openxmlformats.org/spreadsheetml/2006/main}'
R = '{http://schemas.openxmlformats.org/officeDocument/2006/relationships}'
ID_RE = re.compile(r'PF-[0-9A-F]{16}', re.I)
SHA_RE = re.compile(r'[a-f0-9]{64}', re.I)


def text(v):
    return '' if v is None else str(v).strip()


def normal(v):
    return ' '.join(text(v).casefold().split())


@lru_cache(maxsize=4096)
def size_key(v):
    """Normalize decimal sizes and x/×, but do not guess unit conversions."""
    val=normal(v).replace('×','x').replace('"','').replace('″','')
    m=re.fullmatch(r'\s*(\d+(?:\.\d+)?|\.\d+)\s*x\s*(\d+(?:\.\d+)?|\.\d+)\s*(in(?:ch(?:es)?)?|mm|cm)?\s*',val)
    if m:
        try:
            a,b=(format(Decimal(x).normalize(),'f') for x in m.group(1,2))
            unit=m.group(3) or ''
            return a+'x'+b, 'in' if unit.startswith('in') else unit
        except InvalidOperation:
            pass
    return re.sub(r'\s+','',val),''


def dimensions_match(requested,proof):
    """Compare numeric size without guessing conversions. Respect separate workbook units.
    A unitless request is a dimension query; an explicit unit requires matching evidence.
    Keep existing persisted item keys unchanged to preserve follow-ups.
    """
    ask,au=size_key(requested);have,hu=size_key(proof.size)
    if not au and any(c in requested for c in ('"','″')):au='in'
    if not hu and any(c in proof.size for c in ('"','″')):hu='in'
    stored=normal(proof.units)
    stored={'inch':'in','inches':'in','"':'in','″':'in'}.get(stored,stored)
    if hu and stored and hu!=stored:return False
    hu=hu or stored
    return ask==have and (not au or au==hu)


def read_sheet(z, name):
    wb=ET.fromstring(z.read('xl/workbook.xml'))
    sheets=wb.find(S+'sheets')
    sheet=next((s for s in sheets if s.get('name')==name),None)
    if sheet is None:
        raise ValueError(f'Worksheet {name!r} not found.')
    rels=ET.fromstring(z.read('xl/_rels/workbook.xml.rels'))
    target=next((r.get('Target') for r in rels if r.get('Id')==sheet.get(R+'id')),None)
    if not target: raise ValueError('Missing worksheet relationship.')
    path=target.lstrip('/') if target.startswith('/') else posixpath.normpath(posixpath.join('xl',target))
    # Shared strings are immutable for this open archive; decode once.
    shared=getattr(z,'_proof_shared_strings',None)
    if shared is None:
        shared=[]
        if 'xl/sharedStrings.xml' in z.namelist():
            shared=[''.join(t.text or '' for t in node.iter(S+'t')) for node in ET.fromstring(z.read('xl/sharedStrings.xml'))]
        z._proof_shared_strings=shared
    result=[]
    for row in ET.fromstring(z.read(path)).iter(S+'row'):
        values={}
        for c in row.findall(S+'c'):
            col=re.match(r'[A-Z]+',c.get('r',''))
            if not col: continue
            t=c.get('t'); v=c.findtext(S+'v',default='')
            if t=='s' and v: v=shared[int(v)]
            elif t=='inlineStr': v=''.join(n.text or '' for n in c.iter(S+'t'))
            if v!='': values[col.group()]=v
        if values: result.append((int(row.get('r','0')),values))
    return result


ALIASES={
 'id':('Proof ID',), 'customer':('Customer','Customer Name'),
 'item':('UPC / Item Number','UPC / Item','UPC','Item Number'),
 'size':('Label Size',), 'classification':('UPC / Non-UPC','Classification'),
 'date':('Date Last Modified','Last Modified'), 'path':('PDF Path','PDF File'),
 'sha':('PDF SHA-256','Content SHA-256'), 'status':('Review Status',),
 'description':('Item Description',), 'notes':('Notes',), 'units':('Units',),
 'duplicate':('Duplicate Status',), 'width':('Width',), 'height':('Height',),
}


def get_mapping(rows, required):
    for n,row in rows[:30]:
        hdr={normal(v):c for c,v in row.items()}
        mapping={k:next((hdr[normal(a)] for a in aliases if normal(a) in hdr),'') for k,aliases in ALIASES.items()}
        if all(mapping[k] for k in required): return n,mapping
    raise ValueError('Required columns missing: '+', '.join(ALIASES[k][0] for k in required))


@dataclass(frozen=True)
class Proof:
    row: int
    id: str
    customer: str
    item: str
    size: str
    classification: str
    date: str
    path: str
    sha: str
    status: str
    description: str
    notes: str
    units: str
    duplicate: str
    width: str
    height: str


@dataclass
class Library:
    records: list[Proof]
    inventory: dict
    warnings: list[str]
    source: Path


def load_library(file):
    file=Path(file)
    with zipfile.ZipFile(file) as z:
        raw=read_sheet(z,'Proof Registry')
        head,mapping=get_mapping(raw,('id','customer','item','size','path','status'))
        records=[]; warnings=[]
        for n,r in raw:
            if n<=head: continue
            vals={k:text(r.get(c,'')) for k,c in mapping.items()}
            if not vals['id']:
                if any(vals[k] for k in ('customer','item','size','path')): warnings.append(f'Master row {n}: missing Proof ID; not indexed.')
                continue
            if not ID_RE.fullmatch(vals['id']): warnings.append(f'Master row {n}: unusual Proof ID; retained.')
            vals['id']=vals['id'].upper()
            if not all(vals[k] for k in ('customer','item','size','path')): warnings.append(f'Master row {n}: customer, item, size or path is missing.')
            records.append(Proof(row=n,**vals))
        if not records: raise ValueError('No proof rows found in Proof Registry.')
        counts=collections.Counter(p.id for p in records)
        for pid,num in counts.items():
            if num>1: warnings.append(f'{pid}: {num} master rows share this ID; retained separately, automatic opening disabled.')
        inventory=collections.defaultdict(list)
        try:
            raw_inv=read_sheet(z,'PDF Inventory')
            ih,im=get_mapping(raw_inv,('id','path','sha'))
            for n,r in raw_inv:
                if n>ih:
                    pid=text(r.get(im['id'])).upper(); path=text(r.get(im['path'])); sha=text(r.get(im['sha']))
                    if pid and path: inventory[pid].append((path,sha))
        except (ValueError,KeyError) as exc:
            warnings.append(f'Historical path fallback unavailable: {exc}')
    return Library(records,dict(inventory),warnings,file)


@lru_cache(maxsize=8192)
def searchable(p):
    return normal(' '.join((p.customer,p.item,p.size,p.id,p.description,p.classification,p.notes.split("Customer approval record: ",1)[0],p.units)))

def matches(p, query='', customer='', size='', classification='', status=''):
    if customer and normal(customer) not in normal(p.customer): return False
    if classification and normal(classification)!=normal(p.classification): return False
    if status and normal(status)!=normal(p.status): return False
    if size:
        ask,au=size_key(size); have,hu=size_key(p.size)
        if not hu: hu=normal(p.units)
        if ask!=have and normal(size) not in normal(p.size): return False
        if au and hu and au!=hu: return False
    hay=searchable(p)
    # A whole numeric UPC/item search tolerates spaces and leading-zero omission,
    # but only for all-digit identifiers; the original is always displayed.
    q=normal(query)
    if not q: return True
    compact=re.sub(r'[\s-]','',q)
    if compact.isdigit() and p.item.isdigit() and (compact.lstrip('0') or '0')==(p.item.lstrip('0') or '0'): return True
    # V3.3: a label size typed in the main box ("4x2", "4 x 2 in") finds proofs of that size.
    if 'x' in q or '×' in q:
        ask,au=size_key(query)
        if ask:
            have,hu=size_key(p.size)
            if not hu: hu=normal(p.units)
            if ask==have and not (au and hu and au!=hu): return True
    return all(token in hay for token in q.split())


def sha256(path):
    h=hashlib.sha256()
    with open(path,'rb') as f:
        for block in iter(lambda:f.read(1024*1024),b''): h.update(block)
    return h.hexdigest()


def map_path(stored, root):
    """Map the original Z:\\Proofs or UNC share Proofs prefix to configured root.
    Reject non-PDFs, traversal, paths outside that root, and unknown prefixes.
    """
    w=PureWindowsPath(stored)
    parts=w.parts
    if not w.is_absolute() or not parts or '..' in parts or w.suffix.lower()!='.pdf':
        raise ValueError('Not a safe absolute PDF path in the proof library.')
    if len(parts)<3 or parts[1].casefold()!='proofs':
        raise ValueError('Stored path is not under the expected Proofs root.')
    # All paths are mapped relative to the user's selected library, not arbitrary drives.
    relative=parts[2:]
    if not relative or any(':' in a or a in ('.','..') for a in relative): raise ValueError('Invalid relative PDF path.')
    base=Path(root).resolve(); candidate=base.joinpath(*relative).resolve()
    try: candidate.relative_to(base)
    except ValueError: raise ValueError('PDF path escapes the library root.')
    return candidate


def resolve_pdf(p, library, root, *, reader=None):
    if sum(r.id==p.id for r in library.records)!=1:
        raise ValueError('Duplicate master Proof ID. Ask the registry owner to reconcile the rows before opening.')
    if not ID_RE.fullmatch(p.id): raise ValueError('Invalid Proof ID; ask the registry owner to correct it.')
    if not p.path: raise FileNotFoundError('This record has no PDF path.')
    candidates=[(p.path,False)]
    for old,sha in library.inventory.get(p.id,[]):
        if normal(old)!=normal(p.path) and SHA_RE.fullmatch(p.sha) and p.sha.casefold()==sha.casefold():
            if all(normal(old)!=normal(a) for a,_ in candidates): candidates.append((old,True))
    errors=[]
    for stored,fallback in candidates:
        try:
            candidate=map_path(stored,root)
            if p.id not in candidate.name.upper() and not SHA_RE.fullmatch(p.sha): raise ValueError('PDF name lacks the Proof ID and no stored hash is available.')
            if not candidate.is_file(): raise FileNotFoundError('File not found.')
            if reader is not None:return reader(candidate,p),fallback
            with open(candidate,'rb') as f:
                if f.read(5)!=b'%PDF-': raise ValueError('File does not have a PDF signature.')
            if SHA_RE.fullmatch(p.sha) and sha256(candidate).casefold()!=p.sha.casefold():
                raise ValueError('PDF content hash no longer matches the registry.')
            return candidate,fallback
        except (OSError,ValueError) as exc: errors.append(f'{stored}: {exc}')
    raise FileNotFoundError('No verified PDF found.\n'+'\n'.join(errors))


def run_cli(args):
    lib=load_library(args.workbook)
    rec=lib.records
    print('Registry:',lib.source)
    print('Master records:',len(rec),'| Unique IDs:',len({p.id for p in rec}))
    print('Review status:',dict(collections.Counter(p.status for p in rec)))
    print('Classification:',dict(collections.Counter(p.classification for p in rec)))
    print('Missing customer, item, size or path:',sum(not all((p.customer,p.item,p.size,p.path)) for p in rec))
    print('Historical IDs:',len(lib.inventory))
    print('Master / historical path differences:',sum(bool(lib.inventory.get(p.id)) and all(normal(a)!=normal(p.path) for a,_ in lib.inventory[p.id]) for p in rec))
    for w in lib.warnings: print('WARNING:',w)
    if args.verify_pdfs:
        good=bad=0
        for i,p in enumerate(rec,1):
            try: resolve_pdf(p,lib,args.root); good+=1
            except (OSError,ValueError) as exc: bad+=1; print(f'[{i}/{len(rec)}] {p.id}: {exc}',flush=True)
            if i%25==0 or i==len(rec): print(f'Checked {i}/{len(rec)} | verified {good}, issues {bad}',flush=True)
        return int(bad>0 or bool(lib.warnings))
    return int(bool(lib.warnings))


def registry_stamp(path):
    st=Path(path).stat()
    return (st.st_mtime_ns,st.st_size,st.st_ino,st.st_ctime_ns)


def launch_gui(workbook, root, *, interval=60, allow_publish=True, automatic=True, refresh_seconds=10, source_locked=False, host_url=None):
    import tkinter as tk
    from tkinter import ttk, filedialog, messagebox
    from branding import set_app_id, set_window_icon, header_mark
    set_app_id(); win=tk.Tk(); set_window_icon(win); win.title(__import__('version').title('Proof Search')); win.geometry('1280x760'); win.minsize(1000,680)
    bg='#F4F6FA'; ink='#172B3A'; muted='#526779'; accent='#126B79'; white='#FFFFFF'
    win.configure(bg=bg)
    style=ttk.Style(win); style.theme_use('clam')
    style.configure('.',font=('Segoe UI',10),foreground=ink)
    style.configure('TFrame',background=bg)
    style.configure('TLabel',background=bg,foreground=ink)
    style.configure('Muted.TLabel',foreground=muted,background=bg)
    style.configure('Card.TFrame',background=white)
    style.configure('Card.TLabel',background=white,foreground=ink)
    style.configure('CardMuted.TLabel',background=white,foreground=muted,font=('Segoe UI',9))
    style.configure('Treeview',font=('Segoe UI',11),rowheight=38,background=white,fieldbackground=white,foreground=ink,borderwidth=0,relief='flat')
    style.configure('Treeview.Heading',font=('Segoe UI',10,'bold'),background='#E7EDF3',foreground=ink,relief='flat',padding=(7,9))
    style.map('Treeview',background=[('selected','#D8EEF0')],foreground=[('selected','#10434B')])
    style.configure('Primary.TButton',background=accent,foreground=white,padding=(12,7),font=('Segoe UI',11,'bold'),borderwidth=0,relief='flat')
    style.map('Primary.TButton',background=[('active','#0C5662'),('disabled','#DCE4EA')],foreground=[('disabled','#687C8B')])
    style.configure('TButton',padding=(9,5),background=white,bordercolor='#CBD6E0',lightcolor=white,darkcolor=white,relief='flat')
    style.map('TButton',background=[('active','#E7EDF3')])
    style.configure('TEntry',padding=7,fieldbackground=white,bordercolor='#CBD6E0')
    style.configure('Search.TEntry',padding=(12,8),font=('Segoe UI',13),fieldbackground=white,bordercolor='#A9BBC8')
    style.configure('TCombobox',padding=4,fieldbackground=white); style.map('TCombobox',fieldbackground=[('readonly',white)])
    style.configure('TNotebook',background=bg,borderwidth=0,tabmargins=(0,0,0,0))
    style.configure('TNotebook.Tab',padding=(22,11),font=('Segoe UI',11,'bold'),background='#E7EDF3',foreground=muted,borderwidth=0)
    style.map('TNotebook.Tab',background=[('selected',white)],foreground=[('selected',accent)])
    style.configure('TCheckbutton',background=bg)
    style.configure('Horizontal.TProgressbar',background=accent,troughcolor='#E0E7ED',borderwidth=0,thickness=5)
    head=tk.Frame(win,bg='#102C3D',padx=22,pady=10); head.pack(fill='x')
    header_mark(head,'#102C3D')
    brand=tk.Frame(head,bg='#102C3D'); brand.pack(side='left')
    tk.Label(brand,text='Proof Library',font=('Segoe UI',21,'bold'),fg=white,bg='#102C3D').pack(anchor='w')
    tk.Label(brand,text='QUALITY ASSURANCE  /  '+('ADMINISTRATOR' if allow_publish else 'READ-ONLY'),font=('Segoe UI',9,'bold'),fg='#C3D7E2',bg='#102C3D').pack(anchor='w')
    monitor_summary=tk.StringVar(value='Monitor starting…')
    indicator=tk.Label(head,textvariable=monitor_summary,fg='#C3E6E3',bg='#102C3D',font=('Segoe UI',10),justify='right'); indicator.pack(side='right',padx=(12,0))
    shared=ttk.Frame(win,padding=(20,0)); shared.pack(fill='x')
    if host_url:
        hosting=ttk.Frame(shared,padding=(8,5));hosting.pack(fill='x')
        ttk.Label(hosting,text='Browser host running locally: '+host_url,style='Muted.TLabel').pack(side='left')
        def copy_host():
            win.clipboard_clear();win.clipboard_append(host_url)
        ttk.Button(hosting,text='Copy QA address',command=copy_host).pack(side='right')
    toolbar=tk.Frame(head,bg='#102C3D'); toolbar.pack(side='right',padx=10)
    book_var=tk.StringVar(value=str(workbook)); root_var=tk.StringVar(value=str(root)); state=tk.StringVar(value='Loading proof registry…')
    source=ttk.Frame(shared,padding=(8,8)); settings_visible=False
    def toggle_settings():
        nonlocal settings_visible
        settings_visible=not settings_visible
        if settings_visible: source.pack(fill='x',pady=(8,0))
        else: source.pack_forget()
        settings_btn.configure(text='Close settings' if settings_visible else 'Settings')
    settings_btn=ttk.Button(toolbar,text='Settings',command=toggle_settings); settings_btn.pack(side='right')
    reload_btn=ttk.Button(toolbar,text='Reload Registry',command=lambda:reload()); reload_btn.pack(side='right',padx=6)
    ttk.Label(source,text='Master workbook').grid(row=0,column=0,sticky='w',padx=(0,10),pady=3)
    ttk.Entry(source,textvariable=book_var,state="readonly" if source_locked else "normal").grid(row=0,column=1,sticky='ew',padx=(0,6))
    def browse():
        f=filedialog.askopenfilename(title='Choose the completed registry',filetypes=[('Excel workbook','*.xlsx')]);
        if f: book_var.set(f); reload()
    ttk.Button(source,text='Browse…',command=browse,state='disabled' if source_locked else 'normal').grid(row=0,column=2,padx=3)

    ttk.Label(source,text='Proof folder').grid(row=1,column=0,sticky='w',padx=(0,10),pady=3)
    ttk.Entry(source,textvariable=root_var,state="readonly" if source_locked else "normal").grid(row=1,column=1,sticky='ew',padx=(0,6))
    def choose_root():
        d=filedialog.askdirectory(title='Choose the Proofs network folder')
        if d: root_var.set(d)
    ttk.Button(source,text='Browse…',command=choose_root,state='disabled' if source_locked else 'normal').grid(row=1,column=2,padx=3)
    def demo(): book_var.set(str(DEMO_BOOK)); reload()
    ttk.Button(source,text='Load bundled copy',command=demo,state='disabled' if source_locked else 'normal').grid(row=1,column=3,padx=(3,0))
    source.columnconfigure(1,weight=1)
    if source_locked: ttk.Label(source,text="Shared host source is fixed during this session. Change it in the launcher, then restart.").grid(row=2,column=0,columnspan=4,sticky="w")
    tabs=ttk.Notebook(win); tabs.pack(fill='both',expand=True,padx=18,pady=(10,10))
    body=ttk.Frame(tabs,padding=(14,10)); monitor_page=ttk.Frame(tabs)
    tabs.add(body,text='Proof Search'); tabs.add(monitor_page,text='New Proofs')
    intro=ttk.Frame(body); intro.pack(fill='x')
    ttk.Label(intro,text='Find a proof',font=('Segoe UI',17,'bold')).pack(side='left',pady=(0,8))
    ttk.Label(intro,text='Scan a UPC or search customer / item / size',style='Muted.TLabel').pack(side='left',padx=12,pady=(0,8))
    filters=ttk.Frame(body); filters.pack(fill='x',pady=(0,8))
    q=tk.StringVar(); customer=tk.StringVar(); size=tk.StringVar(); classification=tk.StringVar(); status=tk.StringVar(); age=tk.StringVar(value=AGE_LABELS[""]); age_day=date.today()
    search_entry=ttk.Entry(filters,textvariable=q,style='Search.TEntry',font=('Segoe UI',13)); search_entry.grid(row=0,column=0,columnspan=4,sticky='ew',padx=(0,8))
    def clear():
        for v in (q,customer,size,classification,status): v.set('')
        age.set(AGE_LABELS[""]);review_var.set(QA_FILTERS['all']); search_entry.focus_set()
    ttk.Button(filters,text='Clear',command=clear).grid(row=0,column=4,sticky='ew',padx=(0,6))
    filters_visible=True
    def toggle_filters():
        nonlocal filters_visible
        filters_visible=not filters_visible
        for widget in filters.grid_slaves():
            if int(widget.grid_info().get('row',0))>0:widget.grid_remove()
        if filters_visible:
            for widget in filter_controls:widget.grid()
        filter_button.configure(text='Hide filters' if filters_visible else 'Filters')
    filter_button=ttk.Button(filters,text='Hide filters',command=toggle_filters);filter_button.grid(row=0,column=5,sticky='ew')
    for i,caption in enumerate(('Customer','Label size','Type','Review status')):
        ttk.Label(filters,text=caption,style='Muted.TLabel').grid(row=1,column=i,sticky='w',padx=(0,8),pady=(6,2))
    customer_box=ttk.Combobox(filters,textvariable=customer,width=18); customer_box.grid(row=2,column=0,sticky='ew',padx=(0,8))
    size_box=ttk.Combobox(filters,textvariable=size,width=15); size_box.grid(row=2,column=1,sticky='ew',padx=(0,8))
    class_box=ttk.Combobox(filters,textvariable=classification,state='readonly',width=13); class_box.grid(row=2,column=2,sticky='ew',padx=(0,8))
    status_box=ttk.Combobox(filters,textvariable=status,state='readonly',width=13); status_box.grid(row=2,column=3,sticky='ew',padx=(0,8))
    ttk.Label(filters,text='Blank = all',style='Muted.TLabel').grid(row=2,column=4,sticky='w')
    filter_controls=[widget for widget in filters.grid_slaves() if int(widget.grid_info().get('row',0))>0]
    toggle_filters()
    for i in range(4): filters.columnconfigure(i,weight=2 if i==0 else 1)
    from qa_workflow import FILTERS as QA_FILTERS, signal as qa_signal, included as qa_included
    review_var=tk.StringVar(value=QA_FILTERS['all'])
    agebar=ttk.Frame(body);agebar.pack(fill='x',pady=(0,5))
    age_summary=tk.StringVar(value='Artwork age: loading…')
    ttk.Label(agebar,textvariable=age_summary,style='Muted.TLabel').pack(side='left')
    def export_age():
        if not library:return
        try: current=(book_var.get().strip(),registry_stamp(book_var.get().strip()))
        except OSError:current=None
        if busy or not current or loaded_stamp!=current:
            messagebox.showwarning('Refresh required','Refresh the registry before exporting.',parent=win);return
        name=filedialog.asksaveasfilename(parent=win,defaultextension='.csv',initialfile='Artwork_Age_Review.csv',filetypes=[('CSV report','*.csv')])
        if not name:return
        try:
            if Path(name).suffix.lower()!='.csv':raise ValueError('Choose a CSV file, not the master workbook.')
            Path(name).write_bytes(csv_report(library.records));messagebox.showinfo('Report saved','Import the UPC / Item Number column as text in Excel to preserve leading zeros.',parent=win)
        except (OSError,ValueError) as exc:messagebox.showerror('Export failed',str(exc),parent=win)
    if allow_publish:ttk.Button(agebar,text='Export age review',command=export_age).pack(side='right',padx=(6,0))
    ttk.Combobox(agebar,textvariable=age,values=list(AGE_LABELS.values()),state='readonly',width=29).pack(side='right')
    ttk.Combobox(agebar,textvariable=review_var,values=list(QA_FILTERS.values()),state='readonly',width=32).pack(side='right',padx=(0,8))
    ttk.Label(agebar,text='Review priority',style='Muted.TLabel').pack(side='right',padx=(0,6))
    metric=ttk.Label(body,textvariable=state,style='Muted.TLabel',font=('Segoe UI',10,'bold')); metric.pack(fill='x',pady=(1,5))
    cols=('customer','item','size','classification','id','date','status')
    labels=('Customer','UPC / Item Number','Label Size','Type','Proof ID','Modified','Status')
    widths=(200,230,130,85,190,105,105)
    workspace=ttk.Frame(body); workspace.pack(fill='both',expand=True)
    tableframe=ttk.Frame(workspace,style='Card.TFrame'); tableframe.pack(side='left',fill='both',expand=True,padx=(0,12))
    tree=ttk.Treeview(tableframe,columns=cols,displaycolumns=cols[:4],show='headings',selectmode='browse'); tree.grid(row=0,column=0,sticky='nsew')
    y=ttk.Scrollbar(tableframe,orient='vertical',command=tree.yview); y.grid(row=0,column=1,sticky='ns')
    x=ttk.Scrollbar(tableframe,orient='horizontal',command=tree.xview); x.grid(row=1,column=0,sticky='ew')
    tree.configure(yscrollcommand=y.set,xscrollcommand=x.set); tableframe.columnconfigure(0,weight=1); tableframe.rowconfigure(0,weight=1)
    tree.tag_configure('odd',background='#F5F8FA'); tree.tag_configure('even',background=white); tree.tag_configure('age_due',foreground='#875711'); tree.tag_configure('age_unknown',foreground='#875711')
    panel=ttk.Frame(workspace,style='Card.TFrame',padding=16,width=300); panel.pack(side='right',fill='y',before=tableframe); panel.pack_propagate(False)
    ttk.Label(panel,text='SELECTED PROOF',style='CardMuted.TLabel',font=('Segoe UI',9,'bold')).pack(anchor='w',pady=(0,5))
    library=None; indexed={}; ordered=[]; rendered=None; sort_col='customer'; descending=False; pending=None; busy=False; loaded_stamp=None; checking_stamp=False
    detail=tk.StringVar(value='Select a proof'); file_status=tk.StringVar(value='')
    detail_customer=tk.StringVar(value='Select a proof'); detail_item=tk.StringVar(value='—'); detail_size=tk.StringVar(value='—'); detail_meta=tk.StringVar(value='Choose a row to view its details.')
    ttk.Label(panel,textvariable=detail_customer,style='Card.TLabel',font=('Segoe UI',14,'bold'),wraplength=245,justify='left').pack(anchor='w',fill='x',pady=(0,7))
    for label,var in [('UPC / ITEM NUMBER',detail_item),('LABEL SIZE',detail_size)]:
        ttk.Label(panel,text=label,style='CardMuted.TLabel').pack(anchor='w')
        ttk.Label(panel,textvariable=var,style='Card.TLabel',font=('Segoe UI',13,'bold'),wraplength=245,justify='left').pack(anchor='w',fill='x',pady=(1,6))
    ttk.Label(panel,textvariable=detail_meta,style='CardMuted.TLabel',wraplength=245,justify='left').pack(anchor='w',fill='x',pady=(0,5))
    buttons=ttk.Frame(panel,style='Card.TFrame'); buttons.pack(side='bottom',fill='x',before=panel.winfo_children()[0])
    def selected():
        chosen=tree.selection(); return indexed.get(chosen[0]) if chosen else None
    def select_event(*_):
        p=selected()
        if p:
            detail.set(f'{p.customer}  |  {p.item}  |  {p.size} {p.units}\n{p.id}  •  {p.classification}  •  {p.status}\n{p.path}'+(f'\n{p.description}' if p.description else '')+(f'\nNotes: {p.notes}' if p.notes else ''))
            detail_customer.set(p.customer); detail_item.set(p.item or '—'); detail_size.set((p.size+' '+p.units).strip() or '—')
            from customer_policy import assessment, approval
            policy,due=assessment(p); approved,_=approval(p)
            detail_meta.set(f'{p.classification or "Unclassified"}  /  {p.status or "Unknown"}\n{p.id}\nModified: {p.date or "—"}\n{age_label(p.date)}\n{renewal_warning(p.date)}\n{policy} | Approval: {approved or "Not recorded"} | Review by: {due or "Unknown"}')
        else:
            detail.set('Select a proof to see its details.'); detail_customer.set('Select a proof'); detail_item.set('—'); detail_size.set('—'); detail_meta.set('Choose a row to view its details.')
        update_buttons()
    def update_buttons():
        mode='normal' if selected() and not busy else 'disabled'
        for b in (open_btn,folder_btn,copy_id_btn,copy_upc_btn,copy_path_btn,detail_btn): b.configure(state=mode)
        more_btn.configure(state=mode)
        reload_btn.configure(state='disabled' if busy else 'normal')
    def copy_field(field):
        p=selected()
        if p: win.clipboard_clear(); win.clipboard_append(getattr(p,field)); file_status.set('Copied '+field+' to clipboard.')
    def action(folder=False):
        nonlocal busy
        p=selected(); lib=library; rt=root_var.get().strip()
        if not p or not lib or busy: return
        if normal(p.status)!='reviewed':messagebox.showerror('Proof not reviewed','Use Proof Management to review pending artwork.',parent=win);return
        if os.path.normcase(os.path.abspath(book_var.get()))!=os.path.normcase(os.path.abspath(lib.source)):messagebox.showerror('Registry changed','Reload the selected registry first.',parent=win);return
        if not rt or not Path(rt).is_absolute(): messagebox.showerror('Proof folder','Choose an absolute network or local Proofs folder.'); return
        busy=True; update_buttons(); file_status.set('Checking PDF path and content hash…')
        def worker():
            try:
                if loaded_stamp is None or registry_stamp(lib.source)!=loaded_stamp[1]:raise ValueError("Registry changed or is unavailable. Reload Registry before opening a proof.")
                path, fallback=resolve_pdf(p,lib,rt)
                def done():
                    nonlocal busy
                    busy=False; update_buttons()
                    try:
                        if os.name=='nt': os.startfile(str(path.parent if folder else path))
                        else: subprocess.Popen(['xdg-open',str(path.parent if folder else path)])
                        file_status.set(('Opened historical matching path: ' if fallback else 'Opened: ')+str(path))
                    except OSError as e: messagebox.showerror('Unable to open',str(e)); file_status.set('Open failed.')
                win.after(0,done)
            except Exception as exc:
                msg=str(exc)
                def fail():
                    nonlocal busy
                    busy=False; update_buttons(); file_status.set('PDF could not be verified. No files changed.'); messagebox.showerror('PDF not available',msg)
                win.after(0,fail)
        threading.Thread(target=worker,daemon=True).start()
    open_btn=ttk.Button(buttons,text='Open PDF',style='Primary.TButton',command=action); open_btn.pack(fill='x',pady=(0,5))
    copy_upc_btn=ttk.Button(buttons,text='Copy UPC / Item',command=lambda:copy_field('item')); copy_upc_btn.pack(fill='x',pady=2)
    detail_btn=ttk.Button(buttons,text='More proof details',command=lambda:messagebox.showinfo('Proof details',detail.get(),parent=win)); # Available through More actions below.
    # Secondary actions are available through the selected-proof menu, not permanent buttons.
    more=tk.Menu(win,tearoff=False)
    folder_btn=ttk.Button(buttons,text='Open Folder',command=lambda:action(True))
    copy_id_btn=ttk.Button(buttons,text='Copy Proof ID',command=lambda:copy_field('id'))
    copy_path_btn=ttk.Button(buttons,text='Copy PDF Path',command=lambda:copy_field('path'))
    for label,command in [('More proof details',lambda:messagebox.showinfo('Proof details',detail.get(),parent=win)),('Open Folder',lambda:action(True)),('Copy Proof ID',lambda:copy_field('id')),('Copy PDF Path',lambda:copy_field('path'))]: more.add_command(label=label,command=command)
    def menu_open(event=None):
        if selected() and not busy: more.tk_popup(more_btn.winfo_rootx(),more_btn.winfo_rooty()+more_btn.winfo_height())
    more_btn=ttk.Button(buttons,text='More actions',command=menu_open); more_btn.pack(fill='x',pady=2)
    def show_warnings():
        if library: messagebox.showinfo('Registry checks','\n'.join(library.warnings) if library.warnings else 'No missing IDs or duplicate master IDs were detected. PDF paths are verified when opened.',parent=win)
    ttk.Button(source,text='Registry checks',command=show_warnings).grid(row=0,column=3,padx=3)
    # Double-click shortcut is shown in the footer.
    # Long network paths remain available in More proof details; the footer stays one line.
    footer=ttk.Frame(body); footer.pack(side='bottom',fill='x',pady=(6,0),before=workspace)
    footer_display=tk.StringVar(value='Ready')
    def shorten_status(*_):
        message=file_status.get()
        if message.startswith('Loaded:'): message='Registry current • Automatically checks for saved changes.'
        elif message.startswith('Opened historical'): message='Opened verified historical PDF path.'
        elif message.startswith('Opened:'): message='Opened verified PDF in the default viewer.'
        footer_display.set(message)
    file_status.trace_add('write',shorten_status)
    ttk.Label(footer,textvariable=footer_display,style='Muted.TLabel').pack(side='left',fill='x',expand=True)
    ttk.Label(footer,text='Double-click to open  •  Ctrl+F search',style='Muted.TLabel').pack(side='right')
    win.bind('<Control-f>',lambda e:(tabs.select(body),search_entry.focus_set(),search_entry.selection_range(0,'end'),'break')[-1])
    def populate():
        nonlocal ordered,rendered,pending
        pending=None
        if not library: return
        selected_before=selected()
        keep_id=selected_before.id if selected_before else None
        age_key=next((k for k,v in AGE_LABELS.items() if v==age.get()),'')
        ac=age_counts(library.records);age_summary.set(f'Artwork age: {ac["due"]:,} due · {ac["unknown"]:,} date checks (modified date)')
        review_key=next((k for k,v in QA_FILTERS.items() if v==review_var.get()),'all')
        ordered=[p for p in library.records if (allow_publish or normal(p.status)=='reviewed') and matches(p,q.get(),customer.get(),size.get(),classification.get(),status.get()) and (not age_key or (normal(p.status)=='reviewed' and age_status(p.date)==age_key)) and qa_included(qa_signal(p),review_key)]
        ordered.sort(key=lambda p:(normal(getattr(p,sort_col)),p.row),reverse=descending)
        signature=(date.today(),tuple(ordered))
        if signature!=rendered or len(tree.get_children())!=len(ordered):
            tree.delete(*tree.get_children()); indexed.clear()
            for i,p in enumerate(ordered):
                iid=str(p.row); indexed[iid]=p; tree.insert('', 'end',iid=iid,values=tuple(getattr(p,c) for c in cols),tags=('odd' if i%2 else 'even','age_'+age_status(p.date)))
            rendered=signature
            keep=[iid for iid,p in indexed.items() if p.id==keep_id]
            if len(keep)==1:tree.selection_set(keep[0]);tree.see(keep[0])
        state.set(f'{len(ordered):,} of {len(library.records):,} proofs   •   {len({p.customer for p in library.records}):,} customers'+(f'   •   {len(library.warnings)} registry warnings' if library.warnings else '')+('   •   SAMPLE COPY' if os.path.normcase(os.path.abspath(library.source))==os.path.normcase(os.path.abspath(DEMO_BOOK)) else ''))
        select_event()
    def schedule(*_):
        nonlocal pending
        if pending: win.after_cancel(pending)
        pending=win.after(150,populate)
    for v in (q,customer,size,classification,status,age,review_var): v.trace_add('write',schedule)
    def sort(c):
        nonlocal sort_col,descending
        descending=not descending if c==sort_col else False; sort_col=c; populate()
    for c,label,w in zip(cols,labels,widths): tree.heading(c,text=label,command=lambda c=c:sort(c)); tree.column(c,width=w,minwidth=70,stretch=True)
    def enter_search(event):
        if pending:win.after_cancel(pending)
        populate()
        if len(ordered)==1:tree.selection_set(str(ordered[0].row));tree.see(str(ordered[0].row));action()
        elif ordered:tree.focus_set();tree.selection_set(str(ordered[0].row))
        return 'break'
    search_entry.bind('<Return>',enter_search)
    tree.bind('<<TreeviewSelect>>',select_event); tree.bind('<Double-1>',lambda e:action() if tree.identify_row(e.y) else None); tree.bind('<Return>',lambda _:action())
    def reload(quiet=False):
        nonlocal busy,library,loaded_stamp
        if busy: return
        f=book_var.get().strip()
        if not f:
            if not quiet: messagebox.showerror('Registry','Enter a workbook path.')
            return
        # Keep the last good snapshot while reading. Never turn a transient
        # SMB failure into a blank search screen or a repeated modal dialog.
        busy=True; update_buttons()
        if not quiet: file_status.set('Reading workbook only; not scanning PDFs.')
        def worker():
            try:
                before=registry_stamp(f); new=load_library(f); after=registry_stamp(f)
                if before!=after: raise IOError('Workbook changed during read; retry after saving.')
                def done():
                    nonlocal library,busy,loaded_stamp
                    busy=False
                    if f!=book_var.get().strip():
                        reload();return
                    library=new; loaded_stamp=(f,after)
                    customer_box.configure(values=['']+sorted({p.customer for p in new.records if p.customer},key=str.casefold))
                    size_box.configure(values=['']+sorted({p.size for p in new.records if p.size},key=str.casefold))
                    class_box.configure(values=['']+sorted({p.classification for p in new.records if p.classification}))
                    status_box.configure(values=['']+sorted({p.status for p in new.records if p.status}))
                    file_status.set(f'Loaded: {new.source}'); populate(); update_buttons()
                    if not quiet: search_entry.focus_set()
                win.after(0,done)
            except Exception as exc:
                msg=str(exc)
                def fail():
                    nonlocal busy,library,loaded_stamp
                    busy=False
                    if f!=book_var.get().strip(): return
                    if library and str(library.source)!=f:
                        library=None;loaded_stamp=None;indexed.clear();tree.delete(*tree.get_children())
                    update_buttons()
                    if library: file_status.set('Registry refresh failed — showing last loaded copy; will retry.')
                    else: state.set('Registry unavailable'); file_status.set('Check workbook path, drive and permissions.')
                    if not quiet: messagebox.showerror('Unable to load registry',msg)
                win.after(0,fail)
        threading.Thread(target=worker,daemon=True).start()
    def published():
        if busy:win.after(250,published)
        else:reload(quiet=True)
    def refresh_tick():
        nonlocal checking_stamp,age_day
        if age_day!=date.today():age_day=date.today();populate()
        win.after(max(250,int(refresh_seconds*1000)),refresh_tick)
        if busy or checking_stamp:return
        f=book_var.get().strip()
        if not f:return
        checking_stamp=True
        def check():
            try: stamp=registry_stamp(f)
            except OSError:stamp=None
            def done():
                nonlocal checking_stamp
                checking_stamp=False
                if busy or f!=book_var.get().strip():return
                if stamp is None:
                    file_status.set('Registry connection unavailable — retaining last loaded copy.')
                elif loaded_stamp!=(f,stamp):reload(quiet=True)
            win.after(0,done)
        threading.Thread(target=check,daemon=True).start()
    def monitor_status(status_text,count,error):
        tabs.tab(monitor_page,text=f'New Proofs ({count})' if count else 'New Proofs')
        label=('Monitor issue — New Proofs' if error.startswith('Check stopped:') else ('Monitoring paused' if status_text.startswith('Monitor paused') else ('Checking for new proofs…' if 'Checking' in status_text else 'Monitoring active')))
        if count: label+=f'  •  {count} pending'
        monitor_summary.set(label)
    from new_proof_scanner import gui as monitor_gui
    monitor=monitor_gui(interval=interval,parent=monitor_page,book_var=book_var,root_var=root_var,on_review=lambda:tabs.select(monitor_page),on_publish=published,on_status=monitor_status,allow_publish=allow_publish,automatic=automatic)
    update_buttons(); win.after(100,reload); win.after(max(250,int(refresh_seconds*1000)),refresh_tick); win.mainloop()


def main():
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument('--workbook'); ap.add_argument('--root')
    ap.add_argument('--qa-only',action='store_true',help='Read-only lookup and monitoring; publishing disabled'); ap.add_argument('--no-monitor',action='store_true',help='Start with monitoring paused'); ap.add_argument('--check',action='store_true'); ap.add_argument('--verify-pdfs',action='store_true')
    a=ap.parse_args()
    try:
        from bundled_runtime import bootstrap
        print("Bundled packages:", bootstrap(), flush=True)
        from registry_source import source
        root,book=source()
        shared_source=not (a.workbook or a.root)
        a.workbook=a.workbook or str(book); a.root=a.root or str(root)
        if a.check or a.verify_pdfs: return run_cli(a)
        launch_gui(a.workbook,a.root,allow_publish=not a.qa_only,automatic=not a.no_monitor,source_locked=shared_source); return 0
    except Exception as exc:
        print('ERROR:',exc,file=sys.stderr); return 1

if __name__=='__main__': raise SystemExit(main())

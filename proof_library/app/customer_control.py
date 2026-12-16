"""Persistent follow-up tracker; independent of historical inventory and master rows.
Atomic sidecar updates with optimistic revision check and exclusive network lock.
"""
import csv,io,json,os,tempfile,uuid,hashlib,shutil
from pathlib import Path
from datetime import date,datetime,timedelta
from collections import Counter,defaultdict
from urllib.parse import urlencode
from proof_lookup import normal,size_key,load_library,DEMO_BOOK,resolve_pdf,SHA_RE,dimensions_match
from customer_policy import assessment,approval,record_existing_approval
from proof_age import parse_date

STATES=('To do','Proof requested','Proof prepared','Sent to customer','Awaiting approval','Approval received — publish pending','Follow-up needed','Resolved')

def store_path(book):return Path(book).with_name(Path(book).stem+'_Customer_Control.json')

def read_state(book):
    p=store_path(book)
    if not p.exists():return {'version':1,'revision':0,'items':{},'followups':{},'history':[]}
    data=json.loads(p.read_text(encoding='utf-8'))
    if data.get('version')!=1 or not isinstance(data.get('revision'),int) or any(not isinstance(data.get(k),dict) for k in ('items','followups')) or not isinstance(data.get('history'),list):raise ValueError('Customer control data invalid; restore from backup. No changes made.')
    return data

def text(value,maxlen=350,required=False):
    s=str(value or '').strip()
    if (required and not s) or len(s)>maxlen or any(ord(c)<32 for c in s):raise ValueError('Complete required fields; use single-line text within the length limit.')
    return s

def item_key(customer,item,size):
    return 'ITEM-'+hashlib.sha256(json.dumps([normal(customer),normal(item),size_key(size)],ensure_ascii=False).encode()).hexdigest()[:32]

def item_record(customer,item,size):
    c,i,s=text(customer,required=True),text(item,required=True),text(size,required=True)
    return item_key(c,i,s),dict(customer=c,item=i,size=s)

def mutate(book,revision,action):
    book=Path(book);p=store_path(book)
    if book.resolve()==DEMO_BOOK.resolve() or not book.is_file():raise ValueError('Select the live registry, not the bundled sample.')
    lock=p.with_name(p.name+'.lock');fd=os.open(lock,os.O_CREAT|os.O_EXCL|os.O_WRONLY);os.close(fd);stage=None
    try:
        state=read_state(book)
        if state['revision']!=int(revision):raise ValueError('Another user updated customer control. Refresh before saving.')
        action(state);state['revision']+=1
        fd,name=tempfile.mkstemp(dir=p.parent,prefix='.control_',suffix='.tmp');stage=Path(name)
        with os.fdopen(fd,'w',encoding='utf-8') as f:json.dump(state,f,ensure_ascii=False,indent=2);f.flush();os.fsync(f.fileno())
        if json.loads(stage.read_text(encoding='utf-8'))!=state:raise ValueError('Staged data verification failed.')
        if p.exists():
            prior=p.read_bytes();backup=p.with_name(p.stem+'_Backup_'+uuid.uuid4().hex[:10]+'.json');shutil.copy2(p,backup)
            if backup.read_bytes()!=prior or p.read_bytes()!=prior:raise ValueError('Customer control backup or concurrent write check failed.')
        os.replace(stage,p);stage=None
        if read_state(book)!=state:raise ValueError('Customer control save could not be verified.')
        return state
    finally:
        if stage:stage.unlink(missing_ok=True)
        lock.unlink(missing_ok=True)

def add_items(book,revision,items):
    def update(s):
        n=0
        for key,value in items:
            if key not in s['items']:s['items'][key]=value;n+=1
        s['history'].append({'at':datetime.now().isoformat(timespec='seconds'),'event':'Added active items','count':n})
    return mutate(book,revision,update)

def remove_item(book,revision,key):
    def update(s):
        if key not in s['items']:raise ValueError('Select an active list item, not a master proof.')
        old=s['items'].pop(key);s['history'].append({'at':datetime.now().isoformat(timespec='seconds'),'event':'Removed active item from tracking','key':key,**old})
    return mutate(book,revision,update)

def history_csv(state):
    f=io.StringIO(newline='');w=csv.writer(f);headers=['at','event','key','customer','item','size','status','owner','next_date','note','updated','count'];w.writerow(headers)
    for e in state['history']:
        w.writerow(["'"+str(e.get(k,'')) if str(e.get(k,'')).lstrip().startswith(('=','+','-','@')) else str(e.get(k,'')) for k in headers])
    return f.getvalue().encode('utf-8-sig')

def import_items(path):
    with open(path,encoding='utf-8-sig',newline='') as f:
        rd=csv.DictReader(f);h={normal(k):k for k in rd.fieldnames or []};c=h.get('customer') or h.get('customer name');i=h.get('upc / item number') or h.get('item number') or h.get('upc');s=h.get('label size')
        if not all((c,i,s)):raise ValueError('CSV needs Customer, UPC / Item Number and Label Size. Preserve item numbers as text.')
        found={}
        for n,row in enumerate(rd,2):
            if n>10001:raise ValueError('Maximum 10,000 input records per import.')
            try:key,item=item_record(row.get(c),row.get(i),row.get(s))
            except ValueError as e:raise ValueError(f'CSV row {n}: {e}') from e
            found[key]=item
    if not found:raise ValueError('No active items found.')
    return list(found.items())

def rows(lib,state,today=None):
    today=today or date.today();out=[];byitem=defaultdict(list);ids=Counter(p.id for p in lib.records);customers={normal(p.customer) for p in lib.records}
    for p in lib.records:
        byitem[(normal(p.customer),normal(p.item))].append(p)
    for p in lib.records:
        label,due=assessment(p,today);key='PROOF-'+p.id;approved,reference=approval(p)
        if ids[p.id]!=1:label='Multiple matching Proof IDs'
        # Include all master records for visibility, even legacy approvals with no recorded date.
        out.append(dict(key=key,customer=p.customer,item=p.item,size=p.size,pid=p.id,sha=p.sha,policy=label,due=str(due or ''),source='Registry',approval=str(approved or ''),reference=reference,followup=state['followups'].get(key,{})))
    for key,item in state['items'].items():
        matches=[p for p in byitem.get((normal(item['customer']),normal(item['item'])),[]) if dimensions_match(item['size'],p)];p=None
        if not matches:
            label='Label size mismatch — verify item' if byitem.get((normal(item['customer']),normal(item['item']))) else ('New customer — proof needed' if normal(item['customer']) not in customers else 'Item proof needed');due=None
        elif len(matches)>1 or ids[matches[0].id]!=1:label='Multiple matching proofs';due=None
        else:p=matches[0];label,due=assessment(p,today)
        approved,reference=approval(p) if p else (None,'')
        out.append(dict(key=key,**item,pid=p.id if p else '',sha=p.sha if p else '',policy=label,due=str(due or ''),source='Active item list',approval=str(approved or ''),reference=reference,followup=state['followups'].get(key,{})))
    for r in out:
        d=parse_date(r['due']);r['days_remaining']=(d-today).days if d else None
    return sorted(out,key=lambda r:(r['policy'].startswith('Current'),r['customer'].casefold(),r['item'],r['source'],r['key']))

def save_followup(book,revision,key,status,owner,next_date,note):
    if status not in STATES:raise ValueError('Select a valid follow-up status.')
    owner=text(owner,100);note=text(note,500);d=text(next_date,10)
    if d and (not parse_date(d) or parse_date(d).isoformat()!=d):raise ValueError('Next follow-up date must be YYYY-MM-DD.')
    def update(s):
        matches=[r for r in rows(load_library(book),s) if r['key']==key]
        if len(matches)!=1:raise ValueError('Select a unique active item or proof. Refresh.')
        row=matches[0]
        effective_date=d
        if status=='Resolved':
            due=parse_date(row['due'])
            allowed_current=(row['policy']=='Current — approval documented' or row['policy'].startswith('Due within '))
            if not allowed_current or not row['approval'] or due is None or due<=date.today():
                raise ValueError('This item is not yet confirmed current with recorded customer approval. Publish an approved, within-window proof before closing the follow-up.')
            # Close the outreach reminder, never the proof's upcoming renewal requirement.
            effective_date=''
        value=dict(status=status,owner=owner,next_date=effective_date,note=note,updated=datetime.now().isoformat(timespec='seconds'))
        s['followups'][key]=value;s['history'].append({'key':key,'customer':row['customer'],'item':row['item'],'size':row['size'],**value})
    return mutate(book,revision,update)

def filtered(data,q='',scope='actions',today=None):
    today=today or date.today();q=normal(q);cutoff=today+timedelta(days=90);out=[]
    for r in data:
        policy=r['policy'];follow=r['followup'];current=policy.startswith('Current');due=parse_date(r['due']);next_date=parse_date(follow.get('next_date'))
        include=(scope=='all' or (scope=='followup' and next_date is not None and next_date<=today and follow.get('status')!='Resolved') or (scope=='items' and r['source']=='Active item list') or (scope=='renewal' and policy=='Renewal required') or (scope=='missing' and ('proof needed' in policy or 'mismatch' in policy)) or (scope=='upcoming' and due is not None and today<due<=cutoff) or (scope=='approval' and 'approval' in policy.casefold() and not current) or (scope=='actions' and (not current or (next_date is not None and next_date<=today and follow.get('status')!='Resolved'))))
        if include and (not q or q in normal(' '.join((r['customer'],r['item'],r['size'],r['pid'],policy,follow.get('status',''),follow.get('owner',''))))):out.append(r)
    # Work urgent items first. Keep policy warnings visible even when an outreach task
    # was marked resolved: closing a follow-up never overrides registry compliance.
    def priority(r):
        policy=r['policy'];follow=r['followup'];due=parse_date(r['due'])
        overdue=parse_date(follow.get('next_date'))
        if overdue and overdue<=today and follow.get('status')!='Resolved':bucket=0
        elif policy=='Renewal required':bucket=1
        elif 'proof needed' in policy or 'mismatch' in policy:bucket=2
        elif policy=='Approval date not recorded':bucket=3
        elif due and due<=today+timedelta(days=90):bucket=4
        elif policy.startswith('Current'):bucket=7
        else:bucket=5
        return bucket,due or date.max,r['customer'].casefold(),r['item'],r['key']
    return sorted(out,key=priority)

def export_csv(data):
    f=io.StringIO(newline='');w=csv.writer(f);w.writerow(['Source','Customer','UPC / Item Number','Label Size','Proof ID','Policy status','Actual approval date','Evidence reference','Review by','Days remaining','Follow-up status','Owner','Next follow-up','Notes'])
    def safe(v):return "'"+v if v.lstrip().startswith(('=','+','-','@','\t','\r','\n')) else v
    for r in data:
        t=r['followup'];w.writerow([safe(str(v)) for v in (r['source'],r['customer'],r['item'],r['size'],r['pid'],r['policy'],r['approval'],r['reference'],r['due'],r['days_remaining'] if r['days_remaining'] is not None else '',t.get('status','To do'),t.get('owner',''),t.get('next_date',''),t.get('note',''))])
    return f.getvalue().encode('utf-8-sig')

SCOPES={'actions':'Action needed','renewal':'Renewal required','missing':'Missing / new items','upcoming':'Upcoming renewals','approval':'Approval checks','followup':'Follow-up overdue','items':'Active item list','all':'All records'}

def web_page(lib,state,csrf,query='',scope='actions',selected='',page=1,message=''):
    from web_ui import E,document
    from hosted_management import form
    data=rows(lib,state);shown=filtered(data,query,scope);pages=max(1,(len(shown)+49)//50);page=max(1,min(page,pages));counts=Counter(r['policy'] for r in data if r['source']=='Registry')
    def link(**kw):
        opts=dict(q=query,scope=scope,page=page);opts.update(kw);return '/manage/customer-control?'+E(urlencode(opts))
    def field(name,label,value='',typ='text',required=False):return f'<label for="{name}">{E(label)}</label><input id="{name}" name="{name}" type="{typ}" maxlength="350" value="{E(value)}"'+(' required' if required else '')+'>'
    rev=f'<input type="hidden" name="revision" value="{state["revision"]}">'
    cards=''.join(f'<div class="stat"><span class="muted">{E(label)}</span><strong>{n:,}</strong></div>' for label,n in [('Renewal required',counts['Renewal required']),('Approval not recorded',counts['Approval date not recorded']),('Active items tracked',len(state['items']))])
    opts=''.join(f'<option value="{k}"'+(' selected' if k==scope else '')+f'>{E(v)}</option>' for k,v in SCOPES.items())
    table=[]
    for r in shown[(page-1)*50:page*50]:
        f=r['followup'];table.append(f'<tr><td><strong>{E(r["customer"])}</strong><small>{E(r["source"])}</small></td><td>{E(r["item"])}<small>{E(r["size"])}</small></td><td>{E(r["policy"])}<small>{E(r["due"] or "No date")} {E(str(r["days_remaining"])+" days" if r["days_remaining"] is not None else "")}</small></td><td>{E(f.get("status","To do"))}<small>{E(f.get("next_date", ""))} {E(f.get("owner", ""))}</small></td><td class="action"><a class="btn secondary" href="{link(selected=r["key"])}">Manage</a></td></tr>')
    row=[r for r in data if r['key']==selected];details=''
    if len(row)==1:
        r=row[0];f=r['followup'];hidden=rev+f'<input type="hidden" name="key" value="{E(selected)}">';state_opts=''.join(f'<option'+(' selected' if x==f.get('status','To do') else '')+f'>{E(x)}</option>' for x in STATES)
        pdf_link=f'<p><a class="btn secondary" href="/pdf/{E(r["pid"])}" target="_blank" rel="noopener">Open registered PDF</a></p>' if r['pid'] else ''
        details=f'<section class="card"><h3>{E(r["customer"])} · {E(r["item"])}</h3><p>{E(r["size"])} · {E(r["pid"] or "No proof")}</p><p><strong>{E(r["policy"])}</strong> · Review by {E(r["due"] or "Unknown")}</p><p>Recorded approval: {E(r["approval"] or "Not documented")} · {E(r["reference"])}</p>{pdf_link}'+form('/manage/control/followup',csrf,hidden+f'<label for="state">Follow-up status</label><select name="status" id="state">{state_opts}</select>'+field('owner','Assigned to',f.get('owner',''))+field('next_date','Next follow-up',f.get('next_date',''),'date')+field('note','Contact / action notes',f.get('note',''))+'<p><button>Save follow-up</button></p>')
        if r['pid'] and r['policy']=='Approval date not recorded' and SHA_RE.fullmatch(r['sha']):
            details+=form('/manage/control/approval',csrf,f'<input type="hidden" name="pid" value="{E(r["pid"])}"><input type="hidden" name="sha" value="{E(r["sha"])}"><h3>Document existing approval</h3><p class="help">Only if the exact existing PDF has documented approval and is under two years old. This does not renew old artwork.</p>'+field('approval_date','Actual approval date',typ='date',required=True)+'<label><input type="checkbox" name="confirmed" value="yes" required> I verified the exact artwork and supporting approval evidence.</label><p><button>Record approval</button></p>')
        if r['source']=='Active item list':
            details+=form('/manage/control/remove',csrf,hidden+'<label><input type="checkbox" name="confirmed" value="yes" required> Remove from active tracking only; do not alter the proof registry.</label><p><button class="secondary">Stop tracking item</button></p>')
        details+='</section>'
    add=form('/manage/control/item',csrf,rev+field('customer','Customer',required=True)+field('item','UPC / Item number',required=True)+field('size','Label size',required=True)+'<p><button>Add active item</button></p>')
    pager='<div class="pager">'+f'<span>{len(shown):,} records · Page {page}/{pages}</span>'+''.join(f'<a class="btn secondary" href="{link(page=n)}">{t}</a>' for n,t in ((page-1,'Previous'),(page+1,'Next')) if 1<=n<=pages)+'</div>'
    return document(f'<section class="intro"><div><div class="eyebrow">Customer quality control</div><h2>Customer control center</h2><p class="muted">Track renewals, new customers, missing items and customer approvals.</p></div><a class="btn secondary" href="/manage">Back to new proofs</a></section><div class="stats">{cards}</div><p class="help">Legacy records without approval evidence remain visible for reference; a recent file is not proof of approval. Coverage reflects only the active item list you provide. Registry coverage does not confirm that the physical PDF is intact. Verify the PDF and requirements before encoding.</p>'+ (f'<p class="banner" role="status">{E(message)}</p>' if message else '')+f'<form class="search" action="/manage/customer-control" method="get"><div class="fields">{field("q","Customer / item / Proof ID",query)}<div><label for="scope">Show</label><select name="scope" id="scope">{opts}</select></div><button>Filter</button><a class="btn secondary" href="/manage/customer-control.csv?{E(urlencode(dict(q=query,scope=scope)))}">Export filtered actions</a><a class="btn secondary" href="/manage/customer-history.csv">Follow-up history</a></div></form>'+details+f'<details class="card"><summary>Add a customer / active item</summary>{add}<p class="help">For a bulk active-item CSV, use Customer control on the host desktop. Adding an item does not publish a proof.</p></details><div class="results"><table><thead><tr><th>Customer</th><th>Item / size</th><th>Review requirement</th><th>Follow-up</th><th>Action</th></tr></thead><tbody>'+(''.join(table) or '<tr><td colspan="5">No matching records.</td></tr>')+'</tbody></table></div>'+pager,'Customer control',admin=True)


def desktop(parent,book,root):
    import tkinter as tk
    from tkinter import ttk,messagebox,filedialog,simpledialog
    from branding import set_window_icon
    win=tk.Toplevel(parent) if parent else tk.Tk();set_window_icon(win);win.title('Proof Library | Customer control');win.geometry('1180x760');win.minsize(900,620)
    book=Path(book);root=Path(root);payload={};data=[];mapping={};query=tk.StringVar();scope=tk.StringVar(value='actions');summary=tk.StringVar(value='Loading…');selected=tk.StringVar(value='Choose a record'); status=tk.StringVar(value=STATES[0]);owner=tk.StringVar();next_date=tk.StringVar();note=tk.StringVar()
    outer=ttk.Frame(win,padding=16);outer.pack(fill='both',expand=True)
    ttk.Label(outer,text='Customer control center',font=('Segoe UI',20,'bold')).pack(anchor='w');ttk.Label(outer,text='Renewals • missing proofs • documented customer approvals',font=('Segoe UI',10)).pack(anchor='w');ttk.Label(outer,textvariable=summary,wraplength=1000).pack(anchor='w',pady=8)
    bar=ttk.Frame(outer);bar.pack(fill='x',pady=4);ttk.Entry(bar,textvariable=query,width=35).pack(side='left',fill='x',expand=True);ttk.Combobox(bar,textvariable=scope,values=list(SCOPES),state='readonly',width=14).pack(side='left',padx=5)
    body=ttk.Frame(outer);body.pack(fill='both',expand=True);left=ttk.Frame(body);left.pack(side='left',fill='both',expand=True);right=ttk.Frame(body,padding=(14,0,0,0),width=315);right.pack(side='right',fill='y');right.pack_propagate(False)
    tree=ttk.Treeview(left,columns=('customer','item','size','policy','due','status'),show='headings',selectmode='browse');tree.grid(row=0,column=0,sticky='nsew');ys=ttk.Scrollbar(left,command=tree.yview);ys.grid(row=0,column=1,sticky='ns');xs=ttk.Scrollbar(left,orient='horizontal',command=tree.xview);xs.grid(row=1,column=0,sticky='ew');tree.configure(yscrollcommand=ys.set,xscrollcommand=xs.set);left.rowconfigure(0,weight=1);left.columnconfigure(0,weight=1)
    for c,w in zip(tree['columns'],(135,135,80,160,88,120)):tree.heading(c,text={'policy':'Requirement','due':'Review by','status':'Follow-up'}.get(c,c.title()));tree.column(c,width=w,minwidth=65)
    ttk.Label(right,textvariable=selected,wraplength=290,font=('Segoe UI',11,'bold')).pack(anchor='w',pady=(0,10))
    for label,var in [('Follow-up status',status),('Assigned to',owner),('Next follow-up (YYYY-MM-DD)',next_date),('Contact / action notes',note)]:
        ttk.Label(right,text=label).pack(anchor='w'); c=ttk.Combobox(right,textvariable=var,values=STATES,state='readonly') if var is status else ttk.Entry(right,textvariable=var);c.pack(fill='x',pady=(0,8))
    def error(e):messagebox.showerror('Customer control',str(e),parent=win)
    def current():return mapping.get(tree.selection()[0]) if tree.selection() else None
    last_selected=[None];render_job=[None];render_signature=[None]
    def select(*_):
        r=current()
        if not r:
            last_selected[0]=None;selected.set('Choose a record');status.set(STATES[0]);owner.set('');next_date.set('');note.set('');return
        if last_selected[0]==r['key']:return
        last_selected[0]=r['key']
        f=r['followup'];selected.set(f'{r["customer"]}\n{r["item"]} | {r["size"]}\n{r["pid"] or "No proof"}\n{r["policy"]}\nApproval: {r["approval"] or "Not documented"}');status.set(f.get('status','To do'));owner.set(f.get('owner',''));next_date.set(f.get('next_date',''));note.set(f.get('note',''))
    def populate(*_):
        if render_job[0] is not None:win.after_cancel(render_job[0]);render_job[0]=None
        previous=current();shown=filtered(data,query.get(),scope.get())
        signature=tuple((r['key'],r['policy'],r['due'],r['followup'].get('updated',''),r['customer'],r['item'],r['size']) for r in shown)
        if signature==render_signature[0]:return
        render_signature[0]=signature;tree.delete(*tree.get_children());mapping.clear()
        for i,r in enumerate(shown):
            key=str(i);mapping[key]=r;tree.insert('','end',iid=key,values=(r['customer'],r['item'],r['size'],r['policy'],r['due'],r['followup'].get('status','To do')))
            if previous and previous['key']==r['key']:tree.selection_set(key)
    def schedule(*_):
        if render_job[0] is not None:win.after_cancel(render_job[0])
        render_job[0]=win.after(120,populate)
    def reload():
        nonlocal payload,data
        try:payload=read_state(book);data=rows(load_library(book),payload);counts=Counter(r['policy'] for r in data if r['source']=='Registry');summary.set(f'{counts["Renewal required"]} renewal required • {counts["Approval date not recorded"]} approval dates missing • {len(payload["items"])} active items tracked. Legacy files remain reference only if renewal is required.');render_signature[0]=None;last_selected[0]=None;populate();select()
        except Exception as e:error(e)
    def save():
        r=current()
        if not r:return
        try:save_followup(book,payload['revision'],r['key'],status.get(),owner.get(),next_date.get(),note.get());reload()
        except Exception as e:error(e)
    def add():
        try:
            vals=[]
            for label in ('Customer','UPC / Item number','Label size'):
                v=simpledialog.askstring('Add active item',label,parent=win)
                if v is None:return
                vals.append(v)
            add_items(book,payload['revision'],[item_record(*vals)]);reload()
        except Exception as e:error(e)
    def bulk():
        p=filedialog.askopenfilename(parent=win,filetypes=[('CSV','*.csv')]);
        if not p:return
        try:
            values=import_items(p)
            if messagebox.askyesno('Import active items',f'Add {len(values)} unique customer/item/size combinations to the tracked active list? No proofs will be published.',parent=win):add_items(book,payload['revision'],values);reload()
        except Exception as e:error(e)
    def open_pdf():
        r=current()
        if not r or not r['pid']:return error('Select a registered proof.')
        try:
            lib=load_library(book);found=[p for p in lib.records if p.id==r['pid'] and p.status.casefold()=='reviewed']
            if len(found)!=1:raise ValueError('No unique reviewed proof found.')
            path,_=resolve_pdf(found[0],lib,root)
            if os.name=='nt':os.startfile(str(path))
            else:
                import subprocess
                subprocess.Popen(['xdg-open',str(path)])
        except Exception as e:error(e)
    def evidence():
        r=current()
        if not r or r['policy']!='Approval date not recorded' or not r['pid']:return error('Select a recent active proof whose actual approval is not recorded. Older artwork requires a new proof.')
        if not messagebox.askyesno('Verify approval','Confirm that this exact PDF and customer approval evidence were reviewed. Do not use this to renew artwork.',parent=win):return
        d=simpledialog.askstring('Approval date','Actual customer approval date (YYYY-MM-DD)',parent=win)
        if d is None:return
        try:record_existing_approval(book,root,r['pid'],r['sha'],d,'');reload()
        except Exception as e:error(e)
    def remove():
        r=current()
        if not r or r['source']!='Active item list':return error('Select an active item list record.')
        if messagebox.askyesno('Stop tracking item','Remove this item from the active list? The proof registry and historical follow-ups are retained.',parent=win):
            try:remove_item(book,payload['revision'],r['key']);reload()
            except Exception as e:error(e)
    def export():
        p=filedialog.asksaveasfilename(parent=win,defaultextension='.csv',filetypes=[('CSV','*.csv')],initialfile='Customer_Proof_Actions.csv')
        if p:
            try:
                with open(p,'xb') as f:f.write(export_csv(filtered(data,query.get(),scope.get())))
            except Exception as e:error(e)
    ttk.Button(right,text='Open registered PDF',command=open_pdf).pack(fill='x',pady=4)
    ttk.Button(right,text='Save follow-up',command=save).pack(fill='x',pady=4);ttk.Button(right,text='Document existing approval',command=evidence).pack(fill='x',pady=4);ttk.Button(right,text='Stop tracking item',command=remove).pack(fill='x',pady=4)
    for label,fn in [('Refresh',reload),('Add item',add),('Import active CSV',bulk),('Export report',export)]:ttk.Button(bar,text=label,command=fn).pack(side='left',padx=2)
    tree.bind('<<TreeviewSelect>>',select);query.trace_add('write',schedule);scope.trace_add('write',populate);reload()
    if not parent:win.mainloop()
    return win

if __name__=='__main__':
    from registry_source import source
    root,book=source();desktop(None,book,root)

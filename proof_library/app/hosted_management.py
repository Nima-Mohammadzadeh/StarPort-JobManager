"""Optional authenticated management workspace. No browser-supplied filesystem paths."""
from __future__ import annotations
import hashlib, hmac, secrets, threading, time, json, os, tempfile, html, re
from pathlib import Path
from dataclasses import replace
from http.cookies import SimpleCookie
from urllib.parse import parse_qs, quote
from new_proof_scanner import scan, publish, replacement_matches, historical_item_matches
from proof_lookup import load_library, registry_stamp
from proof_age import counts as age_counts, age_status, renewal_warning

ITERATIONS=600_000
SESSION_TTL=1800
MAX_SESSIONS=64
MAX_BODY=16_384

def password_record(password):
    if len(password)<12 or len(password)>256: raise ValueError('Use a password of 12–256 characters.')
    salt=secrets.token_hex(16)
    digest=hashlib.pbkdf2_hmac('sha256',password.encode(),bytes.fromhex(salt),ITERATIONS).hex()
    return {'salt':salt,'digest':digest}

def valid_record(record):
    return isinstance(record,dict) and bool(re.fullmatch('[0-9a-f]{32}',str(record.get('salt','')))) and bool(re.fullmatch('[0-9a-f]{64}',str(record.get('digest',''))))

def verify_password(password,record):
    if not valid_record(record) or not 0<len(password)<=256:return False
    actual=hashlib.pbkdf2_hmac('sha256',password.encode(),bytes.fromhex(record['salt']),ITERATIONS).hex()
    return hmac.compare_digest(actual,record['digest'])

# V3.3 (Brett, 2026-12-16): until Proof Library is joined up with Job Manager, admins sign in with
# user "Admin" and password "ADMIN1234". Set "temporary_admin_login": false in Host_Configuration.json
# to go back to the management password set in Setup & access.
TEMP_USER='Admin'
TEMP_PASSWORD='ADMIN1234'

def temporary_login(cfg):
    return cfg.get('temporary_admin_login',True) is not False

def access_settings(cfg,address):
    mode=cfg.get('host_access','read-only')
    if mode not in ('read-only','management'):raise ValueError('Invalid hosted access mode')
    if mode=='management':
        if not temporary_login(cfg) and not valid_record(cfg.get('management_password')):raise ValueError('Configure a management password first.')
        if not address.is_loopback and not (cfg.get('tls_certificate') and cfg.get('tls_private_key')):
            raise ValueError('Remote Proof Management requires HTTPS. Ask IT for a trusted certificate and private key. Read-only hosting can continue over HTTP.')
    return mode

def save_access(config,mode,password=None,cert='',key=''):
    import ipaddress
    config=Path(config);cfg=json.loads(config.read_text(encoding='utf-8-sig'))
    cfg.update(host_access=mode,tls_certificate=cert.strip(),tls_private_key=key.strip())
    if password:cfg['management_password']=password_record(password)
    if bool(cert.strip())!=bool(key.strip()):raise ValueError('Supply both certificate and key.')
    if cert.strip():
        import ssl
        ctx=ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER);ctx.load_cert_chain(cert.strip(),key.strip())
    access_settings(cfg,ipaddress.IPv4Address(cfg.get('bind','127.0.0.1')))
    fd,name=tempfile.mkstemp(dir=config.parent,suffix='.tmp');os.close(fd)
    try:Path(name).write_text(json.dumps(cfg,indent=2)+'\n',encoding='utf-8');os.replace(name,config)
    finally:Path(name).unlink(missing_ok=True)

class Management:
    def __init__(self,cache,password,secure=False,interval=60,temporary=False):
        self.cache=cache;self.password=password;self.temporary=temporary;self.secure=secure;self.interval=interval
        self.lock=threading.RLock();self.work=threading.Lock();self.sessions={};self.candidates={};self.error='';self.issues=[];self.last_scan='Waiting for first scan';self.counts=(0,0);self.stop=threading.Event();self.wake=threading.Event();self.worker=None;self.failures=[];self.scan_cache={};self.queue_revision=0;self.include_historical=False;self.cleaned=0
    def start(self):
        self.worker=threading.Thread(target=self.loop,daemon=True);self.worker.start()
    def close(self):
        self.stop.set();self.wake.set()
        # Do not terminate the host midway through a registry transaction.
        with self.work:pass
        if self.worker:self.worker.join(2)
    def loop(self):
        while not self.stop.is_set():
            try:self.refresh()
            except Exception:pass
            self.wake.wait(self.interval);self.wake.clear()
    def refresh(self):
        with self.work:
            if self.stop.is_set():return
            try:
                rows,known,total=scan(self.cache.book,self.cache.root,stop=self.stop.is_set,optimization=self.scan_cache,include_historical=False)
                # V2.21: move verified duplicate copies out of customer folders (never deleted).
                import proof_cleanup
                moved,_=proof_cleanup.run(self.cache.book,self.cache.root,rows)
                if moved:
                    self.cleaned+=len(moved)
                    rows,known,total=scan(self.cache.book,self.cache.root,stop=self.stop.is_set,optimization=self.scan_cache,include_historical=False)
                items={secrets.token_urlsafe(18):c for c in rows if c.status=='New'}
                with self.lock:
                    # preserve tokens for unchanged items across polling cycles
                    old={(c.path,c.sha):k for k,c in self.candidates.items()}
                    new={old.get((c.path,c.sha),k):c for k,c in items.items()}; issues=[c for c in rows if c.status not in ('New','Known copy')]
                    if new!=self.candidates or issues!=self.issues or self.error or self.counts!=(known,total):self.queue_revision+=1
                    self.candidates=new;self.counts=(known,total);self.issues=issues;self.error='';self.last_scan=time.strftime('%Y-%m-%d %H:%M:%S')
            except Exception as exc:
                with self.lock:
                    if self.error!=str(exc) or self.candidates:self.queue_revision+=1
                    self.error=str(exc);self.candidates={}
                raise
    def check(self,password,user=None):
        if user is not None and user.strip().casefold()!=TEMP_USER.casefold():return False
        if self.temporary:return hmac.compare_digest(password.encode(),TEMP_PASSWORD.encode())
        return verify_password(password,self.password)
    def login(self,password,user=None):
        with self.lock:
            now=time.monotonic();self.failures=[x for x in self.failures if now-x<60]
            if len(self.failures)>=5:return None
            if not self.check(password,user):self.failures.append(now);return None
            self.sessions={k:v for k,v in self.sessions.items() if v['expires']>now}
            if len(self.sessions)>=MAX_SESSIONS:return None
            token=secrets.token_urlsafe(32);self.sessions[token]={'csrf':secrets.token_urlsafe(32),'expires':now+SESSION_TTL,'plan':None};return token
    def session(self,handler,touch=True):
        try:
            c=SimpleCookie();c.load(handler.headers.get('Cookie',''));token=c['pl_session'].value
        except (KeyError,ValueError):return None,None
        with self.lock:
            s=self.sessions.get(token)
            if not s or s['expires']<=time.monotonic():self.sessions.pop(token,None);return None,None
            if touch:s['expires']=time.monotonic()+SESSION_TTL
            return token,s
    def cookie(self,value,expire=False):
        return f'pl_session={value}; Path=/manage; HttpOnly; SameSite=Strict'+('; Secure' if self.secure else '')+('; Max-Age=0' if expire else '')
    def candidate(self,token):
        with self.lock:
            if self.error:raise ValueError('Scan unavailable. Check host and retry.')
            c=self.candidates.get(token)
            if c is None:raise ValueError('Proof no longer pending; refresh queue.')
            return replace(c)
    def plan(self,token,fields):
        c=self.candidate(token)
        if c.historical or age_status(c.date)!='current':raise ValueError('Use newly created, current customer-approved artwork. '+renewal_warning(c.date))
        values={k:fields.get(k,'').strip() for k in ('customer','item','size','classification','description')}
        if any(len(x)>500 for x in values.values()):raise ValueError('Review fields too long.')
        if not all(values[k] for k in ('customer','item','size')) or values['classification'] not in ('UPC','Non-UPC'):raise ValueError('Complete customer, item, size and type.')
        if values['classification']=='UPC' and not re.fullmatch(r'\d{8,14}',values['item']):raise ValueError('UPC must contain 8–14 digits.')
        c=replace(c,**values);lib=load_library(self.cache.book);matches=replacement_matches(lib,c)
        if c.historical and historical_item_matches(lib,c):raise ValueError("Historical recovery matches an active item. Verify current artwork and use the normal revision workflow instead.")
        return c,matches
    def commit(self,token,c,previous,expected_matches):
        if not self.work.acquire(blocking=False):raise ValueError('Scan or registration in progress. Retry confirmation shortly.')
        try:
            if self.stop.is_set():raise ValueError('Host is stopping; no publication started.')
            live=self.candidate(token)
            if (live.path,live.sha)!=(c.path,c.sha):raise ValueError('Proof changed. Review again.')
            # Check newly appearing replacement matches too; keep-both is explicit against previewed rows.
            notes=[];backup=publish(self.cache.book,self.cache.root,c,replacement=previous,on_warning=notes.append,expected_matches=expected_matches,approval_confirmed=True)
            self.cache.invalidate()
            with self.lock:self.candidates.pop(token,None);self.queue_revision+=1
            self.wake.set();return backup,notes
        finally:self.work.release()
    def release(self,pid,**kwargs):
        """V2.24: publish a proof that was on hold, once the customer approved it."""
        import proof_handoff
        if not self.work.acquire(blocking=False):raise ValueError('Scan or registration in progress. Retry shortly.')
        try:
            if self.stop.is_set():raise ValueError('Host is stopping; no publication started.')
            notes=[];job=proof_handoff.release(self.cache.book,self.cache.root,pid,on_warning=notes.append,**kwargs)
            self.cache.invalidate()
            with self.lock:self.queue_revision+=1
            self.wake.set();return job,notes
        finally:self.work.release()

from web_ui import E,document

def shell(body,header='Proof Management',queue=False,revision=0):
    return document(body,header,admin=True,script='<script defer src="/queue.js"></script>' if queue else '',attrs=f'data-queue-revision="{revision}"' if queue else '')
def form(action,csrf,body):return f'<form class="search" method="post" action="{action}"><input type="hidden" name="csrf" value="{E(csrf)}">{body}</form>'
def login_page(msg=''):
    notice=f'<p class="banner" role="alert">{E(msg)}</p>' if msg else ""
    return shell(f'<section class="login-card"><div class="eyebrow">Administrator access</div><h2>Proof Management</h2><p class="muted">Sign in to review, register and replace proofs. QA search requires no login.</p>{notice}<form class="search" method="post" action="/manage/login"><label for="password">Management password</label><input id="password" name="password" type="password" autocomplete="current-password" maxlength="256" required><p><button>Sign in</button></p><a href="/proofs/">Return to Proof Search</a></form></section>')
def queue_page(m,session,msg='',query='',page=1):
    with m.lock:rows=list(m.candidates.items());last=m.last_scan;err=m.error;known,total=m.counts;issues=list(m.issues);revision=m.queue_revision;recover=m.include_historical
    csrf=session['csrf'];out=[]
    try:
        lib,_=m.cache.snapshot();ac=age_counts(lib.records);age_panel=f'<div class="age-strip"><span><strong>Artwork reconfirmation</strong><small>{ac["due"]:,} reviewed proofs at least two years old; {ac["unknown"]:,} dates need verification. Request new approval for aging artwork, including reorders. File age is a screening date, not an approval date.</small></span><a class="btn secondary" href="/?age=due">Review aging proofs</a><a class="btn" href="/manage/age-report.csv">Export review list</a></div>'
    except Exception:age_panel='<p class="banner">Artwork age review unavailable. Check the registry connection.</p>'
    filtered=sorted((pair for pair in rows if query.casefold() in (pair[1].customer+' '+Path(pair[1].path).name+' '+pair[1].id).casefold()),key=lambda pair:(pair[1].customer.casefold(),pair[1].path.casefold()))
    pages=max(1,(len(filtered)+99)//100);page=max(1,min(page,pages))
    for token,c in filtered[(page-1)*100:page*100]:
        origin='<br><small>Historical inventory — confirm current artwork</small>' if c.historical else ''
        out.append(f'<tr><td><strong>{E(c.customer)}</strong></td><td>{E(Path(c.path).name)}{origin} </td><td class="proof-id"><small>{E(c.id)}</small></td><td class="action"><a class="btn" href="/manage/review?t={quote(token)}">Review</a></td></tr>')
    blocked=''.join(f'<li>{E(c.status)}: {E(Path(c.path).name)} — {E(c.issue)}</li>' for c in issues[:100])
    empty='<tr><td colspan="4" class="empty"><strong>No new proofs ready for review.</strong><span class="muted">New PDFs will appear here after the next check.</span></td></tr>'
    from urllib.parse import urlencode
    querybar=f'<form class="search" action="/manage" method="get"><label for="queue-search">Filter pending proofs by customer, filename or ID</label><div class="searchbar"><div class="query"><input id="queue-search" name="q" value="{E(query)}" maxlength="200"></div><button>Filter</button><a class="btn secondary" href="/manage">Clear</a></div></form>'
    pager=f'<div class="pager"><span>{len(filtered):,} matching pending proofs · Page {page} of {pages}</span><nav>'+''.join(f'<a class="btn secondary" href="/manage?{E(urlencode(dict(q=query,page=n)))}">{label}</a>' for n,label in ((page-1,'Previous'),(page+1,'Next')) if 1<=n<=pages)+'</nav></div>'
    recovery_panel='<div class="card"><h3>Current customer proof coverage</h3><p class="muted">Register new customers and items. Request new customer-approved artwork when a proof reaches two years, including reorders. Removed duplicates and superseded artwork remain excluded.</p><p><a class="btn" href="/manage/customer-control">Customer control center</a> <a href="/manage/coverage.csv">Export current registry action list</a></p><p class="help">Compare an active customer/item CSV using the host launcher to find missing proofs.</p></div>' 
    stat=lambda title,n:f'<div class="stat"><span class="muted">{title}</span><strong>{n:,}</strong></div>'
    return shell(f'<section class="intro"><div><div class="eyebrow">Administrator workspace</div><h2>New proofs</h2><p class="muted">Review and approve new documents before QA can use them.</p></div>{form("/manage/logout",csrf,"<button class=secondary>Sign out</button>")}</section>{holding_link(m)}<div class="stats">{stat("Awaiting review",len(rows))}{stat("Files requiring attention",len(issues))}{stat("Known files",known)}</div>{age_panel}{recovery_panel}<div class="card"><div class="toolbar"><div><strong>{"Check unavailable" if err else "Automatic monitoring"}</strong><span class="muted">Every {m.interval} seconds · Last check: <span id="last-check">{E(last)}</span></span></div><div><a class="btn secondary" href="/manage">Refresh queue</a>{form("/manage/scan",csrf,"<button>Check for new files</button>")}</div></div><p class="help">{total:,} files checked. Queue updates only when contents change. Review forms never refresh automatically.</p></div><div id="queue-notice" class="banner" role="status" hidden></div>'+ (f'<p class="banner" role="status">{E(msg or err)}</p>' if msg or err else '')+querybar+f'<div class="results"><table><thead><tr><th>Customer</th><th>PDF</th><th class="proof-id">Proof ID</th><th class="action">Action</th></tr></thead><tbody>{"".join(out) or empty}</tbody></table></div>' +pager+(f'<details class="card"><summary>{len(issues)} files requiring separate attention</summary><ul>{blocked}</ul></details>' if issues else ''),queue=True,revision=revision)

def holding_link(m):
    try:
        import proof_handoff;n=proof_handoff.counts(m.cache.root)[proof_handoff.HOLDING]
    except OSError:return ''
    return f'<p class="banner"><strong>{n} proof{"s" if n!=1 else ""} on hold</strong> waiting for customer approval. <a href="/manage/holding">Review proofs on hold</a></p>' if n else '<p class="help"><a href="/manage/holding">Proofs on hold</a> (none waiting)</p>'

def holding_page(m,session,msg='',error='',selected=''):
    """V2.24: proofs sent from the Label Spec Builder that wait for customer approval."""
    import proof_handoff as ph
    from datetime import date
    csrf=session['csrf']
    try:jobs=ph.list_jobs(m.cache.root)
    except OSError:jobs=[];error=error or 'The proofs on hold folder is unavailable.'
    held=[j for j in jobs if j.get('status')==ph.HOLDING];done=[j for j in jobs if j.get('status')!=ph.HOLDING][:25]
    cards=[]
    for j in held:
        pid=j['id'];rep=j.get('replaces') or ''
        miss=j.get('missing') or []
        spec=f' <a class="btn secondary" href="/label-spec#{E(urlencode_({"pl":"1","open":j["spec_name"]}))}" target="_blank" rel="noopener">Open spec in builder</a>' if j.get('spec_name') else ''
        facts=''.join(f'<dt>{k}</dt><dd>{E(v)}</dd>' for k,v in [('Proof ID',pid),('Customer',j.get('customer','')),('UPC / Item',j.get('item','')),('Type',j.get('type','')),('Label size',j.get('size','')),('Description',j.get('description','') or '-'),
            ('Replaces',rep or 'Nothing (new item)'),('Sent',f"{j.get('updated_at','')} (version {j.get('version',1)})"),('Missing on the proof',', '.join(miss) or 'Nothing')])
        approve=form('/manage/holding/release',csrf,f'<input type="hidden" name="id" value="{E(pid)}"><div class="formgrid"><div><label for="d-{E(pid)}">Customer approval date</label><input id="d-{E(pid)}" name="approval_date" type="date" max="{date.today().isoformat()}" value="{E(j.get("approval_date",""))}" required></div><div><label for="b-{E(pid)}">Approved by (optional)</label><input id="b-{E(pid)}" name="approved_by" maxlength="120" value="{E(j.get("approved_by",""))}"></div></div><p class="banner"><label><input type="checkbox" name="confirmed" value="yes" required> The customer approved this exact proof ({E(pid)}). Publish it{" and replace "+E(rep)+" (the old PDF is archived)" if rep else " as a new item"}.</label></p><button>Approve and publish</button>')
        cancel=form('/manage/holding/cancel',csrf,f'<input type="hidden" name="id" value="{E(pid)}"><label for="c-{E(pid)}">Reason (optional)</label><input id="c-{E(pid)}" name="reason" maxlength="300" placeholder="e.g. customer asked for a different layout"><p><button class="secondary">Take off hold</button></p>')
        cards.append(f'<section class="card" id="{E(pid)}"><div class="toolbar"><div><strong>{E(j.get("customer",""))} · {E(j.get("item",""))}</strong></div><div><a class="btn secondary" href="/manage/holding/pdf?id={quote(pid)}" target="_blank" rel="noopener">Open proof PDF</a>{spec}</div></div><div class="review-grid"><dl class="meta">{facts}</dl><div>{approve}<details><summary>Take this proof off hold</summary>{cancel}</details></div></div></section>')
    rows=''.join(f'<tr><td><strong>{E(j.get("customer",""))}</strong><small>{E(j.get("item",""))}</small></td><td>{E(j["id"])}</td><td>{E(ph.STATUS_TEXT.get(j.get("status"),j.get("status")))}</td><td>{E((j.get("published") or {}).get("replaced") or "")}</td><td>{E(j.get("updated_at",""))}</td></tr>' for j in done)
    notice=(f'<p class="banner" role="status">{E(msg)}</p>' if msg else '')+(f'<p class="banner" role="alert">{E(error)}</p>' if error else '')
    empty='<div class="card"><p class="empty"><strong>No proofs on hold.</strong><span class="muted">Proofs sent from the Label Spec Builder wait here until the customer approves them.</span></p></div>'
    history=f'<details class="card"><summary>Recently published or cancelled ({len(done)})</summary><div class="results"><table><thead><tr><th>Customer / item</th><th>Proof ID</th><th>Status</th><th>Replaced</th><th>Updated</th></tr></thead><tbody>{rows}</tbody></table></div></details>' if done else ''
    return shell(f'<p class="steps"><a href="/manage">← Back to new proofs</a></p><section class="intro"><div><div class="eyebrow">Administrator workspace</div><h2>Proofs on hold</h2><p class="muted">Made in the Label Spec Builder and waiting for customer approval. QA cannot see them until you approve and publish. Publishing replaces the proof named in Replaces Proof ID and archives its PDF.</p></div></section>{notice}{"".join(cards) or empty}{history}')

def urlencode_(d):
    from urllib.parse import urlencode
    return urlencode(d)

def review_page(m,session,token,values=None,error=''):
    c=m.candidate(token);values=values or {}
    def v(k):return values.get(k,getattr(c,k))
    def field(k,label,wide=False):return f'<div class="{"wide" if wide else ""}"><label for="{k}">{E(label)}</label><input id="{k}" name="{k}" value="{E(v(k))}" maxlength="500" {"required" if k!="description" else ""}></div>'
    opts=''.join(f'<option{" selected" if v("classification")==x else ""}>{x}</option>' for x in ('Review','UPC','Non-UPC'))
    fields=field('customer','Customer name',True)+field('item','UPC / Item number',True)+field('size','Label size')+f'<div><label for="classification">Type</label><select id="classification" name="classification">{opts}</select></div>'+field('description','Item description (optional)',True)
    notice=f'<p class="banner" role="alert">{E(error)}</p>' if error else ''
    if c.historical:notice+='<p class="banner">Historical inventory only: confirm that this is current customer-approved artwork before registering.</p>'
    return shell(f'<p class="steps"><a href="/manage">← Back to queue</a> / Step 1 of 2</p><h2>Review new proof</h2><p class="muted">Open the PDF and verify its information before continuing.</p>{notice}<div class="review-grid"><section class="card"><div class="eyebrow">Source document</div><h3 class="file-name">{E(Path(c.path).name)}</h3><dl class="meta"><dt>Proof ID</dt><dd>{E(c.id)}</dd><dt>Detected customer</dt><dd>{E(c.customer)}</dd><dt>Status</dt><dd>Pending review</dd></dl><a class="btn secondary" href="/manage/pdf?t={quote(token)}" target="_blank" rel="noopener">Open pending PDF</a><p class="help">Opens in a new tab. The original file remains unchanged until successful publication.</p></section>'+form('/manage/preview',session['csrf'],f'<h3>Proof information</h3><input type="hidden" name="token" value="{E(token)}"><div class="formgrid">{fields}</div><p class="help">UPC: 8–14 digits. Use Non-UPC for other item numbers. Keep the original leading zeros.</p><button>Review publication</button>')+'</div>')

def confirmation_page(session,plan,values=None,error=""):
    values=values or {}
    token,c,old=plan
    # V2.21/V2.22: default to the matched proof and the approval read from the PROOF INFO block.
    values={"choice":next((str(i) for i,p in enumerate(old) if c.replaces and p.id==c.replaces),""),"approval_date":c.approval_date,"approval_reference":c.approval_reference,**values}
    choice=values.get("choice", "")
    def chosen(v):return " selected" if choice==v else ""
    options=f'<option value="keep"{chosen("keep")}>Register separately (keep existing proofs)</option>'+''.join(f'<option value="{i}"{chosen(str(i))}>Replace {E(p.id)} — {E(p.customer)} / {E(p.item)} / {E(p.size)}</option>' for i,p in enumerate(old))
    summary=''.join(f'<dt>{k}</dt><dd>{E(v)}</dd>' for k,v in [('Customer',c.customer),('UPC / Item',c.item),('Label size',c.size),('Type',c.classification),('Proof ID',c.id),('Modified date',c.date)])
    confirmation=f'<label for="approval_date">Actual customer approval date</label><input id="approval_date" name="approval_date" type="date" value="{E(values.get("approval_date","")[:10])}" required><p class="help">Record the actual customer approval date. Do not change timestamps to bypass renewal.</p><p class="banner"><label><input type="checkbox" name="artwork_confirmed" value="yes" required> I verified this exact proof and its specifications, and obtained customer approval for current use.</label></p>'
    notice=f'<p class="banner" role="alert">{E(error)} Confirm the artwork again before retrying.</p>' if error else ''
    return shell(f'{notice}<p class="steps"><a href="/manage/review?t={quote(token)}">← Back to review</a> / Step 2 of 2</p><h2>Confirm publication</h2><p class="muted">Confirm the active record before releasing it to QA.</p><div class="review-grid"><section class="card"><h3>New proof</h3><dl class="meta">{summary}</dl></section>'+form('/manage/publish',session['csrf'],f'<h3>Publication action</h3><p>{len(old)} existing matching item(s). For renewals, replace the old Proof ID. Keep both only when both versions are independently required and customer-approved. Replacing archives the previous PDF and preserves history.</p><input type="hidden" name="plan" value="{E(session["plan_nonce"])}"><label for="choice">Select action</label><select id="choice" name="choice" required><option value="">Choose action</option>{options}</select>{confirmation}<p><button>Confirm and publish</button></p>')+'</div>')

def access_dialog(parent,config):
    import tkinter as tk
    from tkinter import ttk,messagebox,filedialog
    from branding import set_window_icon
    cfg=json.loads(Path(config).read_text(encoding='utf-8-sig'))
    w=tk.Toplevel(parent);set_window_icon(w);w.title('Hosted access settings');w.geometry('720x520');w.minsize(620,470);w.transient(parent);w.grab_set()
    body=ttk.Frame(w,padding=20);body.pack(fill='both',expand=True)
    ttk.Label(body,text='Choose browser access',font=('Segoe UI',15,'bold')).pack(anchor='w')
    mode=tk.StringVar(value=cfg.get('host_access','read-only'))
    ttk.Radiobutton(body,text='Read-only QA — search and open approved PDFs',variable=mode,value='read-only').pack(anchor='w',pady=(12,4))
    ttk.Radiobutton(body,text='QA + protected Proof Management — register and replace proofs',variable=mode,value='management').pack(anchor='w',pady=4)
    ttk.Label(body,text='Management uses a shared administrator password. Remote access requires an IT-trusted HTTPS certificate matching the configured host IP. Local testing on 127.0.0.1 only may use HTTP.',wraplength=660).pack(anchor='w',pady=8)
    fields=ttk.Frame(body);fields.pack(fill='x');fields.columnconfigure(1,weight=1)
    pw=tk.StringVar();again=tk.StringVar();cert=tk.StringVar(value=cfg.get('tls_certificate',''));key=tk.StringVar(value=cfg.get('tls_private_key',''))
    for i,(label,var) in enumerate([('New password',pw),('Confirm password',again),('TLS certificate (PEM)',cert),('TLS private key (PEM)',key)]):
        ttk.Label(fields,text=label).grid(row=i,column=0,sticky='w',pady=5,padx=(0,8));ttk.Entry(fields,textvariable=var,show='*' if i<2 else '').grid(row=i,column=1,sticky='ew',pady=5)
        if i>=2:
            def pick(v=var):
                x=filedialog.askopenfilename(parent=w)
                if x:v.set(x)
            ttk.Button(fields,text='Browse',command=pick).grid(row=i,column=2,padx=4)
    ttk.Label(body,text='Leave password fields blank to retain the existing password. No default password is supplied. Protect this host and its configuration with IT-managed filesystem permissions.',wraplength=660).pack(anchor='w',pady=10)
    def save():
        try:
            if pw.get()!=again.get():raise ValueError('Passwords do not match.')
            save_access(config,mode.get(),pw.get() or None,cert.get(),key.get());messagebox.showinfo('Hosted access','Saved. Restart the host to apply.',parent=w);w.destroy()
        except Exception as exc:messagebox.showerror('Hosted access',str(exc),parent=w)
    ttk.Button(body,text='Save hosted access',command=save).pack(side='left');ttk.Button(body,text='Cancel',command=w.destroy).pack(side='right')

"""Intranet QA lookup with optional authenticated HTTPS management."""
from __future__ import annotations
import argparse, hashlib, html, ipaddress, json, ssl, threading, time, webbrowser, http.client
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlsplit, parse_qs, urlencode, quote
from proof_lookup import DEFAULT_ROOT, load_library, registry_stamp, matches, resolve_pdf, SHA_RE, ID_RE

from branding import ASSETS
from datetime import date
from proof_age import AGE_LABELS, age_status, age_label, counts as age_counts, csv_report, renewal_warning
from registry_source import approved, inspect, report, source

MAX_PDF=80*1024*1024
CONFIG=Path(__file__).resolve().parent.parent/'Host_Configuration.json'

def settings(config):
    cfg=json.loads(Path(config).read_text(encoding='utf-8-sig'))
    address=ipaddress.IPv4Address(cfg.get('bind','127.0.0.1'))
    port=int(cfg.get('port',8765))
    if not 1<=port<=65535: raise ValueError('Port must be 1–65535')
    allowed=[ipaddress.IPv4Network(x,strict=False) for x in cfg.get('allowed_clients',[])]
    private=[ipaddress.IPv4Network(x) for x in ('10.0.0.0/8','172.16.0.0/12','192.168.0.0/16')]
    if not address.is_loopback:
        if not any(address in n for n in private): raise ValueError('Use a specific private IPv4 address, not 0.0.0.0 or a public IP')
        if cfg.get('lan_approved') is not True or not allowed: raise ValueError('LAN requires explicit approval and allowed_clients CIDR ranges')
        if any(not any(n.subnet_of(p) for p in private) for n in allowed): raise ValueError('Allowed clients must be specific private network ranges')
    root,book=source(config)
    cert=cfg.get('tls_certificate',''); key=cfg.get('tls_private_key','')
    if bool(cert)!=bool(key): raise ValueError('Supply both TLS certificate and private key, or neither')
    from hosted_management import access_settings
    access_settings(cfg,address)
    return address,port,allowed,root,book,cert,key

class RegistryCache:
    """Coalesce concurrent SMB registry checks without weakening PDF verification.

    /revision polling may be behind file changes by <1s; /pdf/<id> always
    forces a fresh source check, so retired artwork is never served from cache.
    """
    CHECK_INTERVAL = 0.8
    def __init__(self,book,root):
        self.book=Path(book);self.root=Path(root);self.lock=threading.Lock()
        self.lib=None;self.stamp=None;self.revision=0;self.age_day=date.today();self.next_probe=0.0
    def invalidate(self):
        with self.lock:self.next_probe=0.0
    def snapshot(self,*,force=False):
        with self.lock:
            now=time.monotonic();today=date.today()
            if not force and self.lib is not None and now<self.next_probe and today==self.age_day:
                return self.lib,self.revision
            # If the network source fails after the deadline, never serve indefinitely stale data.
            stamp=registry_stamp(self.book)
            if stamp!=self.stamp:
                lib=load_library(self.book)
                if registry_stamp(self.book)!=stamp:raise RuntimeError('Registry changed during read; retry')
                self.lib=lib;self.stamp=stamp;self.revision+=1
            if self.age_day!=today:self.age_day=today;self.revision+=1
            self.next_probe=time.monotonic()+self.CHECK_INTERVAL
            return self.lib,self.revision

from web_ui import CSS,JS,QUEUE_JS,document,E

def page(lib,rev,params,management=False,base='/search'):
    def val(k):return params.get(k,[''])[0][:250]
    q,customer,size,cls=map(val,('q','customer','size','classification'))
    visible=[p for p in lib.records if approved(p)]
    from qa_workflow import FILTERS, signal, included
    today=date.today(); age=val("age");age=age if age in AGE_LABELS else ""
    review=val('review');review=review if review in FILTERS else 'all' 
    ac=age_counts(visible,today)
    signals={p.row:signal(p,today) for p in visible}
    results=[p for p in visible if matches(p,q,customer,size,cls)
             and (not age or age_status(p.date,today)==age) and included(signals[p.row],review)]
    sort=val('sort'); sort=sort if sort in ('customer','item','size','id') else 'customer'
    direction='desc' if val('dir')=='desc' else 'asc'
    results.sort(key=lambda p:(getattr(p,sort).casefold(),p.id),reverse=direction=='desc')
    try:pagen=max(1,int(val('page') or '1'))
    except ValueError:pagen=1
    pages=max(1,(len(results)+49)//50);pagen=min(pagen,pages)
    def link(n=1,**overrides):
        args=dict(q=q,customer=customer,size=size,classification=cls,page=n,sort=sort,dir=direction,age=age,review=review);args.update(overrides)
        return E(base+'?'+urlencode(args))
    counts={}
    for p in lib.records:counts[p.id]=counts.get(p.id,0)+1
    rows=[]
    for p in results[(pagen-1)*50:pagen*50]:
        action=f'<a class="btn" href="/pdf/{quote(p.id)}" target="_blank" rel="noopener" aria-label="Open PDF {E(p.id)} (new tab)">Open PDF</a>' if ID_RE.fullmatch(p.id) and counts[p.id]==1 else '<small>Review required</small>'
        sig=signals[p.row]
        badge=f'<span class="status-tag {sig["tone"]}">{E(sig["label"])}</span>'
        detail=f'<a class="btn secondary" href="/proof/{quote(p.id)}" aria-label="View proof details for {E(p.id)}">Details</a>' if ID_RE.fullmatch(p.id) and counts[p.id]==1 else ''
        rows.append(f'<tr><td><strong>{E(p.customer)}</strong></td><td><span class="item">{E(p.item)}</span><small>{E(p.classification)}</small><div>{badge}</div></td><td>{E(p.size)}</td><td class="proof-id"><small>{E(p.id)}</small></td><td class="action"><div class="row-actions">{detail}{action}</div></td></tr>')
    opts=''.join(f'<option value="{E(c)}"'+(' selected' if cls==c else '')+f'>{E(c or "All types")}</option>' for c in ('','UPC','Non-UPC','Review'))
    def field(name,label,value,placeholder,choices=()):
        datalist=f'<datalist id="{name}-options">'+''.join(f'<option value="{E(x)}"></option>' for x in choices)+'</datalist>' if choices else ''
        attr=f' list="{name}-options"' if choices else ''
        return f'<div class="filter"><label for="{name}">{label}</label><input id="{name}" name="{name}" value="{E(value)}" placeholder="{placeholder}" maxlength="250"{attr}>{datalist}</div>'
    customers=sorted({p.customer for p in visible if p.customer},key=str.casefold);sizes=sorted({p.size for p in visible if p.size},key=str.casefold)
    headers=[]
    for key,label in [('customer','Customer'),('item','UPC / Item'),('size','Label size'),('id','Proof ID')]:
        state=('descending' if direction=='desc' else 'ascending') if sort==key else 'none'
        arrow=(' ↓' if direction=='desc' else ' ↑') if sort==key else ''
        headers.append(f'<th scope="col" aria-sort="{state}"'+(' class="proof-id"' if key=='id' else '')+f'><a href="{link(sort=key,dir="desc" if sort==key and direction=="asc" else "asc")}">{label}{arrow}</a></th>')
    previous=f'<a class="btn secondary" href="{link(pagen-1)}">Previous</a>' if pagen>1 else ''
    following=f'<a class="btn secondary" href="{link(pagen+1)}">Next</a>' if pagen<pages else ''
    empty=f'<tr><td colspan="5" class="empty"><strong>No matching proofs.</strong><span class="muted">Try a different UPC or remove a filter.</span><p><a href="{E(base)}">Clear search</a></p></td></tr>'
    filters=field('customer','Customer',customer,'All customers',customers)+field('size','Label size',size,'Any size',sizes)+f'<div class="filter"><label for="classification">Type</label><select id="classification" name="classification">{opts}</select></div>'
    review_options="".join(f'<option value="{E(k)}"'+(' selected' if review==k else '')+f'>{E(label)}</option>' for k,label in FILTERS.items())
    age_options="".join(f'<option value="{k}"'+(" selected" if age==k else "")+f'>{E(v)}</option>' for k,v in AGE_LABELS.items())
    age_bar=f'<div class="age-strip"><span><strong>Artwork age review</strong> <small>Two-year review applies to reorders too. Request updated customer approval before encoding. Older PDFs are reference only. Verify customer approval evidence before encoding; file age is not the approval date.</small></span><a class="btn secondary" href="{link(age="due")}">{ac["due"]:,} due</a><a class="btn secondary" href="{link(age="unknown")}">{ac["unknown"]:,} date checks</a><a href="{link(age="")}">All ages</a></div>'
    def quick_pill(key,label):
        active=review==key and not age
        classes='quick-link active' if active else 'quick-link' 
        current=' aria-current="page"' if active else '' 
        return f'<a class="{classes}" href="{link(review=key,age="",page=1)}"{current}>{E(label)}</a>' 
    quick='<div class="quick-filters" role="group" aria-label="Proof review shortcuts">'+''.join((
        quick_pill('all','All'),
        quick_pill('renewal',f'Renewal due · {sum(signals[p.row]["bucket"]=="renewal" for p in visible):,}'),
        quick_pill('approval',f'Approval not documented · {sum(signals[p.row]["bucket"]=="approval" for p in visible):,}'),
        quick_pill('upcoming',f'Due within 90 days · {sum(signals[p.row]["bucket"]=="upcoming" for p in visible):,}')
    ))+'</div>' 
    body=f'''<section class="intro"><div><div class="eyebrow">QA workspace</div><h2>Find a proof</h2><p class="muted">Scan a barcode or enter an item to find the current reviewed proof.</p></div><div class="pill"><span class="dot"></span> Read-only · Live registry</div></section>{age_bar}{quick}<div id="notice" class="banner" role="status" hidden></div><form class="search" action="{E(base)}" method="get"><div class="searchbar"><div class="query"><label for="q">Search proofs</label><input id="q" name="q" value="{E(q)}" placeholder="Scan UPC, search customer, item or Proof ID" autocomplete="off" maxlength="250" autofocus></div><button>Search</button><a class="btn secondary" href="{E(base)}">Clear</a></div><div class="help">Press Enter to search · Ctrl+K to focus search</div><details class="filters"{' open' if customer or size or cls or age or review!='all' else ''}><summary>Filter by customer, size, type or age{(' · filters active' if customer or size or cls or age or review!='all' else '')}</summary><div class="fields">{filters}<div class="filter"><label for="age">Artwork age</label><select id="age" name="age">{age_options}</select></div><div class="filter"><label for="review">Approval / renewal review</label><select id="review" name="review">{review_options}</select></div><button class="secondary">Apply filters</button></div></details></form><div class="topline"><strong>{len(results):,} results</strong><span class="muted">{len(visible):,} reviewed proofs • {len(lib.records):,} total</span><nav aria-label="Result pages (top)">{previous} {following}</nav></div><div class="results qa-results"><table><thead><tr>{''.join(headers)}<th scope="col" class="action">Proof</th></tr></thead><tbody>{''.join(rows) or empty}</tbody></table></div><div class="pager"><span class="muted">Page {pagen} of {pages} · {((pagen-1)*50+1) if results else 0}–{min(pagen*50,len(results))} of {len(results):,}</span><nav aria-label="Result pages">{previous}{following}</nav></div>'''
    return document(body,'QA Search',management=management,script='<script defer src="/refresh.js"></script>',attrs=f'data-revision="{rev}"')

def proof_details(p,management=False):
    """Read-only QA metadata; never asserts production approval based on a file date."""
    from qa_workflow import signal
    from customer_policy import approval
    sig=signal(p);approved,evidence=approval(p)
    review=str(sig['due']) if sig['due'] else 'Requires date verification'
    action=(f'<a class="btn" href="/pdf/{quote(p.id)}" target="_blank" rel="noopener">Open verified PDF</a>'
            f' <a class="btn secondary" href="/search?q={quote(p.item)}">Back to matching proofs</a>'
            f' <a class="btn secondary" href="{E(__import__("label_specs").prefill_link(p))}" title="Open the Label Spec Builder with this customer, item and label size filled in">Start label spec</a>')
    fields=[('Customer',p.customer),('UPC / Item number',p.item),('Label size',p.size),
            ('Classification',p.classification),('Proof ID',p.id),('PDF last modified',p.date or 'Unknown'),
            ('Customer approval date',str(approved) if approved else 'Not documented'),('Next review / renewal date',review)]
    meta=''.join(f'<dt>{E(label)}</dt><dd>{E(value)}</dd>' for label,value in fields)
    badge=f'<span class="status-tag {sig["tone"]}">{E(sig["label"])}</span>'
    body=f"""<section class="intro"><div><div class="eyebrow">QA proof details</div><h2>{E(p.customer)}</h2><p class="muted">Confirm the item, size and approval history before using the PDF.</p></div>{badge}</section>
    <div class="card detail-card"><dl class="meta">{meta}</dl><p class="detail-actions">{action}</p>
    <p class="banner"><strong>Production reminder:</strong> A PDF modification date is not customer approval. If approval is undocumented, artwork is due for renewal, or specifications do not match the order, request an updated customer-approved proof before encoding.</p></div>"""
    return document(body,'Proof details',management=management)

class Server(ThreadingHTTPServer):
    daemon_threads=True
    def __init__(self,address,cache,allowed,management=None):
        self.cache=cache;self.allowed=allowed;self.management=management;self.label_specs=True;self.home='workspace';self.proof_handoff=True;self.slots=threading.BoundedSemaphore(12);self.tls_context=None;super().__init__(address,Handler)
    def verify_request(self,request,address):
        peer=ipaddress.IPv4Address(address[0]);return peer.is_loopback or any(peer in n for n in self.allowed)
    def process_request(self,request,address):
        if not self.slots.acquire(blocking=False):self.shutdown_request(request);return
        try:super().process_request(request,address)
        except Exception:self.slots.release();raise
    def process_request_thread(self,request,address):
        try:
            if self.tls_context is not None:
                request.settimeout(5)
                try:request=self.tls_context.wrap_socket(request,server_side=True)
                except OSError:self.shutdown_request(request);return
            super().process_request_thread(request,address)
        finally:self.slots.release()

WEB=Path(__file__).resolve().parent/'web'
WEB_TYPES={'.html':'text/html; charset=utf-8','.js':'text/javascript; charset=utf-8','.css':'text/css; charset=utf-8',
           '.svg':'image/svg+xml','.png':'image/png','.ico':'image/x-icon','.json':'application/json','.otf':'font/otf'}
# The app page may show the Label Spec Builder (same host) in a panel, and is itself shown in Job Manager's Proofs tab.
APP_CSP=("default-src 'none'; style-src 'self'; img-src 'self' data: blob:; script-src 'self'; connect-src 'self'; "
         "frame-src 'self'; form-action 'self'; base-uri 'none'; frame-ancestors 'self'")

class Handler(BaseHTTPRequestHandler):
    def setup(self):super().setup();self.connection.settimeout(20)
    def web_file(self,name):
        """Serve a file from app/web. Only plain files inside that folder with a known type; no listings."""
        from urllib.parse import unquote
        name=unquote(name)
        if not name or '\\' in name or name.startswith('/') or any(part in ('','.','..') or part.startswith('.') for part in name.split('/')):return self.emit(404,'Not found')
        path=(WEB/name).resolve()
        try:path.relative_to(WEB.resolve())
        except ValueError:return self.emit(404,'Not found')
        kind=WEB_TYPES.get(path.suffix.lower())
        if not kind or not path.is_file():return self.emit(404,'Not found')
        return self.emit(200,path.read_bytes(),kind)
    def send_json(self,status,data,headers=None):
        return self.emit(status,json.dumps(data),'application/json',headers=headers)
    def manage_api_get(self,m,session,u):
        import web_api
        if not session:return self.send_json(401,{'error':'Sign in first.','signed_in':False})
        try:return self.send_json(200,web_api.get(m,session,u.path[len('/manage/api/'):],parse_qs(u.query,max_num_fields=8)))
        except web_api.ApiError as exc:return self.send_json(exc.status,{'error':str(exc)})
        except (ValueError,OSError,LookupError,RuntimeError) as exc:return self.send_json(409,{'error':str(exc) or 'Unavailable. Refresh and try again.'})
    def manage_api_post(self,m):
        """JSON actions for the HTML app. Same origin, signed in, and the CSRF token in X-CSRF-Token."""
        import hmac,web_api
        from hosted_management import MAX_BODY
        if self.headers.get('Host')!=self.management_origin().split('://',1)[1] or self.headers.get('Origin')!=self.management_origin():return self.send_json(403,{'error':'Invalid request origin.'})
        length=int(self.headers.get('Content-Length','0') or 0)
        if not 0<=length<=MAX_BODY or self.headers.get_content_type()!='application/json':return self.send_json(400,{'error':'Invalid request.'})
        try:data=json.loads(self.rfile.read(length).decode('utf-8') or '{}')
        except ValueError:return self.send_json(400,{'error':'Invalid request.'})
        if not isinstance(data,dict):return self.send_json(400,{'error':'Invalid request.'})
        name=self.path[len('/manage/api/'):]
        if name=='login':
            token=m.login(str(data.get('password',''))[:300],str(data.get('user','Admin'))[:80])
            if not token:return self.send_json(401,{'error':'Sign-in failed or temporarily limited. Retry in one minute.'})
            with m.lock:csrf=m.sessions[token]['csrf']
            return self.send_json(200,{'signed_in':True,'csrf':csrf},headers={'Set-Cookie':m.cookie(token)})
        token,session=m.session(self)
        if not session:return self.send_json(401,{'error':'Sign in first.','signed_in':False})
        if not hmac.compare_digest(session['csrf'],self.headers.get('X-CSRF-Token','')):return self.send_json(403,{'error':'Your sign-in expired. Refresh the page.'})
        if name=='logout':
            with m.lock:m.sessions.pop(token,None)
            return self.send_json(200,{'signed_in':False},headers={'Set-Cookie':m.cookie('',True)})
        try:return self.send_json(200,web_api.post(m,session,name,data))
        except web_api.ApiError as exc:
            out={'error':str(exc)}
            if getattr(exc,'plan',None):out['plan']=exc.plan
            return self.send_json(exc.status,out)
        except (ValueError,OSError,LookupError,RuntimeError) as exc:return self.send_json(409,{'error':str(exc)})
    def log_message(self,format,*args):pass # Do not log customer searches or UPCs.
    def emit(self,status,body,ctype='text/plain; charset=utf-8',pdf=False,headers=None,csp=None):
        if isinstance(body,str):body=body.encode('utf-8')
        self.send_response(status);self.send_header('Content-Type',ctype);self.send_header('Content-Length',str(len(body)));self.send_header('Cache-Control','no-store');self.send_header('X-Content-Type-Options','nosniff');self.send_header('Referrer-Policy','same-origin');self.send_header('X-Frame-Options','SAMEORIGIN');self.send_header('Content-Security-Policy',csp or "default-src 'none'; style-src 'self'; img-src 'self'; script-src 'self'; connect-src 'self'; form-action 'self'; base-uri 'none'; frame-ancestors 'self'")
        if pdf:self.send_header('Content-Disposition','inline; filename="proof.pdf"')
        for name,value in (headers or {}).items():self.send_header(name,value)
        self.end_headers();self.wfile.write(body)
    def do_GET(self):
        try:
            u=urlsplit(self.path)
            if u.path=='/manage' or u.path.startswith('/manage/'):return self.manage_get(u)
            if u.path=='/logo.png':return self.emit(200,(ASSETS/'header.png').read_bytes(),'image/png')
            if u.path=='/favicon.ico':return self.emit(200,(ASSETS/'proof_library.ico').read_bytes(),'image/x-icon')
            if u.path=='/style.css':return self.emit(200,CSS,'text/css; charset=utf-8')
            if u.path=='/queue.js':return self.emit(200,QUEUE_JS,'text/javascript; charset=utf-8')
            if u.path=='/refresh.js':return self.emit(200,JS,'text/javascript; charset=utf-8')
            if u.path=='/embed.js':return self.emit(200,__import__('workspace').EMBED_JS,'text/javascript; charset=utf-8')
            if u.path=='/' and self.server.home=='workspace' and (not u.query or set(parse_qs(u.query))<={'job','build'}):
                # V3.0: the whole browser app is the static folder app/web, edited as plain HTML/CSS/JS.
                return self.emit(200,(WEB/'index.html').read_bytes(),'text/html; charset=utf-8',csp=APP_CSP)
            if u.path.startswith('/web/'):return self.web_file(u.path[5:])
            if u.path=='/api/info':
                import version
                return self.emit(200,json.dumps({'version':version.VERSION,'label':version.LABEL,'started':version.STARTED,
                    'management':bool(self.server.management),'builder':True}),'application/json')
            if u.path=='/label-spec' or u.path=='/label_spec_bridge.js' or u.path.startswith('/label-spec/'):return self.label_spec_get(u)
            if u.path not in ('/','/search','/revision','/health','/api/search') and not u.path.startswith(('/pdf/','/proof/','/api/proof/','/api/job/')):return self.emit(404,'Not found')
            try:lib,rev=self.server.cache.snapshot(force=u.path!='/revision')
            except Exception:return self.emit(503,'Registry unavailable. Ask administrator to check the host and refresh.')
            if u.path=='/revision':return self.emit(200,json.dumps({'revision':rev}),'application/json')
            if u.path=='/health':return self.emit(200,json.dumps({'status':'ok','role':'qa-and-management' if self.server.management else 'read-only-qa','registry':'available','revision':rev,'version':__import__('version').VERSION,'started':__import__('version').STARTED}),'application/json')
            if u.path in ('/','/search'):return self.emit(200,page(lib,rev,parse_qs(u.query,max_num_fields=12),bool(self.server.management),base=u.path),'text/html; charset=utf-8')
            if u.path=='/api/search':
                import workspace as ws
                return self.emit(200,json.dumps(ws.search(lib,parse_qs(u.query,max_num_fields=12),root=self.server.cache.root)),'application/json')
            if u.path.startswith('/api/job/'):
                import workspace as ws
                from urllib.parse import unquote
                number=unquote(u.path.removeprefix('/api/job/'))[:80]
                return self.emit(200,json.dumps(ws.job(lib,self.server.cache.root,number)),'application/json')
            if u.path.startswith('/api/proof/'):
                import workspace as ws
                pid=u.path.removeprefix('/api/proof/')
                if not ID_RE.fullmatch(pid):return self.emit(404,'Proof not found')
                ps=[p for p in lib.records if p.id==pid.upper()]
                if len(ps)!=1 or not approved(ps[0]):return self.emit(404,'Proof unavailable or pending review')
                return self.emit(200,json.dumps(ws.details(ps[0])),'application/json')
            is_details=u.path.startswith('/proof/')
            pid=u.path.removeprefix('/proof/' if is_details else '/pdf/')
            if not ID_RE.fullmatch(pid):return self.emit(404,'Proof not found')
            ps=[p for p in lib.records if p.id==pid.upper()]
            if len(ps)!=1 or not approved(ps[0]):return self.emit(404,'Proof unavailable or pending review')
            p=ps[0]
            if is_details:
                return self.emit(200,proof_details(p,bool(self.server.management)),'text/html; charset=utf-8')
            try:
                def read_verified(path,proof):
                    with path.open('rb') as f:data=f.read(MAX_PDF+1)
                    if len(data)>MAX_PDF:raise OverflowError('PDF exceeds browser host limit.')
                    if not data.startswith(b'%PDF-') or (SHA_RE.fullmatch(proof.sha) and hashlib.sha256(data).hexdigest()!=proof.sha.lower()):raise ValueError('Changed PDF')
                    return data
                data,_=resolve_pdf(p,lib,self.server.cache.root,reader=read_verified)
            except OverflowError:return self.emit(413,'PDF exceeds browser host limit. Ask administrator.')
            except (OSError,ValueError):return self.emit(409,'PDF missing, modified, or ambiguous. Ask administrator to verify the record.')
            return self.emit(200,data,'application/pdf',pdf=True)
        except (BrokenPipeError,ConnectionResetError,TimeoutError):return
        except (ValueError,OverflowError):return self.emit(400,'Invalid request')
    # V2.23 Label Spec Builder. Specs are working files for new labels in <proof root>/_Label_Specs;
    # they never publish proofs or change the registry, so allowed room PCs may save them.
    SPEC_API='/label-spec/api/specs'
    def label_spec_get(self,u):
        import label_specs as ls
        if u.path=='/label-spec':
            body,csp=ls.builder_page();return self.emit(200,body,'text/html; charset=utf-8',csp=csp)
        if u.path=='/label_spec_bridge.js':return self.emit(200,ls.BRIDGE.read_bytes(),'text/javascript; charset=utf-8')
        if u.path=='/label-spec/proof-template.json':return self.emit(200,json.dumps({'available':ls.TEMPLATE.is_file(),'fields':list(ls.TEMPLATE_FIELDS),'handoff':bool(self.server.proof_handoff and ls.TEMPLATE.is_file())}),'application/json')
        if u.path.startswith(self.LIBRARY_API) or u.path.startswith(self.JOBS_API):return self.handoff_get(u)
        if not self.server.label_specs:return self.emit(404,'Shared label specs are turned off on this host.')
        root=self.server.cache.root
        if u.path==self.SPEC_API:
            if 'probe' in parse_qs(u.query):return self.emit(200,json.dumps({'app':ls.APP_NAME,'folder':ls.FOLDER_NAME}),'application/json')
            try:specs=ls.list_specs(root)
            except OSError:return self.emit(503,'Label Specs folder unavailable.')
            return self.emit(200,json.dumps({'app':ls.APP_NAME,'folder':ls.FOLDER_NAME,'specs':specs}),'application/json')
        if u.path.startswith(self.SPEC_API+'/'):
            from urllib.parse import unquote
            try:text,mod=ls.read_spec(root,unquote(u.path[len(self.SPEC_API)+1:]))
            except ValueError:return self.emit(400,'Invalid spec name.')
            except OSError:return self.emit(404,'Spec not found.')
            return self.emit(200,text,'application/json; charset=utf-8',headers={'X-Modified-Ms':str(mod)})
        return self.emit(404,'Not found')
    # V2.24 handoff: the builder sends finished proofs to the library and asks about them.
    # Proofs go on hold in <proof root>/_Proofs_On_Hold; only an administrator can publish them.
    LIBRARY_API='/label-spec/api/library'
    JOBS_API='/label-spec/api/jobs'
    def handoff_get(self,u):
        import proof_handoff as ph
        from urllib.parse import unquote
        if not self.server.proof_handoff:return self.emit(404,'Sending proofs to the library is turned off on this host.')
        try:lib,_=self.server.cache.snapshot()
        except Exception:return self.emit(503,'Registry unavailable.')
        root=self.server.cache.root
        if u.path==self.LIBRARY_API:
            q=parse_qs(u.query,max_num_fields=4);v=lambda k:q.get(k,[''])[0][:200]
            return self.emit(200,json.dumps({'proofs':ph.library_matches(lib,v('item'),v('customer'))}),'application/json')
        if u.path.startswith(self.LIBRARY_API+'/'):
            pid=unquote(u.path[len(self.LIBRARY_API)+1:]).upper()
            if not ID_RE.fullmatch(pid):return self.emit(400,'Invalid Proof ID.')
            try:return self.emit(200,json.dumps(ph.record_details(lib,root,pid)),'application/json')
            except LookupError as exc:return self.emit(404,str(exc))
        if u.path.startswith(self.JOBS_API+'/'):
            pid=unquote(u.path[len(self.JOBS_API)+1:]).upper()
            try:return self.emit(200,json.dumps(ph.public_status(ph.get(root,pid))),'application/json')
            except LookupError:return self.emit(404,'No proof job with that Proof ID.')
            except (ValueError,OSError):return self.emit(400,'Invalid Proof ID.')
        return self.emit(404,'Not found')
    def handoff_post(self):
        """Builder sends a proof: fill the template, put it on hold, return the job and the PDF."""
        import proof_handoff as ph,label_specs as ls,base64,binascii
        if not self.server.proof_handoff:return self.emit(404,'Sending proofs to the library is turned off on this host.')
        host=self.headers.get('Host','');origin=self.headers.get('Origin','')
        if not host or origin not in ('http://'+host,'https://'+host):return self.emit(403,'Invalid request origin.')
        if not ls.TEMPLATE.is_file():return self.emit(404,'Proof Template is not installed on this host.')
        try:
            length=int(self.headers.get('Content-Length','0'))
            if self.headers.get_content_type()!='application/json' or not 0<length<=5*1024*1024:return self.emit(400,'Send the proof as JSON.')
            data=json.loads(self.rfile.read(length).decode('utf-8'))
            if not isinstance(data,dict) or not isinstance(data.get('fields'),dict):raise ValueError('Send the proof fields as an object.')
            png=data.get('label_png') or ''
            try:png=base64.b64decode(png.split(',',1)[-1],validate=True) if isinstance(png,str) and png else b''
            except (binascii.Error,ValueError):raise ValueError('Label preview is not valid base64.')
            spec=str(data.get('spec_name') or '')
            if spec:
                try:spec=ls.safe_name(spec)
                except ValueError:spec=''
            job,pdf=ph.submit(self.server.cache.book,self.server.cache.root,data['fields'],job_id=str(data.get('job') or '')[:24],
                              spec_name=spec,epc_hex=str(data.get('epc_hex') or ''),label_png=png,sender=self.client_address[0],
                              confirm_other=data.get('confirm_supersede') is True)
        except ph.ConfirmSupersede as exc:return self.emit(409,json.dumps({'error':str(exc),'confirm':'supersede','replaces':exc.old.id,'old_item':exc.old.item}),'application/json')
        except (ValueError,UnicodeDecodeError) as exc:return self.emit(400,str(exc) or 'Invalid proof.')
        except OSError:return self.emit(503,'Could not write to the proofs on hold folder.')
        except Exception:return self.emit(500,'Could not make the proof.')
        if self.server.management:self.server.management.wake.set()
        body={'job':ph.public_status(job),'pdf':base64.b64encode(pdf).decode('ascii'),'file':f"{job['customer']} - {job['id']} proof.pdf"}
        return self.emit(200,json.dumps(body),'application/json')
    def label_spec_write(self,method):
        import label_specs as ls
        from urllib.parse import unquote
        u=urlsplit(self.path)
        if not u.path.startswith(self.SPEC_API+'/'):return self.emit(405,'Read-only host. Use administrator desktop to publish.')
        if not self.server.label_specs:return self.emit(404,'Shared label specs are turned off on this host.')
        # Same-origin only: browsers always send Origin on PUT/DELETE, and JSON bodies force a CORS preflight we never answer.
        host=self.headers.get('Host','');origin=self.headers.get('Origin','')
        if not host or origin not in ('http://'+host,'https://'+host):return self.emit(403,'Invalid request origin.')
        name=unquote(u.path[len(self.SPEC_API)+1:]);root=self.server.cache.root
        try:
            if method=='DELETE':
                ls.delete_spec(root,name);return self.emit(200,json.dumps({'deleted':name}),'application/json')
            length=int(self.headers.get('Content-Length','0'))
            if self.headers.get_content_type()!='application/json' or not 0<length<=ls.MAX_SPEC:return self.emit(400,'Send the spec as JSON under 1 MB.')
            mod=ls.save_spec(root,name,self.rfile.read(length))
            return self.emit(200,json.dumps({'name':name,'mod':mod}),'application/json')
        except FileNotFoundError:return self.emit(404,'Spec not found.')
        except ValueError as exc:return self.emit(400,str(exc))
        except OSError:return self.emit(503,'Could not write to the Label Specs folder.')
    def proof_template_post(self):
        """Fill the Proof Template from the builder. Read-only: nothing is saved on the host."""
        import label_specs as ls
        host=self.headers.get('Host','');origin=self.headers.get('Origin','')
        if not host or origin not in ('http://'+host,'https://'+host):return self.emit(403,'Invalid request origin.')
        if not ls.TEMPLATE.is_file():return self.emit(404,'Proof Template is not installed on this host.')
        try:
            length=int(self.headers.get('Content-Length','0'))
            if self.headers.get_content_type()!='application/json' or not 0<length<=5*1024*1024:return self.emit(400,'Send the template fields as JSON.')
            data=json.loads(self.rfile.read(length).decode('utf-8'))
            if not isinstance(data,dict):raise ValueError('Send the template fields as an object.')
            png=data.get('label_png') or ''
            import base64,binascii
            try:png=base64.b64decode(png.split(',',1)[-1],validate=True) if isinstance(png,str) and png else b''
            except (binascii.Error,ValueError):raise ValueError('Label preview is not valid base64.')
            pdf,_=ls.fill_template(data.get('fields'),epc_hex=str(data.get('epc_hex') or ''),label_png=png)
        except (ValueError,UnicodeDecodeError) as exc:return self.emit(400,str(exc) or 'Invalid template fields.')
        except Exception:return self.emit(500,'Could not fill the Proof Template.')
        return self.emit(200,pdf,'application/pdf',headers={'Content-Disposition':'attachment; filename="Proof_Template_filled.pdf"'})
    def do_PUT(self):
        try:return self.label_spec_write('PUT')
        except (BrokenPipeError,ConnectionResetError,TimeoutError):return
    def do_DELETE(self):
        try:return self.label_spec_write('DELETE')
        except (BrokenPipeError,ConnectionResetError,TimeoutError):return
    def management_html(self,status,body,headers=None):
        return self.emit(status,body,'text/html; charset=utf-8',headers=headers)
    def management_origin(self):
        scheme='https' if self.server.management.secure else 'http'
        host,port=self.server.server_address[:2]
        return f'{scheme}://{host}' if (scheme,port) in (('https',443),('http',80)) else f'{scheme}://{host}:{port}'
    def manage_get(self,u):
        from hosted_management import login_page,queue_page,review_page,shell
        m=self.server.management
        if not m:return self.emit(404,'Management is disabled on this host.')
        if self.headers.get('Host')!=self.management_origin().split('://',1)[1]:return self.emit(403,'Use the configured host address.')
        token,session=m.session(self,touch=u.path not in ('/manage/status','/manage/api/summary'))
        if u.path=='/manage/api/summary':
            if not session:return self.emit(401,'Sign in first.')
            return self.emit(200,json.dumps(__import__('workspace').summary(m)),'application/json')
        if u.path.startswith('/manage/api/'):return self.manage_api_get(m,session,u)
        if u.path=='/manage/status':
            if not session:return self.emit(401,'Sign in first.')
            with m.lock:return self.emit(200,json.dumps({'revision':m.queue_revision,'last':m.last_scan}),'application/json')
        if not session:return self.management_html(200,login_page())
        try:
            if u.path=='/manage':
                opts=parse_qs(u.query,max_num_fields=2);page_text=opts.get('page',['1'])[0]
                return self.management_html(200,queue_page(m,session,query=opts.get('q',[''])[0][:200],page=int(page_text) if page_text.isdigit() and len(page_text)<8 else 1))
            if u.path in ('/manage/customer-control','/manage/customer-control.csv','/manage/customer-history.csv'):
                from customer_control import read_state,rows,web_page,export_csv,history_csv,filtered,SCOPES
                lib,_=m.cache.snapshot();state=read_state(m.cache.book)
                if u.path=='/manage/customer-history.csv':return self.emit(200,history_csv(state),'text/csv; charset=utf-8',headers={'Content-Disposition':'attachment; filename=Customer_Followup_History.csv'})
                if u.path.endswith('.csv'):
                    opts=parse_qs(u.query,max_num_fields=3);scope=opts.get('scope',['all'])[0];q=opts.get('q',[''])[0][:200]
                    if scope not in SCOPES:scope='all'
                    return self.emit(200,export_csv(filtered(rows(lib,state),q,scope)),'text/csv; charset=utf-8',headers={'Content-Disposition':'attachment; filename=Customer_Proof_Actions.csv'})
                opts=parse_qs(u.query,max_num_fields=5);scope=opts.get('scope',['actions'])[0];q=opts.get('q',[''])[0][:200];selected=opts.get('selected',[''])[0][:150];pg=opts.get('page',['1'])[0]
                if scope not in SCOPES:scope='actions'
                return self.management_html(200,web_page(lib,state,session['csrf'],q,scope,selected,int(pg) if pg.isdigit() and len(pg)<7 else 1))
            if u.path=='/manage/coverage.csv':
                from coverage_audit import csv_text,inventory_rows
                lib,_=m.cache.snapshot();return self.emit(200,csv_text(inventory_rows(lib,m.cache.root)), 'text/csv; charset=utf-8',headers={'Content-Disposition':'attachment; filename=Current_Proof_Actions.csv'})
            if u.path=='/manage/age-report.csv':
                lib,_=m.cache.snapshot()
                return self.emit(200,csv_report(lib.records),'text/csv; charset=utf-8',headers={'Content-Disposition':'attachment; filename=Artwork_Age_Review.csv'})
            if u.path=='/manage/holding':
                from hosted_management import holding_page
                return self.management_html(200,holding_page(m,session))
            if u.path=='/manage/holding/pdf':
                import proof_handoff as ph
                pid=parse_qs(u.query,max_num_fields=2).get('id',[''])[0]
                job=ph.get(m.cache.root,pid)
                data=ph.proof_path(m.cache.root,job['id']).read_bytes()
                if len(data)>MAX_PDF:return self.emit(413,'PDF exceeds browser host limit.')
                return self.emit(200,data,'application/pdf',pdf=True)
            candidate=parse_qs(u.query,max_num_fields=2).get('t',[''])[0]
            if u.path=='/manage/review':
                with m.lock:values=dict(session.get('drafts',{}).get(candidate,{}))
                return self.management_html(200,review_page(m,session,candidate,values=values))
            if u.path=='/manage/pdf':
                c=m.candidate(candidate);path=Path(c.path).resolve();path.relative_to(m.cache.root.resolve())
                with path.open('rb') as f:data=f.read(MAX_PDF+1)
                if len(data)>MAX_PDF:return self.emit(413,'PDF exceeds browser host limit.')
                if not data.startswith(b'%PDF-') or hashlib.sha256(data).hexdigest()!=c.sha:return self.emit(409,'PDF changed; scan again.')
                return self.emit(200,data,'application/pdf',pdf=True)
            return self.emit(404,'Not found')
        except (ValueError,OSError,LookupError) as exc:return self.management_html(409,shell('<p>Pending proof unavailable. Refresh the queue.</p><a href="/manage">Back to queue</a>'))
    def do_POST(self):
        from hosted_management import MAX_BODY,login_page,queue_page,confirmation_page,shell,E
        import secrets,hmac
        m=self.server.management
        if self.path=='/label-spec/proof-template.pdf':
            try:return self.proof_template_post()
            except (BrokenPipeError,ConnectionResetError,TimeoutError):return
        if self.path==self.JOBS_API:
            try:return self.handoff_post()
            except (BrokenPipeError,ConnectionResetError,TimeoutError):return
        if not m or not self.path.startswith('/manage/'):return self.emit(405,'Read-only host. Use administrator desktop to publish.')
        if self.path.startswith('/manage/api/'):
            try:return self.manage_api_post(m)
            except (BrokenPipeError,ConnectionResetError,TimeoutError):return
        if self.headers.get('Host')!=self.management_origin().split('://',1)[1] or self.headers.get('Origin')!=self.management_origin():return self.emit(403,'Invalid request origin.')
        try:
            length=int(self.headers.get('Content-Length','0'))
            if not 0<length<=MAX_BODY or self.headers.get_content_type()!='application/x-www-form-urlencoded':return self.emit(400,'Invalid form.')
            data={k:v[0] for k,v in parse_qs(self.rfile.read(length).decode('utf-8'),keep_blank_values=True,max_num_fields=16).items()}
            if self.path=='/manage/login':
                token=m.login(data.get('password',''))
                if not token:return self.management_html(401,login_page('Sign-in failed or temporarily limited. Retry in one minute.'))
                return self.emit(303,'Signed in',headers={'Location':'/manage','Set-Cookie':m.cookie(token)})
            token,session=m.session(self)
            if not session:return self.emit(401,'Sign in first.')
            if not hmac.compare_digest(session['csrf'],data.get('csrf','')):return self.emit(403,'Invalid form token.')
            if self.path=='/manage/logout':
                with m.lock:m.sessions.pop(token,None)
                return self.emit(303,'Signed out',headers={'Location':'/manage','Set-Cookie':m.cookie('',True)})
            if self.path.startswith('/manage/control/'):
                from customer_control import add_items,item_record,save_followup,remove_item,read_state,web_page
                from customer_policy import record_existing_approval
                if self.path=='/manage/control/item':
                    add_items(m.cache.book,data.get('revision',''),[item_record(data.get('customer'),data.get('item'),data.get('size'))]);message='Active item saved. No proof was published.'
                elif self.path=='/manage/control/followup':
                    save_followup(m.cache.book,data.get('revision',''),data.get('key',''),data.get('status',''),data.get('owner',''),data.get('next_date',''),data.get('note',''));message='Follow-up saved.'
                elif self.path=='/manage/control/remove':
                    if data.get('confirmed')!='yes':return self.emit(400,'Confirm removal from active tracking only.')
                    remove_item(m.cache.book,data.get('revision',''),data.get('key',''));message='Active item tracking removed. Proofs and workbook unchanged.'
                elif self.path=='/manage/control/approval':
                    if data.get('confirmed')!='yes':return self.emit(400,'Confirm the exact artwork and evidence first.')
                    record_existing_approval(m.cache.book,m.cache.root,data.get('pid',''),data.get('sha',''),data.get('approval_date',''),data.get('approval_reference',''));m.cache.invalidate();message='Existing approval documented. PDF and modification date unchanged.'
                else:return self.emit(404,'Not found')
                lib,_=m.cache.snapshot();return self.management_html(200,web_page(lib,read_state(m.cache.book),session['csrf'],message=message))
            if self.path in ('/manage/holding/release','/manage/holding/cancel'):
                from hosted_management import holding_page
                pid=data.get('id','')
                try:
                    if self.path.endswith('/cancel'):
                        __import__('proof_handoff').cancel(m.cache.root,pid,data.get('reason',''),by='Proof Management')
                        return self.management_html(200,holding_page(m,session,f'{pid} taken off hold. Its files stay in the proofs on hold folder.'))
                    if data.get('confirmed')!='yes':raise ValueError('Tick the box to confirm the customer approved this exact proof.')
                    job,notes=m.release(pid,approval_date=data.get('approval_date',''),approval_reference=data.get('approval_reference',''),
                                        approved_by=data.get('approved_by',''),confirmed=True,by='Proof Management')
                except (ValueError,OSError,RuntimeError,LookupError,PermissionError) as exc:
                    return self.management_html(409,holding_page(m,session,error=f'{pid}: {exc}'))
                rep=job['published'].get('replaced')
                return self.management_html(200,holding_page(m,session,f'Published {pid}'+(f', replacing {rep} (old PDF archived)' if rep else ' as a new item')+'. QA can use it now. '+' '.join(notes)))
            if self.path=='/manage/recovery':return self.emit(410,'Historical recovery is disabled. Removed duplicates remain excluded.')
            if self.path=='/manage/scan':m.wake.set();return self.management_html(200,queue_page(m,session,'Check requested. Refresh the queue shortly.'))
            if self.path=='/manage/preview':
                candidate=data.get('token','')
                m.candidate(candidate)
                with m.lock:
                    drafts=session.setdefault('drafts',{})
                    drafts[candidate]={k:data.get(k,'')[:500] for k in ('customer','item','size','classification','description')}
                    while len(drafts)>32:drafts.pop(next(iter(drafts)))
                try:c,old=m.plan(candidate,data)
                except ValueError as exc:
                    from hosted_management import review_page
                    return self.management_html(409,review_page(m,session,data.get('token',''),values=data,error=str(exc)))
                with m.lock:
                    session['plan']=(data['token'],c,old);session['plan_nonce']=secrets.token_urlsafe(24)
                    body=confirmation_page(session,session['plan'])
                return self.management_html(200,body)
            if self.path=='/manage/publish':
                with m.lock:
                    plan=session.get('plan')
                    if not plan or not hmac.compare_digest(session.get('plan_nonce',''),data.get('plan','')):return self.emit(409,'Review publication again.')
                    session['plan']=None
                candidate,c,old=plan;choice=data.get('choice','')
                def retry(message,status=409):
                    # Retain the entered evidence and choice, but require a new explicit confirmation.
                    # A retry always reruns the live candidate, matching-record and file checks.
                    with m.lock:
                        if session.get('plan') is not None or session.get('plan_nonce')!=data.get('plan'):
                            return self.emit(409,'A newer review is open. Return to the queue.')
                        session['plan']=plan;session['plan_nonce']=secrets.token_urlsafe(24)
                        body=confirmation_page(session,plan,values=data,error=message)
                    return self.management_html(status,body)
                if data.get('artwork_confirmed')!='yes':return retry('Confirm customer approval for this exact new proof before publishing.',400)
                from customer_policy import validate_approval
                from dataclasses import replace
                try:
                    approved_on,evidence=validate_approval(data.get('approval_date',''),data.get('approval_reference',''),c.date)
                    c=replace(c,approval_date=approved_on,approval_reference=evidence)
                    if choice=='keep':previous=None
                    elif choice.isdigit() and len(choice)<8 and int(choice)<len(old):previous=old[int(choice)]
                    else:return retry('Select a publication action.',400)
                    from new_proof_scanner import replacement_matches
                    if replacement_matches(load_library(m.cache.book),c)!=old:raise ValueError('Existing matching proofs changed; review again.')
                    backup,notes=m.commit(candidate,c,previous,old)
                except (ValueError,OSError,RuntimeError) as exc:
                    return retry(str(exc))
                with m.lock:session.get('drafts',{}).pop(candidate,None)
                return self.management_html(200,queue_page(m,session,'Published '+c.id+'. '+(' '.join(notes))))
            return self.emit(404,'Not found')
        except (BrokenPipeError,ConnectionResetError,TimeoutError):return
        except Exception as exc:
            return self.management_html(409,shell('<h2>Publication not confirmed</h2><p class="banner">'+E(str(exc))+'</p><a href="/manage">Return to queue and review</a>'))

def check_listener(address,port,secure=False):
    """Direct local HTTP readiness test, not a remote firewall or TLS-trust test."""
    if secure:
        conn=http.client.HTTPSConnection(str(address),port,timeout=8,context=ssl._create_unverified_context())
    else:conn=http.client.HTTPConnection(str(address),port,timeout=8)
    try:
        conn.request('GET','/revision');result=conn.getresponse();data=json.loads(result.read())
        if result.status!=200 or 'revision' not in data:raise RuntimeError('Host readiness check failed')
    finally:conn.close()

def main():
    p=argparse.ArgumentParser();p.add_argument('--config',default=str(CONFIG));p.add_argument('--host-only',action='store_true');p.add_argument('--open-browser',action='store_true');a=p.parse_args()
    from bundled_runtime import bootstrap
    print('Bundled packages:',bootstrap(),flush=True)
    import version;version.record_start('hosted server');print('Proof Library',version.LABEL,'started',version.STARTED,flush=True)
    address,port,allowed,root,book,cert,key=settings(a.config)
    if not root.is_dir():raise FileNotFoundError('Proof root unavailable: '+str(root))
    cache=RegistryCache(book,root);lib,_=cache.snapshot()
    info=inspect(root,book)
    print(report(info),flush=True)
    if info['sample']:raise ValueError('Shared host cannot use the bundled offline sample.')
    if info['missing'] or info['not_reviewed']:
        print('WARNING: configured registry differs from the completed snapshot. Check source and review status.',flush=True)
        if not a.host_only:
            import tkinter as tk
            from tkinter import messagebox
            dialog=tk.Tk();dialog.withdraw()
            try: proceed=messagebox.askyesno('Check shared registry',report(info)+'\n\nStart host with this registry anyway?',parent=dialog)
            finally:dialog.destroy()
            if not proceed:return
    from hosted_management import Management,access_settings
    cfg=json.loads(Path(a.config).read_text(encoding='utf-8-sig'))
    mode=access_settings(cfg,address)
    from hosted_management import temporary_login
    management=Management(cache,cfg.get('management_password'),secure=bool(cert),temporary=temporary_login(cfg)) if mode=='management' else None
    server=Server((str(address),port),cache,allowed,management)
    # Set "label_specs_shared": false in Host_Configuration.json to keep the host fully read-only.
    server.label_specs=cfg.get('label_specs_shared',True) is not False
    # Set "proof_handoff": false to stop the builder sending proofs to <proof root>\_Proofs_On_Hold.
    server.proof_handoff=cfg.get('proof_handoff',True) is not False
    # V2.25: "/" is the one-page workspace. Set "home_page": "classic" to keep the old QA search at "/".
    server.home='classic' if cfg.get('home_page')=='classic' else 'workspace'
    if cert:
        context=ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER);context.minimum_version=ssl.TLSVersion.TLSv1_2;context.load_cert_chain(cert,key);server.tls_context=context
    url=f'{"https" if cert else "http"}://{address}:{port}/'
    print(f'Proof Library workspace: {url} | {len(lib.records)} master records | {mode}',flush=True)
    print(f'Classic QA search: {url}search',flush=True)
    print(f'Label Spec Builder: {url}label-spec | shared specs '+(f'saved in {root / "_Label_Specs"}' if server.label_specs else 'turned off'),flush=True)
    print('Proofs sent from the builder: '+(f'held in {root / "_Proofs_On_Hold"} until approved' if server.proof_handoff else 'turned off'),flush=True)
    worker=threading.Thread(target=server.serve_forever,daemon=True);worker.start()
    try:
        check_listener(address,port,bool(cert))
        print('PASS: direct HTTP readiness on configured host address. Remote firewall/routing still require second-PC test.',flush=True)
        if management:management.start()
        if a.open_browser:webbrowser.open(url)
        if a.host_only:
            while worker.is_alive():time.sleep(1)
        else:
            from proof_lookup import launch_gui
            launch_gui(str(book),str(root),allow_publish=not bool(management),automatic=not bool(management),source_locked=True,host_url=url)
    except KeyboardInterrupt:pass
    finally:
        server.shutdown()
        if management:management.close()
        server.server_close()
if __name__=='__main__':main()

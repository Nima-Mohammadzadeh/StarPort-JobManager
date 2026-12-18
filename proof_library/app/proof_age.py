"""Read-only artwork age screening. Modification date is not approval date."""
from datetime import date, datetime
import csv, io, re

AGE_LABELS={'':'All ages','due':'2+ years — review due','current':'Under 2 years','unknown':'Date needs verification'}

def parse_date(value):
    s=str(value or '').strip()
    try:
        if re.fullmatch(r'\d{4}-\d{2}-\d{2}',s): return date.fromisoformat(s)
        if re.fullmatch(r'\d{4}-\d{2}-\d{2}[ T]\d{2}:\d{2}:\d{2}(?:\.\d+)?',s): return datetime.fromisoformat(s).date()
        if re.fullmatch(r'\d{1,2}/\d{1,2}/\d{4}',s): return datetime.strptime(s,'%m/%d/%Y').date()
    except ValueError: pass
    return None

def anniversary(d):
    try: return d.replace(year=d.year+2)
    except ValueError: return d.replace(year=d.year+2,day=28)

def age_status(value, today=None):
    today=today or date.today(); d=parse_date(value)
    if not d or d>today: return 'unknown'
    return 'due' if d.year<=today.year-2 and anniversary(d)<=today else 'current'

def age_label(value,today=None):return AGE_LABELS[age_status(value,today)]

def counts(records,today=None):
    today=today or date.today(); result=dict(due=0,current=0,unknown=0)
    for p in records:
        if p.status.strip().casefold()=='reviewed':result[age_status(p.date,today)]+=1
    return result

def csv_report(records,today=None):
    """Reviewed master only; never mark a record approved or modify its data."""
    today=today or date.today(); buf=io.StringIO(newline=''); w=csv.writer(buf)
    w.writerow(['Customer','UPC / Item Number','Label Size','Type','Proof ID','Date Last Modified','Review Due Date','Artwork Age Status','Report Date'])
    def safe(v):
        s=str(v or '');return "'"+s if s.lstrip().startswith(('=','+','-','@')) or s.startswith(('\t','\r','\n')) else s
    for p in sorted(records,key=lambda p:(p.customer.casefold(),parse_date(p.date) or date.max,p.id)):
        status=age_status(p.date,today)
        if p.status.strip().casefold()!='reviewed' or status=='current':continue
        d=parse_date(p.date)
        w.writerow([safe(v) for v in (p.customer,p.item,p.size,p.classification,p.id,p.date,anniversary(d).isoformat() if status=='due' else '',AGE_LABELS[status],today.isoformat())])
    return buf.getvalue().encode('utf-8-sig')


def renewal_warning(value,today=None):
    status=age_status(value,today)
    if status=='due':return 'Artwork renewal required — send a new proof for customer approval before encoding, including reorders.'
    if status=='unknown':return 'Date needs verification — confirm the proof date and customer approval before encoding.'
    return 'Within two-year review window; confirm customer approval and specifications.'

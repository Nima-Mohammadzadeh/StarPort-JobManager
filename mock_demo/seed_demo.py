"""Seeds the demo database through the app's own API (test client), so the data is realistic.
A call the app refuses is printed as FAILED, and the script then ends with an error so it can't go unnoticed."""
import json
import datetime
import io
import os
import sys

site = sys.argv[1]
sys.path.insert(0, site)
import app as A  # noqa: E402  (reads the sandbox config.ini next to it)

A.validate_and_prepare()
A.init_db(create=True)
A.serial_startup()
c = A.app.test_client()
failed = []


def check(url, r, bad=False):
    if r.status_code >= 400 or bad:
        failed.append(url)
        print("FAILED", url, r.status_code, r.get_json())
    return r.get_json()


def post(url, body, **kw):
    return check(url, c.post(url, json=body, **kw))


JOBS = [  # customer, title, ticket, upc, qty, lpr, size, inlay, due
    ("Acme Apparel", "Care label woven", "40121", "012345678905", 5000, 500, '1" x 2"', "Dogbone", "10/31/26"),
    ("Northwind Retail", "Hang tag RFID", "40133", "036000291452", 12000, 1000, '2" x 3"', "Monza R6", "11/03/26"),
    ("Contoso Footwear", "Shoe box label", "40140", "042100005264", 3000, 500, '4" x 2"', "Dogbone", "11/05/26"),
    ("Fabrikam Goods", "Size sticker", "40152", "012345678905", 1500, 500, '1" x 1"', "Monza 4QT", "11/07/26"),
    ("Tailspin Outdoor", "Price tag", "40161", "049000028911", 800, 400, '2" x 1"', "Dogbone", "11/10/26"),
]
ids = []
for cust, title, tk, upc, qty, lpr, size, inlay, due in JOBS:
    r = post("/api/jobs", {"customer": cust, "title": title, "job_ticket": tk, "upc": upc, "quantity": qty,
                           "lpr": lpr, "label_size": size, "inlay_type": inlay, "due_date": due,
                           "notes": "Ship partials daily." if tk == "40133" else "",
                           "po_number": "88213" if tk == "40133" else "", "created_by": "Sam"})      # enter 40133 again to be asked about it
    ids.append((r.get("job") or {}).get("id") or r.get("id"))
    print("created", tk, r.get("job", r).get("job_number") if isinstance(r.get("job", r), dict) else r)

# A special job with no UPC.
r = post("/api/jobs", {"job_type": "special", "customer": "Initech", "title": "Sample run", "job_ticket": "40170",
                       "quantity": 600, "lpr": 200, "label_size": '3" x 3"'})
ids.append((r.get("job") or {}).get("id") or r.get("id"))


# Special jobs with a customer data sheet (CDO sequential, GO2 random EPC): "Add data" works on these too.
for cust, sheet, tk in (("CDO", "cdo_seq", "40180"), ("GO2", "go2_rand", "40181")):
    r = post("/api/jobs", {"job_type": "special", "customer": cust, "title": f"{cust} tags", "job_ticket": tk,
                           "data_sheet": sheet, "quantity": 1500, "lpr": 500, "label_size": '2" x 1"'})
    ids.append((r.get("job") or {}).get("id") or r.get("id"))


def ready(j, skip=()):
    """Close the Ready to run checklist, except the lines in skip."""
    d = c.get(f"/api/jobs/{j}").get_json()
    lines = d["job"]["ready"]["lines"]
    if not next(l for l in lines if l["key"] == "layout")["done"]:
        c.patch(f"/api/jobs/{j}", json={"inlay_type": "Dogbone", "ribbon": "R110"})
    for l in lines:
        if not l["done"] and l["key"] != "layout" and l["key"] not in skip:
            post(f"/api/jobs/{j}/ready", {"line": l["key"], "answer": "Priya" if l.get("second") else d["rolls"][0]["epc_start"][-5:] if l["input"] else (l["options"] or [None])[-1], "done": True, "operator": "Dana"})


CHECKED = {"skip": "Already checked"}        # what a person sends when the ribbon and first tag were not checked in the app


def roll(j, n, status, who, note=""):
    post(f"/api/jobs/{j}/rolls/{n}", {"status": status, "operator": who, "note": note, "checks": CHECKED})


def note(j, body, who, rn=None, imp=False):
    post(f"/api/jobs/{j}/notes", {"body": body, "author": who, "roll_number": rn, "important": imp})


def status(j, s):
    if s == "In Progress":
        ready(j)
    c.patch(f"/api/jobs/{j}", json={"status": s, "operator": "Dana"})


def hold(j, reason, waiting_on, note=""):
    c.patch(f"/api/jobs/{j}", json={"status": "On Hold", "operator": "Dana",
                                    "hold": {"reason": reason, "waiting_on": waiting_on, "note": note}})


# Job 1: in progress, mixed roll states.
a = ids[0]
status(a, "In Progress")
for n in (1, 2, 3):
    roll(a, n, "complete", "Sam")
roll(a, 4, "running", "Priya", "Stopped at label 180, printer jam")
note(a, "Inlay supplier changed lot mid-job. Keep lots separate.", "Dana", imp=True)
note(a, "Jam cleared, resumed after lunch.", "Priya", rn=4)

# Job 2: in progress, 12 rolls so the list scrolls.
b = ids[1]
status(b, "In Progress")
for n in range(1, 9):
    roll(b, n, "complete", "Sam" if n < 6 else "Priya")
roll(b, 9, "running", "Sam")
roll(b, 10, "running", "Priya")
note(b, "Customer wants first and last tag of each roll photographed.", "Dana", imp=True)

def printer(j, n, name, who, loaded=None):
    post(f"/api/jobs/{j}/rolls/{n}/printer", {"printer": name, "operator": who, "loaded": loaded, "checks": CHECKED})


# Questions on jobs: two open, one answered.
post(f"/api/jobs/{b}/questions", {"to": "Sam", "body": "Is the gold ribbon right for this one?", "who": "Dana"})
post(f"/api/jobs/{a}/questions", {"to": "Dana", "body": "Which lot number goes on the box for roll 4?", "who": "Priya", "roll_number": 4})
post(f"/api/jobs/{ids[2]}/questions", {"to": "Sam", "body": "Is the chip 128 bit?", "who": "Dana"})
post(f"/api/questions/{c.get(f'/api/jobs/{ids[2]}').get_json()['questions'][0]['id']}/answer", {"answer": "Yes, 128 bit.", "who": "Sam"})

# The names and printers Roll tracking offers.
post("/api/settings", {"encoders": "Sam\nPriya\nDana", "printers": "P1\nP2\nP3\nP4\nP5"})

# Who do I ask? (made-up people). No night scheduler and no printer support, to show how a gap looks.
for role, name, shift, phone, email in [
        ("lead", "Dana", "day", "ext. 101", ""), ("lead", "Lee", "night", "ext. 102", ""),
        ("supervisor", "Morgan", "both", "ext. 110", "morgan@example.com"), ("engineer", "Robin", "day", "", "robin@example.com"),
        ("graphics", "Casey", "day", "ext. 120", "casey@example.com"), ("service", "Customer Service desk", "both", "", "service@example.com"),
        ("scheduler", "Jamie", "day", "ext. 130", "jamie@example.com"), ("quality_tech", "Taylor", "both", "ext. 140", "taylor@example.com"),
        ("quality_manager", "Alex", "day", "ext. 141", "alex@example.com")]:
    post("/api/who-ask/people", {"now": {"role": role, "name": name, "shift": shift, "phone": phone, "email": email}})

# Running rolls are on printers (an encoder picks one when loading a roll).
printer(a, 4, "P1", "Priya")
printer(b, 9, "P2", "Sam")
printer(b, 10, "P3", "Priya")

# Rolls stopped partway and resumed, so Tools > Why rolls stopped has something to show.
for n, why, bad, who in ((9, "Ribbon ran out", None, "Sam"), (10, "Label jam", 12, "Priya"), (9, "Label jam", 4, "Sam"), (10, "Bad tags", 30, "Priya")):
    post(f"/api/jobs/{b}/rolls/{n}", {"status": "paused", "operator": who, "reason": why, "damaged": bad})
    roll(b, n, "running", who)

# Printer problems: one the operator fixed, and one that waits for the Encoding Lead.
def problem(n, **more):
    return post(f"/api/jobs/{b}/rolls/{n}/problem", {"operator": "Sam", **more})["problems"][0]["id"]
p = problem(9, do="check", id=None, fault="faint", step=0)
problem(9, do="fixed", id=p, fix="The ribbon was creased. Loaded it again.")
p = problem(10, do="check", id=None, fault="void", step=0, message="RFID MAX RETRY")
problem(10, do="lead", id=p, fault="void", step=1, message="RFID MAX RETRY", damaged=8)

# Job 3: on hold. Job 4: all rolls done (shows the Mark complete prompt). Job 5, 6: queued.
status(ids[2], "In Progress"); roll(ids[2], 1, "complete", "Sam"); hold(ids[2], "Proof", "Dana", "New artwork approval")
note(ids[2], "Waiting on new artwork approval.", "Dana", imp=True)
status(ids[3], "In Progress")
for n in (1, 2, 3):
    roll(ids[3], n, "complete", "Priya")
# The quality problem log: one open with its follow-up due, one nobody follows up, one fixed on a finished job.
for body in (
        {"job_id": b, "what": "Barcode too light to scan", "rolls": "4-6", "cause": "Darkness was set for the old ribbon",
         "next_time": "Check darkness first", "owner": "Sam", "follow_up_by": datetime.date.today().isoformat()},
        {"job_id": a, "what": "Two labels feed at once after a ribbon change", "rolls": "3"},
        {"job_id": ids[3], "what": "Inlay on the wrong side", "rolls": "1", "cause": "Roll loaded face out", "status": "fixed",
         "fix": "Roll 1 scrapped and run again with new serials", "next_time": "Look at the inlay side before roll 1", "owner": "Priya"}):
    post("/api/problems", {**body, "operator": "Dana"})
# Big jobs for Roll tracking's nested groups: 240 rolls over two database files (roll 121 crosses them), and 230 in one file.
for title, tk, upc, qty, qdb, done in (("Shelf label, two files", "40190", "070847811169", 48000, 24100, 112),
                                       ("Carton label, one file", "40191", "078742013459", 46000, None, 34)):
    r = post("/api/jobs", {"customer": "Globex Sportswear", "title": title, "job_ticket": tk, "upc": upc, "quantity": qty,
                           "lpr": 200, "qty_db": qdb, "label_size": '2" x 1"', "inlay_type": "Dogbone"})
    big = (r.get("job") or {}).get("id") or r.get("id")
    status(big, "In Progress")
    post(f"/api/jobs/{big}/rolls/done-through", {"roll_number": done, "operator": "Sam"})
    printer(big, done + 1, "P4" if qdb else "P1", "Priya", "0:1" if qdb else None)
# Which database to load: files of 2,000 and rolls of 600, so roll 4 runs over from DB1 into DB2.
r = post("/api/jobs", {"customer": "Umbrella Pharma", "title": "Bottle label, two files", "job_ticket": "40199", "upc": "036000291452",
                       "quantity": 4000, "lpr": 600, "qty_db": 2000, "label_size": '2" x 1"', "inlay_type": "Dogbone"})
two = (r.get("job") or {}).get("id") or r.get("id")
status(two, "In Progress")
post(f"/api/jobs/{two}/rolls/done-through", {"roll_number": 2, "operator": "Sam"})
printer(two, 3, "P5", "Sam", "0:1")
# Printer line-up: what comes next on three of the printers.
for j, rolls, name in ((a, (5, 6), "P1"), (big, (40, 41, 42), "P1"), (b, (11, 12), "P2"), (ids[4], (1,), "P2"), (a, (7,), "P3")):
    post("/api/lineup", {"rolls": [{"job_id": j, "roll_number": n} for n in rolls], "printer": name})
# Printer cleaning: due on P1, close on P2, just done on P3.
post("/api/settings", {"clean_every": 1000})
for name, nums in (("P1", range(43, 49)), ("P2", range(49, 53))):
    for n in nums:
        printer(big, n, name, "Sam"); roll(big, n, "complete", "Sam")
post("/api/printers/cleaned", {"printer": "P3", "operator": "Priya", "last": None})
# Two data files, and DB2 was opened and saved in Excel: starting roll 4 asks about it.
r = post("/api/jobs", {"customer": "Northwind Retail", "title": "Shelf strip, changed file", "job_ticket": "40198", "upc": "036000291452", "quantity": 6000,
                       "lpr": 1000, "qty_db": 3000, "label_size": '2" x 1"', "inlay_type": "Dogbone"})
strip = r["job"]["id"]
status(strip, "In Progress")
for n in (1, 2, 3):
    roll(strip, n, "complete", "Sam")
from openpyxl import load_workbook  # noqa: E402
path = os.path.join(r["folder_path"], "Data", "036000291452_DB2.xlsx")
wb = load_workbook(path)
for row in range(2, 214):
    wb.active.cell(row=row, column=2, value=36000291452)
wb.save(path)
# Bulk jobs so grouping, folding and scrolling can be judged with a realistic pile.
import random
random.seed(7)
customers = ["Acme Apparel", "Northwind Retail", "Contoso Footwear", "Fabrikam Goods", "Tailspin Outdoor",
             "Globex Sportswear", "Umbrella Pharma", "Wayne Logistics", "Stark Electronics", "Hooli Home"]
upcs = ["012345678905", "036000291452", "042100005264", "049000028911", "070847811169", "078742013459"]
today = datetime.date.today()
for i in range(50):
    cust = random.choice(customers)
    due = today + datetime.timedelta(days=random.randint(-4, 25))
    qty = random.choice([800, 1500, 3000, 5000, 9000])
    lpr = random.choice([400, 500, 1000])
    r = post("/api/jobs", {"customer": cust, "title": random.choice(["Care label", "Hang tag", "Size sticker", "Shelf label", "Carton label"]),
                           "job_ticket": str(41000 + i), "upc": random.choice(upcs), "quantity": qty, "lpr": lpr,
                           "label_size": random.choice(['1" x 2"', '2" x 3"', '4" x 2"']), "inlay_type": random.choice(["Dogbone", "Monza R6"]),
                           "due_date": due.strftime("%m/%d/%y")})
    jid = (r.get("job") or {}).get("id") or r.get("id")
    k = i % 5
    if k in (0, 1) and jid:
        status(jid, "In Progress")
        for n in range(1, random.randint(2, 4)):
            roll(jid, n, "complete", random.choice(["Sam", "Priya"]))
    elif k == 4 and jid and i % 10 == 4:
        ready(jid)                                       # ready to run
    elif k == 4 and jid:
        ready(jid, ("material", "location"))             # 4 of 6
    elif k == 2 and jid:
        hold(jid, *[("Material", "Purchasing", "Short 400 labels"), ("Missing info", "Customer service"),
                    ("Customer change", "Prepress", "New UPC coming"), ("Equipment", "Sam")][i // 5 % 4])
    elif k == 3 and jid:
        status(jid, "In Progress")
        for n in range(1, qty // lpr + 1):
            roll(jid, n, "complete", "Sam")
        status(jid, "Complete")
# Finished BOPP 2 x 3 jobs with every stop's damaged labels counted, so New job has an overage to suggest.
for i, bad in enumerate((12, 18, 9, 31, 20, 16)):
    r = post("/api/jobs", {"customer": "Wayne Logistics", "title": "Pallet label", "job_ticket": str(42000 + i), "upc": "078742013459",
                           "quantity": 1000, "lpr": 500, "label_size": '2" x 3"', "inlay_type": "Dogbone", "material": "BOPP"})
    jid = (r.get("job") or {}).get("id") or r.get("id")
    status(jid, "In Progress")
    roll(jid, 1, "running", "Sam")
    post(f"/api/jobs/{jid}/rolls/1", {"status": "paused", "operator": "Sam", "reason": "Label jam", "damaged": bad})
    roll(jid, 1, "complete", "Sam")
    roll(jid, 2, "complete", "Priya")
    status(jid, "Complete")
# Priority > Run together: three jobs with the same ribbon, label size and inlay. Two are on the list with another job
# between them, and 40244 isn't on it yet.
for tk, cust, size, inlay, material, days, listed in (("40241", "Northwind Retail", "4 x 6", "Monza R6", "BOPP", 6, True),
                                                      ("40242", "Hooli Home", "2 x 1", "Dogbone", "Paper", 9, True),
                                                      ("40243", "Fabrikam Goods", "4 x 6", "Monza R6", "BOPP", 7, True),
                                                      ("40244", "Acme Apparel", '4" x 6"', "Monza R6", "BOPP", 8, False)):
    r = post("/api/jobs", {"customer": cust, "title": "Carton label", "job_ticket": tk, "upc": "012345678905", "quantity": 1500, "lpr": 500,
                           "label_size": size, "inlay_type": inlay, "material": material,
                           "due_date": (today + datetime.timedelta(days=days)).strftime("%m/%d/%y")})
    if listed:
        post("/api/priority", {"action": "add", "job_id": (r.get("job") or {}).get("id") or r.get("id")})
print("seeded", ids)


# ---- Proofs: 12 registry rows imported from a small workbook, then uploads, a second version and an approval.
def tiny_pdf(lines):
    """A valid one-page PDF (5.75 x 5.5 in, Helvetica) showing the lines, so previews aren't blank."""
    esc = lambda t: t.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")
    text = "BT /F1 18 Tf 30 340 Td 24 TL " + " T* ".join(f"({esc(t)}) Tj" for t in lines) + " ET"
    stream = text.encode("latin-1", "replace")
    objs = [b"<< /Type /Catalog /Pages 2 0 R >>",
            b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
            b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 414 396] /Contents 4 0 R /Resources << /Font << /F1 5 0 R >> >> >>",
            b"<< /Length %d >>\nstream\n" % len(stream) + stream + b"\nendstream",
            b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>"]
    out, offs = b"%PDF-1.4\n", []
    for i, o in enumerate(objs, 1):
        offs.append(len(out))
        out += b"%d 0 obj\n" % i + o + b"\nendobj\n"
    xref = len(out)
    out += b"xref\n0 %d\n0000000000 65535 f \n" % (len(objs) + 1)
    out += b"".join(b"%010d 00000 n \n" % o for o in offs)
    return out + b"trailer\n<< /Size %d /Root 1 0 R >>\nstartxref\n%d\n%%%%EOF\n" % (len(objs) + 1, xref)


def upload(url, pdf, fields):
    return check(url, c.post(url, data={**fields, "file": (io.BytesIO(pdf), "proof.pdf")}, content_type="multipart/form-data",
                             headers={"X-Operator": "Dana"}))


proof_root = os.path.join(site, "proofs")
# customer, kind, item, description, size, width, height, date
PROOFS = [
    ("Acme Apparel", "UPC", "012345678905", "Care label, woven", '1" x 2"', 1.0, 2.0, "2026-09-14"),
    ("Acme Apparel", "UPC", "012345000019", "Size tab, woven", '1" x 1"', 1.0, 1.0, "2026-10-02"),
    ("Northwind Retail", "UPC", "036000291452", "Hang tag", '2" x 3"', 2.0, 3.0, "2026-08-21"),
    ("Northwind Retail", "UPC", "036000200027", "Shelf strip", '3" x 1"', 3.0, 1.0, "2026-10-19"),
    ("Contoso Footwear", "UPC", "042100005264", "Shoe box label", '4" x 2"', 4.0, 2.0, "2026-07-30"),
    ("Contoso Footwear", "UPC", "042100000038", "Insole tag", '2" x 1"', 2.0, 1.0, "2026-11-04"),
    ("Fabrikam Goods", "UPC", "012345678905", "Size sticker", '1" x 1"', 1.0, 1.0, "2026-09-03"),
    ("Fabrikam Goods", "UPC", "012345000026", "Carton label", '4" x 3"', 4.0, 3.0, "2026-11-12"),
    ("Tailspin Outdoor", "UPC", "049000028911", "Price tag", '2" x 1"', 2.0, 1.0, "2026-10-08"),
    ("Tailspin Outdoor", "UPC", "049000000045", "Pack hang tag", '2" x 4"', 2.0, 4.0, "2026-11-20"),
    ("Northwind Retail", "Non-UPC", "Stock 3x1", "Plain stock label", '3" x 1"', 3.0, 1.0, "2026-08-02"),
    ("Contoso Footwear", "Non-UPC", "Tray tag", "Tray tag, no barcode", '4" x 1"', 4.0, 1.0, "2026-09-25"),
]
pf = lambda i: f"PF-DEMO{i:012d}"
rows, files = [], {}
for i, (cust, kind, item, desc, size, w, h, date) in enumerate(PROOFS, 1):
    path = os.path.join(proof_root, cust, f"{cust} - {pf(i)} - {date}.pdf")
    files[path] = tiny_pdf([cust, desc, f"{kind}: {item}", f"Size {size}", pf(i), date])
    rows.append([pf(i), cust, kind, item, size, w, h, "in", date, path, path, "PDF", "", "Low", "Reviewed", None,
                 "PDF Ready", None, "Unique", desc])
old_path = os.path.join(proof_root, "_Superseded_Proofs", pf(13), "Acme Apparel - old.pdf")
files[old_path] = tiny_pdf(["Acme Apparel", "Care label, woven", "Older version, logo smaller", pf(13)])
old = list(rows[0]); old[0] = pf(13); old[8] = "2026-06-10"; old[9] = old[10] = old_path
revs = [old + [None, "2026-09-14 09:30:00", pf(1), old_path, old_path]]
for path, data in files.items():
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "wb") as fh:
        fh.write(data)

from openpyxl import Workbook  # noqa: E402
HDR = ["Proof ID", "Customer", "UPC / Non-UPC", "UPC / Item Number", "Label Size", "Width", "Height", "Units",
       "Date Last Modified", "PDF Path", "Source Path", "Source Type", "PDF SHA-256", "Extraction Quality",
       "Review Status", "Notes", "Conversion Status", "Last Scanned", "Duplicate Status", "Item Description"]
wb = Workbook()
ws = wb.active
ws.title = "Proof Registry"
ws.append(["PROOF REGISTRY"]); ws.append([]); ws.append([]); ws.append(HDR)
for r in rows:
    ws.append(r)
w2 = wb.create_sheet("Proof Revisions")
w2.append(HDR + ["Size Source", "Superseded At", "Replacement Proof ID", "Previous Actual PDF Path", "Archived PDF Path"])
for r in revs:
    w2.append(r)
reg = os.path.join(proof_root, "_Proof_Registry", "Proof_Registry.xlsx")
os.makedirs(os.path.dirname(reg), exist_ok=True)
wb.save(reg)

r = c.post("/api/proofs/import", headers={"X-Operator": "Dana"})
check("/api/proofs/import", r, bad=bool((r.get_json() or {}).get("problems")))

up1 = upload("/api/proofs", tiny_pdf(["Tailspin Outdoor", "Swing tag", "UPC: 049000000054", "Awaiting approval"]),
             {"customer": "Tailspin Outdoor", "item": "049000000054", "kind": "upc", "description": "Swing tag",
              "label_size": '2" x 3"', "note": "First draft from the customer's artwork"})
up2 = upload("/api/proofs", tiny_pdf(["Fabrikam Goods", "Gift box seal", "Item: Gift seal", "Awaiting approval"]),
             {"customer": "Fabrikam Goods", "item": "Gift seal", "kind": "item", "description": "Gift box seal",
              "label_size": '1" x 1"'})
pid = (c.get("/api/proofs?q=Hang+tag&customer=Northwind+Retail").get_json()["proofs"] or [{}])[0].get("id")
upload(f"/api/proofs/{pid}/versions", tiny_pdf(["Northwind Retail", "Hang tag", "Version 2", "Logo moved left"]),
       {"note": "Logo moved left at the customer's request"})
if up1:
    post(f"/api/proofs/versions/{up1['version_id']}/approve",
         {"on": "2026-12-15", "by": "Kim Alvarez", "reference": "Email from Kim, 15 Dec"}, headers={"X-Operator": "Dana"})

from datetime import datetime, timedelta  # noqa: E402


# Two proofs from the builder: a draft still waiting on the customer, and one with its PDF.
def built(customer, upc, desc, item, request=None, **more):
    spec = {"v": more.pop("v", 1), "size": "L", "w": 1.764, "h": 0.718,
            "fields": {"customer": customer, "desc": desc, "item": item, "upc": upc, "scheme": "SGTIN-96", "gcp": "0" + upc[:6],
                       "serial": "26000000001", "inlay": "EOS-241-M830", "dmnumber": "N/A", "locking": "Permalock",
                       "printcolor": "Black", "clientcode": item, "qty": "5000", "ref": "", "offs": "", "xtra": "", **more},
            "checks": {"sd": True, "sn": True, "su": True, "sb": False, "se": True, "nsItem": not item}}
    return post("/api/proofs/drafts", {"spec": spec, "request": request}, headers={"X-Operator": "Dana"})


built("Contoso Footwear", "042100000054", "Trail runner insole", "", locking="", request={
    "asked_by": "Maria", "needed_by": f"{datetime.now() + timedelta(days=2):%Y-%m-%d}",
    "request": "Hi, Contoso wants a proof for the new insole tag, 5,000 pcs.\nThe item number is still to come."})
made = built("Northwind Retail", "036000200034", "Shelf talker", "NW-20")
if made:
    from jobmanager.proofs import proof_library  # noqa: E402
    db = A.get_db()
    proof_library.file_draft(db, made["version_id"], made["spec"], tiny_pdf(["Northwind Retail", "Shelf talker", "NW-20", "036000200034"]),
                             "Dana", datetime.now())
    db.commit(); db.close()
# The customer sent one back with changes: the next version is under way, with one of them done.
tag = built("Northwind Retail", "036000200041", "Winter hang tag", "NW-21")
if tag:
    db = A.get_db()
    proof_library.file_draft(db, tag["version_id"], tag["spec"], tiny_pdf(["Northwind Retail", "Winter hang tag", "NW-21", "036000200041"]),
                             "Dana", datetime.now())
    db.commit(); db.close()
    asked = post(f"/api/proofs/{tag['proof_id']}/asks", {"text": "- Make the logo bigger\n- UPC ends in 4, not 9\n- Move the size to the right"},
                 headers={"X-Operator": "Dana"})
    post("/api/proofs/drafts", {"proof_id": tag["proof_id"], "spec": json.loads(tag["spec"]), "base": None,
                                "asks": {str(asked["asks"][0]["id"]): True} if asked else None}, headers={"X-Operator": "Dana"})
# Follow-ups: one due today, and a tracked item that has no proof yet.
first = (c.get("/api/proofs/followups?scope=all&q=Northwind").get_json()["rows"] or [{}])[0]
post("/api/proofs/followups", {"proof_id": first.get("proof_id"), "rev": 0, "status": "Sent to customer", "owner": "Dana",
                               "next_date": f"{datetime.now():%Y-%m-%d}", "note": "Asked Kim for a renewed approval"}, headers={"X-Operator": "Dana"})
post("/api/proofs/tracked", {"customer": "Contoso Footwear", "item": "042100000061", "label_size": '2" x 1"'}, headers={"X-Operator": "Dana"})

# A job with no UPC that uses a proof chosen by hand.
seal = (c.get("/api/proofs?q=Gift+seal").get_json()["proofs"] or [{}])[0].get("id")
post("/api/jobs", {"job_type": "special", "customer": "Fabrikam Goods", "title": "Gift box seal", "job_ticket": "40194", "part_number": "GS-10",
                   "quantity": 900, "lpr": 300, "label_size": '2" x 1"', "proof_id": seal})

# New PDFs in the customer folders: art for a new item, a signed copy of a proof that is waiting, and one that can't be read.
def drop(folder, name, data):
    path = os.path.join(proof_root, folder, name)
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "wb") as f:
        f.write(data)


drop("Contoso Footwear", "Trail runner swing tag.pdf", tiny_pdf(["Contoso Footwear", "Item Description: Trail runner swing tag", "UPC Number: 042100000078", "Label Size: 2 x 1 in"]))
if made:
    drop("Northwind Retail", "Shelf talker signed.pdf", tiny_pdf([made["pf_number"], "Approved By: Kim Lee", f"Approval Date: {datetime.now():%Y-%m-%d}"]))
drop("Northwind Retail", "Broken scan.pdf", b"%PDF-1.4 cut off")
from jobmanager.proofs import proof_files  # noqa: E402
proof_files.scan()

# Two jobs made with v1 of the Swing tag proof, then v2 is approved: one hasn't started, one is running.
if up1:
    swing = {"customer": "Tailspin Outdoor", "title": "Swing tag", "upc": "049000000054", "quantity": 1500, "lpr": 500,
             "label_size": "2 x 3", "inlay_type": "EOS-430"}
    waiting_job = post("/api/jobs", {**swing, "job_ticket": "41901"})
    post("/api/jobs", {**swing, "job_ticket": "41903", "label_size": "2 x 1"})      # not the proof's size: someone has to confirm it
    running_job = post("/api/jobs", {**swing, "job_ticket": "41902"})
    if waiting_job and running_job:
        ready(waiting_job["job"]["id"]); ready(running_job["job"]["id"])
        post(f"/api/jobs/{running_job['job']['id']}/rolls/1", {"status": "running", "operator": "Sam", "checks": CHECKED})
    up3 = upload(f"/api/proofs/{up1['proof_id']}/versions", tiny_pdf(["Tailspin Outdoor", "Swing tag", "Version 2", "New price line"]),
                 {"note": "Price line added"})
    post(f"/api/proofs/versions/{up3['version_id']}/approve",
         {"on": f"{datetime.now():%Y-%m-%d}", "by": "Kim Alvarez", "reference": "Email from Kim, new price line"}, headers={"X-Operator": "Dana"})
print("proofs seeded")

# RFID calibrations for the Dogbone inlay: one on the same label size, one on another, and one that didn't pass.
for k, body in ((0, {"printer": "P1", "result": "pass", "antenna": "Internal", "slide": "3", "position": "1.25 in", "settings": "DOGBONE-1X2", "operator": "Sam"}),
                (2, {"printer": "P2", "result": "pass", "antenna": "External", "position": "0.80 in", "settings": "DOGBONE-4X2", "operator": "Kim"}),
                (0, {"printer": "P3", "result": "fail", "antenna": "Internal", "slide": "5", "note": "Red window twice", "operator": "Sam"})):
    post("/api/calibrations", {"job_id": ids[k], **body})

# Job history: details changed by two people, one of them twice.
edited = post("/api/jobs", {"job_type": "special", "customer": "Acme Apparel", "title": "Hem sticker", "job_ticket": "40196", "quantity": 1000, "lpr": 500,
                            "label_size": "2 x 1", "inlay_type": "Monza R6", "due_date": "2027-01-08", "created_by": "Sam"})
if edited:
    for who, change in (("Dana", {"po_number": "88213", "inlay_type": "EOS-241"}), ("Sam", {"due_date": "2027-01-12"}), ("Sam", {"due_date": "2027-01-15"})):
        c.patch(f"/api/jobs/{edited['job']['id']}", json=change, headers={"X-Operator": who})

# Tools > Customer data sheets: one that a job uses.
key = post("/api/custom-sheets", {"customer": "Northline Labs", "first_serial": 1201, "epc_column": "EPC", "operator": "Dana", "columns": [
    {"header": "Prefix", "type": "text", "value": "4E4C5200000000"}, {"header": "Serial", "type": "serial", "digits": 10, "base": "dec"},
    {"header": "Barcode", "type": "combine", "template": "NL-{Serial:last 6}"}, {"header": "EPC", "type": "combine", "template": "{Prefix}{Serial}"}]})["sheet"]["sheet_key"]
post("/api/jobs", {"customer": "Northline Labs", "title": "Sample kit label", "job_ticket": "40192", "job_type": "special",
                   "data_sheet": key, "quantity": 500, "lpr": 250, "label_size": "2 x 1", "created_by": "Dana"})
# One made without its data sheet: the job's menu > Add data sheet.
post("/api/jobs", {"customer": "Northline Labs", "title": "Reagent label", "job_ticket": "40193", "job_type": "special",
                   "quantity": 1000, "lpr": 300, "label_size": "2 x 1", "created_by": "Dana"})

# One PO with several jobs (one done, one on hold, one running), and another customer who uses the same number.
po = {}
for cust, title, tk, upc, qty, number, due in (
        ("Wingtip Toys", "Puzzle box label", "40201", "012345678905", 1000, "88213", "2027-01-05"), ("Wingtip Toys", "Robot kit label", "40202", "036000291452", 2000, "PO 88213", "2027-01-12"),
        ("Wingtip Toys Inc.", "Kite tag", "40203", "042100005264", 1500, "88213", "2027-01-08"), ("Wingtip Toys", "Yo-yo card", "40204", "049000028911", 500, "88213", ""),
        ("Contoso Footwear", "Sandal tag", "40205", "012345678905", 700, "88213", "2027-02-01")):
    po[tk] = post("/api/jobs", {"customer": cust, "title": title, "job_ticket": tk, "upc": upc, "quantity": qty, "lpr": 500,
                                "label_size": "2 x 1", "inlay_type": "Dogbone", "po_number": number, "due_date": due})["job"]["id"]
status(po["40201"], "In Progress")
for n in (1, 2):
    roll(po["40201"], n, "complete", "Sam")
status(po["40201"], "Complete")
status(po["40202"], "In Progress")
roll(po["40202"], 1, "complete", "Priya")
hold(po["40203"], "Material", "Purchasing", "Inlays due Friday")

# Tools > Customer names: a typo and a longer name to join, and one pair joined already.
for cust, tk in (("Northwnd Retail", "40221"), ("Fabrikam Goods Inc", "40222"), ("Fabrikam", "40223"), ("Tailspin Outdoors", "40224")):
    post("/api/jobs", {"customer": cust, "title": "Swing tag", "job_ticket": tk, "job_type": "special", "quantity": 500, "lpr": 250,
                       "label_size": "2 x 1", "created_by": "Dana"})
post("/api/customer-names", {"name": "Tailspin Outdoors", "goes_by": "Tailspin Outdoor", "operator": "Dana"})

# Training: Sam has shown everything, Alex is part way with one to practice, Jo is new. One work instruction changed, and Sam has signed it.
crew = {p["name"]: p["id"] for p in post("/api/training/people", {"names": "Sam\nAlex\nJo", "who": "Dana"})["people"]}
for name, items in (("Sam", "ticket load calibrate bartender first fault recovery jobmanager dcu"), ("Alex", "ticket load calibrate jobmanager")):
    for item in items.split():
        practice = name == "Alex" and item == "calibrate"
        post(f"/api/training/people/{crew[name]}/signoffs", {
            "item": item, "passed": not practice, "level": 3 if name == "Sam" else 1, "trainer": "Dana", "who": "Dana",
            "done_on": f"{datetime.now() - timedelta(days=5):%Y-%m-%d}", "note": "Practice choosing gap or mark" if practice else ""})
wi = post("/api/training/changes", {"which": "WI-ENC-504 Calibrate the media", "revision": "2.3", "who": "Dana",
                                    "what": "Step 3 is new: clean the media sensor before you calibrate.\nThe rest is the same.",
                                    "place": "The binder at the encoding desk, page 41"})["changes"][0]["id"]
post(f"/api/training/changes/{wi}/sign", {"person_id": crew["Sam"], "who": "Sam"})

# Who is on what: Sam leads and runs P1, Alex (not signed off for everything) is on P2, Jo rewinds, and the other printers have nobody yet.
post("/api/settings", {"shift_starts": "06:00 / 18:00"})
on_now = c.get("/api/crew").get_json()
for name, place, printer in (("Sam", "lead", ""), ("Sam", "printer", "P1"), ("Alex", "printer", "P2"), ("Jo", "rewind", "")):
    post("/api/crew", {"day": on_now["day"], "shift": on_now["shift"], "person_id": crew[name], "to": {"place": place, "printer": printer}, "from": None})

# A notice on every screen: Sam and Lee have pressed Got it.
nt_end = f"{datetime.now() + timedelta(days=3):%Y-%m-%d}T17:00"
post("/api/notices", {"body": "Use the new AXR1 rolls from today", "until": nt_end, "who": "Dana"})
nt_id = c.get("/api/notices").get_json()["showing"][0]["id"]
for name in ("Sam", "Lee"):
    post(f"/api/notices/{nt_id}/seen", {"who": name})

# The data file beside the approved proof: one job that matches, one with the wrong filter and company prefix, and a repeat order.
def approved(*a, **more):
    d = built(*a, **more)
    if not d:
        return None
    db = A.get_db()
    v = proof_library.file_draft(db, d["version_id"], d["spec"], tiny_pdf([a[0], a[2], a[1], "Made in the builder"]), "Dana", datetime.now())
    db.commit(); db.close()
    return post(f"/api/proofs/versions/{v['version_id']}/approve", {"on": f"{datetime.now():%Y-%m-%d}", "by": "Kim Alvarez",
                "reference": "Email from Kim"}, headers={"X-Operator": "Dana"})


if made:
    order = {"customer": "Northwind Retail", "quantity": 1000, "lpr": 500, "overage_pct": 2, "label_size": "1.764 x 0.718", "inlay_type": "EOS-241-M830"}
    approved("Northwind Retail", "036000291001", "Peg hook label", "NW-21", v=2, qty="1000", filter="1")
    approved("Northwind Retail", "036000291070", "Bin label", "NW-22", v=2, qty="1000", filter="2", gcp="036000291")
    post("/api/jobs", {**order, "title": "Peg hook label", "job_ticket": "40261", "upc": "036000291001"})
    post("/api/jobs", {**order, "title": "Bin label", "job_ticket": "40262", "upc": "036000291070"})
    post("/api/jobs", {**order, "title": "Peg hook label", "job_ticket": "40263", "upc": "036000291001"})

# Tools > Customer items: made-up lists. Hang tag has everything it needs; the red one has never run.
post("/api/customer-items/import", {"customer": "Northwind Retail", "operator": "Dana", "file_name": "Northwind items.xlsx",
     "columns": {"upc": "UPC", "description": "Description", "label_size": "Size", "inlay": "Inlay"}, "rows": [
         {"upc": "036000291452", "description": "Hang tag RFID", "label_size": "2 x 3", "inlay": "Monza R6"},
         {"upc": "614141007349", "description": "Hang tag, blue", "label_size": "2 x 3", "inlay": "Dogbone"},
         {"upc": "614141007356", "description": "Hang tag, red", "label_size": "2 x 3", "inlay": "Dogbone"},
         {"upc": "036000200034", "description": "Shelf talker", "label_size": "4 x 2", "template": "Not made yet.btw"}]})

if failed:
    sys.exit(f"{len(failed)} seed call(s) FAILED: {', '.join(failed)}")

# ---- Customer POs, for Where is my order? (/orders).
for j, po in ((ids[0], "88120"), (ids[1], "88131"), (ids[2], "88140"), (ids[3], "88152")):
    check(f"/api/jobs/{j}", c.patch(f"/api/jobs/{j}", json={"po_number": po, "operator": "Dana"}))

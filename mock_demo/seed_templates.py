"""Seeds mock BarTender templates for the sandbox: fake .btw files in a Master Templates folder
under mock_demo/site/, indexed through the app's own sync, with preview images and a few jobs that
already used one. The files are random bytes, not real BarTender documents.

    python mock_demo/seed_templates.py <site folder>      # run_mock.py does this when the folder is missing
"""
import io
import os
import random
import struct
import sys
import time
import zlib

site = sys.argv[1]
sys.path.insert(0, site)
import app as A  # noqa: E402  (reads the sandbox config.ini next to it)

A.validate_and_prepare()
A.init_db(create=True)                                               # adds any new columns to an older demo database
MASTER = os.path.join(site, "Master Templates")
if os.path.realpath(MASTER).lower().startswith(os.path.realpath(r"Z:\\").lower()):
    sys.exit("Refusing to seed templates onto the Z: drive")

CUSTOMERS = ["Acme Apparel", "Northwind Retail", "Contoso Footwear", "Fabrikam Goods", "Tailspin Outdoor",
             "Globex Sportswear", "Umbrella Pharma", "Wayne Logistics", "Stark Electronics", "Hooli Home"]
UPCS = ["012345678905", "036000291452", "042100005264", "049000028911", "070847811169", "078742013459",
        "012000001017", "041220576743", "072250037562", "038000138416", "016000275683", "028400090858"]
DESCRIPTIONS = ['1x2 care label', '2x3 hang tag', '4x2 carton label', '3x3 shelf label', '2x1 price tag']
ACCENTS = [(15, 118, 110), (94, 72, 168), (179, 50, 43), (154, 91, 0), (42, 116, 48), (40, 90, 160)]


def png(w, h, pix):
    raw = b"".join(b"\x00" + bytes(c for px in pix[y * w:(y + 1) * w] for c in px) for y in range(h))
    chunk = lambda t, d: struct.pack(">I", len(d)) + t + d + struct.pack(">I", zlib.crc32(t + d) & 0xFFFFFFFF)
    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", w, h, 8, 2, 0, 0, 0))
            + chunk(b"IDAT", zlib.compress(raw)) + chunk(b"IEND", b""))


def preview(seed):
    """A small label-like picture: coloured header, text bars, a barcode and an antenna squiggle."""
    rnd = random.Random(seed)
    w, h = 240, 120
    pix = [(255, 255, 255)] * (w * h)
    acc = rnd.choice(ACCENTS)

    def rect(x0, y0, x1, y1, c):
        for y in range(max(0, y0), min(h, y1)):
            for x in range(max(0, x0), min(w, x1)):
                pix[y * w + x] = c
    rect(0, 0, w, 1, (170, 190, 195)); rect(0, h - 1, w, h, (170, 190, 195))
    rect(0, 0, 1, h, (170, 190, 195)); rect(w - 1, 0, w, h, (170, 190, 195))
    rect(8, 8, w - 8, 30, acc)
    for i in range(3):
        rect(10, 40 + i * 12, 10 + rnd.randint(70, 130), 46 + i * 12, (80, 100, 105))
    x = 12
    while x < 140:
        bw = rnd.choice([1, 2, 3])
        rect(x, 84, x + bw, 108, (20, 30, 35)); x += bw + rnd.choice([1, 2, 3])
    for i in range(12):                                   # antenna
        rect(160 + i * 6, 80 + (14 if i % 2 else 0), 164 + i * 6, 92 + (14 if i % 2 else 0), acc)
    return png(w, h, pix)


def fake_btw(seed, kb):
    return b"MOCK-BTW\x00" + random.Random(seed).randbytes(kb * 1024)


def put(rel, seed, kb, days=None):
    path = os.path.join(MASTER, *rel.split("/"))
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "wb") as fh:
        fh.write(fake_btw(seed, kb))
    changed = time.time() - 86400 * (seed * 37 % 400 if days is None else days)
    os.utime(path, (changed, changed))
    return path


rnd = random.Random(11)
n = 0
SIZES = ["1.764x0.719", "2x1", "2x3", "4x2", "1.5x0.5", "2.953x0.59"]
for ci, cust in enumerate(CUSTOMERS):                      # the team's naming, all in one folder: Customer_UPC_LabelSize
    for upc in rnd.sample(UPCS, rnd.randint(2, 4)):
        n += 1; put(f"{cust}_{upc}_{rnd.choice(SIZES)}.btw", n, rnd.randint(40, 700))
    for size in rnd.sample(SIZES, rnd.randint(0, 2)):
        n += 1; put(f"{cust}_NoUPC_{size}.btw", n, rnd.randint(40, 700))
for upc in UPCS[:2]:                                      # older versions of a current label
    n += 1; put(f"Acme Apparel_{upc}_2x1 (old).btw", n, 220, days=700)
    n += 1; put(f"Acme Apparel_{upc}_2x1.btw", n, 220, days=12)
n += 1; put("Blank 4x2 RFID master.btw", n, 120)                   # names that say no customer: Other
n += 1; put("Initech sample.btw", n, 90)

n += 1; put("Tailspin Outdoor_049000000054_2x3.btw", n, 180, days=5)      # for the job below that has an approved proof

c = A.app.test_client()
c.post("/api/settings", json={"btw_template_dir": MASTER})
r = c.post("/api/templates/sync").get_json()
print("templates indexed:", r)

rows = c.get("/api/templates?per=200").get_json()["templates"]
for t in rows:                                            # most, but not all, have a preview
    if t["id"] % 5 != 0:
        c.post(f"/api/templates/{t['id']}/thumbnail", data={"file": (io.BytesIO(preview(t["id"])), "p.png")},
               content_type="multipart/form-data")

for t in rows:                                            # the team's own folder has some of the others
    if t["id"] % 10 == 0:
        path = os.path.join(site, "Template Pictures", os.path.relpath(t["file_path"], MASTER)[:-4] + ".png")
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "wb") as fh:
            fh.write(preview(t["id"]))

conn = A.get_db()
jobs = [dict(r) for r in conn.execute("SELECT id, customer FROM jobs WHERE folder_path IS NOT NULL ORDER BY id LIMIT 14")]
conn.close()
for j in jobs:
    mine = [t for t in rows if t["name"].startswith(j["customer"])]
    if mine:
        c.post(f"/api/jobs/{j['id']}/template", json={"template_id": mine[j["id"] % len(mine)]["id"]})

# A job with an approved proof and a template with a picture: Ready to run asks to compare the two.
conn = A.get_db()
swing = conn.execute("SELECT id FROM jobs WHERE job_ticket='41901'").fetchone()
conn.close()
pick = next(t for t in rows if t["name"] == "Tailspin Outdoor_049000000054_2x3")
c.post(f"/api/templates/{pick['id']}/thumbnail", data={"file": (io.BytesIO(preview(pick["id"])), "p.png")}, content_type="multipart/form-data")
if swing:
    c.post(f"/api/jobs/{swing[0]}/template", json={"template_id": pick["id"]})

# Templates replaced after they were copied: a job that can still swap, one whose copy was edited by hand, one that has started.
conn = A.get_db()
have = [dict(r) for r in conn.execute("SELECT id, status, template_path FROM jobs WHERE template_path IS NOT NULL AND archived_at IS NULL ORDER BY id")]
conn.close()
waiting, begun = [j for j in have if j["status"] == "Pending"][:2], [j for j in have if j["status"] == "In Progress"][:1]
for j in waiting[1:]:
    with open(j["template_path"], "ab") as fh:
        fh.write(b"EDITED")
    os.utime(j["template_path"], (time.time() + 10, time.time() + 10))
for j in waiting + begun:
    name = os.path.basename(j["template_path"]).split(" - ", 1)[1].lower()
    t = next(t for t in rows if t["file_name"].lower() == name)
    c.post(f"/api/templates/{t['id']}/replace", data={"file": (io.BytesIO(fake_btw(9000 + j["id"], 200)), "new.btw")},
           content_type="multipart/form-data")
for j in waiting[1:]:                                     # replaced after that edit
    name = os.path.basename(j["template_path"]).split(" - ", 1)[1].lower()
    path = next(t for t in rows if t["file_name"].lower() == name)["file_path"]
    os.utime(path, (time.time() + 20, time.time() + 20))
print("mock templates ready under", MASTER)

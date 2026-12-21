"""
Demo sandbox for looking at the UI. Never touches the real local.db, serial registry,
job folders or backups: everything lives under mock_demo/site/.

    python mock_demo/run_mock.py            # http://127.0.0.1:5051
    python mock_demo/run_mock.py --reset    # throw the demo data away and re-seed

Code and templates are copied fresh on every start, so edits to templates/ and static/ show up
after a restart. Demo data is only seeded when the demo database doesn't exist yet.
"""
import os
import shutil
import subprocess
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SITE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "site")
PORT = 5051

if "--reset" in sys.argv and os.path.isdir(SITE):
    shutil.rmtree(SITE)
os.makedirs(SITE, exist_ok=True)

for f in os.listdir(ROOT):
    if f.endswith(".py"):
        shutil.copy2(os.path.join(ROOT, f), SITE)
for d in ("templates", "static", "services", "routes"):
    shutil.rmtree(os.path.join(SITE, d), ignore_errors=True)
    shutil.copytree(os.path.join(ROOT, d), os.path.join(SITE, d))
shutil.copy2(os.path.join(ROOT, "CHANGELOG.md"), SITE)          # Help > What's new
shutil.rmtree(os.path.join(SITE, "help"), ignore_errors=True)
shutil.copytree(os.path.join(ROOT, "help"), os.path.join(SITE, "help"), ignore=shutil.ignore_patterns("*.py"))

for d in ("customers", "serial_registry", "backups", "Proofs"):
    os.makedirs(os.path.join(SITE, d), exist_ok=True)
with open(os.path.join(SITE, "config.ini"), "w", encoding="utf-8") as fh:
    fh.write(f"""[paths]
database        = {os.path.join(SITE, 'demo.db')}
serial_registry = {os.path.join(SITE, 'serial_registry')}
z_drive_base    = {os.path.join(SITE, 'customers')}

[server]
host = 127.0.0.1
port = {PORT}

[proofs]
registry    = {os.path.join(SITE, 'Proofs', '_Proof_Registry', 'Proof_Registry.xlsx')}
auto_print  = 0
# The Proofs tab runs inside Job Manager, using the sample registry (808 proofs) copied below.
library_dir = {os.path.join(ROOT, 'proof_library')}
""")

# Sample proof registry for the Proofs tab (the Proof Library's bundled 808-proof sample).
_book = os.path.join(SITE, "Proofs", "_Proof_Registry", "Proof_Registry.xlsx")
if not os.path.exists(_book):
    os.makedirs(os.path.dirname(_book), exist_ok=True)
    shutil.copy2(os.path.join(ROOT, "proof_library", "app", "Proof_Registry_Optimized.xlsx"), _book)
    # Demo proof states: JOB-0001 is linked to an approved proof; UPC 036000291452 (JOB-0002 ...) has one on hold.
    _proofs = os.path.join(SITE, "Proofs")
    os.makedirs(os.path.join(_proofs, "_Job_Links"), exist_ok=True)
    with open(os.path.join(_proofs, "_Job_Links", "Job_Links.csv"), "w", encoding="utf-8") as fh:
        fh.write("Job Number,Proof ID,UPC / Item,Customer,Label Size\nJOB-0001,PF-87CC81B2C2E6CBFE,,,\n")
    sys.path.insert(0, os.path.join(ROOT, "proof_library", "app"))
    import proof_handoff
    proof_handoff.submit(_book, _proofs, {"Customer": "Northwind Retail", "Part Description": "Demo hang tag",
                                         "UPC or Item Number": "036000291452", "Label Size": "2 x 1 in", "Item Type": "UPC",
                                         "Inlay": "M4E", "Encoding Scheme": "SGTIN-96"})

env = dict(os.environ, JM_NO_BROWSER="1")
if not os.path.exists(os.path.join(SITE, "demo.db")):
    subprocess.run([sys.executable, os.path.join(os.path.dirname(os.path.abspath(__file__)), "seed_demo.py"), SITE],
                   cwd=SITE, env=env, check=True)
if not os.path.isdir(os.path.join(SITE, "Master Templates")):      # mock BarTender templates
    subprocess.run([sys.executable, os.path.join(os.path.dirname(os.path.abspath(__file__)), "seed_templates.py"), SITE],
                   cwd=SITE, env=env, check=True)
os.chdir(SITE)
sys.exit(subprocess.call([sys.executable, "app.py"], env=env))

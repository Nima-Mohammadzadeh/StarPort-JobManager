"""
Demo sandbox for looking at the UI. Never touches the real local.db, serial registry,
job folders or backups: everything lives under mock_demo/site/.

    python mock_demo/run_mock.py            # http://127.0.0.1:5051
    python mock_demo/run_mock.py --reset    # throw the demo data away and re-seed

Code, templates and static files are copied fresh on every start, so edits to templates/index.html show up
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
    elif os.path.isfile(os.path.join(ROOT, f, "__init__.py")):          # a folder of app code, e.g. jobmanager
        shutil.rmtree(os.path.join(SITE, f), ignore_errors=True)
        shutil.copytree(os.path.join(ROOT, f), os.path.join(SITE, f), ignore=shutil.ignore_patterns("__pycache__"))
for f in os.listdir(SITE):                                              # a module that moved or was deleted
    if f.endswith(".py") and not os.path.isfile(os.path.join(ROOT, f)):
        os.remove(os.path.join(SITE, f))
for d in ("templates", "static", "bartender", "label_fonts"):
    shutil.rmtree(os.path.join(SITE, d), ignore_errors=True)
    if os.path.isdir(os.path.join(ROOT, d)):          # label_fonts is only there when someone added the files
        shutil.copytree(os.path.join(ROOT, d), os.path.join(SITE, d))
shutil.copy2(os.path.join(ROOT, "CHANGELOG.md"), SITE)          # Help > What's new
shutil.rmtree(os.path.join(SITE, "help"), ignore_errors=True)
shutil.copytree(os.path.join(ROOT, "help"), os.path.join(SITE, "help"), ignore=shutil.ignore_patterns("*.py"))

for d in ("customers", "serial_registry", "backups"):
    os.makedirs(os.path.join(SITE, d), exist_ok=True)
with open(os.path.join(SITE, "config.ini"), "w", encoding="utf-8") as fh:
    fh.write(f"""[paths]
database        = {os.path.join(SITE, 'demo.db')}
serial_registry = {os.path.join(SITE, 'serial_registry')}
z_drive_base    = {os.path.join(SITE, 'customers')}

[server]
host = 127.0.0.1
port = {PORT}
address = localhost

[proofs]
registry = {os.path.join(SITE, 'proofs', '_Proof_Registry', 'Proof_Registry.xlsx')}
# The sandbox never prints by itself: "rem" does nothing, and roll sheets are off on the host and in the browser.
auto_print = 0
print_command = rem

[printing]
roll_sheet = off

[updates]
check = no
""")

env = dict(os.environ, JM_NO_BROWSER="1")
if not os.path.exists(os.path.join(SITE, "demo.db")):
    if subprocess.run([sys.executable, os.path.join(os.path.dirname(os.path.abspath(__file__)), "seed_demo.py"), SITE],
                      cwd=SITE, env=env).returncode:
        sys.exit("\nSeeding the demo data failed (see above). Fix it, then run this again with --reset.")
if not os.path.isdir(os.path.join(SITE, "Master Templates")):      # mock BarTender templates
    subprocess.run([sys.executable, os.path.join(os.path.dirname(os.path.abspath(__file__)), "seed_templates.py"), SITE],
                   cwd=SITE, env=env, check=True)
os.chdir(SITE)
sys.exit(subprocess.call([sys.executable, "app.py"], env=env))

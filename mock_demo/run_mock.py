"""
Demo sandbox for looking at the UI. Never touches the real local.db, serial registry,
job folders or backups: everything lives under mock_demo/site/.

    python mock_demo/run_mock.py            # http://127.0.0.1:5051
    python mock_demo/run_mock.py --reset    # throw the demo data away and re-seed
    python mock_demo/run_mock.py --lan      # also answer other devices on the network

Code, templates and static files are copied fresh on every start, so edits to templates/index.html show up
after a restart. Demo data is only seeded when the demo database doesn't exist yet.
"""
import os
import shutil
import socket
import subprocess
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SITE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "site")
PORT = 5051


def options(argv):
    """The sandbox answers only this PC unless --lan is given."""
    return {"host": "0.0.0.0" if "--lan" in argv else "127.0.0.1", "reset": "--reset" in argv}


def config_text(site, host):
    return f"""[paths]
database        = {os.path.join(site, 'demo.db')}
serial_registry = {os.path.join(site, 'serial_registry')}
z_drive_base    = {os.path.join(site, 'customers')}

[server]
host = {host}
port = {PORT}

[proofs]
registry = {os.path.join(site, 'proofs', '_Proof_Registry', 'Proof_Registry.xlsx')}
# The sandbox never prints by itself: "rem" does nothing, and roll sheets are off on the host and in the browser.
auto_print = 0
print_command = rem

[printing]
roll_sheet = off
"""


def lan_addresses():
    """This PC's network addresses."""
    ips = set()
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:     # sends nothing
            s.connect(("10.255.255.255", 1))
            ips.add(s.getsockname()[0])
    except OSError:
        pass
    try:
        ips.update(info[4][0] for info in socket.getaddrinfo(socket.gethostname(), None, socket.AF_INET))
    except OSError:
        pass
    return sorted(ip for ip in ips if not ip.startswith("127."))


def lan_message(addresses, port):
    lines = ["Anyone on the network can now open this demo."]
    if not addresses:
        return lines + [f"No network address was found. Use this PC's IP address and port {port}."]
    return lines + [f"On a device open: http://{ip}:{port}/rewind" for ip in addresses]


def main(argv):
    opts = options(argv)
    if opts["reset"] and os.path.isdir(SITE):
        shutil.rmtree(SITE)
    os.makedirs(SITE, exist_ok=True)

    for f in os.listdir(ROOT):
        if f.endswith(".py"):
            shutil.copy2(os.path.join(ROOT, f), SITE)
    for d in ("templates", "static", "label_fonts"):
        shutil.rmtree(os.path.join(SITE, d), ignore_errors=True)
        if os.path.isdir(os.path.join(ROOT, d)):          # label_fonts is only there when someone added the files
            shutil.copytree(os.path.join(ROOT, d), os.path.join(SITE, d))
    shutil.copy2(os.path.join(ROOT, "CHANGELOG.md"), SITE)          # Help > What's new
    shutil.rmtree(os.path.join(SITE, "help"), ignore_errors=True)
    shutil.copytree(os.path.join(ROOT, "help"), os.path.join(SITE, "help"), ignore=shutil.ignore_patterns("*.py"))

    for d in ("customers", "serial_registry", "backups"):
        os.makedirs(os.path.join(SITE, d), exist_ok=True)
    with open(os.path.join(SITE, "config.ini"), "w", encoding="utf-8") as fh:
        fh.write(config_text(SITE, opts["host"]))

    env = dict(os.environ, JM_NO_BROWSER="1")
    mock = os.path.dirname(os.path.abspath(__file__))
    if not os.path.exists(os.path.join(SITE, "demo.db")):
        subprocess.run([sys.executable, os.path.join(mock, "seed_demo.py"), SITE], cwd=SITE, env=env, check=True)
    if not os.path.isdir(os.path.join(SITE, "Master Templates")):      # mock BarTender templates
        subprocess.run([sys.executable, os.path.join(mock, "seed_templates.py"), SITE], cwd=SITE, env=env, check=True)
    if opts["host"] == "0.0.0.0":
        print("\n".join(lan_message(lan_addresses(), PORT)), flush=True)
    os.chdir(SITE)
    return subprocess.call([sys.executable, "app.py"], env=env)


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))

"""The whole update as it happens on the host PC, with the real update.bat and revert.bat of released versions.

    python tests/update_rehearsal.py <new empty folder> <version> [<version>...]

Installs the first version in a folder of its own, starts it, makes a job, then runs update.bat for each next version and
last for this commit. Then revert.bat. GitHub is replaced by a small server on this PC that offers the release; nothing else
is faked. The Tests workflow runs it on Windows. On Linux there are no .bat files, so update.py is run the way they do.
"""
import http.server
import io
import json
import os
import re
import shutil
import sqlite3
import subprocess
import sys
import threading
import time
import urllib.request
import zipfile

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
WINDOWS = os.name == "nt"
PORT = 5997
NEW = "99.0.0"                                          # this commit, as a version newer than any
UPC = "012345678905"
offered = {}                                            # what "GitHub" has: version and zip
web = urllib.request.build_opener(urllib.request.ProxyHandler({}))


def git(*args):
    return subprocess.run(["git", "-C", REPO, *args], check=True, stdout=subprocess.PIPE).stdout


def release_zip(version):
    """What GitHub makes of a tag. This commit gets a version number of its own."""
    data = git("archive", "--format=zip", "--prefix=repo-abc/", "HEAD" if version == NEW else "v" + version)
    if version != NEW:
        return data
    out = io.BytesIO()
    with zipfile.ZipFile(io.BytesIO(data)) as a, zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as b:
        for i in a.infolist():
            text = a.read(i)
            if i.filename == "repo-abc/VERSION":
                text = NEW.encode()
            if i.filename == "repo-abc/app.py":
                text = re.sub(rb'(?m)^APP_VERSION = "[^"]+"', b'APP_VERSION = "' + NEW.encode() + b'"', text)
            if i.filename == "repo-abc/CHANGELOG.md":            # a window shows any character, the file it is written to here doesn't
                text = text.decode("utf-8").encode("ascii", "replace")
            b.writestr(i, text)
    return out.getvalue()


class GitHub(http.server.BaseHTTPRequestHandler):
    def do_GET(self):
        body = json.dumps([{"name": "v" + offered["version"]}]).encode() if self.path.startswith("/tags") else offered["zip"]
        self.send_response(200)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *a):
        pass


def ask(path, body=None, headers=None):
    req = urllib.request.Request(f"http://127.0.0.1:{PORT}{path}", None if body is None else json.dumps(body).encode(),
                                 {"Content-Type": "application/json", **(headers or {})})
    with web.open(req, timeout=20) as r:
        return json.load(r)


def check(what, ok, more=""):
    print(("  ok    " if ok else "  FAIL  ") + what, "" if ok else more, flush=True)
    if not ok:
        raise SystemExit(1)


def bat(root, name, *args, keys=""):
    """Double-click a .bat: from another folder, with what the person types. Returns everything it printed."""
    log = os.path.join(os.path.dirname(root), "output.txt")
    if WINDOWS:
        paths = " ".join(f'"{x}"' for x in (os.path.join(root, *name.split("/")), *args))
        cmd = f'cmd /s /c "{paths}"'                                # cmd drops the outer quotes and keeps the ones around each path
    else:
        tool = {"update.bat": "update", "revert.bat": "revert"}[name]
        shutil.copyfile(os.path.join(root, "update.py"), os.path.join(os.path.dirname(root), "copy_of_update.py"))
        cmd = [sys.executable, "-I", os.path.join(os.path.dirname(root), "copy_of_update.py"), root] + ["revert"] * (tool == "revert")
    with open(log, "wb") as out:
        p = subprocess.run(cmd, cwd=os.path.dirname(root), input=keys.encode(), stdout=out, stderr=subprocess.STDOUT, timeout=420)
    with open(log, encoding="utf-8", errors="replace") as fh:
        text = fh.read()
    print("\n".join("      | " + ln for ln in text.splitlines() if ln.strip() and "[DB]" not in ln), flush=True)
    return p.returncode, text


def start(root):
    if WINDOWS:
        subprocess.Popen(["cmd", "/c", r".\run.bat"], cwd=root, creationflags=subprocess.CREATE_NEW_CONSOLE)
    else:
        subprocess.Popen([sys.executable, "app.py"], cwd=root, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


def running(root, version, already=True):
    """Wait until the app answers, and say whether it is the right version. On Windows the updater must have started it."""
    if not WINDOWS or not already:
        start(root)
    for _ in range(90):
        try:
            return ask("/api/meta")["version"] == version
        except OSError:
            time.sleep(1)
    return False


def window_open(root):
    """Whether launcher.py's window answers. If it can't open, run.bat starts the app in a command window instead."""
    code = "import launcher as L; print(L.OneWindow(L.own_folder(L.ROOT)).tell('show'))"
    return subprocess.run([sys.executable, "-c", code], cwd=root, stdout=subprocess.PIPE, text=True).stdout.strip() == "True"


def stop(root):
    with open(os.path.join(root, ".stop-token"), encoding="utf-8") as fh:
        ask("/api/host/stop", {}, {"X-Stop-Token": fh.read().strip()})
    time.sleep(3)


def job(n):
    return ask("/api/jobs", {"customer": "Acme", "title": f"Item {n}", "job_ticket": f"T{n}", "upc": UPC, "quantity": 100,
                             "lpr": 50, "overage_pct": 0})["job"]["start_serial"]


def db_version(root):
    conn = sqlite3.connect(os.path.join(root, "local.db"))
    try:
        return conn.execute("PRAGMA user_version").fetchone()[0]
    finally:
        conn.close()


def app_files(root):
    """{name: bytes} of the app itself, without data and what Python or the app makes while it runs."""
    out, data = {}, {"config.ini", "local.db", "serial_registry", "backups", "template_thumbnails", ".update.json", ".stop-token"}
    for folder, _dirs, names in os.walk(root):
        for n in names:
            rel = os.path.relpath(os.path.join(folder, n), root).replace("\\", "/")
            if rel.split("/")[0] not in data and not rel.startswith("local.db") and "__pycache__" not in rel:
                with open(os.path.join(folder, n), "rb") as fh:
                    out[rel] = fh.read()
    return out


def use_local_github(root, port):
    """The one change to the installed updater: where it looks for releases."""
    path = os.path.join(root, "update.py")
    with open(path, encoding="utf-8", newline="") as fh:
        text = fh.read()
    new = re.sub(r'(?m)^API = f?"[^"]+"', f'API = "http://127.0.0.1:{port}"', text)
    check("the installed updater is pointed at the local release", new != text)
    with open(path, "w", encoding="utf-8", newline="") as fh:
        fh.write(new)


def main(base, versions):
    os.environ.update(JM_NO_BROWSER="1", NO_PROXY="127.0.0.1", no_proxy="127.0.0.1",
                      PYTHONIOENCODING="utf-8")               # output goes to a file here, not to a window
    root = os.path.join(os.path.abspath(base), "Job Manager")                     # a space, as on many PCs
    os.environ["JM_DESKTOP"] = os.path.join(os.path.abspath(base), "desktop")      # not this PC's own desktop
    os.makedirs(os.environ["JM_DESKTOP"])
    os.makedirs(root)                                                            # must be new: never an install that exists
    customers = os.path.join(os.path.abspath(base), "customers")
    os.makedirs(customers)
    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), GitHub)
    threading.Thread(target=server.serve_forever, daemon=True).start()

    print(f"\n== {versions[0]} installed by hand", flush=True)
    with zipfile.ZipFile(io.BytesIO(git("archive", "--format=zip", "v" + versions[0]))) as z:
        z.extractall(root)
    with open(os.path.join(root, "config.ini"), "w", encoding="utf-8") as fh:
        fh.write(f"[paths]\ndatabase =\nserial_registry =\nz_drive_base = {customers}\n[server]\nhost = 127.0.0.1\nport = {PORT}\n"
                 f"[proofs]\nregistry = {os.path.join(root, 'none', 'none.xlsx')}\nauto_print = 0\nprint_command = rem\n"
                 "[printing]\nroll_sheet = off\n[updates]\ncheck = no\n")
    subprocess.run([sys.executable, "app.py", "--create-database"], cwd=root, check=True, stdout=subprocess.DEVNULL)
    check("the app runs", running(root, versions[0], already=False))
    n, serial = 1, 26_000_000_001
    check("a job gets the first serials", job(n) == serial)

    for old, new in zip(versions, versions[1:] + [NEW]):
        listed = set()                                   # an update only removes what an earlier update wrote down
        if os.path.isfile(os.path.join(root, ".update.json")):
            with open(os.path.join(root, ".update.json"), encoding="utf-8") as fh:
                listed = set(json.load(fh)["files"])
        print(f"\n== update.bat: {old} to {'this commit' if new == NEW else new} ({'has updated before' if listed else 'first update ever'})", flush=True)
        use_local_github(root, server.server_address[1])
        offered.update(version=new, zip=release_zip(new))
        before, before_db = app_files(root), db_version(root)
        code, text = bat(root, "update.bat", keys="Y\r\n\r\n")
        check("update.bat says Done", "Done." in text if WINDOWS else "The update stopped" not in text and code == 0, code)
        with zipfile.ZipFile(io.BytesIO(offered["zip"])) as z:
            wanted = {i.filename.partition("/")[2]: z.read(i) for i in z.infolist() if not i.is_dir()}
        now = app_files(root)
        check("every file of the release is in place", all(now.get(k) == v for k, v in wanted.items()),
              [k for k, v in wanted.items() if now.get(k) != v][:5])
        gone = set(before) - set(wanted)
        check(f"{len(gone & listed)} old files are removed", not gone & listed & set(now))
        check(f"{len(gone - listed)} files no update wrote down are left alone", gone - listed <= set(now))
        check("the app is running again, on the new version", running(root, new))
        if WINDOWS and new == NEW:
            check("run.bat opened the Job Manager window", window_open(root))
            for _ in range(30):
                if os.listdir(os.environ["JM_DESKTOP"]):
                    break
                time.sleep(1)
            check("the Job Manager icon is on the desktop", os.listdir(os.environ["JM_DESKTOP"]) == ["Job Manager.lnk"])
        n, serial = n + 1, serial + 100
        check("the next job continues the serials", job(n) == serial)
        check("the earlier jobs are there", len(ask("/api/jobs")["jobs"]) == n)

    if WINDOWS:
        print("\n== the .bat files for the tools, on this commit", flush=True)
        stop(root)
        zips = [os.path.join(d, f) for d, _s, fs in os.walk(os.path.join(root, "backups")) for f in fs if f.startswith("backup_") and f.endswith(".zip")]
        old_app = os.path.join(os.path.abspath(base), "old app")
        shutil.copytree(root, old_app, ignore=shutil.ignore_patterns("backups"))
        for name, arg, keys, says in (("restore_backup.bat", max(zips), "N", "Restore preview"), ("tools/import_old.bat", old_app, "3N", "Preview")):
            code, text = bat(root, name, arg, keys=keys)
            check(f"{name} finds its script and shows its preview", code == 0 and says in text and "Traceback" not in text
                  and "can't open file" not in text, code)
        check("the app starts again", running(root, NEW, already=False))

    print(f"\n== revert.bat: back to {versions[-1]}", flush=True)
    updated, new_db = app_files(root), db_version(root)
    code, text = bat(root, "revert.bat", keys="Y\r\n\r\n")
    if new_db == before_db:
        check("revert.bat says Done", "Done." in text if WINDOWS else "Going back stopped" not in text and "Can't go back" not in text, code)
        check("every file is exactly as before the update", app_files(root) == before)
        check("the old version runs", running(root, versions[-1]))
    else:                                                # a job was made since, and the old version can't read this database
        check(f"revert.bat won't go back: the database went from version {before_db} to {new_db} and has new work",
              "Can't go back" in text and "work was entered since" in text, code)
        check("every file is still the new version's", app_files(root) == updated)
        check("the database was not touched", db_version(root) == new_db)
        check("the new version runs", running(root, NEW))
    n, serial = n + 1, serial + 100
    check("serials still continue, none used twice", job(n) == serial)
    check("no job was lost", len(ask("/api/jobs")["jobs"]) == n)
    stop(root)
    print("\nAll good.")


if __name__ == "__main__":
    main(sys.argv[1], sys.argv[2:])

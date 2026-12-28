"""
update.py: install the latest release, or go back to the one before
===================================================================
Run by update.bat and revert.bat on the host PC, from a temporary copy so it can replace itself.
Standard library only. It never imports the app: the installed copy is asked for its paths, its
backup and its database upgrade in short child processes.

Your data is never replaced. Before an update the old app files and a copy of the database go to
backups/before-update-<version>-<time>/, and .update.json remembers what the update changed.

Going back is easy while the database version is the same. If the update changed the database, the
saved copy goes back only when nothing was entered since; otherwise revert stops, because it would
lose jobs and the record of their serials.
"""
import http.client
import json
import os
import re
import shutil
import socket
import sqlite3
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.request
import zipfile
import zlib
from contextlib import closing

REPO = "Nima-Mohammadzadeh/StarPort-JobManager"
API = f"https://api.github.com/repos/{REPO}"
STATE = ".update.json"
STOP_TOKEN = ".stop-token"                                  # written by the app at start (host_stop.py)
PROTECTED = {"config.ini", "serial_registry", "backups", "template_thumbnails", "label_fonts", STATE}
OWN_FILES = {"update.py", "update.bat", "revert.bat"}      # kept even if a release doesn't have them
MUST_HAVE = {"VERSION", "app.py", "config.py", "run.bat", "requirements.txt"}
REBUILT_TABLES = {"btw_templates"}                         # the app refills it from the template folders
KEEP_SAVED = 5


class UpdateError(Exception):
    """Something the person at the PC should read as it is."""


# ── The release ───────────────────────────────────────────────────────────────
def parse_version(text):
    m = re.fullmatch(r"v?(\d+)\.(\d+)\.(\d+)", (text or "").strip())
    return tuple(int(n) for n in m.groups()) if m else None


def _open(url):
    request = urllib.request.Request(url, headers={"User-Agent": "job-manager-updater"})
    return urllib.request.urlopen(request, timeout=30)


def _offline(e):
    if getattr(e, "code", None) in (403, 429):
        return UpdateError("GitHub is refusing requests from this network for now. Try again in an hour.")
    return UpdateError(f"Could not reach GitHub. Check the internet connection and try again. ({e})")


def get_json(url):
    try:
        with _open(url) as r:
            return json.load(r)
    except (OSError, ValueError, http.client.HTTPException) as e:
        raise _offline(e) from e


def latest_release():
    """(tag, version) of the highest X.Y.Z or vX.Y.Z tag."""
    tags = [t["name"] for t in get_json(f"{API}/tags?per_page=100")]
    tags = [t for t in tags if parse_version(t)]
    if not tags:
        raise UpdateError("GitHub has no tagged release to install.")
    best = max(tags, key=parse_version)
    return best, ".".join(map(str, parse_version(best)))


def download(tag, dest):
    path = os.path.join(dest, "release.zip")
    try:
        with _open(f"{API}/zipball/refs/tags/{tag}") as r, open(path, "wb") as fh:
            shutil.copyfileobj(r, fh)
    except (OSError, http.client.HTTPException) as e:
        raise _offline(e) from e
    return path


def is_protected(name, protected):
    top = name.split("/")[0].lower()
    return top in protected or top in PROTECTED or top.startswith("local.db")


def unpack(zip_path, dest, version, protected):
    """Check the whole zip, then extract it without its top folder. Returns the file names."""
    try:
        with zipfile.ZipFile(zip_path) as z:
            if z.testzip():
                raise UpdateError("The download is damaged. Nothing was changed. Try again.")
            files = {}
            for info in z.infolist():
                name = info.filename.partition("/")[2]
                if info.is_dir() or not name:
                    continue
                if name.startswith("/") or "\\" in name or ":" in name or ".." in name.split("/"):
                    raise UpdateError(f"The release has a file with an unsafe path: {name}")
                if is_protected(name, protected):
                    raise UpdateError(f"The release contains {name}, which would replace your own data. Nothing was changed.")
                files[name] = info
            missing = MUST_HAVE - set(files)
            if missing:
                raise UpdateError("The release is incomplete. Missing: " + ", ".join(sorted(missing)))
            found = z.read(files["VERSION"]).decode("utf-8", "replace").strip()
            if found != version:
                raise UpdateError(f"The release tagged {version} says it is version {found}. Fix the tag, then try again.")
            for name, info in files.items():
                target = os.path.join(dest, *name.split("/"))
                os.makedirs(os.path.dirname(target), exist_ok=True)
                with z.open(info) as src, open(target, "wb") as out:
                    shutil.copyfileobj(src, out)
            return sorted(files)
    except (zipfile.BadZipFile, zlib.error, EOFError) as e:
        raise UpdateError("The download is damaged. Nothing was changed. Try again.") from e


def changes_between(changelog, old, new):
    """The changelog sections after `old`, up to and including `new`."""
    out, keep = [], False
    for line in changelog.splitlines():
        m = re.match(r"## \[([^\]]+)\]", line)
        if m:
            v = parse_version(m.group(1))
            keep = bool(v) and parse_version(old) < v <= parse_version(new)
        if keep:
            out.append(line)
    return "\n".join(out).strip()


# ── The installed app ─────────────────────────────────────────────────────────
def installed_version(root):
    try:
        with open(os.path.join(root, "VERSION"), encoding="utf-8") as fh:
            version = fh.read().strip()
    except OSError:
        version = ""
    if not parse_version(version):
        raise UpdateError("This does not look like a Job Manager folder: it has no VERSION file.")
    return version


def run_in_app(root, code, *args):
    """Run a line of Python inside the installed app's folder. Returns its last line of output."""
    env = dict(os.environ, PYTHONIOENCODING="utf-8")
    r = subprocess.run([sys.executable, "-c", code, *args], cwd=root, env=env, stdout=subprocess.PIPE,
                       stderr=subprocess.STDOUT, text=True, encoding="utf-8", errors="replace")
    lines = r.stdout.strip().splitlines()
    if r.returncode:
        raise UpdateError("\n".join(lines[-6:]) or "The installed app gave no reason.")
    return lines[-1] if lines else ""


def app_paths(root):
    return json.loads(run_in_app(root, "import json, config as c; print(json.dumps("
                                       "{'db': c.DB_PATH, 'registry': c.SERIAL_REGISTRY_DIR, 'host': c.HOST, 'port': c.PORT}))"))


def backup(root, label):
    """The app's own backup, with the app closed. The journal folder is set first so it is in the zip."""
    run_in_app(root, "import sys, app; app.SS.set_journal_dir(app.get_settings()['backup_dir']); "
                     "r = app.make_backup(sys.argv[1]); print(r.get('error') or r['file']); sys.exit(not r['success'])", label)


def upgrade_database(root):
    run_in_app(root, "import app; app.init_db()")


def install_requirements(root, release):
    r = subprocess.run([sys.executable, "-m", "pip", "install", "--quiet", "--disable-pip-version-check",
                        "-r", os.path.join(release, "requirements.txt")])
    if r.returncode:
        raise UpdateError("Installing the Python packages failed (see above).")


def hold_port(host, port, wait=600):
    """Wait for the app to close, then keep its port so it can't be opened until the work is done."""
    deadline, told = time.time() + wait, False
    while True:
        s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        try:
            if hasattr(socket, "SO_EXCLUSIVEADDRUSE"):
                s.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
            s.bind((host, port))
            return s
        except OSError:
            s.close()
        if not told:
            print("\n  >> Close the Job Manager window now. This continues by itself.")
            told = True
        if time.time() > deadline:
            raise UpdateError("Job Manager is still open, so nothing was changed. Close its window and try again.")
        time.sleep(0.2)


def request_stop(root, host, port):
    """Ask the running app to finish its saves and close. False when it can't be asked (not running, or an
    older version), so the person closes the window instead."""
    try:
        with open(os.path.join(root, STOP_TOKEN), encoding="utf-8") as fh:
            token = fh.read().strip()
    except OSError:
        return False
    target = "127.0.0.1" if host in ("0.0.0.0", "") else host
    conn = http.client.HTTPConnection(target, port, timeout=90)        # straight to the app, never through a proxy
    try:
        conn.request("POST", "/api/host/stop", headers={"X-Stop-Token": token})
        status = conn.getresponse().status
    except (OSError, http.client.HTTPException):
        return False
    finally:
        conn.close()
    if status == 409:
        raise UpdateError("Job Manager is still busy saving, so nothing was changed. Try again in a minute.")
    if status != 200:
        return False
    deadline = time.time() + 15
    while time.time() < deadline:                                      # wait for it to be gone
        try:
            socket.create_connection((target, port), timeout=1).close()
        except OSError:
            break
        time.sleep(0.2)
    return True


def port_free(host, port):
    """True when nothing answers on the app's port."""
    try:
        socket.create_connection(("127.0.0.1" if host in ("0.0.0.0", "") else host, port), timeout=1).close()
        return False
    except OSError:
        return True


def reopen(root, paths, wait=75):
    """Start the app again after closing it led nowhere. Waits, as it may still be finishing its saves."""
    print("\nReopening Job Manager...")
    deadline = time.time() + wait
    while time.time() < deadline:
        if port_free(paths["host"], paths["port"]):
            start(root, paths["host"], paths["port"])
            return
        time.sleep(1)


def close_app(root, paths, check):
    """Close the app and keep its port until the work is done. check() runs once it is closed."""
    print("Closing Job Manager. Keep this window open until it says Done.")
    stopped, port = False, None
    try:
        stopped = request_stop(root, paths["host"], paths["port"])
        port = hold_port(paths["host"], paths["port"])
        check()
    except BaseException as e:
        if port:
            port.close()
        # Ctrl+C can land while the app is still answering the request to stop, so that counts too.
        if stopped or isinstance(e, KeyboardInterrupt):
            reopen(root, paths)
        raise
    return port


def start(root, host, port):
    """Open run.bat in its own window. True once the app answers."""
    if os.name != "nt":
        print("  Start Job Manager with run.sh.")
        return True
    subprocess.Popen(["cmd", "/c", r".\run.bat"], cwd=root, creationflags=subprocess.CREATE_NEW_CONSOLE)
    target = "127.0.0.1" if host in ("0.0.0.0", "") else host
    deadline = time.time() + 120
    while time.time() < deadline:
        try:
            socket.create_connection((target, port), timeout=1).close()
            return True
        except OSError:
            time.sleep(1)
    return False


# ── The database ──────────────────────────────────────────────────────────────
def copy_db(src, dest):
    """A consistent copy with SQLite's own backup, which also takes care of -wal files."""
    with closing(sqlite3.connect(src, timeout=15)) as a, closing(sqlite3.connect(dest, timeout=15)) as b:
        a.backup(b)


def db_version(path):
    with closing(sqlite3.connect(path, timeout=15)) as conn:
        return conn.execute("PRAGMA user_version").fetchone()[0]


def has_jobs(path):
    if not os.path.isfile(path) or not os.path.getsize(path):
        return False
    try:
        with closing(sqlite3.connect(path, timeout=15)) as conn:
            return bool(conn.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='jobs'").fetchone())
    except sqlite3.DatabaseError:
        return False


def same_data(a, b):
    """True when both databases hold the same tables and rows (leaving out what the app rebuilds)."""
    def tables(conn):
        rows = conn.execute("SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%'")
        return {r[0] for r in rows} - REBUILT_TABLES
    with closing(sqlite3.connect(a, timeout=15)) as x, closing(sqlite3.connect(b, timeout=15)) as y:
        names = tables(x)
        return names == tables(y) and all(
            sorted(map(repr, x.execute(f'SELECT * FROM "{n}"'))) == sorted(map(repr, y.execute(f'SELECT * FROM "{n}"')))
            for n in names)


# ── App files ─────────────────────────────────────────────────────────────────
def _path(root, name):
    return os.path.join(root, *name.split("/"))


def place(src, dest):
    """Copy a file into place in one move, so a file is never half written."""
    os.makedirs(os.path.dirname(dest), exist_ok=True)
    part = dest + ".new"
    try:
        shutil.copyfile(src, part)
        os.replace(part, dest)
    finally:
        if os.path.exists(part):
            os.remove(part)


def _same_file(a, b):
    with open(a, "rb") as x, open(b, "rb") as y:
        return x.read() == y.read()


def read_state(root):
    try:
        with open(os.path.join(root, STATE), encoding="utf-8") as fh:
            return json.load(fh)
    except (OSError, ValueError):
        return None


def write_state(root, state):
    part = os.path.join(root, STATE + ".part")
    with open(part, "w", encoding="utf-8") as fh:
        json.dump(state, fh, indent=1)
    os.replace(part, os.path.join(root, STATE))


def apply_files(root, release, files, saved, old, new, protected):
    """Save every file that changes, write down what changes, then change it."""
    before = read_state(root)
    replaced = [n for n in files if os.path.exists(_path(root, n)) and not _same_file(_path(root, n), _path(release, n))]
    added = [n for n in files if not os.path.exists(_path(root, n))]
    removed = [n for n in (before or {}).get("files", []) if n not in files and n not in OWN_FILES
               and not is_protected(n, protected) and os.path.exists(_path(root, n))]
    for n in replaced + removed:
        place(_path(root, n), _path(os.path.join(saved, "files"), n))
    if before:
        shutil.copyfile(os.path.join(root, STATE), os.path.join(saved, "state.json"))
    state = {"from": old, "to": new, "saved": os.path.relpath(saved, root).replace("\\", "/"),
             "replaced": replaced, "added": added, "removed": removed, "files": files}
    write_state(root, state)                     # without "done": until the update finishes, only revert.bat may run
    for n in replaced + added:
        place(_path(release, n), _path(root, n))
    for n in removed:
        os.remove(_path(root, n))


def put_back(root, state, db=None):
    """Undo apply_files. With db, the saved database goes back too. Safe to run again if it is interrupted."""
    saved = _path(root, state["saved"])
    write_state(root, {**state, "done": False})
    if db:
        copy_db(os.path.join(saved, "database.db"), db)
    for n in state["replaced"] + state["removed"]:
        old = _path(os.path.join(saved, "files"), n)
        if not os.path.exists(_path(root, n)) or not _same_file(old, _path(root, n)):      # an untouched file may be in use
            place(old, _path(root, n))
    for n in state["added"]:
        if os.path.exists(_path(root, n)):
            os.remove(_path(root, n))
    earlier = os.path.join(saved, "state.json")
    if os.path.exists(earlier):
        place(earlier, os.path.join(root, STATE))
    else:
        os.remove(os.path.join(root, STATE))


def still_the_same(root, version, state):
    """After waiting for the app to close: stop if another update window did its work meanwhile."""
    if installed_version(root) != version or read_state(root) != state:
        raise UpdateError("Another update window changed this install meanwhile. Nothing more was changed.")


# ── The two buttons ───────────────────────────────────────────────────────────
def check_folder(root):
    """The installed version and its paths, or a refusal before anything happens."""
    version = installed_version(root)
    if os.path.exists(os.path.join(root, ".git")):
        raise UpdateError("This folder is a git copy (it has a hidden .git folder), so it was left alone.\n"
                          "If this is your live Job Manager, rename .git to git-old and try again.")
    if not os.path.isfile(os.path.join(root, "config.ini")):
        raise UpdateError("This folder has no config.ini, so it is not your Job Manager install.")
    paths = app_paths(root)
    if not has_jobs(paths["db"]):
        raise UpdateError(f"No Job Manager database was found at {paths['db']}.")
    return version, paths


def protected_names(root, paths):
    """First folder or file name of any data location set inside the app folder."""
    names = set()
    for p in (paths["db"], paths["registry"]):
        try:
            rel = os.path.relpath(p, root).replace("\\", "/")
        except ValueError:                       # on another drive
            continue
        if not rel.startswith(".."):
            names.add(rel.split("/")[0].lower())
    return names


def new_saved_folder(root, version):
    base = os.path.join(root, "backups", f"before-update-{version}-{time.strftime('%Y%m%d-%H%M%S')}")
    path, n = base, 2
    while os.path.exists(path):
        path, n = f"{base}-{n}", n + 1
    os.makedirs(path)
    return path


def drop_old_saves(root):
    """Keep the newest saves. Only folders this tool made are looked at."""
    folder = os.path.join(root, "backups")
    saves = [d for d in os.listdir(folder) if re.fullmatch(r"before-update-\d+\.\d+\.\d+-\d{8}-\d{6}(-\d+)?", d)]
    saves.sort(key=lambda d: os.path.getmtime(os.path.join(folder, d)))
    for d in saves[:-KEEP_SAVED]:
        shutil.rmtree(os.path.join(folder, d), ignore_errors=True)


def ask(question):
    try:
        return input(f"\n{question} [Y/N] ").strip().lower() in ("y", "yes")
    except EOFError:
        return False


def finish(root, paths, version):
    print("Starting Job Manager...")
    if start(root, paths["host"], paths["port"]):
        print(f"\nDone. Job Manager {version} is running.")
        return 0
    print(f"\nJob Manager {version} is installed but has not answered yet. Look at its window, or start run.bat.")
    return 1


def _reason(e):
    return str(e) if isinstance(e, UpdateError) else f"{type(e).__name__}: {e}"


def update(root, confirmed=False):
    """confirmed: already agreed to in the browser of another PC (app.py), so nothing is asked here."""
    try:
        old, paths = check_folder(root)
        state = read_state(root)
        if state and not state.get("done"):
            raise UpdateError("The last update or revert did not finish. Run revert.bat first, then update.bat.")
        print("Looking for the latest release...")
        tag, new = latest_release()
        print(f"\n  Installed: {old}\n  Latest:    {new}")
        if parse_version(new) <= parse_version(old):
            print("\nJob Manager is up to date.")
            return 0
        protected = protected_names(root, paths)
        with tempfile.TemporaryDirectory(prefix="jobmanager_") as tmp:
            print("\nDownloading...")
            release = os.path.join(tmp, "release")
            files = unpack(download(tag, tmp), release, new, protected)
            try:
                with open(os.path.join(release, "CHANGELOG.md"), encoding="utf-8") as fh:
                    print("\n" + changes_between(fh.read(), old, new))
            except OSError:
                pass
            if not confirmed and not ask(f"Update to {new}? Everyone is disconnected while it runs."):
                print("Nothing was changed.")
                return 0
            still_the_same(root, old, state)        # before closing an app another window just started
            port = close_app(root, paths, lambda: still_the_same(root, old, state))
            try:
                return _update_closed(root, paths, release, files, old, new, protected, port)
            finally:
                port.close()
    except (UpdateError, OSError, sqlite3.Error) as e:
        print(f"\nThe update stopped: {_reason(e)}")
        return 1


def _update_closed(root, paths, release, files, old, new, protected, port):
    """The part of an update that runs while the app is closed."""
    db, saved = paths["db"], None
    try:
        print("Backing up...")
        backup(root, "before-update")
        print("Installing...")
        install_requirements(root, release)
        saved = new_saved_folder(root, old)
        copy_db(db, os.path.join(saved, "database.db"))
        apply_files(root, release, files, saved, old, new, protected)
        upgrade_database(root)
        copy_db(db, os.path.join(saved, "after.db"))
        write_state(root, {**read_state(root), "done": True})
    except (UpdateError, OSError, sqlite3.Error) as e:
        print(f"\nThe update stopped: {_reason(e)}")
        state = read_state(root)
        if saved and state and _path(root, state["saved"]) == _path(root, os.path.relpath(saved, root).replace("\\", "/")):
            try:
                put_back(root, state, db)
            except (OSError, sqlite3.Error) as again:
                print(f"Going back to {old} did not finish: {again}\nDo not start Job Manager. "
                      f"Close anything using its folder, then run revert.bat.\nThe old files are in {saved}")
                return 1
        print(f"Version {old} is still installed and your data is unchanged.")
        port.close()
        finish(root, paths, old)
        return 1
    drop_old_saves(root)
    port.close()
    code = finish(root, paths, new)
    print("To go back to the version before, run revert.bat.")
    return code


def revert(root):
    try:
        state = read_state(root)
        if not state or not os.path.isfile(os.path.join(_path(root, state["saved"]), "database.db")):
            raise UpdateError("There is no saved version to go back to.")
        version, paths = check_folder(root)
        if version not in (state["from"], state["to"]):
            raise UpdateError(f"Version {version} was not installed by update.bat, so revert.bat can't undo it.")
        print(f"\n  Installed: {state['to']}\n  Go back to: {state['from']}")
        if not ask(f"Go back to {state['from']}? Everyone is disconnected while it runs."):
            print("Nothing was changed.")
            return 0
        still_the_same(root, version, state)
        port = close_app(root, paths, lambda: still_the_same(root, version, state))
        try:
            return _revert_closed(root, paths, state, port)
        finally:
            port.close()
    except (UpdateError, OSError, sqlite3.Error) as e:
        print(f"\nGoing back stopped: {_reason(e)}")
        return 1


def _revert_closed(root, paths, state, port):
    db, saved = paths["db"], _path(root, state["saved"])
    restore_db = db_version(db) != db_version(os.path.join(saved, "database.db"))
    if restore_db:
        after = os.path.join(saved, "after.db")
        if not os.path.isfile(after) or not same_data(after, db):
            why = ("work was entered since" if os.path.isfile(after)
                   else "the update did not finish, so it can't tell whether work was entered since")
            print(f"\nCan't go back to {state['from']}: this update changed the database, and {why}."
                  "\nGoing back would lose that work and the record of its serials. Nothing was changed."
                  "\nPublish a fixed release and run update.bat instead.")
            port.close()
            finish(root, paths, state["to"])
            return 1
    print("Backing up...")
    try:
        backup(root, "before-revert")
    except UpdateError as e:                     # a broken new version must not block the way back
        copy_db(db, os.path.join(saved, "before-revert.db"))
        print(f"  The app's own backup failed ({e}).\n  A copy of the database was saved in {saved} instead.")
    print("Putting the old version back...")
    put_back(root, state, db if restore_db else None)
    port.close()
    return finish(root, paths, state["from"])


if __name__ == "__main__":
    root, words = os.path.abspath(sys.argv[1]), sys.argv[2:]
    try:
        sys.exit(revert(root) if "revert" in words else update(root, confirmed="confirmed" in words))
    except KeyboardInterrupt:
        sys.exit("\nStopped.")

"""
updater.py — installs a new Job Manager from the Updates folder (start it with update.bat, on the host PC)
==========================================================================================================
    python updater.py             look now, offer the update, then keep watching
    python updater.py --once      look once and close
    python updater.py --once --yes    install without asking

What an install does, in order. Until "Copy", nothing in the app folder has changed:
  1. Copy the zip to this PC, test it, and check that every Python file in it can run here.
  2. Ask the running app to finish what it is doing (saves, serials, printing, backups) and close.
  3. Keep a copy of the current app files and the database in update_backups/.
  4. Install any missing Python packages.
  5. Copy the new files in, start the app, and wait for it to answer with the new version.
If any step fails, the old files go back and the old version starts again. A window closed or a PC switched off
half-way is put right the next time the updater starts.

Never written: config.ini, the serial registry, backups, template pictures and label fonts. The database is only
ever put back to its copy when the new version changed it and then did not start, and only if no work was saved in
between. Only Python's own library is used, so the updater works even when the app doesn't start.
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
import zipfile
from datetime import datetime

import updates

HERE = os.path.dirname(os.path.abspath(__file__))
WINDOWS = os.name == "nt"
BACKUPS = "update_backups"
KEEP_BACKUPS = 5
STOP_WAIT = 300                # a backup to the share can be running
START_WAIT = 180               # the first start may upgrade the database
ASK_AGAIN = 3600               # after "not now"

# This PC's own data. An update never writes these, even if a zip has them.
KEEP = {"config.ini", "serial_registry", "backups", "template_thumbnails", "label_fonts", BACKUPS}
KEEP_PATTERN = re.compile(r"local\.db|restore_safety_|update\.(stop|lock)|.*\.(db|sqlite3)(-wal|-shm)?$", re.I)
# In the repository, but not needed on the host.
NOT_NEEDED = {".git", ".github", ".claude", ".gitignore", ".gitattributes", "tests", "mock_demo", "screenshots", "tasks"}


class UpdateError(Exception):
    """The update can't go on. The message is for the person at the keyboard."""


def say(text=""):
    print(text, flush=True)


# ── the package ───────────────────────────────────────────────────────────────
def app_files(names, top):
    """{path in the app folder: name in the zip} for the files to install. Refuses a path outside the folder."""
    out = {}
    for name in names:
        rel = name[len(top):]
        if not name.startswith(top) or not rel or name.endswith("/"):
            continue
        parts = rel.split("/")
        if "\\" in rel or ":" in rel or any(p in ("", ".", "..") for p in parts):
            raise UpdateError(f"The zip has a file with an unsafe name: {name}")
        first = parts[0].lower()
        if first in KEEP or first in NOT_NEEDED or KEEP_PATTERN.match(first) or "__pycache__" in parts:
            continue
        out[rel] = name
    return out


def open_package(pkg, workdir):
    """Copy the zip here, check all of it and unpack it into workdir/new. Returns the list of files."""
    local = os.path.join(workdir, "update.zip")
    try:
        shutil.copyfile(pkg["path"], local)
        with zipfile.ZipFile(local) as z:
            bad = z.testzip()
            if bad:
                raise UpdateError(f"The zip is damaged ({bad}). Copy it to the Updates folder again.")
            names = z.namelist()
            top = updates.top_folder(set(names))
            if top is None:
                raise UpdateError("The zip is not a Job Manager update.")
            files = app_files(names, top)
            new = os.path.join(workdir, "new")
            for rel, name in files.items():
                dest = os.path.join(new, *rel.split("/"))
                os.makedirs(os.path.dirname(dest), exist_ok=True)
                with open(dest, "wb") as fh:
                    fh.write(z.read(name))
    except (OSError, zipfile.BadZipFile, RuntimeError, NotImplementedError) as e:
        raise UpdateError(f"The zip could not be read ({e}). It may still be copying. Try again in a minute.") from e
    if updates.installed_version(new) != pkg["version"]:
        raise UpdateError(f"The zip says version {pkg['version']}, but its app.py says "
                          f"{updates.installed_version(new)}. It was not put together correctly.")
    for rel in files:
        if rel.endswith(".py"):
            with open(os.path.join(new, *rel.split("/")), "rb") as fh:
                try:
                    compile(fh.read(), rel, "exec")
                except (SyntaxError, ValueError) as e:
                    raise UpdateError(f"{rel} can't run on this PC's Python {sys.version.split()[0]}: {e}") from e
    return sorted(files)


# ── the running app ───────────────────────────────────────────────────────────
def address(root):
    cfg = updates.read_config(root)
    host = cfg.get("server", "host", fallback="").strip()
    return ("127.0.0.1" if host in ("", "0.0.0.0", "::") else host,
            int(cfg.get("server", "port", fallback="").strip() or 5050))


def listening(root):
    try:
        with socket.create_connection(address(root), timeout=3):
            return True
    except OSError:
        return False


def running_version(root):
    """The version the running app reports, or None. Apps from before the updater only have /api/meta."""
    for path in ("/api/version", "/api/meta"):
        conn = http.client.HTTPConnection(*address(root), timeout=30)
        try:
            conn.request("GET", path)
            r = conn.getresponse()
            body = r.read()
            if r.status == 200:
                return json.loads(body).get("version")
        except (OSError, http.client.HTTPException, ValueError, AttributeError):
            pass
        finally:
            conn.close()
    return None


def has_stop_switch(root):
    """Apps that came with an updater close when asked. Older ones have to be closed by hand."""
    try:
        with open(os.path.join(root, "app.py"), encoding="utf-8") as fh:
            return "UPDATES.STOP_FILE" in fh.read()
    except OSError:
        return False


def _gone(root, seconds):
    end = time.time() + seconds
    while time.time() < end:
        if not listening(root):
            return True
        time.sleep(1)
    return False


def stop_app(root):
    if not listening(root):
        return
    flag = os.path.join(root, updates.STOP_FILE)
    if has_stop_switch(root):
        say("  Closing Job Manager (it finishes saving and printing first)...")
        with open(flag, "w", encoding="utf-8") as fh:
            fh.write(datetime.now().isoformat())
        try:
            if _gone(root, STOP_WAIT):
                return
        finally:
            if os.path.exists(flag):
                os.remove(flag)
        raise UpdateError("Job Manager is busy and did not close. Nothing was changed. Try again in a few minutes.")
    say("  This version can't close by itself. Close the black Job Manager window now.")
    say("  (Only needed this once. The update goes on when it is closed.)")
    if not _gone(root, STOP_WAIT):
        raise UpdateError("Job Manager is still open. Nothing was changed.")


def start_app(root):
    """Start the app in its own window, as run.bat does. Returns the process."""
    env = dict(os.environ, JM_NO_BROWSER="1")
    if WINDOWS:
        return subprocess.Popen(["cmd", "/c", ".\\run.bat"], cwd=root, env=env,
                                creationflags=subprocess.CREATE_NEW_CONSOLE)
    return subprocess.Popen([sys.executable, "app.py"], cwd=root, env=env, start_new_session=True,
                            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


def kill(proc):
    """End an app this updater started and that never came up."""
    if proc is None or proc.poll() is not None:
        return
    if WINDOWS:
        subprocess.run(["taskkill", "/T", "/F", "/PID", str(proc.pid)], capture_output=True)
    else:
        proc.kill()
    try:
        proc.wait(timeout=15)
    except subprocess.TimeoutExpired:
        pass


def wait_for(root, version, proc):
    end = time.time() + START_WAIT
    while time.time() < end:
        if listening(root) and running_version(root) == version:
            return True
        if proc.poll() is not None:        # it stopped by itself (on Windows run.bat waits for a key instead)
            return False
        time.sleep(1)
    return False


# ── the database ──────────────────────────────────────────────────────────────
WORK_TABLES = ("jobs", "job_rolls", "job_notes", "job_additions", "serial_allocations", "sheet_serials")


def database(root):
    path = updates.read_config(root).get("paths", "database", fallback="").strip()
    if not WINDOWS:
        path = path.replace("\\", "/")
    return os.path.join(root, path) if path else os.path.join(root, "local.db")


def copy_database(src, dest):
    """A whole copy, including work still in SQLite's side files. The source must exist: none is ever made."""
    if not os.path.isfile(src):
        raise UpdateError(f"The database was not found: {src}")
    a = sqlite3.connect(src, timeout=15)
    b = sqlite3.connect(dest, timeout=15)
    try:
        a.backup(b)
    finally:
        b.close()
        a.close()


def look(path):
    """(database version, fingerprint of the jobs, rolls, notes and serials in it)."""
    conn = sqlite3.connect(path, timeout=15)
    try:
        marks = []
        for t in WORK_TABLES:
            try:
                marks.append((t, *conn.execute(f"SELECT COUNT(*), MAX(rowid) FROM {t}").fetchone()))
            except sqlite3.OperationalError:
                marks.append((t, None))
        marks.append(conn.execute("SELECT MAX(updated_at) FROM jobs").fetchone()[0])
        return conn.execute("PRAGMA user_version").fetchone()[0], marks
    finally:
        conn.close()


# ── copying files, and putting them back ──────────────────────────────────────
def put(src, dest):
    """Copy one file so that dest is always either the old one or the whole new one."""
    os.makedirs(os.path.dirname(dest), exist_ok=True)
    part = dest + ".updating"
    shutil.copyfile(src, part)
    for attempt in range(5):               # a virus scanner can hold a file for a moment
        try:
            return os.replace(part, dest)
        except PermissionError:
            if attempt == 4:
                os.remove(part)
                raise
            time.sleep(1)


def _marker(root):
    return os.path.join(root, BACKUPS, "in_progress.json")


def save_current(root, files, old, new):
    """Copy the files about to be replaced, and the database, to update_backups/. Returns that folder."""
    folder = os.path.join(root, BACKUPS, f"{datetime.now():%Y-%m-%d_%H-%M-%S}_{old}_to_{new}")
    added = []
    for rel in files:
        src = os.path.join(root, *rel.split("/"))
        if os.path.isfile(src):
            dest = os.path.join(folder, "files", *rel.split("/"))
            os.makedirs(os.path.dirname(dest), exist_ok=True)
            shutil.copyfile(src, dest)
        else:
            added.append(rel)
    copy_database(database(root), os.path.join(folder, "database.db"))
    with open(os.path.join(folder, "info.json"), "w", encoding="utf-8") as fh:
        json.dump({"from": old, "to": new, "files": files, "added": added}, fh, indent=1)
    return folder


def clear_marker(root):
    if os.path.exists(_marker(root)):
        os.remove(_marker(root))


def put_back(root, folder):
    """Return to the version saved in folder. The app must be closed."""
    db, saved = database(root), os.path.join(folder, "database.db")
    now, was = look(db), look(saved)
    if now[0] != was[0]:                   # the new version upgraded the database, which the old one can't open
        if now[1] != was[1]:
            clear_marker(root)
            raise UpdateError(
                "The new version upgraded the database and work was saved after that, so going back would lose it.\n"
                f"  The new files were left in place. Nothing is lost: the earlier copy is in\n  {folder}\n"
                "  Start Job Manager with run.bat and read what its window says, then get help before trying again.")
        copy_database(db, os.path.join(folder, "database_after_failed_update.db"))
        copy_database(saved, db)
    with open(os.path.join(folder, "info.json"), encoding="utf-8") as fh:
        info = json.load(fh)
    for rel in info["files"]:
        dest = os.path.join(root, *rel.split("/"))
        if rel not in info["added"]:
            put(os.path.join(folder, "files", *rel.split("/")), dest)
        elif os.path.exists(dest):
            os.remove(dest)
    clear_cache(root)
    clear_marker(root)
    return info


def clear_cache(root):
    shutil.rmtree(os.path.join(root, "__pycache__"), ignore_errors=True)


def tidy(root):
    base = os.path.join(root, BACKUPS)
    old = sorted(d for d in os.listdir(base) if os.path.isdir(os.path.join(base, d)))
    for d in old[:-KEEP_BACKUPS]:
        shutil.rmtree(os.path.join(base, d), ignore_errors=True)


def recover(root):
    """If the last update was cut off half-way, go back to the version before it."""
    if not os.path.exists(_marker(root)):
        return
    with open(_marker(root), encoding="utf-8") as fh:
        m = json.load(fh)
    folder = os.path.join(root, BACKUPS, m["folder"])
    if m["to"] == updates.installed_version(root) and listening(root) and running_version(root) == m["to"]:
        clear_marker(root)                 # only the last step was missed: the new version is up
        return
    say(f"The last update to {m['to']} did not finish. Putting the version before it back...")
    stop_app(root)
    info = put_back(root, folder)
    start_app(root)
    say(f"  Job Manager {info['from']} is back.\n")


# ── installing ────────────────────────────────────────────────────────────────
def _requirements(path):
    try:
        with open(path, encoding="utf-8") as fh:
            return sorted(ln.strip() for ln in fh if ln.strip() and not ln.startswith("#"))
    except OSError:
        return []


def install_packages(root, new):
    want = os.path.join(new, "requirements.txt")
    if not _requirements(want) or _requirements(want) == _requirements(os.path.join(root, "requirements.txt")):
        return
    say("  Installing the Python packages the new version needs...")
    r = subprocess.run([sys.executable, "-m", "pip", "install", "-r", want, "--quiet"])
    if r.returncode:
        raise UpdateError("The Python packages could not be installed. Check this PC's internet connection.")


def install(root, pkg):
    """Install one package. Raises UpdateError after putting everything back if it can't be done."""
    old, new_version = updates.installed_version(root), pkg["version"]
    workdir = tempfile.mkdtemp(prefix="jm_update_")
    proc = None
    try:
        say(f"\n  Checking {pkg['file']}...")
        files = open_package(pkg, workdir)
        new = os.path.join(workdir, "new")
        was_running = listening(root)
        stop_app(root)
        folder = None
        try:
            say("  Saving a copy of the current version and the database...")
            folder = save_current(root, files, old, new_version)
            install_packages(root, new)
            with open(_marker(root), "w", encoding="utf-8") as fh:
                json.dump({"folder": os.path.basename(folder), "to": new_version}, fh)
            say(f"  Copying {len(files)} files...")
            for rel in files:
                put(os.path.join(new, *rel.split("/")), os.path.join(root, *rel.split("/")))
            clear_cache(root)
            say(f"  Starting Job Manager {new_version}...")
            proc = start_app(root)
            if not wait_for(root, new_version, proc):
                raise UpdateError(f"Job Manager {new_version} did not start.")
        except (UpdateError, OSError, sqlite3.Error, KeyboardInterrupt) as e:
            why = str(e) or "It was stopped at the keyboard."
            say(f"\n  Problem: {why}")
            kill(proc)
            if os.path.exists(_marker(root)):
                say(f"  Putting version {old} back...")
                put_back(root, folder)
            if was_running or proc:
                start_app(root)
            raise UpdateError(f"The update was not installed. Job Manager is still version {old}.") from e
        clear_marker(root)
        tidy(root)
        say(f"\n  Done. Job Manager is now version {new_version}.")
        say("  Its own window opened. Leave that one open; it is the app.\n")
    finally:
        shutil.rmtree(workdir, ignore_errors=True)


# ── the window ────────────────────────────────────────────────────────────────
def ask(question):
    while True:
        a = input(question + " (Y/N): ").strip().lower()
        if a in ("y", "yes", "n", "no"):
            return a[0] == "y"


def offer(root, pkg, yes):
    """Show the update and install it if wanted. True when it was installed."""
    say("=" * 64)
    say(f"  UPDATE AVAILABLE: Job Manager {pkg['version']}   (this PC has {updates.installed_version(root)})")
    say("=" * 64)
    for line in pkg["notes"][:12]:
        say(f"  - {line}")
    if len(pkg["notes"]) > 12:
        say(f"  ...and {len(pkg['notes']) - 12} more, in Help > What's new after the update.")
    say("\n  Job Manager closes for everyone for a minute or two while it installs.")
    if not yes:
        say("\a")
        if not ask("  Install it now?"):
            return False
        if not listening(root) and not ask("  Job Manager isn't running on this PC. Is this the host PC?"):
            say("  Run update.bat on the host PC instead.")
            return False
    install(root, pkg)
    return True


def lock(root):
    """Keep a second updater window from working at the same time. Freed by Windows when this one closes."""
    fh = open(os.path.join(root, "update.lock"), "a+")
    try:
        if WINDOWS:
            import msvcrt
            fh.seek(0)
            msvcrt.locking(fh.fileno(), msvcrt.LK_NBLCK, 1)
        else:
            import fcntl
            fcntl.flock(fh, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except OSError:
        fh.close()
        raise UpdateError("Another updater window is already open on this PC. Use that one.") from None
    return fh


def main(argv, root=HERE):
    once, yes = "--once" in argv, "--yes" in argv
    have = updates.installed_version(root)
    if not have or not os.path.isfile(os.path.join(root, "config.ini")):
        say("The updater must be in the Job Manager folder on the host PC, next to app.py and config.ini.")
        return 1
    try:
        held = lock(root)
    except UpdateError as e:
        say(str(e))
        return 1
    try:
        try:
            recover(root)
        except (UpdateError, OSError, sqlite3.Error) as e:
            say(f"\n  {e}")
            return 1
        have = updates.installed_version(root)
        say(f"Job Manager {have}. Updates come from:\n  {updates.folders(root)[0]}\n")
        later, quiet = {}, None            # {file and version: when to ask again}, the last status line
        while True:
            pkg, folder = updates.newest(have, root)
            if pkg and time.time() >= later.get((pkg["path"], pkg["version"]), 0):
                quiet = None
                try:
                    if offer(root, pkg, yes):
                        break
                    say("  Not now. You will be asked again in an hour, or start update.bat again.\n")
                except UpdateError as e:
                    say(f"\n  {e}\n")
                    if once:
                        return 1
                later[(pkg["path"], pkg["version"])] = time.time() + ASK_AGAIN
            status = ("Can't open the Updates folder." if not folder else
                      f"Update {pkg['version']} is waiting." if pkg else "Job Manager is up to date.")
            if once:
                say(status)
                return 0 if folder else 1
            if status != quiet:
                say(f"[{datetime.now():%H:%M}] {status} Watching for updates. Leave this window open, or close it to stop.")
                quiet = status
            time.sleep(updates.CHECK_SECONDS)
    finally:
        held.close()
    if once:
        return 0
    # Keep watching with the updater that came with the new version.
    return subprocess.call([sys.executable, os.path.join(root, "updater.py")], cwd=root)


if __name__ == "__main__":
    try:
        sys.exit(main(sys.argv[1:]))
    except (KeyboardInterrupt, EOFError):
        sys.exit(0)

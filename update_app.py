"""
update_app.py - put a new version of Job Manager over the old one, safely
=========================================================================
Usage (normally through update.bat, which you drag the new version onto):

    python update_app.py "<new version zip or folder>"             preview only, nothing changed
    python update_app.py "<new version zip or folder>" --apply     do the update
    python update_app.py --undo "<update_safety_... folder>"       put the old program files back

What it touches: program files only (app.py, templates, the other .py/.bat files, docs...).
What it NEVER touches, whatever the new version contains:

    local.db (and any *.db / *.sqlite3 / -wal / -shm / .before-v* files)
    serial_registry/        the serial numbers already used
    config.ini              your paths and port
    backups/, template_thumbnails/, restore_safety_*, update_safety_*

How it stays safe:
  1. It refuses to run while the app is running (the app's port is answering).
  2. It reads the database and serial registry, and writes down a fingerprint of each.
  3. It copies the new version to a scratch folder and tries the database upgrade on a COPY of
     the database first. If that fails, nothing in your install is changed.
  4. It saves a snapshot (database, serial registry, config.ini, and every program file it is
     about to replace) in update_safety_<date> next to the app.
  5. It copies program files in. It never deletes anything.
  6. It checks the fingerprints again. If the data is not byte-for-byte what it was, it says so loudly.

Only the Python standard library is used, so it works before anything is installed.
"""
import configparser
import hashlib
import json
import os
import shutil
import socket
import subprocess
import sys
import tempfile
import zipfile
from datetime import datetime

HERE = os.path.dirname(os.path.abspath(__file__))

# Names (matched anywhere in the path) that are data or local state and are never copied over or replaced.
PROTECTED_DIRS = {"serial_registry", "backups", "template_thumbnails", "__pycache__", ".git", ".pytest_cache",
                  ".venv", "venv", "mock_demo_site"}
PROTECTED_DIR_PREFIXES = ("restore_safety_", "update_safety_")
PROTECTED_FILES = {"config.ini"}
PROTECTED_SUFFIXES = (".db", ".sqlite3", ".db-wal", ".db-shm", ".db-journal", ".pyc", ".pyo")
PROTECTED_CONTAINS = (".db.before-v", "local.db")
# Running batch files can't safely be rewritten while cmd is reading them; update.py itself is fine.
SKIP_WHILE_RUNNING = {"update.bat"}


def is_protected(rel):
    """True for a path (relative, any slash style) that an update must leave alone."""
    parts = rel.replace("\\", "/").split("/")
    for p in parts[:-1]:
        if p in PROTECTED_DIRS or p.startswith(PROTECTED_DIR_PREFIXES):
            return True
    name = parts[-1]
    if name in PROTECTED_FILES or name.endswith(PROTECTED_SUFFIXES):
        return True
    return any(s in name for s in PROTECTED_CONTAINS)


# ── where the live data is ────────────────────────────────────────────────────
def _norm(p):
    if p and os.name != "nt":
        p = p.replace("\\", "/")
    return p


def read_config(app_dir):
    """(db_path, registry_dir, host, port) exactly as the app would resolve them."""
    cfg = configparser.ConfigParser()
    cfg.read(os.path.join(app_dir, "config.ini"), encoding="utf-8")

    def get(sec, key, fb=""):
        return cfg.get(sec, key, fallback=fb).strip()
    db = _norm(get("paths", "database")) or os.path.join(app_dir, "local.db")
    reg = _norm(get("paths", "serial_registry")) or os.path.join(app_dir, "serial_registry")
    try:
        port = int(get("server", "port", "5050") or 5050)
    except ValueError:
        port = 5050
    return db, reg, get("server", "host", "0.0.0.0"), port


def app_is_running(port):
    try:
        with socket.create_connection(("127.0.0.1", port), timeout=1.5):
            return True
    except OSError:
        return False


# ── fingerprints (read-only) ──────────────────────────────────────────────────
def _sha(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def fingerprint(db_path, reg_dir):
    """{label: sha256} for the database file and every serial registry file."""
    fp = {}
    if os.path.isfile(db_path):
        fp["database"] = _sha(db_path)
    if os.path.isdir(reg_dir):
        for root, _, files in os.walk(reg_dir):
            for n in sorted(files):
                p = os.path.join(root, n)
                fp["serial_registry/" + os.path.relpath(p, reg_dir).replace("\\", "/")] = _sha(p)
    return fp


def db_version(db_path):
    """The database's schema number (SQLite's user_version), read straight from the file header
    without opening the database, so not even a -wal file can appear. None if there is no database."""
    if not os.path.isfile(db_path):
        return None
    with open(db_path, "rb") as f:
        head = f.read(100)
    if len(head) < 100 or not head.startswith(b"SQLite format 3"):
        raise SystemExit(f"[STOP] {db_path} is not a SQLite database. Nothing was changed.")
    return int.from_bytes(head[60:64], "big")


def copy_db_files(db_path, dest_dir, name="local.db"):
    """Copy the database file (and a leftover -wal/-shm, if any) without opening it, so the original is never touched."""
    os.makedirs(dest_dir, exist_ok=True)
    for suffix in ("", "-wal", "-shm"):
        if os.path.isfile(db_path + suffix):
            shutil.copy2(db_path + suffix, os.path.join(dest_dir, name + suffix))


# ── the new version ───────────────────────────────────────────────────────────
def find_root(folder):
    """The folder that holds app.py (GitHub zips add one level, e.g. StarPort-JobManager-main/)."""
    for root, dirs, files in os.walk(folder):
        dirs[:] = [d for d in dirs if d not in PROTECTED_DIRS]
        if "app.py" in files and "migrations.py" in files and os.path.isdir(os.path.join(root, "templates")):
            return root
    return None


def open_source(src, scratch):
    """Return the folder holding the new version, unpacking a zip into scratch if needed."""
    if os.path.isdir(src):
        root = find_root(src)
    elif zipfile.is_zipfile(src):
        dest = os.path.join(scratch, "unzipped")
        with zipfile.ZipFile(src) as z:
            for m in z.namelist():                                   # refuse paths that climb out of the folder
                if os.path.isabs(m) or ".." in m.replace("\\", "/").split("/"):
                    raise SystemExit(f"[STOP] The zip has an unsafe path ({m}). Nothing was changed.")
            z.extractall(dest)
        root = find_root(dest)
    else:
        raise SystemExit(f"[STOP] {src} is not a folder or a zip file. Nothing was changed.")
    if not root:
        raise SystemExit("[STOP] That doesn't look like a Job Manager download (no app.py, migrations.py and "
                         "templates folder found). Nothing was changed.")
    return root


def plan_files(new_root, app_dir):
    """[(rel, 'new'|'changed')] for program files that would be written. Unchanged files are left alone."""
    out = []
    for root, dirs, files in os.walk(new_root):
        rel_dir = os.path.relpath(root, new_root)
        dirs[:] = [d for d in dirs if not is_protected(os.path.join(rel_dir, d, "x"))]
        for n in sorted(files):
            rel = os.path.normpath(os.path.join(rel_dir, n)) if rel_dir != "." else n
            if is_protected(rel) or rel in SKIP_WHILE_RUNNING:
                continue
            dst = os.path.join(app_dir, rel)
            if not os.path.isfile(dst):
                out.append((rel, "new"))
            elif _sha(os.path.join(root, n)) != _sha(dst):
                out.append((rel, "changed"))
    return out


def new_latest_version(new_root):
    """The schema number the new code needs: the highest number in migrations.MIGRATIONS."""
    import re
    txt = open(os.path.join(new_root, "migrations.py"), encoding="utf-8").read()
    block = txt.split("MIGRATIONS = [", 1)[-1].split("]", 1)[0]
    nums = [int(n) for n in re.findall(r"^\s*\(\s*(\d+)\s*,", block, re.M)]
    return max(nums) if nums else None


def dry_run_upgrade(new_root, db_path):
    """Try the new version's database upgrade on a COPY of the database, in a scratch folder.
    Returns (ok, message). Nothing in the real install is read for writing or changed."""
    if not os.path.isfile(db_path):
        return True, "no database to test"
    tmp = tempfile.mkdtemp(prefix="jm_update_test_")
    try:
        code = os.path.join(tmp, "app")
        shutil.copytree(new_root, code, ignore=shutil.ignore_patterns(*PROTECTED_DIRS, "*.db", "config.ini", "tests", "docs", "screenshots"))
        copy_db_files(db_path, code)                      # file copy: the real database is never opened here
        r = subprocess.run([sys.executable, "-I", "-m", "compileall", "-q", code], capture_output=True, text=True)
        if r.returncode:
            return False, "the new files have a syntax error:\n" + (r.stdout + r.stderr).strip()[-600:]
        script = ("import sqlite3, migrations\n"
                  "c = sqlite3.connect('local.db'); c.isolation_level = None\n"
                  "d = migrations.run(c, None, log=lambda m: None)\n"
                  "print('ok', migrations.version(c), len(d))\n")
        r = subprocess.run([sys.executable, "-c", script], cwd=code, capture_output=True, text=True,
                           env={**os.environ, "PYTHONPATH": code})
        if r.returncode or not r.stdout.startswith("ok"):
            return False, (r.stdout + r.stderr).strip()[-800:] or "the database upgrade test failed"
        return True, "upgrade works on a copy of your database"
    except Exception as e:                                # noqa: BLE001 - any failure must stop the update
        return False, f"{type(e).__name__}: {e}"
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


# ── doing it ──────────────────────────────────────────────────────────────────
def make_safety(app_dir, db_path, reg_dir, changes, stamp):
    """Snapshot of data and of every program file about to be replaced. Returns the folder."""
    safe = os.path.join(app_dir, f"update_safety_{stamp}")
    os.makedirs(safe)
    data = os.path.join(safe, "data")
    os.makedirs(data)
    copy_db_files(db_path, data)
    if os.path.isdir(reg_dir):
        shutil.copytree(reg_dir, os.path.join(data, "serial_registry"))
    ini = os.path.join(app_dir, "config.ini")
    if os.path.isfile(ini):
        shutil.copy2(ini, os.path.join(data, "config.ini"))
    code = os.path.join(safe, "code")
    for rel, kind in changes:
        if kind == "changed":
            dst = os.path.join(code, rel)
            os.makedirs(os.path.dirname(dst), exist_ok=True)
            shutil.copy2(os.path.join(app_dir, rel), dst)
    with open(os.path.join(safe, "manifest.json"), "w", encoding="utf-8") as f:
        json.dump({"made": stamp, "app_dir": app_dir, "database": db_path, "serial_registry": reg_dir,
                   "changed": [r for r, k in changes if k == "changed"],
                   "added": [r for r, k in changes if k == "new"]}, f, indent=1)
    return safe


def apply_files(new_root, app_dir, changes):
    for rel, _ in changes:
        dst = os.path.join(app_dir, rel)
        os.makedirs(os.path.dirname(dst) or app_dir, exist_ok=True)
        shutil.copy2(os.path.join(new_root, rel), dst)


def new_config_keys(new_root, app_dir):
    """Settings the new config.ini.example has that the live config.ini lacks (so the person can add them)."""
    ex = configparser.ConfigParser()
    cur = configparser.ConfigParser()
    ex.read(os.path.join(new_root, "config.ini.example"), encoding="utf-8")
    cur.read(os.path.join(app_dir, "config.ini"), encoding="utf-8")
    missing = []
    for sec in ex.sections():
        for key in ex.options(sec):
            if not cur.has_option(sec, key):
                missing.append(f"[{sec}] {key} = {ex.get(sec, key)}")
    return missing


def install_requirements(app_dir):
    req = os.path.join(app_dir, "requirements.txt")
    if not os.path.isfile(req):
        return True
    r = subprocess.run([sys.executable, "-m", "pip", "install", "-r", req, "--quiet"], capture_output=True, text=True)
    if r.returncode:
        print("  [WARN] Installing the required packages failed:\n" + (r.stdout + r.stderr).strip()[-600:])
    return r.returncode == 0


def undo(safe, app_dir):
    """Put the old program files back from an update_safety folder. Data is not touched."""
    man = os.path.join(safe, "manifest.json")
    if not os.path.isfile(man):
        raise SystemExit(f"[STOP] {safe} is not an update_safety folder (no manifest.json).")
    m = json.load(open(man, encoding="utf-8"))
    for rel in m["changed"]:
        src = os.path.join(safe, "code", rel)
        if os.path.isfile(src):
            shutil.copy2(src, os.path.join(app_dir, rel))
    print(f"  Put back {len(m['changed'])} program files from before the update.")
    print(f"  {len(m['added'])} files the update added were left in place (they are harmless).")
    print("  Your database, serial registry and config.ini were not touched.")
    print("  NOTE: if the new version already started and upgraded the database, the old program will refuse")
    print("  to start (\"database is newer\"). The database was copied to <update_safety>/data before the update;")
    print("  see RESTORE.md before using it, because it will not have any work done since.")


def main(argv):
    args = [a for a in argv if not a.startswith("--")]
    apply_ = "--apply" in argv
    app_dir = HERE
    if "--undo" in argv:
        if not args:
            raise SystemExit("Usage: python update_app.py --undo <update_safety folder>")
        db, reg, _, port = read_config(app_dir)
        if app_is_running(port):
            raise SystemExit(f"[STOP] Job Manager is running (port {port} answers). Close its window first.")
        return undo(args[0].strip('"'), app_dir)
    if not args:
        raise SystemExit(__doc__)
    src = args[0].strip().strip('"')
    db, reg, _, port = read_config(app_dir)

    print("=" * 64)
    print("  Job Manager update", "" if apply_ else "(preview - nothing is changed)")
    print("=" * 64)
    print(f"  Installed in : {app_dir}")
    print(f"  Database     : {db}")
    print(f"  Serials      : {reg}")

    if app_is_running(port):
        raise SystemExit(f"\n[STOP] Job Manager is running (port {port} answers). Close its window, then try again.\n"
                         "       Nothing was changed.")
    if os.path.isfile(db) is False:
        print("\n  [NOTE] No database found at the path above. If this is a new copy, this is not the host install.")
        raise SystemExit("[STOP] An update needs the existing database in place. Nothing was changed.")

    scratch = tempfile.mkdtemp(prefix="jm_update_src_")
    try:
        new_root = open_source(src, scratch)
        if os.path.normcase(os.path.abspath(new_root)) == os.path.normcase(app_dir):
            raise SystemExit("[STOP] The new version is this same folder. Point it at the downloaded zip or folder.")
        changes = plan_files(new_root, app_dir)
        have, need = db_version(db), new_latest_version(new_root)
        print(f"\n  New version  : {new_root}")
        print(f"  Database is at version {have}; the new program needs version {need}"
              + ("  (it will be upgraded the first time the app starts)" if need and have is not None and have < need else ""))
        if have is not None and need is not None and have > need:
            raise SystemExit(f"\n[STOP] Your database (version {have}) is NEWER than this download (needs {need}).\n"
                             "       That would be going backwards. Nothing was changed.")
        print(f"  Program files: {sum(k == 'changed' for _, k in changes)} to replace, {sum(k == 'new' for _, k in changes)} to add")
        for rel, kind in changes[:40]:
            print(f"     {'+' if kind == 'new' else '~'} {rel}")
        if len(changes) > 40:
            print(f"     ... and {len(changes) - 40} more")
        print("  Never touched: local.db, serial_registry, config.ini, backups, template_thumbnails")

        ok, msg = dry_run_upgrade(new_root, db)
        print(f"  Test         : {'OK - ' if ok else 'FAILED - '}{msg}")
        if not ok:
            raise SystemExit("\n[STOP] The new version did not pass its test, so it was not installed. Nothing was changed.")
        for k in new_config_keys(new_root, app_dir):
            print(f"  [NOTE] new setting not in your config.ini (optional): {k}")
        if not changes:
            print("\n  Already up to date. Nothing to do.")
            return 0
        if not apply_:
            print("\n  This was only a preview. Run again with --apply (update.bat asks you) to install.")
            return 0

        before = fingerprint(db, reg)
        stamp = datetime.now().strftime("%Y-%m-%d_%H-%M-%S")
        safe = make_safety(app_dir, db, reg, changes, stamp)
        print(f"\n  Saved a snapshot first: {safe}")
        apply_files(new_root, app_dir, changes)
        print(f"  Installed {len(changes)} program files.")
        after = fingerprint(db, reg)
        if after != before:
            bad = sorted(k for k in set(before) | set(after) if before.get(k) != after.get(k))
            print("\n  [ALERT] Your data changed during the update, which should be impossible:")
            for k in bad:
                print("      " + k)
            print(f"  Do NOT start the app. Everything from before is in {os.path.join(safe, 'data')}.")
            print("  Call whoever looks after Job Manager.")
            return 2
        print(f"  Checked: database and all {len(after) - 1} serial registry files are exactly as they were.")
        install_requirements(app_dir)
        print("\n  DONE. Start Job Manager with run.bat.")
        print(f"  If anything looks wrong:  python update_app.py --undo \"{safe}\"")
        return 0
    finally:
        shutil.rmtree(scratch, ignore_errors=True)


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]) or 0)

"""
updates.py — is there a newer Job Manager in the Updates folder?
================================================================
An update is a zip of the app put in the Updates folder on the share (GitHub's "Download ZIP" of a
release works as it is). Its version is the VERSION file inside it; the file's own name doesn't matter.

The app uses this for the alert on its main screen, and updater.py uses it to install. Only Python's own
library is used, and importing this changes nothing, so updater.py also runs next to an older app.
"""
import configparser
import os
import re
import threading
import zipfile

HERE = os.path.dirname(os.path.abspath(__file__))
DEFAULT_FOLDER = r"Z:\3 Encoding and Printing Files\Operations\Updates"
CHECK_SECONDS = 60

STOP_FILE = "update.stop"      # updater.py writes it next to app.py to ask the running app to finish and close
STOP_CODE = 75                 # the app's exit code then, so run.bat closes its window instead of waiting


def read_config(root=HERE):
    cfg = configparser.ConfigParser(interpolation=None)
    cfg.read(os.path.join(root, "config.ini"), encoding="utf-8")
    return cfg


def folders(root=HERE):
    """Where to look, best first: config.ini [updates] folder if set. Otherwise the usual Z: folder, then the same
    folder found from the job folders' path (the host may use the network path and have no Z: drive)."""
    cfg = read_config(root)
    own = cfg.get("updates", "folder", fallback="").strip()
    if own:
        return [own]
    base = cfg.get("paths", "z_drive_base", fallback="").strip().rstrip("\\/")
    parent = re.sub(r"[\\/][^\\/]*$", "", base) if base else ""
    return [DEFAULT_FOLDER] + ([parent + r"\Operations\Updates"] if parent.startswith("\\\\") else [])


def parse(version):
    """'3.12.0' -> (3, 12, 0), or None."""
    m = re.fullmatch(r"\s*v?(\d+)\.(\d+)\.(\d+)\s*", version or "")
    return tuple(int(x) for x in m.groups()) if m else None


def installed_version(root=HERE):
    """The version of the app files in a folder, or None."""
    try:
        with open(os.path.join(root, "app.py"), encoding="utf-8") as fh:
            m = re.search(r'^APP_VERSION = "([^"]+)"', fh.read(), re.M)
    except OSError:
        return None
    return m.group(1) if m and parse(m.group(1)) else None


def top_folder(names):
    """'' when app.py is at the top of the zip, 'Name/' when everything is inside one folder, None if it isn't the app."""
    for prefix in [""] + sorted({n.split("/")[0] + "/" for n in names if "/" in n}):
        if prefix + "app.py" in names and prefix + "VERSION" in names:
            return prefix
    return None


def notes_since(changelog, have, new):
    """CHANGELOG lines of the versions after `have`, up to `new`: a list of plain sentences, newest version first."""
    out, on = [], False
    for line in changelog.splitlines():
        m = re.match(r"## \[([^\]]+)\]", line)
        if m:
            v = parse(m.group(1))
            on = bool(v) and parse(have) < v <= parse(new)
        elif on and line.startswith("- "):
            out.append(line[2:].strip().replace("**", "").replace("`", ""))
    return out


_seen = {}                     # path -> ((size, modified), package or None): each zip is only opened once


def _package(path, have):
    st = os.stat(path)
    key = (st.st_size, st.st_mtime, have)
    if path in _seen and _seen[path][0] == key:
        return _seen[path][1]
    pkg = None
    try:
        with zipfile.ZipFile(path) as z:
            names = set(z.namelist())
            top = top_folder(names)
            version = z.read(top + "VERSION").decode("utf-8", "replace").strip() if top is not None else ""
            if parse(version):
                log = z.read(top + "CHANGELOG.md").decode("utf-8", "replace") if top + "CHANGELOG.md" in names else ""
                pkg = {"version": version, "path": path, "file": os.path.basename(path),
                       "notes": notes_since(log, have, version)}
    except zipfile.BadZipFile:
        pass                   # still being copied to the folder, or damaged: looked at again when it changes
    _seen[path] = (key, pkg)
    return pkg


def newest(have, root=HERE):
    """(package or None, folder that was read or None). The package has the highest version above `have`."""
    for folder in folders(root):
        try:
            files = [e.path for e in os.scandir(folder) if e.is_file() and e.name.lower().endswith(".zip")]
        except OSError:
            continue
        best = None
        for path in files:
            try:
                pkg = _package(path, have)
            except (OSError, KeyError, RuntimeError, NotImplementedError):
                continue
            if pkg and parse(pkg["version"]) > parse(best["version"] if best else have):
                best = pkg
        return best, folder
    return None, None


# ── the alert in the app ──────────────────────────────────────────────────────
_found = {"update": None}


def available():
    """What the last check found, for the main screen: {version, notes} or None. Never touches the share."""
    return _found["update"]


def check(have):
    pkg, folder = newest(have)
    if folder:                 # an unreachable share says nothing about updates: keep the last answer
        _found["update"] = {"version": pkg["version"], "notes": pkg["notes"]} if pkg else None


def start_watch(have):
    """Look in the Updates folder every minute, on its own thread so a slow share never holds up a page."""
    def run():
        while True:
            try:
                check(have)
            except Exception as e:
                print(f"  [UPD] could not check for updates: {e}")
            pause.wait(CHECK_SECONDS)
    pause = threading.Event()
    threading.Thread(target=run, daemon=True, name="update-check").start()

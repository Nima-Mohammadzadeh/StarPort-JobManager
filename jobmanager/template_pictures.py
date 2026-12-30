"""
template_pictures.py: the picture of each BarTender template
============================================================
In order: a picture added on the Templates page, then one in the team's Template Pictures folder, which has the same
subfolders and names as Master Templates ("Acme/Tag.btw" -> "Acme/Tag.png"). When there is neither, BarTender on the host
PC can make one and save it in that folder (bartender/template_picture.cs), when that is switched on in Settings. A picture
already there is only replaced when a person asks for it (a copy is kept), and nothing here prints or changes a template.
"""
import hashlib
import os
import re
import shutil
import subprocess
import tempfile
import threading
import time

import db as DB
from config import SYSTEM, THUMBNAIL_DIR
from safe import PlainError, explain

EXTS = (".png", ".jpg", ".jpeg", ".gif", ".webp")
FOLDER = "Template Pictures"         # beside Master Templates, unless Settings names another
INDEX_SECONDS = 300
PER_SYNC = 10                        # made by themselves after each look at Master Templates
START_SECONDS, EACH_SECONDS = 90, 45
SOURCE = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "bartender", "template_picture.cs")

_lock = threading.Lock()             # one BarTender at a time
_index_lock = threading.Lock()
_refreshing = threading.Event()
_index = {"at": 0.0, "dir": None, "by_rel": {}, "by_name": {}}
_failed = {}                         # {template path: (its modified time, why)}: not tried again until it changes
_making = set()


class PictureError(PlainError):
    """Why no picture was made, in words for the person."""


def folder(settings):
    return settings.get("template_pictures_dir") or os.path.join(os.path.dirname(settings["btw_template_dir"].rstrip("\\/")), FOLDER)


def _stem(path):
    return re.sub(r"\.(btw|png|jpe?g|gif|webp)$", "", path, flags=re.I).replace("\\", "/").lower()


def index(d):
    """The pictures in the folder by their place in it and by name. Read again every few minutes: it is on the share."""
    with _index_lock:
        if _index["dir"] == d and time.time() - _index["at"] < INDEX_SECONDS:
            return _index
        by_rel, by_name = {}, {}
        for base, dirs, files in os.walk(d):
            dirs[:] = [x for x in dirs if not x.startswith((".", "_"))]
            for f in files:
                if f.lower().endswith(EXTS) and not f.startswith("."):
                    p = os.path.join(base, f)
                    rel = _stem(os.path.relpath(p, d))
                    if rel not in by_rel or (_mtime(p) or 0) > (_mtime(by_rel[rel]) or 0):     # .png and .jpg: the newer
                        by_rel[rel] = p
                    by_name.setdefault(_stem(f), []).append(p)
        _index.update(at=time.time(), dir=d, by_rel=by_rel, by_name=by_name)
        return _index


def index_now(d, wait=True):
    """The pictures as they were last read, and a fresh look in the background when that is a while ago: a check on a job must
    not hang on the share. Only the very first look is waited for, and not even that one with wait=False."""
    known = _index["dir"] == d
    if known and time.time() - _index["at"] < INDEX_SECONDS:
        return _index
    if not known and wait:
        return index(d)
    if not _refreshing.is_set():
        _refreshing.set()

        def run():
            try:
                index(d)
            finally:
                _refreshing.clear()
        threading.Thread(target=run, daemon=True, name="template-picture-index").start()
    return _index if known else {"by_rel": {}, "by_name": {}}


def look_again():
    with _index_lock:
        _index["at"] = 0.0


def in_folder(settings, path, wait=None):
    """The picture in Template Pictures for a template: the one in the same place, else the only one with its name,
    when only one template has that name. wait: see index_now; None reads the folder again when it is time to."""
    d = folder(settings)
    ix, root = index(d) if wait is None else index_now(d, wait), settings["btw_template_dir"]
    try:
        rel = os.path.relpath(path, root)
    except ValueError:                                       # another drive
        rel = ""
    name = re.split(r"[\\/]", path)[-1]
    same = ix["by_name"].get(_stem(name), [])
    return ix["by_rel"].get(_stem(rel)) or (same[0] if len(same) == 1 and not _shared_name(name) else None)


def _shared_name(name):
    """True when two or more templates have this file name."""
    end = "/" + name.lower()
    with DB.connect() as conn:
        return conn.execute("SELECT COUNT(*) FROM btw_templates WHERE active=1 AND substr(lower(replace(file_path, ?, '/')), ?) = ?",
                            ("\\", -len(end), end)).fetchone()[0] > 1


def added():
    """{template id: the picture added on the Templates page}."""
    try:
        return {int(s): os.path.join(THUMBNAIL_DIR, f) for f in os.listdir(THUMBNAIL_DIR) for s in [os.path.splitext(f)[0]] if s.isdigit()}
    except OSError:
        return {}


def find(settings, tid, path, mine=None, wait=None):
    return (added() if mine is None else mine).get(tid) or in_folder(settings, path, wait)


def older(picture, path):
    """True when the template was changed after its picture was made."""
    try:
        return os.path.getmtime(picture) < os.path.getmtime(path) - 2
    except OSError:
        return False


# ── making one with BarTender ─────────────────────────────────────────────────
def can_make():
    return SYSTEM == "Windows"


def _target(settings, path):
    root, out = settings["btw_template_dir"], folder(settings)
    if not os.path.isdir(out):
        raise PictureError(f"The Template Pictures folder can't be reached: {out}")
    rel = os.path.relpath(path, root)
    if rel.startswith(".."):
        raise PictureError("This template is not in the Master Templates folder.")
    return os.path.join(out, os.path.splitext(rel)[0] + ".png")


def _compiled():
    """The helper program, built from its source the first time and whenever the source changes."""
    with open(SOURCE, "rb") as fh:
        mark = hashlib.sha256(fh.read()).hexdigest()[:12]
    home = os.path.join(os.environ.get("LOCALAPPDATA") or tempfile.gettempdir(), "JobManager")
    exe = os.path.join(home, f"template_picture_{mark}.exe")
    if os.path.isfile(exe):
        return exe
    windir = os.environ.get("WINDIR", r"C:\Windows")
    csc = next((p for p in (os.path.join(windir, "Microsoft.NET", f, "v4.0.30319", "csc.exe") for f in ("Framework64", "Framework")) if os.path.isfile(p)), None)
    if not csc:
        raise PictureError("The C# compiler that comes with Windows (.NET Framework 4) was not found on the host PC.")
    os.makedirs(home, exist_ok=True)
    r = subprocess.run([csc, "/nologo", "/target:exe", "/optimize+", "/out:" + exe, "/r:System.Core.dll", "/r:System.Drawing.dll", "/r:Microsoft.CSharp.dll", SOURCE],
                       capture_output=True, text=True, errors="replace", timeout=120, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    if r.returncode or not os.path.isfile(exe):
        raise PictureError("The picture program could not be built: " + (r.stdout or r.stderr or "no message").strip()[:300])
    return exe


def _run(rows):
    """Run the helper for [(template, picture, replace)]. Returns what it printed, as (word, text) pairs."""
    fd, todo = tempfile.mkstemp(suffix=".txt")
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as fh:
            fh.writelines(f"{src}\t{dst}\t{int(replace)}\n" for src, dst, replace in rows)
        p = subprocess.Popen([_compiled(), todo], stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True, encoding="utf-8", errors="replace",
                             creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        try:
            text, _ = p.communicate(timeout=START_SECONDS + EACH_SECONDS * len(rows))
        except subprocess.TimeoutExpired:
            p.kill()
            text, _ = p.communicate()
            for word, pid in _lines(text):                  # only the BarTender the helper started itself
                if word == "PID":
                    subprocess.run(["taskkill", "/F", "/PID", pid], capture_output=True, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        return _lines(text)
    finally:
        os.remove(todo)


def _lines(text):
    return [tuple(line.split("\t", 1)) for line in (text or "").splitlines() if "\t" in line]


def make(settings, paths, replace=False):
    """Make pictures for these templates. Returns {template: None, or why there is no picture}. Raises PictureError when
    BarTender can't be used at all."""
    if not can_make():
        raise PictureError("BarTender pictures can only be made when Job Manager runs on a Windows PC with BarTender.")
    if not os.path.isdir(folder(settings)):
        raise PictureError(f"The Template Pictures folder can't be reached: {folder(settings)}")
    rows, out = [], {}
    for p in paths:                                          # one odd path must not stop the others
        try:
            rows.append((p, _target(settings, p), replace))
        except (PictureError, ValueError):                   # ValueError: another drive
            out[p] = "This template is not in the Master Templates folder."
            _failed[p] = (_mtime(p), out[p])
    with _lock:
        if replace:
            for _, dst, _ in rows:
                _keep(settings, dst)
        said = _run(rows) if rows else []
    stop = next((t for w, t in said if w == "STOP"), None)
    if stop:
        raise PictureError(stop)
    ends = [(w, t) for w, t in said if w in ("OK", "FAIL")] + [("FAIL", "BarTender took too long and was stopped.")] * len(rows)
    for (src, dst, _), (word, text) in zip(rows, ends):
        out[src] = None if word == "OK" and os.path.isfile(dst) else text or "BarTender did not make a picture."
        if out[src]:
            _failed[src] = (_mtime(src), out[src])
        else:
            _failed.pop(src, None)
    look_again()
    return out


def _keep(settings, picture):
    """A copy of a picture before it is replaced. Folders starting "_" are not read for pictures."""
    if not os.path.isfile(picture):
        return
    out = folder(settings)
    stem, ext = os.path.splitext(os.path.relpath(picture, out))
    old = os.path.join(out, "_Previous pictures", f"{stem} {time.strftime('%Y-%m-%d %H%M%S')}{ext}")
    try:
        os.makedirs(os.path.dirname(old), exist_ok=True)
        shutil.copy2(picture, old)
    except OSError as e:
        raise PictureError(f"The old picture couldn't be kept, so it was not replaced: {explain(e)}") from e


def _mtime(path):
    try:
        return os.path.getmtime(path)
    except OSError:
        return None


def make_missing(settings, templates):
    """Pictures for up to PER_SYNC templates that have none: [(id, path)]. One that failed is left until its file changes."""
    look_again()
    mine = added()
    todo = [p for tid, p in templates if os.path.isfile(p) and not find(settings, tid, p, mine) and _failed.get(p, (0,))[0] != _mtime(p)]
    return make(settings, todo[:PER_SYNC]) if todo else {}


def make_soon(settings, path, replace=False):
    """Start on one picture without waiting for it. The caller asks again with state()."""
    with _index_lock:
        if path in _making:
            return
        _making.add(path)

    def run():
        try:
            make(settings, [path], replace)
        except Exception as e:
            _failed[path] = (_mtime(path), explain(e))
        finally:
            _making.discard(path)
    threading.Thread(target=run, daemon=True, name="template-picture").start()


def state(path):
    """("making", None), ("failed", why) or (None, None)."""
    if path in _making:
        return "making", None
    when, why = _failed.get(path, (0, None))
    return ("failed", why) if why and when == _mtime(path) else (None, None)

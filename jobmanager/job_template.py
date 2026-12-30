"""
job_template.py: does an open job still have an older copy of its template?
============================================================================
A job prints from its own copy in its Print folder, so replacing the file in Master Templates never reaches it. This
compares the two files. Nothing about it is stored in the database: look() reads the files every few minutes and keeps what
it found here, and the pages only use that, so a slow shared drive never holds up a list.

A copy keeps the date of the file it was made from. So a copy dated after it was put in the job was edited there, unless it
is the same as a version that was replaced.
"""
import filecmp
import json
import os
import re
import shutil
import threading
from datetime import datetime

from jobmanager import holds as HOLDS

OPEN = "status IN ('Pending','In Progress','On Hold') AND archived_at IS NULL"
KEPT = "_Previous versions"                     # the same folder name as in Master Templates
_COPY = re.compile(r"^JOB-\d+ - ", re.I)
_RENAMED = re.compile(r'^Template renamed: "(.+)" to "(.+)"$')

_lock = threading.Lock()
_compared = {}                                  # {(path, size, time, path, size, time): same contents}
_found = {}                                     # {job id: what one() returned}
_state = {"version": 0, "looked": False, "turn": 0}
_turns = {}                                     # {job id: the turn look_at() last answered for it}


def _leaf(path):
    return re.split(r"[\\/]", path or "")[-1]


def _same(a, b):
    """The same file contents. Reads them only when size and date don't settle it, and once for each pair of files."""
    x, y = os.stat(a), os.stat(b)
    if x.st_size != y.st_size:
        return False
    if abs(x.st_mtime - y.st_mtime) <= 2:       # copied with its date
        return True
    k = (a, x.st_size, x.st_mtime_ns, b, y.st_size, y.st_mtime_ns)
    if k not in _compared:
        if len(_compared) > 2000:
            _compared.clear()
        _compared[k] = filecmp.cmp(a, b, shallow=False)
    return _compared[k]


class Library:
    """The templates by file name, and the renames since: read once for all the jobs that are looked at."""

    def __init__(self, conn, root):
        self.conn, self.root, self.rows = conn, root, {}
        for r in conn.execute("SELECT id, name, file_path FROM btw_templates WHERE active=1"):
            self.rows.setdefault(_leaf(r["file_path"]).lower(), []).append(dict(r))
        self.renames = [(ts, *(n.lower() for n in m.groups())) for ts, message in conn.execute(
            "SELECT ts, message FROM activity WHERE kind='template' AND job_id IS NULL AND message LIKE 'Template renamed: %' ORDER BY id")
            if (m := _RENAMED.match(message or ""))]

    def copied_at(self, job):
        row = self.conn.execute("SELECT MAX(ts) FROM activity WHERE job_id=? AND kind='template'", (job["id"],)).fetchone()
        return row[0] or job["created_at"]

    def masters(self, job, copied_at):
        name = _COPY.sub("", _leaf(job["template_path"])).lower()
        for ts, old, new in self.renames:
            if ts >= copied_at and old == name:
                name = new
        return self.rows.get(name, [])

    def was_a_version(self, path, names):
        """The file is the same as one that was replaced in Master Templates."""
        folder = os.path.join(self.root, KEPT)
        try:
            files = os.listdir(folder)
        except OSError:
            return False
        starts = tuple(f"{n} (replaced ".lower() for n in names)
        return any(f.lower().startswith(starts) and _same(path, os.path.join(folder, f)) for f in files)


def one(job, library):
    """What to know about this job's copy, or None when it is the current one, nobody can tell, or there is no template.
    edited: someone changed the job's copy after it was put in the job."""
    mine = job.get("template_path")
    if not mine or job["status"] not in ("Pending", "In Progress", "On Hold") or job.get("archived_at"):
        return None
    try:
        copied_at = library.copied_at(job)
        rows = library.masters(job, copied_at)
        if len(rows) != 1 or _same(mine, rows[0]["file_path"]):
            return None                         # two templates with one name: no telling which one it came from
        master, st = rows[0], os.stat(rows[0]["file_path"])
        after = datetime.fromisoformat(copied_at).timestamp() + 2
        stems = {os.path.splitext(_COPY.sub("", _leaf(mine)))[0], master["name"]}
        edited = os.stat(mine).st_mtime > after and not library.was_a_version(mine, stems)
    except (OSError, ValueError):
        return None
    if edited and st.st_mtime <= after:
        return None                             # only the job's copy changed: there is no newer template
    return {"path": mine, "template_id": master["id"], "name": master["name"], "edited": edited,
            "changed": f"{datetime.fromtimestamp(st.st_mtime):%Y-%m-%d %H:%M}", "facts": [st.st_size, int(st.st_mtime)]}


def _save(new):
    if new != _found:
        _found.clear()
        _found.update(new)
        _state["version"] += 1


def look(conn, root):
    """Compare every open job's copy. False when Master Templates can't be reached: then the last answer stays."""
    if not os.path.isdir(root):
        return False
    begun = _state["turn"]
    library = Library(conn, root)
    new = {}
    for r in conn.execute(f"SELECT * FROM jobs WHERE {OPEN} AND template_path IS NOT NULL AND template_path != ''").fetchall():
        hit = one(dict(r), library)
        if hit:
            new[r["id"]] = hit
    with _lock:
        for i in [i for i, turn in _turns.items() if turn > begun]:         # swapped or opened meanwhile: that answer is newer
            new.pop(i, None)
            if i in _found:
                new[i] = _found[i]
        _turns.clear()
        _save(new)
        _state["looked"] = True
    return True


def look_at(conn, root, job):
    """Compare one job's copy right now, and keep the answer for the lists."""
    hit = one(job, Library(conn, root)) if os.path.isdir(root) else found().get(job["id"])
    with _lock:
        _state["turn"] += 1
        _turns[job["id"]] = _state["turn"]
        rest = {k: v for k, v in _found.items() if k != job["id"]}
        _save({**rest, job["id"]: hit} if hit else rest)
    return hit


def found():
    with _lock:
        return dict(_found)


def version():
    """Changes when the answer does, for the marker the pages poll."""
    return _state["version"]


def looked():
    """False until the first look after a start: until then a missing line says nothing."""
    return _state["looked"]


def for_job(job):
    """What the last look found for this job, unless it got another template since."""
    hit = found().get(job["id"])
    return hit if hit and hit["path"] == job.get("template_path") else None


def started(conn, job):
    """Labels may have been printed with the copy the job has."""
    if job["status"] == "In Progress" or job.get("ready_state") == "passed":
        return True
    if conn.execute("SELECT 1 FROM job_rolls WHERE job_id=? AND (status != 'pending' OR started_at IS NOT NULL) LIMIT 1", (job["id"],)).fetchone():
        return True
    return job["status"] == "On Hold" and HOLDS.resume_to(conn, job) == "In Progress"


def view(conn, job, hit):
    """The warning on the job's own page. kept: someone chose to stay with this copy until the template changes again."""
    if not hit:
        return None
    h = conn.execute("SELECT until, facts FROM attention_hidden WHERE key=?", (f"template:{job['id']}",)).fetchone()
    return {k: hit[k] for k in ("template_id", "name", "changed", "edited")} | {
        "started": started(conn, job), "kept": bool(h and h["until"] is None and h["facts"] == json.dumps(hit["facts"]))}


# ---------------------------------------------------------------- putting a template in the job
def _free(path):
    base, ext = os.path.splitext(path)
    n, out = 2, path
    while os.path.exists(out):
        out, n = f"{base} ({n}){ext}", n + 1
    return out


def put(src, dest, old=None):
    """Copy src to dest in the job's Print folder. A file that is already there, and the job's old copy, move to
    _Previous versions beside it unless they are the same. Raises OSError with the job as it was; ValueError when the copy
    doesn't match the original. Returns the names that were kept."""
    folder, new = os.path.dirname(dest), dest + ".copying"
    os.makedirs(folder, exist_ok=True)
    moved = []
    try:
        shutil.copy2(src, new)
        if os.path.getsize(new) != os.path.getsize(src):
            raise ValueError("The copied template didn't match the original; nothing was kept. Try again.")
        for path in dict.fromkeys(p for p in (dest, old) if p):
            if not os.path.isfile(path) or path == dest and _same(new, path):
                continue
            stem, ext = os.path.splitext(os.path.basename(path))
            os.makedirs(os.path.join(folder, KEPT), exist_ok=True)
            to = _free(os.path.join(folder, KEPT, f"{stem} (replaced {datetime.now():%Y-%m-%d %H%M%S}){ext}"))
            os.replace(path, to)                # refused while the file is open in BarTender
            moved.append((path, to))
        os.replace(new, dest)
    except (OSError, ValueError):
        for path, to in reversed(moved):
            os.replace(to, path)
        if os.path.exists(new):
            os.remove(new)
        raise
    return [os.path.basename(to) for _, to in moved]

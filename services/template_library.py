"""
The Master Templates folder: the template index, copying a template into a job, and the
file changes the Templates page makes (rename, move, replace, remove). Nothing is deleted for good.
"""
import os
import re
import shutil
import threading
import time
from datetime import datetime

import db as DB
from services.common import log_activity, now_str
from services.settings import get_settings
from services.template_pictures import folder_pic
from safe import explain


def _find_in_master(file_name):
    """Look for a template by file name in the Master Templates folder."""
    root = get_settings()["btw_template_dir"]
    if not os.path.isdir(root):
        return None
    direct = os.path.join(root, file_name)
    if os.path.isfile(direct):
        return direct
    for dirpath, _dirs, files in os.walk(root):
        for f in files:
            if f.lower() == file_name.lower():
                return os.path.join(dirpath, f)
    return None


def copy_template(tid, job_dir, job_number):
    """Copy a Master Template into the job's Print folder as '<JOB-####> - <name>.btw'.
    If the indexed path is stale, the file is looked up again in Master Templates.
    The copy is checked against the original before it counts."""
    with DB.connect() as conn:
        row = conn.execute("SELECT file_path FROM btw_templates WHERE id=?", (tid,)).fetchone()
    if not row:
        return {"error": "Template not found"}
    src = row["file_path"]
    if not os.path.isfile(src):
        name = re.split(r"[\\/]", src)[-1]
        found = _find_in_master(name)          # walks Master Templates: no connection held open meanwhile
        if not found:
            return {"error": f"Template not found in Master Templates: {name}"}
        with DB.connect() as conn:
            conn.execute("UPDATE btw_templates SET file_path=?, active=1, updated_at=? WHERE id=?", (found, now_str(), tid))
            conn.commit()
        src = found
    dest = os.path.join(job_dir, "Print", f"{job_number} - {os.path.basename(src)}")
    try:
        os.makedirs(os.path.dirname(dest), exist_ok=True)
        shutil.copy2(src, dest)
        if os.path.getsize(dest) != os.path.getsize(src):
            os.remove(dest)
            return {"error": "The copied template didn't match the original; nothing was kept. Try again."}
    except OSError as e:
        return {"error": explain(e)}
    return {"dest_path": dest, "source": src}


# Nothing here deletes a template for good. A replaced file is kept in "_Previous versions"
# and a removed one is moved to "_Removed", both inside the Master Templates folder.
TPL_RESERVED = {"_Removed", "_Previous versions"}


_BAD_CHARS = re.compile(r'[<>:"/\\|?*\x00-\x1f]')


TPL_MAX_BYTES = 200 * 1024 * 1024


def tpl_root():
    return os.path.normpath(get_settings()["btw_template_dir"])


def same_path(p):
    return os.path.normcase(os.path.realpath(p))


def path_inside(root, p):
    r, q = same_path(root), same_path(p)
    return q == r or q.startswith(r + os.sep)


def tpl_rel_dir(root, file_path):
    """Folder of a template relative to Master Templates, with '/' separators ('' = top level)."""
    try:
        rel = os.path.relpath(os.path.dirname(file_path), root)
    except ValueError:
        return ""
    return "" if rel in (".", "") or rel.startswith("..") else rel.replace("\\", "/")


def tpl_stat_update(conn, path):
    try:
        st = os.stat(path)
    except OSError:
        return
    conn.execute("UPDATE btw_templates SET file_size=?, file_mtime=? WHERE file_path=?",
                 (st.st_size, datetime.fromtimestamp(st.st_mtime).strftime("%Y-%m-%d %H:%M"), path))


def clean_template_name(name):
    """A template file name without '.btw'. Returns (stem, error)."""
    stem = re.sub(r"\.btw$", "", (name or "").strip(), flags=re.I).strip()
    if not stem:
        return None, "Type a name"
    if _BAD_CHARS.search(stem) or stem.endswith("."):
        return None, 'A name can\'t contain  < > : " / \\ | ? *  or end with a dot'
    if len(stem) > 150:
        return None, "That name is too long"
    return stem, None


def clean_template_folder(rel):
    """Validated folder parts for a path under Master Templates. Returns (parts, error)."""
    parts = [p.strip() for p in re.split(r"[\\/]+", rel or "") if p.strip()]
    for p in parts:
        if p in (".", "..") or _BAD_CHARS.search(p) or p.endswith(".") or p in TPL_RESERVED:
            return None, f'"{p}" can\'t be used as a folder name'
    if len(parts) > 4:
        return None, "Folders can go four levels deep at most"
    return parts, None


def unique_path(path):
    base, ext = os.path.splitext(path)
    n, cand = 2, path
    while os.path.exists(cand):
        cand = f"{base} ({n}){ext}"; n += 1
    return cand


def tpl_get(tid):
    with DB.connect() as conn:
        row = conn.execute("SELECT * FROM btw_templates WHERE id=? AND active=1", (tid,)).fetchone()
    return dict(row) if row else None


def template_of_job_copy(path):
    """The template file name a job's copy was made from: '<JOB-####> - <name>.btw' -> '<name>.btw'."""
    base = re.split(r"[\\/]", path or "")[-1]
    m = re.match(r"^JOB-\d+ - (.+)$", base, re.I)
    return m.group(1) if m else base


def tpl_used_counts(conn):
    """How many jobs got a copy of each template, keyed by the template's lower-case file name.
    A job's copy is '<JOB-####> - <template name>.btw'."""
    used = {}
    for r in conn.execute("SELECT template_path FROM jobs WHERE template_path IS NOT NULL AND template_path != ''"):
        key = template_of_job_copy(r["template_path"]).lower()
        used[key] = used.get(key, 0) + 1
    return used


def tpl_public(r, root, thumbs, used, pics=None):
    base = os.path.basename(r["file_path"])
    folder = tpl_rel_dir(root, r["file_path"])
    tid = str(r["id"])
    if thumbs.get(tid) != "uploaded" and folder_pic(r, pics if pics is not None else {}):
        thumbs = {**thumbs, tid: "folder"}
    return {"id": r["id"], "name": r["name"], "file_name": base, "file_path": r["file_path"],
            "folder": folder, "customer": tpl_customer(r["name"], folder), "size": r.get("file_size"),
            "modified": r.get("file_mtime"), "has_thumb": thumbs.get(tid) is True or thumbs.get(tid) in ("uploaded", "folder"),
            "preview": thumbs.get(tid) if thumbs.get(tid) in ("uploaded", "folder") else "auto" if thumbs.get(tid) is True
                       else "none" if thumbs.get(tid) is False else "unknown",
            "used": used.get(base.lower(), 0)}


# ── customers and "is this the newest file?" ──────────────────────────────────
# Master Templates are named "<Customer> - <UPC or description>". The customer is the part
# before the first " - "; a file without one goes under its top folder, or "Other".
TPL_OTHER = "Other"


def tpl_customer(name, folder=""):
    if " - " in (name or ""):
        c = name.split(" - ", 1)[0].strip()
        if c:
            return c
    top = (folder or "").split("/")[0].strip()
    return top or TPL_OTHER


def customer_key(c):
    return re.sub(r"\s+", " ", (c or "").strip()).casefold()


_TPL_NOISE = re.compile(r"\(.*?\)|\[.*?\]|\b(copy|old|new|latest|final|layout|rev\s*\d*|v\d+|version\s*\d*|"
                        r"\d{4}-\d{2}-\d{2}|\d{1,2}-\d{1,2}-\d{2,4})\b", re.I)


def tpl_family(name, folder=""):
    """Templates that are versions of the same label share a family: same customer and the same
    UPC, or else the same description once '(old layout)', 'copy', 'v2', dates and so on are
    dropped. Returns None when there's nothing to go on."""
    cust = customer_key(tpl_customer(name, folder))
    rest = name.split(" - ", 1)[1] if " - " in name else name
    m = re.search(r"(?<!\d)(\d{12,14})(?!\d)", rest)
    if m:
        return f"{cust}|upc:{m.group(1).lstrip('0')}"
    words = re.sub(r"[^a-z0-9]+", " ", _TPL_NOISE.sub(" ", rest.lower())).split()
    return f"{cust}|{' '.join(words)}" if words else None


def tpl_newer_map(rows, root):
    """{template id: the newest template of its family} for every template that has a newer one."""
    fam = {}
    for r in rows:
        k = tpl_family(r["name"], tpl_rel_dir(root, r["file_path"]))
        if k:
            fam.setdefault(k, []).append(r)
    out = {}
    for group in fam.values():
        if len(group) < 2:
            continue
        group.sort(key=lambda r: (r.get("file_mtime") or "", r["id"]), reverse=True)
        top = group[0]
        for r in group[1:]:
            if (r.get("file_mtime") or "") < (top.get("file_mtime") or ""):
                out[r["id"]] = {"id": top["id"], "name": top["name"], "modified": top.get("file_mtime"),
                                "folder": tpl_rel_dir(root, top["file_path"])}
    return out


def tpl_restat(conn, t):
    """Refresh one listed template's size and date from disk, so 'Modified' is never stale."""
    try:
        st = os.stat(t["file_path"])
    except OSError:
        t["missing"] = True
        return
    t["missing"] = False
    mt = datetime.fromtimestamp(st.st_mtime).strftime("%Y-%m-%d %H:%M")
    if mt != t.get("modified") or st.st_size != t.get("size"):
        t["modified"], t["size"] = mt, st.st_size
        conn.execute("UPDATE btw_templates SET file_size=?, file_mtime=? WHERE id=?", (st.st_size, mt, t["id"]))


def tpl_versions(root, stem):
    d = os.path.join(root, "_Previous versions")
    out = []
    try:
        for f in os.listdir(d):
            if f.startswith(stem + " (replaced ") and f.lower().endswith(".btw"):
                st = os.stat(os.path.join(d, f))
                out.append({"file": f, "size": st.st_size,
                            "modified": datetime.fromtimestamp(st.st_mtime).strftime("%Y-%m-%d %H:%M")})
    except OSError:
        pass
    return sorted(out, key=lambda v: v["file"], reverse=True)


def tpl_log(conn, msg):
    log_activity(conn, "template", None, msg)


def tpl_register(conn, path):
    ts = now_str()
    cur = conn.execute("INSERT INTO btw_templates (name, file_path, active, created_at, updated_at) VALUES (?,?,1,?,?)",
                       (os.path.splitext(os.path.basename(path))[0], path, ts, ts))
    tpl_stat_update(conn, path)
    return cur.lastrowid


def tpl_save_upload(f, dest):
    """Write an uploaded .btw to dest through a temp file, so a failed upload never leaves half a template."""
    data = f.read()
    if not data:
        return "That file is empty"
    if len(data) > TPL_MAX_BYTES:
        return "That file is larger than 200 MB"
    tmp = dest + ".uploading"
    try:
        with open(tmp, "wb") as fh:
            fh.write(data)
        os.replace(tmp, dest)
    except OSError as e:
        try: os.remove(tmp)
        except OSError: pass
        return explain(e)
    return None


_sync_lock = threading.Lock()


def sync_templates() -> dict:
    """Register every .btw under the Master Templates folder that isn't known yet,
    and hide entries whose file is gone. Runs at startup, every 6 hours, and when a UPC
    isn't found.

    If the folder is reached by a different path than the one a template was indexed
    with (Z:\\ versus \\\\server\\share), an entry whose file name appears exactly once
    among the missing entries and once among the new files is repointed, not duplicated,
    so its preview image and history stay with it."""
    with _sync_lock:                    # the 6-hourly sync, Rescan and a new UPC can ask at the same moment
        return _sync_templates()


def _sync_templates() -> dict:
    root = get_settings()["btw_template_dir"]
    if not os.path.isdir(root):
        return {"success": False, "error": f"Master Templates folder not reachable: {root}"}
    found = []
    for dirpath, dirs, files in os.walk(root):
        dirs[:] = [d for d in dirs if d not in TPL_RESERVED]      # our own backup folders aren't templates
        found += [os.path.join(dirpath, f) for f in files
                  if f.lower().endswith(".btw") and not f.startswith("~")]
    leaf = lambda p: re.split(r"[\\/]", p)[-1].lower()
    with DB.connect() as conn:
        known = {r["file_path"]: (r["id"], r["active"]) for r in
                 conn.execute("SELECT id, file_path, active FROM btw_templates")}
        ts, added, repointed = now_str(), 0, 0
        found_set = set(found)
        new_paths = [p for p in found if p not in known]
        missing = {p: tid for p, (tid, act) in known.items() if act and p not in found_set}

        by_old, by_new = {}, {}
        for p in missing: by_old.setdefault(leaf(p), []).append(p)
        for p in new_paths: by_new.setdefault(leaf(p), []).append(p)
        for name, olds in by_old.items():
            news = by_new.get(name, [])
            if len(olds) == 1 and len(news) == 1:
                conn.execute("UPDATE btw_templates SET file_path=?, active=1, updated_at=? WHERE id=?",
                             (news[0], ts, missing[olds[0]]))
                repointed += 1
                new_paths.remove(news[0]); del missing[olds[0]]

        for path in new_paths:
            conn.execute("INSERT INTO btw_templates (name, file_path, active, created_at, updated_at)"
                         " VALUES (?, ?, 1, ?, ?)", (os.path.splitext(os.path.basename(path))[0], path, ts, ts))
            added += 1
        for path in found:                                   # bring back entries that reappeared
            if path in known and not known[path][1]:
                conn.execute("UPDATE btw_templates SET active=1, updated_at=? WHERE id=?", (ts, known[path][0]))
                added += 1

        active_n = sum(1 for _, a in known.values() if a)
        # If most known templates still look "missing", the folder is probably the wrong one
        # or temporarily unreachable. Hide nothing in that case.
        skipped = bool(missing) and len(missing) > active_n / 2
        if not skipped:
            for tid in missing.values():
                conn.execute("UPDATE btw_templates SET active=0, updated_at=? WHERE id=?", (ts, tid))
        for path in found:                                   # size and date for sorting and the detail panel
            tpl_stat_update(conn, path)
        conn.commit()
    return {"success": True, "found": len(found), "added": added, "repointed": repointed,
            "hidden": 0 if skipped else len(missing),
            "warning": (f"{len(missing)} registered templates weren't found under {root}. Nothing was "
                        "hidden. Check that this is the folder the templates were registered from.")
            if skipped else None}


def start_template_sync():
    def run():
        while True:
            try:
                r = sync_templates()
                print(f"  [TPL] {r['found']} templates, {r['added']} new" if r["success"] else f"  [TPL] {r['error']}")
            except Exception as e:
                print(f"  [TPL] sync failed: {e}")
            time.sleep(6 * 3600)
    threading.Thread(target=run, daemon=True, name="template-sync").start()

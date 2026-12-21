"""
Label pictures for templates. In order: a picture added on the Templates page, the team's Template Pictures
folder (read in place, matched by name), then the picture saved inside the .btw itself (template_preview.py).
"""
import os
import re
import threading
import time

from config import THUMBNAIL_DIR
from safe import inside
import template_preview as TPV
from services.common import now_str
from services.settings import get_settings


PIC_EXTS = (".png", ".jpg", ".jpeg", ".gif", ".webp", ".bmp")
_PIC_EXT_NAME = {e: e for e in PIC_EXTS}       # maps a checked extension to our own constant string
PIC_MAX = 5 * 1024 * 1024

# Pictures found inside .btw files are cached here as "<id>-<mtime>-<size>.<ext>" (or ".none"
# when the file holds none), so a changed file is looked at again. It's a cache: not backed up.
PREVIEW_CACHE_DIR = THUMBNAIL_DIR + "_auto"


def thumb_for(tid):
    """The picture added on the page for this template, if any."""
    try:
        for f in os.listdir(THUMBNAIL_DIR):
            if os.path.splitext(f)[0] == str(tid):
                return os.path.join(THUMBNAIL_DIR, f)
    except OSError:
        pass
    return None


def thumb_ids():
    """{template id (str): 'uploaded' | True (picture found in the .btw) | False (none in it)}.
    Ids that were never looked at are left out."""
    out = {}
    try:
        for f in os.listdir(PREVIEW_CACHE_DIR):
            tid, _, rest = f.partition("-")
            if tid.isdigit():
                out[tid] = not rest.endswith(".none")
    except OSError:
        pass
    try:
        for f in os.listdir(THUMBNAIL_DIR):
            out[os.path.splitext(f)[0]] = "uploaded"
    except OSError:
        pass
    return out


# The team's own pictures: a folder of images named like the templates
# ("Acme - 012345678905.png" for "Acme - 012345678905.btw"), subfolders included. Read in place,
# never copied or changed. The name index is rebuilt at most once a minute.
_PICS = {"at": 0.0, "dir": None, "index": {}}
_PICS_LOCK = threading.Lock()


def _pic_key(stem):
    return re.sub(r"\.btw$", "", (stem or "").strip(), flags=re.I).casefold()


def pic_index(force=False):
    d = (get_settings().get("template_pictures_dir") or "").strip()
    with _PICS_LOCK:
        if not force and _PICS["dir"] == d and time.time() - _PICS["at"] < 60:
            return _PICS["index"]
    idx = {}
    if d and os.path.isdir(d):
        for base, dirs, files in os.walk(d):
            dirs[:] = [x for x in dirs if not x.startswith((".", "_"))]
            if base[len(d):].count(os.sep) > 4:
                dirs[:] = []
            for f in files:
                stem, ext = os.path.splitext(f)
                if ext.lower() in PIC_EXTS:
                    k = _pic_key(stem)
                    p = os.path.join(base, f)
                    if k not in idx or os.path.getmtime(p) > os.path.getmtime(idx[k]):   # newest wins
                        idx[k] = p
    with _PICS_LOCK:
        _PICS.update(at=time.time(), dir=d, index=idx)
    return idx


def folder_pic(row, idx=None):
    idx = pic_index() if idx is None else idx
    stem = os.path.splitext(os.path.basename(row["file_path"]))[0]
    return idx.get(_pic_key(stem)) or idx.get(_pic_key(row["name"]))


def auto_preview(tid, path):
    """(path of the cached picture, or None) for a template file, reading the .btw only when it changed."""
    try:
        st = os.stat(path)
    except OSError:
        return None
    key = f"{tid}-{int(st.st_mtime)}-{st.st_size}"
    try:
        have = [f for f in os.listdir(PREVIEW_CACHE_DIR) if f.startswith(f"{tid}-")]
    except OSError:
        have = []
    for f in have:
        if os.path.splitext(f)[0] == key:
            return None if f.endswith(".none") else os.path.join(PREVIEW_CACHE_DIR, f)
    found = TPV.find_preview(path)
    try:
        os.makedirs(PREVIEW_CACHE_DIR, exist_ok=True)
        for f in have:
            os.remove(os.path.join(PREVIEW_CACHE_DIR, f))
        dest = inside(PREVIEW_CACHE_DIR, f"{int(tid)}-{int(st.st_mtime)}-{int(st.st_size)}" + (TPV.EXT[found[1]] if found else ".none"))
        with open(dest, "wb") as fh:
            fh.write(found[0] if found else b"")
    except (OSError, ValueError):
        return None
    return dest if found else None


def thumb_save(conn, tid, data, ext):
    """Store an uploaded preview picture for a template, replacing any earlier one."""
    ext = _PIC_EXT_NAME.get((ext or "").lower())
    if not ext:
        raise ValueError("not a picture")
    old = thumb_for(tid)
    if old:
        os.remove(old)
    os.makedirs(THUMBNAIL_DIR, exist_ok=True)
    path = inside(THUMBNAIL_DIR, f"{int(tid)}{ext}")
    with open(path, "wb") as fh:
        fh.write(data)
    conn.execute("UPDATE btw_templates SET thumbnail_path=?, updated_at=? WHERE id=?", (path, now_str(), tid))

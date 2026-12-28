"""
template_zip.py: label pictures for many templates at once, from a zip
======================================================================
A picture belongs to the template with the same name ("Acme - 0123.png" for "Acme - 0123.btw"). Capitals and the folders
inside the zip don't matter. Names in the zip are only compared, never used to write a file, and nothing is unpacked to disk.
"""
import os
import re
import shutil
import tempfile
import zipfile
import zlib

MAX_BYTES = 5 * 1024 * 1024          # one picture
MAX_FILES = 5000
_SKIP = {"thumbs.db", "desktop.ini"}
_BAD_READ = (zipfile.BadZipFile, zlib.error, EOFError, OSError, RuntimeError, NotImplementedError)


def kind(data):
    """The file extension for these bytes, or None when they aren't a picture the app can show."""
    if data.startswith(b"\x89PNG\r\n\x1a\n"):
        return ".png"
    if data.startswith(b"\xff\xd8\xff"):
        return ".jpg"
    if data[:6] in (b"GIF87a", b"GIF89a"):
        return ".gif"
    if data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        return ".webp"
    return None


def _read(z, info):
    """(picture bytes, None) or (None, why not). Stops at the limit whatever size the zip claims."""
    try:
        with z.open(info) as fh:
            data = fh.read(MAX_BYTES + 1)
    except _BAD_READ:
        return None, "can't be read (damaged or has a password)"
    if len(data) > MAX_BYTES:
        return None, "larger than 5 MB"
    return (data, None) if kind(data) else (None, "not a PNG, JPG, GIF or WEBP picture")


def _for_zipfile(stream):
    """zipfile asks stream.seekable(). Before Python 3.11 an upload's temporary file has no such method, so it gets a
    copy in a file that has. The copy is on disk, not in memory: an upload can be large."""
    if hasattr(stream, "seekable"):
        return stream
    copy = tempfile.TemporaryFile()
    shutil.copyfileobj(stream, copy)
    copy.seek(0)
    return copy


def read(stream, templates):
    """Match a zip to templates [{"id", "name", "file_path"}]. Returns (problem, matches, unmatched,
    bad): problem says why the zip can't be used at all, matches is a list of (file name, template, function that returns
    its bytes), and bad says why a file was left out."""
    try:
        z = zipfile.ZipFile(_for_zipfile(stream))
    except _BAD_READ + (ValueError,):
        return "That isn't a zip file, or it is damaged", [], [], []
    files = [i for i in z.infolist() if not i.is_dir()]
    if len(files) > MAX_FILES:
        return f"That zip has more than {MAX_FILES:,} files. Split it into smaller ones.", [], [], []
    by_name = {}
    for t in templates:
        stem = os.path.splitext(re.split(r"[\\/]", t["file_path"])[-1])[0]
        for name in {stem.casefold(), t["name"].casefold()}:
            by_name.setdefault(name, []).append(t)
    matches, unmatched, bad, taken = [], [], [], set()
    for info in files:
        base = re.split(r"[\\/]", info.filename)[-1]
        if not base or base.startswith(".") or base.lower() in _SKIP or info.filename.startswith("__MACOSX/"):
            continue
        stem = os.path.splitext(base)[0].strip()
        if stem.lower().endswith(".btw"):                    # "Acme - 0123.btw.png" works too
            stem = stem[:-4]
        hits = by_name.get(stem.casefold())
        if not hits:
            unmatched.append(info.filename)
            continue
        fresh = [t for t in hits if t["id"] not in taken]
        if not fresh:
            bad.append({"file": info.filename, "why": "another picture in the zip has this name"})
            continue
        data, why = _read(z, info)
        if why:
            bad.append({"file": info.filename, "why": why})
            continue
        for t in fresh:
            taken.add(t["id"])
            matches.append((info.filename, t, lambda i=info: _read(z, i)[0]))
    return None, matches, sorted(unmatched, key=str.lower), bad

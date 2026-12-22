"""
Two guards used wherever outside input meets files or error text.

inside(root, *names)   a path under root, or PathError. Use it for every file name built from something typed or sent.
explain(e)             what to show people for a caught error. The app's own messages come through as written; system
                       errors become plain words, and the full detail goes to the Job Manager window on the host PC.
"""
import errno
import os
import sqlite3
import traceback
import zipfile


class PlainError(Exception):
    """An error whose message is written for the person using the app."""


class PathError(ValueError):
    """A file name that would land outside the folder it belongs in."""


def inside(root, *names):
    root = os.path.normpath(root)
    path = os.path.normpath(os.path.join(root, *names))
    if not path.startswith(root.rstrip(os.sep) + os.sep):
        raise PathError("That name can't be used for a file")
    return path


_OS_WORDS = {
    errno.EACCES: "it is open in another program, or this PC isn't allowed to change it",
    errno.EPERM: "this PC isn't allowed to change it",
    errno.EBUSY: "it is in use by another program",
    errno.ENOENT: "the file or folder can't be found. Is the share connected?",
    errno.EEXIST: "a file with that name is already there",
    errno.ENOSPC: "the disk is full",
    errno.EROFS: "the folder is read-only",
    errno.ENAMETOOLONG: "the name is too long",
}


def explain(e):
    if isinstance(e, (PlainError, ValueError, RuntimeError)) and not isinstance(e, UnicodeError) and e.args:
        return f"{e.args[0]}"
    if isinstance(e, OSError):
        if e.errno is None and e.args:                      # raised by the app itself, with its own words
            return f"{e.args[0]}"
        print(f"  [ERROR] {e}")
        said = _OS_WORDS.get(e.errno, "the file or folder couldn't be used. Is the share connected?")
        name = os.path.basename(os.fsdecode(e.filename)) if isinstance(e.filename, (str, bytes)) else ""
        return f"{name}: {said}" if name else said
    traceback.print_exception(type(e), e, e.__traceback__)
    if isinstance(e, sqlite3.OperationalError) and "locked" in str(e):
        return "the database is busy, try again in a moment"
    if isinstance(e, sqlite3.Error):
        return "the database reported a problem (details are in the Job Manager window on the host PC)"
    if isinstance(e, zipfile.BadZipFile):
        return "the zip file is damaged or isn't a zip file"
    return "something unexpected went wrong (details are in the Job Manager window on the host PC)"

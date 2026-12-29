"""Keeps the tests off the share. The real templates, proofs and job folders are on Z:, and a PC that runs the tests may have it mapped.

local_defaults() points a test's copy of the app at its own folder. block() is the backstop inside the test run: to a test, Z: and
network paths look unplugged, and opening, listing or changing anything there is stopped and noted in TRIED (conftest.py fails the test)."""
import glob
import os
import pathlib
import re
import shutil
import sys

TRIED = []
_real_stat = os.stat
_USES = {"open": 1, "os.listdir": 1, "os.scandir": 1, "os.mkdir": 1, "os.rename": 2, "os.remove": 1, "os.rmdir": 1, "os.link": 2, "os.symlink": 2,
         "os.truncate": 1, "os.utime": 1, "os.chmod": 1, "os.chdir": 1, "sqlite3.connect": 1, "_winapi.CopyFile2": 2, "_winapi.CreateFile": 1,      # how many paths each one is called with
         "shutil.copyfile": 2, "shutil.copytree": 2, "shutil.move": 2, "shutil.rmtree": 1}


def is_share(path):
    """Z: or a network path. \\\\?\\C:\\... and \\\\.\\pipe\\... are on this PC."""
    if not isinstance(path, (str, bytes, os.PathLike)):
        return False
    p = os.fsdecode(path)
    if os.name == "nt":
        p = p.replace("/", "\\")                           # elsewhere //x is an ordinary path
    if p.startswith("\\\\?\\"):
        p = p[4:]
        if p[:4].upper() == "UNC\\":
            return True
    return p[:2].upper() == "Z:" or (p.startswith("\\\\") and not p.startswith("\\\\.\\"))


def _unplugged(path):
    return FileNotFoundError(2, "Tests can't use the share", os.fsdecode(path))


def _watch(event, args):
    for path in args[:_USES.get(event, 0)]:
        if is_share(path):
            TRIED.append(f"{event} {os.fsdecode(path)}")
            raise _unplugged(path)


def _wrap(module, name, on_share):
    real = getattr(module, name)

    def checked(path, *a, **k):
        return on_share(path) if is_share(path) else real(path, *a, **k)
    checked.__name__ = name
    for known in (os.supports_fd, os.supports_dir_fd, os.supports_follow_symlinks, os.supports_effective_ids):
        if real in known:
            known.add(checked)
    setattr(module, name, checked)


def block():
    """For the whole run, so a background worker can't outlive it."""
    def refuse(path):
        raise _unplugged(path)

    def stat(path, *a, **k):
        return refuse(path) if is_share(path) else _real_stat(path, *a, **k)
    for known in (os.supports_fd, os.supports_dir_fd, os.supports_follow_symlinks):
        if _real_stat in known:
            known.add(stat)
    os.stat = stat
    accessor = getattr(pathlib, "_NormalAccessor", None)   # Python 3.10: pathlib kept its own copy of os.stat, so Path.exists()
    if accessor is not None and accessor.stat is _real_stat:    # really asked the missing server, which now and then answers
        accessor.stat = staticmethod(stat)                 # with an error pathlib doesn't take for "not there"
    _wrap(os, "lstat", refuse)
    _wrap(os, "access", lambda p: False)
    _wrap(shutil, "disk_usage", refuse)
    for name in ("exists", "lexists", "isfile", "isdir", "islink"):
        _wrap(os.path, name, lambda p: False)
    _wrap(os.path, "realpath", lambda p: os.path.normpath(p))
    sys.addaudithook(_watch)


def local_defaults(root):
    """Swap every built-in Z: folder in this copy of the app for one inside it that isn't there, also for tests that start app.py by itself."""
    swapped = 0
    for path in glob.glob(os.path.join(root, "**", "*.py"), recursive=True):
        with open(path, encoding="utf-8", newline="") as f:
            text = f.read()
        new, n = re.subn(r'r"Z:\\', lambda m: f'r"{os.path.join(root, "no_share")}{os.sep}', text)
        if n:
            swapped += n
            with open(path, "w", encoding="utf-8", newline="") as f:
                f.write(new)
    assert swapped, "No built-in Z: folder was found in the app. If they moved, update local_defaults()."

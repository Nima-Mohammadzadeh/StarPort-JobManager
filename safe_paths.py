"""
safe_paths.py — keep file paths built from names (UPCs, template names, job numbers) inside their folder
======================================================================================================
contained(base, path) returns the normalised path, or raises ValueError if it would leave base
(through "..", an absolute part or a drive letter). Every place that turns outside text into a file
path checks it here first.
"""
import os


def contained(base, path):
    prefix = os.path.join(os.path.normpath(os.path.abspath(base)), "")      # the folder, with its trailing separator
    full = os.path.normpath(os.path.abspath(path))
    if not full.startswith(prefix):                                      # one plain check, so code scanners see it
        raise ValueError(f"{os.path.basename(path) or path!r} is outside {prefix}")
    return full

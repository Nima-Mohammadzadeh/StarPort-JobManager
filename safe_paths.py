"""
safe_paths.py — keep file paths built from names (UPCs, template names, job numbers) inside their folder
======================================================================================================
contained(base, path) returns the normalised path, or raises ValueError if it would leave base
(through "..", an absolute part or a drive letter). Every place that turns outside text into a file
path checks it here first.
"""
import os


def contained(base, path):
    root = os.path.normpath(os.path.abspath(base))
    full = os.path.normpath(os.path.abspath(path))
    if full != root and not full.startswith(root.rstrip(os.sep) + os.sep):
        raise ValueError(f"{os.path.basename(path) or path!r} is outside {root}")
    return full

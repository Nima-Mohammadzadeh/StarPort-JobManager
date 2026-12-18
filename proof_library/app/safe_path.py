"""Keep file paths built from request values inside their folder."""
import os
from pathlib import Path


def inside(base, *parts):
    """base/parts as a Path, only if it stays inside base (no '..', no absolute parts, no links out)."""
    root = os.path.realpath(str(base))
    path = os.path.realpath(os.path.join(root, *(str(p) for p in parts)))
    if path != root and not path.startswith(root + os.sep):
        raise ValueError('Path leaves its folder.')
    return Path(path)

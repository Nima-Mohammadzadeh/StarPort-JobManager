"""App code for tests that need no install: loaded from the source tree, and never left loaded.

Only for code that stands alone. Anything that reads config.ini, the database or the serial registry needs the jm fixture.
"""
import importlib
import sys

import conftest


def load(name):
    """A module from the repo, e.g. load("ribbon"). It may import other app modules, but never config."""
    conftest.forget_app()
    sys.modules["config"] = None            # importing config from the repo would read or create the real config.ini
    sys.path.insert(0, conftest.SRC)
    try:
        return importlib.import_module(name)
    finally:
        sys.path.remove(conftest.SRC)
        conftest.forget_app()

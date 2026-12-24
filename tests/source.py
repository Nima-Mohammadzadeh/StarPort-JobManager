"""App code for tests that need no install: loaded from the source tree, and never left loaded.

Only for code that stands alone. Anything that reads config.ini, the database or the serial registry needs the jm fixture.
"""
import importlib
import sys

import conftest

# These find the real database or serial registry from the folder they sit in, so they are never loaded from the repo.
NEVER = ("config", "db", "serial_registry", "serial_store", "sheet_serials", "backup")


def load(name):
    """A module from the repo, e.g. load("jobmanager.ribbon"). It may import other app modules, but none of NEVER."""
    if "app" in sys.modules or "config" in sys.modules:
        raise RuntimeError("source.load() would unload this test's install. Import the module from the install instead.")
    conftest.forget_app()
    sys.modules.update(dict.fromkeys(NEVER))            # None: importing one of them is an ImportError
    sys.path.insert(0, conftest.SRC)
    try:
        return importlib.import_module(name)
    finally:
        sys.path.remove(conftest.SRC)
        conftest.forget_app(note=False)                 # from the repo on purpose

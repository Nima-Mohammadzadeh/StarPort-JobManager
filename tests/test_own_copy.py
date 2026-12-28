"""The harness itself: a test only ever runs its own copy of the app, never the repo, whose config.py finds real data."""
import importlib
import os
import sys

import pytest

import conftest
import source


def test_the_repo_is_not_on_the_import_path():
    assert conftest.SRC not in [os.path.realpath(p or os.getcwd()) for p in sys.path]


@pytest.mark.parametrize("missing", ["config.py", "db.py", "serial_registry.py"])
def test_an_install_with_a_module_missing_stops_before_it_writes(jm, missing):
    before = set(os.listdir(conftest.SRC))
    os.remove(os.path.join(jm.root, missing))
    with pytest.raises((ImportError, AttributeError)):        # the data folder serial_registry/ answers to that name, but is empty
        jm.load()
    assert set(os.listdir(conftest.SRC)) - before <= {"__pycache__"}


def test_code_from_the_repo_is_noticed_even_after_it_is_dropped(jm):
    sys.path.insert(0, conftest.SRC)
    sys.modules.pop("safe", None)
    importlib.import_module("safe")
    conftest.forget_app()                                # what a test's own clean-up does
    assert conftest.FROM_THE_REPO == ["safe"]
    conftest.FROM_THE_REPO.clear()                       # on purpose here


@pytest.mark.parametrize("name", source.NEVER)
def test_code_that_finds_real_data_is_never_loaded_from_the_repo(name):
    with pytest.raises(ImportError):
        source.load(name)


def test_source_load_does_not_unload_an_install(jm):
    with pytest.raises(RuntimeError):
        source.load("jobmanager.output.generators")
    assert sys.modules["config"] is jm.config

"""Names from requests (UPCs, template names, job numbers) never become file paths outside their folder."""
import os
import sys

import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from safe_paths import contained  # noqa: E402


def test_inside_is_allowed(tmp_path):
    assert contained(tmp_path, tmp_path / "a" / "b.txt") == os.path.normpath(str(tmp_path / "a" / "b.txt"))
    assert contained(tmp_path, tmp_path) == os.path.normpath(str(tmp_path))


@pytest.mark.parametrize("name", ["../x.txt", "a/../../x.txt", "/etc/passwd"])
def test_outside_is_refused(tmp_path, name):
    with pytest.raises(ValueError):
        contained(tmp_path / "base", os.path.join(str(tmp_path / "base"), name))


def test_sibling_with_same_prefix_is_refused(tmp_path):
    with pytest.raises(ValueError):
        contained(tmp_path / "base", tmp_path / "base2" / "x")


def test_serial_registry_refuses_a_upc_that_leaves_its_folder(jm):
    with pytest.raises(ValueError):
        jm.R._registry_path("../../evil")
    assert jm.R._registry_path("012345678905").endswith("012345678905.txt")

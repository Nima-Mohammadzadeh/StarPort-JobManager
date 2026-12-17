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


def test_tools_page_still_downloads_a_jobs_database_and_checklist(jm):
    res = jm.job(1, qty=100)
    c = jm.app.app.test_client()
    r = c.post("/api/tools/database", json={"mode": "job", "job_id": res["job"]["id"]})
    assert r.status_code == 200, r.get_data(as_text=True)
    assert r.data[:2] in (b"PK", b"Se")                   # an .xlsx (zip) or the .csv fallback
    r = c.get(f"/tools/checklist?job_id={res['job']['id']}")
    assert r.status_code == 200 and b"<html" in r.data.lower()

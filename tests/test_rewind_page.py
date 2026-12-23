"""The rewind page: what it serves, and Node's tests of its script (static/rewind_page.js)."""
import os
import re
import shutil
import subprocess

import pytest

HERE = os.path.dirname(os.path.abspath(__file__))


def test_page_loads_its_scripts_for_this_version(jm):
    """The version is in the address, so an update is never mixed with a script the device kept."""
    c = jm.app.app.test_client()
    page = c.get("/rewind")
    assert page.status_code == 200
    html = page.get_data(as_text=True)
    assert "window.jmScan" in html
    scripts = [f"/static/{name}.js?v={jm.app.APP_VERSION}" for name in ("rewind_core", "rewind_page")]
    assert re.findall(r'<script src="([^"]+)"', html) == scripts                # the page needs the core first
    for src in scripts:
        assert c.get(src).status_code == 200


def test_page_leaves_scans_dialogs_and_the_connection_to_the_tested_script(jm):
    """rewind_page.js holds the rules and has the tests, so the page must not keep its own."""
    html = jm.app.app.test_client().get("/rewind").get_data(as_text=True)
    assert "window.jmScan = scan => SC.scan(scan);" in html
    assert 'aria-labelledby="dlgname"' in html
    assert not re.search(r"S\.offline", html)


def test_rewind_page_node_tests():
    node = shutil.which("node")
    if not node:
        pytest.skip("node is not installed")
    r = subprocess.run([node, "--test", os.path.join(HERE, "rewind_page_test.js")],
                       capture_output=True, text=True, encoding="utf-8", timeout=60)
    assert r.returncode == 0, r.stdout + r.stderr

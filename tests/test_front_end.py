"""The page logic is plain JavaScript, tested in tests/*_test.js. Node runs every one of those files here,
so a new file is picked up by its name alone. The script files under static/proofs are also checked for syntax."""
import glob
import os
import shutil
import subprocess

import pytest

HERE = os.path.dirname(os.path.abspath(__file__))
FILES = sorted(os.path.basename(p) for p in glob.glob(os.path.join(HERE, "*_test.js")))
STATIC = os.path.join(os.path.dirname(HERE), "static", "proofs")
STATIC_FILES = sorted(os.path.basename(p) for p in glob.glob(os.path.join(STATIC, "*.js")))


def find_node():
    """Without node these tests are skipped on someone's own PC, but never in CI, where a skip would hide a broken page."""
    node = shutil.which("node")
    if not node and os.environ.get("CI"):
        pytest.fail("node is required in CI: the front-end checks must not be skipped there")
    if not node:
        pytest.skip("node is not installed")
    return node


def test_there_are_front_end_tests():
    assert len(FILES) >= 17, FILES          # a wrong folder or pattern must not pass by running nothing
    assert len(STATIC_FILES) >= 5, STATIC_FILES


@pytest.mark.parametrize("name", FILES)
def test_node(name):
    node = find_node()
    r = subprocess.run([node, "--test", os.path.join(HERE, name)], capture_output=True, text=True, timeout=120)
    assert r.returncode == 0, r.stdout + r.stderr
    assert "\n# pass 0\n" not in r.stdout, f"{name} ran no tests"


@pytest.mark.parametrize("name", STATIC_FILES)
def test_static_script_is_valid_javascript(name):
    """node --check reads the file and runs nothing."""
    node = find_node()
    r = subprocess.run([node, "--check", os.path.join(STATIC, name)], capture_output=True, text=True, timeout=120)
    assert r.returncode == 0, r.stdout + r.stderr

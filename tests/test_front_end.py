"""The page logic is plain JavaScript, tested in tests/*_test.js. Node runs every one of those files here,
so a new file is picked up by its name alone."""
import glob
import os
import shutil
import subprocess

import pytest

HERE = os.path.dirname(os.path.abspath(__file__))
FILES = sorted(os.path.basename(p) for p in glob.glob(os.path.join(HERE, "*_test.js")))


def test_there_are_front_end_tests():
    assert len(FILES) >= 17, FILES          # a wrong folder or pattern must not pass by running nothing


@pytest.mark.parametrize("name", FILES)
def test_node(name):
    node = shutil.which("node")
    if not node:
        pytest.skip("node is not installed")
    r = subprocess.run([node, "--test", os.path.join(HERE, name)], capture_output=True, text=True, timeout=120)
    assert r.returncode == 0, r.stdout + r.stderr
    assert "\n# pass 0\n" not in r.stdout, f"{name} ran no tests"

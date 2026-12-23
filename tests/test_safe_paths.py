"""Names from requests (UPCs, template names, job numbers) never become file paths outside their folder."""
import time

import pytest


def test_serial_registry_refuses_a_upc_that_leaves_its_folder(jm):
    for path in (jm.R._registry_path, jm.R._lock_path):
        with pytest.raises(ValueError):
            path("../../evil")
    assert jm.R._registry_path("012345678905").endswith("012345678905.txt")


@pytest.mark.parametrize("text,sizes", [
    ('2x3', [(2.0, 3.0)]), ('.5 X 1', [(0.5, 1.0)]), ('4 × 2.5 white', [(2.5, 4.0)]), ('1x2 and 3x4', [(1.0, 2.0), (3.0, 4.0)]),
    ('1 x 2 x 3', [(1.0, 2.0)]), ('2" x 3"', []), ('no size', []), ('', []),
])
def test_label_sizes_read_as_before(jm, text, sizes):
    assert jm.app._sizes(text) == sizes


def test_a_very_long_number_does_not_stall_label_size_reading(jm):
    started = time.time()
    jm.app._sizes("9" * 100_000)
    assert time.time() - started < 1

"""Templates page: Remove added picture, and the other files for the same label."""
import io
import os
import time

import pytest

PNG = b"\x89PNG\r\n\x1a\nMOCK"
NEW, OLD = "Acme Apparel - 012345678905", "Acme Apparel - 012345678905 (old layout)"
OLDEST, OTHER = "Acme Apparel - 012345678905 copy", "Acme Apparel - 012345678905 4x2"


@pytest.fixture
def lib(jm, tmp_path):
    root = tmp_path / "Master Templates"
    for rel, days in ((f"Acme Apparel/{NEW}", 2), (f"Acme Apparel/Archive/{OLD}", 200), (f"Acme Apparel/{OLDEST}", 400),
                      (f"Acme Apparel/{OTHER}", 1), ("Beta Foods/Beta Foods - 012345678905", 1)):
        path = root / f"{rel}.btw"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(b"MOCK")
        t = time.time() - days * 86400
        os.utime(path, (t, t))
    c = jm.app.app.test_client()
    assert c.post("/api/settings", json={"btw_template_dir": str(root)}).status_code == 200
    assert c.post("/api/templates/sync").get_json()["found"] == 5
    return c, root, {t["name"]: t["id"] for t in c.get("/api/templates?per=200").get_json()["templates"]}


def _add(c, tid, name="p.png"):
    r = c.post(f"/api/templates/{tid}/thumbnail", data={"file": (io.BytesIO(PNG), name)}, content_type="multipart/form-data")
    assert r.status_code == 200, r.get_json()


def test_other_files_for_the_same_label(lib):
    c, _, ids = lib
    same = lambda n: c.get(f"/api/templates/{ids[n]}").get_json()["same_label"]
    assert [f["name"] for f in same(NEW)] == [OLD, OLDEST]           # newest first
    assert same(NEW)[0]["folder"] == "Acme Apparel/Archive" and same(NEW)[0]["modified"]
    assert [f["name"] for f in same(OLD)] == [NEW, OLDEST]
    assert same(OTHER) == []                                         # another size with the same UPC is another label


def test_a_file_that_is_gone_is_not_listed(lib):
    c, root, ids = lib
    (root / "Acme Apparel" / "Archive" / f"{OLD}.btw").unlink()
    assert [f["name"] for f in c.get(f"/api/templates/{ids[NEW]}").get_json()["same_label"]] == [OLDEST]


def test_remove_added_picture(lib):
    c, root, ids = lib
    a, b = ids[NEW], ids[OLD]
    _add(c, a); _add(c, b, "p.jpg")
    assert c.get(f"/api/templates/{a}").get_json()["added_picture"] is True
    assert c.delete(f"/api/templates/{a}/thumbnail").status_code == 200
    d = c.get(f"/api/templates/{a}").get_json()
    assert d["added_picture"] is False and d["has_thumb"] is False
    assert c.get(f"/api/templates/{a}/thumbnail").status_code == 404
    assert c.get(f"/api/templates/{b}/thumbnail").status_code == 200           # the other template keeps its picture
    assert (root / "Acme Apparel" / f"{NEW}.btw").read_bytes() == b"MOCK"      # the template file isn't touched
    assert any(NEW in str(x) and "picture removed" in str(x) for x in c.get("/api/activity").get_json()["items"])
    _add(c, a)                                                                 # and a new one can be added
    assert c.get(f"/api/templates/{a}/thumbnail").data == PNG


def test_nothing_to_remove(lib):
    c, _, ids = lib
    assert c.delete(f"/api/templates/{ids[NEW]}/thumbnail").status_code == 404
    assert c.delete("/api/templates/99999/thumbnail").status_code == 404

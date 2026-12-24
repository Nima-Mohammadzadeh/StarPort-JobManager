"""Label pictures for many templates, from a zip."""
import io
import os
import zipfile

import pytest

import source

Z = source.load("jobmanager.template_zip")

PNG = b"\x89PNG\r\n\x1a\n" + b"picture"
JPG = b"\xff\xd8\xff" + b"picture"


def make(files):
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        for name, data in files:
            z.writestr(name, data)
    return buf.getvalue()


@pytest.fixture
def lib(jm, tmp_path):
    root = tmp_path / "Master Templates"
    for rel in ("Acme/Acme - tag.btw", "Beta/Beta - 036000291452.btw", "Blank.btw"):
        p = root / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_bytes(b"MOCK")
    c = jm.app.app.test_client()
    c.post("/api/settings", json={"btw_template_dir": str(root)})
    c.post("/api/templates/sync")
    return c, {t["name"]: t["id"] for t in c.get("/api/templates?per=50").get_json()["templates"]}, jm


def send(c, data, **form):
    return c.post("/api/templates/pictures/import", content_type="multipart/form-data",
                  data={"file": (io.BytesIO(data), "pics.zip"), **form})


def picture(c, tid):
    r = c.get(f"/api/templates/{tid}/thumbnail")
    return r.data if r.status_code == 200 else None


def test_checks_first_then_saves(lib):
    c, ids, _ = lib
    c.post(f"/api/templates/{ids['Acme - tag']}/thumbnail", data={"file": (io.BytesIO(PNG + b"mine"), "a.png")}, content_type="multipart/form-data")
    data = make([("x/ACME - TAG.png", PNG), ("Beta - 036000291452.btw.jpeg", JPG), ("x/beta - 036000291452.png", PNG), ("Nobody.png", PNG),
                 ("__MACOSX/._Blank.png", b"x"), ("Thumbs.db", b"x")])
    d = send(c, data).get_json()
    assert [x["template"] for x in d["new"]] == ["Beta - 036000291452"] and [x["template"] for x in d["had"]] == ["Acme - tag"]
    assert d["unmatched"] == ["Nobody.png"] and [b["file"] for b in d["bad"]] == ["x/beta - 036000291452.png"]
    assert d["saved"] == 0 and picture(c, ids["Beta - 036000291452"]) is None

    assert send(c, data, apply="1").get_json()["saved"] == 1
    assert picture(c, ids["Beta - 036000291452"]) == JPG and picture(c, ids["Acme - tag"]) == PNG + b"mine"
    assert send(c, data, apply="1", replace="1").get_json()["saved"] == 2
    assert picture(c, ids["Acme - tag"]) == PNG
    assert "imported from pics.zip" in str(c.get("/api/activity").get_json())


def test_only_real_pictures_and_never_outside_the_folder(lib):
    c, ids, jm = lib
    before = {os.path.join(d, f) for d, _, fs in os.walk(jm.root) for f in fs}
    data = make([("../../Blank.png", b"<svg onload=alert(1)>"), ("../../evil.png", PNG), ("..\\Acme - tag.png", PNG)])
    d = send(c, data, apply="1").get_json()
    assert d["saved"] == 1 and "not a PNG" in d["bad"][0]["why"] and d["unmatched"] == ["../../evil.png"]
    new = {os.path.join(d_, f) for d_, _, fs in os.walk(jm.root) for f in fs} - before
    assert [os.path.basename(p) for p in new if p.endswith((".png", ".saving"))] == [f"{ids['Acme - tag']}.png"]


def test_a_picture_over_the_limit_is_left_out(lib, monkeypatch):
    c, _, _ = lib
    d = send(c, make([("Blank.png", PNG + b"0" * Z.MAX_BYTES)]), apply="1").get_json()
    assert d["saved"] == 0 and d["bad"][0]["why"] == "larger than 5 MB"


def test_damaged_zips_are_explained(lib):
    c, _, _ = lib
    r = send(c, b"not a zip")
    assert r.status_code == 400 and "zip" in r.get_json()["error"]
    data = bytearray(make([("Blank.png", PNG * 50)]))
    data[45:50] = b"\xff" * 5
    d = send(c, bytes(data), apply="1").get_json()
    assert d["saved"] == 0 and "can't be read" in d["bad"][0]["why"]


def test_a_changed_picture_type_leaves_one_file(lib):
    c, ids, jm = lib
    tid = ids["Blank"]
    for data, name in ((PNG, "a.png"), (JPG, "b.jpg")):
        assert c.post(f"/api/templates/{tid}/thumbnail", data={"file": (io.BytesIO(data), name)}, content_type="multipart/form-data").status_code == 200
    assert picture(c, tid) == JPG
    assert [f for f in os.listdir(jm.app.THUMBNAIL_DIR) if f.startswith(f"{tid}.")] == [f"{tid}.jpg"]
    assert c.post("/api/templates/99999/thumbnail", data={"file": (io.BytesIO(PNG), "a.png")}, content_type="multipart/form-data").status_code == 404


class OldUpload:
    """What an upload's temporary file looks like before Python 3.11: it can seek, but has no seekable()."""

    def __init__(self, data):
        self._file = io.BytesIO(data)
        self.read, self.seek, self.tell = self._file.read, self._file.seek, self._file.tell


def test_a_zip_is_read_on_python_3_10_too():
    upload = OldUpload(make([("Acme - tag.png", PNG)]))
    assert not hasattr(upload, "seekable")
    problem, matches, unmatched, bad = Z.read(upload, [{"id": 1, "name": "Acme - tag", "file_path": "Acme/Acme - tag.btw"}])
    assert not problem and not unmatched and not bad
    assert [(name, t["id"], data()) for name, t, data in matches] == [("Acme - tag.png", 1, PNG)]

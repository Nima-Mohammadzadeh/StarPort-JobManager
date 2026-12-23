"""Templates page: the customer list, older versions, and what New job and Batch add pick."""
import os
import shutil
import subprocess
import time

import pytest

import template_groups as G


@pytest.mark.parametrize("a, b", [
    ("Acme - 012345678905", "ACME - 12345678905 (old layout)"),
    ("Acme - 2x3 hang tag", "Acme - 2x3 hang tag copy"),
    ("Acme - 2x3 hang tag", "Acme - 2x3 hang tag (2)"),
    ("Acme - 2x3 hang tag", "Acme - 2x3 hang tag rev 4"),
    ("Acme - 2x3 hang tag v2", "Acme - 2x3 hang tag 2026-03-14"),
    ("Acme - 2x3 hang tag", "Acme - 2x3 hang tag 3-14-26 final"),
])
def test_versions_of_one_label(a, b):
    assert G.label(a) == G.label(b) is not None


@pytest.mark.parametrize("a, b", [
    ("Acme - hang tag (blue)", "Acme - hang tag (red)"),
    ("Acme - 012345678905 2x3", "Acme - 012345678905 4x2"),
    ("Acme - 012345678905", "Beta - 012345678905"),
    ("Acme - 012345678905", "Acme - 036000291452"),
    ("Acme - part 12-34-5678", "Acme - part 12-34-5679"),
    ("Acme - 2.5x3 tag", "Acme - 25x3 tag"),
])
def test_different_labels_are_never_versions(a, b):
    assert G.label(a) != G.label(b)


def test_a_name_that_says_nothing_has_no_versions():
    assert G.label("Acme - copy") is None and G.label("Old", "Acme") is None


def _put(root, rel, age_days=0, data=b"MOCK"):
    path = os.path.join(root, *rel.split("/"))
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "wb") as fh:
        fh.write(data)
    t = time.time() - age_days * 86400
    os.utime(path, (t, t))
    return path


@pytest.fixture
def lib(jm, tmp_path):
    root = str(tmp_path / "Master Templates")
    _put(root, "Acme Apparel/Acme Apparel - 012345678905.btw", 2)
    _put(root, "Acme Apparel/Archive/Acme Apparel - 012345678905 (old layout).btw", 200)
    _put(root, "Acme Apparel/Acme Apparel - 2x3 hang tag.btw", 30)
    _put(root, "Beta Foods/beta foods - 036000291452.btw", 5)
    _put(root, "Generic/Blank 4x2 RFID master.btw", 90)
    _put(root, "Loose file.btw", 1)
    c = jm.app.app.test_client()
    assert c.post("/api/settings", json={"btw_template_dir": root}).status_code == 200
    assert c.post("/api/templates/sync").get_json()["found"] == 6
    ids = {t["name"]: t["id"] for t in c.get("/api/templates?per=200").get_json()["templates"]}
    return c, root, ids


NEW, OLD = "Acme Apparel - 012345678905", "Acme Apparel - 012345678905 (old layout)"


def test_customer_list(lib):
    c, _, _ = lib
    d = c.get("/api/templates/customers").get_json()
    got = {x["name"]: x for x in d["customers"]}
    assert d["total"] == 6 and d["root_ok"]
    assert (got["Acme Apparel"]["count"], got["Acme Apparel"]["older"], got["Acme Apparel"]["folder"]) == (3, 1, "Acme Apparel")
    assert got["Generic"]["count"] == 1                  # no " - " in the name: its folder
    assert [x["name"] for x in d["customers"]][-1] == "Other"
    rows = c.get("/api/templates?per=50&customer=acme%20APPAREL").get_json()
    assert rows["matched"] == 3 and {t["customer"] for t in rows["templates"]} == {"Acme Apparel"}


def test_the_flag_follows_the_files_on_disk(lib):
    c, root, ids = lib
    rows = {t["name"]: t for t in c.get("/api/templates?per=50").get_json()["templates"]}
    assert rows[OLD]["newer"]["id"] == ids[NEW] and rows[NEW]["newer"] is None
    os.utime(os.path.join(root, "Acme Apparel", "Archive", OLD + ".btw"), None)         # someone saves the other one
    assert c.get(f"/api/templates/{ids[OLD]}").get_json()["newer"] is None
    assert c.get(f"/api/templates/{ids[NEW]}").get_json()["newer"]["id"] == ids[OLD]


def test_a_newer_file_that_is_gone_is_not_offered(lib):
    c, root, ids = lib
    os.remove(os.path.join(root, "Acme Apparel", NEW + ".btw"))
    assert c.get(f"/api/templates/{ids[OLD]}").get_json()["newer"] is None
    m = c.get("/api/templates/match?upc=012345678905&customer=Acme%20Apparel").get_json()
    assert all(x["newer"] is None for x in m["candidates"])


def test_match_ranks_the_newest_first(lib):
    c, _, ids = lib
    m = c.get("/api/templates/match?upc=012345678905&customer=Acme%20Apparel").get_json()
    assert (m["auto_id"], m["confidence"], m["ambiguous"]) == (ids[NEW], "upc", False)
    by = {x["id"]: x for x in m["candidates"]}
    assert by[ids[OLD]]["reasons"][0] == "Older version" and by[ids[OLD]]["newer"]["id"] == ids[NEW]
    assert "Newest file" in by[ids[NEW]]["reasons"]


def test_an_older_file_used_last_time_no_longer_wins(lib):
    c, _, ids = lib
    job = {"job_type": "standard", "customer": "Acme Apparel", "title": "Tee", "upc": "012345678905", "quantity": 100,
           "lpr": 100, "created_by": "Dana", "template_id": ids[OLD]}
    made = c.post("/api/jobs", json=job)
    assert made.status_code == 201, made.get_json()
    m = c.get("/api/templates/match?upc=012345678905&customer=Acme%20Apparel").get_json()
    assert m["auto_id"] == ids[NEW]
    old = next(x for x in m["candidates"] if x["id"] == ids[OLD])
    assert "Used before for this UPC" in old["reasons"]


def test_templates_page_logic():
    node = shutil.which("node")
    if not node:
        pytest.skip("node is not installed")
    here = os.path.dirname(os.path.abspath(__file__))
    r = subprocess.run([node, "--test", os.path.join(here, "templates_page_test.js")], capture_output=True, text=True, timeout=60)
    assert r.returncode == 0, r.stdout + r.stderr


def test_dates_are_saved_when_the_folder_is_reached_by_another_path(jm, tmp_path):
    """Z: is a mapped drive, so the real path of a template isn't the one it was saved with. A link does the same here."""
    real, link = str(tmp_path / "share"), str(tmp_path / "Z")
    _put(real, "Acme/Acme - 012345678905 old.btw", 30)
    _put(real, "Acme/Acme - 012345678905.btw", 1)
    try:
        os.symlink(real, link, target_is_directory=True)
    except OSError:
        pytest.skip("this PC can't make links")
    c = jm.app.app.test_client()
    c.post("/api/settings", json={"btw_template_dir": link})
    assert c.post("/api/templates/sync").json["added"] == 2
    with jm.app.DB.connect() as conn:
        assert all(r[0] for r in conn.execute("SELECT file_mtime FROM btw_templates"))
    m = c.get("/api/templates/match?upc=012345678905&customer=Acme").json
    assert m["candidates"][0]["file_name"] == "Acme - 012345678905.btw" and m["auto_id"] == m["candidates"][0]["id"]
    assert c.get("/api/templates/customers").json["customers"][0]["older"] == 1

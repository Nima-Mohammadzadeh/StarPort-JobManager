"""Templates page: the customer list, older versions, and what New job and Batch add pick."""
import os
import time

import pytest

import source

G = source.load("jobmanager.template_groups")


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


def test_tests_never_use_the_real_master_templates(jm):
    root = jm.app._tpl_root()
    assert root.startswith(os.path.normpath(jm.root)) and "Z:" not in root


@pytest.mark.parametrize("name, want", [
    ("Shopify_NoUPC_1.764x0.719", "Shopify"),             # the team's "Customer_UPC/NoUPC_LabelSize"
    ("Stephen Gould_012345678905_4x2", "Stephen Gould"),
    ("acme apparel_NoUPC_2x1", "Acme Apparel"),           # spelled as the known customer
    ("4x2_blank", "Other"),                                # a size is not a customer
    ("Shopify 2x1 hangtag", "Shopify"),                    # first word shared with another file
    ("Acme Apparel_012345678905", "Acme Apparel"),        # a known customer at the start
    ("AcmeApparel_0123", "Acme Apparel"),
    ("Bayer - Monsanto Caribe - 0123", "Bayer - Monsanto Caribe"),
    ("ALS 2x1", "ALS"),
    ("Also good", "Other"),                                # "ALS" only as a whole word
    ("Lone thing", "Other"),                               # a first word no other file has
    ("JOB-0104 - 0123", "Fabrikam"),                       # a job's copy: that job's customer
    ("JOB-0116 - Beta - 1", "Beta"),
    ("stephen gould 4x2", "Stephen Gould"),                # the jobs that used the file
    ("012345678905 v2", "Acme Apparel"),                   # the jobs for that UPC
    ("Beta - 1", "Beta"),
])
def test_who_reads_names_that_do_not_follow_the_pattern(name, want):
    who = G.Who(known=["Acme Apparel", "Bayer - Monsanto Caribe", "Bayer", "ALS"],
                used={"stephen gould 4x2.btw": "Stephen Gould"}, jobs={"JOB-0104": "Fabrikam"},
                upcs={"012345678905": "acme apparel"},
                names=["Shopify_NoUPC_1.764x0.719", "Shopify 2x1 tag", "Lone thing", "Kroger 1"])
    assert who(name) == want


def test_customer_list_from_job_history(lib, jm):
    c, root, _ = lib
    _put(root, "Shopify_NoUPC_1.764x0.719.btw", 3)
    _put(root, "shopify_012345678905_2x1.btw", 4)
    _put(root, "Northwind 4x2.btw", 6)
    jm.job(1)
    with jm.db.connect() as conn:
        conn.execute("UPDATE jobs SET customer='Northwind Retail', template_path=? WHERE id=1",
                     (r"Z:\Customers\JOB-0001 - Northwind 4x2.btw",))
        conn.commit()
    assert c.post("/api/templates/sync").get_json()["found"] == 9
    got = {x["name"]: x["count"] for x in c.get("/api/templates/customers").get_json()["customers"]}
    assert got["Shopify"] == 2 and got["Northwind Retail"] == 1 and got["Other"] == 1
    rows = c.get("/api/templates?per=50&customer=shopify").get_json()["templates"]
    assert {t["customer"] for t in rows} == {"Shopify"} and len(rows) == 2


def test_versions_in_the_team_naming():
    assert G.label("Shopify_NoUPC_1.764x0.719") == G.label("Shopify_NoUPC_1.764x0.719 (old)") == ("shopify", "noupc 1.764x0.719")
    assert G.label("Shopify_NoUPC_1.764x0.719") != G.label("Shopify_NoUPC_2x1")
    assert G.label("Shopify_NoUPC_2x1") != G.label("Kroger_NoUPC_2x1")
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


@pytest.mark.parametrize("name, want", [
    ("Target Test_NoUPC_2x1", "Target Test"),       # the part before "_" beats a shorter known name
    ("acmeapparel_NoUPC_2x1", "Acme Apparel"),
    ("Target 4x2_old", "Target"),                   # sizes before the "_": not a customer's name
    ("Blank_NoUPC_2x1", "Other"),
])
def test_the_team_naming_beats_a_shorter_known_name(name, want):
    assert G.Who(known=["Target", "Acme Apparel"])(name) == want


def test_match_picks_the_newest_of_a_label_in_the_team_naming(lib):
    c, root, _ = lib
    _put(root, "Kroger_012345678905_2x1.btw", 30)
    _put(root, "Kroger - 012345678905 2x1.btw", 2)
    c.post("/api/templates/sync")
    r = c.get("/api/templates/match?upc=012345678905&customer=Kroger").get_json()
    assert r["candidates"][0]["name"] == "Kroger - 012345678905 2x1"

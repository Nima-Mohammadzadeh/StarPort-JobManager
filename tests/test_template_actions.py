"""Templates page: Add, Rename, Move, Duplicate, Replace file and Remove. Nothing is ever deleted for good:
a replaced file is kept in "_Previous versions" and a removed one is moved to "_Removed"."""
import io
import os

import pytest

A, B = "Acme - 012345678905", "Acme - 2x3 hang tag"


@pytest.fixture
def lib(jm, tmp_path):
    root = tmp_path / "Master Templates"
    for rel, data in ((f"Acme/{A}", b"A-ONE"), (f"Acme/{B}", b"B-ONE"), ("Beta/Beta - 036000291452", b"BETA")):
        path = root / f"{rel}.btw"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)
    c = jm.app.app.test_client()
    assert c.post("/api/settings", json={"btw_template_dir": str(root)}).status_code == 200
    assert c.post("/api/templates/sync").get_json()["found"] == 3
    return c, root, _ids(c)


def _ids(c):
    return {t["name"]: t["id"] for t in c.get("/api/templates?per=200").get_json()["templates"]}


def _send(c, url, data=b"NEW", name="x.btw", **form):
    return c.post(url, data={"file": (io.BytesIO(data), name), **form}, content_type="multipart/form-data")


def _logged(c, text):
    return any(text in str(x) for x in c.get("/api/activity").get_json()["items"])


def _files(root):
    return sorted(str(p.relative_to(root)).replace(os.sep, "/") for p in root.rglob("*") if p.is_file())


# ── Add ──────────────────────────────────────────────────────────────────────
def test_upload_adds_the_file_and_lists_it(lib):
    c, root, _ = lib
    r = _send(c, "/api/templates/upload", b"FRESH", "Acme - new tag.BTW", folder="Acme/Spring")
    assert r.status_code == 200, r.get_json()
    assert (root / "Acme" / "Spring" / "Acme - new tag.btw").read_bytes() == b"FRESH"
    assert _ids(c)["Acme - new tag"] == r.get_json()["id"]
    assert _logged(c, '"Acme - new tag.btw" added to Acme/Spring')
    assert c.post("/api/templates/sync").get_json()["added"] == 0            # a rescan doesn't list it twice


def test_upload_to_the_top_level(lib):
    c, root, _ = lib
    assert _send(c, "/api/templates/upload", name="Loose.btw").status_code == 200
    assert (root / "Loose.btw").read_bytes() == b"NEW"


@pytest.mark.parametrize("data, name, folder", [
    (b"NEW", "picture.png", "Acme"),                    # not a template
    (b"", "Empty.btw", "Acme"),                         # empty file
    (b"NEW", f"{A}.btw", "Acme"),                       # the name is taken
    (b"NEW", "Out.btw", "../outside"),                  # outside Master Templates
    (b"NEW", "Hidden.btw", "_Removed"),                 # the app's own folders
    (b"NEW", "Hidden.btw", "Acme/_Previous versions"),
    (b"NEW", "Deep.btw", "a/b/c/d/e"),                  # too deep
])
def test_upload_refuses_and_changes_nothing(lib, data, name, folder):
    c, root, ids = lib
    before = _files(root)
    assert _send(c, "/api/templates/upload", data, name, folder=folder).status_code == 400
    assert _files(root) == before and _ids(c) == ids
    assert not (root.parent / "outside").exists()
    assert (root / "Acme" / f"{A}.btw").read_bytes() == b"A-ONE"


def test_upload_that_cannot_be_written_leaves_no_half_file(lib, jm, monkeypatch):
    c, root, ids = lib
    def boom(*a): raise OSError("disk full")
    monkeypatch.setattr(jm.app.os, "replace", boom)
    r = _send(c, "/api/templates/upload", name="Half.btw", folder="Acme")
    assert r.status_code == 400 and "disk full" in r.get_json()["error"]
    assert not [f for f in _files(root) if "Half" in f] and _ids(c) == ids


# ── Rename ───────────────────────────────────────────────────────────────────
def test_rename_keeps_the_template_and_its_older_versions(lib):
    c, root, ids = lib
    assert _send(c, f"/api/templates/{ids[A]}/replace", b"A-TWO").status_code == 200
    assert c.post(f"/api/templates/{ids[A]}/rename", json={"name": "Acme - renamed.btw"}).status_code == 200
    assert (root / "Acme" / "Acme - renamed.btw").read_bytes() == b"A-TWO"
    assert not (root / "Acme" / f"{A}.btw").exists()
    assert _ids(c)["Acme - renamed"] == ids[A] and A not in _ids(c)          # same template, new name
    versions = c.get(f"/api/templates/{ids[A]}").get_json()["versions"]
    assert len(versions) == 1 and versions[0]["file"].startswith("Acme - renamed (replaced ")
    assert (root / "_Previous versions" / versions[0]["file"]).read_bytes() == b"A-ONE"
    assert _logged(c, f'Template renamed: "{A}.btw" to "Acme - renamed.btw"')
    assert c.post("/api/templates/sync").get_json()["added"] == 0


def test_rename_is_saved_even_when_an_older_version_cannot_be_renamed(lib, jm, monkeypatch):
    """The file has its new name by then. Before, the app kept the old one and the template looked missing."""
    c, root, ids = lib
    assert _send(c, f"/api/templates/{ids[A]}/replace", b"A-TWO").status_code == 200
    rename = jm.app.os.rename

    def locked(src, dst):
        if "_Previous versions" in str(src):
            raise OSError("open in BarTender")
        return rename(src, dst)
    monkeypatch.setattr(jm.app.os, "rename", locked)
    r = c.post(f"/api/templates/{ids[A]}/rename", json={"name": "Acme - renamed"})
    assert r.status_code == 200 and "1 previous version couldn't be renamed" in r.get_json()["warning"]
    assert (root / "Acme" / "Acme - renamed.btw").read_bytes() == b"A-TWO"
    t = c.get(f"/api/templates/{ids[A]}").get_json()
    assert (t["name"], t["missing"]) == ("Acme - renamed", False)
    assert [f for f in _files(root) if f.startswith(f"_Previous versions/{A} (replaced ")]       # still there, under the old name
    assert c.post("/api/templates/sync").get_json()["added"] == 0


def test_rename_with_nothing_left_behind_has_no_warning(lib):
    c, root, ids = lib
    assert c.post(f"/api/templates/{ids[A]}/rename", json={"name": "Acme - renamed"}).get_json() == {"success": True, "warning": None}


def test_rename_to_the_same_name_does_nothing(lib):
    c, root, ids = lib
    assert c.post(f"/api/templates/{ids[A]}/rename", json={"name": A}).status_code == 200
    assert (root / "Acme" / f"{A}.btw").read_bytes() == b"A-ONE"
    assert not _logged(c, "Template renamed")


@pytest.mark.parametrize("name", ["", "   ", ".btw", B, "../escape", "sub/name", "a\\b", "what?", "ends with dot.", "x" * 151])
def test_rename_refuses_and_changes_nothing(lib, name):
    c, root, ids = lib
    before = _files(root)
    assert c.post(f"/api/templates/{ids[A]}/rename", json={"name": name}).status_code == 400
    assert _files(root) == before and _ids(c) == ids
    assert (root / "Acme" / f"{B}.btw").read_bytes() == b"B-ONE"             # the one already called that is untouched


def test_rename_says_when_the_file_is_gone(lib):
    c, root, ids = lib
    (root / "Acme" / f"{A}.btw").unlink()
    r = c.post(f"/api/templates/{ids[A]}/rename", json={"name": "Other"})
    assert r.status_code == 400 and "isn't on disk" in r.get_json()["error"]


# ── Move ─────────────────────────────────────────────────────────────────────
def test_move_to_a_new_folder_and_back_to_the_top(lib):
    c, root, ids = lib
    assert c.post(f"/api/templates/{ids[A]}/move", json={"folder": "Acme\\Archive/2026"}).status_code == 200
    assert (root / "Acme" / "Archive" / "2026" / f"{A}.btw").read_bytes() == b"A-ONE"
    assert not (root / "Acme" / f"{A}.btw").exists()
    assert c.get(f"/api/templates/{ids[A]}").get_json()["folder"] == "Acme/Archive/2026"
    assert _logged(c, f'Template "{A}.btw" moved to Acme/Archive/2026')
    assert c.post(f"/api/templates/{ids[A]}/move", json={"folder": ""}).status_code == 200
    assert (root / f"{A}.btw").read_bytes() == b"A-ONE"
    assert _logged(c, "moved to the top level")
    assert _ids(c) == ids and c.post("/api/templates/sync").get_json()["added"] == 0


def test_move_to_where_it_already_is_does_nothing(lib):
    c, root, ids = lib
    assert c.post(f"/api/templates/{ids[A]}/move", json={"folder": "Acme"}).status_code == 200
    assert (root / "Acme" / f"{A}.btw").exists() and not _logged(c, "moved to")


@pytest.mark.parametrize("folder", ["../outside", "Acme/../../outside", "_Removed", "_Previous versions", "Acme/bad?name", "a/b/c/d/e"])
def test_move_refuses_bad_folders(lib, folder):
    c, root, ids = lib
    before = _files(root)
    assert c.post(f"/api/templates/{ids[A]}/move", json={"folder": folder}).status_code == 400
    assert _files(root) == before and not (root.parent / "outside").exists()


def test_move_never_overwrites_a_template_with_the_same_name(lib):
    c, root, ids = lib
    (root / "Beta" / f"{A}.btw").write_bytes(b"BETA-COPY")
    assert c.post(f"/api/templates/{ids[A]}/move", json={"folder": "Beta"}).status_code == 400
    assert (root / "Beta" / f"{A}.btw").read_bytes() == b"BETA-COPY"
    assert (root / "Acme" / f"{A}.btw").read_bytes() == b"A-ONE"


# ── Duplicate ────────────────────────────────────────────────────────────────
def test_duplicate_makes_a_second_template_beside_the_first(lib):
    c, root, ids = lib
    r = c.post(f"/api/templates/{ids[A]}/duplicate", json={})
    assert r.status_code == 200, r.get_json()
    assert (root / "Acme" / f"{A} copy.btw").read_bytes() == b"A-ONE"
    assert (root / "Acme" / f"{A}.btw").read_bytes() == b"A-ONE"
    now = _ids(c)
    assert now[f"{A} copy"] == r.get_json()["id"] != ids[A] and now[A] == ids[A]
    assert _logged(c, f'duplicated as "{A} copy.btw"')
    assert c.post(f"/api/templates/{ids[A]}/duplicate", json={"name": "Acme - spring"}).status_code == 200
    assert (root / "Acme" / "Acme - spring.btw").read_bytes() == b"A-ONE"
    assert c.post("/api/templates/sync").get_json()["added"] == 0


@pytest.mark.parametrize("name", [B, "../escape", "bad:name"])
def test_duplicate_refuses_and_changes_nothing(lib, name):
    c, root, ids = lib
    before = _files(root)
    assert c.post(f"/api/templates/{ids[A]}/duplicate", json={"name": name}).status_code == 400
    assert _files(root) == before and _ids(c) == ids
    assert (root / "Acme" / f"{B}.btw").read_bytes() == b"B-ONE"


def test_duplicate_twice_needs_a_new_name(lib):
    c, _, ids = lib
    assert c.post(f"/api/templates/{ids[A]}/duplicate", json={}).status_code == 200
    assert c.post(f"/api/templates/{ids[A]}/duplicate", json={}).status_code == 400


# ── Replace file ─────────────────────────────────────────────────────────────
def test_replace_keeps_every_older_file(lib):
    c, root, ids = lib
    assert _send(c, f"/api/templates/{ids[A]}/replace", b"A-TWO").status_code == 200
    assert _send(c, f"/api/templates/{ids[A]}/replace", b"A-THREE").status_code == 200    # same second: neither old file is lost
    assert (root / "Acme" / f"{A}.btw").read_bytes() == b"A-THREE"
    kept = sorted((root / "_Previous versions").iterdir())
    assert sorted(p.read_bytes() for p in kept) == [b"A-ONE", b"A-TWO"]
    d = c.get(f"/api/templates/{ids[A]}").get_json()
    assert sorted(v["file"] for v in d["versions"]) == [p.name for p in kept] and d["size"] == len(b"A-THREE")
    for p in kept:                                                            # and each can be downloaded again
        assert c.get(f"/api/templates/{ids[A]}/versions/{p.name}").data == p.read_bytes()
    assert _ids(c) == ids and _logged(c, f'Template "{A}.btw" replaced with a new file')
    assert c.post("/api/templates/sync").get_json()["added"] == 0             # kept files are not templates


def test_older_versions_belong_to_one_template(lib):
    c, root, ids = lib
    assert _send(c, f"/api/templates/{ids[A]}/replace", b"A-TWO").status_code == 200
    name = next((root / "_Previous versions").iterdir()).name
    assert c.get(f"/api/templates/{ids[B]}").get_json()["versions"] == []
    assert c.get(f"/api/templates/{ids[B]}/versions/{name}").status_code == 404
    assert c.get(f"/api/templates/{ids[A]}/versions/..%2F..%2FAcme%2F{B}.btw").status_code == 404


@pytest.mark.parametrize("data, name", [(b"NEW", "label.pdf"), (b"", "empty.btw")])
def test_replace_refuses_and_keeps_the_template(lib, data, name):
    c, root, ids = lib
    assert _send(c, f"/api/templates/{ids[A]}/replace", data, name).status_code == 400
    assert (root / "Acme" / f"{A}.btw").read_bytes() == b"A-ONE"


def test_replace_changes_nothing_when_the_old_file_cannot_be_kept(lib, jm, monkeypatch):
    c, root, ids = lib
    def boom(*a, **k): raise OSError("share is read-only")
    monkeypatch.setattr(jm.app.shutil, "copy2", boom)
    r = _send(c, f"/api/templates/{ids[A]}/replace", b"A-TWO")
    assert r.status_code == 400 and "nothing was changed" in r.get_json()["error"]
    assert (root / "Acme" / f"{A}.btw").read_bytes() == b"A-ONE"


# ── Remove ───────────────────────────────────────────────────────────────────
def test_remove_moves_the_file_aside_and_it_stays_removed(lib):
    c, root, ids = lib
    assert c.post(f"/api/templates/{ids[A]}/remove").status_code == 200
    assert not (root / "Acme" / f"{A}.btw").exists()
    assert (root / "_Removed" / f"{A}.btw").read_bytes() == b"A-ONE"         # never deleted
    assert A not in _ids(c) and c.get(f"/api/templates/{ids[A]}").status_code == 404
    assert _logged(c, f'Template "{A}.btw" removed')
    assert c.post("/api/templates/sync").get_json()["added"] == 0 and A not in _ids(c)


def test_removing_two_with_the_same_name_keeps_both_files(lib):
    c, root, ids = lib
    assert c.post(f"/api/templates/{ids[A]}/remove").status_code == 200
    assert _send(c, "/api/templates/upload", b"A-AGAIN", f"{A}.btw", folder="Acme").status_code == 200
    assert c.post(f"/api/templates/{_ids(c)[A]}/remove").status_code == 200
    assert (root / "_Removed" / f"{A}.btw").read_bytes() == b"A-ONE"
    assert (root / "_Removed" / f"{A} (2).btw").read_bytes() == b"A-AGAIN"


def test_remove_works_when_the_file_is_already_gone(lib):
    c, root, ids = lib
    (root / "Acme" / f"{A}.btw").unlink()
    assert c.post(f"/api/templates/{ids[A]}/remove").status_code == 200
    assert A not in _ids(c)


# ── Any of them ──────────────────────────────────────────────────────────────
def test_unknown_or_removed_template_is_not_found(lib):
    c, root, ids = lib
    assert c.post(f"/api/templates/{ids[B]}/remove").status_code == 200
    before = _files(root)
    for tid in (99999, ids[B]):
        assert c.post(f"/api/templates/{tid}/rename", json={"name": "x"}).status_code == 404
        assert c.post(f"/api/templates/{tid}/move", json={"folder": "x"}).status_code == 404
        assert c.post(f"/api/templates/{tid}/duplicate", json={}).status_code == 404
        assert _send(c, f"/api/templates/{tid}/replace").status_code == 404
        assert c.post(f"/api/templates/{tid}/remove").status_code == 404
    assert _files(root) == before

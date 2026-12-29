"""Tests can't reach the share (Z: or a network path). See no_share.py.
The paths used here are on a server that doesn't exist, so nothing real is touched even if the block breaks."""
import os
import pathlib
import shutil
import sqlite3

import pytest

import no_share

FAKE = r"\\jm-no-such-server\share"


def test_the_apps_own_default_folders_are_in_the_test_folder(jm):
    assert jm.app.get_settings()["btw_template_dir"] == jm.app.DEFAULT_TEMPLATE_DIR
    assert jm.app.DEFAULT_TEMPLATE_DIR.startswith(jm.root)
    for name in os.listdir(jm.root):                       # also what a test that starts app.py by itself would use
        if name.endswith(".py"):
            assert 'r"Z:' not in pathlib.Path(jm.root, name).read_text(encoding="utf-8"), name


def test_clearing_the_template_folder_setting_does_not_bring_the_share_back(jm):
    c = jm.app.app.test_client()
    assert c.post("/api/settings", json={"btw_template_dir": ""}).status_code == 200
    assert jm.app.get_settings()["btw_template_dir"].startswith(jm.root)
    assert not c.post("/api/templates/folders", json={"parent": "abc", "name": "abc"}).get_json().get("success")


@pytest.mark.parametrize("path, share", [
    (r"Z:\Proofs", True), ("z:/Proofs", True), ("Z:", True), (rb"Z:\Proofs", True), (pathlib.PureWindowsPath("Z:/x"), True),
    (r"\\10.44.4.15\x", True), (r"\\?\UNC\server\x", True), (r"\\?\Z:\x", True),
    (r"C:\Temp\Z", False), (r"\\?\C:\Temp", False), (r"\\.\pipe\x", False), ("abc", False), ("", False), (3, False), (None, False)])
def test_what_counts_as_the_share(path, share):
    assert no_share.is_share(path) is share


@pytest.mark.parametrize("call", [
    lambda p, t: open(os.path.join(p, "a.txt"), "w"),
    lambda p, t: os.listdir(p),
    lambda p, t: os.scandir(p),
    lambda p, t: list(pathlib.Path(p).iterdir()),
    lambda p, t: os.mkdir(p + r"\abc"),
    lambda p, t: os.makedirs(p + r"\abc\abc"),
    lambda p, t: os.rename(t, p + r"\a"),
    lambda p, t: os.replace(p + r"\a", t),
    lambda p, t: os.remove(p + r"\a"),
    lambda p, t: os.rmdir(p + r"\a"),
    lambda p, t: shutil.copy2(t, p + r"\a"),
    lambda p, t: shutil.move(t, p + r"\a"),
    lambda p, t: sqlite3.connect(p + r"\a.db"),
], ids=["open", "listdir", "scandir", "iterdir", "mkdir", "makedirs", "rename", "replace", "remove", "rmdir", "copy", "move", "sqlite"])
def test_using_the_share_is_stopped_and_noted(call, tmp_path):
    f = tmp_path / "a.txt"
    f.write_text("x")
    with pytest.raises(OSError):
        call(FAKE, str(f))
    assert no_share.TRIED and f.read_text() == "x"
    no_share.TRIED.clear()                                 # this test tried on purpose


def test_pathlib_is_stopped_by_the_block_too():
    """On Python 3.10 pathlib asked the server itself, and failed whenever Windows answered "network name no longer available"."""
    with pytest.raises(FileNotFoundError, match="Tests can't use the share"):
        pathlib.Path(FAKE).stat()
    assert not pathlib.Path(FAKE).exists() and not pathlib.Path(FAKE).is_dir() and not pathlib.Path(FAKE, "x.txt").is_file()


def test_the_share_looks_unplugged(monkeypatch):
    asked, real = [], no_share._real_stat

    def stat(path, *a, **k):
        if no_share.is_share(path):
            asked.append(path)
        return real(path, *a, **k)                         # a background thread may be checking an ordinary file right now
    monkeypatch.setattr(no_share, "_real_stat", stat)
    assert not os.path.exists(FAKE) and not os.path.isdir(FAKE) and not os.path.isfile(FAKE) and not pathlib.Path(FAKE).exists()
    assert os.path.realpath(FAKE) == FAKE and list(os.walk(FAKE)) == [] and asked == []
    no_share.TRIED.clear()                                 # os.walk tried to list it

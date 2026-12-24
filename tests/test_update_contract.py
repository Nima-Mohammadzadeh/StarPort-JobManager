"""What the updater already installed on a host PC expects of a new release.

update.bat copies the installed update.py to %TEMP% and runs that copy for the whole update. So the OLD updater
installs the NEW release and then calls into it. That fixes a few things for good:

- the release must hold VERSION, app.py, config.py, run.bat and requirements.txt in its top folder;
- config must offer DB_PATH, SERIAL_REGISTRY_DIR, HOST and PORT;
- app must offer init_db(), make_backup(label), get_settings()["backup_dir"] and SS.set_journal_dir();
- nothing in the release may sit under a name the updater protects (config.ini, serial_registry, backups, ...).

Files may move and code may be split, as long as these tests pass.
"""
import json
import os
import shutil
import subprocess
import zipfile

import pytest

import conftest

SRC = conftest.SRC

# Copied from update.py as shipped. Every updater since the first (3.10.0) sends exactly these three lines.
ASK_FOR_PATHS = ("import json, config as c; print(json.dumps("
                 "{'db': c.DB_PATH, 'registry': c.SERIAL_REGISTRY_DIR, 'host': c.HOST, 'port': c.PORT}))")
BACK_UP = ("import sys, app; app.SS.set_journal_dir(app.get_settings()['backup_dir']); "
           "r = app.make_backup(sys.argv[1]); print(r.get('error') or r['file']); sys.exit(not r['success'])")
UPGRADE = "import app; app.init_db()"
MUST_HAVE = {"VERSION", "app.py", "config.py", "run.bat", "requirements.txt"}
NOT_FOR_THE_HOST = {"tests", "docs", "mock_demo", ".claude", ".github"}


@pytest.fixture
def U():
    return conftest.load_updater()


def release_files():
    """The files GitHub puts in a release zip: everything tracked, less what .gitattributes marks export-ignore."""
    def git(*args, **more):
        return subprocess.run(["git", "-C", SRC, *args], check=True, capture_output=True, text=True, encoding="utf-8", **more).stdout
    try:
        tracked = [n for n in git("ls-files", "-z").split("\0") if n and os.path.exists(os.path.join(SRC, n))]
    except (OSError, subprocess.CalledProcessError):
        if os.environ.get("CI"):
            raise
        pytest.skip("not a git checkout")
    paths = sorted({"/".join(n.split("/")[:k]) for n in tracked for k in range(1, n.count("/") + 2)})      # files and their folders
    answer = git("check-attr", "-z", "--stdin", "export-ignore", input="\0".join(paths)).split("\0")
    left_out = {answer[i] for i in range(0, len(answer) - 2, 3) if answer[i + 2] == "set"}
    return sorted(n for n in tracked if not any("/".join(n.split("/")[:k]) in left_out for k in range(1, n.count("/") + 2)))


def copy_release(root):
    for name in release_files():
        target = os.path.join(root, *name.split("/"))
        os.makedirs(os.path.dirname(target), exist_ok=True)
        shutil.copyfile(os.path.join(SRC, *name.split("/")), target)
    return root


# ── What the old updater asks the new app ─────────────────────────────────────
def test_the_app_still_gives_the_updater_its_paths(U, jm):
    paths = json.loads(U.run_in_app(jm.root, ASK_FOR_PATHS))
    assert os.path.samefile(paths["db"], jm.config.DB_PATH)
    assert os.path.samefile(paths["registry"], jm.config.SERIAL_REGISTRY_DIR)
    assert paths["host"] == "127.0.0.1" and paths["port"] == 5999


def test_the_app_still_backs_up_for_the_updater(U, jm):
    jm.SS.reserve(jm.upc(1), "J1", 100)
    U.run_in_app(jm.root, BACK_UP, "before-update")
    zips = [f for f in os.listdir(jm.backups) if f.endswith("_before-update.zip")]
    assert len(zips) == 1
    assert jm.app.verify_backup(os.path.join(jm.backups, zips[0]))["ok"]


def test_the_app_still_upgrades_its_database_for_the_updater(U, jm):
    U.run_in_app(jm.root, UPGRADE)
    assert jm.SS.next_start(jm.upc(1)) > 0                       # the database still opens afterwards


def test_this_updater_asks_in_the_same_words(U):
    """If update.py changes what it asks, the lines above must stay as they are: installed updaters still send them."""
    with open(os.path.join(SRC, "update.py"), encoding="utf-8") as fh:
        src = " ".join(fh.read().split())
    for line in (ASK_FOR_PATHS, BACK_UP, UPGRADE):
        assert " ".join(line.split()).replace('" "', "") in src.replace('" "', ""), line
    assert U.MUST_HAVE == MUST_HAVE


# ── What is in a release ──────────────────────────────────────────────────────
def test_a_release_has_every_file_the_updater_insists_on():
    assert MUST_HAVE <= set(release_files())
    assert {"update.py", "update.bat", "revert.bat", "restore_backup.py", "RESTORE.md"} <= set(release_files())


def test_a_release_has_nothing_the_updater_would_refuse(U):
    """A file under a protected name stops every update with 'would replace your own data'."""
    for name in release_files():
        assert not U.is_protected(name, set()), name
        assert "\\" not in name and ":" not in name and ".." not in name.split("/"), name


def test_a_release_leaves_out_what_the_host_never_runs():
    tops = {name.split("/")[0] for name in release_files()}
    assert not tops & NOT_FOR_THE_HOST, tops & NOT_FOR_THE_HOST
    assert not [n for n in release_files() if n.lower().endswith((".png", ".jpg"))]


def test_the_updater_unpacks_the_release(U, tmp_path):
    files = release_files()
    with zipfile.ZipFile(tmp_path / "release.zip", "w", zipfile.ZIP_DEFLATED) as z:
        for name in files:
            z.write(os.path.join(SRC, *name.split("/")), "owner-repo-abc123/" + name)
    with open(os.path.join(SRC, "VERSION"), encoding="utf-8") as fh:
        version = fh.read().strip()
    assert U.unpack(str(tmp_path / "release.zip"), str(tmp_path / "out"), version, set()) == files


def test_an_app_made_only_of_release_files_works(tmp_path):
    """Nothing the app needs may be left out of the zip: start it, open every page, make a job, back up."""
    h = conftest.set_up(copy_release(str(tmp_path / "app")))
    try:
        web = h.app.app.test_client()
        for page in ("/", "/floor", "/rewind", "/help/m", "/api/meta", "/api/jobs", "/api/templates", "/api/proofs", "/api/help"):
            assert web.get(page).status_code == 200, page
        job = h.job(1)["job"]
        assert web.get(f"/api/jobs/{job['id']}").status_code == 200
        assert h.app.make_backup("check")["success"]
    finally:
        conftest.forget_app()

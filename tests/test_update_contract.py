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
import sys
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
PROTECTED = {"config.ini", "serial_registry", "backups", "template_thumbnails", "label_fonts", ".update.json"}      # and local.db*
NOT_FOR_THE_HOST = {"tests", "mock_demo", ".claude", ".github"}             # folders
GUIDES = {"docs/data-sheets.md", "docs/floor-page.md"}                      # the README sends people to these; the rest of docs/ stays out
DEV_ONLY = {"CLAUDE.md", "pytest.ini", "requirements-dev.txt", ".gitignore", ".gitattributes"}      # files


@pytest.fixture
def U():
    return conftest.load_updater()


def release_files(left_out_too=False):
    """The files GitHub puts in a release zip: everything tracked, less what .gitattributes marks export-ignore."""
    def git(*args, **more):
        return subprocess.run(["git", "-C", SRC, *args], check=True, capture_output=True, text=True, encoding="utf-8", **more).stdout
    try:
        tracked = [n for n in git("ls-files", "-z", "--cached", "--others", "--exclude-standard").split("\0") if n and os.path.exists(os.path.join(SRC, n))]
    except (OSError, subprocess.CalledProcessError):
        if os.environ.get("CI"):
            raise
        pytest.skip("not a git checkout")
    paths = sorted({"/".join(n.split("/")[:k]) for n in tracked for k in range(1, n.count("/") + 2)})      # files and their folders
    answer = git("check-attr", "-z", "--stdin", "export-ignore", input="\0".join(paths)).split("\0")
    left_out = {answer[i] for i in range(0, len(answer) - 2, 3) if answer[i + 2] == "set"}
    kept = sorted(n for n in tracked if not any("/".join(n.split("/")[:k]) in left_out for k in range(1, n.count("/") + 2)))
    return sorted(set(tracked) - set(kept)) if left_out_too else kept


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
    assert {"update.py", "update.bat", "revert.bat", "restore_backup.bat", "tools/restore_backup.py", "RESTORE.md"} <= set(release_files())


def test_a_release_has_nothing_the_updater_would_refuse(U):
    """A file under a protected name stops every update with 'would replace your own data'."""
    for name in release_files():
        top = name.split("/")[0].lower()
        assert top not in PROTECTED and not top.startswith("local.db"), name      # what installed updaters check
        assert not U.is_protected(name, set()), name                              # and this one
        assert "\\" not in name and ":" not in name and ".." not in name.split("/"), name
    assert PROTECTED <= U.PROTECTED


def test_a_release_leaves_out_what_the_host_never_runs():
    tops = {name.split("/")[0] for name in release_files()}
    assert not tops & NOT_FOR_THE_HOST, tops & NOT_FOR_THE_HOST
    assert {n for n in release_files() if n.startswith("docs/")} == GUIDES


def test_only_the_named_files_and_folders_are_left_out():
    """A new export-ignore line must not take away something the app reads, such as help/ or static/."""
    surprise = [n for n in release_files(left_out_too=True) if n.split("/")[0] not in NOT_FOR_THE_HOST | {"docs"} and n not in DEV_ONLY]
    assert not surprise, surprise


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


# ── A release that moves files ────────────────────────────────────────────────
# An update only deletes a file that an earlier update wrote down in .update.json. On a host's first update there is
# no such list, so the old copy of a moved module stays in the top folder next to the new one.
def moved_modules(root):
    """(folder, name) of every module that lives in a folder of app code, e.g. ("jobmanager/proofs", "proof_pdf")."""
    found = []
    for top in os.listdir(root):
        if os.path.isfile(os.path.join(root, top, "__init__.py")):
            for folder, _dirs, files in os.walk(os.path.join(root, top)):
                pkg = os.path.relpath(folder, root).replace(os.sep, "/")
                found += [(pkg, f[:-3]) for f in files if f.endswith(".py") and f != "__init__.py"]
    return sorted(found)


BROKEN = 'raise RuntimeError("the old copy of a moved module was loaded")\n'
USE_THE_APP = ("import app; app.init_db(); c = app.app.test_client(); "
               "bad = [p for p in ('/', '/floor', '/rewind', '/api/meta', '/api/jobs', '/api/attention') if c.get(p).status_code != 200]; "
               "print(bad); raise SystemExit(bool(bad))")


def old_layout(root):
    """Turn a new install into what a host has before the update: the moved modules in the top folder, no folders of code."""
    names = []
    for pkg, name in moved_modules(root):
        with open(os.path.join(root, name + ".py"), "w", encoding="utf-8") as fh:
            fh.write(BROKEN)
        names.append(name + ".py")
    for pkg in {pkg.split("/")[0] for pkg, _ in moved_modules(root)}:
        shutil.rmtree(os.path.join(root, pkg))
    return names


TOOLS = ("restore_backup", "import_old", "seed_serials")                    # run by hand, from their .bat files


def test_no_file_is_loaded_under_two_names(U, jm):
    """Two copies of serial_registry in one process would each have their own lock, and could give out the same serials."""
    out = U.run_in_app(jm.root, "import os, sys, importlib, app\n"
                       "for folder, _d, files in os.walk('.'):\n"
                       "    pkg = os.path.relpath(folder, '.').replace(os.sep, '.')\n"
                       "    if pkg.split('.')[0] in ('jobmanager', 'tools'):\n"
                       "        [importlib.import_module(f'{pkg}.{f[:-3]}') for f in files if f.endswith('.py') and f != '__init__.py']\n"
                       "seen = {}\n"
                       "for name, m in list(sys.modules.items()):\n"
                       "    f = getattr(m, '__file__', None)\n"
                       "    if f and os.path.realpath(f).startswith(os.path.realpath('.')): seen.setdefault(os.path.realpath(f), []).append(name)\n"
                       "print(len(seen) > 30, [n for n in seen.values() if len(n) > 1])")
    assert out == "True []"


def test_no_module_is_in_two_places():
    assert moved_modules(SRC), "the folder of smaller modules is gone; update these tests"
    twice = [name for _pkg, name in moved_modules(SRC) if os.path.isfile(os.path.join(SRC, name + ".py"))]
    assert not twice, twice


def test_a_first_update_that_leaves_old_copies_behind_still_works(U, jm):
    """No .update.json yet: the old files stay. The app must never load them."""
    left = []
    for _pkg, name in moved_modules(jm.root):
        with open(os.path.join(jm.root, name + ".py"), "w", encoding="utf-8") as fh:
            fh.write(BROKEN)
        left.append(name)
    assert left
    U.run_in_app(jm.root, UPGRADE)
    U.run_in_app(jm.root, BACK_UP, "after-update")
    assert U.run_in_app(jm.root, USE_THE_APP) == "[]"
    for script in TOOLS:
        assert "usage" in subprocess.run([sys.executable, os.path.join("tools", script + ".py"), "--help"], cwd=jm.root,
                                         capture_output=True, text=True, check=True).stdout.lower()


@pytest.mark.parametrize("has_list", [True, False], ids=["later update", "first update"])
def test_the_updater_moves_an_old_install_to_the_new_layout_and_back(U, jm, tmp_path, has_list):
    release = copy_release(str(tmp_path / "release"))
    files = release_files()
    root = jm.root
    for name in os.listdir(root):                                # keep only what a release puts on a host, plus its data
        if name not in {n.split("/")[0] for n in files} | {"config.ini", "local.db", "serial_registry", "customers", "share_backups"} \
                and not name.startswith("local.db"):
            path = os.path.join(root, name)
            shutil.rmtree(path) if os.path.isdir(path) else os.remove(path)
    for n in GUIDES:                                             # the jm copy leaves docs/ out
        os.makedirs(os.path.join(root, "docs"), exist_ok=True)
        shutil.copyfile(os.path.join(release, *n.split("/")), os.path.join(root, *n.split("/")))
    no_share_copy = {n: open(os.path.join(root, *n.split("/")), "rb").read() for n in files}      # this install's Z: folders are swapped
    for n, data in no_share_copy.items():
        with open(os.path.join(release, *n.split("/")), "wb") as fh:
            fh.write(data)
    old_files = old_layout(root)
    code = {pkg.split("/")[0] for pkg, _ in moved_modules(release)}
    before = sorted({n for n in files if n.split("/")[0] not in code} | set(old_files))
    if has_list:
        U.write_state(root, {"from": "0.0.1", "to": "0.0.2", "saved": "backups/none", "replaced": [], "added": [], "removed": [],
                             "files": before, "done": True})
    was = {n: open(os.path.join(root, *n.split("/")), "rb").read() for n in before}
    saved = U.new_saved_folder(root, "0.0.2")
    U.copy_db(jm.config.DB_PATH, os.path.join(saved, "database.db"))

    U.apply_files(root, release, files, saved, "0.0.2", "9.9.9", set())
    for name in old_files:
        assert os.path.exists(os.path.join(root, name)) is not has_list, name      # deleted only when the list knew them
    for pkg, name in moved_modules(release):
        assert os.path.isfile(os.path.join(root, pkg, name + ".py"))
    U.run_in_app(root, UPGRADE)
    assert U.run_in_app(root, USE_THE_APP) == "[]"

    U.put_back(root, U.read_state(root))                         # revert.bat
    assert {n: open(os.path.join(root, *n.split("/")), "rb").read() for n in before} == was
    assert not [n for pkg, name in moved_modules(release) for n in [os.path.join(root, pkg, name + ".py")] if os.path.exists(n)]


def test_nothing_imports_a_moved_module_by_its_old_name(jm):
    """`import holds` would load a stale copy left in the top folder. It must be `from jobmanager import holds`."""
    import ast
    moved = {name for _pkg, name in moved_modules(jm.root)}
    wrong = []
    for folder, dirs, names in os.walk(jm.root):
        dirs[:] = [d for d in dirs if d not in ("__pycache__", "customers", "share_backups", "serial_registry")]
        for f in names:
            if not f.endswith(".py"):
                continue
            path = os.path.join(folder, f)
            with open(path, encoding="utf-8") as fh:
                tree = ast.parse(fh.read())
            for node in ast.walk(tree):
                tops = ([a.name.split(".")[0] for a in node.names] if isinstance(node, ast.Import)
                        else [node.module.split(".")[0]] if isinstance(node, ast.ImportFrom) and node.module and not node.level else [])
                wrong += [f"{os.path.relpath(path, jm.root)}:{node.lineno} {t}" for t in tops if t in moved]
    assert not wrong, wrong

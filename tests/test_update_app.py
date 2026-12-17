"""The update tool: program files change, data never does."""
import hashlib
import os
import shutil
import socket
import sqlite3
import subprocess
import sys
import zipfile

import pytest

SRC = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def _tree_hash(*paths):
    h = {}
    for p in paths:
        if os.path.isfile(p):
            h[p] = hashlib.sha256(open(p, "rb").read()).hexdigest()
        else:
            for r, _, fs in os.walk(p):
                for n in fs:
                    f = os.path.join(r, n)
                    h[f] = hashlib.sha256(open(f, "rb").read()).hexdigest()
    return h


def _run(jm, src, *flags):
    return subprocess.run([sys.executable, os.path.join(jm.root, "update_app.py"), src, *flags],
                          capture_output=True, text=True, cwd=jm.root)


@pytest.fixture
def newver(tmp_path):
    """A 'download': the app with a changed page, a new file, and hostile data files that must be ignored."""
    d = tmp_path / "dl" / "StarPort-JobManager-main"
    shutil.copytree(SRC, d, ignore=shutil.ignore_patterns(
        "tests", ".git", "__pycache__", "local.db*", "serial_registry", "backups", "config.ini"))
    (d / "templates" / "index.html").write_text("<!-- NEW VERSION -->")
    (d / "brand_new.py").write_text("X = 1\n")
    (d / "local.db").write_bytes(b"EVIL")
    (d / "config.ini").write_text("[paths]\ndatabase = Z:\\evil.db\n")
    (d / "serial_registry").mkdir()
    (d / "serial_registry" / "000000000000.txt").write_text("evil\n")
    z = tmp_path / "new.zip"
    with zipfile.ZipFile(z, "w") as zf:
        for r, _, fs in os.walk(tmp_path / "dl"):
            for n in fs:
                p = os.path.join(r, n)
                zf.write(p, os.path.relpath(p, tmp_path / "dl"))
    return str(d), str(z)


def test_preview_changes_nothing(jm, newver):
    jm.job(1)
    before = _tree_hash(jm.root)
    r = _run(jm, newver[1])
    assert r.returncode == 0, r.stdout + r.stderr
    assert "preview" in r.stdout and "templates" in r.stdout
    assert _tree_hash(jm.root) == before


@pytest.mark.parametrize("which", [0, 1])           # a folder, then a GitHub-style zip
def test_update_replaces_program_never_data(jm, newver, which):
    jm.job(1)
    jm.job(2)
    data = _tree_hash(jm.config.DB_PATH, jm.config.SERIAL_REGISTRY_DIR, os.path.join(jm.root, "config.ini"))
    r = _run(jm, newver[which], "--apply")
    assert r.returncode == 0, r.stdout + r.stderr
    assert open(os.path.join(jm.root, "templates", "index.html")).read() == "<!-- NEW VERSION -->"
    assert os.path.isfile(os.path.join(jm.root, "brand_new.py"))
    assert _tree_hash(jm.config.DB_PATH, jm.config.SERIAL_REGISTRY_DIR, os.path.join(jm.root, "config.ini")) == data
    assert not os.path.exists(os.path.join(jm.root, "serial_registry", "000000000000.txt"))
    safes = [d for d in os.listdir(jm.root) if d.startswith("update_safety_")]
    assert len(safes) == 1
    assert os.path.isfile(os.path.join(jm.root, safes[0], "data", "local.db"))


def test_refuses_while_app_is_running(jm, newver):
    s = socket.socket()
    s.bind(("127.0.0.1", 5999)); s.listen(1)
    try:
        before = _tree_hash(jm.root)
        r = _run(jm, newver[0], "--apply")
        assert r.returncode != 0 and "running" in (r.stdout + r.stderr)
        assert _tree_hash(jm.root) == before
    finally:
        s.close()


def test_refuses_database_newer_than_download(jm, newver):
    c = sqlite3.connect(jm.config.DB_PATH)
    c.execute("PRAGMA user_version=99"); c.close()
    before = _tree_hash(jm.root)
    r = _run(jm, newver[0], "--apply")
    assert r.returncode != 0 and "NEWER" in (r.stdout + r.stderr)
    assert _tree_hash(jm.root) == before


def test_broken_download_is_not_installed(jm, newver):
    open(os.path.join(newver[0], "migrations.py"), "a").write("\nthis is not python (\n")
    before = _tree_hash(jm.root)
    r = _run(jm, newver[0], "--apply")
    assert r.returncode != 0 and "Nothing was changed" in (r.stdout + r.stderr)
    assert _tree_hash(jm.root) == before


def test_not_a_job_manager_download(jm, tmp_path):
    (tmp_path / "junk").mkdir(); (tmp_path / "junk" / "a.txt").write_text("x")
    r = _run(jm, str(tmp_path / "junk"), "--apply")
    assert r.returncode != 0 and "Nothing was changed" in (r.stdout + r.stderr)


def test_undo_restores_old_program(jm, newver):
    old = open(os.path.join(jm.root, "templates", "index.html")).read()
    assert _run(jm, newver[0], "--apply").returncode == 0
    safe = next(d for d in os.listdir(jm.root) if d.startswith("update_safety_"))
    r = subprocess.run([sys.executable, os.path.join(jm.root, "update_app.py"), "--undo", os.path.join(jm.root, safe)],
                       capture_output=True, text=True, cwd=jm.root)
    assert r.returncode == 0, r.stdout + r.stderr
    assert open(os.path.join(jm.root, "templates", "index.html")).read() == old


def test_protected_paths():
    sys.path.insert(0, SRC)
    import update_app as U
    for p in ("local.db", "local.db-wal", "local.db.before-v2-1", "config.ini", "serial_registry/x.txt",
              "backups/b.zip", "update_safety_1/code/app.py", "restore_safety_1/local.db", "x/serial_registry/y.txt"):
        assert U.is_protected(p), p
    for p in ("app.py", "templates/index.html", "config.ini.example", "run.bat"):
        assert not U.is_protected(p), p

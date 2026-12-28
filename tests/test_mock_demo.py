"""The demo sandbox gets all its data from mock_demo/seed_demo.py and mock_demo/seed_templates.py. This runs both the way
mock_demo/run_mock.py does, against a throwaway install, so a seed call the app now refuses is noticed here and not when
someone next resets the sandbox.

The seeds run as their own processes, where the guards in conftest.py and no_share.py are not in force. So before they
start, the test checks that everything they are pointed at is inside its own folder, and that nothing prints. This is the
slowest test with test_go2.py (about 20 s): the seed makes 65 jobs, two of them with over 200 rolls."""
import configparser
import glob
import os
import re
import sqlite3
import subprocess
import sys

import no_share

MOCK = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "mock_demo")


def sandbox_config(site):
    """The config.ini that run_mock.py writes, for this folder. Read out of run_mock.py itself so the two can't drift apart
    (run_mock.py can't be imported: it starts the sandbox)."""
    with open(os.path.join(MOCK, "run_mock.py"), encoding="utf-8") as fh:
        written = re.search(r'fh\.write\(f"""(.*?)"""\)', fh.read(), re.S)
    assert written, "run_mock.py no longer writes config.ini the way this test reads it"
    return eval('f"""' + written.group(1) + '"""', {"os": os, "SITE": site, "PORT": 5051})


def stays_inside(root, config_text):
    """Fails unless every folder the seeds can reach is in this test's own install, and printing and the update check are off."""
    cfg = configparser.ConfigParser()
    cfg.read_string(config_text)
    home = os.path.realpath(root)
    assert not no_share.is_share(home), home
    for section, key in (("paths", "database"), ("paths", "serial_registry"), ("paths", "z_drive_base"), ("proofs", "registry")):
        path = cfg.get(section, key).strip()
        assert path and not no_share.is_share(path), f"{key} = {path}"
        assert os.path.commonpath([home, os.path.realpath(path)]) == home, f"{key} = {path} is outside {home}"
    assert cfg.get("proofs", "auto_print") == "0" and cfg.get("printing", "roll_sheet") == "off" and cfg.get("updates", "check") == "no"
    assert not cfg.has_option("proofs", "folder"), "the proofs folder must follow the registry"
    for path in glob.glob(os.path.join(root, "*.py")):          # the app's built-in Z: folders: the jm fixture swapped them (no_share.local_defaults)
        with open(path, encoding="utf-8") as fh:
            assert 'r"Z:\\' not in fh.read(), f"{os.path.basename(path)} still has a built-in Z: folder"
    assert not os.path.exists(cfg.get("paths", "database")), "the seeds must start from no database, so no old setting points elsewhere"


def run_seed(name, site):
    """As run_mock.py runs it: python mock_demo/<name> <site>, from the site folder."""
    env = dict(os.environ, JM_NO_BROWSER="1", PYTHONIOENCODING="utf-8")
    r = subprocess.run([sys.executable, os.path.join(MOCK, name), site], cwd=site, env=env,
                       capture_output=True, text=True, encoding="utf-8", timeout=600)
    return r.returncode, r.stdout + r.stderr


def count(db, sql):
    conn = sqlite3.connect(db)
    try:
        return conn.execute(sql).fetchone()[0]
    finally:
        conn.close()


def test_the_sandbox_seeds_run_clean_against_a_fresh_install(jm):
    site, db = jm.root, os.path.join(jm.root, "demo.db")
    text = sandbox_config(site)
    stays_inside(site, text)
    with open(os.path.join(site, "config.ini"), "w", encoding="utf-8") as fh:
        fh.write(text)
    for d in ("customers", "serial_registry", "backups"):
        os.makedirs(os.path.join(site, d), exist_ok=True)

    for name in ("seed_demo.py", "seed_templates.py"):          # the order run_mock.py uses: templates are given to jobs
        code, out = run_seed(name, site)
        assert code == 0, f"{name} ended with {code}\n{out[-3000:]}"
        assert "FAILED" not in out, f"{name}: the app refused a seed call\n" + "\n".join(l for l in out.splitlines() if "FAILED" in l)
        assert f"Config      : {os.path.join(site, 'config.ini')}" in out and f"Database    : {db}" in out, out[:1500]

    assert count(db, "SELECT COUNT(*) FROM jobs") >= 60
    assert count(db, "SELECT COUNT(DISTINCT job_ticket) FROM jobs") == count(db, "SELECT COUNT(*) FROM jobs")
    assert count(db, "SELECT COUNT(DISTINCT status) FROM jobs WHERE status IN ('Pending', 'In Progress', 'On Hold', 'Complete')") == 4
    assert count(db, "SELECT COUNT(*) FROM job_rolls WHERE status = 'complete'") >= 100
    assert count(db, "SELECT COUNT(*) FROM job_notes") >= 5
    assert count(db, "SELECT COUNT(*) FROM proofs") >= 12
    assert count(db, "SELECT COUNT(*) FROM custom_sheets") >= 1
    assert count(db, "SELECT COUNT(*) FROM signin_users") == 1              # demo / demo-inventory
    assert count(db, "SELECT COUNT(*) FROM jobs WHERE data_sheet IS NOT NULL AND data_sheet != ''") >= 3
    assert count(db, "SELECT COUNT(*) FROM btw_templates") >= 40
    assert count(db, "SELECT COUNT(*) FROM jobs WHERE template_path IS NOT NULL AND template_path != ''") >= 5
    assert os.path.isdir(os.path.join(site, "Master Templates")) and os.path.isfile(os.path.join(site, "proofs", "_Proof_Registry", "Proof_Registry.xlsx"))
    assert count(os.path.join(site, "local.db"), "SELECT COUNT(*) FROM jobs") == 0          # the fixture's own database was left alone


def test_the_seeds_are_only_pointed_at_the_folder_they_are_given():
    """Each seed takes the site folder as its one argument and loads the app from there, never from the repo."""
    for name in ("seed_demo.py", "seed_templates.py"):
        with open(os.path.join(MOCK, name), encoding="utf-8") as fh:
            text = fh.read()
        assert "site = sys.argv[1]\nsys.path.insert(0, site)\nimport app as A" in text, name
        assert not re.search(r"""["']Z:|\\\\\\\\\w|local\.db""", text.replace('r"Z:\\\\"', "")), name      # seed_templates refuses Z: by that name

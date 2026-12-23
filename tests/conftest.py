"""
Test fixtures. Every test gets a throwaway copy of the app in a temp folder, with its
own database, serial registry, job folders and backup folder, so nothing real is touched.
"""
import os
import sys
import shutil
import importlib
import subprocess

import pytest

SRC = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
APP_MODULES = ("config", "db", "migrations", "job_build", "serial_registry", "serial_store", "sheet_serials", "safe", "generators", "custom_sheets", "checklist_generator", "data_rolls",
               "lists", "stock_parts", "ribbon_stock", "suggestions", "proofs", "rollprint", "holds", "job_proof", "ready", "job_progress", "epc_sample", "attention", "forecast", "host_stop", "proof_library", "proof_renewals", "proof_followups", "proof_jobs", "proof_todo", "proof_pdf", "proof_files", "template_pictures", "help_pages", "help_store", "update", "update_check", "app", "backup", "restore_backup", "import_old")


# No test may reach a real printer. The test config turns printing off; this is the backstop, in place for the whole run
# so a background print worker can't outlive it. Tests of the print code put their own fakes on top.
BLOCKED_PRINTS = []


def _is_print(cmd):
    if isinstance(cmd, (str, bytes, os.PathLike)):
        text = os.fsdecode(cmd).lower()
        return "sumatra" in text or "acro" in text or "-print-to" in text or text.split()[:1] == ["lp"]
    args = [os.fsdecode(c).lower() for c in cmd]
    exe = os.path.basename(args[0]) if args else ""
    return exe in ("lp", "lpr") or "sumatra" in exe or "acro" in exe or any(a.startswith("-print-to") for a in args)


class _NoPrintPopen(subprocess.Popen):
    def __init__(self, args, *a, **k):
        if _is_print(args):
            BLOCKED_PRINTS.append(args)
            raise RuntimeError("Tests must not print")
        super().__init__(args, *a, **k)


def _no_startfile(path, *a, **k):
    BLOCKED_PRINTS.append((path, *a))
    raise RuntimeError("Tests must not print or open files")


subprocess.Popen = _NoPrintPopen
os.startfile = _no_startfile


@pytest.fixture(autouse=True)
def no_printing():
    """Fail the test that tried to print."""
    BLOCKED_PRINTS.clear()
    yield
    tried, BLOCKED_PRINTS[:] = list(BLOCKED_PRINTS), []
    assert not tried, f"Tried to print: {tried}"


def _upc(n):
    """A valid 12-digit UPC from a number (correct check digit)."""
    from generators import upc_check_digit
    first11 = f"0{(810000000 + n):010d}"[-11:]
    return first11 + str(upc_check_digit(first11))


class JM:
    """Handle to one isolated app install."""

    def __init__(self, root):
        self.root = root
        self.backups = os.path.join(root, "share_backups")
        self.customers = os.path.join(root, "customers")

    def load(self):
        """(Re)import the app modules from this install."""
        for m in APP_MODULES:
            sys.modules.pop(m, None)
        sys.path.insert(0, self.root)
        try:
            self.config = importlib.import_module("config")
            self.db = importlib.import_module("db")
            self.migrations = importlib.import_module("migrations")
            self.app = importlib.import_module("app")
            self.SS = importlib.import_module("serial_store")
            self.R = importlib.import_module("serial_registry")
            self.SHEETS = importlib.import_module("sheet_serials")
        finally:
            sys.path.remove(self.root)
        self.config.validate_and_prepare()
        self.app.init_db(create=True)          # a new install, made on purpose
        self.SS.set_journal_dir(self.backups)
        return self

    def restore(self):
        """The restore tool module from this install (shares the loaded app modules)."""
        sys.path.insert(0, self.root)
        try:
            return importlib.import_module("restore_backup")
        finally:
            sys.path.remove(self.root)

    def set_backup_dir(self):
        conn = self.app.get_db()
        conn.execute("INSERT OR REPLACE INTO app_settings (key, value) VALUES ('backup_dir', ?)", (self.backups,))
        # Never the real Master Templates: its default is a Z: path, and a test run on a PC with Z: mapped once made
        # folders there ("-1", "abc", "True" ...). A missing folder here is still "not reachable", like an unmapped Z:.
        conn.execute("INSERT OR REPLACE INTO app_settings (key, value) VALUES ('btw_template_dir', ?)",
                     (os.path.join(self.root, "no_master_templates"),))
        conn.commit(); conn.close()
        os.makedirs(self.backups, exist_ok=True)

    def upc(self, n):
        return _upc(n)

    def job(self, n, qty=100, upc=None, ticket=None):
        res, code = self.app.create_job({
            "customer": "Acme", "title": f"Item {n}", "job_ticket": ticket or f"T{n}",
            "upc": upc or _upc(n), "quantity": qty, "lpr": 50, "overage_pct": 2})
        assert code == 201, res
        return res

    def ranges(self, count=300, per_upc=3, qty=1000):
        """Many UPCs with several ranges each, straight through the serial store (fast)."""
        for n in range(count):
            for k in range(per_upc):
                self.SS.reserve(_upc(1000 + n), f"FIX-{n}-{k}", qty)


@pytest.fixture
def jm(tmp_path):
    root = str(tmp_path / "app")
    shutil.copytree(SRC, root, ignore=shutil.ignore_patterns(
        "tests", ".git", "__pycache__", ".pytest_cache", "local.db*", "serial_registry",
        "backups", "template_thumbnails", "config.ini"))
    h = JM(root)
    os.makedirs(h.customers)
    with open(os.path.join(root, "config.ini"), "w") as fh:
        fh.write(f"[paths]\ndatabase =\nserial_registry =\nz_drive_base = {h.customers}\n"
                 f"[proofs]\nregistry = {os.path.join(root, 'no_proofs', 'Proof_Registry.xlsx')}\n"      # never the real one on the share
                 "auto_print = 0\n[updates]\ncheck = no\n[printing]\nroll_sheet = off\n"      # never print from a test
                 "[checklist]\nnew_jobs = no\n"          # most tests start a job straight away; test_ready.py turns it on
                 "[server]\nhost = 127.0.0.1\nport = 5999\n")
    h.load()
    h.set_backup_dir()
    yield h
    for m in APP_MODULES:
        sys.modules.pop(m, None)
